"""Command-center snapshot builder and alert aggregator."""

import time

from config import (
    ALGORITHM_NOTES,
    COMMAND_CENTER_ROLES,
    MQTT_HOST,
    MQTT_PORT,
    MQTT_PUBLISH_TOPIC,
    MQTT_SUBSCRIBE_TOPIC,
)
import registry
from services.fatigue import build_fatigue_payload, generate_demo_fatigue_members
from services.fence import build_default_fence, members_out_of_fence, COMMAND_CENTER_FENCE_STATE
from services.mqtt_service import mqtt_probe_status, publish_platform_alert
from services.scene import build_scene_context
from services.track import list_zone_layers, persist_track_snapshot
from utils.coords import gcj02_to_wgs84, normalize_coord_input
from utils.geo import clamp



COMMAND_CENTER_COMMANDS = [
    {
        "id": "cmd-seed-1",
        "targetId": "ALL",
        "targetName": "全队",
        "type": "任务指令",
        "message": "按既定编组推进，保持两分钟一次定位回传。",
        "createdAt": time.time() - 420,
    },
    {
        "id": "cmd-seed-2",
        "targetId": "E04",
        "targetName": "队员04",
        "type": "位置共享",
        "message": "重点回传前方坡面情况，标记可通行带。",
        "createdAt": time.time() - 180,
    },
]
def iso_timestamp(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


def synthesize_temperature(member):
    skin_temp = float(member["vitals"].get("skinTemp", 33.4))
    fatigue = float(member.get("fatigueScore", 0.0))
    body_temp = 36.2 + max(0.0, skin_temp - 33.0) * 0.28 + max(0.0, fatigue - 58.0) * 0.012
    return round(body_temp, 1)


def normalize_fence_path(path, coord_sys="preview"):
    if not isinstance(path, list):
        return []
    normalized = []
    coord_sys = str(coord_sys or "preview").lower()
    for point in path:
        parsed = normalize_coord_input(point)
        if parsed is None:
            continue
        if coord_sys in {"preview", "normalized", "image"}:
            normalized.append([round(clamp(parsed[0], 0.0, 1.0), 6), round(clamp(parsed[1], 0.0, 1.0), 6)])
        elif coord_sys in {"gcj02", "gcj-02", "amap", "gaode"}:
            wgs84 = gcj02_to_wgs84(parsed[0], parsed[1])
            normalized.append(registry.DEM_DATASET.wgs84_to_preview(wgs84[0], wgs84[1]))
        else:
            normalized.append(registry.DEM_DATASET.wgs84_to_preview(parsed[0], parsed[1]))
    return normalized


def point_in_polygon(point, polygon):
    if not polygon or len(polygon) < 3:
        return False
    x, y = point
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        denominator = yj - yi
        if abs(denominator) < 1e-9:
            denominator = 1e-9 if denominator >= 0 else -1e-9
        intersects = ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / denominator + xi)
        if intersects:
            inside = not inside
        j = i
    return inside


def command_center_member_from_fatigue(member, index):
    temperature = synthesize_temperature(member)
    distress = member["riskLevel"] == "critical" or member["vitals"]["spo2"] <= 89.0 or bool(member["vitals"].get("danger", 0))
    return {
        "id": member["id"],
        "name": member["name"],
        "role": "队长" if index == 0 else "队员",
        "lng": member["wgs84"][0],
        "lat": member["wgs84"][1],
        "point": member["point"],
        "wgs84": member["wgs84"],
        "gcj02": member["gcj02"],
        "heartRate": round(float(member["vitals"]["heartRate"])),
        "bloodOxygen": round(float(member["vitals"]["spo2"]), 1),
        "temperature": temperature,
        "fatigueScore": member["fatigueScore"],
        "riskLevel": member["riskLevel"],
        "distress": distress,
        "heading": member["heading"],
        "speedMps": member["speedMps"],
        "trend": member["trend"],
        "kernelMeters": member["kernelMeters"],
        "vitals": member["vitals"],
    }


def command_center_member_from_real(raw, index):
    """Convert raw MQTT payload from a real device into the command-center member format.

    Supports both new device format (worker_id, longitude, latitude, temperature,
    heart_rate, blood_oxygen, danger) and legacy format (id, name, lat, lng, vitals).
    """
    # Support both new snake_case and legacy keys
    heart_rate = float(raw.get("heart_rate") or raw.get("heartRate", 90))
    blood_oxygen = float(raw.get("blood_oxygen") or raw.get("spo2", 96))
    temperature = float(raw.get("temperature", 36.8))
    danger = int(raw.get("danger", 0))

    # Legacy nested vitals fallback
    vitals = raw.get("vitals", {})
    if vitals:
        heart_rate = float(vitals.get("heartRate", heart_rate))
        blood_oxygen = float(vitals.get("spo2", blood_oxygen))
        temperature = round(36.2 + max(0, float(vitals.get("skinTemp", 33)) - 33) * 0.28, 1)

    # Simple fatigue estimation when HRV is not available
    fatigue_score = max(0, min(100, round((heart_rate - 60) * 0.8)))
    if danger == 1 or heart_rate > 130 or blood_oxygen < 90 or temperature <= 35.0:
        risk_level = "critical"
    elif fatigue_score > 60 or heart_rate > 115:
        risk_level = "high"
    else:
        risk_level = "normal"

    distress = danger == 1 or risk_level == "critical" or blood_oxygen <= 89.0

    lat = float(raw.get("latitude") or raw.get("lat", 27.7))
    lng = float(raw.get("longitude") or raw.get("lng", 112.9))
    wgs84 = [lng, lat]

    point = [0.5, 0.5]
    if registry.DEM_DATASET is not None:
        try:
            point = registry.DEM_DATASET.wgs84_to_preview(lng, lat)
        except Exception:
            pass

    worker_id = str(raw.get("worker_id") or raw.get("id", f"REAL{index}"))
    name = str(raw.get("name", worker_id))
    # Preserve team role for known IDs when device payload omits it
    default_role = "队长" if worker_id == "E01" else "队员"
    role = str(raw.get("role", default_role))

    return {
        "id": worker_id,
        "name": name,
        "role": role,
        "lng": lng,
        "lat": lat,
        "point": point,
        "wgs84": wgs84,
        "gcj02": wgs84,
        "heartRate": round(heart_rate),
        "bloodOxygen": round(blood_oxygen, 1),
        "temperature": temperature,
        "fatigueScore": fatigue_score,
        "riskLevel": risk_level,
        "distress": distress,
        "heading": float(raw.get("heading", 45)),
        "speedMps": float(raw.get("speedMps", 0.5)),
        "trend": float(raw.get("trend", 0)),
        "kernelMeters": float(raw.get("kernelMeters", 500)),
        "vitals": {
            "heartRate": heart_rate,
            "spo2": blood_oxygen,
            "temperature": temperature,
            "danger": danger,
        },
    }




def seed_track_history_if_empty():
    """Backfill a small rolling window so the replay panel has demo data.

    This keeps the graduation project immediately explorable after startup,
    without waiting half an hour for live points to accumulate.
    """
    from services.track import TRACK_DB_LOCK, track_db_connection

    with TRACK_DB_LOCK:
        with track_db_connection() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total_count,
                       SUM(CASE WHEN heart_rate IS NULL OR heart_rate <= 0 THEN 1 ELSE 0 END) AS missing_heart
                FROM track_points
                """
            ).fetchone()
            count = int(row["total_count"] or 0)
            missing_heart = int(row["missing_heart"] or 0)
            if count and missing_heart > 0:
                connection.execute("DELETE FROM track_points")
                count = 0
    if count:
        return

    now = time.time()
    for offset_minutes in range(45, -1, -3):
        timestamp = now - offset_minutes * 60.0
        fatigue_payload = build_fatigue_payload(generate_demo_fatigue_members(timestamp / 60.0), "preview")
        members = [
            command_center_member_from_fatigue(member, index)
            for index, member in enumerate(fatigue_payload["members"])
        ]
        persist_track_snapshot(members, timestamp=timestamp, force=True)


def build_scene_alerts(scene):
    weather = scene.get("weather") or {}
    if not weather.get("available"):
        return []

    alerts = []
    precipitation = float(weather.get("precipitationMm", 0.0))
    wind_speed = float(weather.get("windSpeedKmh", 0.0))
    apparent_temp = float(weather.get("apparentTemperatureC", weather.get("temperatureC", 0.0)))
    condition = str(weather.get("condition") or "当前天气")

    if precipitation >= 1.0:
        alerts.append(
            {
                "type": "环境预警",
                "memberName": "湘潭任务区",
                "message": f"{condition}，降水 {precipitation} mm，建议提高湿滑沟谷与边坡通行代价。",
                "level": "高" if precipitation < 5.0 else "危急",
            }
        )
    if wind_speed >= 28.0:
        alerts.append(
            {
                "type": "环境预警",
                "memberName": "湘潭任务区",
                "message": f"风速 {wind_speed} km/h，脊线暴露和无人机侦察风险上升。",
                "level": "高" if wind_speed < 40.0 else "危急",
            }
        )
    if apparent_temp >= 32.0:
        alerts.append(
            {
                "type": "环境预警",
                "memberName": "湘潭任务区",
                "message": f"体感温度 {apparent_temp}°C，建议缩短连续行进时间并增加补水频率。",
                "level": "高",
            }
        )
    return alerts


def build_command_center_alerts(fatigue_payload, members_by_id, fence, scene):
    alerts = []
    members = list(members_by_id.values())

    # 1. Danger alerts (distress: danger=1 or critical or spo2<=89)
    danger_members = [m for m in members if m["distress"]]
    if danger_members:
        names = [m["name"] for m in danger_members[:4]]
        more = "" if len(danger_members) <= 4 else f" 等 {len(danger_members)} 人"
        alerts.append(
            {
                "type": "体征危险告警",
                "memberName": f"{len(danger_members)} 人",
                "message": f"{'、'.join(names)}{more} 体征指标触发危险报警，请立即关注。",
                "level": "危急",
            }
        )

    # 2. High risk alerts (high risk but not distress)
    warn_members = [m for m in members if m.get("riskLevel") == "high" and not m["distress"]]
    if warn_members:
        names = [m["name"] for m in warn_members[:4]]
        more = "" if len(warn_members) <= 4 else f" 等 {len(warn_members)} 人"
        alerts.append(
            {
                "type": "体征预警",
                "memberName": f"{len(warn_members)} 人",
                "message": f"{'、'.join(names)}{more} 处于高风险状态，建议加强监测。",
                "level": "高",
            }
        )

    # 3. Fatigue alerts (from fatigue model)
    for alert in fatigue_payload.get("alerts", []):
        member_ids = alert.get("memberIds") or []
        names = [members_by_id[mid]["name"] for mid in member_ids if mid in members_by_id]
        alerts.append(
            {
                "type": "协同风险" if len(member_ids) > 1 else "疲劳预警",
                "memberName": "、".join(names) if names else "全队",
                "message": alert["message"],
                "level": "危急" if alert["level"] == "critical" else "高",
            }
        )

    # 4. Fence alerts
    outside_members = members_out_of_fence(members, fence)
    fence_alerts = []
    if outside_members:
        names = [member["name"] for member in outside_members[:4]]
        more = "" if len(outside_members) <= 4 else f" 等 {len(outside_members)} 人"
        fence_alerts.append(
            {
                "type": "电子围栏告警",
                "memberName": f"{len(outside_members)} 人越界",
                "message": f"{'、'.join(names)}{more} 已脱离电子围栏范围，请立即核验位置并组织回撤。",
                "level": "危急" if any(member["distress"] for member in outside_members) else "高",
            }
        )

    environment_alerts = build_scene_alerts(scene)
    return (fence_alerts + environment_alerts + alerts)[:8]


def build_command_center_snapshot():
    mqtt_state = mqtt_probe_status()

    # 1. Generate 5 simulated members
    all_simulated_raw = generate_demo_fatigue_members()
    simulated_raw = all_simulated_raw[:5]
    fatigue_payload = build_fatigue_payload(simulated_raw, "preview")
    simulated_members = [
        command_center_member_from_fatigue(member, index)
        for index, member in enumerate(fatigue_payload["members"])
    ]

    # 2. Merge real members from MQTT subscriber
    try:
        from services.mqtt_subscriber import get_real_members
        real_members_raw = get_real_members()
    except Exception as e:
        real_members_raw = {}

    real_members = []
    for idx, (member_id, raw) in enumerate(real_members_raw.items()):
        try:
            m = command_center_member_from_real(raw, idx + 5)
            real_members.append(m)
        except Exception:
            pass

    # 3. Merge: real overrides simulated with same ID
    member_map = {m["id"]: m for m in simulated_members}
    for rm in real_members:
        member_map[rm["id"]] = rm

    members = list(member_map.values())
    members_by_id = {member["id"]: member for member in members}
    persist_track_snapshot(members)
    fence = build_default_fence(members, registry.DEM_DATASET)
    outside_members = members_out_of_fence(members, fence)
    out_of_fence = len(outside_members)
    scene = build_scene_context()
    commands = [
        {
            "id": entry["id"],
            "targetId": entry["targetId"],
            "targetName": entry["targetName"],
            "type": entry["type"],
            "message": entry["message"],
            "createdAt": iso_timestamp(entry["createdAt"]),
        }
        for entry in sorted(COMMAND_CENTER_COMMANDS, key=lambda item: item["createdAt"], reverse=True)
    ]
    danger_count = sum(1 for member in members if member["distress"])
    warn_count = sum(1 for member in members if member["riskLevel"] == "high" and not member["distress"])
    online_count = len(members) - danger_count - warn_count
    alerts = build_command_center_alerts(fatigue_payload, members_by_id, fence, scene)
    for alert in alerts:
        publish_platform_alert(alert)

    return {
        "mqtt": {
            "connected": bool(mqtt_state.get("connected")),
            "broker": f"{MQTT_HOST}:{MQTT_PORT}",
            "lastError": mqtt_state.get("lastError", ""),
            "publishTopic": MQTT_PUBLISH_TOPIC,
            "subscribeTopic": MQTT_SUBSCRIBE_TOPIC,
        },
        "updatedAt": iso_timestamp(time.time()),
        "scene": scene,
        "members": members,
        "alerts": alerts,
        "commands": commands[:12],
        "fence": fence,
        "zones": list_zone_layers(),
        "analysis": {
            "overview": {
                "teamSize": len(members),
                "onlineCount": online_count,
                "warnCount": warn_count,
                "dangerCount": danger_count,
                "outOfFenceCount": out_of_fence,
                "avgFatigue": fatigue_payload["summary"]["avgFatigue"],
                "maxFatigue": fatigue_payload["summary"]["maxFatigue"],
                "outOfFenceNames": [member["name"] for member in outside_members],
            }
        },
    }


ALGORITHM_NOTES = {
    "default": {
        "name": "Rescue Theta*",
        "why": "仿照救援指挥地图的做法，把底图、地形、路网、风险区和主备路线统一叠加；算法使用多因素救援代价和 any-angle 搜索。",
        "costs": ["距离", "路网系数", "坡度/起伏", "湿滑沟谷", "脊线暴露", "救援难度系数"],
        "limits": "当前已加入 OSM 路网，但仍缺少封控区、滑坡点、临时障碍和桥梁承载等实时业务图层。",
    },
    "alternatives": [
        {
            "name": "Field D*",
            "fit": "适合需要更平滑、连续航向路径的栅格 least-cost 规划。",
            "source": "https://publications.ri.cmu.edu/field-d-an-interpolation-based-path-planner-and-replanner/",
        },
        {
            "name": "D* Lite",
            "fit": "适合动态救援环境，需要在新障碍和新风险加入后快速重规划。",
            "source": "https://aaai-25.aaai.org/Library/AAAI/2002/aaai02-072.php",
        },
        {
            "name": "Hybrid Map Planning",
            "fit": "适合把 2D 路网和 2.5D DEM 融合，兼顾安全与效率。",
            "source": "https://arxiv.org/abs/2303.05304",
        },
        {
            "name": "Theta*",
            "fit": "适合在规则栅格上减少僵硬折线，得到更自然的野外路径。",
            "source": "https://aaai.org/Papers/AAAI/2007/AAAI07-187.pdf",
        },
    ],
}


