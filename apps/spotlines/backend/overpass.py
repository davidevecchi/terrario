"""OSM data for a bbox (via the shared map engine) and parsing into anchors/elements."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from mapengine import osm

from . import feature_map as _fm
from . import osm_local

@dataclass
class Anchor:
    id: int
    lat: float
    lon: float
    tags: dict
    kind: str
    terrain: str = ""


def above_ground(elements: list[dict]) -> list[dict]:
    """The elements that are not underground: no tunnel (any kind: road, path, rail, culvert,
    building passage), no location=underground|underwater, no negative layer."""
    def under(t: dict) -> bool:
        try:
            layer = float(t.get("layer", 0))
        except ValueError:
            layer = 0
        return t.get("tunnel", "no") != "no" or t.get("location") in ("underground", "underwater") or layer < 0
    return [e for e in elements if not under(e.get("tags") or {})]


def fetch_osm(south: float, west: float, north: float, east: float) -> dict:
    """Overpass-shaped {"elements", "bbox"} with every feature_map key: from the
    local Geofabrik extract when its region is downloaded (python -m
    backend.osm_local), else Overpass tiles -- see mapengine.osm.fetch_bbox.
    Callers must not change the result: it is cached."""
    return _fetch(round(south, 5), round(west, 5), round(north, 5), round(east, 5))


@lru_cache(maxsize=4)  # the merged result per bbox; the tiles under it are cached on disk
def _fetch(south: float, west: float, north: float, east: float) -> dict:
    data = osm.fetch_bbox(south, west, north, east, _fm.KEYS)
    if data["regions"]:  # Overpass selects by geometry already; local extracts select by node
        osm_local.add_long_spans(data["elements"], data["regions"], (south, west, north, east))
    return {**data, "elements": above_ground(data["elements"])}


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
