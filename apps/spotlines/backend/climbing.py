"""Climbing-related terrain (crags and other climbing sites, bare rock, cliffs)
as GeoJSON, from the same cached OSM data as /spots."""
from __future__ import annotations

from shapely.geometry import box, mapping

from mapengine import osm

from .geometry import _element_geom
from .overpass import above_ground, fetch_osm

# Keys feature_map doesn't fetch; a separate (small) key set, cached on its own.
EXTRA_KEYS = frozenset({"sport", "climbing"})

_INDOOR_LEISURE = {"sports_centre", "fitness_centre", "sports_hall"}
_CLIMBING_VALUES = {"crag", "area", "boulder", "route", "route_bottom", "route_top"}


def kind(tags: dict) -> str | None:
    """Category of an OSM element ("climbing", "cliff", "rock"), or None."""
    g = tags.get
    outdoor = "building" not in tags and g("indoor", "no") == "no" and g("leisure") not in _INDOOR_LEISURE
    if outdoor and ("climbing" in (g("sport") or "").split(";") or g("climbing") in _CLIMBING_VALUES):
        return "climbing"
    if g("natural") == "cliff":
        return "cliff"
    if g("natural") in ("bare_rock", "rock"):
        return "rock"
    return None


def _label(tags: dict, k: str) -> str:
    if k != "climbing":
        return f"natural={tags['natural']}"
    if "climbing" in tags:
        label = f"climbing={tags['climbing']}"
    else:
        label = "sport=climbing"
    grade = next((v for key, v in tags.items() if key.startswith("climbing:grade:")), None)
    return f"{label}, grade {grade}" if grade else label


def to_geojson(elements: list[dict], bbox: tuple[float, float, float, float] | None = None) -> list[dict]:
    """GeoJSON features for the climbing-related elements among Overpass-shaped
    `elements`, clipped to bbox (south, west, north, east) if given."""
    nodes = {e["id"]: e for e in elements if e["type"] == "node"}
    ways = {e["id"]: e for e in elements if e["type"] == "way"}
    clip = box(bbox[1], bbox[0], bbox[3], bbox[2]) if bbox else None
    out, seen, cache = [], set(), {}
    for e in elements:
        tags = e.get("tags") or {}
        k = kind(tags)
        if not k or (e["type"], e["id"]) in seen:
            continue
        seen.add((e["type"], e["id"]))
        geom = _element_geom(e, e["type"], nodes, ways, cache)
        if geom is None or geom.is_empty:
            continue
        if clip is not None and geom.geom_type != "Point":
            geom = geom.intersection(clip)  # a Dolomites rock relation can span many viewports
            if geom.is_empty:
                continue
        out.append({"type": "Feature", "geometry": mapping(geom.simplify(0.00001)),
                    "properties": {"kind": k, "label": _label(tags, k), "name": tags.get("name", "")}})
    return out


def fetch(south: float, west: float, north: float, east: float) -> dict:
    data = fetch_osm(south, west, north, east)
    extra = osm.fetch_bbox(south, west, north, east, EXTRA_KEYS)
    elements = osm.merge_elements([data["elements"], above_ground(extra["elements"])])
    return {"type": "FeatureCollection", "features": to_geojson(elements, (south, west, north, east))}


if __name__ == "__main__":
    assert kind({"sport": "climbing"}) == "climbing"
    assert kind({"sport": "climbing;bouldering"}) == "climbing"
    assert kind({"sport": "climbing", "leisure": "sports_centre"}) is None  # climbing gym
    assert kind({"sport": "climbing", "building": "yes"}) is None
    assert kind({"climbing": "crag", "natural": "cliff"}) == "climbing"
    assert kind({"natural": "cliff"}) == "cliff"
    assert kind({"natural": "bare_rock"}) == "rock"
    assert kind({"natural": "scree"}) is None
    els = [
        {"type": "node", "id": 1, "lat": 46.0, "lon": 11.0},
        {"type": "node", "id": 2, "lat": 46.0, "lon": 11.1},
        {"type": "node", "id": 3, "lat": 46.1, "lon": 11.1},
        {"type": "node", "id": 4, "lat": 46.05, "lon": 11.05,
         "tags": {"climbing": "crag", "name": "C1", "climbing:grade:uiaa:max": "7"}},
        {"type": "way", "id": 9, "nodes": [1, 2], "tags": {"natural": "cliff"}},
        # A multipolygon with its outer ring split into two open ways.
        {"type": "way", "id": 10, "nodes": [1, 2, 3]},
        {"type": "way", "id": 11, "nodes": [3, 1]},
        {"type": "relation", "id": 12, "tags": {"type": "multipolygon", "natural": "bare_rock"},
         "members": [{"type": "way", "ref": 10, "role": "outer"}, {"type": "way", "ref": 11, "role": "outer"}]},
    ]
    fs = to_geojson(els)
    assert [(f["properties"]["kind"], f["geometry"]["type"]) for f in fs] == \
        [("climbing", "Point"), ("cliff", "LineString"), ("rock", "Polygon")], fs
    assert fs[0]["properties"] == {"kind": "climbing", "label": "climbing=crag, grade 7", "name": "C1"}
    # Clipped to the western half: the cliff and the rock area shrink, the crag stays.
    fs = to_geojson(els, (45.9, 10.9, 46.2, 11.05))
    assert max(c[0] for c in fs[1]["geometry"]["coordinates"]) <= 11.05 + 1e-9
    print("ok")
