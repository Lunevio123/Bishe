"""Generic geospatial utilities."""

import math
import os

import numpy as np

from config import EARTH_RADIUS_M


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


def haversine_m(start, end):
    lng1, lat1 = map(math.radians, start)
    lng2, lat2 = map(math.radians, end)
    d_lng = lng2 - lng1
    d_lat = lat2 - lat1
    a = math.sin(d_lat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def path_distance_from_points(points):
    return sum(haversine_m(points[idx], points[idx + 1]) for idx in range(len(points) - 1))


def safe_percentile(values, q, fallback=0.0):
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return fallback
    return float(np.percentile(finite, q))


def normalize(array, low=None, high=None):
    if low is None:
        low = safe_percentile(array, 5.0)
    if high is None:
        high = safe_percentile(array, 95.0, low + 1.0)
    scale = max(high - low, 1e-6)
    return np.clip((array - low) / scale, 0.0, 1.0)


def neighborhood_stack(array):
    padded = np.pad(array, 1, mode="edge")
    rows, cols = array.shape
    cells = []
    for dr in range(3):
        for dc in range(3):
            cells.append(padded[dr : dr + rows, dc : dc + cols])
    return np.stack(cells, axis=0)


def line_cells(start, goal):
    steps = max(abs(goal[0] - start[0]), abs(goal[1] - start[1]))
    if steps == 0:
        return [start]
    cells = []
    for idx in range(steps + 1):
        ratio = idx / steps
        row = int(round(start[0] + (goal[0] - start[0]) * ratio))
        col = int(round(start[1] + (goal[1] - start[1]) * ratio))
        cell = (row, col)
        if not cells or cells[-1] != cell:
            cells.append(cell)
    return cells


def deg2tile(lng, lat, zoom):
    lat = clamp(lat, -85.05112878, 85.05112878)
    lat_rad = math.radians(lat)
    n = 2 ** zoom
    x = (lng + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def tile2deg(x, y, zoom):
    n = 2 ** zoom
    lng = x / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * y / n)))
    lat = math.degrees(lat_rad)
    return lng, lat


def point_in_ring(lng, lat, ring):
    inside = False
    if len(ring) < 3:
        return False
    prev_lng, prev_lat = ring[-1]
    for curr_lng, curr_lat in ring:
        crosses = (curr_lat > lat) != (prev_lat > lat)
        if crosses:
            test_lng = (prev_lng - curr_lng) * (lat - curr_lat) / max(prev_lat - curr_lat, 1e-12) + curr_lng
            if lng < test_lng:
                inside = not inside
        prev_lng, prev_lat = curr_lng, curr_lat
    return inside


def available_tile_zooms(tile_dir):
    if not os.path.isdir(tile_dir):
        return []
    zooms = []
    for name in os.listdir(tile_dir):
        path = os.path.join(tile_dir, name)
        if os.path.isdir(path) and name.isdigit():
            zooms.append(int(name))
    return sorted(zooms)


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
