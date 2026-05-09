"""Coordinate transformations (WGS84 ↔ GCJ-02) and coordinate utilities."""

import math
from config import EARTH_RADIUS_M


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


def out_of_china(lng, lat):
    return lng < 72.004 or lng > 137.8347 or lat < 0.8293 or lat > 55.8271


def _coord_transform_lat(lng, lat):
    ret = -100.0 + 2.0 * lng + 3.0 * lat + 0.2 * lat * lat + 0.1 * lng * lat + 0.2 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * math.pi) + 20.0 * math.sin(2.0 * lng * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lat * math.pi) + 40.0 * math.sin(lat / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(lat / 12.0 * math.pi) + 320.0 * math.sin(lat * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _coord_transform_lng(lng, lat):
    ret = 300.0 + lng + 2.0 * lat + 0.1 * lng * lng + 0.1 * lng * lat + 0.1 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * math.pi) + 20.0 * math.sin(2.0 * lng * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lng * math.pi) + 40.0 * math.sin(lng / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(lng / 12.0 * math.pi) + 300.0 * math.sin(lng / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lng, lat):
    if out_of_china(lng, lat):
        return [float(lng), float(lat)]
    a = 6378245.0
    ee = 0.00669342162296594323
    d_lat = _coord_transform_lat(lng - 105.0, lat - 35.0)
    d_lng = _coord_transform_lng(lng - 105.0, lat - 35.0)
    rad_lat = lat / 180.0 * math.pi
    magic = math.sin(rad_lat)
    magic = 1.0 - ee * magic * magic
    sqrt_magic = math.sqrt(magic)
    d_lat = (d_lat * 180.0) / ((a * (1.0 - ee)) / (magic * sqrt_magic) * math.pi)
    d_lng = (d_lng * 180.0) / (a / sqrt_magic * math.cos(rad_lat) * math.pi)
    return [float(lng + d_lng), float(lat + d_lat)]


def gcj02_to_wgs84(lng, lat):
    if out_of_china(lng, lat):
        return [float(lng), float(lat)]
    gcj = wgs84_to_gcj02(lng, lat)
    return [float(lng * 2.0 - gcj[0]), float(lat * 2.0 - gcj[1])]


def normalize_coord_input(value):
    if isinstance(value, dict):
        lng = value.get("lng", value.get("lon", value.get("x")))
        lat = value.get("lat", value.get("y"))
        if lng is None or lat is None:
            return None
        return [float(lng), float(lat)]
    if isinstance(value, list) and len(value) == 2:
        return [float(value[0]), float(value[1])]
    return None


def normalize_fence_path(path, coord_sys="preview", dem_dataset=None):
    """Normalize fence/path coordinates to preview-normalized space [0,1].

    Requires *dem_dataset* to be passed explicitly so this module stays
    free of heavy global imports.
    """
    if not isinstance(path, list) or dem_dataset is None:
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
            normalized.append(dem_dataset.wgs84_to_preview(wgs84[0], wgs84[1]))
        else:
            normalized.append(dem_dataset.wgs84_to_preview(parsed[0], parsed[1]))
    return normalized
