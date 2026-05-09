"""Rescue planning platform – modular entry point.

The original 3400-line monolith has been split into:
    config/      – constants and presets
    utils/       – coordinate transforms & geo helpers
    core/        – DEM, roads, surface, annotations, hazards
    planners/    – terrain cost maps & path-finding algorithms
    services/    – fatigue, MQTT, tracks, tiles, fence, scene
    api/         – Flask route blueprints
"""

import os

from flask import Flask
from flask_cors import CORS

from config import BASE_DIR, ROADS_DIR

from core.dem import GeoTiffDEM
from core.roads import RoadNetwork
from core.surface import SurfaceCostLayer
from core.annotations import MapAnnotations
from core.hazards import HazardOverlay


def locate_dem_file():
    preferred = None
    fallback = []
    for root, _, files in os.walk(BASE_DIR):
        for name in files:
            if not name.lower().endswith((".tif", ".tiff")):
                continue
            path = os.path.join(root, name)
            if name.lower() == "3.tif":
                preferred = path
            fallback.append(path)
    if preferred:
        return preferred
    if not fallback:
        return None
    return sorted(fallback, key=lambda item: os.path.getsize(item), reverse=True)[0]


def init_data_layers():
    """Load DEM and derived layers, then publish them into the registry."""
    import registry
    
    dem_path = locate_dem_file()
    if dem_path:
        registry.DEM_DATASET = GeoTiffDEM(dem_path)
    else:
        print("未找到 .tif/.tiff DEM 文件。")
        return

    roads_path = os.path.join(ROADS_DIR, "gis_osm_roads_free_1.shp")
    registry.ROAD_NETWORK = RoadNetwork(registry.DEM_DATASET, roads_path) if os.path.exists(roads_path) else None
    registry.SURFACE_LAYER = SurfaceCostLayer(registry.DEM_DATASET)
    registry.ANNOTATIONS = MapAnnotations(registry.DEM_DATASET, road_network=registry.ROAD_NETWORK)
    registry.HAZARDS = HazardOverlay(registry.DEM_DATASET)

    print(f"当前 DEM: {registry.DEM_DATASET.name}")
    print(f"DEM 范围 WGS84: {registry.DEM_DATASET.bounds_wgs84}")


class _TileLogFilter:
    """Suppress werkzeug access logs for /tiles/* to reduce console noise."""
    def filter(self, record):
        msg = record.getMessage()
        return "/tiles/" not in msg


def create_app():
    from api.routes import api_bp
    app = Flask(__name__, static_folder="static")
    app.secret_key = os.environ.get("SECRET_KEY", "rescue-platform-secret-2026")
    CORS(app, resources={r"/api/*": {"origins": "*"}, r"/tiles/*": {"origins": "*"}})
    app.register_blueprint(api_bp)

    import logging
    werkzeug_log = logging.getLogger("werkzeug")
    werkzeug_log.setLevel(logging.ERROR)  # Suppress routine access logs (200/304)
    werkzeug_log.addFilter(_TileLogFilter())

    return app


# Initialise data layers and Flask app at module level so that debug reloader
# and test clients can both see a fully configured application.
init_data_layers()

from services.command_center import seed_track_history_if_empty
seed_track_history_if_empty()

from services.mqtt_subscriber import start_mqtt_subscriber

# Flask debug reloader spawns two processes (monitor + worker).
# REAL_MEMBER_CACHE lives in process memory, so the subscriber must run
# in the same process that handles HTTP requests (the worker).
_is_reloader = "WERKZEUG_RUN_MAIN" in os.environ
_is_worker = os.environ.get("WERKZEUG_RUN_MAIN") == "true"
if not _is_reloader or _is_worker:
    start_mqtt_subscriber()

app = create_app()


if __name__ == "__main__":
    app.run(debug=True, host='0.0.0.0', port=5000)
