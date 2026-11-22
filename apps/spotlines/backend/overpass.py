"""OSM data for a bbox (via the shared map engine) and parsing into anchors/elements."""
from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock

from mapengine import osm

from . import feature_map as _fm
from . import osm_local

_CACHE: dict = {}
_CACHE_LOCK = Lock()
_CACHE_TTL = 300  # seconds, merged result per bbox


@dataclass
class Anchor:
    id: int
    lat: float
    lon: float
    tags: dict
    kind: str
    terrain: str = ""


def fetch_osm(south: float, west: float, north: float, east: float) -> dict:
    """Overpass-shaped {"elements", "bbox"} with every feature_map key: from the
    local Geofabrik extract when its region is downloaded (python -m
    backend.osm_local), else Overpass tiles -- see mapengine.osm.fetch_bbox."""
    key = f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    now = time.time()

    with _CACHE_LOCK:
        # Prune expired entries on every call (hit or miss) to prevent unbounded growth
        for k in [k for k, v in _CACHE.items() if now - v["ts"] >= _CACHE_TTL]:
            del _CACHE[k]
        cached = _CACHE.get(key)
        if cached and now - cached["ts"] < _CACHE_TTL:
            return cached["data"]

    data = osm.fetch_bbox(south, west, north, east, _fm.ALL_KEYS)
    if data["regions"]:  # Overpass selects by geometry already; local extracts select by node
        osm_local.add_long_spans(data["elements"], data["regions"], (south, west, north, east))
    with _CACHE_LOCK:
        _CACHE[key] = {"ts": time.time(), "data": data}
    return data


def parse_osm(
    data: dict,
) -> tuple[list[Anchor], list[dict], dict[int, dict], dict[int, dict]]:
    """Return (anchors, all_elements, nodes_by_id, ways_by_id)."""
    elements: list[dict] = data.get("elements", [])

    nodes_by_id: dict[int, dict] = {}
    ways_by_id: dict[int, dict] = {}

    for el in elements:
        etype = el["type"]
        eid = el["id"]
        if etype == "node":
            # Prefer tagged entries over skeleton entries
            existing = nodes_by_id.get(eid)
            if existing is None or (not existing.get("tags") and el.get("tags")):
                nodes_by_id[eid] = el
        elif etype == "way":
            ways_by_id[eid] = el

    anchors = _parse_anchors(elements)
    if bbox := data.get("bbox"):  # tiles extend past the request; keep anchors inside it
        s, w, n, e = bbox
        anchors = [a for a in anchors if s <= a.lat <= n and w <= a.lon <= e]
    return anchors, elements, nodes_by_id, ways_by_id


def _parse_anchors(
    elements: list[dict],
) -> list[Anchor]:
    """Extract anchor points from OSM elements based on feature_map anchor flag."""
    anchors: list[Anchor] = []
    seen: set[int] = set()

    for el in elements:
        if el["type"] != "node":
            continue
        tags = el.get("tags") or {}
        nid = el["id"]
        if nid in seen:
            continue
        for key, val in tags.items():
            if _fm.props(key, val).get("anchor"):
                anchors.append(Anchor(nid, el["lat"], el["lon"], tags, val))
                seen.add(nid)
                break

    return anchors
