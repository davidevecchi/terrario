"""Local OSM extras on top of the engine's Geofabrik extracts (mapengine.osm).

Setup / refresh: downloads the region's extract (nord-est by default, ~630 MB),
filters it to the feature_map keys and indexes its long spans:
    python -m backend.osm_local [--refresh] [region-id | lat,lon ...]

Requests outside any downloaded region fall back to Overpass (see overpass.py).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from functools import lru_cache

from mapengine import osm
from shapely.geometry import LineString, box
from shapely.strtree import STRtree

from . import feature_map as _fm

_KEYS = sorted(_fm.ALL_KEYS)

# osmium picks ways by their nodes; Overpass by geometry. A cable car or power line can cross a
# tile with both ends outside it, so ways with long segments are added by geometric intersection.
# ponytail: only aerialway/power are checked; other keys rarely have segments longer than this.
# Same gap for areas: a multipolygon enclosing the bbox with no node inside is missed. Seen only
# for forests (non-blocking); urban blockers are caught by the landuse raster anyway.
_SPAN_KEYS = ("aerialway", "power")
_SPAN_MIN_M = 150


def add_long_spans(elements: list[dict], regions: list[str], bbox: tuple) -> None:
    """Append (in place) long-span ways crossing bbox -- and their nodes -- that the
    node-based extract of `regions` missed."""
    south, west, north, east = bbox
    seen = {(e["type"], e["id"]) for e in elements}
    for region in regions:
        tree, ways, nodes = _spans(region)
        for i in tree.query(box(west, south, east, north), predicate="intersects"):
            way = ways[int(i)]
            if ("way", way["id"]) in seen:
                continue
            seen.add(("way", way["id"]))
            elements.append(way)
            for nid in way["nodes"]:
                if ("node", nid) not in seen:
                    seen.add(("node", nid))
                    elements.append(nodes[nid])


def _spans_path(region: str):
    return osm.GEOFABRIK_DIR / f"{region}-{osm.keyhash(_KEYS)}-spans.json"


@lru_cache(maxsize=8)
def _spans(region: str):
    path = _spans_path(region)
    if not path.exists():
        filtered = osm.filtered_path(region, _KEYS)
        opl = subprocess.run(
            ["osmium", "tags-filter", "-t", str(filtered), *[f"w/{k}" for k in _SPAN_KEYS],
             "-f", "opl,add_metadata=false", "-o", "-", "--no-progress"],
            check=True, capture_output=True, text=True,
        ).stdout
        path.write_text(json.dumps(_long_span_ways(osm.parse_opl(opl))))
    data = json.loads(path.read_text())
    nodes = {n["id"]: n for n in data["nodes"]}
    lines = [LineString([(nodes[n]["lon"], nodes[n]["lat"]) for n in w["nodes"]]) for w in data["ways"]]
    return STRtree(lines), data["ways"], nodes


def _long_span_ways(elements: list[dict]) -> dict:
    nodes = {e["id"]: e for e in elements if e["type"] == "node"}
    keep = []
    for w in elements:
        if w["type"] != "way" or len(w["nodes"]) < 2 or any(n not in nodes for n in w["nodes"]):
            continue
        pts = [nodes[n] for n in w["nodes"]]
        mid_cos = math.cos(math.radians(pts[0]["lat"]))
        if any(math.hypot(b["lat"] - a["lat"], (b["lon"] - a["lon"]) * mid_cos) * 111_111 > _SPAN_MIN_M
               for a, b in zip(pts, pts[1:])):
            keep.append(w)
    used = {n for w in keep for n in w["nodes"]}
    return {"ways": keep, "nodes": [nodes[n] for n in used]}


def setup(region: str, refresh: bool = False) -> None:
    pbf = osm.GEOFABRIK_DIR / f"{region}.osm.pbf"
    if refresh and pbf.exists():
        pbf.unlink()
        _spans_path(region).unlink(missing_ok=True)
    print(f"{region}: {osm.region_path(region, on_progress=lambda s: print(f'  downloading {s}', end='\r'))}", flush=True)
    print(f"Filtering to {len(_KEYS)} feature_map keys …", flush=True)
    osm.filtered_path(region, _KEYS)
    print("Indexing long-span ways …", flush=True)
    _spans(region)
    print(f"Local OSM ready: {region}", flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--refresh"]
    for arg in args or ["nord-est"]:
        setup(osm.region_for_point(*map(float, arg.split(","))) if "," in arg else arg, "--refresh" in sys.argv)
