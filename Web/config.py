"""Centralized configuration for the rescue planning platform."""

import math
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EARTH_RADIUS_M = 6378137.0

# Planning defaults
DEFAULT_ALGORITHM = "rescue_theta"
DEFAULT_GRID_SIZE = 160
PREVIEW_MAX_DIM = 1400

# Directories
CACHE_DIR = os.path.join(BASE_DIR, ".cache")
DATA_DIR = os.path.join(BASE_DIR, "data")
ROADS_DIR = os.path.join(BASE_DIR, "data", "roads", "hunan")
OFFLINE_TILE_DIR = os.path.join(BASE_DIR, "data", "offline_tiles", "xiangtan")

# Track database
TRACK_DB_PATH = os.path.join(DATA_DIR, "command_center_tracks.sqlite3")
TRACK_SAMPLE_INTERVAL_SEC = 10.0

# Fatigue thresholds
FATIGUE_HIGH_THRESHOLD = 70.0
FATIGUE_CRITICAL_THRESHOLD = 84.0
COLLABORATIVE_RISK_DISTANCE_M = 2500.0

# Weather cache
WEATHER_CACHE_TTL = 600.0
WEATHER_CACHE = {"expires_at": 0.0, "data": None}

# MQTT configuration – always override via environment variables in production.
# ---------------------------------------------------------------------------
# Web_App device (for commands / alerts published by the Flask backend)
# ---------------------------------------------------------------------------
MQTT_HOST = os.environ.get("MQTT_BROKER_HOST", "iot-06z00hej4fdk25g.mqtt.iothub.aliyuncs.com")
MQTT_PORT = int(os.environ.get("MQTT_BROKER_PORT", "1883"))
MQTT_CLIENT_ID = os.environ.get(
    "MQTT_CLIENT_ID",
    "k15kzROIjsU.Web_App|securemode=2,signmethod=hmacsha256,timestamp=1777952019998|",
)
MQTT_USERNAME = os.environ.get("MQTT_USERNAME", "Web_App&k15kzROIjsU")
MQTT_PASSWORD = os.environ.get(
    "MQTT_PASSWORD",
    "9cc3a1c7607ffd9937eaa015e60e5c50a5c30361496cdef4074d331383c83e4a",
)
MQTT_PUBLISH_TOPIC = os.environ.get("MQTT_PUBLISH_TOPIC", "/k15kzROIjsU/Web_App/user/up")
MQTT_SUBSCRIBE_TOPIC = os.environ.get("MQTT_SUBSCRIBE_TOPIC", "/k15kzROIjsU/Web_App/user/get")
MQTT_COMMAND_TOPIC = os.environ.get("MQTT_COMMAND_TOPIC", MQTT_PUBLISH_TOPIC)
MQTT_ALERT_TOPIC = os.environ.get("MQTT_ALERT_TOPIC", MQTT_PUBLISH_TOPIC)
MQTT_COMMAND_TARGET_PREFIX = os.environ.get("MQTT_COMMAND_TARGET_PREFIX", MQTT_PUBLISH_TOPIC.rstrip("/"))

# ---------------------------------------------------------------------------
# Member device (for telemetry data published by the simulated field devices)
# ---------------------------------------------------------------------------
MEMBER_MQTT_CLIENT_ID = os.environ.get(
    "MEMBER_MQTT_CLIENT_ID",
    "k15kzROIjsU.Member|securemode=2,signmethod=hmacsha256,timestamp=1777952106561|",
)
MEMBER_MQTT_USERNAME = os.environ.get("MEMBER_MQTT_USERNAME", "Member&k15kzROIjsU")
MEMBER_MQTT_PASSWORD = os.environ.get(
    "MEMBER_MQTT_PASSWORD",
    "87b5dc1a0112515927ac88641863f38265b8eb403e76750b0e651d72dae7ed39",
)
MEMBER_PUBLISH_TOPIC = os.environ.get("MEMBER_PUBLISH_TOPIC", "/k15kzROIjsU/Member/user/up")

# Shared mutable state (kept here for backward compatibility during refactor)
MQTT_STATUS = {"connected": False, "lastCheckedAt": 0.0, "lastError": "", "lastPublishedAt": 0.0}
MQTT_ALERT_CACHE = {}

# Weather code lookup
WEATHER_CODE_TEXT = {
    0: "晴",
    1: "大部晴朗",
    2: "局部多云",
    3: "阴",
    45: "雾",
    48: "霜雾",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    80: "阵雨",
    81: "较强阵雨",
    82: "强阵雨",
    95: "雷暴",
    96: "雷暴伴小冰雹",
    99: "雷暴伴强冰雹",
}

# Task mode presets
TASK_MODE_PRESETS = {
    "hiking": {
        "label": "徒步救援",
        "distance": 1.0,
        "road_bias": 0.82,
        "offroad_penalty": 1.18,
        "terrain": 1.12,
        "risk": 1.18,
        "rescue": 1.1,
        "wet_block": 0.78,
        "hazard_block": 0.82,
    },
    "safety": {
        "label": "安全优先",
        "distance": 1.08,
        "road_bias": 0.92,
        "offroad_penalty": 1.34,
        "terrain": 1.18,
        "risk": 1.55,
        "rescue": 1.18,
        "wet_block": 0.66,
        "hazard_block": 0.68,
    },
    "speed": {
        "label": "时间优先",
        "distance": 0.86,
        "road_bias": 0.68,
        "offroad_penalty": 1.02,
        "terrain": 0.96,
        "risk": 0.92,
        "rescue": 0.92,
        "wet_block": 0.86,
        "hazard_block": 0.9,
    },
    "vehicle": {
        "label": "车辆救援",
        "distance": 0.96,
        "road_bias": 0.58,
        "offroad_penalty": 1.82,
        "terrain": 1.38,
        "risk": 1.22,
        "rescue": 1.28,
        "wet_block": 0.72,
        "hazard_block": 0.78,
        "max_slope": 32.0,
    },
}

# Road classification scores
ROAD_CLASS_SCORES = {
    "motorway": 0.95,
    "motorway_link": 0.86,
    "trunk": 0.92,
    "trunk_link": 0.84,
    "primary": 0.9,
    "primary_link": 0.82,
    "secondary": 0.88,
    "secondary_link": 0.8,
    "tertiary": 0.84,
    "tertiary_link": 0.78,
    "unclassified": 0.8,
    "residential": 0.78,
    "service": 0.72,
    "living_street": 0.74,
    "track": 0.86,
    "path": 0.82,
    "footway": 0.8,
    "pedestrian": 0.76,
    "cycleway": 0.68,
    "steps": 0.42,
}

ROAD_PREVIEW_COLORS = {
    "motorway": (255, 180, 70, 180),
    "trunk": (255, 184, 84, 170),
    "primary": (255, 210, 110, 164),
    "secondary": (245, 240, 170, 154),
    "tertiary": (245, 245, 210, 144),
    "track": (180, 230, 255, 150),
    "path": (160, 220, 255, 140),
    "footway": (150, 210, 255, 136),
}

HAZARD_KIND_TEXT = {
    "slope": "陡坡风险",
    "wet": "湿滑沟谷",
    "ridge": "脊线暴露",
}

# OSM data paths
PLACES_PATH = os.path.join(ROADS_DIR, "gis_osm_places_free_1.shp")
POIS_PATH = os.path.join(ROADS_DIR, "gis_osm_pois_free_1.shp")
WATERWAYS_PATH = os.path.join(ROADS_DIR, "gis_osm_waterways_free_1.shp")
LANDUSE_PATH = os.path.join(ROADS_DIR, "gis_osm_landuse_a_free_1.shp")
NATURAL_AREAS_PATH = os.path.join(ROADS_DIR, "gis_osm_natural_a_free_1.shp")
WATER_AREAS_PATH = os.path.join(ROADS_DIR, "gis_osm_water_a_free_1.shp")
BUILDINGS_PATH = os.path.join(ROADS_DIR, "gis_osm_buildings_a_free_1.shp")

PLACE_PRIORITY = {"city": 5, "town": 4, "suburb": 3, "village": 2, "hamlet": 1}
POI_ALLOW = {"hospital", "clinic", "police", "school", "park", "hotel"}

LANDUSE_COSTS = {
    "forest": 1.55,
    "scrub": 1.5,
    "heath": 1.45,
    "grass": 1.12,
    "meadow": 1.1,
    "farmland": 1.22,
    "orchard": 1.25,
    "vineyard": 1.28,
    "farmyard": 1.35,
    "residential": 1.75,
    "industrial": 2.3,
    "commercial": 2.0,
    "retail": 1.9,
    "military": 5.5,
    "quarry": 4.8,
    "landfill": 3.2,
    "cemetery": 1.45,
    "park": 0.92,
    "recreation_ground": 0.95,
}

NATURAL_AREA_COSTS = {
    "cliff": 8.0,
    "cave_entrance": 4.0,
    "beach": 1.35,
    "spring": 1.7,
}

WATER_AREA_COSTS = {
    "water": 12.0,
    "reservoir": 12.0,
    "riverbank": 9.0,
    "wetland": 7.5,
    "wetland_marsh": 8.0,
    "wetland_wet_meadow": 5.5,
    "wetland_tidalflat": 7.0,
    "wetland_swamp": 8.5,
    "wetland_bog": 8.0,
    "wetland_reedbed": 6.5,
    "dock": 2.2,
}

WATERWAY_COSTS = {
    "river": 12.0,
    "stream": 3.2,
    "canal": 7.5,
    "drain": 2.1,
}

SURFACE_BLOCKED_KINDS = {
    "building",
    "military",
    "water",
    "reservoir",
    "riverbank",
    "wetland",
    "wetland_marsh",
    "wetland_tidalflat",
    "wetland_swamp",
    "wetland_bog",
    "cliff",
    "river",
    "canal",
}

BRIDGE_ROAD_THRESHOLD = 0.88

NEIGHBORS = [
    (-1, 0, 1.0),
    (1, 0, 1.0),
    (0, -1, 1.0),
    (0, 1, 1.0),
    (-1, -1, math.sqrt(2)),
    (-1, 1, math.sqrt(2)),
    (1, -1, math.sqrt(2)),
    (1, 1, math.sqrt(2)),
]

# Command-center defaults
COMMAND_CENTER_ROLES = [
    "队长",
    "队员",
]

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
