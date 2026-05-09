"""Map annotation labels from OSM places, POIs, roads and waterways."""

import os

from config import PLACE_PRIORITY, POI_ALLOW, PLACES_PATH, POIS_PATH, WATERWAYS_PATH


class MapAnnotations:
    def __init__(self, dem_dataset, road_network=None):
        self.dem_dataset = dem_dataset
        self.road_network = road_network
        self.labels = []
        self._build()

    def _iter_bbox_records(self, shp_path):
        import shapefile

        if not os.path.exists(shp_path):
            return []
        bounds = self.dem_dataset.bounds_wgs84
        reader = shapefile.Reader(shp_path, encoding="utf-8")
        fields = [field[0] for field in reader.fields[1:]]
        output = []
        for shape_record in reader.iterShapeRecords():
            box = shape_record.shape.bbox if hasattr(shape_record.shape, "bbox") else [
                shape_record.shape.points[0][0], shape_record.shape.points[0][1],
                shape_record.shape.points[0][0], shape_record.shape.points[0][1]
            ]
            sxmin, symin, sxmax, symax = box
            if sxmax < bounds[0] or sxmin > bounds[2] or symax < bounds[1] or symin > bounds[3]:
                continue
            output.append((fields, shape_record))
        return output

    def _build(self):
        labels = []

        for fields, shape_record in self._iter_bbox_records(PLACES_PATH):
            fclass_idx = fields.index("fclass")
            name_idx = fields.index("name")
            place_class = shape_record.record[fclass_idx]
            name = shape_record.record[name_idx]
            if not name or place_class not in PLACE_PRIORITY:
                continue
            lng, lat = shape_record.shape.points[0]
            labels.append(
                {
                    "text": name,
                    "kind": "place",
                    "priority": PLACE_PRIORITY[place_class],
                    "point": self.dem_dataset.wgs84_to_preview(lng, lat),
                }
            )

        for fields, shape_record in self._iter_bbox_records(POIS_PATH):
            fclass_idx = fields.index("fclass")
            name_idx = fields.index("name")
            poi_class = shape_record.record[fclass_idx]
            name = shape_record.record[name_idx]
            if not name or poi_class not in POI_ALLOW:
                continue
            lng, lat = shape_record.shape.points[0]
            labels.append(
                {
                    "text": name,
                    "kind": poi_class,
                    "priority": 2 if poi_class in {"hospital", "police"} else 1,
                    "point": self.dem_dataset.wgs84_to_preview(lng, lat),
                }
            )

        if self.road_network:
            road_labels = []
            for feature in self.road_network.features:
                if feature["score"] < 0.84 or not feature["name"]:
                    continue
                segment = max(feature["segments"], key=len)
                mid = segment[len(segment) // 2]
                road_labels.append(
                    {
                        "text": feature["name"],
                        "kind": "road",
                        "priority": 2 if feature["score"] >= 0.9 else 1,
                        "point": self.dem_dataset.wgs84_to_preview(mid[0], mid[1]),
                    }
                )
            labels.extend(road_labels[:60])

        for fields, shape_record in self._iter_bbox_records(WATERWAYS_PATH):
            fclass_idx = fields.index("fclass")
            name_idx = fields.index("name")
            water_class = shape_record.record[fclass_idx]
            name = shape_record.record[name_idx]
            if not name or water_class not in {"river", "stream", "canal"}:
                continue
            points = shape_record.shape.points
            if not points:
                continue
            mid = points[len(points) // 2]
            labels.append(
                {
                    "text": name,
                    "kind": "water",
                    "priority": 3 if water_class == "river" else 1,
                    "point": self.dem_dataset.wgs84_to_preview(mid[0], mid[1]),
                }
            )

        labels.sort(key=lambda item: item["priority"], reverse=True)
        self.labels = labels[:160]
