"""Fatigue scoring, demo member generation, and payload building."""

import math
import random
import time

import numpy as np

from config import (
    COLLABORATIVE_RISK_DISTANCE_M,
    COMMAND_CENTER_ROLES,
    FATIGUE_CRITICAL_THRESHOLD,
    FATIGUE_HIGH_THRESHOLD,
)
import registry
from utils.coords import gcj02_to_wgs84, normalize_coord_input, wgs84_to_gcj02
from utils.geo import clamp, haversine_m


def fatigue_score_from_vitals(vitals):
    heart_rate = float(vitals.get("heartRate", vitals.get("heart_rate", 92.0)))
    spo2 = float(vitals.get("spo2", vitals.get("bloodOxygen", 96.0)))
    hrv = float(vitals.get("hrv", vitals.get("hrvMs", 44.0)))
    skin_temp = float(vitals.get("skinTemp", vitals.get("skin_temp", 33.6)))
    altitude = float(vitals.get("altitude", vitals.get("altitudeM", 800.0)))
    vertical_speed = abs(float(vitals.get("verticalSpeed", vitals.get("vertical_speed", 0.0))))
    gait_stability = float(vitals.get("gaitStability", vitals.get("gait_stability", 0.86)))

    hr_component = clamp((heart_rate - 82.0) / 78.0, 0.0, 1.0)
    spo2_component = clamp((97.0 - spo2) / 10.0, 0.0, 1.0)
    hrv_component = clamp((48.0 - hrv) / 38.0, 0.0, 1.0)
    temp_component = clamp((skin_temp - 34.0) / 4.2, 0.0, 1.0)
    altitude_component = clamp((altitude - 1200.0) / 2800.0, 0.0, 1.0)
    vertical_component = clamp(vertical_speed / 0.75, 0.0, 1.0)
    gait_component = clamp((0.92 - gait_stability) / 0.36, 0.0, 1.0)

    score = 100.0 * (
        hr_component * 0.26
        + spo2_component * 0.23
        + hrv_component * 0.18
        + temp_component * 0.09
        + altitude_component * 0.08
        + vertical_component * 0.08
        + gait_component * 0.08
    )
    return round(clamp(score, 0.0, 100.0), 1)


def normalize_fatigue_member(member, index, coord_sys="wgs84"):
    if not isinstance(member, dict):
        return None
    # Support both new snake_case keys (longitude/latitude) and legacy keys (point/position/coord)
    raw_point = member.get("point") or member.get("position") or member.get("coord")
    if raw_point is None and "longitude" in member and "latitude" in member:
        raw_point = [member["longitude"], member["latitude"]]
    point = normalize_coord_input(raw_point)
    if point is None:
        return None

    coord_sys = str(member.get("coordSys") or member.get("coord_sys") or coord_sys or "wgs84").lower()
    if coord_sys in {"preview", "normalized", "image"}:
        wgs84 = registry.DEM_DATASET.preview_to_wgs84(point[0], point[1])
        preview = [clamp(point[0], 0.0, 1.0), clamp(point[1], 0.0, 1.0)]
    elif coord_sys in {"gcj02", "gcj-02", "amap", "gaode"}:
        wgs84 = gcj02_to_wgs84(point[0], point[1])
        preview = registry.DEM_DATASET.wgs84_to_preview(wgs84[0], wgs84[1])
    else:
        wgs84 = point
        preview = registry.DEM_DATASET.wgs84_to_preview(wgs84[0], wgs84[1])

    if not registry.DEM_DATASET.contains_wgs84(wgs84[0], wgs84[1]):
        return None

    vitals = dict(member.get("vitals") or {})
    # Legacy flat keys
    for key in ("heartRate", "spo2", "hrv", "skinTemp", "altitude", "verticalSpeed", "gaitStability"):
        if key in member and key not in vitals:
            vitals[key] = member[key]
    # New snake_case keys
    key_map = {
        "heart_rate": "heartRate",
        "blood_oxygen": "spo2",
        "temperature": "skinTemp",
    }
    for src, dst in key_map.items():
        if src in member and dst not in vitals:
            vitals[dst] = member[src]

    score = member.get("fatigueScore", member.get("fatigue_score"))
    if score is None:
        score = fatigue_score_from_vitals(vitals)
    score = round(clamp(float(score), 0.0, 100.0), 1)

    heading = float(member.get("heading", member.get("headingDeg", (index * 47.0) % 360.0)))
    speed = float(member.get("speed", member.get("speedMps", vitals.get("speed", 0.85))))
    trend = float(member.get("trend", member.get("fatigueTrend", 0.0)))
    kernel_m = round(90.0 + score * 5.1 + max(speed, 0.0) * 58.0, 1)
    risk_level = "critical" if score >= FATIGUE_CRITICAL_THRESHOLD else "high" if score >= FATIGUE_HIGH_THRESHOLD else "medium" if score >= 45.0 else "low"

    return {
        "id": str(member.get("id") or member.get("worker_id") or f"T{index + 1:02d}"),
        "name": str(member.get("name") or member.get("worker_id") or f"队员{index + 1:02d}"),
        "point": [round(preview[0], 6), round(preview[1], 6)],
        "wgs84": [round(float(wgs84[0]), 6), round(float(wgs84[1]), 6)],
        "gcj02": [round(value, 6) for value in wgs84_to_gcj02(wgs84[0], wgs84[1])],
        "fatigueScore": score,
        "riskLevel": risk_level,
        "heading": round(heading % 360.0, 1),
        "speedMps": round(max(speed, 0.0), 2),
        "trend": round(trend, 2),
        "kernelMeters": kernel_m,
        "vitals": {
            "heartRate": round(float(vitals.get("heartRate", vitals.get("heart_rate", 92.0))), 1),
            "spo2": round(float(vitals.get("spo2", vitals.get("blood_oxygen", 96.0))), 1),
            "hrv": round(float(vitals.get("hrv", vitals.get("hrvMs", 44.0))), 1),
            "skinTemp": round(float(vitals.get("skinTemp", vitals.get("skin_temp", 33.6))), 1),
            "altitude": round(float(vitals.get("altitude", vitals.get("altitudeM", 800.0))), 1),
            "gaitStability": round(float(vitals.get("gaitStability", vitals.get("gait_stability", 0.86))), 2),
            "temperature": round(float(vitals.get("temperature", 36.8)), 1),
            "danger": int(vitals.get("danger", member.get("danger", 0))),
        },
    }


# def generate_demo_fatigue_members(now_minutes=None):
#     now = float(now_minutes) if now_minutes is not None else time.time() / 60.0
#     members = []
#     for index in range(14):
#         lane = index % 7
#         band = index // 7
#         # Concentrated around Xiangtan city center
#         # WGS84: lng 112.85~113.05, lat 27.80~27.90
#         base_lng = 112.85 + (lane / 6.0) * 0.20
#         base_lat = 27.80 + (band / 1.0) * 0.10
#         # Small dynamic offset (±0.008) keeps all points inside the target range
#         lng = base_lng + math.sin(now * 0.7 + index * 1.9) * 0.008
#         lat = base_lat + math.cos(now * 0.55 + index * 1.35) * 0.008
#         point = [lng, lat]
#         phase = now + index * 0.73
#         base_hr = 90.0 + index * 3.0 + 20.0 * max(0.0, math.sin(phase))
#         stress_boost = 42.0 if index in {3, 4, 10} else 14.0 if index in {8, 11} else 0.0
#         vitals = {
#             "heartRate": base_hr + stress_boost,
#             "spo2": 96.5 - (index % 5) * 1.0 - (5.2 if index in {3, 10} else 3.4 if index == 4 else 0.0),
#             "hrv": 48.0 - (index % 6) * 4.2 - (18.0 if index in {4, 10} else 12.0 if index == 3 else 0.0),
#             "skinTemp": 33.2 + (index % 4) * 0.55 + (2.4 if index in {3, 4} else 1.2 if index == 10 else 0.0),
#             "altitude": 620.0 + band * 420.0 + lane * 95.0,
#             "verticalSpeed": 0.08 + (index % 4) * 0.1 + (0.62 if index in {3, 10} else 0.28 if index == 4 else 0.0),
#             "gaitStability": 0.9 - (index % 5) * 0.045 - (0.26 if index in {4, 10} else 0.18 if index == 3 else 0.0),
#         }
#         members.append(
#             {
#                 "id": f"E{index + 1:02d}",
#                 "name": f"队员{index + 1:02d}",
#                 "point": point,
#                 "coordSys": "wgs84",
#                 "vitals": vitals,
#                 "heading": 45.0 + lane * 21.0 + math.sin(phase) * 18.0,
#                 "speedMps": 0.55 + (index % 5) * 0.18,
#                 "trend": round(math.sin(phase / 2.0) * 4.5 + (4.0 if index in {3, 4, 10} else 0.0), 2),
#             }
#         )
#     return members


def generate_demo_fatigue_members(now_minutes=None):
    now = float(now_minutes) if now_minutes is not None else time.time() / 60.0
    members = []
    for index in range(14):
        lane = index % 7
        band = index // 7

        # ----------------- 已改为 湖南工程学院 附近 -----------------
        base_lng = 112.928763 + (lane / 6.0) * 0.1
        base_lat = 27.848339 + (band / 1.0) * 0.1

        # 小范围漂移（不想要可以删掉后面 + ... 部分）
        lng = base_lng + math.sin(now * 0.7 + index * 1.9) * 0.003
        lat = base_lat + math.cos(now * 0.55 + index * 1.35) * 0.003

        point = [lng, lat]
        phase = now + index * 0.73
        base_hr = 90.0 + index * 3.0 + 20.0 * max(0.0, math.sin(phase))
        stress_boost = 42.0 if index in {3, 4, 10} else 14.0 if index in {8, 11} else 0.0
        heart_rate = base_hr + stress_boost
        blood_oxygen = 96.5 - (index % 5) * 1.0 - (5.2 if index in {3, 10} else 3.4 if index == 4 else 0.0)
        skin_temp = 33.2 + (index % 4) * 0.55 + (2.4 if index in {3, 4} else 1.2 if index == 10 else 0.0)
        danger = 1 if index in {3, 4, 10} else 0

        # New device format (matches embedded device JSON)
        members.append({
            "worker_id": f"E{index + 1:02d}",
            "longitude": lng,
            "latitude": lat,
            "temperature": round(36.2 + max(0.0, skin_temp - 33.0) * 0.28, 1),
            "heart_rate": round(heart_rate, 1),
            "blood_oxygen": round(blood_oxygen, 1),
            "danger": danger,
            # Internal fields still needed for processing
            "heading": 45.0 + lane * 21.0 + math.sin(phase) * 18.0,
            "speedMps": 0.55 + (index % 5) * 0.18,
            "coordSys": "wgs84",
        })
    return members


def seed_track_history_if_empty():
    """Backfill a small rolling window so the replay panel has demo data.

    This keeps the graduation project immediately explorable after startup,
    without waiting half an hour for live points to accumulate.
    """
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


def build_fatigue_alerts(members):
    alerts = []
    high = [member for member in members if member["fatigueScore"] >= FATIGUE_HIGH_THRESHOLD]
    for member in high:
        alerts.append(
            {
                "level": "critical" if member["fatigueScore"] >= FATIGUE_CRITICAL_THRESHOLD else "high",
                "message": f"{member['name']} 疲劳度 {member['fatigueScore']}，建议降低负荷并安排补给/轮换。",
                "memberIds": [member["id"]],
            }
        )

    for idx, left in enumerate(high):
        for right in high[idx + 1 :]:
            distance = haversine_m(left["wgs84"], right["wgs84"])
            if distance <= COLLABORATIVE_RISK_DISTANCE_M:
                alerts.append(
                    {
                        "level": "critical",
                        "message": f"{left['name']} 与 {right['name']} 高疲劳扩散区重叠，距离约 {round(distance)} m。",
                        "memberIds": [left["id"], right["id"]],
                    }
                )
    return alerts[:8]


def build_fatigue_payload(raw_members, coord_sys="wgs84"):
    members = []
    for index, member in enumerate(raw_members):
        normalized = normalize_fatigue_member(member, index, coord_sys)
        if normalized:
            members.append(normalized)

    scores = [member["fatigueScore"] for member in members]
    high_count = sum(1 for score in scores if score >= FATIGUE_HIGH_THRESHOLD)
    critical_count = sum(1 for score in scores if score >= FATIGUE_CRITICAL_THRESHOLD)
    summary = {
        "teamSize": len(members),
        "avgFatigue": round(float(np.mean(scores)) if scores else 0.0, 1),
        "maxFatigue": round(float(np.max(scores)) if scores else 0.0, 1),
        "highRiskCount": high_count,
        "criticalRiskCount": critical_count,
        "model": "Weighted KDE + forward risk diffusion",
        "updatedAt": int(time.time()),
    }
    return {
        "success": True,
        "members": members,
        "alerts": build_fatigue_alerts(members),
        "summary": summary,
    }


COMMAND_CENTER_ROLES = [
    "队长",
    "队员",
]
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
COMMAND_CENTER_FENCE_STATE = {"enabled": False, "shape": None, "path": None, "updatedAt": None}


