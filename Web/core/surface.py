"""Surface cost layer derived from OSM landuse, natural areas, water, buildings."""

import math
import os

import numpy as np
from PIL import Image, ImageDraw

from config import (
    BUILDINGS_PATH,
    LANDUSE_COSTS,
    NATURAL_AREA_COSTS,
    NATURAL_AREAS_PATH,
    SURFACE_BLOCKED_KINDS,
    WATERWAY_COSTS,
    WATERWAYS_PATH,
    WATER_AREA_COSTS,
    WATER_AREAS_PATH,
    LANDUSE_PATH,
)
from utils.geo import haversine_m


class SurfaceCostLayer:
    def __init__(self, dem_dataset):
        self.dem_dataset = dem_dataset
        self.area_features = []
        self.line_features = []
        self._load()

    def _load_area_source(self, shp_path, kind, costs):
        import shapefile

        if not os.path.exists(shp_path):
            return
        bounds = self.dem_dataset.bounds_wgs84
        reader = shapefile.Reader(shp_path, encoding="utf-8")
        fields = [field[0] for field in reader.fields[1:]]
        if "fclass" not in fields:
            return
        class_idx = fields.index("fclass")

        for shape_record in reader.iterShapeRecords():
            sxmin, symin, sxmax, symax = shape_record.shape.bbox
            if sxmax < bounds[0] or sxmin > bounds[2] or symax < bounds[1] or symin > bounds[3]:
                continue

            fclass = str(shape_record.record[class_idx])
            factor = costs.get(fclass)
            if factor is None and kind != "building":
                continue
            if kind == "building":
                fclass = "building"
                factor = 7.5

            parts = list(shape_record.shape.parts) + [len(shape_record.shape.points)]
            rings = []
            for idx in range(len(parts) - 1):
                points = shape_record.shape.points[parts[idx] : parts[idx + 1]]
                if len(points) >= 3:
                    rings.append([[float(x), float(y)] for x, y in points])
            if not rings:
                continue

            self.area_features.append(
                {
                    "kind": kind,
                    "fclass": fclass,
                    "factor": float(factor),
                    "blocked": fclass in SURFACE_BLOCKED_KINDS,
                    "bridgeable": kind == "water",
                    "bbox": [float(sxmin), float(symin), float(sxmax), float(symax)],
                    "rings": rings,
                }
            )

    def _load_line_source(self, shp_path, kind, costs):
        import shapefile

        if not os.path.exists(shp_path):
            return
        bounds = self.dem_dataset.bounds_wgs84
        reader = shapefile.Reader(shp_path, encoding="utf-8")
        fields = [field[0] for field in reader.fields[1:]]
        if "fclass" not in fields:
            return
        class_idx = fields.index("fclass")

        for shape_record in reader.iterShapeRecords():
            sxmin, symin, sxmax, symax = shape_record.shape.bbox
            if sxmax < bounds[0] or sxmin > bounds[2] or symax < bounds[1] or symin > bounds[3]:
                continue

            fclass = str(shape_record.record[class_idx])
            factor = costs.get(fclass)
            if factor is None:
                continue

            parts = list(shape_record.shape.parts) + [len(shape_record.shape.points)]
            segments = []
            for idx in range(len(parts) - 1):
                points = shape_record.shape.points[parts[idx] : parts[idx + 1]]
                if len(points) >= 2:
                    segments.append([[float(x), float(y)] for x, y in points])
            if not segments:
                continue

            self.line_features.append(
                {
                    "kind": kind,
                    "fclass": fclass,
                    "factor": float(factor),
                    "blocked": fclass in SURFACE_BLOCKED_KINDS,
                    "bridgeable": kind == "waterway",
                    "bbox": [float(sxmin), float(symin), float(sxmax), float(symax)],
                    "segments": segments,
                }
            )

    def _load(self):
        self._load_area_source(LANDUSE_PATH, "landuse", LANDUSE_COSTS)
        self._load_area_source(NATURAL_AREAS_PATH, "natural", NATURAL_AREA_COSTS)
        self._load_area_source(WATER_AREAS_PATH, "water", WATER_AREA_COSTS)
        self._load_area_source(BUILDINGS_PATH, "building", {})
        self._load_line_source(WATERWAYS_PATH, "waterway", WATERWAY_COSTS)

    def raster_cost(self, lng_grid, lat_grid, cell_size_m):
        rows, cols = lng_grid.shape
        min_lng = float(np.min(lng_grid))
        max_lng = float(np.max(lng_grid))
        min_lat = float(np.min(lat_grid))
        max_lat = float(np.max(lat_grid))
        lng_span = max(max_lng - min_lng, 1e-9)
        lat_span = max(max_lat - min_lat, 1e-9)

        factor = np.ones((rows, cols), dtype=np.float32)
        blocked = np.zeros((rows, cols), dtype=bool)
        water_barrier = np.zeros((rows, cols), dtype=bool)
        support = np.zeros((rows, cols), dtype=np.float32)
        counts = {}

        for feature in self.area_features:
            sxmin, symin, sxmax, symax = feature["bbox"]
            if sxmax < min_lng or sxmin > max_lng or symax < min_lat or symin > max_lat:
                continue

            col0 = max(0, int(math.floor((sxmin - min_lng) / lng_span * (cols - 1))) - 1)
            col1 = min(cols - 1, int(math.ceil((sxmax - min_lng) / lng_span * (cols - 1))) + 1)
            row0 = max(0, int(math.floor((max_lat - symax) / lat_span * (rows - 1))) - 1)
            row1 = min(rows - 1, int(math.ceil((max_lat - symin) / lat_span * (rows - 1))) + 1)

            mask_image = Image.new("L", (cols, rows), 0)
            draw = ImageDraw.Draw(mask_image)
            for ring in feature["rings"]:
                polygon = [
                    (
                        (point[0] - min_lng) / lng_span * (cols - 1),
                        (max_lat - point[1]) / lat_span * (rows - 1),
                    )
                    for point in ring
                ]
                if len(polygon) >= 3:
                    draw.polygon(polygon, fill=255)

            mask = np.array(mask_image, dtype=np.uint8) > 0
            if not np.any(mask):
                continue

            touched = int(np.sum(mask))
            factor[mask] = np.maximum(factor[mask], feature["factor"])
            support[mask] = np.maximum(support[mask], min((feature["factor"] - 1.0) / 7.0, 1.0))
            if feature["blocked"]:
                blocked[mask] = True
                if feature["bridgeable"]:
                    water_barrier[mask] = True
            if touched:
                counts[feature["fclass"]] = counts.get(feature["fclass"], 0) + touched

        for feature in self.line_features:
            sxmin, symin, sxmax, symax = feature["bbox"]
            if sxmax < min_lng or sxmin > max_lng or symax < min_lat or symin > max_lat:
                continue
            radius = 4 if feature["fclass"] == "river" else (3 if feature["fclass"] == "canal" else 1)
            touched = 0
            for segment in feature["segments"]:
                for idx in range(len(segment) - 1):
                    start = segment[idx]
                    end = segment[idx + 1]
                    distance = haversine_m(start, end)
                    steps = max(2, int(math.ceil(distance / max(cell_size_m * 0.6, 12.0))))
                    for step in range(steps + 1):
                        ratio = step / steps
                        lng = start[0] + (end[0] - start[0]) * ratio
                        lat = start[1] + (end[1] - start[1]) * ratio
                        col = int(round((lng - min_lng) / lng_span * (cols - 1)))
                        row = int(round((max_lat - lat) / lat_span * (rows - 1)))
                        if not (0 <= row < rows and 0 <= col < cols):
                            continue
                        row0 = max(0, row - radius)
                        row1 = min(rows, row + radius + 1)
                        col0 = max(0, col - radius)
                        col1 = min(cols, col + radius + 1)
                        factor[row0:row1, col0:col1] = np.maximum(factor[row0:row1, col0:col1], feature["factor"])
                        support[row0:row1, col0:col1] = np.maximum(support[row0:row1, col0:col1], min((feature["factor"] - 1.0) / 7.0, 1.0))
                        if feature["blocked"]:
                            blocked[row0:row1, col0:col1] = True
                            if feature["bridgeable"]:
                                water_barrier[row0:row1, col0:col1] = True
                        touched += (row1 - row0) * (col1 - col0)
            if touched:
                counts[feature["fclass"]] = counts.get(feature["fclass"], 0) + touched

        return {
            "factor": np.clip(factor, 0.8, 9.5).astype(np.float32),
            "blocked": blocked,
            "water_barrier": water_barrier,
            "support": np.clip(support, 0.0, 1.0).astype(np.float32),
            "counts": counts,
        }
