"""Highline anchor finder, v1 (docs/anchor-finding.md).

A point is an anchor when something can hold the line there (a tree, rock, a
cliff edge, a guard rail...) and, in at least one direction, the surface is at
least D below the rig point at the horizontal distance W, with nothing higher
than the rig point on the way ("clean"). Works on a 1 m grid in EPSG:25832 (the
PAT LiDAR grid). prepare() does the costly ray march once per area (measured
from the ground), evaluate() applies D and the sling max to it; both are pure,
so tests can feed them a synthetic terrain. The map reads 500 m UTM tiles of
prepare() results, cached (get_tile): heat_tile() for the heat map tiles, view()
for the anchors and lines of a view.
"""
from __future__ import annotations

import gzip
import io
import json
import math
import os
import pickle
import re
import threading
import time
from collections import Counter, OrderedDict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import numpy as np
import rasterio
import shapely
from numpy.lib.stride_tricks import sliding_window_view
from rasterio import features
from rasterio.transform import from_bounds, from_origin
from rasterio.warp import Resampling, reproject, transform, transform_bounds
from PIL import Image
from shapely.geometry import Point, Polygon
from shapely.strtree import STRtree

from mapengine import dem, osm
from mapengine.cache import CACHE_ROOT

from . import areas, climbing, infra
from .geometry import _element_geom, build_all_indices
from .landuse import _BLOCKED, _LABELS, get_or_fetch_raster
from .landuse import labels as _labels
from .overpass import fetch_osm, parse_osm

UTM = "EPSG:25832"
N_DIRS = 32
EXTRA_KEYS = frozenset({"sport", "climbing", "boundary", "hazard"})  # not in feature_map's keys
STRIDE = 2             # cell candidates on a 2 m lattice (thinning keeps one per 5 m anyway)

# Rig height h_A by kind: bolts sit at the ground (0 m) on rock and guard rails;
# slings on trees and forest go up to h_max (the "Sling max" input, default 2 m).
BOLT_H = 0.0

# Rock signal terms, measured on 8 cached LiDAR areas (forest p99 at 2140-2180 m in
# the Dolomites; rock share jumps 100-200 m above it). ponytail: fixed treeline,
# local "forest p99 + 150 m" if one number misfits other valleys.
STEEP_DEG = 50     # steep-area term: > half of a 13 x 13 m window steeper than this
ALPINE_M = 2150    # altitude term

# Anchor types: confidence (docs, section 4) and whether the standing test applies.
TYPES = {
    "climbing_top": 1.0, "tree": 0.8, "cliff": 0.6, "guard_rail": 0.6,
    "rock_surface": 0.4, "rock_wall": 0.4, "forest": 0.3,
}
# No standing test: slung or bolted from a rope. Rock with no walkable ground
# within 3 m is a "rock_wall" anchor: bolts in the face (rope access).
_NO_STANDING = {"tree", "forest", "guard_rail", "rock_surface"}
_ROCK_TYPES = {"climbing_top", "cliff", "rock_surface", "rock_wall"}

_MOTOR = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
          "service", "living_street", "motorway_link", "trunk_link", "primary_link",
          "secondary_link", "tertiary_link", "road"}
_RAIL = {"rail", "light_rail", "narrow_gauge", "tram", "subway", "funicular"}
_HARD_SAC = {"alpine_hiking", "demanding_alpine_hiking", "difficult_alpine_hiking"}

# Legacy park-line blockers that do not block the W stub: rock under a highline is normal.
ROCK_TAGS = {"bare_rock", "rock", "stone", "arete", "scree", "earth_bank", "blockfield"}

WEIGHTS = {"drop": 0.25, "anchor": 0.25, "sector": 0.15, "rock": 0.15, "access": 0.10, "data": 0.10}
WARN_FACTOR = 0.7


# ---------------------------------------------------------------------------
# Grid helpers
# ---------------------------------------------------------------------------

class Grid:
    """1 m cells, row 0 at the north edge. x0/ytop: the outer corner in EPSG:25832."""

    def __init__(self, x0: float, ytop: float, nx: int, ny: int):
        self.x0, self.ytop, self.nx, self.ny = x0, ytop, nx, ny
        self.transform = from_origin(x0, ytop, 1, 1)

    @property
    def shape(self):
        return self.ny, self.nx

    def xy(self, rows, cols):
        return self.x0 + np.asarray(cols) + 0.5, self.ytop - np.asarray(rows) - 0.5

    def rc(self, x, y):
        return (np.floor(self.ytop - np.asarray(y)).astype(int),
                np.floor(np.asarray(x) - self.x0).astype(int))

    def sampler(self, a):
        """Bilinear sampling of raster a at UTM points (clamped at the edges)."""
        def f(x, y):
            c = np.asarray(x) - self.x0 - 0.5
            r = self.ytop - np.asarray(y) - 0.5
            c0 = np.clip(np.floor(c).astype(int), 0, self.nx - 2)
            r0 = np.clip(np.floor(r).astype(int), 0, self.ny - 2)
            fc, fr = np.clip(c - c0, 0, 1), np.clip(r - r0, 0, 1)
            return ((a[r0, c0] * (1 - fc) + a[r0, c0 + 1] * fc) * (1 - fr)
                    + (a[r0 + 1, c0] * (1 - fc) + a[r0 + 1, c0 + 1] * fc) * fr)
        return f

    def rasterize(self, shapes, dtype="float32"):
        shapes = [(g, v) for g, v in shapes if g is not None and not g.is_empty]
        if not shapes:
            return np.zeros(self.shape, dtype)
        return features.rasterize(shapes, out_shape=self.shape, transform=self.transform,
                                  fill=0, dtype=dtype, all_touched=True)


def _sep(a, r, fn, mode="edge", fill=0.0):
    """Separable (2r+1)² window filter: fn over rows, then over columns."""
    if r <= 0:
        return a.copy()
    k = 2 * r + 1
    p = np.pad(a, r, mode=mode) if mode == "edge" else np.pad(a, r, mode="constant", constant_values=fill)
    a1 = fn(sliding_window_view(p, k, axis=1), axis=-1)
    return fn(sliding_window_view(a1, k, axis=0), axis=-1)


def slope_deg(z):
    """Slope of the 5×5-smoothed surface, in degrees."""
    gy, gx = np.gradient(_sep(z, 2, np.mean), 1.0)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


# ---------------------------------------------------------------------------
# Inputs: DEM, landuse, OSM
# ---------------------------------------------------------------------------

def ground(grid: Grid):
    """(z, lidar): DTM heights on the grid and where they come from PAT LiDAR.
    0.5 m sheets go in with a 2×2 maximum (higher ground is the safe side for both
    tests); Mapterhorn fills the rest (bilinear)."""
    wsen = transform_bounds(UTM, "EPSG:4326", grid.x0, grid.ytop - grid.ny, grid.x0 + grid.nx, grid.ytop)
    z = np.full(grid.shape, np.nan, np.float32)
    for src in dem.SOURCES:
        for path in src["paths"](wsen, False):  # the endpoint prefetched them
            ds = dem.open_ds(path)
            if ds is not None:
                _fill(z, rasterio.band(ds, 1), ds.nodata, grid, Resampling.max)
    lidar = ~np.isnan(z)
    if not lidar.all():
        m, mt = _mapterhorn_mosaic(wsen)
        _fill(z, m, np.nan, grid, Resampling.bilinear, src_transform=mt, src_crs="EPSG:3857")
    return z, lidar


SURFACES = ("dsm", "dtm")  # top surface for the clean / drop tests and the lines; the UI's choice
CROWN_R = 3.0              # m: within this of a tree or forest anchor, its own crown is not an obstacle


def dsm_surface(grid: Grid, z):
    """The PAT DSM (first return: tree tops, roofs) on the grid, 2 x 2 maximum of
    the 0.5 m sheets; the DTM z where a sheet is missing, and never below z."""
    wsen = transform_bounds(UTM, "EPSG:4326", grid.x0, grid.ytop - grid.ny, grid.x0 + grid.nx, grid.ytop)
    S = np.full(grid.shape, np.nan, np.float32)
    for path in dem.pat05_dsm_paths(wsen, False):  # the caller prefetched them
        ds = dem.open_ds(path)
        if ds is not None:
            _fill(S, rasterio.band(ds, 1), ds.nodata, grid, Resampling.max)
    return np.where(np.isnan(S), z, np.fmax(S, z)).astype(np.float32)


def _fill(dst, source, nodata, grid, resampling, **src):
    tmp = np.full_like(dst, np.nan)
    reproject(source=source, destination=tmp, src_nodata=nodata, dst_nodata=np.nan,
              dst_transform=grid.transform, dst_crs=UTM, resampling=resampling, **src)
    tmp[(tmp < -1000) | (tmp > 9000)] = np.nan
    hole = np.isnan(dst) & ~np.isnan(tmp)
    dst[hole] = tmp[hole]


def _mapterhorn_mosaic(wsen, z=15):
    """Mapterhorn (else Copernicus) heights over a WGS84 bbox as one EPSG:3857 array."""
    w, s, e, n = wsen
    size = 2 * dem.ORIGIN / 2 ** z
    (mx0, my0), (mx1, my1) = dem.merc(w, s), dem.merc(e, n)
    tx0, tx1 = int((mx0 + dem.ORIGIN) // size), int((mx1 + dem.ORIGIN) // size)
    ty0, ty1 = int((dem.ORIGIN - my1) // size), int((dem.ORIGIN - my0) // size)
    m = np.empty(((ty1 - ty0 + 1) * dem.DIM, (tx1 - tx0 + 1) * dem.DIM), np.float32)
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            h = np.full((dem.DIM, dem.DIM), np.nan, np.float32)
            dem.fill_base(h, z, tx, ty)
            m[(ty - ty0) * dem.DIM:(ty - ty0 + 1) * dem.DIM, (tx - tx0) * dem.DIM:(tx - tx0 + 1) * dem.DIM] = h
    m[m == 0] = np.nan  # fill_base's "nothing answered"; no real 0 m ground in the Alps
    return m, from_origin(-dem.ORIGIN + tx0 * size, dem.ORIGIN - ty0 * size, size / dem.DIM, size / dem.DIM)


_lab_memo: OrderedDict = OrderedDict()  # id(image) -> (image, labels)


def labels(img):
    """landuse.labels, kept for the last block images: one block image serves the
    16 tiles of its block, and the palette match costs ~0.3 s."""
    with _lock:
        hit = _lab_memo.get(id(img))
    if hit is not None and hit[0] is img:
        return hit[1]
    lab = _labels(img)
    with _lock:
        _lab_memo[id(img)] = (img, lab)
        while len(_lab_memo) > BLOCK_CACHE + 2:
            _lab_memo.popitem(last=False)
    return lab


def landuse_labels(raster, bbox, grid: Grid):
    """Landuse label index per grid cell (-1: none), from the osmlanduse image over
    bbox (south, west, north, east), mapped linearly like landuse.type_at."""
    lab = np.full(grid.shape, -1, np.int16)
    if raster is None:
        return lab
    src = labels(raster)
    south, west, north, east = bbox
    reproject(source=src, destination=lab, src_transform=from_bounds(west, south, east, north, src.shape[1], src.shape[0]),
              src_crs="EPSG:4326", src_nodata=-1, dst_transform=grid.transform, dst_crs=UTM,
              dst_nodata=-1, resampling=Resampling.nearest)
    return lab


def _num(v):
    m = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)", str(v or ""))
    return float(m.group(1)) if m else None


def roles(t: dict) -> set[str]:
    """What an OSM element is for the anchor finder: anchor kinds, obstacles, hazards."""
    g, r = t.get, set()
    nat, lu = g("natural"), g("landuse")
    if nat == "tree":
        r.add("tree")
    elif nat == "tree_row":
        r.add("tree_row")
    if nat == "wood" or lu == "forest":
        r.add("forest")
    if nat == "cliff":
        r |= {"cliff", "rock"}
    if nat in ("bare_rock", "arete", "ridge"):
        r.add("rock")
    if nat in ("stone", "rock") or g("geological") == "hoodoo":
        r.add("rock")
    if nat in ("scree", "shingle", "earth_bank", "sand"):
        r.add("loose")
    if climbing.kind(t) == "climbing":
        r.add("climbing")
        if g("climbing") == "route_top" or (g("climbing") == "crag" and g("climbing:bolted") == "yes"):
            r.add("climbing_top")
    if g("climbing:restriction") in ("yes", "partly"):
        r.add("restriction")
    if g("barrier") == "guard_rail":
        r.add("guard_rail")
    if g("barrier") == "retaining_wall" or lu == "quarry":
        r.add("false_rim")
    if "building" in t and g("building") != "no":
        r.add("building")
    if lu in ("residential", "industrial", "commercial", "retail"):
        r.add("built")
    underground = g("tunnel", "no") != "no" or g("location") in ("underground", "underwater")
    hw = g("highway")
    if hw:
        r.add("access")
        if hw in _MOTOR and not underground:
            r.add("road")
    if g("railway") in _RAIL and not underground:
        r.add("rail")
    if g("bridge", "no") != "no" and r & {"road", "rail"}:
        r.add("bridge")
    k = infra.kind(t)
    if k in ("power", "aerialway", "wire"):
        r.add("wire")
    if k in ("tall", "support") or g("man_made") in ("cross", "bridge"):
        r.add("structure")
    if g("hazard") == "landslide" or g("geological") == "landslide":
        r.add("ground_hazard")
    if g("boundary") in ("protected_area", "national_park") or g("leisure") == "nature_reserve":
        r.add("protected")
    if g("waterway") or nat == "water":
        r.add("water")
    return r


def osm_features(elements):
    """[(roles, tags, geometry in UTM, "type/id")] for the elements with a role."""
    nodes = {e["id"]: e for e in elements if e["type"] == "node"}
    ways = {e["id"]: e for e in elements if e["type"] == "way"}
    rows, cache = [], {}
    for e in elements:
        tags = e.get("tags")
        if not tags:  # most elements are bare way nodes: no role
            continue
        rl = roles(tags)
        if not rl:
            continue
        g = _element_geom(e, e["type"], nodes, ways, cache)
        if g is not None and not g.is_empty:
            rows.append((rl, tags, g, f"{e['type']}/{e['id']}"))
    if not rows:
        return []
    geoms = _to_utm([g for _, _, g, _ in rows])
    return [(rl, t, g, ref) for (rl, t, _, ref), g in zip(rows, geoms)]


def _to_utm(geoms):
    geoms = np.array(geoms, dtype=object)
    if not len(geoms):
        return geoms
    c = shapely.get_coordinates(geoms)
    xs, ys = transform("EPSG:4326", UTM, c[:, 0].tolist(), c[:, 1].tolist())
    return shapely.set_coordinates(geoms, np.column_stack([xs, ys]))


def legacy_blockers(base_elements, mid_lat):
    """The park-line finder's blockers (geometry.build_all_indices: feature_map.csv
    and the other anchors' trunks) in UTM: [(geom, los, buffer, "type/id")]. A
    trunk is keyed by its node, so an anchor can skip its own. Rock and
    geological tags are left out (ROCK_TAGS)."""
    anchors_, elements, nodes, ways = parse_osm({"elements": base_elements})
    _, records = build_all_indices(elements, nodes, ways, anchors_, mid_lat=mid_lat)
    keep = [r for r in records if (r.is_los_blocker or r.is_buf_blocker)
            and not (r.category == "geological" or (r.category == "natural" and r.label in ROCK_TAGS))]
    geoms = _to_utm([r.geom for r in keep])
    return [(g, r.is_los_blocker, r.is_buf_blocker,
             f"node/{r.anchor_id}" if r.anchor_id is not None else f"{r.osm_type}/{r.osm_id}")
            for r, g in zip(keep, geoms)]


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

# Soft limits of the heatmap: a direction scores 1 when it fully passes, and the
# ramps below show how near a miss is (docs, section 7).
CLEAN_TOL = 0.1   # m: ground this little above the rig point still counts as clean (LiDAR noise)
CLEAN_MAX = 1.0   # m: from here the clean term is 0
STAND_OK, STAND_MAX = 40.0, 50.0  # standing: walkable below 40°, term 0 from 50°


def _blocker_rasters(grid, legacy, lu, clearance, ownable):
    """The park-line blockers as rasters for the ray march: (strip, corridor,
    strip_own, corridor_own, lu_block, lu_corr). strip / corridor: blockers that no
    candidate owns, buffered by 0.25 m / the corridor half-width. *_own: those a
    candidate can own (its trunk, its guard rail) as 1-based ids from `ownable`,
    so that candidate can skip its own. lu_block: blocking landuse raster classes,
    lu_corr: the same, widened by the corridor."""
    def ras(items, dtype):
        return grid.rasterize(items, dtype)
    c = clearance
    strip = ras([(g.buffer(0.25), 1) for g, l, _, k in legacy if l and k not in ownable], "uint8") > 0
    corr = ras([(g.buffer(c), 1) for g, _, b, k in legacy if b and k not in ownable and c > 0], "uint8") > 0
    strip_own = ras([(g.buffer(0.25), ownable[k]) for g, l, _, k in legacy if l and k in ownable], "int32")
    corr_own = ras([(g.buffer(c), ownable[k]) for g, _, b, k in legacy if b and k in ownable and c > 0], "int32")
    lu_block = _BLOCKED[lu]
    lu_corr = _sep(lu_block.astype(np.uint8), max(1, math.ceil(c)), np.max) > 0
    return strip, corr, strip_own, corr_own, lu_block, lu_corr


def _lines(g):
    """The linework of a geometry: lines as they are, polygon outlines in order."""
    if g.geom_type in ("Polygon", "MultiPolygon"):
        g = g.boundary
    return [p for p in shapely.get_parts(g) if p.geom_type == "LineString"]


def _resample(g, step=3.0):
    """Points every `step` m along a line geometry, with the line's bearing there."""
    out = []
    for ln in _lines(g):
        L = ln.length
        ds = np.arange(step / 2, L, step) if L > step else np.array([L / 2])
        p = shapely.get_coordinates(shapely.line_interpolate_point(ln, ds))
        a = shapely.get_coordinates(shapely.line_interpolate_point(ln, np.clip(ds - 0.5, 0, L)))
        b = shapely.get_coordinates(shapely.line_interpolate_point(ln, np.clip(ds + 0.5, 0, L)))
        brg = np.degrees(np.arctan2(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])) % 360
        out.extend(zip(p[:, 0], p[:, 1], brg))
    return out


def _sector(ok):
    """Largest run of passing directions, circular: (first index, count)."""
    n = len(ok)
    if ok.all():
        return 0, n
    i0 = int(np.argmin(ok))  # a failing direction: runs can't wrap past it
    best, start, run_s, run = (0, 0), None, 0, 0
    for j in range(1, n + 1):
        k = (i0 + j) % n
        if ok[k]:
            if run == 0:
                run_s = k
            run += 1
            if run > best[1]:
                best = (run_s, run)
        else:
            run = 0
    return best


def _wedge(x, y, a_deg, width_deg, r):
    if width_deg >= 360:
        return Point(x, y).buffer(r)
    t = np.radians(np.linspace(a_deg, a_deg + width_deg, max(3, int(width_deg / 5) + 1)))
    return Polygon([(x, y), *zip(x + r * np.sin(t), y + r * np.cos(t))])


# The cached march stays valid for any D >= D_MIN and sling max <= H_LIMIT: it
# measures from the ground (drop0, excess0), and evaluate() adds the rig height.
D_MIN = 5.0
H_LIMIT = 5.0
# Reach: an anchor must be at most a distance from the nearest highway=* (road,
# track, path) and at most a height above or below that point. Measured in
# prepare(), applied in evaluate() to the anchors and the heat (None: off).
# REACH_M is also the largest distance allowed: OSM is fetched that far around.
REACH_M = 1000.0
REACH_DEFAULT = (100.0, 20.0)  # (m, m), the UI's defaults


class Core:
    """One prepare() result: the costly, parameter-light part of the analysis."""
    __slots__ = ("grid", "inner", "cand", "px", "py", "rr", "cc", "zc", "cap", "drop0", "excess0",
                 "block0", "on_lu", "st", "exempt", "rock", "lidar", "hz", "w", "stats", "path_d", "path_dz")


def prepare(grid: Grid, inner, z, lidar, feats, lu, w=10.0, legacy=None, clearance=1.0,
            h_cap=H_LIMIT, d_min=D_MIN, ground_at=None, S=None):
    """The ray march for every candidate, measured from its own ground, so that
    evaluate() can apply any D >= d_min and sling max <= h_cap without marching
    again. S: the top surface the clean and drop tests read (dsm_surface, or None:
    the DTM z itself); the rig point, slopes, rock signal, reach and the ground
    under blockers read z. drop0 = z(p) - S(at W) per direction; excess0 = the
    highest rise of S above z(p) on the way, except within CROWN_R of a tree or
    forest anchor, where its own crown is (the ground is read there); the march stops at h_cap + CLEAN_MAX, where no
    rig height can make it clean); block0 = the highest park-line blocker on the
    first W m, as its ground height above z(p) (-inf: none; +inf: the anchor
    stands on blocking landuse). evaluate() counts a blocker only if it is less
    than D below the rig point.
    path_d / path_dz: each candidate's distance to the nearest highway=* and the
    height difference to that point; ground_at(xs, ys) gives UTM heights there
    (default: the grid itself, NaN outside it; NaN skips the height test).
    Inputs as analyse()."""
    k_ = Core()
    k_.grid, k_.inner, k_.w, k_.stats = grid, inner, w, {}
    tally = lambda stage, kinds: k_.stats.__setitem__(stage, dict(Counter(kinds)))
    nodata = np.isnan(z)
    z = np.where(nodata, np.nanmedian(z) if not nodata.all() else 0, z).astype(np.float32)
    S = z if S is None else np.where(np.isnan(S), z, np.fmax(S, z)).astype(np.float32)
    slope = slope_deg(z)
    by = lambda role: [(rl, t, g, ref) for rl, t, g, ref in feats if role in rl]
    rast = lambda role, buf=0.0, val=1: grid.rasterize([(g.buffer(buf) if buf else g, val) for _, _, g, _ in by(role)])

    # The surface both tests read is the DTM itself for now: the OSM top-surface
    # estimate is off (its coarse forest blocked cliff tops). A LiDAR DSM goes here.
    forest = (rast("forest") > 0) | (lu == _LABELS.index("forest"))

    # Prefilter (safe): heat > 0 needs a drop above D/2 >= d_min/2 at W in some
    # direction, and drop0 + h <= z(p) - min S + h. min S over a square that holds
    # every cell the bilinear samples at W read (W + 1.5 m from the cell centre),
    # and h = the candidate's own rig cap (0 for bolts): exact, not a heuristic.
    Smin = _sep(S, math.ceil(w) + 2, np.min, mode="const", fill=np.inf)
    cx0, cy0, cx1, cy1 = inner
    gx, gy = grid.xy(np.arange(grid.ny), np.arange(grid.nx))
    inside = ((gy >= cy0) & (gy < cy1))[:, None] & ((gx >= cx0) & (gx < cx1))[None, :]
    bad = _sep(nodata.astype(np.uint8), math.ceil(w), np.max) > 0
    pre = lambda h: z + h - Smin >= d_min / 2

    # Rock signal (docs, section 4).
    osm_rock = (rast("rock", 5) > 0) | (rast("climbing", 20) > 0)
    bare = lu == _LABELS.index("bare")
    steep = _sep((slope > STEEP_DEG).astype(np.float32), 6, np.mean) >= 0.5
    rock = np.clip(0.6 * osm_rock + 0.3 * bare + 0.3 * steep + 0.2 * (z > ALPINE_M), 0, 1)
    rock[rast("loose") > 0] = 0

    # Candidates: cells (rock surface, forest) and OSM points. cap: the highest rig
    # height of the kind (0 for bolts); evaluate() uses min(sling max, cap).
    lattice = np.zeros(grid.shape, bool)
    lattice[::STRIDE, ::STRIDE] = True
    c = lattice & inside & ~bad
    cand = []  # (x, y, cap, type, ref, osm bearing of the drop or None)
    rocky = c & (rock >= 0.5)
    r_, c_ = np.nonzero(rocky & pre(BOLT_H))
    cand += [(x, y, BOLT_H, "rock_surface", None, None) for x, y in zip(*grid.xy(r_, c_))]
    r_, c_ = np.nonzero(c & ~rocky & forest & pre(h_cap))
    cand += [(x, y, np.inf, "forest", None, None) for x, y in zip(*grid.xy(r_, c_))]
    for _, t, g, ref in by("tree"):
        circ, ht = _num(t.get("circumference")), _num(t.get("height"))
        if (circ is not None and circ < 0.6) or (ht is not None and ht < 8):
            continue
        cand.append((g.x, g.y, 0.5 * (ht or 20), "tree", ref, None))
    for _, t, g, ref in by("tree_row"):
        cand += [(x, y, 10.0, "tree", ref, None) for x, y, _ in _resample(g)]
    for _, t, g, ref in by("climbing_top"):
        pts = [(g.x, g.y)] if g.geom_type == "Point" else []
        cand += [(x, y, BOLT_H, "climbing_top", ref, None) for x, y in pts]
    for _, t, g, ref in by("cliff"):  # OSM: the drop is on the right of the way
        cand += [(x, y, BOLT_H, "cliff", ref, (b + 90) % 360) for x, y, b in _resample(g)]
    # Guard rails: every 3 m. OSM has no post positions (way nodes are only its shape);
    # posts stand 1-4 m apart, so the nearest one is within ~1.5 m.
    for _, t, g, ref in by("guard_rail"):
        cand += [(x, y, BOLT_H, "guard_rail", ref, None) for x, y, _ in _resample(g)]
    tally("candidates", (k[3] for k in cand))
    px, py, cap = (np.array([k[i] for k in cand], float).reshape(-1) for i in range(3))
    rr, cc = grid.rc(px, py)
    ok_in = (rr >= 0) & (rr < grid.ny) & (cc >= 0) & (cc < grid.nx)
    hc = np.minimum(h_cap, cap)  # the highest rig height of each candidate
    keep = np.zeros(len(cand), bool)
    ri, ci = rr[ok_in], cc[ok_in]
    keep[ok_in] = inside[ri, ci] & ~bad[ri, ci] & (grid.sampler(z)(px[ok_in], py[ok_in]) + hc[ok_in] - Smin[ri, ci] >= d_min / 2)
    idx = np.nonzero(keep)[0]
    cand = [cand[i] for i in idx]
    px, py, cap, hc, rr, cc = px[idx], py[idx], cap[idx], hc[idx], rr[idx], cc[idx]
    tally("prefilter", (k[3] for k in cand))
    P = len(cand)

    # Ray march, 32 directions, 0.5 m steps to W: the largest rise of the ground
    # above z(p) (terrain at 1 m steps), whether a park-line blocker lies on the
    # first W m, and the drop at W.
    ownable = {ref: i + 1 for i, ref in enumerate(sorted({k[4] for k in cand if k[4]}))}
    own_id = np.array([ownable.get(k[4], 0) for k in cand], np.int32)
    if legacy is not None:
        strip, corr, strip_own, corr_own, lu_block, lu_corr = _blocker_rasters(grid, legacy, lu, clearance, ownable)
    else:
        strip = corr = lu_block = lu_corr = np.zeros(grid.shape, bool)
        strip_own = corr_own = np.zeros(grid.shape, np.int32)
    on_lu = lu_block[rr, cc]  # standing on a blocking landuse class: out, as in the legacy finder
    zs, Ss = grid.sampler(z), grid.sampler(S)
    zc = zs(px, py)
    own_crown = np.array([k[3] in ("tree", "forest") for k in cand], bool)
    steps = np.unique(np.r_[np.arange(0.5, w, 0.5), w])
    th = np.radians(np.arange(N_DIRS) * 360 / N_DIRS)
    UX, UY = np.sin(th), np.cos(th)
    # The drop at W first, for all directions at once: a direction that cannot
    # reach d_min/2 even at h_cap has heat 0, so it is not marched.
    drop0 = (zc[:, None] - Ss(px[:, None] + w * UX, py[:, None] + w * UY)).astype(np.float32)
    # The blockers as one bit raster, read by flat index: bit 1 = line strip and
    # landuse (from 0.5 m), bit 2 = corridor (from c). Own ids only if any exist.
    bits = ((strip | lu_corr).astype(np.uint8) | (corr.astype(np.uint8) << 1)).ravel()
    so, co = strip_own.ravel(), corr_own.ravel()
    has_own = bool(so.any() or co.any())
    excess0 = np.full((P, N_DIRS), -np.inf, np.float32)
    block0 = np.full((P, N_DIRS), -np.inf, np.float32)
    stop = hc + CLEAN_MAX  # from here no rig height of the candidate makes it clean
    for k in range(N_DIRS):
        alive = np.nonzero((drop0[:, k] + hc >= d_min / 2) & ~on_lu)[0]
        for s in steps:
            if not alive.size:
                break
            qx, qy = px[alive] + s * UX[k], py[alive] + s * UY[k]
            e = excess0[alive, k]
            if s == int(s) or s == w:  # the surface at 1 m steps; the ground within an anchor's own crown
                v = Ss(qx, qy)
                if s <= CROWN_R:
                    m = own_crown[alive]
                    v[m] = zs(qx[m], qy[m])
                e = np.maximum(e, v - zc[alive])
                excess0[alive, k] = e
            r, cl = grid.rc(qx, qy)
            fi = r * grid.nx + cl
            mask = 3 if 0 < clearance <= s else 1
            b = (bits[fi] & mask) != 0
            if has_own:
                o = own_id[alive]
                b |= (so[fi] != 0) & (so[fi] != o)
                if mask & 2:
                    b |= (co[fi] != 0) & (co[fi] != o)
            if b.any():  # a blocker here: keep its ground height above z(p), the highest per direction
                bi = alive[b]
                block0[bi, k] = np.maximum(block0[bi, k], zs(qx[b], qy[b]) - zc[bi])
            alive = alive[e < stop[alive]]  # a blocker does not end the march: a higher one may follow
    block0[on_lu] = np.inf

    # Standing: walkable ground (slope < 40°) within 3 m, where the rigger stands.
    # Not the slope at the point: at a rim that window holds the face.
    st = grid.sampler(_sep(slope, 3, np.min))(px, py)
    exempt = np.array([k[3] in _NO_STANDING for k in cand], bool)

    # Keep only the candidates that some D >= d_min and rig height <= hc can give
    # heat > 0: a direction with drop_t > 0 and clean_t > 0 at once, not on blocking
    # landuse, standing_t > 0. Exact: the others add nothing to the heat and are
    # never anchors. Before the reach query, which costs the most here.
    v = (((drop0 + hc[:, None] > d_min / 2) & (excess0 - hc[:, None] < CLEAN_MAX)).any(axis=1)
         & ~on_lu & (exempt | (st < STAND_MAX)))
    idx = np.nonzero(v)[0]
    cand = [cand[i] for i in idx]
    px, py, cap, rr, cc, zc, st, exempt = px[idx], py[idx], cap[idx], rr[idx], cc[idx], zc[idx], st[idx], exempt[idx]
    drop0, excess0, block0, on_lu = drop0[idx], excess0[idx], block0[idx], on_lu[idx]
    P = len(cand)
    tally("viable", (k[3] for k in cand))
    k_.st, k_.exempt = st, exempt
    k_.cand, k_.px, k_.py, k_.rr, k_.cc, k_.zc, k_.cap = cand, px, py, rr, cc, zc, cap
    k_.drop0, k_.excess0, k_.block0, k_.on_lu = drop0, excess0, block0, on_lu
    k_.rock, k_.lidar = rock[rr, cc], lidar[rr, cc]
    roles_ = ("wire", "structure", "road", "rail", "building", "built", "false_rim",
              "ground_hazard", "protected", "restriction", "water", "access")
    k_.hz = {"trees": {r: STRtree([g for _, _, g, _ in by(r)]) for r in roles_},
             "access_tags": [t for _, t, _, _ in by("access")], "restr": by("restriction")}

    # Reach: the nearest point of any highway=* and its height (deduplicated on a 2 m grid).
    k_.path_d = np.full(P, np.inf, np.float32)
    k_.path_dz = np.full(P, np.nan, np.float32)
    acc = k_.hz["trees"]["access"]
    if P and len(acc.geometries):
        pts = shapely.points(px, py)
        (src, tgt), dist = acc.query_nearest(pts, return_distance=True, all_matches=False)
        near = shapely.get_coordinates(shapely.shortest_line(pts[src], acc.geometries[tgt]))[1::2]
        keys, inv = np.unique(np.round(near / 2), axis=0, return_inverse=True)
        if ground_at is None:
            inside = lambda x, y: (x > grid.x0) & (x < grid.x0 + grid.nx - 1) & (y < grid.ytop) & (y > grid.ytop - grid.ny + 1)
            ground_at = lambda x, y: np.where(inside(x, y), zs(x, y), np.nan)
        hz_ = np.asarray(ground_at(keys[:, 0] * 2, keys[:, 1] * 2), float)
        k_.path_d[src] = dist
        k_.path_dz[src] = np.abs(zc[src] - hz_[inv.ravel()])
    return k_


def thin(xs, ys, order, r):
    """Indexes from `order` (best first) such that no kept point has a better one
    within r (r <= 0: all). Greedy, with a grid hash of cell r."""
    if r <= 0:
        return list(order)
    cells, kept = {}, []
    for i in order:
        cx, cy = int(xs[i] // r), int(ys[i] // r)
        if not any((xs[i] - xs[j]) ** 2 + (ys[i] - ys[j]) ** 2 <= r * r
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in cells.get((cx + dx, cy + dy), ())):
            kept.append(i)
            cells.setdefault((cx, cy), []).append(i)
    return kept


def evaluate(k_: Core, d=15.0, h_max=2.0, stats=None, reach=REACH_DEFAULT, thin_r=2.0, heat_only=False):
    """(anchors, heat) of a prepare() result for drop D and sling max h_max: only
    arithmetic on the cached arrays, then hazards and score for the anchors kept.
    anchors: GeoJSON-ready dicts (UTM x, y) of the points that pass every rule.
    heat: a grid raster, 0..1 at each candidate: how near it comes to an anchor
    (1 = passes; soft ramps for the clean margin, the drop and the standing slope;
    0 where a blocker or a blocking landuse decides). reach: (max distance, max
    height difference) to the nearest highway=*; cells beyond either are out of
    the heat and the anchors. None: no reach limit. thin_r: an anchor is kept only
    if no better one (geometric score) lies within this radius: 2 x the corridor
    half-width, the corridor width. heat_only: ([], heat), without the anchors'
    loop (sector, score, hazards): the heat tiles need only the arithmetic."""
    stats = {} if stats is None else stats
    stats.update(k_.stats)
    tally = lambda stage, kinds: stats.__setitem__(stage, dict(Counter(kinds)))
    grid, cand, w = k_.grid, k_.cand, k_.w
    heat = np.zeros(grid.shape, np.float32)
    if not cand:
        return [], heat
    h = np.minimum(h_max, k_.cap)[:, None]
    drop = k_.drop0 + h
    excess = np.maximum(k_.excess0 - h, 0)
    # A park-line blocker counts only within D below the rig point: deeper, the line
    # passes high over it.
    blocked = k_.block0 > h - d
    st, exempt = k_.st, k_.exempt

    clean_t = np.clip(1 - (excess - CLEAN_TOL) / (CLEAN_MAX - CLEAN_TOL), 0, 1)
    drop_t = np.clip((drop - d / 2) / (d / 2), 0, 1)
    geo_ok = (excess <= CLEAN_TOL) & (drop >= d)
    okd = geo_ok & ~blocked
    stand_t = np.where(exempt, 1.0, np.clip((STAND_MAX - st) / (STAND_MAX - STAND_OK), 0, 1))
    near = np.ones(len(cand), bool)
    if reach is not None:  # NaN height (no DEM at the path point): the distance alone decides
        near = (k_.path_d <= reach[0]) & ~(k_.path_dz > reach[1])
    np.maximum.at(heat, (k_.rr, k_.cc), ((clean_t * drop_t * ~blocked).max(axis=1) * stand_t * near).astype(np.float32))
    if heat_only:
        return [], heat
    is_anchor = okd.any(axis=1) & (exempt | (st < STAND_OK)) & near
    tally("ray", (k[3] for k, ok in zip(cand, geo_ok.any(axis=1)) if ok))
    tally("park_line", (k[3] for k, ok in zip(cand, okd.any(axis=1)) if ok))
    tally("standing_and_reach", (k[3] for k, ok in zip(cand, is_anchor) if ok))

    # Geometric terms for every anchor, then thinning (the best within thin_r;
    # data only, the map draws each kept one), then hazards and access for the kept
    # ones only: those queries cost the most.
    step_deg = 360 / N_DIRS
    best = {}
    for i in np.nonzero(is_anchor)[0]:
        x, y, _, typ, ref, osm_dir = cand[i]
        if typ == "rock_surface" and st[i] >= STAND_OK:
            typ = "rock_wall"
        k0, n = _sector(okd[i])
        width = n * step_deg
        a = (k0 * step_deg - step_deg / 2) % 360
        mid = (a + width / 2) % 360
        info = []
        conf = TYPES[typ]
        if osm_dir is not None and abs((osm_dir - mid + 180) % 360 - 180) > width / 2 + 45:
            conf *= 0.5
            info.append("osm_cliff_direction_differs")
        max_drop = float(drop[i][okd[i]].max())
        terms = {
            "drop": float(np.clip((max_drop - d) / d, 0, 1)),
            "anchor": conf,
            "sector": min(1.0, width / 180),
            "rock": float(k_.rock[i]) if typ in _ROCK_TYPES else 1.0,
            "data": 1.0 if k_.lidar[i] else 0.3,
        }
        pre_score = sum(WEIGHTS[t] * v for t, v in terms.items())
        best[i] = (pre_score, i, a, width, terms, info, typ, max_drop)
    order = sorted(best, key=lambda i: -best[i][0])
    best = {i: best[i] for i in thin(k_.px, k_.py, order, thin_r)}
    tally("thinned", (b[6] for b in best.values()))

    trees = k_.hz["trees"]
    hit = lambda role, geom: len(trees[role].query(geom, predicate="intersects")) > 0
    out = []
    for _, i, a, width, terms, info, typ, max_drop in best.values():
        x, y, _, _, ref, _ = cand[i]
        h_a = float(h[i, 0])
        wedge = _wedge(x, y, a, width, w)
        here5, here3 = Point(x, y).buffer(5), Point(x, y).buffer(3)
        warns = []
        if hit("wire", wedge):
            warns.append("wire_in_sector")
        if hit("structure", here5):
            warns.append("structure_near")
        if typ == "guard_rail" or hit("road", here5) or hit("rail", here5):
            warns.append("road_at_anchor")
        elif hit("road", wedge) or hit("rail", wedge):
            warns.append("road_below")
        if hit("building", wedge) or hit("built", wedge):
            warns.append("building_below")
        if hit("false_rim", here3):
            warns.append("false_rim")
        if hit("ground_hazard", here5):
            warns.append("ground_hazard")
        if hit("protected", Point(x, y)):
            warns.append("protected_area")
        near = [t for _, t, g, _ in k_.hz["restr"] if g.distance(Point(x, y)) <= 50]
        if near:
            warns.append("climbing_restriction")
            info = info + [t["climbing:restriction:time_description"] for t in near
                           if "climbing:restriction:time_description" in t]
        if hit("water", wedge):
            info = info + ["water_below"]
        dist, sac = 1e9, None
        if len(trees["access"].geometries):
            j, dd = trees["access"].query_nearest(Point(x, y), return_distance=True)
            dist, sac = float(dd[0]), k_.hz["access_tags"][int(j[0])].get("sac_scale")
        terms = {**terms, "access": float(np.clip(1 - (dist - 50) / 450, 0, 1)) * (0.7 if sac in _HARD_SAC else 1)}
        score = sum(WEIGHTS[t] * v for t, v in terms.items()) * WARN_FACTOR ** len(warns)
        out.append({
            "x": float(x), "y": float(y), "anchor_type": typ, "z": round(float(k_.zc[i]), 1), "h_a": round(h_a, 2),
            "sector_deg": [round(a, 1), round((a + width) % 360 if width < 360 else 360.0, 1)],
            "sector_width_deg": round(width, 1), "max_drop_m": round(max_drop, 1),
            "score": round(score, 3), "score_terms": {t: round(v, 2) for t, v in terms.items()},
            "warnings": warns, "info": info, "dem_lowres": not bool(k_.lidar[i]),
            "osm_refs": [ref] if ref else [],
        })
    return sorted(out, key=lambda a: -a["score"]), heat


def analyse(grid: Grid, inner, z, lidar, feats, lu, h_max=2.0, d=15.0, w=10.0,
            legacy=None, clearance=1.0, stats=None, reach=REACH_DEFAULT, S=None):
    """(anchors, heat) for one area: evaluate(prepare(...)). z: terrain (NaN = no
    data); lidar: the LiDAR mask; feats: osm_features; lu: landuse_labels; legacy:
    legacy_blockers (None skips them); clearance: the corridor half-width, as
    /spots' clearance_m; stats: filled with the count of each anchor type after
    each stage."""
    k_ = prepare(grid, inner, z, lidar, feats, lu, w, legacy, clearance,
                 h_cap=max(H_LIMIT, h_max), d_min=min(D_MIN, d), S=S)
    return evaluate(k_, d, h_max, stats, reach, 2 * clearance)


COARSE_N = 8  # inner-part samples of the quick reject, before the 1 m check


def find_pairs(grid: Grid, z, found, d, w, lengths=(15.0, 50.0), angles=(0.0, 90.0), stats=None):
    """Lines between anchors (analyse's dicts, UTM x, y): [(i, j, length, angle,
    min clearance)] with i, j indexes into `found`. A pair passes when
      - its length is in `lengths` and its angle (between the rig points) in `angles`;
      - each anchor faces the other (bearing inside its open sector);
      - on the inner part, W m to L - W m from A, the straight line between the rig
        points is at least D above the surface (no sag). The first and last W m
        are the anchors' own tests.
    Cheap tests first: range, sector and angle on all pairs; then COARSE_N inner
    samples (a safe reject: real ground points); then every 1 m on the rest."""
    stats = {} if stats is None else stats
    if len(found) < 2:
        return []
    X = np.array([a["x"] for a in found]); Y = np.array([a["y"] for a in found])
    TOP = np.array([a["z"] + a["h_a"] for a in found])
    A0 = np.array([a["sector_deg"][0] for a in found]); WID = np.array([a["sector_width_deg"] for a in found])
    lo, hi = lengths
    in_sector = lambda brg, k: (WID[k] >= 360) | ((brg - A0[k]) % 360 <= WID[k])
    # All pairs in the length range that face each other, without ever holding
    # the pairs that do not: sorted by x, each chunk of rows meets only the columns
    # within hi in x, and the sector and angle tests run inside the chunk.
    order = np.argsort(X, kind="stable")
    Xs = X[order]
    ii, jj, n_range = [], [], 0
    for s0 in range(0, len(found), 256):
        s1 = min(len(found), s0 + 256)
        c1 = int(np.searchsorted(Xs, Xs[s1 - 1] + hi, side="right"))
        I, J = order[s0:s1, None], order[None, s0:c1]
        L = np.hypot(X[J] - X[I], Y[J] - Y[I])
        r, c = np.nonzero((np.arange(s0, c1)[None, :] > np.arange(s0, s1)[:, None]) & (L >= lo) & (L <= hi))
        n_range += len(r)
        a, b = order[s0 + r], order[s0 + c]
        brg = np.degrees(np.arctan2(X[b] - X[a], Y[b] - Y[a])) % 360
        ang = np.degrees(np.arctan(np.abs(TOP[b] - TOP[a]) / L[r, c]))
        k = in_sector(brg, a) & in_sector((brg + 180) % 360, b) & (ang >= angles[0]) & (ang <= angles[1])
        ii.append(a[k]); jj.append(b[k])
    i, j = np.concatenate(ii), np.concatenate(jj)
    stats["pairs_in_range"] = n_range
    L = np.hypot(X[j] - X[i], Y[j] - Y[i])
    angle = np.degrees(np.arctan(np.abs(TOP[j] - TOP[i]) / L))
    stats["pairs_facing_and_angle"] = len(i)

    S = grid.sampler(np.where(np.isnan(z), np.inf, z))  # no data: never clear
    def margins(t, k):  # chord minus surface at distances t (m) from A, pairs k (same shapes)
        f = t / L[k]
        chord = TOP[i[k]] + (TOP[j[k]] - TOP[i[k]]) * f
        return chord - S(X[i[k]] + (X[j[k]] - X[i[k]]) * f, Y[i[k]] + (Y[j[k]] - Y[i[k]]) * f)

    clear = np.full(len(i), np.inf)  # min clearance on the inner part (inf: no inner part, L <= 2W)
    k = np.nonzero(L > 2 * w)[0]
    t = w + (L[k] - 2 * w)[:, None] * np.linspace(0, 1, COARSE_N)[None, :]
    ok = margins(t, np.repeat(k[:, None], COARSE_N, axis=1)).min(axis=1) >= d
    k = k[ok]
    stats["pairs_coarse"] = int((L <= 2 * w).sum() + len(k))
    if len(k):  # every 1 m on [W, L - W], both ends included
        n = np.floor(L[k] - 2 * w).astype(int) + 2
        kk = np.repeat(k, n)
        start = np.repeat(np.cumsum(n) - n, n)
        t = np.minimum(w + (np.arange(n.sum()) - start), np.repeat(L[k] - w, n))
        m = np.minimum.reduceat(margins(t, kk), np.cumsum(n) - n)
        clear[k] = m
        bad = np.zeros(len(i), bool)
        bad[k[m < d]] = True
        bad[np.setdiff1d(np.nonzero(L > 2 * w)[0], k)] = True
    else:
        bad = L > 2 * w
    stats["pairs"] = int((~bad).sum())
    return [(int(a), int(b), float(l), float(g), float(c))
            for a, b, l, g, c, x in zip(i, j, L, angle, clear, bad) if not x]


def thin_pairs(pairs, found):
    """At most one line per anchor: the best lines first (mean anchor score, then
    the larger inner clearance), skipping any line whose anchor already has one.
    ponytail: greedy matching, at least half the best total score; a maximum-
    weight matching if the greedy choice ever leaves good lines out."""
    used, out = set(), []
    for p in sorted(pairs, key=lambda p: (-(found[p[0]]["score"] + found[p[1]]["score"]), -p[4])):
        if p[0] not in used and p[1] not in used:
            used.update(p[:2])
            out.append(p)
    return out


# ---------------------------------------------------------------------------
# Tiles: the march per 500 m UTM tile, cached; D and sling max applied live
# ---------------------------------------------------------------------------

TILE_M = 500                 # aligned with the PAT 0.5 m sheets
TILE_CACHE = 48              # prepared tiles kept in memory (~5-15 MB each)
EVAL_CACHE = 96              # evaluated (tile, D, sling max) results
PROCS = max(2, min(6, (os.cpu_count() or 4) - 2))  # worker processes preparing tiles
COMPUTE_SLOTS = threading.Semaphore(PROCS + 2)     # tiles in work at once: the extra ones fetch data meanwhile
BLOCK_TILES = 4              # OSM and landuse are fetched once per block of 4 x 4 tiles (2 km)
BLOCK_PAD = 60               # m around a block for landuse: covers a tile's padding for W <= 50
BLOCK_CACHE = 6              # blocks kept in memory
ACCESS_M = REACH_M           # OSM: a block is fetched, and a tile takes its features, this far around (reach)
CACHE_DIR = CACHE_ROOT / "anchors"
STALE_DAYS = 7               # tile folders of other fingerprints untouched this long are deleted
_tiles: OrderedDict = OrderedDict()
_evals: OrderedDict = OrderedDict()
_blocks: OrderedDict = OrderedDict()
_busy: dict = {}             # key -> Event of a tile or block being made
_lock = threading.Lock()


def _cached(store, maxlen, key, make, compute=True):
    """store[key], else make() once (other callers of the same key wait for it),
    kept in the LRU dict store; None if absent and not compute."""
    while True:
        with _lock:
            if key in store:
                store.move_to_end(key)
                return store[key]
            if not compute:
                return None
            ev = _busy.get(key)
            if ev is None:
                ev = _busy[key] = threading.Event()
                break
        ev.wait()
    try:
        val = make()
        with _lock:
            store[key] = val
            while len(store) > maxlen:
                store.popitem(last=False)
        return val
    finally:
        with _lock:
            _busy.pop(key).set()


def tiles_for(ux0, uy0, ux1, uy1):
    return [(tx, ty) for tx in range(math.floor(ux0 / TILE_M), math.floor(ux1 / TILE_M) + 1)
            for ty in range(math.floor(uy0 / TILE_M), math.floor(uy1 / TILE_M) + 1)]


def _landuse_block(bx, by, bbox):
    """The osmlanduse image over a block, from the disk (fetched once)."""
    path = CACHE_DIR / "landuse" / f"{bx}_{by}.png"
    if path.exists():
        return Image.open(path).convert("RGBA")
    img = get_or_fetch_raster(*bbox)
    if img is not None:  # a failed fetch is tried again next time
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.part")
        img.save(tmp, "PNG")
        tmp.rename(path)
    return img


def _make_block(bx, by):
    """OSM features, legacy blockers and the landuse image of one 2 km block, with
    spatial indexes to cut a tile's share out of them. Features and blockers are
    kept on disk next to the tiles (same fingerprint): after a restart, a block
    loads in a fraction of the ~4 s fetch. Not covered: a refreshed OSM extract
    (delete the folder)."""
    size = BLOCK_TILES * TILE_M
    ll = lambda pad: transform_bounds(UTM, "EPSG:4326", bx * size - pad, by * size - pad,
                                      (bx + 1) * size + pad, (by + 1) * size + pad)
    path = tiles_dir() / "blocks" / f"{bx}_{by}.pkl.gz"
    feats = legacy = None
    if path.exists():
        try:
            with gzip.open(path, "rb") as f:
                feats, legacy = pickle.load(f)
        except Exception as exc:  # a broken file: fetch again
            print(f"anchor block cache: {path.name} unreadable ({exc})", flush=True)
    if feats is None:
        west, south, east, north = ll(ACCESS_M)
        base = fetch_osm(south, west, north, east)["elements"]
        extra = osm.fetch_bbox(south, west, north, east, EXTRA_KEYS)["elements"]
        feats = osm_features(osm.merge_elements([base, extra]))
        legacy = legacy_blockers(base, (south + north) / 2)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
        with gzip.open(tmp, "wb", compresslevel=1) as f:
            pickle.dump((feats, legacy), f, protocol=5)
        tmp.rename(path)
    lw, ls, le, ln = ll(BLOCK_PAD)
    return {"lu_bbox": (ls, lw, ln, le), "feats": feats, "legacy": legacy,
            "feat_tree": STRtree([g for *_, g, _ in feats]), "legacy_tree": STRtree([g for g, *_ in legacy]),
            "landuse": _landuse_block(bx, by, (ls, lw, ln, le))}


def _ground_at_utm(xs, ys):
    """DEM heights at UTM points (cached files, else Mapterhorn); NaN where none."""
    lons, lats = transform(UTM, "EPSG:4326", list(map(float, xs)), list(map(float, ys)))
    return np.array([np.nan if v is None else v for v in dem.sample_points(lats, lons)], float)


def fingerprint():
    """Short hash of everything that shapes a prepared tile: the code of the
    functions on that path (and of the modules they lean on), the analysis
    constants and the data files. Disk tiles live in a folder named after it, so
    a change to any of these starts a new cache by itself. Not covered:
    mapengine (DEM and OSM readers) and the data sources themselves."""
    import hashlib
    import inspect
    from . import climbing as _cl, feature_map as _fm, geometry, infra as _in, landuse as _lu, overpass
    h = hashlib.sha1()
    for obj in (Grid, _sep, slope_deg, ground, dsm_surface, _fill, _mapterhorn_mosaic, landuse_labels,
                _num, roles, osm_features, _to_utm, legacy_blockers, _blocker_rasters, _lines, _resample,
                Core, prepare, _landuse_block, _make_block, _prepare_tile, _prepare_cpu, _ground_at_utm,
                geometry, overpass, _cl, _in, _lu, _fm):
        h.update(inspect.getsource(obj).encode())
    h.update(repr((N_DIRS, sorted(EXTRA_KEYS), STRIDE, BOLT_H, STEEP_DEG, ALPINE_M, sorted(_NO_STANDING),
                   sorted(ROCK_TAGS), sorted(_MOTOR), sorted(_RAIL), CLEAN_MAX, D_MIN, H_LIMIT, REACH_M,
                   TILE_M, BLOCK_TILES, BLOCK_PAD, ACCESS_M, CROWN_R, dem.PAT05_DSM_URL)).encode())
    here = os.path.dirname(__file__)
    for name in ("feature_map.csv", "osmlanduse.json"):
        with open(os.path.join(here, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:10]


_tiles_dir = None


def tiles_dir():
    """The disk cache folder of this code's fingerprint. On first use, deletes the
    folders of other fingerprints untouched for STALE_DAYS (another checkout or
    server may still use a recent one)."""
    global _tiles_dir
    if _tiles_dir is None:
        import shutil
        d = CACHE_DIR / f"tiles-{fingerprint()}"
        cutoff = time.time() - STALE_DAYS * 86400
        for old in CACHE_DIR.glob("tiles-*"):
            if old != d and old.is_dir() and max((f.stat().st_mtime for f in old.iterdir()),
                                                default=old.stat().st_mtime) < cutoff:
                shutil.rmtree(old, ignore_errors=True)
                print(f"anchor tile cache: deleted the stale {old.name}", flush=True)
        _tiles_dir = d
    return _tiles_dir


def _tile_path(key):
    tx, ty, w, c, surface = key
    return tiles_dir() / f"{tx}_{ty}_w{w:g}_c{c:g}_{surface}.pkl.gz"


def _prepare_tile(key):
    """A prepared tile: from the disk if it was prepared before, else from the
    block's OSM and landuse plus the DEM, then saved."""
    path = _tile_path(key)
    if path.exists():
        try:
            with gzip.open(path, "rb") as f:
                return pickle.load(f)
        except Exception as exc:  # a broken file: prepare again
            print(f"anchor tile cache: {path.name} unreadable ({exc})", flush=True)
    tx, ty, w, clearance, surface = key
    with COMPUTE_SLOTS:
        pad = math.ceil(w + 5)
        inner = (tx * TILE_M, ty * TILE_M, (tx + 1) * TILE_M, (ty + 1) * TILE_M)
        grid = Grid(inner[0] - pad, inner[3] + pad, TILE_M + 2 * pad, TILE_M + 2 * pad)
        b = (tx // BLOCK_TILES, ty // BLOCK_TILES)
        blk = _cached(_blocks, BLOCK_CACHE, ("block",) + b, lambda: _make_block(*b))
        area = shapely.box(inner[0] - pad, inner[1] - pad, inner[2] + pad, inner[3] + pad)
        feats = [blk["feats"][i] for i in sorted(blk["feat_tree"].query(area.buffer(ACCESS_M)))]
        legacy = [blk["legacy"][i] for i in sorted(blk["legacy_tree"].query(area))]
        lw, ls, le, ln = transform_bounds(UTM, "EPSG:4326", *area.bounds)
        dem.prefetch_bbox(ls, lw, ln, le)
        if surface == "dsm":
            dem.pat05_dsm_prefetch([(lw, ls, le, ln)], DSM_INTERACTIVE_MAX)
        lu = landuse_labels(blk["landuse"], blk["lu_bbox"], grid)
        try:
            return _procs().submit(_prepare_cpu, grid, inner, feats, lu, w, legacy, clearance, surface,
                                   path).result()
        except BrokenProcessPool:  # a worker died (out of memory?): a new pool for the next tile
            _reset_procs()
            raise


def _prepare_cpu(grid, inner, feats, lu, w, legacy, clearance, surface, path):
    """In a worker process (the march is numpy and Python: threads share the
    GIL, 4 threads gave 1.8x): DEM, march, disk file. The DEM files are already
    on disk (the parent fetched them)."""
    z, lidar = ground(grid)
    k_ = prepare(grid, inner, z, lidar, feats, lu, w, legacy, clearance, ground_at=_ground_at_utm,
                 S=dsm_surface(grid, z) if surface == "dsm" else None)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
    with gzip.open(tmp, "wb", compresslevel=1) as f:
        pickle.dump(k_, f, protocol=5)
    tmp.rename(path)
    return k_


_pool = None
_pool_lock = threading.Lock()


def _procs():
    """The worker processes (forkserver: the server has threads, so no plain fork;
    the workers import this module once)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            import multiprocessing as mp
            ctx = mp.get_context("forkserver")
            ctx.set_forkserver_preload([__name__])
            _pool = ProcessPoolExecutor(PROCS, mp_context=ctx)
        return _pool


def _reset_procs():
    global _pool
    with _pool_lock:
        _pool = None


DSM_INTERACTIVE_MAX = 40  # DSM sheets one tile may download (~1 min per 8 MB sheet, 8 at a time)


def get_tile(tx, ty, w=10.0, clearance=1.0, compute=True, surface="dsm"):
    """The prepared tile (memory, else disk, else prepared now); None if it is not
    in memory and compute is False. A tile being prepared is waited for. A DSM
    tile whose DSM sheets are not all on disk yet: the DTM tile now, and the
    sheets go to the background DSM worker (dsm_pending tells the UI)."""
    key = (tx, ty, round(w, 1), round(clearance, 2), surface)
    cached = key in _tiles or _tile_path(key).exists()
    if not compute and cached:
        compute = True  # on disk: loading is cheap
    if compute and not cached and not areas.covers_box(tx * TILE_M, ty * TILE_M, (tx + 1) * TILE_M, (ty + 1) * TILE_M):
        return None  # outside the chosen areas: cached tiles only, nothing prepared or downloaded
    if compute and surface == "dsm" and not cached and not _dsm_ready(tx, ty, math.ceil(w + 5)):
        _dsm_later(key)
        return get_tile(tx, ty, w, clearance, True, "dtm")
    return _cached(_tiles, TILE_CACHE, key, lambda: _prepare_tile(key), compute)


def _tile_wsen(tx, ty, pad=0):
    return transform_bounds(UTM, "EPSG:4326", tx * TILE_M - pad, ty * TILE_M - pad,
                            (tx + 1) * TILE_M + pad, (ty + 1) * TILE_M + pad)


def _dsm_ready(tx, ty, pad=0):
    """Every PAT DSM sheet that a tile (+ pad) reads is on disk, or known to be absent."""
    d = dem.CACHE_DIR / "pat05_dsm"
    return all((d / f"{a}_{b}.tif").exists() or (d / f"{a}_{b}.missing").exists()
               for a, b in dem.utm32_keys(_tile_wsen(tx, ty, pad), 500, dem.PAT_EXTENT))


# DSM worker: downloads the DSM sheets of the tiles served as DTM meanwhile, the
# tile nearest the last view first, then prepares the DSM tile. A failed download
# leaves the key; the next request for the tile queues it again.
_dsm_pending: set = set()
_dsm_cv = threading.Condition()
_dsm_thread = None
_centre = [0.0, 0.0]  # UTM centre of the last view or warm-up


def _dsm_later(key):
    global _dsm_thread
    with _dsm_cv:
        if key in _dsm_pending:
            return
        _dsm_pending.add(key)
        _dsm_cv.notify()
        if _dsm_thread is None:
            _dsm_thread = threading.Thread(target=_dsm_worker, name="anchor-dsm", daemon=True)
            _dsm_thread.start()


def _dsm_worker():
    while True:
        with _dsm_cv:
            while not _dsm_pending:
                _dsm_cv.wait()
            key = min(_dsm_pending, key=lambda k: math.hypot((k[0] + 0.5) * TILE_M - _centre[0],
                                                             (k[1] + 0.5) * TILE_M - _centre[1]))
        tx, ty, w, c, _ = key
        try:
            pad = math.ceil(w + 5)
            dem.pat05_dsm_prefetch([_tile_wsen(tx, ty, pad)])
            if _dsm_ready(tx, ty, pad):
                get_tile(tx, ty, w, c, surface="dsm")
        except Exception as exc:
            print(f"anchor DSM: tile {tx},{ty} failed ({exc})", flush=True)
        finally:
            with _dsm_cv:
                _dsm_pending.discard(key)


def dsm_pending(keys, w, clearance):
    """How many of the (tx, ty) keys are shown as DTM while their DSM downloads."""
    w, c = round(w, 1), round(clearance, 2)
    return sum((tx, ty, w, c, "dsm") in _dsm_pending for tx, ty in keys)


SURF_CACHE = 64  # line-step surfaces kept in memory (1 MB each)
_surfs: OrderedDict = OrderedDict()


def _tile_surface(tx, ty, surface, cache=True):
    """The surface S the line step reads over one 500 m tile (1 m, north up): the
    DTM, or the DSM once its sheets are on disk (the DTM until then, not kept).
    cache=False for a tile never prepared: its DTM sheets may not be fetched.
    Warped with a 2 m border, then cropped: the warp's edge row differs."""
    p = 2
    grid = Grid(tx * TILE_M - p, (ty + 1) * TILE_M + p, TILE_M + 2 * p, TILE_M + 2 * p)
    dsm = surface == "dsm" and _dsm_ready(tx, ty, p)
    def make():
        z, _ = ground(grid)
        return (dsm_surface(grid, z) if dsm else z)[p:-p, p:-p].copy()
    if not cache or (surface == "dsm" and not dsm):
        return make()
    return _cached(_surfs, SURF_CACHE, (tx, ty, surface), make)


# Warm-up: while the user looks at a view, prepare the tiles around it in the
# background, nearest first. One worker (one of the COMPUTE_SLOTS), and each new
# view replaces the queue: it never chases an old position.
WARM_M = 1000      # tiles this far around the view
WARM_MAX = 40      # at most this many per view
_warm_queue: list = []
_warm_cv = threading.Condition()
_warm_threads: list = []
WARM_WORKERS = 2  # with the DSM worker, leaves PROCS - 3 processes for the user's own requests


def warm_order(vx0, vy0, vx1, vy1, margin=WARM_M):
    """Tiles of a UTM view plus margin, nearest to the view centre first."""
    cx, cy = (vx0 + vx1) / 2, (vy0 + vy1) / 2
    keys = tiles_for(vx0 - margin, vy0 - margin, vx1 + margin, vy1 + margin)
    return sorted(keys, key=lambda t: math.hypot((t[0] + 0.5) * TILE_M - cx, (t[1] + 0.5) * TILE_M - cy))


def warm(south, west, north, east, w=10.0, clearance=1.0, surface="dsm"):
    """Queue the uncached tiles around a WGS84 view for the background worker
    (replacing the previous queue). Returns how many were queued."""
    vx0, vy0, vx1, vy1 = transform_bounds("EPSG:4326", UTM, west, south, east, north)
    _centre[:] = (vx0 + vx1) / 2, (vy0 + vy1) / 2
    keys = [(tx, ty, round(w, 1), round(clearance, 2), surface)
            for tx, ty in warm_order(vx0, vy0, vx1, vy1)]
    keys = [k for k in keys if k not in _tiles and not _tile_path(k).exists()
            and areas.covers_box(k[0] * TILE_M, k[1] * TILE_M, (k[0] + 1) * TILE_M, (k[1] + 1) * TILE_M)][:WARM_MAX]
    with _warm_cv:
        _warm_queue[:] = keys
        _warm_cv.notify()
        while len(_warm_threads) < WARM_WORKERS:
            _warm_threads.append(threading.Thread(target=_warm_worker, name="anchor-warm", daemon=True))
            _warm_threads[-1].start()
    return len(keys)


def _warm_worker():
    while True:
        with _warm_cv:
            while not _warm_queue:
                _warm_cv.wait()
            tx, ty, w, c, surface = _warm_queue.pop(0)
        try:
            get_tile(tx, ty, w, c, surface=surface)
        except Exception as exc:  # a failed tile is tried again by the next request that needs it
            print(f"anchor warm-up: tile {tx},{ty} failed ({exc})", flush=True)


def tile_result(k_: Core, d, h_max, reach=REACH_DEFAULT, thin_r=2.0):
    """(anchors in UTM, heat at 2 m over the tile, north up) for one prepared tile."""
    return _cached(_evals, EVAL_CACHE, (id(k_), round(d, 2), round(h_max, 2), reach, thin_r),
                   lambda: _tile_eval(k_, d, h_max, reach, thin_r))


def tile_heat(k_: Core, d, h_max, reach=REACH_DEFAULT):
    """Heat at 2 m over the tile, north up, without the anchors (thinning does not touch it)."""
    return _cached(_evals, EVAL_CACHE, ("heat", id(k_), round(d, 2), round(h_max, 2), reach),
                   lambda: _tile_eval(k_, d, h_max, reach, 0, heat_only=True)[1])


def _tile_eval(k_, d, h_max, reach, thin_r, heat_only=False):
    found, heat = evaluate(k_, d, h_max, reach=reach, thin_r=thin_r, heat_only=heat_only)
    g, (cx0, cy0, cx1, cy1) = k_.grid, k_.inner
    r0, c0 = int(g.ytop - cy1), int(cx0 - g.x0)
    h = heat[r0:r0 + TILE_M, c0:c0 + TILE_M]
    return found, h.reshape(TILE_M // 2, 2, TILE_M // 2, 2).max(axis=(1, 3)).astype(np.float16)


def colorize(h):
    """Heat 0..1 -> RGBA: red at 0, yellow at 0.5, green at 1; transparent at 0."""
    rgba = np.zeros(h.shape + (4,), np.uint8)
    for ch, vals in enumerate(([220, 250, 22], [38, 204, 163], [38, 21, 74])):
        rgba[..., ch] = np.interp(h, [0, 0.5, 1], vals)
    rgba[..., 3] = np.where(h > 0, 70 + 170 * h, 0)
    return rgba


HEAT_COMPUTE_Z = 14    # heat tiles from this zoom prepare missing tiles; below, cached only
HEAT_MAX_COMPUTE = 25  # ... and only if the map tile needs at most this many (z14: up to 5 x 5)
VIEW_MAX_COMPUTE = 36  # a view prepares at most this many missing tiles, nearest the centre first


def heat_tile(z, x, y, d, h_max, w, clearance, reach=REACH_DEFAULT, surface="dsm"):
    """PNG of the heat for map tile z/x/y (EPSG:3857, 256 px), or None if empty."""
    bounds = dem.tile_bounds(z, x, y)
    keys = tiles_for(*transform_bounds("EPSG:3857", UTM, *bounds))
    compute = z >= HEAT_COMPUTE_Z and len(keys) <= HEAT_MAX_COMPUTE
    dst = np.zeros((256, 256), np.float32)
    with ThreadPoolExecutor(PROCS) as pool:  # COMPUTE_SLOTS still caps the preparations overall
        cores = list(pool.map(lambda t: get_tile(*t, w, clearance, compute, surface), keys))
    for (tx, ty), k_ in zip(keys, cores):
        if k_ is None:
            continue
        h = tile_heat(k_, d, h_max, reach).astype(np.float32)
        tmp = np.zeros_like(dst)
        reproject(source=h, destination=tmp, src_transform=from_origin(tx * TILE_M, (ty + 1) * TILE_M, 2, 2),
                  src_crs=UTM, dst_transform=from_bounds(*bounds, 256, 256), dst_crs="EPSG:3857",
                  resampling=Resampling.max, src_nodata=None, dst_nodata=None)
        np.maximum(dst, tmp, out=dst)
    return png(colorize(dst)) if dst.any() else None


def png(rgba):
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def view(south, west, north, east, d=15.0, h_max=2.0, w=10.0, clearance=1.0,
         lengths=(15.0, 50.0), angles=(0.0, 90.0), lines=True, reach=REACH_DEFAULT, surface="dsm"):
    """Anchors and lines for a map view: the anchors of the tiles the view touches
    (prepared now if missing), and the lines among those of the view plus a margin
    of the longest length (at most 300 m), with an end inside the view. Tiles only
    in the margin are used if cached, never prepared: a long length range would
    otherwise prepare a wide ring of tiles around every view. A wide view (zoom
    15) prepares only the VIEW_MAX_COMPUTE missing tiles nearest its centre; the
    rest come from the warm-up and the heat tiles, and show on the next move.
    Returns two GeoJSON FeatureCollections (anchors, lines) and how many of the
    tiles show the DTM while their DSM downloads."""
    vx0, vy0, vx1, vy1 = transform_bounds("EPSG:4326", UTM, west, south, east, north)
    _centre[:] = (vx0 + vx1) / 2, (vy0 + vy1) / 2
    m = min(lengths[1], 300.0) if lines else 0.0
    keys = tiles_for(vx0 - m, vy0 - m, vx1 + m, vy1 + m)
    in_view = set(warm_order(vx0, vy0, vx1, vy1, margin=0)[:VIEW_MAX_COMPUTE])
    with ThreadPoolExecutor(PROCS) as pool:
        cores = list(pool.map(lambda t: get_tile(*t, w, clearance, t in in_view, surface), keys))
    found = [a for k_ in cores if k_ is not None for a in tile_result(k_, d, h_max, reach, 2 * clearance)[0]
             if vx0 - m <= a["x"] <= vx1 + m and vy0 - m <= a["y"] <= vy1 + m]
    inside = lambda a: vx0 <= a["x"] <= vx1 and vy0 <= a["y"] <= vy1
    pairs = []
    if lines and len(found) > 1:  # the line step reads the same surface, cached per tile
        tx0, tx1 = min(t[0] for t in keys), max(t[0] for t in keys)
        ty0, ty1 = min(t[1] for t in keys), max(t[1] for t in keys)
        grid = Grid(tx0 * TILE_M, (ty1 + 1) * TILE_M, (tx1 - tx0 + 1) * TILE_M, (ty1 - ty0 + 1) * TILE_M)
        S = np.empty(grid.shape, np.float32)
        with ThreadPoolExecutor(PROCS) as pool:
            parts = pool.map(lambda tk: _tile_surface(*tk[0], surface, tk[1] is not None), zip(keys, cores))
            for (tx, ty), part in zip(keys, parts):
                r, c = (ty1 - ty) * TILE_M, (tx - tx0) * TILE_M
                S[r:r + TILE_M, c:c + TILE_M] = part
        pairs = [p for p in thin_pairs(find_pairs(grid, S, found, d, w, lengths, angles), found)
                 if inside(found[p[0]]) or inside(found[p[1]])]
    used = {i for p in pairs for i in p[:2]}
    shown = [i for i, a in enumerate(found) if inside(a) or i in used]
    lons, lats = transform(UTM, "EPSG:4326", [found[i]["x"] for i in shown], [found[i]["y"] for i in shown])
    ll = {i: [round(lo, 7), round(la, 7)] for i, lo, la in zip(shown, lons, lats)}
    pts = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": ll[i]},
            "properties": {k: v for k, v in found[i].items() if k not in ("x", "y")}}
           for i in shown if inside(found[i])]
    lns = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [ll[a], ll[b]]},
            "properties": {"length_m": round(l, 1), "angle_deg": round(g, 1),
                           "min_clearance_m": round(c, 1) if math.isfinite(c) else None,
                           "score": round((found[a]["score"] + found[b]["score"]) / 2, 3),
                           "type_a": found[a]["anchor_type"], "type_b": found[b]["anchor_type"],
                           "h_a": found[a]["h_a"], "h_b": found[b]["h_a"], "z_a": found[a]["z"], "z_b": found[b]["z"],
                           "warnings": sorted(set(found[a]["warnings"]) | set(found[b]["warnings"]))}}
           for a, b, l, g, c in pairs]
    fc = lambda f: {"type": "FeatureCollection", "features": f}
    pending = dsm_pending(keys, w, clearance) if surface == "dsm" else 0
    return fc(pts), fc(sorted(lns, key=lambda f: -f["properties"]["score"])), pending
