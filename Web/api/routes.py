"""Flask API routes (extracted from the original monolithic server.py)."""

import base64
import io
import json
import os
import re
import time
import uuid

from flask import Blueprint, Response, jsonify, request, send_file, send_from_directory, session

from config import (
    ALGORITHM_NOTES,
    BASE_DIR,
    DEFAULT_ALGORITHM,
    DEFAULT_GRID_SIZE,
    OFFLINE_TILE_DIR,
    TASK_MODE_PRESETS,
)
import registry
from services.command_center import (
    build_command_center_snapshot,
    COMMAND_CENTER_COMMANDS,
    iso_timestamp,
)
from services.fatigue import build_fatigue_payload, generate_demo_fatigue_members
from services.mqtt_service import publish_platform_command
from services.scene import build_scene_context
from services.tiles import TILE_MANAGER, TileDownloadManager
from services.track import (
    create_zone_layer,
    delete_zone_layer,
    clear_zone_layers,
    get_track_history,
    list_zone_layers,
)
from utils.coords import gcj02_to_wgs84, normalize_coord_input, normalize_fence_path
from utils.geo import available_tile_zooms as _available_tile_zooms, clamp, haversine_m

api_bp = Blueprint("api", __name__)


def _dem_required():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    return None


def _login_required(f):
    """Simple session-based login guard."""
    from functools import wraps
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return send_from_directory(BASE_DIR, "login.html")
        return f(*args, **kwargs)
    return wrapper


@api_bp.route("/login")
def login_page():
    return send_from_directory(BASE_DIR, "login.html")


@api_bp.route("/api/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "").strip()
    if username == "admin" and password == "123456":
        session["logged_in"] = True
        session["username"] = username
        return jsonify({"success": True, "redirect": "/compact-command-center"})
    return jsonify({"success": False, "message": "账号或密码错误"}), 401


@api_bp.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True})


@api_bp.route("/")
@_login_required
def index():
    return send_from_directory(BASE_DIR, "index.html")


@api_bp.route("/compact-command-center")
@api_bp.route("/compact-command-center.html")
@_login_required
def compact_command_center():
    return send_from_directory(BASE_DIR, "compact-command-center.html")


@api_bp.route("/api/dem-preview")
def dem_preview():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    data = registry.DEM_DATASET.preview_bytes()
    return send_file(io.BytesIO(data), mimetype="image/png")


@api_bp.route("/api/roads-preview")
def roads_preview():
    if registry.ROAD_NETWORK is None:
        return jsonify({"success": False, "message": "未找到道路数据。"}), 404
    data = registry.ROAD_NETWORK.preview_bytes()
    return send_file(io.BytesIO(data), mimetype="image/png")


@api_bp.route("/api/dem-info")
def dem_info():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 GeoTIFF DEM 文件。"}), 404

    preview = registry.DEM_DATASET.preview_dimensions()
    zooms = _available_tile_zooms(OFFLINE_TILE_DIR)
    return jsonify(
        {
            "success": True,
            "name": registry.DEM_DATASET.name,
            "path": registry.DEM_DATASET.path,
            "crs": registry.DEM_DATASET.crs.to_string(),
            "boundsWGS84": registry.DEM_DATASET.bounds_wgs84,
            "size": {"width": registry.DEM_DATASET.width, "height": registry.DEM_DATASET.height},
            "preview": preview,
            "pixelSizeMeters": registry.DEM_DATASET.pixel_size_m,
            "defaultAlgorithm": DEFAULT_ALGORITHM,
            "taskModes": {key: value["label"] for key, value in TASK_MODE_PRESETS.items()},
            "defaultTaskMode": "hiking",
            "algorithmNotes": ALGORITHM_NOTES,
            "roadsLoaded": registry.ROAD_NETWORK is not None,
            "surfaceLayersLoaded": registry.SURFACE_LAYER is not None,
            "labels": registry.ANNOTATIONS.labels if registry.ANNOTATIONS else [],
            "hazards": registry.HAZARDS.zones if registry.HAZARDS else [],
            "zones": list_zone_layers(),
            "tiles": {
                "available": bool(zooms),
                "zooms": zooms,
                "minZoom": min(zooms) if zooms else None,
                "maxZoom": max(zooms) if zooms else None,
                "urlTemplate": "/tiles/{z}/{x}/{y}.png",
            },
        }
    )


@api_bp.route("/api/scene-context")
def scene_context():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    return jsonify(build_scene_context())


@api_bp.route("/api/dashboard")
def command_center_dashboard():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    return jsonify(build_command_center_snapshot())


@api_bp.route("/api/stream")
def command_center_stream():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404

    def generate():
        while True:
            snapshot = build_command_center_snapshot()
            yield f"event: snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
            time.sleep(12.0)

    return Response(generate(), mimetype="text/event-stream")


@api_bp.route("/api/commands", methods=["POST"])
def command_center_commands():
    payload = request.get_json(silent=True) or {}
    target_id = str(payload.get("targetId") or "ALL")
    command_type = str(payload.get("type") or "任务指令").strip() or "任务指令"
    message = str(payload.get("message") or "").strip()
    if not message:
        return jsonify({"success": False, "message": "指令内容不能为空。"}), 400

    snapshot = build_command_center_snapshot()
    members_by_id = {member["id"]: member for member in snapshot["members"]}
    target_name = "全队" if target_id == "ALL" else members_by_id.get(target_id, {}).get("name", target_id)
    COMMAND_CENTER_COMMANDS.append(
        {
            "id": f"cmd-{int(time.time() * 1000)}",
            "targetId": target_id,
            "targetName": target_name,
            "type": command_type,
            "message": message,
            "createdAt": time.time(),
        }
    )
    del COMMAND_CENTER_COMMANDS[:-20]
    publish_platform_command(COMMAND_CENTER_COMMANDS[-1])
    return jsonify(build_command_center_snapshot())


@api_bp.route("/api/zones")
def zone_layers():
    return jsonify({"success": True, "zones": list_zone_layers()})


@api_bp.route("/api/zones", methods=["POST"])
def create_zone():
    payload = request.get_json(silent=True) or {}
    kind = str(payload.get("kind") or "danger").strip().lower()
    label = str(payload.get("label") or ("封控区" if kind == "closure" else "危险区")).strip()
    severity = float(payload.get("severity") or (1.0 if kind == "closure" else 0.72))
    if kind not in {"danger", "closure"}:
        return jsonify({"success": False, "message": "kind 仅支持 danger 或 closure。"}), 400
    path = normalize_fence_path(payload.get("path"), payload.get("coordSys") or "preview", registry.DEM_DATASET)
    if len(path) < 3:
        return jsonify({"success": False, "message": "图层至少需要 3 个点。"}), 400
    create_zone_layer(kind, label or ("封控区" if kind == "closure" else "危险区"), severity, path)
    return jsonify({"success": True, "zones": list_zone_layers(), "snapshot": build_command_center_snapshot()})


@api_bp.route("/api/zones/<int:zone_id>", methods=["DELETE"])
def delete_zone(zone_id):
    delete_zone_layer(zone_id)
    return jsonify({"success": True, "zones": list_zone_layers(), "snapshot": build_command_center_snapshot()})


@api_bp.route("/api/zones", methods=["DELETE"])
def delete_all_zones():
    clear_zone_layers()
    return jsonify({"success": True, "zones": [], "snapshot": build_command_center_snapshot()})


@api_bp.route("/api/fence", methods=["DELETE"])
def command_center_fence_clear():
    from services.fence import clear_fence
    clear_fence()
    return jsonify(build_command_center_snapshot())


@api_bp.route("/api/fence", methods=["POST"])
def command_center_fence_save():
    from services.fence import save_fence
    payload = request.get_json(silent=True) or {}
    path = normalize_fence_path(payload.get("path"), payload.get("coordSys") or "preview", registry.DEM_DATASET)
    if len(path) < 3:
        return jsonify({"success": False, "message": "电子围栏至少需要 3 个点。"}), 400
    save_fence(path, "preview", registry.DEM_DATASET)
    return jsonify(build_command_center_snapshot())


@api_bp.route("/api/fatigue/current")
def fatigue_current():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    return jsonify(build_fatigue_payload(generate_demo_fatigue_members(), "preview"))


@api_bp.route("/api/tracks/history")
def track_history():
    member_id = str(request.args.get("memberId") or "").strip()
    if not member_id:
        return jsonify({"success": False, "message": "缺少 memberId。"}), 400
    minutes = request.args.get("minutes", 30)
    try:
        minutes = int(minutes)
    except Exception:
        minutes = 30
    payload = get_track_history(member_id, minutes=minutes)
    return jsonify({"success": True, **payload})


@api_bp.route("/api/fatigue/evaluate", methods=["POST"])
def fatigue_evaluate():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    payload = request.get_json(silent=True) or {}
    members = payload.get("members")
    if not isinstance(members, list):
        return jsonify({"success": False, "message": "请求缺少 members 数组。"}), 400
    coord_sys = str(payload.get("coordSys") or "wgs84").lower()
    result = build_fatigue_payload(members, coord_sys)
    if not result["members"]:
        return jsonify({"success": False, "message": "没有可落在当前 DEM 范围内的队员坐标。"}), 400
    return jsonify(result)


@api_bp.route("/tiles/<int:z>/<int:x>/<int:y>.png")
def local_tile(z, x, y):
    tile_path = os.path.join(OFFLINE_TILE_DIR, str(z), str(x), f"{y}.png")
    if not os.path.exists(tile_path):
        return jsonify({"success": False, "message": "tile not found"}), 404
    return send_file(tile_path, mimetype="image/png")


@api_bp.route("/api/path", methods=["POST"])
def get_path():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据，请先把 .tif 放到项目目录中。"}), 500

    started_at = time.perf_counter()
    payload = request.get_json(silent=True) or {}
    raw_start = payload.get("start")
    raw_end = payload.get("end")
    try:
        start = normalize_coord_input(raw_start)
        end = normalize_coord_input(raw_end)
    except (TypeError, ValueError):
        start = None
        end = None
    if start is None or end is None:
        return jsonify({"success": False, "message": "请求缺少合法的起点或终点坐标。"}), 400

    coord_sys = str(payload.get("coordSys") or ("preview" if isinstance(raw_start, list) else "wgs84")).lower()
    if coord_sys in {"preview", "normalized", "image"}:
        start_wgs84 = registry.DEM_DATASET.preview_to_wgs84(start[0], start[1])
        end_wgs84 = registry.DEM_DATASET.preview_to_wgs84(end[0], end[1])
    elif coord_sys in {"gcj02", "gcj-02", "amap", "gaode"}:
        start_wgs84 = gcj02_to_wgs84(start[0], start[1])
        end_wgs84 = gcj02_to_wgs84(end[0], end[1])
    elif coord_sys in {"wgs84", "wgs-84", "gps"}:
        start_wgs84 = start
        end_wgs84 = end
    else:
        return jsonify({"success": False, "message": "coordSys 仅支持 preview、wgs84 或 gcj02。"}), 400

    if not registry.DEM_DATASET.contains_wgs84(start_wgs84[0], start_wgs84[1]) or not registry.DEM_DATASET.contains_wgs84(end_wgs84[0], end_wgs84[1]):
        return jsonify({"success": False, "message": "起点或终点超出当前 DEM 范围。"}), 400

    if haversine_m(start_wgs84, end_wgs84) < 20.0:
        return jsonify({"success": False, "message": "起点和终点过近，请重新选择。"}), 400

    algorithm = payload.get("algorithm", DEFAULT_ALGORITHM)
    if algorithm not in {"rescue_theta", "weighted_astar"}:
        algorithm = DEFAULT_ALGORITHM
    task_mode = str(payload.get("taskMode") or payload.get("task_mode") or "hiking").lower()
    if task_mode not in TASK_MODE_PRESETS:
        task_mode = "hiking"

    from planners.terrain import PlannerOptions, TerrainPlanner
    from planners.pathfinding import plan_path

    options = PlannerOptions(algorithm=algorithm, grid_size=DEFAULT_GRID_SIZE, task_mode=task_mode)
    result = None
    sampled = None
    for margin_cells in (28, 40, 56):
        sampled = registry.DEM_DATASET.sample_window(start_wgs84, end_wgs84, options.grid_size, margin_cells=margin_cells)
        planner = TerrainPlanner(
            elevation=sampled["elevation"],
            invalid=sampled["invalid"],
            lng_grid=sampled["lng_grid"],
            lat_grid=sampled["lat_grid"],
            start_wgs84=start_wgs84,
            goal_wgs84=end_wgs84,
        )
        result = plan_path(planner, options, sampled["bounds_preview"])
        if result is not None:
            break
    if result is None:
        return jsonify({"success": False, "message": "当前 DEM 窗口内未找到可通行路径。"}), 422

    elapsed_ms = (time.perf_counter() - started_at) * 1000.0
    return jsonify(
        {
            "success": True,
            "path": result["path"],
            "pathWgs84": result["pathWgs84"],
            "pathGcj02": result["pathGcj02"],
            "routes": result["routes"],
            "summary": result["summary"],
            "costLayers": result["costLayers"],
            "runtimeMs": round(elapsed_ms, 1),
            "planner": {
                "algorithm": algorithm,
                "taskMode": task_mode,
                "taskModeLabel": TASK_MODE_PRESETS[task_mode]["label"],
                "demName": registry.DEM_DATASET.name,
                "inputCoordSys": coord_sys,
            },
        }
    )


@api_bp.route("/api/tiles/status")
def tiles_status():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    stats = TileDownloadManager.get_storage_stats(OFFLINE_TILE_DIR)
    progress = TILE_MANAGER.get_progress()
    return jsonify(
        {
            "success": True,
            "demBounds": registry.DEM_DATASET.bounds_wgs84,
            "tileDir": OFFLINE_TILE_DIR,
            **stats,
            "progress": progress,
        }
    )


@api_bp.route("/api/tiles/download", methods=["POST"])
def tiles_download():
    if registry.DEM_DATASET is None:
        return jsonify({"success": False, "message": "未找到 DEM 数据。"}), 404
    payload = request.get_json(silent=True) or {}
    mode = payload.get("mode", "dem")
    zoom_str = payload.get("zoom", "12-16")

    if "-" in zoom_str:
        z_min, z_max = map(int, zoom_str.split("-"))
        zoom_levels = list(range(z_min, z_max + 1))
    else:
        zoom_levels = [int(z) for z in zoom_str.split(",")]

    if mode == "dem":
        bbox = registry.DEM_DATASET.bounds_wgs84
    elif mode == "bbox":
        bbox = payload.get("bbox")
        if not bbox or len(bbox) != 4:
            return jsonify({"success": False, "message": "bbox 格式错误"}), 400
    else:
        return jsonify({"success": False, "message": "mode 仅支持 dem 或 bbox"}), 400

    # 给边界加少量外扩，保证地图边缘有瓦片
    margin = 0.02
    bbox = [bbox[0] - margin, bbox[1] - margin, bbox[2] + margin, bbox[3] + margin]

    started = TILE_MANAGER.start(bbox, zoom_levels)
    if not started:
        return jsonify({"success": False, "message": "已有下载任务正在运行。"}), 409
    return jsonify(
        {
            "success": True,
            "message": f"已启动下载，层级 {zoom_levels}，区域 {bbox}",
        }
    )


@api_bp.route("/api/tiles/progress")
def tiles_progress():
    return jsonify({"success": True, "progress": TILE_MANAGER.get_progress()})


@api_bp.route("/api/tiles/cancel", methods=["POST"])
def tiles_cancel():
    TILE_MANAGER.cancel()
    return jsonify({"success": True, "message": "已发送取消指令"})


SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "screenshots")


@api_bp.route("/api/map/screenshot", methods=["POST"])
def upload_screenshot_api():
    """Upload a base64 PNG screenshot from the Web front-end."""
    payload = request.get_json(silent=True) or {}
    image_data = payload.get("image", "")

    match = re.match(r"data:image/(\w+);base64,(.+)", image_data)
    if not match:
        return jsonify({"success": False, "message": "Invalid image data format"}), 400

    ext = match.group(1)
    b64 = match.group(2)
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(SCREENSHOT_DIR, filename)
    try:
        with open(filepath, "wb") as f:
            f.write(base64.b64decode(b64))
        return jsonify({"success": True, "url": f"/api/map/screenshots/{filename}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@api_bp.route("/api/map/screenshots/<filename>")
def serve_screenshot_api(filename):
    """Serve a screenshot image file."""
    return send_from_directory(SCREENSHOT_DIR, filename)


@api_bp.route("/api/routes/active", methods=["POST"])
def save_active_route_api():
    """Web front-end saves the current planned route so App can fetch it."""
    payload = request.get_json(silent=True) or {}
    from services.route_share import save_active_route
    result = save_active_route(
        routes=payload.get("routes"),
        members=payload.get("members"),
        planner=payload.get("planner"),
        created_by=payload.get("createdBy", "web"),
        screenshot_url=payload.get("screenshotUrl"),
    )
    return jsonify({"success": True, "route": result})


@api_bp.route("/api/routes/active")
def get_active_route_api():
    """App front-end fetches the currently active shared route."""
    from services.route_share import get_active_route
    route = get_active_route()
    if not route:
        return jsonify({"success": True, "route": None, "message": "暂无共享路径"})
    return jsonify({"success": True, "route": route})

