"""Scene context: weather, location, and environmental state."""

import json
import time
import urllib.request

from config import WEATHER_CACHE, WEATHER_CACHE_TTL, WEATHER_CODE_TEXT
import registry


def dem_scene_location():
    if registry.DEM_DATASET is None:
        return None
    min_lng, min_lat, max_lng, max_lat = registry.DEM_DATASET.bounds_wgs84
    center_lng = (min_lng + max_lng) / 2.0
    center_lat = (min_lat + max_lat) / 2.0
    return {
        "name": "湘潭市",
        "region": "湖南省",
        "country": "中国",
        "centerWGS84": [round(center_lng, 6), round(center_lat, 6)],
        "boundsWGS84": registry.DEM_DATASET.bounds_wgs84,
        "source": "根据当前 DEM 覆盖范围中心估算",
    }


def fetch_current_weather(lat, lng):
    now = time.time()
    cached = WEATHER_CACHE.get("data")
    if cached and WEATHER_CACHE.get("expires_at", 0.0) > now:
        return cached

    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat:.5f}&longitude={lng:.5f}"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
        "precipitation,weather_code,wind_speed_10m,wind_direction_10m"
        "&timezone=Asia%2FShanghai"
    )
    try:
        with urllib.request.urlopen(url, timeout=4) as response:
            payload = json.loads(response.read().decode("utf-8"))
        current = payload.get("current") or {}
        code = int(current.get("weather_code", -1))
        weather = {
            "available": True,
            "source": "Open-Meteo",
            "observedAt": current.get("time"),
            "condition": WEATHER_CODE_TEXT.get(code, f"天气码 {code}"),
            "weatherCode": code,
            "temperatureC": round(float(current.get("temperature_2m", 0.0)), 1),
            "apparentTemperatureC": round(float(current.get("apparent_temperature", current.get("temperature_2m", 0.0))), 1),
            "humidityPct": round(float(current.get("relative_humidity_2m", 0.0))),
            "precipitationMm": round(float(current.get("precipitation", 0.0)), 1),
            "windSpeedKmh": round(float(current.get("wind_speed_10m", 0.0)), 1),
            "windDirectionDeg": round(float(current.get("wind_direction_10m", 0.0))),
        }
    except Exception as exc:
        weather = {
            "available": False,
            "source": "Open-Meteo",
            "message": f"天气服务暂不可用：{exc}",
        }

    WEATHER_CACHE["data"] = weather
    WEATHER_CACHE["expires_at"] = now + WEATHER_CACHE_TTL
    return weather


def build_scene_context():
    location = dem_scene_location()
    if location is None:
        return {"success": False, "message": "未找到 DEM 数据。"}
    lng, lat = location["centerWGS84"]
    return {
        "success": True,
        "location": location,
        "weather": fetch_current_weather(lat, lng),
        "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


