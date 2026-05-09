"""Offline tile download manager (shared between server and CLI tool)."""

import math
import os
import threading
import time
import urllib.request


class TileDownloadManager:
    """Offline OSM tile download manager using only the standard library."""

    OSM_SERVERS = ["a", "b", "c"]

    def __init__(self, output_dir):
        self.output_dir = output_dir
        self._running = False
        self._cancel = False
        self._thread = None
        self._lock = threading.Lock()
        self._progress = {
            "running": False,
            "downloaded": 0,
            "total": 0,
            "current_zoom": 0,
            "message": "空闲",
            "failed": 0,
        }

    @staticmethod
    def _deg2num(lat_deg, lon_deg, zoom):
        lat_rad = math.radians(lat_deg)
        n = 2.0 ** zoom
        xtile = int((lon_deg + 180.0) / 360.0 * n)
        ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
        return xtile, ytile

    def _get_tile_url(self, x, y, z):
        server = self.OSM_SERVERS[(x + y + z) % len(self.OSM_SERVERS)]
        return f"https://{server}.tile.openstreetmap.org/{z}/{x}/{y}.png"

    def _get_tile_path(self, x, y, z):
        return os.path.join(self.output_dir, str(z), str(x), f"{y}.png")

    def _download_tile(self, x, y, z, delay=0.15):
        tile_path = self._get_tile_path(x, y, z)
        if os.path.exists(tile_path) and os.path.getsize(tile_path) > 100:
            return True
        os.makedirs(os.path.dirname(tile_path), exist_ok=True)
        url = self._get_tile_url(x, y, z)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            },
        )
        for attempt in range(3):
            if self._cancel:
                return False
            try:
                with urllib.request.urlopen(req, timeout=15) as response:
                    if response.status == 200:
                        with open(tile_path, "wb") as f:
                            f.write(response.read())
                        time.sleep(delay)
                        return True
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    time.sleep(delay * (attempt + 2))
                else:
                    break
            except Exception:
                time.sleep(delay * (attempt + 1))
        return False

    def _run_download(self, bbox, zoom_levels):
        min_lon, min_lat, max_lon, max_lat = bbox
        all_tiles = []
        for z in zoom_levels:
            x_min, y_max = self._deg2num(max_lat, min_lon, z)
            x_max, y_min = self._deg2num(min_lat, max_lon, z)
            y_start = min(y_min, y_max)
            y_end = max(y_min, y_max)
            for x in range(x_min, x_max + 1):
                for y in range(y_start, y_end + 1):
                    all_tiles.append((x, y, z))

        total = len(all_tiles)
        with self._lock:
            self._progress = {
                "running": True,
                "downloaded": 0,
                "total": total,
                "current_zoom": zoom_levels[0] if zoom_levels else 0,
                "message": f"准备下载 {total} 个瓦片",
                "failed": 0,
            }

        downloaded = 0
        failed = 0
        current_zoom = zoom_levels[0] if zoom_levels else 0

        for x, y, z in all_tiles:
            if self._cancel:
                with self._lock:
                    self._progress["message"] = "已取消"
                    self._progress["running"] = False
                self._running = False
                return

            if z != current_zoom:
                current_zoom = z
                with self._lock:
                    self._progress["current_zoom"] = current_zoom

            success = self._download_tile(x, y, z)
            if success:
                downloaded += 1
            else:
                failed += 1

            with self._lock:
                self._progress["downloaded"] = downloaded
                self._progress["failed"] = failed
                self._progress["message"] = f"Zoom {z}: 已下载 {downloaded}/{total}"

        with self._lock:
            self._progress["running"] = False
            self._progress["message"] = f"完成，成功 {downloaded}，失败 {failed}"
        self._running = False

    def start(self, bbox, zoom_levels):
        if self._running:
            return False
        self._cancel = False
        self._running = True
        self._thread = threading.Thread(
            target=self._run_download, args=(bbox, zoom_levels), daemon=True
        )
        self._thread.start()
        return True

    def cancel(self):
        self._cancel = True
        with self._lock:
            self._progress["message"] = "正在取消..."
        return True

    def get_progress(self):
        with self._lock:
            return dict(self._progress)

    @staticmethod
    def get_storage_stats(tile_dir):
        file_count = 0
        total_size = 0
        zooms = set()
        if os.path.isdir(tile_dir):
            for dirpath, dirnames, filenames in os.walk(tile_dir):
                for f in filenames:
                    if f.endswith(".png"):
                        file_count += 1
                        total_size += os.path.getsize(os.path.join(dirpath, f))
                rel = os.path.relpath(dirpath, tile_dir)
                parts = rel.split(os.sep)
                if parts and parts[0].isdigit():
                    zooms.add(int(parts[0]))
        return {
            "tileCount": file_count,
            "totalSizeMb": round(total_size / 1024 / 1024, 2),
            "zooms": sorted(list(zooms)),
        }


# Global instance for the Flask app
from config import OFFLINE_TILE_DIR

TILE_MANAGER = TileDownloadManager(OFFLINE_TILE_DIR)
