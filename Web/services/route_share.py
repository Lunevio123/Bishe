"""Shared active route storage for cross-device sync."""

import time

ACTIVE_ROUTE_STATE = {
    "routeId": None,
    "createdAt": 0.0,
    "createdBy": "",
    "routes": [],
    "members": [],
    "planner": {},
    "screenshotUrl": None,
}


def save_active_route(routes, members, planner, created_by="web", screenshot_url=None):
    """Persist the currently active route so App can fetch it."""
    ACTIVE_ROUTE_STATE["routeId"] = f"route-{int(time.time() * 1000)}"
    ACTIVE_ROUTE_STATE["createdAt"] = time.time()
    ACTIVE_ROUTE_STATE["createdBy"] = created_by
    ACTIVE_ROUTE_STATE["routes"] = list(routes or [])
    ACTIVE_ROUTE_STATE["members"] = list(members or [])
    ACTIVE_ROUTE_STATE["planner"] = dict(planner or {})
    ACTIVE_ROUTE_STATE["screenshotUrl"] = screenshot_url
    return ACTIVE_ROUTE_STATE


def get_active_route():
    """Return the current active route or an empty dict."""
    if not ACTIVE_ROUTE_STATE.get("routeId"):
        return {}
    return dict(ACTIVE_ROUTE_STATE)


def clear_active_route():
    ACTIVE_ROUTE_STATE["routeId"] = None
    ACTIVE_ROUTE_STATE["createdAt"] = 0.0
    ACTIVE_ROUTE_STATE["routes"] = []
    ACTIVE_ROUTE_STATE["members"] = []
    ACTIVE_ROUTE_STATE["planner"] = {}
