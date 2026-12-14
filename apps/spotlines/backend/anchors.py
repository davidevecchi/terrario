"""Highline anchor finder, v1 (docs/anchor-finding.md).

A point is an anchor when something can hold the line there (a tree, rock, a
cliff edge, a guard rail...) and, in at least one direction, a level line from its
rig point takes off soon enough: it passes the fall test (2 leash + sag above the
surface, or the Max drop) from a distance t on, out to MARCH_M, without touching the
surface on the way; t at most the Unwalkable ends length (fail_allow of the mean line length). Works on a 1 m grid in EPSG:25832 (the
PAT LiDAR grid). prepare() does the costly ray march once per area (measured
from the ground), evaluate() applies the fall rules to it; both are pure,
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
from collections import Counter
from typing import NamedTuple, OrderedDict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import numpy as np
import shapely
from numpy.lib.stride_tricks import sliding_window_view
from rasterio import features
from rasterio.transform import from_bounds, from_origin
from rasterio.warp import Resampling, reproject, transform, transform_bounds
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, minimum_spanning_tree
from scipy.spatial import cKDTree
from shapely.geometry import MultiLineString, MultiPoint, Point, Polygon
from shapely.strtree import STRtree

from mapengine import dem, osm
from mapengine.cache import CACHE_ROOT

from . import areas, catenary, climbing, infra
from .geometry import _element_geom, build_all_indices
from .landuse import _BLOCKED, _LABELS, get_or_fetch_raster
from .landuse import labels as _labels
from .overpass import above_ground, fetch_osm, parse_osm

UTM = "EPSG:25832"
N_DIRS = 32
EXTRA_KEYS = frozenset({"sport", "climbing", "boundary", "hazard", "communication", "trolley_wire"})  # not in feature_map's keys
STRIDE = 2             # cell candidates on a 2 m lattice, each at its block's highest cell (the view thins them: thin_ellipsoid)

# Rig height h_A: a tree or forest anchor (and a hand line's end): max(RIG_BASE, RIG_CHM x the canopy height)
# (CHM = DSM - DTM at the anchor; 0 where there is no DSM): 5 m in a 20 m tree, 1.5 m at least from the ground.
# Every other anchor (rock, guard rail): max(DSM, DTM + RIG_BASE) (CHM or RIG_BASE, the higher).
RIG_BASE, RIG_CHM = 1.5, 0.25

# Rock signal term (measured on 8 cached LiDAR areas).
STEEP_DEG = 50     # steep-area term: > half of a 13 x 13 m window steeper than this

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

# Legacy park-line blockers that do not block the W stub: rock under a highline is normal.
ROCK_TAGS = {"bare_rock", "rock", "stone", "arete", "scree", "earth_bank", "blockfield"}

# Score = (0.4 takeoff + 0.3 anchor + 0.3 sector) x WARN_FACTOR per warning (takeoff: 1 at 0 m, 0 at the allowed take-off).
# anchor folds the trust in the point: type x rock signal (rock types) x 0.3 on the
# coarse DEM x 0.5 if the OSM cliff faces elsewhere. Access is the reach filter's job.
WEIGHTS = {"takeoff": 0.4, "anchor": 0.3, "sector": 0.3}
# Points (the view): greedy by the pick score, each kept rig point owns an ellipsoid of
# THIN_H x THIN_H x THIN_V m (diameters) that no other kept one overlaps (thin_ellipsoid). Pick
# score: the anchor score + TOP_W x top, top = 1 at the highest rig point within the exclusion,
# 0 at TOP_M below it. analyse() thins to plan blocks instead (best_per_block).
TOP_W, TOP_M = 0.3, 1.0
WARN_FACTOR = 0.7
THIN_H, THIN_V = 10.0, 5.0  # m: the ellipsoid's diameters in the plan and in height: kept centres at least this far apart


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
        """Bilinear sampling of raster a at UTM points (clamped at the edges). One flat
        index for the 4 cells: the same values as 2D indexing, at a third of the cost."""
        flat, nx = np.ascontiguousarray(a).ravel(), self.nx
        def f(x, y):
            c = np.asarray(x) - self.x0 - 0.5
            r = self.ytop - np.asarray(y) - 0.5
            c0 = np.clip(np.floor(c), 0, self.nx - 2)
            r0 = np.clip(np.floor(r), 0, self.ny - 2)
            fc, fr = np.clip(c - c0, 0, 1), np.clip(r - r0, 0, 1)
            k = (r0 * nx + c0).astype(np.int64)
            return ((flat[k] * (1 - fc) + flat[k + 1] * fc) * (1 - fr)
                    + (flat[k + nx] * (1 - fc) + flat[k + nx + 1] * fc) * fr)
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


def highest(z, r, c, offs):
    """Cells (r, c) moved to the highest z among (r + dr, c + dc) for (dr, dc) in
    offs, clamped to the grid; a tie keeps the first offset."""
    R = np.clip(r[:, None] + offs[:, 0], 0, z.shape[0] - 1)
    C = np.clip(c[:, None] + offs[:, 1], 0, z.shape[1] - 1)
    k = np.argmax(z[R, C], axis=1)
    i = np.arange(len(k))
    return R[i, k], C[i, k]


BLOCK_OFFS = np.array([(dr, dc) for dr in range(STRIDE) for dc in range(STRIDE)])  # a lattice cell's block
NEAR_OFFS = np.array([(0, 0)] + [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc])  # +-1 m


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
    z = dem.lidar_grid(grid.shape, grid.transform, UTM, dem.DTM, Resampling.max)  # the endpoint prefetched them
    lidar = ~np.isnan(z)
    if not lidar.all():
        wsen = transform_bounds(UTM, "EPSG:4326", grid.x0, grid.ytop - grid.ny, grid.x0 + grid.nx, grid.ytop)
        m, mt = dem.base_mosaic(wsen)
        dem.warp_into(z, m, np.nan, grid.transform, UTM, Resampling.bilinear, src_transform=mt, src_crs="EPSG:3857")
    return z, lidar


SURFACES = ("dsm", "dtm")  # top surface for the clean / drop tests and the lines; the UI's choice
CROWN_R = 3.0              # m: within this of any anchor the clean test is skipped (its own crown, the ground it
                           # stands on); a tree or forest anchor: max(CROWN_R, its CHM / 4): a crown's radius
CANOPY_M = 5.0             # m: where the DSM exists, forest = canopy: DSM - DTM at least this (outside built things)


def dsm_surface(grid: Grid, z, fill=True):
    """The PAT DSM (first return: tree tops, roofs) on the grid, 2 x 2 maximum of
    the 0.5 m sheets; the DTM z where a sheet is missing, and never below z
    (fill=False: NaN where a sheet is missing, for prepare's canopy)."""
    S = dem.lidar_grid(grid.shape, grid.transform, UTM, [dem.DSM_LIDAR], Resampling.max)  # the caller prefetched them
    return np.where(np.isnan(S), z, np.fmax(S, z)).astype(np.float32) if fill else S


def rig_height(lats, lons, ground):
    """The rig height of a line end at WGS84 points, as a finder tree's (a hand line's end has no type): max(RIG_BASE,
    RIG_CHM x CHM), CHM = the cached DSM (dsm_along) - ground; 0 where the DSM is unknown."""
    return np.maximum(RIG_BASE, RIG_CHM * np.fmax(dsm_along(lats, lons) - np.asarray(ground, float), 0))


def dsm_along(lats, lons):
    """DSM heights (first return: tree tops, roofs; despiked) at WGS84 points from the cached PAT
    sheets (no download); NaN where no sheet covers a point."""
    v = dem.sample_points(list(lats), list(lons), [dem.DSM_LIDAR], fallback=False)
    return np.array([np.nan if h is None else h for h in v], float)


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
    hw = g("highway")
    if hw:
        r.add("access")
        if hw in _MOTOR:
            r.add("road")
    if g("railway") in _RAIL:
        r.add("rail")
    if g("bridge", "no") != "no" and r & {"road", "rail"}:
        r.add("bridge")
    k = infra.kind(t)
    if k in ("power", "aerialway", "wire", "pipe"):  # the aerial ways of the overlay (infra.kind)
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

CLEAR_MIN = 0.3   # m: the line must stay at least this far above the surface everywhere (outside the anchors' own crowns)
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


def _per_block(grid, g):
    """One point per 2 m lattice block (STRIDE) that a line geometry crosses: the
    line's first point in the block (sampled every 0.5 m), with its bearing there."""
    out, seen = [], set()
    for x, y, b in _resample(g, 0.5):
        r, c = grid.rc(x, y)
        if (int(r) // STRIDE, int(c) // STRIDE) not in seen:
            seen.add((int(r) // STRIDE, int(c) // STRIDE))
            out.append((x, y, b))
    return out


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


# The take-off test (docs/anchor-finding.md, section 2): in some direction the line
# (level: the mean of the signed tilt range; at the rig height) passes the fall test
# from a distance t on, out to MARCH_M, without touching the surface on the way (CLEAR_MIN);
# t is the take-off distance. prepare() marches MARCH_M in N_DIRS directions and keeps per
# distance bin the highest surface and the highest park-line blocker above z(p);
# evaluate() applies the fall rules (Fall) to them by arithmetic.
MARCH_M = 30.0
MARCH_PAD = math.ceil(MARCH_M + 5)  # m a tile's grid reads around the tile
BINS = np.array([2, 5, 10, 15, 20, 25, 30], float)  # bin far ends (m, 5 m steps = the Unwalkable ends field's); a bin holds the maximum over it
BIN0 = np.r_[0.0, BINS[:-1]]  # bin starts: the take-off distances
FAIL_M = 30.0  # m, default: the length of a line where the fall test may fail, at its ends only, both ends together (Unwalkable ends)
SAG_K = 1.2  # the custom fall test: need = 2 leash + SAG_K x sag (the ISA's own is 2 (leash + sag), reported only)
FAIL_CAP = 0.5  # ...but at most this share of the line: the passing part holds the midpoint
X_END_MIN = 5.0  # m: the take-off test runs to half the shortest length, at least this (half the Highline scale's 10 m)
WIRE_HALF_M = 11.0  # m: the aerial corridor's half-width (22 m wide) round an aerial way: no anchor in it, no ray through it
# Reach: an anchor must be at most a distance from the nearest highway=* (road,
# track, path) and at most a height above or below that point. Measured in
# prepare(), applied in evaluate() to the anchors and the heat (None: off).
# REACH_M is also the largest distance allowed: OSM is fetched that far around.
REACH_M = 1000.0
REACH_DEFAULT = (500.0, 50.0)  # (m, m), the UI's defaults


def fail_allow(fail_m, L):
    """The fail zones' allowed length at the two ends of a line of length L together (sa + sb): fail_m, at most FAIL_CAP x L."""
    return np.minimum(fail_m, FAIL_CAP * L)


class Fall(NamedTuple):
    """The fall rules of the anchor stage: at x m from the anchor the level line must be
    need0 + smid 4 (x/L)(1 - x/L) above the surface (smid: 0 with the sag in need0: the walker's
    sag with the walker at fail_m, fail_sag, on a line of the shortest length L), from the take-off on out to x_end (half of L: a line's
    passing part holds its midpoint; X_END_MIN..MARCH_M); allow: the take-off distance
    allowed (fail_m, not capped by L)."""
    need0: float
    smid: float
    L: float
    allow: float
    x_end: float
    tilt: float = 0.0  # tan of the line tilt maximum: the line rises this much per metre away from the anchor (best case; find_pairs checks the real chord)


def fall_rules(isa=None, lengths=(15.0, 50.0)):
    """Fall from the line rules (isa: as find_pairs'; None: the line need only stay above
    the surface) for L = max(min length, min(max length, Unwalkable ends))."""
    isa = isa or {}
    L = max(lengths[0], min(lengths[1], float(isa.get("fail_m", FAIL_M))))  # the anchor's line length: Unwalkable ends, kept in the range
    if isa.get("max_drop_m") is not None:
        need0, smid = float(isa["max_drop_m"]), 0.0
    elif "leash_m" in isa:
        rise = L * math.tan(math.radians(min(isa.get("max_slope", 0.0), 89.0)))  # the line's maximum rise (up), not level
        need0 = 2 * isa["leash_m"] + SAG_K * float(np.nan_to_num(fail_sag(np.array([L]), np.array([rise]), {**isa, "backup": False})[0], nan=1e3))
        smid = 0.0
    else:
        need0, smid = 0.0, 0.0
    return Fall(round(need0, 2), round(smid, 2), round(L, 1), round(float(fail_allow(isa.get("fail_m", FAIL_M), L)), 1),  # the anchor's take-off: min(Unwalkable ends, 0.5 L)
                float(np.clip(round(max(L / 2, 2 * float(fail_allow(isa.get("fail_m", FAIL_M), L))), 1), X_END_MIN, MARCH_M)),
                math.tan(math.radians(min(isa.get("max_slope", 0.0), 89.0))))  # past the take-off allowed, and twice it for the heat's near misses


class Core:
    """One prepare() result: the costly, parameter-light part of the analysis."""
    __slots__ = ("grid", "inner", "cand", "px", "py", "rr", "cc", "zc", "hc", "sprof", "bprof", "touch",
                 "on_lu", "st", "exempt", "rock", "lidar", "hz", "stats")


def prepare(grid: Grid, inner, z, lidar, feats, lu, legacy=None, clearance=1.0,
            ground_at=None, S=None, reach=REACH_DEFAULT):
    """The ray march for every candidate, measured from its own ground, so that
    evaluate() can apply any fall rules without marching again. The rig height
    hc = max(RIG_BASE, RIG_CHM x CHM) at the candidate's cell. S: the top surface (dsm_surface,
    or None: the DTM z itself); the rig point, slopes, rock signal, reach and the
    ground under blockers read the ground z. Shapes (P, N_DIRS, len(BINS)):
    sprof = the highest rise of S above z(p) in each distance bin, except within
    CROWN_R of the anchor (a tree's crown: max(CROWN_R, CHM / 4)), where it is not
    tested. touch (P, N_DIRS) = where the level line first touches the surface (less
    than CLEAR_MIN above it), enters the aerial corridor of a wire or leaves the grid
    (inf: never; 0 under a wire); the march stops there and the bins from
    there on are +inf. bprof = the highest park-line blocker in each bin, as its
    ground height above z(p) (-inf: none). evaluate() counts a blocker where the
    fall test fails over it.
    reach: (max distance, max height difference) to the nearest highway=*: the
    candidates beyond either are dropped (None: no limit); ground_at(xs, ys) gives
    the path point's UTM height (default: the grid itself, NaN outside it; NaN
    skips the height test).
    Inputs as analyse()."""
    k_ = Core()
    k_.grid, k_.inner, k_.stats = grid, inner, {}
    tally = lambda stage, kinds: k_.stats.__setitem__(stage, dict(Counter(kinds)))
    nodata = np.isnan(z)
    z = np.where(nodata, np.nanmedian(z) if not nodata.all() else 0, z).astype(np.float32)
    has_dsm = np.zeros(z.shape, bool) if S is None else ~np.isnan(S)  # NaN: no DSM sheet there
    S = z if S is None else np.where(np.isnan(S), z, np.fmax(S, z)).astype(np.float32)
    slope = slope_deg(z)
    by = lambda role: [(rl, t, g, ref) for rl, t, g, ref in feats if role in rl]
    rast = lambda role, buf=0.0, val=1: grid.rasterize([(g.buffer(buf) if buf else g, val) for _, _, g, _ in by(role)])

    # Forest: where the DSM exists, the canopy (CHM = DSM - DTM >= CANOPY_M) outside
    # OSM buildings, built-up land, structures and bridges + 2 m (they have a height
    # too); a lone tree is canopy as well. Where there is no DSM: the OSM forest.
    built = sum(rast(r, 2.0) for r in ("building", "built", "structure", "bridge")) > 0
    canopy = has_dsm & (S - z >= CANOPY_M) & ~built
    chm = S - z  # 0 where there is no DSM
    rig_h = np.maximum(RIG_BASE, RIG_CHM * chm)
    forest = canopy | (~has_dsm & ((rast("forest") > 0) | (lu == _LABELS.index("forest"))))

    # Prefilter (safe): a live direction needs the level line CLEAR_MIN above the
    # surface out to MARCH_M, so some cell within MARCH_M must lie that low: the lowest
    # S over a square that holds every cell the bilinear samples read.
    Smin = _sep(S, math.ceil(MARCH_M) + 2, np.min, mode="const", fill=np.inf)
    pre = z + np.fmax(rig_h, chm) - CLEAR_MIN - Smin >= 0  # the higher of the two rigs (the others: max(DSM, DTM + RIG_BASE))
    cx0, cy0, cx1, cy1 = inner
    gx, gy = grid.xy(np.arange(grid.ny), np.arange(grid.nx))
    inside = ((gy >= cy0) & (gy < cy1))[:, None] & ((gx >= cx0) & (gx < cx1))[None, :]
    bad = _sep(nodata.astype(np.uint8), math.ceil(MARCH_M), np.max) > 0

    # Rock signal (docs, section 4).
    osm_rock = (rast("rock", 5) > 0) | (rast("climbing", 20) > 0)
    bare = lu == _LABELS.index("bare")
    steep = _sep((slope > STEEP_DEG).astype(np.float32), 6, np.mean) >= 0.5
    rock = np.clip(0.6 * osm_rock + 0.3 * bare + 0.3 * steep, 0, 1)
    rock[rast("loose") > 0] = 0

    # Candidates: cells (rock surface, forest) and OSM points.
    # A lattice cell stands for its STRIDE x STRIDE block and goes to the block's
    # highest ground (the rim top, not down the face); it is classified there.
    # Only cells off blocking landuse compete (with the park-line blockers on): a block
    # that is all blocking landuse keeps its first cell, dropped with the prefilter.
    lu_bad = _BLOCKED[lu] if legacy is not None else np.zeros(grid.shape, bool)
    r0, c0 = (np.indices((math.ceil(grid.ny / STRIDE), math.ceil(grid.nx / STRIDE))) * STRIDE).reshape(2, -1)
    r_, c_ = highest(np.where(lu_bad, -np.inf, z), r0, c0, BLOCK_OFFS)
    ok = inside[r_, c_] & ~bad[r_, c_]
    r_, c_ = r_[ok], c_[ok]
    cand = []  # (x, y, type, ref, osm bearing of the drop or None)
    rocky = rock[r_, c_] >= 0.5
    k = rocky & pre[r_, c_]
    cand += [(x, y, "rock_surface", None, None) for x, y in zip(*grid.xy(r_[k], c_[k]))]
    k = ~rocky & forest[r_, c_] & pre[r_, c_]
    cand += [(x, y, "forest", None, None) for x, y in zip(*grid.xy(r_[k], c_[k]))]
    for _, t, g, ref in by("tree"):
        circ, ht = _num(t.get("circumference")), _num(t.get("height"))
        if (circ is not None and circ < 0.6) or (ht is not None and ht < 8):
            continue
        cand.append((g.x, g.y, "tree", ref, None))
    # OSM lines (tree rows, cliffs, guard rails): one candidate per 2 m lattice block
    # they cross, as the rock and forest cells (_per_block).
    for _, t, g, ref in by("tree_row"):
        cand += [(x, y, "tree", ref, None) for x, y, _ in _per_block(grid, g)]
    # Bolts at OSM points (a route top, a cliff point) go to the highest ground
    # within +-1 m: OSM lines are often drawn a metre or two off the rim. Trees and
    # guard rails stay where they are.
    bolts = [(x, y, "climbing_top", ref, None) for _, t, g, ref in by("climbing_top")
             for x, y in ([(g.x, g.y)] if g.geom_type == "Point" else [])]
    bolts += [(x, y, "cliff", ref, (b + 90) % 360) for _, t, g, ref in by("cliff") for x, y, b in _per_block(grid, g)]
    if bolts:
        br, bc = grid.rc(np.array([k[0] for k in bolts]), np.array([k[1] for k in bolts]))
        on = (br >= 0) & (br < grid.ny) & (bc >= 0) & (bc < grid.nx)
        hr, hc_ = highest(z, br[on], bc[on], NEAR_OFFS)
        bx, by_ = grid.xy(hr, hc_)
        bolts = [(float(x), float(y), *k[2:]) for k, x, y in zip([k for k, o in zip(bolts, on) if o], bx, by_)]
        bolts = list({(k[0], k[1], k[2]): k for k in bolts}.values())  # two points moved onto one cell: one candidate
    cand += bolts
    # Guard rails: OSM has no post positions (way nodes are only its shape); posts
    # stand 1-4 m apart, so one is within ~1.5 m of each point on the line.
    for _, t, g, ref in by("guard_rail"):
        cand += [(x, y, "guard_rail", ref, None) for x, y, _ in _per_block(grid, g)]
    tally("candidates", (k[2] for k in cand))
    px, py = (np.array([k[i] for k in cand], float).reshape(-1) for i in range(2))
    rr, cc = grid.rc(px, py)
    ok_in = (rr >= 0) & (rr < grid.ny) & (cc >= 0) & (cc < grid.nx)
    hc = np.zeros(len(cand))
    ri, ci = rr[ok_in], cc[ok_in]
    forest_c = np.array([k[2] in ("tree", "forest") for k in cand], bool)[ok_in]
    hc[ok_in] = np.where(forest_c, rig_h[ri, ci], np.maximum(chm[ri, ci], RIG_BASE))  # each candidate's rig height: forest 1/4 CHM (at least 1.5 m), the others max(DSM, DTM + 1.5 m)
    keep = np.zeros(len(cand), bool)
    keep[ok_in] = inside[ri, ci] & ~bad[ri, ci] & ~lu_bad[ri, ci] & (grid.sampler(z)(px[ok_in], py[ok_in]) + hc[ok_in] - CLEAR_MIN - Smin[ri, ci] >= 0)
    idx = np.nonzero(keep)[0]
    cand = [cand[i] for i in idx]
    px, py, hc, rr, cc = px[idx], py[idx], hc[idx], rr[idx], cc[idx]
    tally("prefilter", (k[2] for k in cand))
    P = len(cand)

    # Ray march, N_DIRS directions out to MARCH_M: 0.5 m steps to 16 m (thin
    # blockers), 1 m after; the surface at 1 m steps.
    ownable = {ref: i + 1 for i, ref in enumerate(sorted({k[3] for k in cand if k[3]}))}
    own_id = np.array([ownable.get(k[3], 0) for k in cand], np.int32)
    if legacy is not None:
        strip, corr, strip_own, corr_own, lu_block, lu_corr = _blocker_rasters(grid, legacy, lu, clearance, ownable)
    else:
        strip = corr = lu_block = lu_corr = np.zeros(grid.shape, bool)
        strip_own = corr_own = np.zeros(grid.shape, np.int32)
    # The aerial corridor: WIRE_HALF_M round an aerial way (the overlay's power and
    # telecom lines, aerialways...: the "wire" role, its whole line); a ray through it
    # is blocked. An anchor under the wire itself is out.
    wire = rast("wire", WIRE_HALF_M) > 0
    wire_on = rast("wire", 0.5) > 0
    on_lu = wire_on[rr, cc]  # under a wire: out (blocking landuse is already dropped above)
    zs, Ss = grid.sampler(z), grid.sampler(S)
    zc = zs(px, py)
    own_crown = np.array([k[2] in ("tree", "forest") for k in cand], bool)
    crown_r = np.where(own_crown, np.maximum(CROWN_R, chm[rr, cc] / 4), CROWN_R)  # CHM / 4; every candidate skips its own crown
    steps = np.r_[np.arange(0.5, 16.0, 0.5), np.arange(16.0, MARCH_M + 0.5, 1.0)]
    bin_of = np.searchsorted(BINS, steps - 1e-9)  # step s in (BINS[k - 1], BINS[k]]
    th = np.radians(np.arange(N_DIRS) * 360 / N_DIRS)
    UX, UY = np.sin(th), np.cos(th)
    # The blockers as one bit raster, read by flat index: bit 1 = line strip and
    # landuse (from 0.5 m), bit 2 = corridor (from c), bit 4 = the wire itself (from
    # 0.5 m), bit 8 = the aerial corridor (from WIRE_HALF_M), bit 16 = the landuse
    # corridor (from its reach, a square window: r sqrt 2). A wire hangs in the air, so
    # bits 4 and 8 end the direction. Each band is tested only from its own half-width
    # on, so nothing behind the anchor can block (same as the corridor from c).
    # ponytail: a band blocker beside the first half-width ahead is missed when the
    # ray does not cross it; per-ray along-checks on a distance transform if it matters.
    # Own ids only if any exist.
    lu_r = max(1, math.ceil(clearance)) * math.sqrt(2)
    bits = ((strip | lu_block).astype(np.uint8) | (corr.astype(np.uint8) << 1) | (wire_on.astype(np.uint8) << 2)
            | (wire.astype(np.uint8) << 3) | (lu_corr.astype(np.uint8) << 4)).ravel()
    so, co = strip_own.ravel(), corr_own.ravel()
    has_own = bool(so.any() or co.any())
    K = len(BINS)
    sprof = np.full((P, N_DIRS, K), -np.inf, np.float32)
    bprof = np.full((P, N_DIRS, K), -np.inf, np.float32)
    touch = np.full((P, N_DIRS), np.inf, np.float32)
    lim = hc - CLEAR_MIN  # the level line touches where the surface rises above this
    for k in range(N_DIRS):
        alive = np.nonzero(~on_lu)[0]
        for s, kb in zip(steps, bin_of):
            if not alive.size:
                break
            qx, qy = px[alive] + s * UX[k], py[alive] + s * UY[k]
            r, cl = grid.rc(qx, qy)
            off = (r < 0) | (r >= grid.ny) | (cl < 0) | (cl >= grid.nx)  # off the grid: the direction ends (a tile's grid has MARCH_PAD)
            fi = np.where(off, 0, r * grid.nx + cl)
            mask = (3 if 0 < clearance <= s else 1) | 4 | (8 if s >= WIRE_HALF_M else 0) | (16 if s >= lu_r else 0)
            hit = np.where(off, 0, bits[fi] & mask)
            b = hit != 0
            if has_own:
                o = own_id[alive]
                b |= (so[fi] != 0) & (so[fi] != o)
                if mask & 2:
                    b |= (co[fi] != 0) & (co[fi] != o)
            gone = ((hit & 12) != 0) | off  # the wire or its aerial corridor
            if b.any():  # a blocker here: keep its ground height above z(p), the highest per bin
                bi = alive[b]
                bprof[bi, k, kb] = np.maximum(bprof[bi, k, kb], zs(qx[b], qy[b]) - zc[bi])
            if s == int(s):  # the surface at 1 m steps; not within the anchor's own crown
                v = Ss(qx, qy) - zc[alive]
                v[s <= crown_r[alive]] = -np.inf
                sprof[alive, k, kb] = np.maximum(sprof[alive, k, kb], v)
                gone |= v > lim[alive]
            touch[alive[gone], k] = s
            alive = alive[~gone]
    touch[on_lu] = 0
    sprof[BINS[None, None, :] >= touch[:, :, None]] = np.inf

    # Standing: walkable ground (slope < 40°) within 3 m, where the rigger stands.
    # Not the slope at the point: at a rim that window holds the face.
    st = grid.sampler(_sep(slope, 3, np.min))(px, py)
    exempt = np.array([k[2] in _NO_STANDING for k in cand], bool)

    # Keep only the candidates with a direction free out to X_END_MIN (not under a
    # wire), whose standing term can be above 0: the others never give heat or an
    # anchor. Before the reach query, which costs the most here.
    idx = np.nonzero((touch.max(axis=1) >= X_END_MIN) & (exempt | (st < STAND_MAX)))[0]
    roles_ = ("wire", "structure", "road", "rail", "building", "built", "false_rim",
              "ground_hazard", "protected", "restriction", "water", "access")
    trees = {r: STRtree([g for _, _, g, _ in by(r)]) for r in roles_}
    if reach is not None:  # the access: near enough to a highway=*, in distance and height
        if ground_at is None:
            inside = lambda x, y: (x > grid.x0) & (x < grid.x0 + grid.nx - 1) & (y < grid.ytop) & (y > grid.ytop - grid.ny + 1)
            ground_at = lambda x, y: np.where(inside(x, y), zs(x, y), np.nan)
        idx = idx[near_path(px[idx], py[idx], zc[idx], trees["access"], reach, ground_at)]
    cand = [cand[i] for i in idx]
    px, py, hc, rr, cc, zc, st, exempt = px[idx], py[idx], hc[idx], rr[idx], cc[idx], zc[idx], st[idx], exempt[idx]
    on_lu = on_lu[idx]
    tally("viable_and_reach", (k[2] for k in cand))
    k_.st, k_.exempt = st, exempt
    k_.cand, k_.px, k_.py, k_.rr, k_.cc, k_.zc, k_.hc = cand, px, py, rr, cc, zc, hc
    k_.sprof, k_.bprof, k_.on_lu = sprof[idx].astype(np.float16), bprof[idx].astype(np.float16), on_lu
    k_.touch = touch[idx].astype(np.float16)
    k_.rock, k_.lidar = rock[rr, cc], lidar[rr, cc]
    k_.hz = {"trees": trees, "restr": by("restriction")}
    return k_


def near_path(px, py, zc, paths, reach, ground_at):
    """Which points have a path (an STRtree of highway=*) within reach[0] whose
    nearest point is within reach[1] of their height (NaN height: the distance
    alone decides). Every path in reach counts, not only the nearest: a road at a
    cliff's foot must not hide a path behind the anchor. The path points are
    deduplicated on a 2 m grid for the DEM."""
    ok = np.zeros(len(px), bool)
    if not len(px) or not len(paths.geometries):
        return ok
    pts = shapely.points(px, py)
    src, tgt = paths.query(pts, predicate="dwithin", distance=reach[0])
    if not len(src):
        return ok
    # ponytail: one nearest point per way; a long way that climbs past the anchor's
    # height is tested at that point only. Segmentize the ways if that misses anchors.
    near = shapely.get_coordinates(shapely.shortest_line(pts[src], paths.geometries[tgt]))[1::2]
    keys, inv = np.unique(np.round(near / 2), axis=0, return_inverse=True)
    hz = np.asarray(ground_at(keys[:, 0] * 2, keys[:, 1] * 2), float)[inv.ravel()]
    ok[src[~(np.abs(zc[src] - hz) > reach[1])]] = True
    return ok


def best_per_block(ids, xs, ys, rig, score, b):
    """One id per block of b x b m (b <= 0: all), the best by score + TOP_W x top,
    top = 1 at the highest rig point among the ids compared, 0 at TOP_M below it."""
    def pick(m):
        top = max(rig[i] for i in m)
        return max(m, key=lambda i: score[i] + TOP_W * max(0.0, 1 - (top - rig[i]) / TOP_M))
    if b <= 0:
        return list(ids)
    blocks = {}
    for i, x, y in zip(ids, xs, ys):
        blocks.setdefault((x // b, y // b), []).append(i)
    return [pick(m) for m in blocks.values()]


def thin_ellipsoid(ids, xs, ys, rig, score):
    """The ids kept so that no two rig points (x, y, rig) lie within one ellipsoid of THIN_H
    across and THIN_V high of each other (each owns half of that, none overlap), greedy by
    score + TOP_W x top, top = 1 at the highest rig point within that ellipsoid, 0 at TOP_M
    below it: a steep face keeps a point every THIN_V m of height, flat ground one per ~140 m².
    ponytail: per tile, so two points on the two sides of a tile edge can both stay."""
    if not len(ids):
        return []
    r = np.array([rig[i] for i in ids])
    nb = cKDTree(np.c_[xs, ys, r * (THIN_H / THIN_V)]).query_ball_point(
        np.c_[xs, ys, r * (THIN_H / THIN_V)], THIN_H * (1 - 1e-9))  # inside the ellipsoid (itself included)
    pri = [score[i] + TOP_W * max(0.0, 1 - (r[n].max() - r[k]) / TOP_M) for k, (i, n) in enumerate(zip(ids, nb))]
    alive, out = np.ones(len(ids), bool), []
    for k in np.argsort(pri, kind="stable")[::-1]:
        if alive[k]:
            out.append(ids[k])
            alive[nb[k]] = False
    return out


def takeoff(k_: Core, fall: Fall, bound=False):
    """(P, N_DIRS) take-off distances [m] of a prepare() result: the start of the
    first distance bin from which the level line passes the fall test (surface and
    blockers) in every bin out to fall.x_end; inf: never (the last bin before x_end
    fails), the line touches before x_end, or a blocker where the fall test fails over it.
    bound: a lower bound instead, for find_pairs' prefilter (a real line's take-off can lie
    past MARCH_M, and a bin holds its worst sample): the start of the last failing bin,
    also when it is the last bin (no inf for "not yet taken off"); still inf for a touch or
    a blocker. Only the directions free out to x_end are computed (a few %), and the blockers only
    where a direction holds one (bprof is -inf almost everywhere): ~15x the full arrays."""
    t = np.full(k_.touch.shape, np.inf, np.float32)
    pi, di = np.nonzero(k_.touch.astype(np.float32) >= fall.x_end)
    if not len(pi):
        return t
    nl = int(np.searchsorted(BIN0, fall.x_end))  # the bins before x_end: a prefix
    x = np.clip(BINS[:nl] / fall.L, 0, 1)
    thr = k_.hc[pi, None].astype(np.float32) - (fall.need0 + fall.smid * 4 * x * (1 - x)).astype(np.float32)  # surface at most this
    thr += (BIN0[:nl] * fall.tilt).astype(np.float32)  # the rising line: its height at the bin's start, the lowest in the bin
    fail = k_.sprof[pi, di, :nl].astype(np.float32) > thr
    last = nl - 1 - fail[:, ::-1].argmax(axis=1)  # the last failing bin: the take-off is at its end
    if bound:
        tv = np.where(fail.any(axis=1), BIN0[last], 0.0)
    else:
        tv = np.where(fail.any(axis=1), np.where(last == nl - 1, np.inf, BINS[last]), 0.0)
    b16 = k_.bprof[pi, di, :nl]
    has_b = (b16.view(np.uint16) != np.uint16(0xFC00)).any(axis=1)  # 0xFC00: float16 -inf, no blocker
    if has_b.any():
        tv[has_b] = np.where((b16[has_b].astype(np.float32) > thr[has_b]).any(axis=1), np.inf, tv[has_b])
    t[pi, di] = tv
    return t


def evaluate(k_: Core, fall: Fall | None = None, stats=None, thin_r=2.0, heat_only=False, ellipsoid=False):
    """(anchors, heat) of a prepare() result for the fall rules (default: fall_rules(ISA_DEFAULT)):
    only arithmetic on the cached arrays, then hazards and score for the anchors kept.
    A direction passes when its take-off distance (takeoff) is at most fall.allow.
    anchors: GeoJSON-ready dicts (UTM x, y) of the points that pass every rule.
    heat: a grid raster, 0..1 at each candidate: 1 where a direction passes,
    falling to 0 at twice the allowed take-off, times the standing slope's ramp;
    0 where no direction takes off within MARCH_M (the reach is prepare's filter).
    thin_r: the block size of the points: one green cell (an anchor) per
    thin_r x thin_r m block, the best by the score before the warnings + TOP_W x
    its height against the block's top: 2 x the corridor half-width (analyse).
    ellipsoid: thin_ellipsoid instead (the view; thin_r unused). heat_only: ([], heat),
    without the anchors' loop (sector, score, hazards): the heat tiles need only the arithmetic."""
    fall = fall or fall_rules(ISA_DEFAULT)
    stats = {} if stats is None else stats
    stats.update(k_.stats)
    tally = lambda stage, kinds: stats.__setitem__(stage, dict(Counter(kinds)))
    grid, cand = k_.grid, k_.cand
    heat = np.zeros(grid.shape, np.float32)
    if not cand:
        return [], heat
    hv = k_.hc  # each candidate's rig height
    t = takeoff(k_, fall)  # (P, N_DIRS)
    okd = t <= fall.allow
    st, exempt = k_.st, k_.exempt
    ramp = np.clip(2 - t / max(fall.allow, 1.0), 0, 1)  # 1 up to allow, 0 at twice it
    stand_t = np.where(exempt, 1.0, np.clip((STAND_MAX - st) / (STAND_MAX - STAND_OK), 0, 1))
    np.maximum.at(heat, (k_.rr, k_.cc), (ramp.max(axis=1) * stand_t).astype(np.float32))
    if heat_only:
        return [], heat
    t_lb = takeoff(k_, fall, bound=True)  # find_pairs' prefilter (t_dirs)
    is_anchor = okd.any(axis=1) & (exempt | (st < STAND_OK))
    tally("takeoff", (k[2] for k, ok in zip(cand, okd.any(axis=1)) if ok))
    tally("standing", (k[2] for k, ok in zip(cand, is_anchor) if ok))

    # Points: thin_ellipsoid (view) or one per block of thin_r m (best_per_block), by the score
    # before warnings + the top term. Then the hazards for the kept
    # ones only: those queries cost the most, and they hardly differ within a block.
    idx = np.nonzero(is_anchor)[0]
    step_deg = 360 / N_DIRS
    best = {}
    for i in idx:
        x, y, typ, ref, osm_dir = cand[i]
        if typ == "rock_surface" and st[i] >= STAND_OK:
            typ = "rock_wall"
        k0, n = _sector(okd[i])
        width = n * step_deg
        a = (k0 * step_deg - step_deg / 2) % 360
        mid = (a + width / 2) % 360
        info = []
        conf = TYPES[typ] * (float(k_.rock[i]) if typ in _ROCK_TYPES else 1.0) * (1.0 if k_.lidar[i] else 0.3)
        if osm_dir is not None and abs((osm_dir - mid + 180) % 360 - 180) > width / 2 + 45:
            conf *= 0.5
            info.append("osm_cliff_direction_differs")
        t_best = float(t[i].min())
        terms = {
            "takeoff": float(np.clip(1 - t_best / max(fall.allow, 1.0), 0, 1)),
            "anchor": conf,
            "sector": min(1.0, width / 180),
        }
        best[i] = (i, a, width, terms, info, typ, t_best)
    pre = {i: sum(WEIGHTS[k] * v for k, v in best[i][3].items()) for i in best}  # the score before warnings
    rig = {i: k_.zc[i] + hv[i] for i in best}
    ids = list(best)
    keep = (thin_ellipsoid if ellipsoid else lambda *a: best_per_block(*a, thin_r))(ids, k_.px[ids], k_.py[ids], rig, pre)
    tally("thinned", (best[i][5] for i in keep))
    best = {i: best[i] for i in keep}

    trees = k_.hz["trees"]
    hit = lambda role, geom: len(trees[role].query(geom, predicate="intersects")) > 0
    out = []
    for i, a, width, terms, info, typ, t_best in best.values():
        x, y, _, ref, _ = cand[i]
        h_a = float(hv[i])
        wedge = _wedge(x, y, a, width, MARCH_M)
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
        score = pre[i] * WARN_FACTOR ** len(warns)
        out.append({
            "x": float(x), "y": float(y), "anchor_type": typ, "z": round(float(k_.zc[i]), 1), "h_a": round(h_a, 2),
            "sector_deg": [round(a, 1), round((a + width) % 360 if width < 360 else 360.0, 1)],
            "sector_width_deg": round(width, 1), "takeoff_m": round(t_best, 1),
            "score": round(score, 3), "score_terms": {t: round(v, 2) for t, v in terms.items()},
            "warnings": warns, "info": info, "dem_lowres": not bool(k_.lidar[i]),
            "h_lo": round(RIG_BASE if typ in ("tree", "forest") else h_a, 2),  # the low rig: a tree's 1.5 m; the others have one height
            "t_dirs": tuple(float(v) for v in t_lb[i]),  # a lower bound of the take-off per direction: find_pairs
            "osm_refs": [ref] if ref else [],
        })
    return out, heat


ISA_DEFAULT = {"leash_m": 1.5, "sag_pct": 4.0, "fail_m": FAIL_M}  # the UI's defaults: analyse's and evaluate's


def analyse(grid: Grid, inner, z, lidar, feats, lu, isa=ISA_DEFAULT, lengths=(15.0, 50.0),
            legacy=None, clearance=1.0, stats=None, reach=REACH_DEFAULT, S=None):
    """(anchors, heat) for one area: evaluate(prepare(...)) with fall_rules(isa, lengths).
    z: terrain (NaN = no data); lidar: the LiDAR mask; feats: osm_features; lu:
    landuse_labels; legacy: legacy_blockers (None skips them); clearance: the corridor
    half-width, as /spots' clearance_m; stats: filled with the count of each anchor
    type after each stage."""
    k_ = prepare(grid, inner, z, lidar, feats, lu, legacy, clearance, S=S, reach=reach)
    return evaluate(k_, fall_rules(isa, lengths), stats, 2 * clearance)


COARSE_N = 8         # inner-part stations of the quick reject, before the 1 m check
FINE_CHUNK = 400_000  # 1 m samples per chunk of lines (x 9 across: bounds the memory)


def isa_sag(L, rise, isa, t=0.5):
    """Walker sag below the chord [m], the walker at the fraction t of the span (default mid-span), for lines of length L and rise
    (B above A) under the rig `isa` (dict: pretension_n, w_npm, ea_n, walker_n);
    catenary.py, the frontend's model. NaN where the solver fails. With `sag_pct` (the UI's
    "Sag %" mode: the walker's mid-span sag as % of the span) the main's sag is given: no solve (at t: x 4t(1 - t)).
    With `backup` too, S is the backup's loaded sag instead (`backup_sag`)."""
    if isa.get("sag_pct"):
        main = isa["sag_pct"] / 100 * np.asarray(L, float) * 4 * t * (1 - t)
        return np.maximum(main, backup_sag(L, rise, isa, t)) if isa.get("backup") else main
    L0 = catenary.solve_unloaded(L, rise, isa["pretension_n"], isa["w_npm"], isa["ea_n"])
    sag, _, _ = catenary.solve_loaded(L, rise, L0, isa["w_npm"], isa["ea_n"], isa["walker_n"],
                                      isa["pretension_n"], t)
    return sag + t * rise  # sag is below A; the chord at t is t x rise above A


def fail_sag(L, rise, isa):
    """The sag the fall test counts, the same at every x: the walker's sag with the walker at fail_m from an anchor
    (fail_allow(fail_m, L); the fail zone's far end), not at mid-span."""
    L = np.asarray(L, float)
    return isa_sag(L, rise, isa, fail_allow(isa.get("fail_m", FAIL_M), L) / L)


ISA_LEASH_M = 1.5  # the ISA's own fall test, H > 2 (L + S), with this leash: only reported (a line's isa_std_ok, /isa)
BACKUP_SLACK = 0.01  # the backup's length past the main's under the walker's bounce: this share of the main's natural length


def backup_sag(L, rise, isa, t=0.5):
    """The ISA's S: the walker's mid-span sag below the chord [m] on the backup after the main fails. The backup's
    length: the main's (its pre-tension solved per line for the Sag %) stretched under the walker's bounce
    (walker × dyn_factor at mid-span) + BACKUP_SLACK of its natural length: the backup takes no load while
    walking. Then the backup as one line: that natural length, the main + backup weight (w_npm) spread over it,
    the main's stiffness, at no pre-tension. Where the solver fails, the V of the backup's length (no stretch).
    ponytail: solved level, once per 1 m of chord, then / cos(tilt) (a tilted line sags as a level one of its chord,
    across it): ~1 % off at the 15° tilt maximum; per (L, rise) is ~20× slower on a large view."""
    L, rise, t = np.broadcast_arrays(np.asarray(L, float), np.asarray(rise, float), np.asarray(t, float))
    c = np.hypot(L, rise)
    uq, inv = np.unique(np.c_[np.maximum(np.round(c.ravel()), 1.0), np.round(t.ravel(), 3)], axis=0, return_inverse=True)
    u, tu, inv = uq[:, 0], uq[:, 1], inv.ravel()
    EA, w, W = isa["ea_n"], isa["w_npm"], isa["walker_n"]
    with np.errstate(all="ignore"):
        H0 = catenary.solve_h0_for_sag(u, 0.0, w, EA, W, isa["sag_pct"] / 100)
        L0 = catenary.solve_unloaded(u, 0.0, H0, w, EA)
        Lb = catenary.solve_loaded(u, 0.0, L0, w, EA, W * isa.get("dyn_factor", 2.0), H0, 0.5, arc=True)[3] + BACKUP_SLACK * L0
        vee = 0.5 * np.sqrt(np.maximum(Lb ** 2 - u ** 2, 0))
        H = (W + w * L0 / 2) * u / (4 * np.maximum(vee, isa["sag_pct"] / 100 * u))  # the V's tension: Newton's start
        s = catenary.solve_loaded(u, 0.0, Lb, w * L0 / Lb, EA, W, H, tu)[0]
        s = np.where(np.isfinite(s), s, vee) / u  # NaN (no main solve): find_pairs drops the line
    return (s[inv].reshape(L.shape) * c * c / np.maximum(L, 1e-9))  # the sag as a share of the chord, vertical


HULL_SMOOTH_M = 8.0  # m: the outline's closing radius (notches narrower than twice this fill in)
HULL_PAD_M = 3.0  # m: the outline's half-width round the anchors and along the chains between them (cluster_outline)
CLUSTER_H, CLUSTER_V = 20.0, 10.0  # m: the link ellipsoid's semi-axes: two rig points with (d/CLUSTER_H)² + (dz/CLUSTER_V)² <= 1 link; chains link
H_PCT = 0.75  # the shown line per cluster pair: the highest this-quantile height of the chord over S (1 m samples, whole line)
CHAIN_MIN_M = 10.0  # m: the clusters chain on the anchors of the lines from this length up (the Highline scale's start), whatever the min length


def _links(P):
    """(k, 2) index pairs of the rows of P (x, y, rig top) within the ellipsoid of semi-axes CLUSTER_H (plan), CLUSTER_V (height)."""
    return cKDTree(P * [1, 1, CLUSTER_H / CLUSTER_V]).query_pairs(CLUSTER_H, output_type="ndarray")  # height scaled: a ball


def cluster_outline(P):
    """The outline of one cluster (rows x, y, rig top of its anchors, at least two): a disc of HULL_PAD_M round
    each anchor and a ribbon of the same half-width along the minimum spanning tree of its links, so it follows
    the chains and is not convex (a shape of 3 m wide, not a filled blob, where the anchors are dense)."""
    q = _links(P)
    d = np.hypot(*(P[q[:, 0], :2] - P[q[:, 1], :2]).T) + 1e-6  # (an exact 0 would be no edge)
    t = minimum_spanning_tree(coo_matrix((d, (q[:, 0], q[:, 1])), shape=(len(P), len(P)))).tocoo()
    o = MultiPoint(P[:, :2]).buffer(HULL_PAD_M, 8).union(
        MultiLineString([P[[i, j], :2] for i, j in zip(t.row, t.col)]).buffer(HULL_PAD_M, 8))
    # Smooth: a closing fills the notches narrower than 2 x HULL_SMOOTH_M, an opening shaves the spikes narrower
    # than the ribbon; kept only if every anchor is still inside.
    sm = o.buffer(HULL_SMOOTH_M, 8).buffer(-HULL_SMOOTH_M, 8).buffer(-0.8 * HULL_PAD_M, 8).buffer(0.8 * HULL_PAD_M, 8).simplify(0.3)
    return sm if shapely.contains_xy(sm, P[:, 0], P[:, 1]).all() else o


def cluster_lines(found, pairs, chain=None):
    """Clusters of the anchors that end a line of `chain` (default: `pairs`; single linkage: any two of them within
    CLUSTER_H in the plan and CLUSTER_V in height join their clusters; an anchor with no line links nothing) and
    one line of `pairs` per pair of clusters: the one highest over the surface, by the H_PCT quantile of its height
    on the whole line (find_pairs' h_q; a real line between two real anchors, no score).
    The view chains on the lines from CHAIN_MIN_M up, so the min length does not change the clusters. The lines
    inside one cluster are one more group: a chain can join both ends of a long line. Returns ([(the kept pair, all
    the pairs between its two clusters)], the lines inside one cluster, the cluster label of each anchor (-1: no
    line), the key of each cluster: its lowest anchor's "x,y", the same in every view that sees it).
    ponytail: a cluster cut by the view's margin may pick another line; the UI then shows two."""
    lab = np.full(len(found), -1)
    if not pairs:
        return [], [], lab, []
    u = np.unique([i for p in (chain or pairs) for i in p[:2]] + [i for p in pairs for i in p[:2]])  # the anchors with a line
    P = np.array([[found[i]["x"], found[i]["y"], found[i]["z"] + found[i]["h_a"]] for i in u], float)
    m = len(u)
    q = _links(P)
    _, l = connected_components(coo_matrix((np.ones(len(q)), (q[:, 0], q[:, 1])), shape=(m, m)), directed=False)
    lab[u] = l
    best, inner = {}, []
    for p in pairs:
        i, j = p[:2]
        if lab[i] == lab[j]:  # inside one cluster: its clearest line shows too (key (c, c))
            inner.append(p)
        key = (min(lab[i], lab[j]), max(lab[i], lab[j]))
        if key not in best:
            best[key] = [p[8], p, []]
        elif p[8] > best[key][0]:
            best[key][:2] = p[8], p
        best[key][2].append(p)
    low = {}  # the lowest (x, y) of each cluster
    for k in np.lexsort((P[:, 1], P[:, 0]))[::-1]:
        low[l[k]] = P[k]
    return [(p, ps) for _, p, ps in best.values()], inner, lab, [f"{low[c][0]:.1f},{low[c][1]:.1f}" for c in range(l.max() + 1)]


def _crown(a):
    """The anchor's own crown radius on its lines: max(CROWN_R, CHM / 4) for a tree or forest, CROWN_R else."""
    return max(CROWN_R, a["h_a"]) if a["anchor_type"] in ("tree", "forest") else CROWN_R


def find_pairs(grid: Grid, z, found, lengths=(15.0, 50.0), angles=(0.0, 90.0), stats=None, isa=None):
    """Lines between anchors (analyse's dicts, UTM x, y): [(i, j, length, angle,
    min clearance, margin, sa, sb, h_q, isa_std_ok)] with i, j indexes into `found`; sa, sb: the
    lengths at each end where the fall test fails; h_q: the H_PCT quantile (75 %) of the chord's
    height over the surface, 1 m samples on the whole line. A pair passes when
      - its length is in `lengths` and its angle (between the rig points) in `angles`;
      - the two take-off lower bounds toward each other (t_dirs: takeoff(bound=True), the
        anchor stage's level line and mean length; the least of the nearest ray and its two
        neighbours) add up to at most fail_allow(fail_m, L);
      - the straight line between the rig points stays CLEAR_MIN above the surface
        (z) everywhere but within each anchor's own crown (_crown);
      - the fall test fails only at the ends, on sa + sb <= fail_allow(fail_m, L)
        (isa['fail_m'], default FAIL_M). The fall test: with `isa` (dict: leash_m
        + the rig of isa_sag, optional max_drop_m) the line is at least the walker's
        max drop above the surface: max_drop_m if given, else 2 leash + sag, room
        for a leash fall into the backup (S: the backup's loaded sag, isa_sag). Looser
        than the ISA's H > 2 (L + S) (ISA, "Midlines - low highlines", 2015:
        https://slacklineinternational.org/wp-content/uploads/2015/11/Midlines-low_highlines_ISA_2015.11.05_en_v5.pdf), and that all
        around: no surface inside the cylinder of radius need(x) around the line,
        sampled at the line and at 8 points across under it. sag = the walker's sag with the walker at
        fail_m from an anchor (fail_sag), the same at every x. Without isa: need 0.
        A fail zone longer than L / 2 is never allowed (FAIL_CAP <= 0.5), so the
        passing part holds the midpoint: sa = the end of the last fail before it,
        sb = from the first fail after it.
    isa_std_ok: the ISA's own 2 (ISA_LEASH_M + sag) straight under the line (no cylinder, as /isa), with the
    same fail zones rule; only reported (None with a max_drop_m or without isa).
    Cheap tests first: range, take-off and angle on all pairs; then COARSE_N samples
    on the middle that must pass (a safe reject); then every 1 m on the rest."""
    stats = {} if stats is None else stats
    if len(found) < 2:
        return []
    fail_m = (isa or {}).get("fail_m", FAIL_M)
    X = np.array([a["x"] for a in found]); Y = np.array([a["y"] for a in found])
    Z = np.array([a["z"] for a in found])
    HI = np.array([a["h_a"] for a in found])  # each end's rig height: the top (h_a) or the low one (h_lo): the 4 combos
    LO = np.array([a.get("h_lo", a["h_a"]) for a in found])
    T = np.array([a.get("t_dirs", (0.0,) * N_DIRS) for a in found], float)  # (n, N_DIRS)
    CR = np.array([_crown(a) for a in found])
    lo, hi = lengths
    # The take-off toward a bearing: the least of the nearest ray and its two neighbours (a line runs
    # up to half a ray step off its nearest ray: 1.6 m at 16 m, 3 m at 32 m).
    Tn = np.minimum(np.minimum(np.roll(T, 1, axis=1), np.roll(T, -1, axis=1)), T)
    t_at = lambda k, brg: Tn[k, np.round(brg / (360 / N_DIRS)).astype(np.int64) % N_DIRS]
    # All pairs in the length range whose take-offs fit, without ever holding
    # the pairs that do not: sorted by x, each chunk of rows meets only the columns
    # within hi in x, and the take-off and angle tests run inside the chunk.
    order = np.argsort(X, kind="stable")
    Xs = X[order]
    ii, jj, hha, hhb, n_range = [], [], [], [], 0
    for s0 in range(0, len(found), 256):
        s1 = min(len(found), s0 + 256)
        c1 = int(np.searchsorted(Xs, Xs[s1 - 1] + hi, side="right"))
        I, J = order[s0:s1, None], order[None, s0:c1]
        L = np.hypot(X[J] - X[I], Y[J] - Y[I])
        r, c = np.nonzero((np.arange(s0, c1)[None, :] > np.arange(s0, s1)[:, None]) & (L >= lo) & (L <= hi))
        n_range += len(r)
        a, b = order[s0 + r], order[s0 + c]
        brg = np.degrees(np.arctan2(X[b] - X[a], Y[b] - Y[a])) % 360
        k = t_at(a, brg) + t_at(b, (brg + 180) % 360) <= fail_allow(fail_m, L[r, c])
        a, b, Lc = a[k], b[k], L[r, c][k]
        # The 4 combos of low/top rig at the two ends: the chord's clearance only grows with each end's height, so a
        # combo matters only where a higher one breaks the angle range: keep the combos in range that no other in range tops.
        ha, hb = np.stack([LO[a], HI[a]], 1), np.stack([LO[b], HI[b]], 1)
        ang = np.degrees(np.arctan(np.abs(Z[b, None, None] + hb[:, None, :] - Z[a, None, None] - ha[:, :, None]) / Lc[:, None, None]))
        v = (ang >= angles[0]) & (ang <= angles[1])
        v[:, 0, :] &= (LO[a] != HI[a])[:, None]  # an end with one height has one combo
        v[:, :, 0] &= (LO[b] != HI[b])[:, None]
        keep = v.copy()
        keep[:, 1, 0] &= ~v[:, 1, 1]; keep[:, 0, 1] &= ~v[:, 1, 1]
        keep[:, 0, 0] &= ~(v[:, 1, 1] | v[:, 1, 0] | v[:, 0, 1])
        q, ea, eb = np.nonzero(keep)
        ii.append(a[q]); jj.append(b[q]); hha.append(ha[q, ea]); hhb.append(hb[q, eb])
    i, j, HA, HB = (np.concatenate(v) for v in (ii, jj, hha, hhb))
    TA, TB = Z[i] + HA, Z[j] + HB  # each line's rig points
    stats["pairs_in_range"] = n_range
    L = np.hypot(X[j] - X[i], Y[j] - Y[i])
    angle = np.degrees(np.arctan(np.abs(TB - TA) / L))
    stats["pairs_takeoff_and_angle"] = len(i)

    Su = grid.sampler(np.where(np.isnan(z), np.inf, z))  # no data: never clear (bilinear)
    # The corridor's radius along each line: need = h0 + hamp, the same at every t (hamp: the sag with the walker at fail_m, fail_sag):
    # 2 leash + 1.2 sag (the sag once: not the ISA's 2 (leash + sag)), or the Max drop as given (0 without isa).
    need0 = 0.0 if isa is None else float(isa["max_drop_m"] if isa.get("max_drop_m") is not None else 2 * isa["leash_m"])
    h0, hamp = np.full(len(i), need0), np.zeros(len(i))
    if isa is not None and isa.get("max_drop_m") is None:
        hamp = SAG_K * np.nan_to_num(fail_sag(L, TB - TA, isa), nan=np.inf)  # the centre: the backup's sag if any
    hamp_end = hamp  # the fail zones at the ends: the main's sag, as the anchor test
    if isa is not None and isa.get("backup") and isa.get("max_drop_m") is None:
        hamp_end = SAG_K * np.nan_to_num(fail_sag(L, TB - TA, {**isa, "backup": False}), nan=np.inf)
    allow_l = fail_allow(fail_m, L)  # the fail zones together: each end's is at most this, so the centre is [allow, L - allow]
    DX, DY, DZ = X[j] - X[i], Y[j] - Y[i], TB - TA
    # No surface inside the cylinder of radius need around the line: at a sideways
    # offset y = fr need, the surface stays need sqrt(1 - fr^2) below the chord.
    across = [(fr, math.sqrt(1 - fr * fr)) for fr in ((-1.0, -0.75, -0.5, -0.25, 0.25, 0.5, 0.75, 1.0) if isa else ())]

    def room(k, t):
        """Pairs k, distances t from A (same shapes): (the line's height over the
        surface, the least room left in its cylinder: < 0 fails the fall test,
        touches: the line within CLEAR_MIN of the surface outside the own crowns)."""
        f = t / L[k]
        chord = TA[k] + DZ[k] * f
        cx, cy = X[i[k]] + DX[k] * f, Y[i[k]] + DY[k] * f
        mid = chord - Su(cx, cy)
        need = h0[k] + np.where((t >= allow_l[k]) & (t <= L[k] - allow_l[k]), hamp[k], hamp_end[k])
        ux, uy = DX[k] / L[k], DY[k] / L[k]
        low = mid - need
        for fr, depth in across:
            low = np.minimum(low, chord - Su(cx - fr * need * uy, cy + fr * need * ux) - depth * need)
        touch = (mid < CLEAR_MIN) & (t > CR[i[k]]) & (t < L[k] - CR[j[k]])
        return mid, low, touch

    def every_m(k, t0, t1):
        """Lines k sampled every 1 m on [t0, t1] (both ends), in chunks: (kc, kk, t, first, nc)."""
        n = np.floor(t1 - t0).astype(int) + 2
        ends, c0 = np.cumsum(n), 0
        while c0 < len(k):
            c1 = max(c0 + 1, int(np.searchsorted(ends, ends[c0] - n[c0] + FINE_CHUNK, side="right")))
            kc, nc, a, b = k[c0:c1], n[c0:c1], t0[c0:c1], t1[c0:c1]
            first = np.cumsum(nc) - nc
            t = np.minimum(np.repeat(a, nc) + (np.arange(nc.sum()) - np.repeat(first, nc)), np.repeat(b, nc))
            yield kc, np.repeat(kc, nc), t, first, nc
            c0 = c1

    bad = ~np.isfinite(hamp) | ~np.isfinite(hamp_end)  # the rig has no solution: no line
    clear = np.full(len(i), np.inf)  # min clearance outside the own crowns
    margin = np.full(len(i), np.inf)  # the least room left in the cylinder where the fall test passes
    sa, sb = np.zeros(len(i)), np.zeros(len(i))  # the fail zones at each end
    h_q = np.zeros(len(i))  # the H_PCT quantile of the height over the surface on the whole line
    std = isa is not None and isa.get("max_drop_m") is None  # the ISA's own test: reported, not a filter
    sa2, sb2 = np.zeros(len(i)), np.zeros(len(i))  # its fail zones
    # Coarse: COARSE_N stations on the middle, which no fail zone may reach; any fail rejects the line.
    k = np.nonzero(~bad)[0]
    fr = fail_allow(fail_m, L[k])[:, None] / L[k, None]  # the share the ends may take, together: one alone at most this
    t = L[k, None] * (fr + (1 - 2 * fr) * np.linspace(0, 1, COARSE_N)[None, :])
    _, low, touch = room(np.repeat(k[:, None], COARSE_N, axis=1), t)
    ok = (low.min(axis=1) >= 0) & ~touch.any(axis=1)
    bad[k[~ok]] = True
    k = k[ok]
    stats["pairs_coarse"] = int((~bad).sum())
    # Fine: every 1 m on [0, L], in chunks of lines: the fail zones, the touches, the mean height.
    for kc, kk, t, first, nc in every_m(k, np.zeros(len(k)), L[k]):
        mid, low, touch = room(kk, t)
        fail, half = low < 0, L[kk] / 2
        sa[kc] = np.maximum.reduceat(np.where(fail & (t < half), np.minimum(t + 1, half), 0), first)
        sb[kc] = np.maximum.reduceat(np.where(fail & (t >= half), L[kk] - np.maximum(t - 1, half), 0), first)
        bad[kc] |= np.logical_or.reduceat(touch, first)
        inside = (t > CR[i[kk]]) & (t < L[kk] - CR[j[kk]])
        clear[kc] = np.minimum.reduceat(np.where(inside, mid, np.inf), first)
        margin[kc] = np.minimum.reduceat(np.where(fail, np.inf, low), first)
        o = np.lexsort((mid, np.repeat(np.arange(len(nc)), nc)))  # each line's samples sorted, in place
        h_q[kc] = mid[o][first + np.round(H_PCT * (nc - 1)).astype(np.int64)]  # nearest rank
        if std:
            f = t / L[kk]
            fail2 = ~(mid >= 2 * (ISA_LEASH_M + hamp[kk] / SAG_K))  # no data: fails
            sa2[kc] = np.maximum.reduceat(np.where(fail2 & (t < half), np.minimum(t + 1, half), 0), first)
            sb2[kc] = np.maximum.reduceat(np.where(fail2 & (t >= half), L[kk] - np.maximum(t - 1, half), 0), first)
    bad |= sa + sb > fail_allow(fail_m, L)  # shared
    stats["pairs"] = int((~bad).sum())
    std_ok = sa2 + sb2 <= fail_allow(fail_m, L)
    best = {}  # per pair the combo with the most clearance (outside the crowns) among those that pass
    for a, b_, l, g, c, m, x0, x1, h, o, ha, hb, x in zip(i, j, L, angle, clear, margin, sa, sb, h_q, std_ok, HA, HB, bad):
        if not x and ((a, b_) not in best or c > best[a, b_][4]):
            best[a, b_] = (int(a), int(b_), float(l), float(g), float(c), float(m), float(x0), float(x1), float(h), bool(o) if std else None,
                           float(ha), float(hb))
    return list(best.values())


# ---------------------------------------------------------------------------
# Tiles: the march per 500 m UTM tile, cached; the fall rules applied live
# ---------------------------------------------------------------------------

TILE_M = 500                 # aligned with the PAT 0.5 m sheets
TILE_CACHE = 48              # prepared tiles kept in memory (~5-15 MB each)
EVAL_CACHE = 96              # evaluated (tile, fall rules) results
PROCS = max(2, min(6, (os.cpu_count() or 4) - 2))  # worker processes preparing tiles
COMPUTE_SLOTS = threading.Semaphore(PROCS + 2)     # tiles in work at once: the extra ones fetch data meanwhile
BLOCK_TILES = 4              # OSM and landuse are fetched once per block of 4 x 4 tiles (2 km)
BLOCK_PAD = 60               # m around a block for landuse: covers a tile's padding (MARCH_PAD)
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
        extra = above_ground(osm.fetch_bbox(south, west, north, east, EXTRA_KEYS)["elements"])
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
    for obj in (Grid, _sep, slope_deg, ground, dsm_surface, landuse_labels,
                _num, roles, osm_features, _to_utm, legacy_blockers, _blocker_rasters, _lines, _resample,
                Core, prepare, near_path, _landuse_block, _make_block, _prepare_tile, _prepare_cpu, _ground_at_utm,
                geometry, overpass, _cl, _in, _lu, _fm):
        h.update(inspect.getsource(obj).encode())
    h.update(repr((N_DIRS, sorted(EXTRA_KEYS), STRIDE, RIG_BASE, RIG_CHM, MARCH_M, tuple(BINS), X_END_MIN, STEEP_DEG, CANOPY_M, sorted(_NO_STANDING),
                   sorted(ROCK_TAGS), sorted(_MOTOR), sorted(_RAIL), CLEAR_MIN, REACH_M,
                   TILE_M, BLOCK_TILES, BLOCK_PAD, ACCESS_M, CROWN_R, WIRE_HALF_M, dem.PAT05_DSM_URL, dem.dsm_version())).encode())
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


def tile_key(tx, ty, clearance, surface, reach=REACH_DEFAULT):
    """A prepared tile's key: what shapes it (W, corridor, surface, reach)."""
    return tx, ty, round(clearance, 2), surface, round(reach[0]), round(reach[1])


def _tile_path(key):
    tx, ty, c, surface, rm, rdz = key
    return tiles_dir() / f"{tx}_{ty}_c{c:g}_{surface}_r{rm}_{rdz}.pkl.gz"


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
    tx, ty, clearance, surface, *reach = key
    with COMPUTE_SLOTS:
        pad = MARCH_PAD  # the march reads MARCH_M around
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
            return _procs().submit(_prepare_cpu, grid, inner, feats, lu, legacy, clearance, surface,
                                   tuple(reach), path).result()
        except BrokenProcessPool:  # a worker died (out of memory?): a new pool for the next tile
            _reset_procs()
            raise


def _prepare_cpu(grid, inner, feats, lu, legacy, clearance, surface, reach, path):
    """In a worker process (the march is numpy and Python: threads share the
    GIL, 4 threads gave 1.8x): DEM, march, disk file. The DEM files are already
    on disk (the parent fetched them)."""
    z, lidar = ground(grid)
    k_ = prepare(grid, inner, z, lidar, feats, lu, legacy, clearance, ground_at=_ground_at_utm,
                 S=dsm_surface(grid, z, fill=False) if surface == "dsm" else None, reach=reach)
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


def get_tile(tx, ty, clearance=1.0, compute=True, surface="dsm", reach=REACH_DEFAULT):
    """The prepared tile (memory, else disk, else prepared now); None if it is not
    in memory and compute is False. A tile being prepared is waited for. A DSM
    tile whose DSM sheets are not all on disk yet: the DTM tile now, and the
    sheets go to the background DSM worker (dsm_pending tells the UI)."""
    return tile(tx, ty, clearance, compute, surface, reach)[1]


def tile(tx, ty, clearance=1.0, compute=True, surface="dsm", reach=REACH_DEFAULT):
    """(key, core): get_tile and the key it read (the DTM key for a DSM tile
    served as DTM). The eval caches use the key: id(core) is reused once a core
    leaves _tiles, and would give another tile's anchors and heat."""
    key = tile_key(tx, ty, clearance, surface, reach)
    cached = key in _tiles or _tile_path(key).exists()
    if not compute and cached:
        compute = True  # on disk: loading is cheap
    if compute and not cached and not areas.covers_box(tx * TILE_M, ty * TILE_M, (tx + 1) * TILE_M, (ty + 1) * TILE_M):
        return key, None  # outside the chosen areas: cached tiles only, nothing prepared or downloaded
    if compute and surface == "dsm" and not cached and not _dsm_ready(tx, ty, MARCH_PAD):
        _dsm_later(key)
        return tile(tx, ty, clearance, True, "dtm", reach)
    return key, _cached(_tiles, TILE_CACHE, key, lambda: _prepare_tile(key), compute)


def _tile_wsen(tx, ty, pad=0):
    return transform_bounds(UTM, "EPSG:4326", tx * TILE_M - pad, ty * TILE_M - pad,
                            (tx + 1) * TILE_M + pad, (ty + 1) * TILE_M + pad)


def _dsm_ready(tx, ty, pad=0):
    """Every PAT DSM sheet that a tile (+ pad) reads is on disk, or known to be absent."""
    return all(dem.sheet_state(k, "dsm") for k in dem.utm32_keys(_tile_wsen(tx, ty, pad), 500, dem.PAT_EXTENT))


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
        tx, ty, c, _, rm, rdz = key
        try:
            dem.pat05_dsm_prefetch([_tile_wsen(tx, ty, MARCH_PAD)])
            if _dsm_ready(tx, ty, MARCH_PAD):
                get_tile(tx, ty, c, surface="dsm", reach=(rm, rdz))
        except Exception as exc:
            print(f"anchor DSM: tile {tx},{ty} failed ({exc})", flush=True)
        finally:
            with _dsm_cv:
                _dsm_pending.discard(key)


def dsm_pending(keys, clearance, reach=REACH_DEFAULT):
    """How many of the (tx, ty) keys are shown as DTM while their DSM downloads."""
    return sum(tile_key(tx, ty, clearance, "dsm", reach) in _dsm_pending for tx, ty in keys)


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


def area_poly(area):
    """The searched area as a valid WGS84 polygon: from a (west, south, east, north)
    box or a shapely geometry (the UI's pin + radius or freehand ring); None for none."""
    if area is None:
        return None
    return shapely.make_valid(area if hasattr(area, "geom_type") else shapely.box(*area))


def _poly_to(poly, crs):
    """A WGS84 polygon in another CRS (its rings' vertices transformed)."""
    return shapely.transform(poly, lambda xy: np.column_stack(transform("EPSG:4326", crs, xy[:, 0], xy[:, 1])))


def in_area(keys, area):
    """The (tx, ty) keys whose tile touches a WGS84 area (area_poly); all of them for no area."""
    if area is None:
        return keys
    g = _poly_to(area_poly(area), UTM)
    boxes = shapely.box(*(np.array([[k[0] * TILE_M, k[1] * TILE_M, (k[0] + 1) * TILE_M, (k[1] + 1) * TILE_M]
                                    for k in keys]).reshape(-1, 4).T))
    return [k for k, hit in zip(keys, shapely.intersects(boxes, g)) if hit]


def warm(south, west, north, east, clearance=1.0, surface="dsm", area=None, reach=REACH_DEFAULT):
    """Queue the uncached tiles around a WGS84 view (in the area, if given) for the
    background worker (replacing the previous queue). Returns how many were queued."""
    vx0, vy0, vx1, vy1 = transform_bounds("EPSG:4326", UTM, west, south, east, north)
    _centre[:] = (vx0 + vx1) / 2, (vy0 + vy1) / 2
    keys = [tile_key(tx, ty, clearance, surface, reach) for tx, ty in in_area(warm_order(vx0, vy0, vx1, vy1), area)]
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
            tx, ty, c, surface, rm, rdz = _warm_queue.pop(0)
        try:
            get_tile(tx, ty, c, surface=surface, reach=(rm, rdz))
        except Exception as exc:  # a failed tile is tried again by the next request that needs it
            print(f"anchor warm-up: tile {tx},{ty} failed ({exc})", flush=True)


def tile_result(key, k_: Core, fall: Fall, thin_r=2.0, ellipsoid=False):
    """(anchors in UTM, heat at 2 m over the tile, north up) for one prepared tile
    (key: tile()'s; ellipsoid: evaluate's)."""
    return _cached(_evals, EVAL_CACHE, (key, fall, thin_r, ellipsoid), lambda: _tile_eval(k_, fall, thin_r, ellipsoid=ellipsoid))


def tile_heat(key, k_: Core, fall: Fall):
    """Heat at 2 m over the tile, north up, without the anchors (thinning does not touch it)."""
    return _cached(_evals, EVAL_CACHE, ("heat", key, fall), lambda: _tile_eval(k_, fall, 0, heat_only=True)[1])


def _tile_eval(k_, fall, thin_r, heat_only=False, ellipsoid=False):
    found, heat = evaluate(k_, fall, thin_r=thin_r, heat_only=heat_only, ellipsoid=ellipsoid)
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


HEAT_SIGMA_M = 3.0  # m on the ground: the Gaussian that smooths the 2 m heat cells (at least 1 px)
HEAT_PAD = 16       # px around a map tile: the blur sees across its edges (>= 3 sigma up to z17)


def _gauss(a, sigma):
    """Separable Gaussian blur of a 2D array, zero outside it, radius 3 sigma."""
    r = max(1, math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    a = sliding_window_view(np.pad(a, ((0, 0), (r, r))), 2 * r + 1, axis=1) @ k
    return sliding_window_view(np.pad(a, ((r, r), (0, 0))), 2 * r + 1, axis=0) @ k


def heat_tile(z, x, y, fall: Fall, clearance, reach=REACH_DEFAULT, surface="dsm", area=None):
    """PNG of the heat for map tile z/x/y (EPSG:3857, 256 px), or None if empty.
    With an area (area_poly: a WGS84 box or polygon) only the tiles in it, cut to it.
    Smooth, not cells: a normalised Gaussian (HEAT_SIGMA_M) of the heat over the
    pixels that have one keeps the values (a lone passing cell stays green); the
    share of such pixels nearby fades the edges out (alpha)."""
    w0, s0, e0, n0 = bounds = dem.tile_bounds(z, x, y)
    px = (e0 - w0) / 256
    P, N = HEAT_PAD, 256 + 2 * HEAT_PAD
    padded = (w0 - P * px, s0 - P * px, e0 + P * px, n0 + P * px)
    own = set(in_area(tiles_for(*transform_bounds("EPSG:3857", UTM, *bounds)), area))
    keys = in_area(tiles_for(*transform_bounds("EPSG:3857", UTM, *padded)), area)
    if not own:
        return None
    compute = z >= HEAT_COMPUTE_Z and len(own) <= HEAT_MAX_COMPUTE  # the border: cached tiles only
    dst = np.zeros((N, N), np.float32)
    with ThreadPoolExecutor(PROCS) as pool:  # COMPUTE_SLOTS still caps the preparations overall
        cores = list(pool.map(lambda t: tile(*t, clearance, compute and t in own, surface, reach), keys))
    for (tx, ty), (key, k_) in zip(keys, cores):
        if k_ is None:
            continue
        h = tile_heat(key, k_, fall).astype(np.float32)
        tmp = np.zeros_like(dst)
        reproject(source=h, destination=tmp, src_transform=from_origin(tx * TILE_M, (ty + 1) * TILE_M, 2, 2),
                  src_crs=UTM, dst_transform=from_bounds(*padded, N, N), dst_crs="EPSG:3857",
                  resampling=Resampling.max, src_nodata=None, dst_nodata=None)
        np.maximum(dst, tmp, out=dst)
    inside = 1.0
    if area is not None:  # cut to the area, pixel centres inside it (before the blur: nothing bleeds in)
        inside = features.geometry_mask([_poly_to(area_poly(area), "EPSG:3857")], (N, N),
                                        from_bounds(*padded, N, N), invert=True)
        dst *= inside
    if not dst[P:-P, P:-P].any():
        return None
    ub = transform_bounds("EPSG:3857", UTM, *bounds)
    sigma = max(1.0, HEAT_SIGMA_M / ((ub[2] - ub[0]) / 256))  # px
    has = (dst > 0).astype(np.float32)
    cover = _gauss(has, sigma)
    val = np.where(cover > 1e-3, _gauss(dst, sigma) / np.maximum(cover, 1e-3), 0) * inside
    rgba = colorize(val[P:-P, P:-P])
    rgba[..., 3] = (rgba[..., 3] * np.clip(2 * cover[P:-P, P:-P], 0, 1)).astype(np.uint8)
    return png(rgba)


def png(rgba):
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def view(south, west, north, east, clearance=1.0,
         lengths=(15.0, 50.0), angles=(0.0, 90.0), lines=True, reach=REACH_DEFAULT, surface="dsm", area=None, isa=None):
    """Anchors and lines for a map view: the anchors of the tiles the view touches
    (prepared now if missing), and the lines among those of the view plus a margin
    of the longest length (at most 300 m), with an end inside the view. Tiles only
    in the margin are used if cached, never prepared: a long length range would
    otherwise prepare a wide ring of tiles around every view. A wide view (zoom
    15) prepares only the VIEW_MAX_COMPUTE missing tiles nearest its centre; the
    rest come from the warm-up and the heat tiles, and show on the next move.
    Returns GeoJSON FeatureCollections of the anchors in the view (every rule
    passes; thin_ellipsoid: THIN_H x THIN_H x THIN_V m each) and of the lines, and how many of the tiles show
    the DTM while their DSM downloads. With an area (area_poly: a WGS84
    box or polygon) only its tiles are read and only its anchors used. The lines
    The lines: one shown per pair of anchor clusters (`cluster_lines`, chained on the lines from CHAIN_MIN_M up), with a hull round each cluster. isa: the leash and the rig for
    find_pairs' fall test (None: no test); the anchors use fall_rules(isa, lengths)."""
    vx0, vy0, vx1, vy1 = transform_bounds("EPSG:4326", UTM, west, south, east, north)
    _centre[:] = (vx0 + vx1) / 2, (vy0 + vy1) / 2
    m = min(lengths[1], 300.0) if lines else 0.0
    keys = in_area(tiles_for(vx0 - m, vy0 - m, vx1 + m, vy1 + m), area)
    in_view = set(in_area(warm_order(vx0, vy0, vx1, vy1, margin=0), area)[:VIEW_MAX_COMPUTE])
    with ThreadPoolExecutor(PROCS) as pool:
        cores = list(pool.map(lambda t: tile(*t, clearance, t in in_view, surface, reach), keys))
    fall = fall_rules(isa, lengths)
    found = [a for key, k_ in cores if k_ is not None for a in tile_result(key, k_, fall, 0.0, ellipsoid=True)[0]
             if vx0 - m <= a["x"] <= vx1 + m and vy0 - m <= a["y"] <= vy1 + m]
    if area is not None and found:
        lons, lats = transform(UTM, "EPSG:4326", [a["x"] for a in found], [a["y"] for a in found])
        found = [a for a, inside in zip(found, shapely.contains_xy(area_poly(area), lons, lats)) if inside]
    inside = lambda a: vx0 <= a["x"] <= vx1 and vy0 <= a["y"] <= vy1
    dots = [a for a in found if inside(a)]  # the shown points
    pairs, hulls, lab = [], [], None
    n_alike = {}
    if lines and len(found) > 1:  # the line step reads the same surface, cached per tile
        tx0, tx1 = min(t[0] for t in keys), max(t[0] for t in keys)
        ty0, ty1 = min(t[1] for t in keys), max(t[1] for t in keys)
        grid = Grid(tx0 * TILE_M, (ty1 + 1) * TILE_M, (tx1 - tx0 + 1) * TILE_M, (ty1 - ty0 + 1) * TILE_M)
        S = np.empty(grid.shape, np.float32)
        with ThreadPoolExecutor(PROCS) as pool:
            parts = pool.map(lambda tk: _tile_surface(*tk[0], surface, tk[1][1] is not None), zip(keys, cores))
            for (tx, ty), part in zip(keys, parts):
                r, c = (ty1 - ty) * TILE_M, (tx - tx0) * TILE_M
                S[r:r + TILE_M, c:c + TILE_M] = part
        # The clusters chain on the lines from CHAIN_MIN_M up: a lower min length then only adds lines, it does
        # not grow the chains (more anchors would merge clusters, and their lines would hide each other).
        chain = find_pairs(grid, S, found, (min(lengths[0], CHAIN_MIN_M), lengths[1]), angles, isa=isa)
        groups, _inner, lab, ckey = cluster_lines(found, [p for p in chain if p[2] >= lengths[0]], chain)
        groups = [g for g in groups if inside(found[g[0][0]]) or inside(found[g[0][1]])]  # the shown line decides
        # One line per pair of clusters (and per cluster: its inner lines), with the number of lines between
        # them; the others are not sent: a click on a line highlights its two hulls, nothing more.
        pairs = [g[0] for g in groups]
        n_alike = {id(g[0]): len(g[1]) for g in groups}
    shown = sorted({i for p in pairs for i in p[:2]})
    lons, lats = transform(UTM, "EPSG:4326", [found[i]["x"] for i in shown], [found[i]["y"] for i in shown])
    ll = {i: [round(lo, 7), round(la, 7)] for i, lo, la in zip(shown, lons, lats)}
    lns = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [ll[a], ll[b]]},
            "properties": {"length_m": round(l, 1), "angle_deg": round(g, 1),
                           "min_clearance_m": round(c, 1) if math.isfinite(c) else None,
                           "score": round((found[a]["score"] + found[b]["score"]) / 2, 3),
                           "type_a": found[a]["anchor_type"], "type_b": found[b]["anchor_type"],
                           "h_a": round(ha, 2), "h_b": round(hb, 2), "z_a": found[a]["z"], "z_b": found[b]["z"],
                           "warnings": sorted(set(found[a]["warnings"]) | set(found[b]["warnings"])),
                           "s_a_m": round(sa, 1), "s_b_m": round(sb, 1),  # the fail zones at each end
                           "isa_std_ok": std,  # the ISA's own 2 (1.5 m + S): False shows "Not ISA"
                           "n_lines": n_alike[id(p)], "ca": ckey[lab[a]], "cb": ckey[lab[b]]}}
           for p in pairs for (a, b, l, g, c, _m, sa, sb, _h, std, ha, hb) in [p]]
    dlon, dlat = transform(UTM, "EPSG:4326", [a["x"] for a in dots], [a["y"] for a in dots])
    pfs = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lo, 7), round(la, 7)]},
            "properties": {k: v for k, v in a.items() if k not in ("x", "y", "t_dirs")}}
           for a, lo, la in zip(dots, dlon, dlat)]
    for c in sorted({int(lab[i]) for p in pairs for i in p[:2]}):  # a hull round each cluster at the end of a line
        m = np.nonzero(lab == c)[0]
        if len(m) < 2:  # one anchor: no hull
            continue
        h = cluster_outline(np.array([[found[i]["x"], found[i]["y"], found[i]["z"] + found[i]["h_a"]] for i in m], float))
        h = shapely.transform(h, lambda xy: np.stack(transform(UTM, "EPSG:4326", xy[:, 0].tolist(), xy[:, 1].tolist()), 1))
        hulls.append({"type": "Feature", "geometry": shapely.geometry.mapping(shapely.set_precision(h, 1e-7)),
                      "properties": {"n": len(m), "id": ckey[c]}})
    fc = lambda f: {"type": "FeatureCollection", "features": f}
    pending = dsm_pending(keys, clearance, reach) if surface == "dsm" else 0
    return fc(pfs), fc(sorted(lns, key=lambda f: -f["properties"]["score"])), fc(hulls), pending
