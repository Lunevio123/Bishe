"""Path-finding algorithms: Rescue Theta*, Weighted A*, smoothing, and alternates."""

import base64
import io
import math
import random
from heapq import heappop, heappush

import numpy as np
from PIL import Image

from config import NEIGHBORS, TASK_MODE_PRESETS
import registry
from utils.coords import wgs84_to_gcj02
from utils.geo import line_cells, path_distance_from_points


def segment_cost(planner, cost_map, cells):
    if len(cells) < 2:
        return 0.0
    total = 0.0
    for idx in range(len(cells) - 1):
        current = cells[idx]
        neighbor = cells[idx + 1]
        step_distance = planner.distance_cells_m(current, neighbor)
        total += step_distance * (cost_map[current] + cost_map[neighbor]) / 2.0
    return total


def line_of_sight(planner, start, goal):
    cells = line_cells(start, goal)
    for cell in cells:
        if not planner.valid_cell(cell) or planner.blocked[cell]:
            return False
    slope_samples = [planner.slope_deg[cell] for cell in cells]
    wet_samples = [planner.wetness[cell] for cell in cells]
    hazard_samples = [planner.hazard_risk[cell] for cell in cells]
    bridge_crossing = any(planner.bridge_cells[cell] for cell in cells)
    wet_limit = 0.9 if bridge_crossing else 0.58
    hazard_limit = 0.76 if bridge_crossing else 0.3
    slope_limit = 42.0 if bridge_crossing else 38.0
    return max(slope_samples) < slope_limit and max(wet_samples) < wet_limit and max(hazard_samples) < hazard_limit


def reconstruct_path(parent, current):
    path = [current]
    while current in parent:
        current = parent[current]
        path.append(current)
    return list(reversed(path))


def heuristic(planner, current, goal):
    return planner.distance_cells_m(current, goal)


def run_weighted_astar(planner, cost_map, start, goal):
    open_heap = [(0.0, start)]
    parent = {}
    g_score = {start: 0.0}
    closed = set()
    expanded = 0

    while open_heap:
        _, current = heappop(open_heap)
        if current in closed:
            continue
        if current == goal:
            return reconstruct_path(parent, current), expanded

        closed.add(current)
        expanded += 1

        for dr, dc, distance_scale in NEIGHBORS:
            neighbor = (current[0] + dr, current[1] + dc)
            if not planner.valid_cell(neighbor) or planner.blocked[neighbor]:
                continue
            step = planner.cell_size_m * distance_scale
            travel = step * (cost_map[current] + cost_map[neighbor]) / 2.0
            tentative = g_score[current] + travel
            if tentative >= g_score.get(neighbor, float("inf")):
                continue
            parent[neighbor] = current
            g_score[neighbor] = tentative
            f_score = tentative + heuristic(planner, neighbor, goal) * 1.25
            heappush(open_heap, (f_score, neighbor))

    return [], expanded


def run_rescue_theta(planner, cost_map, start, goal):
    open_heap = [(0.0, start)]
    parent = {start: start}
    g_score = {start: 0.0}
    closed = set()
    expanded = 0

    while open_heap:
        _, current = heappop(open_heap)
        if current in closed:
            continue
        if current == goal:
            path = reconstruct_path({k: v for k, v in parent.items() if k != start}, current)
            return path, expanded

        closed.add(current)
        expanded += 1

        for dr, dc, distance_scale in NEIGHBORS:
            neighbor = (current[0] + dr, current[1] + dc)
            if not planner.valid_cell(neighbor) or planner.blocked[neighbor]:
                continue

            candidate_parent = current
            candidate_cells = line_cells(current, neighbor)
            tentative = g_score[current] + segment_cost(planner, cost_map, candidate_cells)

            parent_of_current = parent.get(current, current)
            if parent_of_current != current and line_of_sight(planner, parent_of_current, neighbor):
                theta_cells = line_cells(parent_of_current, neighbor)
                theta_cost = g_score[parent_of_current] + segment_cost(planner, cost_map, theta_cells)
                if theta_cost < tentative:
                    tentative = theta_cost
                    candidate_parent = parent_of_current

            if tentative >= g_score.get(neighbor, float("inf")):
                continue

            parent[neighbor] = candidate_parent
            g_score[neighbor] = tentative
            f_score = tentative + heuristic(planner, neighbor, goal)
            heappush(open_heap, (f_score, neighbor))

    return [], expanded


def analyze_path(planner, raw_path, display_path, wgs84_path, expanded_nodes, algorithm, task_mode):
    elevations = [float(planner.filled_elevation[cell]) for cell in raw_path]
    slopes = [float(planner.slope_deg[cell]) for cell in raw_path]
    passability = [float(planner.passability[cell]) for cell in raw_path]
    wetness = [float(planner.wetness[cell]) for cell in raw_path]
    road_support = [float(planner.road_bonus[cell]) for cell in raw_path]
    surface_factor = [float(planner.surface_factor[cell]) for cell in raw_path]
    water_cells = [cell for cell in raw_path if planner.water_barrier[cell]]
    bridge_cells = [cell for cell in raw_path if planner.bridge_cells[cell]]

    elevation_gain = 0.0
    for idx in range(len(elevations) - 1):
        elevation_gain += max(0.0, elevations[idx + 1] - elevations[idx])

    distance_m = path_distance_from_points(wgs84_path)
    avg_passability = float(np.mean(passability)) if passability else 0.0
    avg_wetness = float(np.mean(wetness)) if wetness else 0.0
    rescue_hours = distance_m / 1000.0 / 3.0 + elevation_gain / 480.0 + avg_wetness * 0.6

    return {
        "distance_km": round(distance_m / 1000.0, 3),
        "distance_m": round(distance_m, 1),
        "elevation_gain_m": round(elevation_gain, 1),
        "max_slope_deg": round(max(slopes) if slopes else 0.0, 1),
        "avg_passability": round(avg_passability, 3),
        "avg_wetness": round(avg_wetness, 3),
        "road_support": round(float(np.mean(road_support)) if road_support else 0.0, 3),
        "surface_factor": round(float(np.mean(surface_factor)) if surface_factor else 1.0, 3),
        "water_barrier_steps": len(water_cells),
        "bridge_steps": len(bridge_cells),
        "non_bridge_water_steps": max(0, len(water_cells) - len(bridge_cells)),
        "estimated_time_min": int(round(rescue_hours * 60.0)),
        "expanded_nodes": expanded_nodes,
        "path_points": len(display_path),
        "algorithm_label": "Rescue Theta*" if algorithm == "rescue_theta" else "Weighted Terrain A*",
        "task_mode": task_mode,
        "task_mode_label": TASK_MODE_PRESETS.get(task_mode, TASK_MODE_PRESETS["hiking"])["label"],
    }


def classify_segment(avg_cost, max_slope, avg_road, avg_wetness):
    if max_slope >= 28.0 or avg_cost >= 24.0 or avg_wetness >= 0.76:
        return "hard"
    if max_slope >= 16.0 or avg_cost >= 10.0 or avg_road < 0.35:
        return "medium"
    return "easy"


def segment_reason(max_slope, avg_road, avg_wetness, avg_hazard, avg_cost):
    reasons = []
    if avg_road >= 0.75:
        reasons.append("依托道路/步道")
    else:
        reasons.append("越野通行")
    if max_slope >= 25.0:
        reasons.append("陡坡")
    elif max_slope >= 15.0:
        reasons.append("中坡")
    if avg_wetness >= 0.65:
        reasons.append("湿滑沟谷")
    if avg_hazard >= 0.45:
        reasons.append("危险区")
    if avg_cost >= 18.0:
        reasons.append("综合代价高")
    return "、".join(reasons[:3])


def build_route_segments(planner, cost_map, display_path):
    segments = []
    worst = None
    worst_score = -1.0

    for idx in range(len(display_path) - 1):
        start = display_path[idx]
        end = display_path[idx + 1]
        cells = line_cells(start, end)
        valid_cells = [cell for cell in cells if planner.valid_cell(cell)]
        if not valid_cells:
            continue

        costs = [float(cost_map[cell]) for cell in valid_cells if cost_map[cell] < 1e8]
        slopes = [float(planner.slope_deg[cell]) for cell in valid_cells]
        roads = [float(planner.road_bonus[cell]) for cell in valid_cells]
        wetness = [float(planner.wetness[cell]) for cell in valid_cells]
        hazards = [float(planner.hazard_risk[cell]) for cell in valid_cells]
        surfaces = [float(planner.surface_factor[cell]) for cell in valid_cells]
        if not costs:
            continue

        avg_cost = float(np.mean(costs))
        max_slope = float(max(slopes))
        avg_road = float(np.mean(roads))
        avg_wetness = float(np.mean(wetness))
        avg_hazard = float(np.mean(hazards))
        avg_surface = float(np.mean(surfaces))
        difficulty = classify_segment(avg_cost + avg_hazard * 8.0, max_slope, avg_road, avg_wetness)
        reason = segment_reason(max_slope, avg_road, avg_wetness, avg_hazard, avg_cost)

        segment = {
            "from": registry.DEM_DATASET.wgs84_to_preview(*planner.cell_to_wgs84(start)),
            "to": registry.DEM_DATASET.wgs84_to_preview(*planner.cell_to_wgs84(end)),
            "difficulty": difficulty,
            "avgCost": round(avg_cost, 2),
            "maxSlope": round(max_slope, 1),
            "roadSupport": round(avg_road, 3),
            "hazardRisk": round(avg_hazard, 3),
            "surfaceFactor": round(avg_surface, 3),
            "reason": reason,
        }
        segments.append(segment)

        score = avg_cost + max_slope * 0.35 + avg_wetness * 8.0 - avg_road * 3.0
        if score > worst_score:
            mid = valid_cells[len(valid_cells) // 2]
            worst_score = score
            worst = {
                "point": registry.DEM_DATASET.wgs84_to_preview(*planner.cell_to_wgs84(mid)),
                "difficulty": difficulty,
                "reason": reason,
                "maxSlope": round(max_slope, 1),
                "avgCost": round(avg_cost, 2),
            }

    return segments, worst


def decimate_path(path, max_points=160):
    if len(path) <= max_points:
        return path
    stride = max(1, math.ceil(len(path) / max_points))
    reduced = [path[0]]
    for idx in range(stride, len(path) - 1, stride):
        reduced.append(path[idx])
    if reduced[-1] != path[-1]:
        reduced.append(path[-1])
    return reduced


def smooth_segment_clear(planner, start, goal):
    cells = line_cells(start, goal)
    for cell in cells:
        if not planner.valid_cell(cell) or planner.blocked[cell]:
            return False
    if not cells:
        return False
    slopes = [planner.slope_deg[cell] for cell in cells]
    wetness = [planner.wetness[cell] for cell in cells]
    hazards = [planner.hazard_risk[cell] for cell in cells]
    bridge_crossing = any(planner.bridge_cells[cell] for cell in cells)
    wet_limit = 0.94 if bridge_crossing else 0.82
    hazard_limit = 0.82 if bridge_crossing else 0.72
    slope_limit = 46.0 if bridge_crossing else 42.0
    return max(slopes) < slope_limit and max(wetness) < wet_limit and max(hazards) < hazard_limit


def smooth_path_cells(planner, path, max_span=72):
    if len(path) <= 2:
        return path

    smoothed = [path[0]]
    current_idx = 0
    last_idx = len(path) - 1
    while current_idx < last_idx:
        best_idx = current_idx + 1
        upper_idx = min(last_idx, current_idx + max_span)
        for candidate_idx in range(upper_idx, current_idx, -1):
            if smooth_segment_clear(planner, path[current_idx], path[candidate_idx]):
                best_idx = candidate_idx
                break
        smoothed.append(path[best_idx])
        current_idx = best_idx

    return smoothed


def route_difference_ratio(path_a, path_b):
    if not path_a or not path_b:
        return 1.0
    set_a = set(path_a)
    set_b = set(path_b)
    overlap = len(set_a & set_b)
    return 1.0 - overlap / max(min(len(set_a), len(set_b)), 1)


def penalize_route(cost_map, route, strength=1.4, radius=3):
    penalized = cost_map.copy()
    for row, col in route:
        row0 = max(0, row - radius)
        row1 = min(cost_map.shape[0], row + radius + 1)
        col0 = max(0, col - radius)
        col1 = min(cost_map.shape[1], col + radius + 1)
        penalized[row0:row1, col0:col1] *= strength
    return penalized


def scalar_overlay_data_uri(values, invalid, low=None, high=None, invert=False):
    finite = values[np.isfinite(values) & ~invalid]
    if finite.size == 0:
        norm = np.zeros_like(values, dtype=np.float32)
    else:
        if low is None:
            low = float(np.percentile(finite, 5.0))
        if high is None:
            high = float(np.percentile(finite, 95.0))
        norm = np.clip((values - low) / max(high - low, 1e-6), 0.0, 1.0).astype(np.float32)
    norm = np.where(np.isfinite(norm), norm, 0.0)
    if invert:
        norm = 1.0 - norm

    red = np.clip(42 + norm * 210, 0, 255)
    green = np.clip(210 - np.abs(norm - 0.35) * 260, 46, 230)
    blue = np.clip(76 - norm * 42, 26, 120)
    alpha = np.where(invalid, 0, 138).astype(np.uint8)
    rgba = np.stack([red, green, blue, alpha], axis=2).astype(np.uint8)
    image = Image.fromarray(rgba, mode="RGBA")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def build_cost_layer_payload(planner, cost_map, bounds_preview):
    visible_cost = np.where(cost_map >= 1e8, np.nan, np.log1p(cost_map))
    return {
        "boundsPreview": bounds_preview,
        "images": {
            "slope": scalar_overlay_data_uri(planner.slope_deg, planner.invalid, 0.0, 42.0),
            "traversability": scalar_overlay_data_uri(planner.passability, planner.invalid, 0.0, 1.0, invert=True),
            "surface": scalar_overlay_data_uri(planner.surface_factor, planner.invalid, 1.0, 8.0),
            "cost": scalar_overlay_data_uri(visible_cost, planner.invalid | planner.blocked),
        },
        "stats": {
            "avgSurfaceFactor": round(float(np.mean(planner.surface_factor[~planner.invalid])), 3),
            "blockedCells": int(np.sum(cost_map >= 1e8)),
            "surfaceBlockedCells": int(np.sum(planner.effective_surface_blocked)),
            "waterBarrierCells": int(np.sum(planner.water_barrier)),
            "bridgeCells": int(np.sum(planner.bridge_cells)),
            "steepCells": int(np.sum(planner.slope_deg > 35.0)),
            "wetCells": int(np.sum(planner.wetness > 0.7)),
            "topSurfaceClasses": sorted(planner.surface_counts.items(), key=lambda item: item[1], reverse=True)[:6],
        },
    }


def try_bridge_route(planner, cost_map, solver, start, goal):
    bridge_candidates = np.argwhere(planner.bridge_cells)
    if bridge_candidates.size == 0:
        return [], 0

    scored = []
    for row, col in bridge_candidates:
        cell = (int(row), int(col))
        score = planner.distance_cells_m(start, cell) + planner.distance_cells_m(cell, goal)
        scored.append((score, cell))
    scored.sort(key=lambda item: item[0])

    best_path = []
    best_expanded = 0
    best_score = float("inf")
    for _, bridge_cell in scored[:14]:
        left_path, left_expanded = solver(planner, cost_map, start, bridge_cell)
        if not left_path:
            continue
        right_path, right_expanded = solver(planner, cost_map, bridge_cell, goal)
        if not right_path:
            continue
        merged = left_path + right_path[1:]
        merged_score = path_distance_from_points([planner.cell_to_wgs84(cell) for cell in merged])
        if merged_score < best_score:
            best_score = merged_score
            best_path = merged
            best_expanded = left_expanded + right_expanded

    return best_path, best_expanded


def emergency_bridge_fallback_path(planner, start, goal):
    bridge_candidates = np.argwhere(planner.bridge_cells)
    if bridge_candidates.size:
        scored = []
        for row, col in bridge_candidates:
            cell = (int(row), int(col))
            score = planner.distance_cells_m(start, cell) + planner.distance_cells_m(cell, goal)
            scored.append((score, cell))
        scored.sort(key=lambda item: item[0])
        best_bridge = scored[0][1]
        return line_cells(start, best_bridge) + line_cells(best_bridge, goal)[1:]
    return line_cells(start, goal)


def plan_path(planner, options, bounds_preview=None):
    # Safety-first planning can still fail in dense water/risk corridors.
    # We therefore try the preferred mode first, then widen to softer fallbacks,
    # and finally fall back to a bridge/emergency path so the platform can
    # always present an actionable route candidate during rescue dispatch.
    fallback_modes = [options.task_mode]
    if options.task_mode == "safety":
        fallback_modes.extend(["hiking", "speed"])
    elif options.task_mode == "hiking":
        fallback_modes.append("speed")

    alt_algorithm = "weighted_astar" if options.algorithm == "rescue_theta" else "rescue_theta"
    attempt_pairs = []
    for mode in fallback_modes:
        attempt_pairs.append((mode, options.algorithm))
        attempt_pairs.append((mode, alt_algorithm))

    cost_map = None
    solver = None
    primary_raw = []
    primary_expanded = 0
    resolved_algorithm = options.algorithm
    resolved_task_mode = options.task_mode
    seen_attempts = set()
    for mode, algorithm in attempt_pairs:
        key = (mode, algorithm)
        if key in seen_attempts:
            continue
        seen_attempts.add(key)
        candidate_cost_map = planner.build_cost_map(mode)
        candidate_solver = run_weighted_astar if algorithm == "weighted_astar" else run_rescue_theta
        candidate_raw, candidate_expanded = candidate_solver(planner, candidate_cost_map, planner.start_cell, planner.goal_cell)
        if not candidate_raw:
            candidate_raw, candidate_expanded = try_bridge_route(planner, candidate_cost_map, candidate_solver, planner.start_cell, planner.goal_cell)
        if candidate_raw:
            cost_map = candidate_cost_map
            solver = candidate_solver
            primary_raw = candidate_raw
            primary_expanded = candidate_expanded
            resolved_algorithm = algorithm
            resolved_task_mode = mode
            break

    routes = []
    if not primary_raw:
        cost_map = planner.build_cost_map("speed")
        solver = run_weighted_astar
        resolved_algorithm = "weighted_astar"
        resolved_task_mode = "speed"
        primary_raw = emergency_bridge_fallback_path(planner, planner.start_cell, planner.goal_cell)
        primary_expanded = 0

    def build_route_payload(raw_path, expanded_nodes, kind):
        display_path = decimate_path(smooth_path_cells(planner, raw_path))
        wgs84_path = [planner.cell_to_wgs84(cell) for cell in display_path]
        gcj02_path = [wgs84_to_gcj02(point[0], point[1]) for point in wgs84_path]
        preview_path = [registry.DEM_DATASET.wgs84_to_preview(point[0], point[1]) for point in wgs84_path]
        segments, worst_point = build_route_segments(planner, cost_map, display_path)
        summary = analyze_path(planner, raw_path, display_path, wgs84_path, expanded_nodes, resolved_algorithm, resolved_task_mode)
        summary["worst_point"] = worst_point
        return {
            "kind": kind,
            "path": preview_path,
            "pathWgs84": wgs84_path,
            "pathGcj02": gcj02_path,
            "segments": segments,
            "summary": summary,
            "raw": raw_path,
        }

    routes.append(build_route_payload(primary_raw, primary_expanded, "primary"))

    # 备选1：在主路线上加惩罚，引导算法寻找差异路径
    penalized1 = penalize_route(cost_map, primary_raw, strength=1.35, radius=2)
    alt_raw, alt_expanded = solver(planner, penalized1, planner.start_cell, planner.goal_cell)
    if alt_raw and route_difference_ratio(primary_raw, alt_raw) >= 0.12:
        routes.append(build_route_payload(alt_raw, alt_expanded, "alternate_1"))

    # 备选2：同时惩罚主路线和备选1，并尝试换算法以增加差异性
    if len(routes) > 1:
        penalized2 = penalize_route(cost_map, primary_raw, strength=1.28, radius=2)
        penalized2 = penalize_route(penalized2, alt_raw, strength=1.22, radius=2)

        # 先用不同算法尝试，天然增加路线差异
        alt2_solver = run_weighted_astar if resolved_algorithm == "rescue_theta" else run_rescue_theta
        alt2_raw, alt2_expanded = alt2_solver(planner, penalized2, planner.start_cell, planner.goal_cell)

        # 若差异不足，再用同算法兜底
        if not alt2_raw or route_difference_ratio(primary_raw, alt2_raw) < 0.15:
            alt2_raw, alt2_expanded = solver(planner, penalized2, planner.start_cell, planner.goal_cell)

        if alt2_raw and route_difference_ratio(primary_raw, alt2_raw) >= 0.15 and route_difference_ratio(alt_raw, alt2_raw) >= 0.10:
            routes.append(build_route_payload(alt2_raw, alt2_expanded, "alternate_2"))

    primary = routes[0]
    return {
        "path": primary["path"],
        "pathWgs84": primary["pathWgs84"],
        "pathGcj02": primary["pathGcj02"],
        "summary": primary["summary"],
        "routes": [
            {
                "kind": route["kind"],
                "path": route["path"],
                "pathWgs84": route["pathWgs84"],
                "pathGcj02": route["pathGcj02"],
                "segments": route["segments"],
                "summary": route["summary"],
            }
            for route in routes
        ],
        "costLayers": build_cost_layer_payload(planner, cost_map, bounds_preview) if bounds_preview else None,
    }


