"""Koester's find-location categories (Lost Person Behavior, 2008: SAREnv's 10 feature types) on a raster.

Every cell gets one category:
1. the cover class (mapengine.ways: OSM landuse/natural, then ESA WorldCover for the gaps; a caller with its own
   features, e.g. sar-foot with a SAREnv dataset, paints them first) as a category (FROM_COVER): shrubland is brush
   (Koester: scrub is the dry domain's word for it), built-up land use is road (Koester: pavement is road);
2. with the convergence rank (terrain_ranks()), convergent ground is "drainage" (Koester: "areas where water would flow during heavy rains"):
   Jacobs' (2015) drainages, the terrain convergence index (convergence()) in the top 5 % of its 2 km circle (rank());
3. the shore of lakes and rivers ("water": a person is found in or at it, and nobody walks on the water);
4. OSM features on top, each with the same 15 m buffer (BUFFER; Euclidean: the cells whose centre is within it):
   linear features (trails, railways, pipelines, power lines; not fences or walls, our choice), streams ("drainage"),
   canals and ditches ("water", as in Koester), roads and structures (buildings, man-made: Koester's buildings and
   immediate yards). A cell near several takes the nearest; a tie goes to the earlier one in that list (a trail that
   crosses a stream stays a trail). One width for all: the area of a thin category, thus its weight in the prior
   (find share / area share), does not depend on how it is drawn. Tunnels and unbuilt rails are not on the ground.

Shared by sar-foot's prior (sarfoot.prior) and the engine server's "SAREnv" overlay (tile(): /sarenv/{z}/{x}/{y}.png).
ground() makes the walk layers (DEM, OSM, cover, trails, levels, cliffs) on any grid: every function below and
sar-foot's terrain use it. terrain_ranks() reads the DEM 2 km past a grid (dem()) and gives the elevation rank
(sar-foot's relief factor) and the convergence rank (the drainages), each against its whole circle. easiest_tile() makes the easy directions per block (walk.step_fans: fans, from the slope,
the cover, the trails and impassable ground) as polygons (GeoJSON), and grain_tile() the same model as a texture
(walk.step_axis, lic), for the "Easiest step" overlay. speed_tile() and impassable_tile() make the "Walking speed"
and "Impassable" overlays, and walk_time() solves the walk from (or to) a pin for the "Walking time" overlay.
"""
import json
from functools import lru_cache
from io import BytesIO

import numpy as np
from PIL import Image
from scipy import ndimage

from . import walk, ways

# SAREnv's FEATURE_PROBABILITIES order: sar-foot indexes its find tables with it
CATEGORIES = ["linear", "field", "structure", "road", "drainage", "water", "brush", "scrub", "woodland", "rock"]
# engine cover class -> category, by Koester's definitions (Lost Person Behavior p. 85). Shrubland is brush: "scrub is
# a term used for brush and associated with dry domain areas" (one class; sarfoot.prior.shares gives it both shares).
# Built-up land use is road: "pavement is classified under roads"; structure is only "buildings, outbuildings,
# immediate yards" (the OSM buildings and their 15 m, below). No cover data ("default"): brush.
FROM_COVER = {"default": "brush", "meadow": "field", "open_wood": "woodland", "wood": "woodland", "scrub": "brush",
              "scree": "rock", "rock": "rock", "wetland": "water", "built": "road", "water": "water"}
# One colour per category, for the tiles, the page's legend (engine/js/catalog.js SARENV: the same, a test checks it)
# and sar-foot's plots. Semantic hues; the vegetation from light to dark (field, brush, scrub, woodland). Every pair
# that meets on the ground (cover and cover, a line on a cover, a shore on water) is at least OKLab dE 15 apart, and
# dE 8 under protanopia and deuteranopia (Machado 2009).
COLORS = {"field": "#ffd772", "brush": "#9ec450", "scrub": "#5a9a4c", "woodland": "#4ea585", "rock": "#9a9fa6",
          "water": "#276ed2", "drainage": "#75caf2", "structure": "#222222", "road": "#92318d", "linear": "#623512"}
# Koester: trails are linear. A track too: our choice (he does not class tracks; in the Alps most are walking routes)
TRAIL = {"path", "bridleway", "track", "steps", "via_ferrata", "footway", "cycleway"}
BUFFER = 15.0  # m: the band along every feature where a find counts as on it (the cells whose centre is within it)
# Jacobs (2015, Terrain Based Probability Models for SAR): a cell's rank among the points of its 2 km circle (the
# median IPP-find distance); his drainages: convergence index rank > 0.95, on a 5 x 5 grid of 10 m cells (CONV_M)
RANK_KM = 2.0
DRAINAGE_RANK = 0.95
CONV_M = 20.0


def rank(z, cell, radius_km=RANK_KM, samples=16):
    """Per cell, the share of the points within radius_km that are lower (ties counted half; flat ground 0.5), as
    Jacobs' "percentile basis". The points are on a grid of radius / samples steps (about 800 in the disk); past the
    raster's edge, none."""
    # past the raster's edge there are no points: terrain_ranks() gives every cell of its grid a whole circle
    z = z.astype(np.float32)
    H, W = z.shape
    r = max(int(radius_km * 1000 / cell), 1)
    step = max(r // samples, 1)
    pad = np.pad(z, r, constant_values=np.nan)
    below2, n = np.zeros((H, W), np.int32), np.zeros((H, W), np.int32)  # below2: twice the share below (a tie: 1)
    for dr in range(-r, r + 1, step):
        for dc in range(-r, r + 1, step):
            if dr * dr + dc * dc <= r * r:
                w = pad[r + dr:r + dr + H, r + dc:r + dc + W]
                below2 += w < z
                below2 += w <= z
                n += ~np.isnan(w)
    return below2 / (2 * np.maximum(n, 1))


def convergence(elev, cell):
    """Jacobs' terrain convergence index, -1 (all divergent: a summit) to 1 (all convergent: a pit): per cell, the mean
    over the cells within CONV_M of the dot product of their unit normal and the unit vector from them to the cell
    (horizontal). The normal's horizontal part points downslope, thus it is the slope's sine where the slope faces the
    cell. His smoothing was for integer DEMs; ours are float, rounded to 0.001 (flat ground and planes tie)."""
    gy, gx = np.gradient(elev.astype(np.float64), cell)
    nx, ny = -gx / np.sqrt(1 + gx ** 2 + gy ** 2), -gy / np.sqrt(1 + gx ** 2 + gy ** 2)
    r = max(round(CONV_M / cell), 1)
    H, W = elev.shape
    px, py = (np.pad(a, r, mode="edge") for a in (nx, ny))
    out, k = np.zeros((H, W)), 0
    for dr in range(-r, r + 1):
        for dc in range(-r, r + 1):
            if dr or dc:  # the neighbour at (dr, dc); the unit vector from it to the cell: -(dc, dr) / |.|
                d = np.hypot(dr, dc)
                out -= (px[r + dr:r + dr + H, r + dc:r + dc + W] * dc + py[r + dr:r + dr + H, r + dc:r + dc + W] * dr) / d
                k += 1
    return np.round(out / k, 3)  # below 0.001 (~0.06 deg of slope) is DEM noise: a plane ties, rank 0.5, no drainage


def dem(bounds, crs, shape, cell, lidar=False):
    """The engine's DEM on a grid of `shape` over `bounds` in `crs` (row 0 north; cell: ground metres; NaN where none):
    z14 for cells of 15 m or less, else z13. lidar: the Trentino LiDAR DTM where its sheets are cached, the DEM in the gaps."""
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject, transform_bounds

    from .dem import base_mosaic
    H, W = shape
    m, tf = base_mosaic(transform_bounds(crs, "EPSG:4326", *bounds), z=14 if cell <= 15 else 13)
    elev = np.full(shape, np.nan, np.float32)
    reproject(m, elev, src_transform=tf, src_crs="EPSG:3857", src_nodata=np.nan, dst_nodata=np.nan,
              dst_transform=from_bounds(*bounds, W, H), dst_crs=crs, resampling=Resampling.average)
    if lidar:
        from .dem import DTM, lidar_grid
        fine = lidar_grid(shape, from_bounds(*bounds, W, H), crs, DTM, Resampling.average)
        elev = np.where(np.isnan(fine), elev, fine)
    return elev


def terrain_ranks(bounds, crs, shape, cell, lidar=False):
    """(elevation rank, convergence rank) on the grid (row 0 north), each cell against its whole RANK_KM circle: the
    DEM is read RANK_KM past the grid, on cells of at least CONV_M / 2 (the convergence needs no finer ones), ranked
    there and cropped back (nearest cell). 0 m where there is no DEM, as ground()."""
    H, W = shape
    u = (bounds[2] - bounds[0]) / (W * cell)  # crs units per ground metre (1 in UTM; web mercator: more)
    c = max(cell, CONV_M / 2)
    m = int(np.ceil(RANK_KM * 1000 / c))  # the margin, in cells of c
    nh, nw = int(np.ceil(H * cell / c)) + 2 * m, int(np.ceil(W * cell / c)) + 2 * m
    x0, y1 = bounds[0] - m * c * u, bounds[3] + m * c * u
    z = np.nan_to_num(dem((x0, y1 - nh * c * u, x0 + nw * c * u, y1), crs, (nh, nw), c, lidar))
    rows = m + ((np.arange(H) + 0.5) * cell / c).astype(int)
    cols = m + ((np.arange(W) + 0.5) * cell / c).astype(int)
    return tuple(rank(a, c)[np.ix_(rows, cols)] for a in (z, convergence(z, c)))


def categories(cover, elements, bounds, crs, shape, cell, exclude=(), conv_rank=None):
    """uint8 raster (row 0 north) of category indices. cover: engine cover classes (row 0 north). cell: the cell
    size in ground metres (for the buffers). elements: OSM elements (mapengine.ways.fetch), or None: the cover only.
    conv_rank: the convergence rank on the same grid (terrain_ranks()), for the convergent drainages (None: OSM
    streams only)."""
    to_cat = np.array([CATEGORIES.index(FROM_COVER[c]) for c in walk.COVER], np.uint8)
    out = to_cat[cover]
    water = cover == walk.COVER.index("water")  # nobody walks there: Koester's "water" finds are on the shore
    if conv_rank is not None:
        out[(conv_rank > DRAINAGE_RANK) & ~water] = CATEGORIES.index("drainage")
    # A buffer is the cells whose centre is within it (Euclidean: as wide on a diagonal as along an axis). Its width
    # is right to one cell: at a 20 m cell a 15 m buffer of a line is the line's cell only.
    near = lambda m, metres: m.any() and ndimage.distance_transform_edt(~m) * cell <= metres
    out[near(water, max(BUFFER, cell)) & ~water] = CATEGORIES.index("water")  # at least one cell of shore
    if elements is None:
        return out
    tunnel = lambda t: t.get("tunnel") in ("yes", "culvert")
    # (category, test). One buffer for every feature (BUFFER); a cell near several takes the nearest one (its own
    # cells: distance 0), a tie the earlier one in this list: a trail that crosses a stream stays a trail.
    overlays = [
        # Koester: trails, power lines, railroads, pipeline rights of way "and other similar linear features". Not
        # fences or walls: our choice (SAREnv counts them), as a person does not walk along them.
        ("linear", lambda t: (t.get("highway") in TRAIL
                              or (t.get("railway") and t["railway"] not in ways.NOT_BUILT | {"platform", "abandoned"})
                              or t.get("man_made") == "pipeline" or t.get("power") == "line") and not tunnel(t)),
        # Koester: small and intermittent streams are "drainage"; canals and irrigation ditches are "water"
        ("drainage", lambda t: t.get("waterway") == "stream" and not tunnel(t)),
        ("water", lambda t: t.get("waterway") in ("canal", "ditch", "drain") and not tunnel(t)),
        ("road", lambda t: t.get("highway") in ways.HIGHWAY.keys() - TRAIL and not tunnel(t)),
        ("structure", lambda t: ("building" in t or (t.get("man_made") not in (None, "pipeline", "adit", "mineshaft")))
         and not tunnel(t)),
    ]
    best = np.full(out.shape, np.inf)  # the distance (m) to the nearest feature so far
    for name, test in overlays:
        m = ways.mask(elements, bounds, crs, shape, test, exclude)
        if m.any():
            d = ndimage.distance_transform_edt(~m) * cell
            out[(d <= BUFFER) & (d < best)] = CATEGORIES.index(name)
            best = np.minimum(best, d)
    return out


PALETTE = np.array([[int(COLORS[c][i:i + 2], 16) for i in (1, 3, 5)] for c in CATEGORIES], np.uint8)
TILE_PX = 512  # the page draws them at 512 px: a quarter of the requests, each one OSM extract


@lru_cache(maxsize=256)
def tile(z, x, y):
    """PNG bytes of a web-mercator tile: each pixel the colour of its category (opaque; the page sets the opacity).
    The convergent drainages rank against their whole 2 km circle (terrain_ranks(): the DEM past the tile)."""
    from .dem import tile_bounds
    bounds = tile_bounds(z, x, y)
    shape = (TILE_PX, TILE_PX)
    cell = (bounds[2] - bounds[0]) / TILE_PX * mercator_scale(bounds)
    els, cover = _osm(bounds, shape)
    buf = BytesIO()
    conv = terrain_ranks(bounds, "EPSG:3857", shape, cell)[1]
    Image.fromarray(PALETTE[categories(cover, els, bounds, "EPSG:3857", shape, cell, conv_rank=conv)]).save(
        buf, "PNG", optimize=True)
    return buf.getvalue()


def _osm(bounds, shape, crs="EPSG:3857", first=None):
    """OSM elements and the cover classes (first, then OSM, then WorldCover) on a grid (row 0 north)."""
    els = ways.fetch(bounds, crs)
    covers = [ways.osm_cover(els, bounds, crs, shape), ways.worldcover(bounds, crs, shape)]
    return els, ways.fill(*([first] if first is not None else []), *covers)


def ground(bounds, crs, shape, cell, first=None, lidar=False):
    """The walk layers (walk.graph's) on a grid of `shape` over `bounds` in `crs` (row 0 north; cell: ground metres):
    elev (the engine's DEM: z14 for cells of 15 m or less, else z13; 0 where none), passable (a DEM, no cliff but on
    a trail), cover (first: e.g. sar-foot's SAREnv areas, then OSM, then WorldCover), trail (grades) and levels
    (bridges and tunnels). lidar: the Trentino LiDAR DTM where its sheets are cached (dem.DTM), the DEM in the gaps.
    The one place that makes them: the engine's tiles and routes and sar-foot's terrain.
    Returns (layers, OSM elements, ids of the ways on levels)."""
    elev = dem(bounds, crs, shape, cell, lidar)
    els, cover = _osm(bounds, shape, crs, first)
    levels, ids = ways.levels(els, bounds, crs, shape)
    trail = ways.trail_grade(els, bounds, crs, shape, ids)
    passable = ~np.isnan(elev) & ~ways.cliffs(els, bounds, crs, shape, trail)
    return ({"elev": np.nan_to_num(elev), "passable": passable, "cover": cover, "trail": trail, "levels": levels},
            els, ids)


def mercator_scale(bounds):
    """Ground metres per web-mercator metre at the middle of bounds (web mercator is stretched by 1 / cos(lat))."""
    from .dem import R
    return np.cos(2 * np.arctan(np.exp((bounds[1] + bounds[3]) / 2 / R)) - np.pi / 2)


LINES = 32  # blocks a tile side: 16 px on a 512 px tile; at z14 in Trentino ~13 m cells, ~53 m a block
BLOCK = 4  # walk cells a block (walk.step_speeds)
MARGIN = 1  # blocks around the tile: the graph's knight moves reach 2 cells, so a block's steps see past the edge
FAN = 0.45  # a fan's full radius, in blocks
P_FULL = 3.0  # p (walk.step_fans) of a full-length fan: 3 x as likely as average
# km/h -> viridis, up to Tobler's top speed (6 km/h at -5 %): a good trail or road, or an easy downhill, is the top
# (engine/js/catalog.js easiestOverlay: the same legend, a test checks it; sar-foot's plot uses it too)
SPEED_STOPS = [(0, "#440154"), (1.5, "#3e4989"), (3, "#1f9e89"), (4.5, "#6ece58"), (6, "#fde725")]


def easiest_field(layers, cell, victim="hiker", k=BLOCK):
    """The easy directions per k x k cells (walk.step_fans on walk.step_speeds: speed only, from the slope, the cover
    and the trails, with the victim's walk profile) of a grid of layers (walk.graph's). In a block with trail steps
    only those count: a person there is on the trail. No fan where most of the block is impassable (walk.impassable).
    Returns walk.step_fans' {(i, j): [(angles, speeds, p)]} (x = column, y = row of the grid)."""
    V, S, blocked = _speeds(layers, cell, profile(victim), k)
    return {b: f for b, f in walk.step_fans(V, S).items() if not blocked[b]}


def profile(victim="hiker", limit_deg=None):
    """The victim's walk profile (walk.VICTIMS), its slope limits set to limit_deg if given (the page's setting): the
    limit off the rock, and on rock too unless the profile climbs steeper there (the climber)."""
    from dataclasses import replace
    p = walk.Profile.get(walk.VICTIMS[victim]["profile"])
    if limit_deg is None:
        return p
    lim = np.tan(np.radians(limit_deg))
    return replace(p, max_slope=lim, rock_slope=max(p.rock_slope, lim) if p.rock_slope > p.max_slope else lim)


def _speeds(layers, cell, profile, k):
    """walk.step_speeds per k x k cells with a walk profile; in a block with trail steps only those count (a person
    there is on the trail). Returns V, S and blocked (most of the block impassable: walk.impassable)."""
    shape, trail = layers["elev"].shape, layers.get("trail")
    T = walk.graph(layers, cell, profile)
    V, S = walk.step_speeds(T, shape, cell, k)
    if trail is not None and trail.any():
        Vt, St = walk.step_speeds(T, shape, cell, k, only=trail > 0)
        on = Vt.any(-1, keepdims=True)
        V, S = np.where(on, Vt, V), np.where(on, St, S)
    h, w = V.shape[:2]
    return V, S, walk.impassable(layers, cell, profile)[:h * k, :w * k].reshape(h, k, w, k).mean((1, 3)) > 0.5


def fan_polygons(fans, k=BLOCK):
    """easiest_field's fans as polygons (cell units, x = column, y = row; a sector from the block's centre, its radius
    FAN blocks x sqrt((p - 1) / (P_FULL - 1)), at most FAN: the area grows with how much likelier than average the
    direction is) with the fan's mean speed (km/h, in 0.5 classes): [((i, j), points (N, 2), km/h)]."""
    out = []
    for (i, j), fs in fans.items():
        c = np.array([j, i]) * k + (k - 1) / 2  # the block's centre
        for a, v, p in fs:
            d = np.pi / 24  # 7.5 degrees each side: a trail's one-direction fan stays visible
            a, p = np.r_[a[0] - d, a, a[-1] + d], np.r_[p[0], p, p[-1]]
            q = np.linspace(a[0], a[-1], min(len(a), 7))  # at most 7 arc points: the tiles stay small
            r = FAN * k * np.sqrt(np.clip((np.interp(q, a, p) - 1) / (P_FULL - 1), 0, 1))
            arc = c + r[:, None] * np.column_stack([np.cos(q), np.sin(q)])
            kmh = float(np.clip(np.round(v.mean() * 3.6 * 2) / 2, 0, SPEED_STOPS[-1][0]))
            out.append(((i, j), np.vstack([c, arc, c]), kmh))
    return out


@lru_cache(maxsize=256)
def easiest_tile(z, x, y, victim="hiker"):
    """GeoJSON bytes (lon / lat MultiPolygons, one per "v": km/h in 0.5 classes) of a web-mercator tile: per block, the fans of the
    easy directions (easiest_field: the DEM, the cover, the trails, cliffs and water as barriers; fan_polygons). One
    fan where one sense is easier (a gentle slope down), two across a steep slope or along a trail, more at a junction,
    none on flat, even ground (every direction is easy). No randomness: a block's fans depend on the ground around it
    only, so tiles meet. The page draws them (engine/js/catalog.js easiestOverlay)."""
    from .dem import R, tile_bounds

    x0, y0, x1, y1 = tile_bounds(z, x, y)
    step = (x1 - x0) / (LINES * BLOCK)
    pad = MARGIN * BLOCK * step
    bounds = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    n = (LINES + 2 * MARGIN) * BLOCK
    cell = step * mercator_scale(bounds)
    fans = easiest_field(ground(bounds, "EPSG:3857", (n, n), cell)[0], cell, victim)
    inside = range(MARGIN, MARGIN + LINES)
    by_v = {}  # km/h -> polygons: one MultiPolygon per speed class keeps the tile small
    for (i, j), p, kmh in fan_polygons({b: f for b, f in fans.items() if b[0] in inside and b[1] in inside}):
        mx, my = bounds[0] + (p[:, 0] + .5) * step, bounds[3] - (p[:, 1] + .5) * step
        ll = np.column_stack([np.degrees(mx / R), np.degrees(2 * np.arctan(np.exp(my / R)) - np.pi / 2)]).round(5)  # ~1 m
        by_v.setdefault(kmh, []).append([ll.tolist()])
    feats = [{"type": "Feature", "properties": {"v": v}, "geometry": {"type": "MultiPolygon", "coordinates": polys}}
             for v, polys in sorted(by_v.items())]
    return json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")).encode()


WALK_Z, WALK_PX, WALK_MAX_S = 12, 256, 7200  # the page's grid (engine/js/walk.js: z12, DEM_DIM 256 px tiles, ~27 m at 46 N); 2 h
WALK_SNAP = 64  # px: the layers are made for a window around a snapped centre, so a pin moved nearby reuses them


def _walk_window(py):
    """(web-mercator metres a z12 pixel, ground metres a pixel at row py, the radius in px that WALK_MAX_S reaches at
    the top speed: Tobler's peak on the best trail, the profile scale aside)."""
    from .dem import R
    size = 2 * np.pi * R / (2 ** WALK_Z * WALK_PX)
    y = np.pi * R - (py + .5) * size
    cell = size * mercator_scale((0, y, 0, y))
    return size, cell, int(np.ceil(WALK_MAX_S * walk.TOBLER["kmh"] / 3.6 * walk.GRADE_FACTOR.max() / cell)) + 2


@lru_cache(maxsize=2)
def _walk_ground(cx, cy):
    """ground() on the window of _walk_window's radius + WALK_SNAP around the z12 pixel (cx, cy): (layers, W, px0, py0)."""
    from .dem import R
    size, cell, r = _walk_window(cy)
    r += WALK_SNAP
    x0, y1 = -np.pi * R + (cx - r) * size, np.pi * R - (cy - r) * size
    W = 2 * r + 1
    return ground((x0, y1 - W * size, x0 + W * size, y1), "EPSG:3857", (W, W), cell)[0], W, cx - r, cy - r


@lru_cache(maxsize=8)
def walk_time(px, py, to=False, limit_deg=40, victim="hiker"):
    """Walking time (s) from the z12 pixel (px, py) (global pixel coordinates) to the pixels around it, or with `to`
    from each of them to it, on the engine's walk model (ground: slope, cover, trails, bridges and tunnels, cliffs and
    water; the victim's walk profile, its slope limits set to limit_deg). The window holds what WALK_MAX_S reaches at
    the top speed (Tobler's peak on the best trail). Returns bytes: int32 [W, px0, py0, 0], then W x W uint16 seconds
    row by row (row 0 north; 65535: not within WALK_MAX_S)."""
    from scipy.sparse.csgraph import dijkstra
    p = profile(victim, limit_deg)
    _, cell, r = _walk_window(py)
    layers, W, gx0, gy0 = _walk_ground(px // WALK_SNAP * WALK_SNAP + WALK_SNAP // 2, py // WALK_SNAP * WALK_SNAP + WALK_SNAP // 2)
    i, j = py - gy0, px - gx0  # the pin in the window
    passable = layers["passable"].copy()  # a copy: the cached layers are shared by threads
    passable[i, j] = True  # the pin starts even on a cliff or a lake shore
    G = walk.graph({**layers, "passable": passable}, cell, p)
    t = dijkstra(G.T if to else G, indices=i * W + j, limit=WALK_MAX_S)[:W * W].reshape(W, W)
    t = t[i - r:i + r + 1, j - r:j + r + 1]  # the pin's own window: what WALK_MAX_S reaches
    sec = np.where(np.isfinite(t), np.minimum(t, 65534), 65535).astype("<u2")
    return np.array([2 * r + 1, px - r, py - r, 0], "<i4").tobytes() + sec.tobytes()


GRAIN_L = 20  # px: the streaks' half-length
TILE_ZOOMS, TILE_MARGIN = (12, 13), GRAIN_L + 2  # the walk raster tiles (512 px: ~13 m and ~6.6 m a pixel at 46 N)
LIDAR_ZOOMS = (14, 15)  # and on the LiDAR DTM (~3.3 m and ~1.6 m a pixel)
BLOCK_RGBA = (180, 30, 60, 255)  # impassable, too steep


@lru_cache(maxsize=48)
def _tile_ground(z, x, y, lidar=None):
    """ground() on the 512 px web-mercator tile and TILE_MARGIN px around it: (layers, cell m). Shared by the grain,
    speed and impassable tiles, and by the settings (victim, limit, heading): only the ground is slow.
    lidar: None, or on the LiDAR DTM with this many of its sheets not on disk yet (dem.missing_sheets: part of the
    key, so a sheet that arrives makes the tile again)."""
    from .dem import tile_bounds
    m = TILE_MARGIN
    x0, y0, x1, y1 = tile_bounds(z, x, y)
    step = (x1 - x0) / TILE_PX
    bounds = (x0 - m * step, y0 - m * step, x1 + m * step, y1 + m * step)
    cell = step * mercator_scale(bounds)
    return ground(bounds, "EPSG:3857", (TILE_PX + 2 * m,) * 2, cell, lidar=lidar is not None)[0], cell


_INNER = (slice(TILE_MARGIN, TILE_MARGIN + TILE_PX),) * 2  # the tile in its grid


def _speed_rgb(v):
    """m/s -> RGB (float, ... x 3) on SPEED_STOPS (km/h), as the page's legend."""
    stops = np.array([s for s, _ in SPEED_STOPS])
    return np.stack([np.interp(v * 3.6, stops, [int(c[k:k + 2], 16) for _, c in SPEED_STOPS]) for k in (1, 3, 5)], -1)


def _png(rgba, fmt="PNG", **kw):
    buf = BytesIO()
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(buf, fmt, **kw)
    return buf.getvalue()


BEARINGS = ("up", "down", "N", "NE", "E", "SE", "S", "SW", "W", "NW")  # the page's heading setting


@lru_cache(maxsize=256)
def speed_tile(z, x, y, victim="hiker", bearing="up", limit_deg=40, lidar=None):
    """WebP bytes (512 px, lossy: the LiDAR's detail does not compress) of a web-mercator tile: the walking speed on the walk model (slope, cover, trails) heading
    uphill, downhill (the fall line) or to a compass point (walk.speed_at between the graph's steps), coloured as
    SPEED_STOPS; red where the heading is blocked (too steep, a cliff, water). lidar: see _tile_ground."""
    layers, cell = _tile_ground(z, x, y, lidar)
    p = profile(victim, limit_deg)
    V, _ = walk.step_speeds(walk.graph(layers, cell, p), layers["elev"].shape, cell, 1)
    if bearing in ("up", "down"):
        gy, gx = np.gradient(layers["elev"].astype(np.float64), cell)
        angle = np.arctan2(gy, gx) + (np.pi if bearing == "down" else 0)
    else:
        angle = (BEARINGS.index(bearing) - 4) * np.pi / 4  # N (index 2): -pi/2, y = row points south
    v = walk.speed_at(V, angle)[_INNER]
    rgba = np.dstack([_speed_rgb(v), np.full(v.shape, 255)])
    rgba[(v <= 0) | walk.impassable(layers, cell, p)[_INNER]] = BLOCK_RGBA
    return _png(rgba, "WEBP", quality=85)


@lru_cache(maxsize=256)
def impassable_tile(z, x, y, victim="hiker", limit_deg=40, lidar=None):
    """PNG bytes (512 px) of a web-mercator tile: the cells a walker cannot cross (walk.impassable: cliffs, water, no
    DEM, and off the trails ground too steep to climb straight), red; transparent elsewhere. lidar: see _tile_ground."""
    layers, cell = _tile_ground(z, x, y, lidar)
    rgba = np.zeros((TILE_PX, TILE_PX, 4))
    rgba[walk.impassable(layers, cell, profile(victim, limit_deg))[_INNER]] = BLOCK_RGBA
    return _png(rgba)


def _noise(gx, gy):
    """White noise 0..1 from an integer hash of global pixel coordinates: the same in every tile that holds a pixel."""
    h = (gx.astype(np.uint32) * np.uint32(0x9E3779B1)) ^ (gy.astype(np.uint32) * np.uint32(0x85EBCA77))
    h ^= h >> np.uint32(15)
    h *= np.uint32(0x2C1B3C6D)
    h ^= h >> np.uint32(12)
    return h / 2.0 ** 32


def lic(theta, coh, noise, L=GRAIN_L):
    """Line integral convolution: per pixel, the mean noise along the axis theta (x = column, y = row) both ways, up
    to L x coh steps of one pixel (the sense kept from step to step: the axis has none). Returns (mean, samples)."""
    h, w = theta.shape
    n = np.maximum(1, np.round(L * coh)).astype(int)
    total, count = noise.copy(), np.ones((h, w))
    r0, c0 = np.mgrid[:h, :w].astype(float)
    for sgn in (1, -1):
        r, c = r0.copy(), c0.copy()
        dx, dy = sgn * np.cos(theta), sgn * np.sin(theta)
        for k in range(1, L + 1):
            i, j = np.clip(np.round(r).astype(int), 0, h - 1), np.clip(np.round(c).astype(int), 0, w - 1)
            ax, ay = np.cos(theta[i, j]), np.sin(theta[i, j])
            flip = np.where(ax * dx + ay * dy < 0, -1, 1)  # keep the sense of the last step
            dx, dy = ax * flip, ay * flip
            r, c = r + dy, c + dx
            on = k <= n
            i, j = np.clip(np.round(r).astype(int), 0, h - 1), np.clip(np.round(c).astype(int), 0, w - 1)
            total += np.where(on, noise[i, j], 0)
            count += on
    return total / count, count


@lru_cache(maxsize=64)
def grain_tile(z, x, y, victim="hiker"):
    """WebP bytes (RGBA, 512 px, lossy: the noise does not compress) of a web-mercator tile: the grain of the terrain for walking (lic on walk.step_axis):
    streaks along the easy axis, the colour its speed (SPEED_STOPS), opaque where one axis is clearly easier (across a
    steep slope, a trail), faint where every way is (flat, even ground), none on impassable ground. The noise is
    global and the grid runs TILE_MARGIN px past the tile, so tiles meet."""
    layers, cell = _tile_ground(z, x, y)
    m, n = TILE_MARGIN, TILE_PX + 2 * TILE_MARGIN
    V, S, blocked = _speeds(layers, cell, profile(victim), 1)
    theta, coh, v = walk.step_axis(V, S)
    gy, gx = np.mgrid[:n, :n]
    mean, count = lic(theta, coh, _noise(gx + x * TILE_PX - m, gy + y * TILE_PX - m))
    lum = np.clip(0.5 + (mean[_INNER] - 0.5) * np.sqrt(count[_INNER]) * 0.8, 0, 1)  # the mean of n samples: stretch back
    rgb = _speed_rgb(v[_INNER])
    rgba = np.dstack([rgb * (0.45 + 0.55 * lum[..., None]), 255 * (0.15 + 0.6 * np.clip(coh[_INNER], 0, 1))])
    rgba[..., 3][blocked[_INNER] | (v[_INNER] <= 0)] = 0
    buf = BytesIO()
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(buf, "WEBP", quality=75)
    return buf.getvalue()
