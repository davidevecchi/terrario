"""Aerial hazards for a highline (overhead wires, lifts, tall structures,
low-flying aircraft) as GeoJSON, from OSM via mapengine with its own small key set."""
from __future__ import annotations

from functools import lru_cache

from mapengine import dem, osm
from rasterio.warp import transform, transform_bounds
from shapely.geometry import LineString

from . import osm_local

# Only what kind() reads: ~5k elements per viewport instead of feature_map's ~300k
# (0.7 s vs ~3.5 s a pan).
KEYS = frozenset({"power", "aerialway", "telecom", "communication", "trolley_wire", "man_made",
                  "generator:source", "aeroway", "free_flying:site"})

_UNDERGROUND = {"underground", "underwater"}
_TALL = {"mast", "tower", "communications_tower", "chimney", "crane"}


def kind(tags: dict) -> str | None:
    """Hazard category of an OSM element, or None if it is not one."""
    g = tags.get
    if g("location") in _UNDERGROUND or g("tunnel", "no") != "no":
        return None
    if g("power") in ("line", "minor_line", "cable"):
        return "power"
    if g("aerialway") not in (None, "station", "pylon"):  # every lift, drag lifts and rope tows too
        return "aerialway"
    if g("telecom") == "line" or g("communication") == "line":
        return "wire"
    if g("trolley_wire") == "yes":  # railway catenary left out: a fake mast at every curve vertex
        return "wire"
    if g("man_made") == "goods_conveyor" or g("man_made") == "pipeline" and g("location") in ("overground", "overhead"):
        return "pipe"
    if g("man_made") in _TALL or g("generator:source") == "wind":
        return "tall"
    if g("power") in ("tower", "pole") or g("aerialway") == "pylon":
        return "support"
    if g("aeroway") in ("helipad", "heliport") or g("free_flying:site"):
        return "air"
    return None


_LINEAR = {"power", "aerialway", "wire", "pipe"}
_LABEL_KEYS = ("power", "aerialway", "telecom", "communication", "man_made",
               "aeroway", "free_flying:site")


def to_geojson(elements: list[dict]) -> list[dict]:
    """GeoJSON features for the hazards among Overpass-shaped `elements`.
    Lines stay lines; areas (a heliport, a chimney outline) become their centroid."""
    nodes = {e["id"]: (e["lon"], e["lat"]) for e in elements if e["type"] == "node" and "lat" in e}
    # Pylons and poles only where a drawn line hangs on them (not, say, on an
    # underground cable's way, or on a line outside the extract).
    hung = {n for e in elements if e["type"] == "way" and kind(e.get("tags") or {}) in _LINEAR for n in e.get("nodes", [])}
    out, seen = [], set()
    for e in elements:
        tags = e.get("tags") or {}
        k = kind(tags)
        if not k or (e["type"], e["id"]) in seen or e["type"] == "relation":  # ponytail: relations skipped
            continue
        if k == "support" and e["id"] not in hung:
            continue
        seen.add((e["type"], e["id"]))
        if e["type"] == "node":
            geom = {"type": "Point", "coordinates": nodes[e["id"]]}
        else:
            pts = [nodes[n] for n in e.get("nodes", []) if n in nodes]
            if len(pts) < 2:
                continue
            if k in _LINEAR:
                geom = {"type": "LineString", "coordinates": pts}
            else:
                ring = pts[:-1] if pts[0] == pts[-1] else pts
                geom = {"type": "Point", "coordinates": [sum(p[0] for p in ring) / len(ring),
                                                         sum(p[1] for p in ring) / len(ring)]}
        key = next((x for x in _LABEL_KEYS if x in tags), "")
        label = f"{key}={tags[key]}" if key else k
        if k == "tall" and "generator:source" in tags:
            label = "wind turbine"
        out.append({"type": "Feature", "geometry": geom,
                    "properties": {"kind": k, "label": label, "name": tags.get("name", "")}})
    return out


@lru_cache(maxsize=64)  # the frontend snaps bboxes to 0.025°, so going back to a view is free
def fetch(south: float, west: float, north: float, east: float) -> dict:
    data = osm.fetch_bbox(south, west, north, east, KEYS)
    if data["regions"]:  # spans crossing the bbox with no node inside: Overpass gets them already
        osm_local.add_long_spans(data["elements"], data["regions"], (south, west, north, east))
    return {"type": "FeatureCollection", "features": to_geojson(data["elements"])}


def wire_lines(bounds):
    """EPSG:25832 LineStrings of the aerial wires (power lines, lifts, telecom, pipes)
    in a EPSG:25832 bbox: the engine despikes the PAT DSM around them."""
    w, s, e, n = transform_bounds("EPSG:25832", "EPSG:4326", *bounds)
    out = []
    for f in fetch(s, w, n, e)["features"]:
        if f["properties"]["kind"] in _LINEAR and f["geometry"]["type"] == "LineString":
            xs, ys = transform("EPSG:4326", "EPSG:25832", *zip(*f["geometry"]["coordinates"]))
            out.append(LineString(list(zip(xs, ys))))
    return out


# Set at import, so every process that reads the DSM (anchor workers too) reads it despiked.
dem.DSM_WIRES = wire_lines


if __name__ == "__main__":
    assert kind({"power": "line"}) == "power"
    assert kind({"power": "cable", "location": "underground"}) is None
    assert kind({"aerialway": "drag_lift"}) == "aerialway"
    assert kind({"aerialway": "station"}) is None
    assert kind({"railway": "rail", "electrified": "contact_line"}) is None
    assert kind({"power": "line", "tunnel": "yes"}) is None
    assert kind({"man_made": "pipeline"}) is None
    assert kind({"man_made": "pipeline", "location": "overground"}) == "pipe"
    assert kind({"power": "generator", "generator:source": "wind"}) == "tall"
    assert kind({"free_flying:site": "takeoff"}) == "air"
    assert kind({"highway": "via_ferrata"}) is None
    els = [
        {"type": "node", "id": 1, "lat": 46.0, "lon": 11.0},
        {"type": "node", "id": 2, "lat": 46.1, "lon": 11.1, "tags": {"power": "tower"}},
        {"type": "node", "id": 4, "lat": 46.2, "lon": 11.2, "tags": {"aerialway": "pylon"}},  # on no drawn line: dropped
        {"type": "node", "id": 3, "lat": 46.0, "lon": 11.1},
        {"type": "way", "id": 9, "nodes": [1, 2], "tags": {"power": "line", "name": "L1"}},
        {"type": "way", "id": 10, "nodes": [1, 2, 3, 1], "tags": {"aeroway": "helipad"}},
    ]
    fs = to_geojson(els)
    assert [f["geometry"]["type"] for f in fs] == ["Point", "LineString", "Point"], fs
    assert fs[1]["properties"] == {"kind": "power", "label": "power=line", "name": "L1"}
    assert abs(fs[2]["geometry"]["coordinates"][0] - 11.0667) < 1e-3
    print("ok")
