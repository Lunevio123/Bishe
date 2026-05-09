"""Hazard overlay generation from DEM slope, wetness and ridge exposure."""

import math

import numpy as np

from config import HAZARD_KIND_TEXT
from utils.geo import clamp, neighborhood_stack, normalize


class HazardOverlay:
    def __init__(self, dem_dataset):
        self.dem_dataset = dem_dataset
        self.zones = []
        self._build()

    @staticmethod
    def _irregular_polygon(cx, cy, half_w, half_h, angle_rad, skew=0.18):
        base = [
            (-1.0, -0.72),
            (-0.34, -1.0),
            (0.46, -0.86),
            (1.0, -0.16),
            (0.86, 0.88),
            (0.06, 1.0),
            (-0.78, 0.72),
            (-1.0, 0.06),
        ]
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)
        points = []
        for idx, (dx, dy) in enumerate(base):
            jitter = 1.0 + math.sin((idx + 1) * 1.37 + cx * 7.0 + cy * 5.0) * skew
            px = dx * half_w * jitter
            py = dy * half_h * jitter
            rx = px * cos_a - py * sin_a
            ry = px * sin_a + py * cos_a
            points.append([round(clamp(cx + rx, 0.0, 1.0), 6), round(clamp(cy + ry, 0.0, 1.0), 6)])
        return points

    def _build(self):
        self.dem_dataset.ensure_data_loaded()
        preview = self.dem_dataset.preview_dimensions()
        rows = min(220, preview["height"])
        cols = min(220, preview["width"])
        src_rows = np.linspace(0, self.dem_dataset.height - 1, rows).round().astype(int)
        src_cols = np.linspace(0, self.dem_dataset.width - 1, cols).round().astype(int)
        elevation = self.dem_dataset.data[np.ix_(src_rows, src_cols)].astype(np.float32)
        invalid = self.dem_dataset.invalid_mask[np.ix_(src_rows, src_cols)]
        finite = elevation[~invalid]
        fill = float(np.median(finite)) if finite.size else 0.0
        filled = np.where(invalid, fill, elevation)

        cell_x = self.dem_dataset.pixel_size_m["x"] * max(self.dem_dataset.width / cols, 1)
        cell_y = self.dem_dataset.pixel_size_m["y"] * max(self.dem_dataset.height / rows, 1)
        grad_y, grad_x = np.gradient(filled, cell_y, cell_x)
        slope_deg = np.degrees(np.arctan(np.hypot(grad_x, grad_y)))

        local_stack = neighborhood_stack(filled)
        local_mean = np.mean(local_stack, axis=0)
        local_min = np.min(local_stack, axis=0)
        local_max = np.max(local_stack, axis=0)
        relief_m = local_max - local_min
        wetness = normalize(np.clip(local_mean - filled, 0.0, None) * 0.8 + normalize(relief_m) * 18.0 + np.clip(10.0 - slope_deg, 0.0, 10.0))
        exposure = normalize(np.clip(filled - local_mean, 0.0, None) + np.clip(slope_deg - 15.0, 0.0, 25.0))

        block = 12
        zones = []
        for row in range(0, rows - block, block):
            for col in range(0, cols - block, block):
                r1 = row + block
                c1 = col + block
                mask = invalid[row:r1, col:c1]
                if float(np.mean(mask)) > 0.35:
                    continue

                slope_score = float(np.mean(slope_deg[row:r1, col:c1]))
                wet_score = float(np.mean(wetness[row:r1, col:c1]))
                ridge_score = float(np.mean(exposure[row:r1, col:c1]))

                kind = None
                severity = 0.0
                if slope_score > 24.0:
                    kind = "slope"
                    severity = normalize(np.array([slope_score]), 18.0, 35.0)[0]
                if wet_score > 0.62 and wet_score > severity:
                    kind = "wet"
                    severity = wet_score
                if ridge_score > 0.68 and ridge_score > severity:
                    kind = "ridge"
                    severity = ridge_score

                if kind is None or severity < 0.58:
                    continue

                nx0 = col / cols
                ny0 = row / rows
                nx1 = c1 / cols
                ny1 = r1 / rows
                cx = (nx0 + nx1) / 2
                cy = (ny0 + ny1) / 2
                grad_x_mean = float(np.mean(grad_x[row:r1, col:c1]))
                grad_y_mean = float(np.mean(grad_y[row:r1, col:c1]))
                gradient_angle = math.atan2(grad_y_mean, grad_x_mean + 1e-9)
                ridge_angle = gradient_angle + math.pi / 2.0
                if kind == "wet":
                    angle = ridge_angle
                    half_w = (nx1 - nx0) * (0.95 + severity * 0.9)
                    half_h = (ny1 - ny0) * (0.52 + severity * 0.28)
                elif kind == "ridge":
                    angle = ridge_angle
                    half_w = (nx1 - nx0) * (0.78 + severity * 0.56)
                    half_h = (ny1 - ny0) * (0.42 + severity * 0.2)
                else:
                    angle = gradient_angle
                    half_w = (nx1 - nx0) * (0.72 + severity * 0.42)
                    half_h = (ny1 - ny0) * (0.58 + severity * 0.24)

                polygon = self._irregular_polygon(cx, cy, half_w, half_h, angle, 0.16 if kind == "wet" else 0.11)
                zones.append(
                    {
                        "kind": kind,
                        "label": HAZARD_KIND_TEXT[kind],
                        "severity": round(float(severity), 3),
                        "path": polygon,
                        "anchor": [round(cx, 6), round(cy, 6)],
                    }
                )

        zones.sort(key=lambda item: item["severity"], reverse=True)
        selected = []
        for zone in zones:
            overlap = False
            ax, ay = zone["anchor"]
            for existing in selected:
                bx, by = existing["anchor"]
                if abs(ax - bx) < 0.08 and abs(ay - by) < 0.08:
                    overlap = True
                    break
            if not overlap:
                selected.append(zone)
            if len(selected) >= 18:
                break
        self.zones = selected
