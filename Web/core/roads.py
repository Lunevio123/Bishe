"""Road network loading from OSM shapefiles and rasterisation."""

import io
import math
import os

import numpy as np
from PIL import Image, ImageDraw

from config import CACHE_DIR, ROAD_CLASS_SCORES, ROAD_PREVIEW_COLORS
from utils.geo import haversine_m


class RoadNetwork:
    def __init__(self, dem_dataset, shp_path):
        self.dem_dataset = dem_dataset
        self.shp_path = shp_path
        self.cache_path = os.path.join(CACHE_DIR, "roads_3.npz")
        self.preview_path = os.path.join(CACHE_DIR, "roads_3.preview.png")
        self.features = []
        self._load_or_build()

    def _load_or_build(self):
        import shapefile

        cache_ok = os.path.exists(self.cache_path) and os.path.getmtime(self.cache_path) >= os.path.getmtime(self.shp_path)
        if cache_ok:
            data = np.load(self.cache_path, allow_pickle=True)
            self.features = data["features"].tolist()
            return

        bounds = self.dem_dataset.bounds_wgs84
        reader = shapefile.Reader(self.shp_path, encoding="utf-8")
        fields = [field[0] for field in reader.fields[1:]]
        class_idx = fields.index("fclass")
        name_idx = fields.index("name") if "name" in fields else None

        features = []
        for shape_record in reader.iterShapeRecords():
            sxmin, symin, sxmax, symax = shape_record.shape.bbox
            if sxmax < bounds[0] or sxmin > bounds[2] or symax < bounds[1] or symin > bounds[3]:
                continue

            road_class = shape_record.record[class_idx]
            if road_class not in ROAD_CLASS_SCORES:
                continue

            parts = list(shape_record.shape.parts) + [len(shape_record.shape.points)]
            segments = []
            for idx in range(len(parts) - 1):
                pts = shape_record.shape.points[parts[idx] : parts[idx + 1]]
                if len(pts) >= 2:
                    segments.append([[float(x), float(y)] for x, y in pts])

            if not segments:
                continue

            features.append(
                {
                    "class": road_class,
                    "score": ROAD_CLASS_SCORES[road_class],
                    "name": shape_record.record[name_idx] if name_idx is not None else "",
                    "bbox": [sxmin, symin, sxmax, symax],
                    "segments": segments,
                }
            )

        self.features = features
        np.savez_compressed(self.cache_path, features=np.array(self.features, dtype=object))

    def preview_bytes(self):
        cache_ok = os.path.exists(self.preview_path) and os.path.getmtime(self.preview_path) >= os.path.getmtime(self.cache_path)
        if cache_ok:
            with open(self.preview_path, "rb") as handle:
                return handle.read()

        preview = self.dem_dataset.preview_dimensions()
        image = Image.new("RGBA", (preview["width"], preview["height"]), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image, "RGBA")
        for feature in self.features:
            color = ROAD_PREVIEW_COLORS.get(feature["class"], (220, 220, 220, 128))
            width = 2 if feature["score"] >= 0.88 else 1
            for segment in feature["segments"]:
                line = []
                for lng, lat in segment:
                    nx, ny = self.dem_dataset.wgs84_to_preview(lng, lat)
                    line.append((nx * preview["width"], ny * preview["height"]))
                if len(line) >= 2:
                    draw.line(line, fill=color, width=width)

        image.save(self.preview_path, format="PNG")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def raster_bonus(self, lng_grid, lat_grid, cell_size_m):
        rows, cols = lng_grid.shape
        min_lng = float(np.min(lng_grid))
        max_lng = float(np.max(lng_grid))
        min_lat = float(np.min(lat_grid))
        max_lat = float(np.max(lat_grid))
        road_bonus = np.zeros((rows, cols), dtype=np.float32)

        lng_span = max(max_lng - min_lng, 1e-9)
        lat_span = max(max_lat - min_lat, 1e-9)

        for feature in self.features:
            sxmin, symin, sxmax, symax = feature["bbox"]
            if sxmax < min_lng or sxmin > max_lng or symax < min_lat or symin > max_lat:
                continue

            score = float(feature["score"])
            radius = 2 if score >= 0.86 else 1

            for segment in feature["segments"]:
                for idx in range(len(segment) - 1):
                    start = segment[idx]
                    end = segment[idx + 1]
                    distance = haversine_m(start, end)
                    steps = max(2, int(math.ceil(distance / max(cell_size_m * 0.7, 20.0))))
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
                        road_bonus[row0:row1, col0:col1] = np.maximum(road_bonus[row0:row1, col0:col1], score)

        return road_bonus
