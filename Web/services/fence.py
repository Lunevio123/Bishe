"""Electronic fence state and helpers."""

import time

from config import BASE_DIR
from utils.coords import normalize_fence_path
from utils.geo import point_in_polygon

COMMAND_CENTER_FENCE_STATE = {"enabled": False, "shape": None, "path": None, "updatedAt": None}


def iso_timestamp(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


def members_out_of_fence(members, fence):
    if not fence.get("enabled") or fence.get("shape") != "polygon" or not fence.get("path"):
        return []
    return [member for member in members if not point_in_polygon(member["point"], fence["path"])]


def build_default_fence(members, dem_dataset):
    if COMMAND_CENTER_FENCE_STATE.get("enabled") and COMMAND_CENTER_FENCE_STATE.get("path"):
        return {
            "enabled": True,
            "shape": COMMAND_CENTER_FENCE_STATE.get("shape") or "polygon",
            "path": COMMAND_CENTER_FENCE_STATE["path"],
            "updatedAt": COMMAND_CENTER_FENCE_STATE.get("updatedAt") or iso_timestamp(time.time()),
        }

    return {
        "enabled": False,
        "shape": "polygon",
        "path": [],
        "updatedAt": COMMAND_CENTER_FENCE_STATE.get("updatedAt") or iso_timestamp(time.time()),
    }


def save_fence(path, coord_sys, dem_dataset):
    normalized = normalize_fence_path(path, coord_sys, dem_dataset)
    if len(normalized) < 3:
        return None
    COMMAND_CENTER_FENCE_STATE["enabled"] = True
    COMMAND_CENTER_FENCE_STATE["shape"] = "polygon"
    COMMAND_CENTER_FENCE_STATE["path"] = normalized
    COMMAND_CENTER_FENCE_STATE["updatedAt"] = iso_timestamp(time.time())
    return COMMAND_CENTER_FENCE_STATE


def clear_fence():
    COMMAND_CENTER_FENCE_STATE["enabled"] = False
    COMMAND_CENTER_FENCE_STATE["shape"] = "polygon"
    COMMAND_CENTER_FENCE_STATE["path"] = []
    COMMAND_CENTER_FENCE_STATE["updatedAt"] = iso_timestamp(time.time())
    return COMMAND_CENTER_FENCE_STATE
