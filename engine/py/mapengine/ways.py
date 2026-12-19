"""OSM ways and landcover as rasters for the walking model (mapengine.walk).

fetch() gets the elements (a local Geofabrik extract if the area's region is downloaded, else Overpass);
trail_grade() and osm_cover() paint them on a grid; worldcover() reads ESA WorldCover (global, 10 m) for the gaps
(kept on disk in 0.1 degree chunks);
fill() merges cover layers, the first one that has a value wins; cliffs() are barriers.

Rasters follow rasterio: row 0 is the north edge. Cover cells nobody painted hold UNSET (255); fill() turns
what is left into class 0 ("default"). Multipolygon relations are not read: WorldCover covers their area.
"""
import os
import threading
from functools import lru_cache

import numpy as np
import rasterio
from rasterio.enums import MergeAlg
from rasterio.features import rasterize
from rasterio.transform import from_bounds, from_origin
from rasterio.windows import Window
from rasterio.warp import Resampling, reproject, transform_bounds
import shapely
from shapely.geometry import LineString, Polygon

from . import osm
from .walk import COVER

UNSET = 255
KEYS = frozenset({"highway", "natural", "landuse", "waterway", "man_made", "railway", "tunnel", "building", "power"})

# ---- trail grade: 1 (easy) .. 6 (hard), the worst of the tags that a way carries ----
HIGHWAY = {"path": 2, "bridleway": 2, "track": 2, "steps": 4, "via_ferrata": 6,
           **dict.fromkeys(["footway", "pedestrian", "cycleway", "service", "unclassified", "residential", "tertiary",
                            "secondary", "primary", "living_street", "road", "tertiary_link", "secondary_link"], 1)}
SAC = {"hiking": 1, "mountain_hiking": 2, "demanding_mountain_hiking": 3, "alpine_hiking": 4,
       "demanding_alpine_hiking": 5, "difficult_alpine_hiking": 6}
TRACKTYPE = {"grade1": 1, "grade2": 1, "grade3": 2, "grade4": 3, "grade5": 4}
SURFACE = {"rock": 2, "mud": 3, "scree": 3, "sand": 3, "ground": 2, "dirt": 2, "earth": 2, "grass": 2, "gravel": 2}
VISIBILITY = {"excellent": 1, "good": 1, "intermediate": 2, "bad": 3, "horrible": 4}
SMOOTHNESS = {"excellent": 1, "good": 1, "intermediate": 2, "bad": 3, "very_bad": 4, "horrible": 5,
              "very_horrible": 6, "impassable": 6}

# ---- cover: OSM tag -> class name; painted in this order, the last one wins ----
OSM_COVER = [
    ("landuse", {"meadow": "meadow", "grass": "meadow", "farmland": "meadow", "orchard": "meadow",
                 "vineyard": "meadow", "village_green": "meadow", "recreation_ground": "meadow", "forest": "wood"}),
    ("natural", {"grassland": "meadow", "wood": "wood", "heath": "scrub", "scrub": "scrub", "scree": "scree",
                 "bare_rock": "rock", "rock": "rock", "glacier": "rock"}),
    ("landuse", {"quarry": "rock", "residential": "built", "commercial": "built", "industrial": "built",
                 "retail": "built", "construction": "built", "reservoir": "water", "basin": "water"}),
    ("natural", {"wetland": "wetland", "mud": "wetland", "water": "water"}),
    ("waterway", {"riverbank": "water"}),
]
WATER_LINES = {"river", "canal"}
ADIT = {"adit", "mineshaft"}
# ESA WorldCover class -> cover name (snow and ice count as rock: snow is ignored)
WORLDCOVER = {10: "wood", 20: "scrub", 30: "meadow", 40: "meadow", 50: "built", 60: "rock", 70: "rock", 80: "water",
              90: "wetland", 95: "wetland", 100: "meadow"}
WORLDCOVER_URL = "/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{name}_Map.tif"


def fetch(bounds, crs):
    """OSM elements over projected bounds (minx, miny, maxx, maxy)."""
    w, s, e, n = transform_bounds(crs, "EPSG:4326", *bounds)
    out = osm.fetch_bbox(s, w, n, e, KEYS)
    print(f"OSM: {len(out['elements'])} elements from " + (", ".join(out["regions"]) + " (Geofabrik)" if out["regions"] else "Overpass"))
    return out["elements"]


_LAST = None  # (elements, crs, [(element, geometry)]): the rasters of one grid (cover, trails, levels...) share them


def _geoms(elements, crs):
    """[(way id, tags, shapely geometry in crs)] for every tagged way: a polygon if closed, else a line. Projected in
    one vectorised call; the geometries are kept for the next call with the same elements list and crs (the tags
    are read again: a caller may change them)."""
    global _LAST
    last = _LAST
    if last and last[0] is elements and last[1] == crs:
        return [(e["id"], e["tags"], g) for e, g in last[2]]
    from pyproj import Transformer
    to = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    nodes = {e["id"]: (e["lon"], e["lat"]) for e in elements if e["type"] == "node"}
    keep, gs = [], []
    for e in elements:
        if e["type"] != "way" or not e.get("tags"):
            continue
        pts = [nodes[i] for i in e["nodes"] if i in nodes]
        if len(pts) < 2:
            continue
        g = Polygon(pts) if pts[0] == pts[-1] and len(pts) >= 4 else LineString(pts)
        if g.is_valid and not g.is_empty:
            keep.append(e)
            gs.append(g)
    gs = shapely.transform(np.array(gs, object), lambda c: np.column_stack(to(c[:, 0], c[:, 1]))) if gs else []
    _LAST = (elements, crs, list(zip(keep, gs)))
    return [(e["id"], e["tags"], g) for e, g in zip(keep, gs)]


def way_grade(tags, level=False):
    """Trail grade 1..6 of a way, 0 if it is not a walkable way (no `highway`, a motorway, a tunnel, no visibility).
    level=True: judge a bridge or tunnel as a way of its own (a tunnel is allowed; an adit has no `highway`)."""
    base = HIGHWAY.get(tags.get("highway", ""))
    if base is None and level and tags.get("man_made") in ADIT:
        base = 3
    if base is None or tags.get("tunnel") == "culvert" or tags.get("trail_visibility") == "no" \
            or (tags.get("tunnel") == "yes" and not level):
        return 0
    base = TRACKTYPE.get(tags.get("tracktype"), base) if tags.get("highway") == "track" else base
    return max(base, SAC.get(tags.get("sac_scale"), 0), SURFACE.get(tags.get("surface"), 0),
               VISIBILITY.get(tags.get("trail_visibility"), 0), SMOOTHNESS.get(tags.get("smoothness"), 0))


def trail_grade(elements, bounds, crs, shape, exclude=()):
    """uint8 raster of the trail grade, 0 = no trail. Where ways cross, the easiest one wins.
    exclude: way ids that are a level of their own (levels())."""
    ways = sorted(((way_grade(t), g) for i, t, g in _geoms(elements, crs)
                   if g.geom_type == "LineString" and i not in exclude), key=lambda x: -x[0])
    ways = [(g, geom) for g, geom in ways if g]
    if not ways:
        return np.zeros(shape, np.uint8)
    return rasterize([(geom, g) for g, geom in ways], shape, transform=from_bounds(*bounds, shape[1], shape[0]),
                     dtype=np.uint8, merge_alg=MergeAlg.replace)


def levels(elements, bounds, crs, shape):
    """Bridges (+1) and tunnels (-1) as walk.graph levels, and their way ids (leave them out of trail_grade).
    A level is the cells along the way, in order, in this grid (row 0 north): [{"cells", "level", "grade"}].
    A way shorter than 2 cells, or not fully inside the grid, stays on the ground (it is not returned)."""
    H, W = shape
    cell = (bounds[2] - bounds[0]) / W
    out, ids = [], set()
    for i, t, g in _geoms(elements, crs):
        lev = -1 if t.get("tunnel") == "yes" or t.get("man_made") in ADIT else \
            1 if t.get("bridge") not in (None, "no", "boardwalk") else 0
        grade = way_grade(t, level=True)
        if not lev or not grade or g.geom_type != "LineString" or g.length < 2 * cell:
            continue
        d = np.linspace(0, g.length, int(g.length / (cell / 2)) + 1)
        xy = np.array([g.interpolate(x).coords[0] for x in d])
        r, c = ((bounds[3] - xy[:, 1]) / cell).astype(int), ((xy[:, 0] - bounds[0]) / cell).astype(int)
        if r.min() < 0 or c.min() < 0 or r.max() >= H or c.max() >= W:
            continue
        cells = r * W + c
        cells = cells[np.r_[True, cells[1:] != cells[:-1]]]
        if len(cells) >= 3:
            out.append({"cells": cells, "level": lev, "grade": grade})
            ids.add(i)
    return out, ids


NOT_BUILT = {"proposed", "planned", "construction"}


def mask(elements, bounds, crs, shape, test, exclude=()):
    """bool raster (row 0 north) of the ways whose tags pass test(tags): lines (all touched cells) and closed areas.
    exclude: way ids to leave out (e.g. the levels from levels())."""
    shapes = [(g, 1) for i, t, g in _geoms(elements, crs) if i not in exclude and test(t)]
    if not shapes:
        return np.zeros(shape, bool)
    return rasterize(shapes, shape, transform=from_bounds(*bounds, shape[1], shape[0]), all_touched=True).astype(bool)


def osm_cover(elements, bounds, crs, shape):
    """uint8 raster of cover classes (index into walk.COVER) from OSM areas and rivers; UNSET elsewhere."""
    geoms = _geoms(elements, crs)
    shapes = []
    for key, table in OSM_COVER:
        shapes += [(g, COVER.index(table[t[key]])) for _, t, g in geoms if g.geom_type == "Polygon" and t.get(key) in table]
    shapes += [(g, COVER.index("water")) for _, t, g in geoms if g.geom_type == "LineString" and t.get("waterway") in WATER_LINES]
    out = np.full(shape, UNSET, np.uint8)
    if shapes:  # all_touched: a river one cell wide stays 8-connected
        rasterize(shapes, out=out, transform=from_bounds(*bounds, shape[1], shape[0]), all_touched=True,
                  merge_alg=MergeAlg.replace)
    return out


WC_RES, WC_CHUNK = 1 / 12000, 1200  # degrees a WorldCover cell (~10 m); cells a cached chunk side (0.1 degree)


@lru_cache(maxsize=64)
def _worldcover_chunk(i, j):
    """WorldCover codes (uint8, row 0 north) of the 0.1 degree chunk whose south-west corner is (i / 10, j / 10)
    degrees: from the disk cache (CACHE_ROOT/worldcover), else read once from its 3 degree COG (~1.5 s)."""
    from .cache import CACHE_ROOT
    path = CACHE_ROOT / "worldcover" / f"{i}_{j}.npz"
    if path.exists():
        os.utime(path)  # used: cache.trim keeps the most recently used
        return np.load(path)["a"]
    lat, lon = j // 30 * 3, i // 30 * 3  # the COG: 3 x 3 degrees, 30 x 30 chunks
    name = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(WORLDCOVER_URL.format(name=name)) as ds:
            a = ds.read(1, window=Window((i - lon * 10) * WC_CHUNK, ((lat + 3) * 10 - j - 1) * WC_CHUNK, WC_CHUNK, WC_CHUNK))
    except rasterio.errors.RasterioIOError as err:  # no tile there (the sea), or no network: not kept on disk
        print(f"WorldCover tile {name}: not available ({err})")
        return np.zeros((WC_CHUNK, WC_CHUNK), np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.npz")
    np.savez_compressed(tmp, a=a)
    os.replace(tmp, path)  # atomic: another process or thread may write the same chunk
    return a


def worldcover(bounds, crs, shape):
    """ESA WorldCover 10 m as cover classes, from the cached chunks that hold the bounds; UNSET where it has no data."""
    w, s, e, n = transform_bounds(crs, "EPSG:4326", *bounds)
    i0, i1, j0, j1 = int(np.floor(w * 10)), int(np.floor(e * 10)), int(np.floor(s * 10)), int(np.floor(n * 10))
    C = WC_CHUNK
    mosaic = np.zeros(((j1 - j0 + 1) * C, (i1 - i0 + 1) * C), np.uint8)
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            mosaic[(j1 - j) * C:(j1 - j + 1) * C, (i - i0) * C:(i - i0 + 1) * C] = _worldcover_chunk(i, j)
    raw = np.zeros(shape, np.uint8)
    reproject(mosaic, raw, src_transform=from_origin(i0 / 10, (j1 + 1) / 10, WC_RES, WC_RES), src_crs="EPSG:4326",
              dst_transform=from_bounds(*bounds, shape[1], shape[0]), dst_crs=crs, resampling=Resampling.mode,
              src_nodata=0, dst_nodata=0)
    out = np.full(shape, UNSET, np.uint8)
    for code, name in WORLDCOVER.items():
        out[raw == code] = COVER.index(name)
    return out


def fill(*layers):
    """Merge cover layers: the first with a value (not UNSET) wins; what is left becomes class 0 (default)."""
    out = layers[0].copy()
    for layer in layers[1:]:
        out = np.where(out == UNSET, layer, out)
    return np.where(out == UNSET, 0, out).astype(np.uint8)


def cliffs(elements, bounds, crs, shape, trail=None):
    """bool raster (row 0 north) of the cells an OSM cliff (natural=cliff) touches: a barrier, whatever the slope
    (as the page's Impassable overlay, barriers.js). trail: trail_grade() on the same grid; its cells stay open (a
    path or a via ferrata over a cliff is a way)."""
    m = mask(elements, bounds, crs, shape, lambda t: t.get("natural") == "cliff")
    return m if trail is None else m & (trail == 0)
