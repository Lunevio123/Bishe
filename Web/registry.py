"""Runtime object registry to avoid circular imports during modularisation."""

# These are populated by server.py on startup.
DEM_DATASET = None
ROAD_NETWORK = None
SURFACE_LAYER = None
ANNOTATIONS = None
HAZARDS = None
