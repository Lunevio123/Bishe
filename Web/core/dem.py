"""GeoTIFF DEM loading, caching, and coordinate conversions."""

import io
import math
import os

import numpy as np
from PIL import Image
from pyproj import CRS, Transformer
from tifffile import TiffFile

from config import CACHE_DIR, PREVIEW_MAX_DIM
from utils.geo import clamp, haversine_m, normalize, safe_percentile


class GeoTiffDEM:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        os.makedirs(CACHE_DIR, exist_ok=True)
        safe_stem = os.path.splitext(self.name)[0].replace(" ", "_")
        self.cache_npy_path = os.path.join(CACHE_DIR, f"{safe_stem}.npy")
        self.preview_png_path = os.path.join(CACHE_DIR, f"{safe_stem}.preview.png")
        self.data = None
        self.invalid_mask = None
        self.preview_info = None

        with TiffFile(path) as tif:
            page = tif.pages[0]
            self.height, self.width = page.shape
            self.nodata = self._parse_nodata(page)
            self.scale_x, self.scale_y, _ = page.tags["ModelPixelScaleTag"].value
            _, _, _, self.origin_x, self.origin_y, _ = page.tags["ModelTiepointTag"].value
            self.crs = self._parse_crs(page)

        self.transformer_to_dem = Transformer.from_crs("EPSG:4326", self.crs, always_xy=True)
        self.transformer_to_wgs84 = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        self.pixel_width = abs(self.scale_x)
        self.pixel_height = abs(self.scale_y)
        self.bounds_dem = self._build_bounds()
        self.bounds_wgs84 = self._project_bounds_to_wgs84(self.bounds_dem)
        self.pixel_size_m = self._estimate_pixel_size_m()

    def _parse_nodata(self, page):
        if "GDAL_NODATA" not in page.tags:
            return None
        raw = page.tags["GDAL_NODATA"].value
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def _parse_crs(self, page):
        geotiff_tags = page.geotiff_tags or {}
        if "ProjectedCSTypeGeoKey" in geotiff_tags:
            return CRS.from_epsg(int(geotiff_tags["ProjectedCSTypeGeoKey"]))
        if "GeographicTypeGeoKey" in geotiff_tags:
            return CRS.from_epsg(int(geotiff_tags["GeographicTypeGeoKey"]))
        return CRS.from_epsg(4326)

    def _build_bounds(self):
        x0 = self.origin_x
        y0 = self.origin_y
        x1 = self.origin_x + self.width * self.scale_x
        y1 = self.origin_y - self.height * self.scale_y
        return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]

    def _project_bounds_to_wgs84(self, bounds_dem):
        min_x, min_y, max_x, max_y = bounds_dem
        corners = [
            self.transformer_to_wgs84.transform(min_x, min_y),
            self.transformer_to_wgs84.transform(min_x, max_y),
            self.transformer_to_wgs84.transform(max_x, min_y),
            self.transformer_to_wgs84.transform(max_x, max_y),
        ]
        lngs = [item[0] for item in corners]
        lats = [item[1] for item in corners]
        return [min(lngs), min(lats), max(lngs), max(lats)]

    def _estimate_pixel_size_m(self):
        min_lng, min_lat, max_lng, max_lat = self.bounds_wgs84
        sample_a = [min_lng, (min_lat + max_lat) / 2.0]
        sample_b = [min_lng + self.pixel_width, (min_lat + max_lat) / 2.0]
        sample_c = [(min_lng + max_lng) / 2.0, max_lat]
        sample_d = [(min_lng + max_lng) / 2.0, max_lat - self.pixel_height]
        return {
            "x": round(haversine_m(sample_a, sample_b), 1),
            "y": round(haversine_m(sample_c, sample_d), 1),
        }

    def ensure_data_loaded(self):
        if self.data is not None:
            return

        cache_ok = os.path.exists(self.cache_npy_path) and os.path.getmtime(self.cache_npy_path) >= os.path.getmtime(self.path)
        if not cache_ok:
            with TiffFile(self.path) as tif:
                np.save(self.cache_npy_path, tif.asarray())

        self.data = np.load(self.cache_npy_path, mmap_mode="r")
        invalid_mask = ~np.isfinite(self.data)
        if self.nodata is not None:
            invalid_mask |= self.data == self.nodata
        invalid_mask |= self.data <= -1000.0
        self.invalid_mask = invalid_mask

    def preview_bytes(self):
        if self.preview_info is not None and os.path.exists(self.preview_png_path):
            with open(self.preview_png_path, "rb") as handle:
                return handle.read()

        self.ensure_data_loaded()
        cache_ok = os.path.exists(self.preview_png_path) and os.path.getmtime(self.preview_png_path) >= os.path.getmtime(self.path)
        if cache_ok:
            with Image.open(self.preview_png_path) as image:
                preview_width, preview_height = image.size
            self.preview_info = {"width": preview_width, "height": preview_height}
            with open(self.preview_png_path, "rb") as handle:
                return handle.read()

        scale = min(PREVIEW_MAX_DIM / self.width, PREVIEW_MAX_DIM / self.height, 1.0)
        preview_width = max(1, int(round(self.width * scale)))
        preview_height = max(1, int(round(self.height * scale)))
        src_rows = np.linspace(0, self.height - 1, preview_height).round().astype(int)
        src_cols = np.linspace(0, self.width - 1, preview_width).round().astype(int)

        elevation = self.data[np.ix_(src_rows, src_cols)].astype(np.float32)
        invalid = self.invalid_mask[np.ix_(src_rows, src_cols)]
        finite = elevation[~invalid]
        fill = float(np.median(finite)) if finite.size else 0.0
        filled = np.where(invalid, fill, elevation)

        cell_x = self.pixel_size_m["x"]
        cell_y = self.pixel_size_m["y"]
        grad_y, grad_x = np.gradient(filled, cell_y, cell_x)
        slope = np.arctan(np.hypot(grad_x, grad_y))
        aspect = np.arctan2(-grad_x, grad_y)
        azimuth = math.radians(315.0)
        altitude = math.radians(45.0)
        hillshade = (
            np.sin(altitude) * np.cos(slope)
            + np.cos(altitude) * np.sin(slope) * np.cos(azimuth - aspect)
        )
        hillshade = np.clip((hillshade + 1.0) / 2.0, 0.0, 1.0)
        elevation_norm = normalize(filled)

        red = np.clip(70 + elevation_norm * 100 + hillshade * 60, 0, 255)
        green = np.clip(85 + elevation_norm * 110 + hillshade * 70, 0, 255)
        blue = np.clip(65 + elevation_norm * 50 + hillshade * 45, 0, 255)
        rgb = np.stack([red, green, blue], axis=2).astype(np.uint8)
        rgb[invalid] = np.array([18, 24, 28], dtype=np.uint8)

        image = Image.fromarray(rgb, mode="RGB")
        image.save(self.preview_png_path, format="PNG")
        self.preview_info = {"width": preview_width, "height": preview_height}

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def preview_dimensions(self):
        if self.preview_info is None:
            self.preview_bytes()
        return self.preview_info

    def preview_to_wgs84(self, nx, ny):
        nx = clamp(float(nx), 0.0, 1.0)
        ny = clamp(float(ny), 0.0, 1.0)
        col = nx * (self.width - 1)
        row = ny * (self.height - 1)
        x = self.origin_x + col * self.scale_x
        y = self.origin_y - row * self.scale_y
        lng, lat = self.transformer_to_wgs84.transform(x, y)
        return [float(lng), float(lat)]

    def wgs84_to_preview(self, lng, lat):
        x, y = self.transformer_to_dem.transform(lng, lat)
        col = (x - self.origin_x) / self.scale_x
        row = (self.origin_y - y) / self.scale_y
        nx = clamp(col / max(self.width - 1, 1), 0.0, 1.0)
        ny = clamp(row / max(self.height - 1, 1), 0.0, 1.0)
        return [round(nx, 6), round(ny, 6)]

    def contains_wgs84(self, lng, lat):
        min_lng, min_lat, max_lng, max_lat = self.bounds_wgs84
        return min_lng <= lng <= max_lng and min_lat <= lat <= max_lat

    def world_to_pixel(self, x, y):
        col = (x - self.origin_x) / self.scale_x
        row = (self.origin_y - y) / self.scale_y
        return row, col

    def pixel_to_world(self, row, col):
        x = self.origin_x + col * self.scale_x
        y = self.origin_y - row * self.scale_y
        return x, y

    def wgs84_to_dem(self, lng, lat):
        return self.transformer_to_dem.transform(lng, lat)

    def sample_window(self, start_wgs84, goal_wgs84, grid_size, margin_cells=28):
        self.ensure_data_loaded()
        start_x, start_y = self.wgs84_to_dem(start_wgs84[0], start_wgs84[1])
        goal_x, goal_y = self.wgs84_to_dem(goal_wgs84[0], goal_wgs84[1])
        row0, col0 = self.world_to_pixel(start_x, start_y)
        row1, col1 = self.world_to_pixel(goal_x, goal_y)

        min_row = int(clamp(math.floor(min(row0, row1)) - margin_cells, 0, self.height - 1))
        max_row = int(clamp(math.ceil(max(row0, row1)) + margin_cells, 0, self.height - 1))
        min_col = int(clamp(math.floor(min(col0, col1)) - margin_cells, 0, self.width - 1))
        max_col = int(clamp(math.ceil(max(col0, col1)) + margin_cells, 0, self.width - 1))

        src_rows = np.linspace(min_row, max_row, grid_size).round().astype(int)
        src_cols = np.linspace(min_col, max_col, grid_size).round().astype(int)
        src_rows = np.clip(src_rows, 0, self.height - 1)
        src_cols = np.clip(src_cols, 0, self.width - 1)

        elevation = self.data[np.ix_(src_rows, src_cols)].astype(np.float32)
        invalid = self.invalid_mask[np.ix_(src_rows, src_cols)].copy()

        xs = np.array([self.pixel_to_world(min_row, col)[0] for col in src_cols], dtype=np.float64)
        ys = np.array([self.pixel_to_world(row, min_col)[1] for row in src_rows], dtype=np.float64)
        x_grid, y_grid = np.meshgrid(xs, ys)
        lng_grid, lat_grid = self.transformer_to_wgs84.transform(x_grid, y_grid)

        return {
            "elevation": elevation,
            "invalid": invalid,
            "lng_grid": np.array(lng_grid, dtype=np.float64),
            "lat_grid": np.array(lat_grid, dtype=np.float64),
            "bounds_preview": [
                round(min_col / max(self.width - 1, 1), 6),
                round(min_row / max(self.height - 1, 1), 6),
                round(max_col / max(self.width - 1, 1), 6),
                round(max_row / max(self.height - 1, 1), 6),
            ],
        }
