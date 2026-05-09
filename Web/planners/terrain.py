"""Terrain planner: builds cost maps from DEM, roads, surface layers and registry.HAZARDS."""

import math
from dataclasses import dataclass

import numpy as np

from config import BRIDGE_ROAD_THRESHOLD, DEFAULT_ALGORITHM, DEFAULT_GRID_SIZE, NEIGHBORS, TASK_MODE_PRESETS
import registry
from utils.geo import clamp, neighborhood_stack, normalize


@dataclass
class PlannerOptions:
    algorithm: str = DEFAULT_ALGORITHM
    grid_size: int = DEFAULT_GRID_SIZE
    task_mode: str = "hiking"


@dataclass
class TerrainPlanner:
    elevation: np.ndarray
    invalid: np.ndarray
    lng_grid: np.ndarray
    lat_grid: np.ndarray
    start_wgs84: list
    goal_wgs84: list

    def __post_init__(self):
        self.grid_size = int(self.elevation.shape[0])
        self.center_lat = float(np.mean(self.lat_grid))
        self.m_per_deg_lat = 111320.0
        self.m_per_deg_lng = max(111320.0 * math.cos(math.radians(self.center_lat)), 1e-6)

        self.local_x = (self.lng_grid - self.start_wgs84[0]) * self.m_per_deg_lng
        self.local_y = (self.lat_grid - self.start_wgs84[1]) * self.m_per_deg_lat
        self.cell_size_x = float(np.mean(np.abs(np.diff(self.local_x[0])))) if self.grid_size > 1 else 1.0
        self.cell_size_y = float(np.mean(np.abs(np.diff(self.local_y[:, 0])))) if self.grid_size > 1 else 1.0
        self.cell_size_m = math.sqrt(max(self.cell_size_x * self.cell_size_y, 1e-6))

        finite = self.elevation[~self.invalid]
        fill_value = float(np.median(finite)) if finite.size else 0.0
        self.filled_elevation = np.where(self.invalid, fill_value, self.elevation)

        grad_y, grad_x = np.gradient(self.filled_elevation, self.cell_size_y, self.cell_size_x)
        self.slope_deg = np.degrees(np.arctan(np.hypot(grad_x, grad_y)))

        local_stack = neighborhood_stack(self.filled_elevation)
        self.local_mean = np.mean(local_stack, axis=0)
        self.local_min = np.min(local_stack, axis=0)
        self.local_max = np.max(local_stack, axis=0)
        self.relief_m = self.local_max - self.local_min
        self.roughness = np.mean(np.abs(local_stack - self.filled_elevation), axis=0)
        self.valley_depth = np.clip(self.local_mean - self.filled_elevation, 0.0, None)
        self.ridge_exposure = np.clip(self.filled_elevation - self.local_mean, 0.0, None)

        self.wetness = normalize(self.valley_depth * 0.75 + normalize(self.relief_m) * 18.0 + np.clip(10.0 - self.slope_deg, 0.0, 10.0))
        self.ruggedness = normalize(self.roughness + self.relief_m * 0.35)
        self.exposure = normalize(self.ridge_exposure + np.clip(self.slope_deg - 15.0, 0.0, 25.0))
        self.road_bonus = registry.ROAD_NETWORK.raster_bonus(self.lng_grid, self.lat_grid, self.cell_size_m) if registry.ROAD_NETWORK else np.zeros_like(self.filled_elevation, dtype=np.float32)
        surface = registry.SURFACE_LAYER.raster_cost(self.lng_grid, self.lat_grid, self.cell_size_m) if registry.SURFACE_LAYER else None
        self.surface_factor = surface["factor"] if surface else np.ones_like(self.filled_elevation, dtype=np.float32)
        self.surface_blocked = surface["blocked"] if surface else np.zeros_like(self.filled_elevation, dtype=bool)
        self.water_barrier = surface["water_barrier"] if surface else np.zeros_like(self.filled_elevation, dtype=bool)
        self.surface_support = surface["support"] if surface else np.zeros_like(self.filled_elevation, dtype=np.float32)
        self.surface_counts = surface["counts"] if surface else {}
        self.bridge_cells = self.water_barrier & (self.road_bonus >= BRIDGE_ROAD_THRESHOLD)
        self.effective_surface_blocked = self.surface_blocked & (~self.water_barrier | (self.road_bonus < BRIDGE_ROAD_THRESHOLD))
        self.persisted_zone_risk = self._build_persisted_zone_risk()
        self.persisted_zone_blocked = self._build_persisted_zone_blocked()
        self.hazard_risk = np.maximum(self._build_hazard_risk(), self.persisted_zone_risk)
        self.terrain_factor = None
        self.risk_factor = None
        self.rescue_factor = None
        self.road_factor = None
        self.passability = self._build_passability()
        self.blocked = self.invalid.copy()
        self.blocked |= self.effective_surface_blocked
        self.blocked |= self.persisted_zone_blocked
        self.blocked |= self.slope_deg > 45.0
        self.blocked |= (self.wetness > 0.74) & (self.road_bonus < 0.72)
        self.blocked |= (self.wetness > 0.88) & (self.slope_deg < 22.0)
        self.blocked |= (self.exposure > 0.9) & (self.slope_deg > 34.0)
        self.blocked |= (self.hazard_risk > 0.92) & (~self.bridge_cells)

        self.start_cell = self.snap_to_open(self.lnglat_to_cell(self.start_wgs84))
        self.goal_cell = self.snap_to_open(self.lnglat_to_cell(self.goal_wgs84))
        self.blocked[self.start_cell] = False
        self.blocked[self.goal_cell] = False

    def _build_passability(self):
        slope_term = normalize(self.slope_deg, 0.0, 36.0)
        relief_term = normalize(self.relief_m)
        rough_term = normalize(self.roughness)
        surface_term = normalize(self.surface_factor, 1.0, 7.5)
        passability = 1.0 - (0.40 * slope_term + 0.22 * relief_term + 0.20 * rough_term + 0.28 * self.wetness + 0.12 * self.exposure + 0.30 * surface_term)
        passability += self.road_bonus * 0.32
        passability -= self.hazard_risk * 0.5
        passability[self.effective_surface_blocked] = 0.0
        passability[self.bridge_cells] = np.maximum(passability[self.bridge_cells], 0.55)
        passability[self.invalid] = 0.0
        return np.clip(passability, 0.0, 1.0)

    def _build_hazard_risk(self):
        risk = np.zeros_like(self.filled_elevation, dtype=np.float32)
        if not registry.HAZARDS:
            return risk

        bounds = registry.DEM_DATASET.bounds_wgs84
        nx = (self.lng_grid - bounds[0]) / max(bounds[2] - bounds[0], 1e-9)
        ny = (bounds[3] - self.lat_grid) / max(bounds[3] - bounds[1], 1e-9)
        for zone in registry.HAZARDS.zones:
            xs = [point[0] for point in zone["path"]]
            ys = [point[1] for point in zone["path"]]
            mask = (nx >= min(xs)) & (nx <= max(xs)) & (ny >= min(ys)) & (ny <= max(ys))
            risk[mask] = np.maximum(risk[mask], float(zone["severity"]))
        return risk

    def _build_persisted_zone_risk(self):
        from services.track import list_zone_layers

        risk = np.zeros_like(self.filled_elevation, dtype=np.float32)
        for zone in list_zone_layers():
            if zone["kind"] != "danger":
                continue
            xs = [point[0] for point in zone["path"]]
            ys = [point[1] for point in zone["path"]]
            nx = (self.lng_grid - registry.DEM_DATASET.bounds_wgs84[0]) / max(registry.DEM_DATASET.bounds_wgs84[2] - registry.DEM_DATASET.bounds_wgs84[0], 1e-9)
            ny = (registry.DEM_DATASET.bounds_wgs84[3] - self.lat_grid) / max(registry.DEM_DATASET.bounds_wgs84[3] - registry.DEM_DATASET.bounds_wgs84[1], 1e-9)
            mask = (nx >= min(xs)) & (nx <= max(xs)) & (ny >= min(ys)) & (ny <= max(ys))
            risk[mask] = np.maximum(risk[mask], float(zone["severity"]))
        return risk

    def _build_persisted_zone_blocked(self):
        from services.track import list_zone_layers

        blocked = np.zeros_like(self.filled_elevation, dtype=bool)
        for zone in list_zone_layers():
            if zone["kind"] != "closure":
                continue
            xs = [point[0] for point in zone["path"]]
            ys = [point[1] for point in zone["path"]]
            nx = (self.lng_grid - registry.DEM_DATASET.bounds_wgs84[0]) / max(registry.DEM_DATASET.bounds_wgs84[2] - registry.DEM_DATASET.bounds_wgs84[0], 1e-9)
            ny = (registry.DEM_DATASET.bounds_wgs84[3] - self.lat_grid) / max(registry.DEM_DATASET.bounds_wgs84[3] - registry.DEM_DATASET.bounds_wgs84[1], 1e-9)
            mask = (nx >= min(xs)) & (nx <= max(xs)) & (ny >= min(ys)) & (ny <= max(ys))
            blocked[mask] = True
        return blocked

    def valid_cell(self, cell):
        row, col = cell
        return 0 <= row < self.grid_size and 0 <= col < self.grid_size

    def lnglat_to_cell(self, lnglat):
        lng, lat = lnglat
        row = int(np.argmin(np.abs(self.lat_grid[:, 0] - lat)))
        col = int(np.argmin(np.abs(self.lng_grid[0] - lng)))
        return row, col

    def cell_to_wgs84(self, cell):
        row, col = cell
        return [float(self.lng_grid[row, col]), float(self.lat_grid[row, col])]

    def distance_cells_m(self, cell_a, cell_b):
        ax = self.local_x[cell_a]
        ay = self.local_y[cell_a]
        bx = self.local_x[cell_b]
        by = self.local_y[cell_b]
        return float(math.hypot(ax - bx, ay - by))

    def snap_to_open(self, cell):
        if self.valid_cell(cell) and not self.blocked[cell]:
            return cell
        best = cell
        best_score = float("inf")
        for radius in range(1, 10):
            for dr in range(-radius, radius + 1):
                for dc in range(-radius, radius + 1):
                    candidate = (cell[0] + dr, cell[1] + dc)
                    if not self.valid_cell(candidate) or self.blocked[candidate]:
                        continue
                    score = abs(dr) + abs(dc)
                    if score < best_score:
                        best = candidate
                        best_score = score
            if best_score < float("inf"):
                break
        return best

    def build_cost_map(self, task_mode="hiking"):
        mode = TASK_MODE_PRESETS.get(task_mode, TASK_MODE_PRESETS["hiking"])
        slope_factor = np.select(
            [
                self.slope_deg < 8.0,
                self.slope_deg < 15.0,
                self.slope_deg < 25.0,
                self.slope_deg < 35.0,
            ],
            [1.05, 1.35, 2.0, 4.5],
            default=9.0,
        ).astype(np.float32)
        relief_factor = 1.0 + normalize(self.relief_m) * 1.15 + normalize(self.roughness) * 0.85
        self.terrain_factor = np.clip(slope_factor * relief_factor * mode["terrain"], 1.0, 16.0).astype(np.float32)

        no_road_penalty = 4.8 * mode["offroad_penalty"]
        self.road_factor = np.where(
            self.road_bonus >= 0.9,
            0.72 * mode["road_bias"],
            np.where(
                self.road_bonus >= 0.8,
                0.95 * mode["road_bias"],
                np.where(self.road_bonus >= 0.65, 1.25 * mode["road_bias"], no_road_penalty),
            ),
        ).astype(np.float32)

        self.risk_factor = (
            1.0
            + (self.wetness * 3.8 + np.square(self.wetness) * 2.4 + self.exposure * 0.85 + self.hazard_risk * 6.0)
            * mode["risk"]
        ).astype(np.float32)
        self.rescue_factor = np.where(
            self.road_bonus >= 0.75,
            1.15,
            np.where(self.slope_deg < 15.0, 1.55, np.where(self.slope_deg < 25.0, 2.05, 3.2)),
        ).astype(np.float32) * mode["rescue"]

        mode_blocked = ((self.wetness > mode["wet_block"]) & (self.road_bonus < 0.74)) | (self.hazard_risk > mode["hazard_block"])
        if "max_slope" in mode:
            mode_blocked |= self.slope_deg > mode["max_slope"]
        mode_blocked &= ~self.bridge_cells
        mode_blocked[self.start_cell] = False
        mode_blocked[self.goal_cell] = False

        self.road_factor[self.bridge_cells] = np.minimum(self.road_factor[self.bridge_cells], 0.58)
        self.risk_factor[self.bridge_cells] = np.minimum(self.risk_factor[self.bridge_cells], 1.45)
        self.rescue_factor[self.bridge_cells] = np.minimum(self.rescue_factor[self.bridge_cells], 1.05)

        cost_map = self.road_factor * self.terrain_factor * self.risk_factor * self.rescue_factor * self.surface_factor * mode["distance"]
        cost_map[self.blocked] = 1e9
        cost_map[mode_blocked] = 1e9
        return np.clip(cost_map, 0.8, 1e9).astype(np.float32)
