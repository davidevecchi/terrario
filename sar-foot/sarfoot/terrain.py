"""The foot-search terrain: SAREnv's prior on its grid, plus what a walker feels.

Row 0 is the south edge, as in SAREnv (heatmap row i is at miny + i * cell).
"""
import logging
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from mapengine import walk, ways
from scipy import ndimage, sparse

log = logging.getLogger("sarfoot")

DATASETS = Path(__file__).resolve().parents[2] / "SAREnv" / "sarenv_dataset"

GRID_M = 10.0  # m: the one grid that every terrain is built on; coarsen() makes the coarser ones
# The planners' grid, in cells of GRID_M: 20 m. At 30 m the sight disks (SIGHT) are wrong: 1 cell for R = 29 m, 5 for 30 m
PLAN_F = 2


@dataclass
class Terrain:
    prob: np.ndarray       # (H, W) prior probability of area (POA) per cell
    elev: np.ndarray       # (H, W) m above sea level; zeros where there is no DEM
    passable: np.ndarray   # (H, W) bool: False on water, on cliffs and where the DEM is missing
    trail: np.ndarray      # (H, W) uint8 trail grade (1 easy .. 6 hard), 0 = no trail
    cell: float            # m
    start: tuple           # IPP (row, col)
    bounds: tuple = (0.0, 0.0, 0.0, 0.0)  # projected (minx, miny, maxx, maxy)
    crs: str | None = None
    cover: np.ndarray | None = None  # (H, W) uint8 cover class (mapengine.walk.COVER); None: the default factor
    levels: list | None = None       # bridges and tunnels (mapengine.walk): cells are flat ids on this grid
    category: np.ndarray | None = None  # (H, W) uint8 Koester find-location category (sarfoot.prior.CATEGORIES)
    rank: np.ndarray | None = None  # (H, W) elevation rank in the 2 km circle (mapengine.sar.terrain_ranks); None: from elev
    # the prior's inputs: env, climate (Koester's tables), radius_km, ipp_xy
    koester: dict = field(default_factory=lambda: {"env": "mountainous", "climate": "temperate", "radius_km": np.inf})
    points: list = field(default_factory=list)  # [(flat cell, kind)]: OSM places to check (POINTS): P tasks
    cuts: np.ndarray | None = None  # (H, W) bool: streams and power lines (CUTS), extra cut lines of the zones
    cliff: np.ndarray | None = None  # (H, W) bool: the cliffs in ~passable, open to a climber (mapengine.walk.passable)
    apart: np.ndarray | None = None  # (n, 2) steps (from, to; flat cells) that the finer grid does not have (coarsen): no edge
    row: float = 0.0  # the rest of the world (ROW): the chance that the person is outside prob's area (Koester p. 313)

    def layers(self):
        """The engine's walk layers (mapengine.walk)."""
        opt = {"cover": self.cover, "cliff": self.cliff, "levels": self.levels or None}
        return {"elev": self.elev, "passable": self.passable, "trail": self.trail, **{k: v for k, v in opt.items() if v is not None}}

    def graph(self, profile="hiker"):
        """Walking time (s) between neighbours, a sparse directed matrix (the engine's walk model)."""
        G = walk.graph(self.layers(), self.cell, profile)
        if self.apart is None or not len(self.apart):
            return G
        G, n = G.tocoo(), self.prob.size
        a, b = G.row.astype(np.int64), G.col.astype(np.int64)
        keep = (a >= n) | (b >= n) | ~np.isin(a * n + b, self.apart @ [n, 1])
        return sparse.csr_matrix((G.data[keep], (a[keep], b[keep])), shape=G.shape)

    def level_nodes(self):
        """(ground cell, level) of the graph's extra nodes (after the H * W ground cells)."""
        return walk.level_nodes({"levels": self.levels or []})

    def speed_in(self, G, keep=True):
        """(H, W) the fastest step into each cell (m/s) on graph G, of its edges in keep (a bool each; 0: none)."""
        H, W = self.prob.shape
        cell = np.concatenate([np.arange(H * W), self.level_nodes()[0]])
        G, v = G.tocoo(), np.zeros(H * W)
        (r, c), (y, x) = np.divmod(cell[G.row], W), np.divmod(cell[G.col], W)
        np.maximum.at(v, cell[G.col], np.hypot(r - y, c - x) * self.cell / G.data * keep)
        return v.reshape(H, W)

    def distance_km(self):
        """(H, W) straight distance (km) from each cell centre to the IPP (koester["ipp_xy"], else the start cell)."""
        H, W = self.prob.shape
        r, c = np.mgrid[0:H, 0:W]
        x0, y0 = self.bounds[:2]
        ix, iy = self.koester.get("ipp_xy") or (x0 + (self.start[1] + .5) * self.cell, y0 + (self.start[0] + .5) * self.cell)
        return np.hypot(x0 + (c + .5) * self.cell - ix, y0 + (r + .5) * self.cell - iy) / 1000

    def to_wgs84(self, rows, cols):
        """Cell centres to (lon, lat) arrays."""
        from pyproj import Transformer
        minx, miny, maxx, maxy = self.bounds
        H, W = self.prob.shape
        x = minx + (np.asarray(cols) + 0.5) * (maxx - minx) / W
        y = miny + (np.asarray(rows) + 0.5) * (maxy - miny) / H
        return Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True).transform(x, y)


# the circles: Koester's 25/50/75 % distances. No "xlarge" (95 %): our SAREnv datasets end at "large", by choice
SIZES = ("small", "medium", "large")

# SAREnv feature type -> engine cover class; painted in this order, the last one wins (linear features: none)
SAR_COVER = {"field": "meadow", "woodland": "wood", "brush": "scrub", "scrub": "scrub", "rock": "rock",
             "structure": "built", "water": "water"}


def from_sarenv(dataset_dir, size="medium", victim=None, f=PLAN_F):
    """A SAREnv dataset (features.geojson + heatmap.npy) as a Terrain, the rest as from_point. victim: a Koester category:
    its Koester prior (sarfoot.prior) is prob, in the dataset's circle; None: SAREnv's heatmap (the baseline), each 30 m bin split evenly into 3 x 3 cells
    of GRID_M. f: the terrain is built on GRID_M, then coarsen(f)."""
    import geopandas as gpd
    import shapely
    from sarenv import DatasetLoader
    from sarenv.utils.lost_person_behavior import get_environment_radius_by_size

    loader = DatasetLoader(str(dataset_dir))
    item = loader.load_environment(size)
    H0, W0 = item.heatmap.shape
    # SAREnv's bins are its master box over the master shape (generation.py: linspace, e.g. 11600 m / 386 = 30.052 m),
    # not the loader's 30 m; the clip is the master's bins from the one that the loader finds with 30 m. Checked: then
    # SAREnv's heatmap over its log-normal pdf is constant on one category, at the IPP too (with 30 m: up to 11 % off)
    mpb = loader._meter_per_bin
    (mx, my, mx1, my1), (mh, mw) = loader._bounds, loader._master_probability_map.shape
    bw, bh = (mx1 - mx) / mw, (my1 - my) / mh
    i, j = int((item.bounds[0] - mx) / mpb), int((item.bounds[1] - my) / mpb)
    bounds = (mx + i * bw, my + j * bh, mx + (i + W0) * bw, my + (j + H0) * bh)
    k = max(1, round(mpb / GRID_M))
    prob = np.kron(item.heatmap.astype(float), np.ones((k, k))) / k ** 2
    ipp = gpd.GeoSeries([shapely.Point(item.center_point)], crs=4326).to_crs(item.features.crs).iloc[0]
    radius = get_environment_radius_by_size(item.environment_type, item.environment_climate, size)
    t = _build(prob, bounds, str(item.features.crs), (ipp.x, ipp.y), radius, item.environment_type,
               item.environment_climate, item.features)
    from . import prior
    if victim:
        t.prob, parts = prior.model(t, victim)
        t.row = parts["row"]
    else:
        # the heatmap sums to its share of the dataset's largest circle: upstream's end at 95 %, ours at 75 % (SAREnv/README.md)
        outer = prior.cdf(mw * bw / 2000, "hiker", item.environment_type, item.environment_climate)
        t.row = 1 - float(prob.sum() * outer)
    return coarsen(t, f)


def from_point(lon, lat, size="medium", env="mountainous", climate="temperate", victim="hiker", f=PLAN_F):
    """A Terrain around an IPP (lon, lat) without a SAREnv dataset: a UTM grid over Koester's circle for `size` (the
    victim category's 25/50/75/95 % distance), the engine's DEM, OSM and WorldCover, and the Koester prior
    (sarfoot.prior) for the victim category as its prob. f: built on GRID_M, then coarsen(f)."""
    import geopandas as gpd
    import shapely
    from pyproj import Transformer

    from . import prior

    crs = gpd.GeoSeries([shapely.Point(lon, lat)], crs=4326).estimate_utm_crs().to_string()
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    radius = prior.quantiles(victim, env, climate)[SIZES.index(size)]
    n = int(np.ceil(2 * radius * 1000 / GRID_M))
    x0, y0 = x - n * GRID_M / 2, y - n * GRID_M / 2
    t = _build(np.zeros((n, n)), (x0, y0, x0 + n * GRID_M, y0 + n * GRID_M), crs, (x, y), radius, env, climate)
    t.prob, parts = prior.model(t, victim)
    t.row = parts["row"]
    return coarsen(t, f)


# Search features from OSM, as CNSAS and the TAS cell cut an area (CNSAS 2010 guidelines; VVF TAS procedure 2021).
# P: places a team checks. CNSAS: "malga, casera, ricovero, etc." (shelter: where a person can take cover); TAS: wells; CNSAS: underground zones; Koester's hasty
# search: attractions (viewpoints, peaks). A plain building=yes is no point: most are houses in a village (Val Gardena: 668), and a
# check of the isolated ones did not raise the find.
POINTS = {  # kind: {OSM key: values}, the first kind that fits
    "hut": {"tourism": "alpine_hut wilderness_hut chalet", "place": "farm isolated_dwelling", "amenity": "shelter",
            "building": "hut cabin bungalow farm"},
    "shelter": {"building": "ruins barn shed stable cowshed livestock farm_auxiliary outbuilding boathouse bunker "
                            "chapel church",
                "historic": "ruins castle fort church", "military": "bunker", "man_made": "watermill windmill",
                "amenity": "place_of_worship hunting_stand", "leisure": "bird_hide"},
    "well": {"man_made": "water_well"},
    "cave": {"natural": "cave_entrance sinkhole", "man_made": "adit mineshaft", "historic": "mine mine_shaft mine_adit"},
    "lookout": {"tourism": "viewpoint attraction picnic_site", "natural": "peak", "waterway": "waterfall",
                "historic": "archaeological_site"},
}
HUT_NAME = re.compile(r"(?i)^(malga|malghe|casera|baita|bivacco|rifugio|capanna|ricovero|cason|maso|tabià|cortijo)\b|(alm|hütte|schwaige)$")


def point_kind(t):
    """The kind of place to check of an element with the OSM tags t, or None."""
    if t.get("shelter_type") == "public_transport":  # a bus stop
        return None
    for kind, tags in POINTS.items():
        if any(t.get(k) in v.split() for k, v in tags.items()):
            return kind
    if HUT_NAME.search(t.get("name", "")) and ("building" in t or "place" in t or t.get("amenity") == "restaurant"):
        return "hut"  # not a sign, a road or a car park with the name of a malga
    if "building" in t and any(t.get(k, "no") != "no" for k in ("ruins", "abandoned", "disused")):
        return "shelter"
    return "lookout" if t.get("man_made") == "tower" and t.get("tower:type") == "observation" else None


# The keys that the walk layers do not fetch (they have building, man_made, natural and waterway). Two sets: each has its own
# cache, so a new key does not fetch the others again
POINT_KEYS = ({"tourism", "amenity", "place"}, {"historic", "military", "leisure"})
# Z cut lines besides the trails and the ridges (CNSAS Annex C: "torrenti", "linee elettriche")
CUTS = lambda t: (t.get("waterway") in ("stream", "river", "canal", "ditch", "drain") or t.get("power") == "line") \
    and t.get("tunnel") not in ("yes", "culvert")


def _features(els, bounds, crs, shape):
    """OSM points to check ([(flat cell, kind)], row 0 south) and the cut lines (bool, row 0 south) on the grid.
    els: the walk layers' elements; the POINT_KEYS come from their own fetches (one that fails: no points from its keys)."""
    from mapengine import osm
    from pyproj import Transformer
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    from rasterio.warp import transform_bounds

    H, W = shape
    minx, miny, maxx, maxy = bounds
    geoms = ways._geoms(els, crs)
    lines = [g for _, t, g in geoms if g.geom_type == "LineString" and CUTS(t)]
    cuts = np.flipud(rasterize(lines, shape, transform=from_bounds(*bounds, W, H)).astype(bool)) if lines \
        else np.zeros(shape, bool)
    w, s, e, n = transform_bounds(crs, "EPSG:4326", *bounds)
    extra = {}  # by (type, id): an element can have keys of both sets
    for keys in POINT_KEYS:
        try:
            extra |= {(x["type"], x["id"]): x for x in osm.fetch_bbox(s, w, n, e, keys)["elements"]}
        except (OSError, RuntimeError) as err:  # Overpass can refuse: plan without these points
            log.warning("OSM points (%s): %s", ", ".join(sorted(keys)), err)
    to = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    xy, kinds = [], []
    for src in (els, list(extra.values())):
        for e_ in src:
            t = e_.get("tags") or {}
            kind = point_kind(t)
            if kind and e_["type"] == "node":
                xy.append(to(e_["lon"], e_["lat"]))
                kinds.append(kind)
        for _, t, g in ways._geoms(src, crs):  # a hut drawn as a building: its centre
            kind = point_kind(t)
            if kind:
                xy.append((g.centroid.x, g.centroid.y))
                kinds.append(kind)
    points = {}
    for (x, y), kind in zip(xy, kinds):
        r, c = int((y - miny) / (maxy - miny) * H), int((x - minx) / (maxx - minx) * W)
        if 0 <= r < H and 0 <= c < W:
            points.setdefault(r * W + c, kind)
    return sorted(points.items()), cuts


def _build(prob, bounds, crs, ipp_xy, radius_km, env, climate, sar_features=None):
    """The walk layers (mapengine.sar.ground: the engine's DEM, OSM, WorldCover) and the categories on the grid of prob
    (row 0 south). sar_features: SAREnv features, painted first into the cover (as SAREnv sees the area); their
    "water" is not passable too (the trails are OSM's)."""
    from mapengine.sar import categories, ground, terrain_ranks
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds

    H, W = prob.shape
    minx, miny, maxx, maxy = bounds
    tf = from_bounds(*bounds, W, H)
    cell = (maxx - minx) / W

    water = np.zeros((H, W), bool)  # row 0 north, as ground()
    if sar_features is not None and (g := sar_features.geometry[sar_features.feature_type == "water"]).size:
        water = rasterize(g, (H, W), transform=tf, all_touched=True).astype(bool)
    first = np.full((H, W), ways.UNSET, np.uint8)
    if sar_features is not None:
        for kind, name in SAR_COVER.items():
            g = sar_features.geometry[(sar_features.feature_type == kind) & sar_features.geom_type.str.endswith("Polygon")]
            if not g.empty:  # areas only: a line (a cliff, a road) is not a cover, it would paint 1-cell worms
                rasterize([(x, walk.COVER.index(name)) for x in g], out=first, transform=tf)
    lay, els, ids = ground(bounds, crs, (H, W), cell, first)
    north = lay["cover"]
    elev_rank, conv_rank = terrain_ranks(bounds, crs, (H, W), cell)  # each cell against its whole 2 km circle
    category = np.flipud(categories(north, els, bounds, crs, (H, W), cell, ids, conv_rank))
    trail = np.flipud(lay["trail"])
    passable = np.flipud(lay["passable"] & ~water)
    levels = [{**x, "cells": (H - 1 - x["cells"] // W) * W + x["cells"] % W} for x in lay["levels"]]  # row 0: south
    orphan = sum(trail.flat[x["cells"][e]] == 0 for x in levels for e in (0, -1))
    log.info("%d bridges and tunnels, %d of their %d portals on no trail", len(levels), orphan, 2 * len(levels))
    start = (int((ipp_xy[1] - miny) / (maxy - miny) * H), int((ipp_xy[0] - minx) / (maxx - minx) * W))
    passable[start] = True
    points, cuts = _features(els, bounds, crs, (H, W))
    log.info("OSM: %d points to check, %d cut-line cells", len(points), cuts.sum())
    return Terrain(prob, np.flipud(lay["elev"]), passable, trail, cell, start, bounds, crs, np.flipud(north), levels,
                   category, np.flipud(elev_rank), {"env": env, "climate": climate, "radius_km": radius_km, "ipp_xy": ipp_xy},
                   points, cuts, np.flipud(lay["cliff"] & ~water))


def _apart(way, f, over, trail):
    """(n, 2) the steps between two trail cells of the coarse grid, at least one of them over water, whose fine trail cells (way)
    do not touch. A knight move over water is one too: its two single steps stay."""
    (H, W), (h, w) = way.shape, trail.shape
    touch = []
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a = np.argwhere(way)
        b = a + (dr, dc)
        ok = (b < (H, W)).all(1) & (b[:, 1] >= 0)
        a, b = a[ok], b[ok]
        a, b = (x // f @ [w, 1] for x in (a[way[tuple(b.T)]], b[way[tuple(b.T)]]))
        touch += [a * h * w + b, b * h * w + a]
    out = []
    for dr, dc in walk.NEIGHBOURS:
        a = np.argwhere(trail)
        b = a + (dr, dc)
        ok = ((b >= 0) & (b < (h, w))).all(1)
        a, b = a[ok], b[ok]
        ok = trail[tuple(b.T)] & (over[tuple(a.T)] | over[tuple(b.T)])
        out.append(np.column_stack([a[ok] @ [w, 1], b[ok] @ [w, 1]]))
    out = np.concatenate(out)
    return out[~np.isin(out @ [h * w, 1], np.concatenate(touch))]


def coarsen(t, f):
    """The terrain on cells f times larger (f x f cells to 1; the grid grows at its north and east edges to a multiple of
    f). prob: the sum. elev, rank: the mean. cover, category: the most frequent one. Thin things stay, as in a direct
    build, where a cell that a line touches is on it: trail (the easiest grade), water, cliffs and the cut lines need one
    cell only; water and cliffs block the cell, but a trail opens it: a shore path, or a bridge under 3 cells, which joins the
    ground as a trail. On water (cover) walk.graph has the steps along the trail only, and `apart` takes out those between two trails
    that do not touch on the fine grid: the paths on the two banks of a river."""
    if f == 1:
        return t
    H, W = t.prob.shape
    h, w = -(-H // f), -(-W // f)

    def blocks(a, **pad):
        a = np.pad(a, ((0, h * f - H), (0, w * f - W)), **pad)
        return a.reshape(h, f, w, f).swapaxes(1, 2).reshape(h, w, f * f)

    def mode(a):
        b = blocks(a, mode="edge")
        v = np.unique(a)
        return v[np.argmax([(b == x).sum(-1) for x in v], 0)]

    def down(cells):
        return np.asarray(cells) // W // f * w + np.asarray(cells) % W // f

    fine, open_, levels = t.trail.copy(), t.passable.copy(), []
    for x in t.levels or []:
        c = down(x["cells"])
        c = c[np.r_[True, c[1:] != c[:-1]]]
        if len(c) >= 3:
            levels.append({**x, "cells": c})
        else:  # as in mapengine.ways.levels: too short for a level, a way on the ground
            on = fine.flat[x["cells"]]
            fine.flat[x["cells"]] = np.where(on > 0, np.minimum(on, x["grade"]), x["grade"])
            open_.flat[x["cells"]] = True
    b = blocks(fine)
    trail = np.where(b > 0, b, 255).min(-1)
    trail[trail == 255] = 0

    cliff = np.zeros_like(t.passable) if t.cliff is None else t.cliff
    way = blocks(open_ & (fine > 0)).any(-1)
    wet = blocks(~t.passable & ~cliff, constant_values=True).any(-1)  # water, no DEM, past the edge
    shut = wet & ~way
    cliff = blocks(cliff).any(-1) & (trail == 0) & ~shut
    start = t.start[0] // f, t.start[1] // f
    passable = ~shut & ~cliff
    passable[start] = True

    cover = None if t.cover is None else mode(t.cover)
    if cover is not None:
        water = walk.COVER.index("water")
        cover[(blocks(t.cover, mode="edge") == water).any(-1) | (wet & way)] = water
    over = wet if cover is None else wet | (cover == water)
    apart = _apart(open_ & (fine > 0), f, over, trail > 0)
    points = {}
    for c, kind in t.points:
        points.setdefault(int(down(c)), kind)
    x0, y0, x1, y1 = t.bounds
    return replace(
        t, prob=blocks(t.prob).sum(-1), elev=blocks(t.elev, mode="edge").mean(-1), passable=passable, trail=trail,
        cell=t.cell * f, start=start, bounds=(x0, y0, x0 + (x1 - x0) / W * w * f, y0 + (y1 - y0) / H * h * f), cover=cover,
        levels=levels, category=None if t.category is None else mode(t.category),
        rank=None if t.rank is None else blocks(t.rank, mode="edge").mean(-1), points=sorted(points.items()),
        cuts=None if t.cuts is None else blocks(t.cuts).any(-1), cliff=None if t.cliff is None else cliff,
        apart=apart)


def synthetic(n=90, cell=30.0, seed=0):
    """An offline alpine-like scenario: hills, a lake, two trails, a log-normal ring prior (SAREnv's shape)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n]
    elev = np.full((n, n), 500.0)
    for _ in range(6):
        cy, cx, s = rng.uniform(0, n), rng.uniform(0, n), rng.uniform(n / 12, n / 5)
        elev += rng.uniform(200, 700) * np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * s * s))
    d_km = np.maximum(np.hypot(yy - n / 2, xx - n / 2) * cell / 1000, 1e-3)
    ring = np.exp(-(np.log(d_km) - np.log(0.8)) ** 2 / (2 * 0.6 ** 2)) / d_km
    patches = ndimage.gaussian_filter(rng.random((n, n)), 3)
    prob = ring * (0.2 + (patches > np.quantile(patches, 0.6)))
    prob /= prob.sum()
    trail = np.zeros((n, n), np.uint8)
    trail[n // 2, :] = 1
    trail[np.arange(n), np.arange(n)] = 1
    passable = np.hypot(yy - n * 0.75, xx - n * 0.25) > n / 12  # the lake
    passable[n // 2, n // 2] = True
    return Terrain(prob, elev, passable, trail, cell, (n // 2, n // 2), (0.0, 0.0, n * cell, n * cell), "EPSG:32632")
