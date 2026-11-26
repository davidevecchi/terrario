"""FastAPI application — /spots analysis, /dem terrain tiles, static frontend serving."""
from __future__ import annotations

import asyncio
import json
import math
import time
from functools import lru_cache, partial
from pathlib import Path
from typing import Annotated, Literal

import numpy as np

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .analysis import (
    Pair, apply_los_buffer, compute_corridor_features, compute_corridor_landuse,
    filter_anchors_by_terrain, filter_landuse_blockers, filter_low_blockers, get_distance_candidates,
)
from .landuse import fetch_labels, check_landuse_blocker
from mapengine import dem as _dem
from mapengine.dem import bake_tile, prefetch_bbox as prefetch_dem
from .catenary import rig
from .elevation import fetch_elevations, ground_profiles, profile
from .geometry import build_all_indices, check_los, get_corridor_features, haversine_m
from .overpass import Anchor, fetch_osm, parse_osm
from . import anchors, areas, climbing, infra, prefetch

app = FastAPI(title="Spotlines")


@app.middleware("http")
async def _revalidate(request, call_next):
    """No Cache-Control lets browsers reuse a stale JS module for days after an
    edit; no-cache makes them revalidate (a 304 when unchanged)."""
    resp = await call_next(request)
    resp.headers.setdefault("Cache-Control", "no-cache")
    return resp


# ---------------------------------------------------------------------------
# Shared dependencies & helpers
# ---------------------------------------------------------------------------

class BboxParams:
    """Query-parameter dependency that validates and holds a bounding box."""

    def __init__(
        self,
        south: float = Query(...),
        west: float = Query(...),
        north: float = Query(...),
        east: float = Query(...),
    ):
        # 0.1°: the UI's limit, and what analysis._candidates_numpy's flat-earth step assumes
        if abs(north - south) > 0.1 or abs(east - west) > 0.1:
            raise HTTPException(400, "Bounding box exceeds 0.1° per side")
        if south >= north or west >= east:
            raise HTTPException(
                400,
                "Bounding box is invalid: south must be < north and west must be < east",
            )
        self.south = south
        self.west = west
        self.north = north
        self.east = east


Bbox = Annotated[BboxParams, Depends()]


class LineParams(BaseModel):
    """Webbing, walker and rigging limits (SI, as the frontend's catenary inputs)."""
    ea_n: float = Field(150_000, gt=0)          # axial stiffness EA
    w_npm: float = Field(0.70, gt=0)            # weight per metre on the main: main + backup
    pretension_n: float = Field(8_000, gt=0)    # horizontal tension, nobody on it
    walker_n: float = Field(80 * 9.81, gt=0)
    dyn_factor: float = Field(2.0, ge=1, le=5)  # walker's force × this for the peak anchor load (bounce)
    max_rig_m: float = Field(1.5, ge=0, le=20)  # highest anchor point above ground
    min_clearance_m: float = Field(0.3, ge=0, le=10)
    max_load_kn: float = Field(15, gt=0)        # static tension limit per anchor


Line = Annotated[LineParams, Query()]


class EndsParams(BaseModel):
    """The two ends A and B of one line."""
    lat_a: float = Field(..., ge=-90, le=90)
    lon_a: float = Field(..., ge=-180, le=180)
    lat_b: float = Field(..., ge=-90, le=90)
    lon_b: float = Field(..., ge=-180, le=180)


Ends = Annotated[EndsParams, Query()]


def _overlay_bbox(
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-180, le=180),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-180, le=180),
) -> tuple:
    """A map overlay's bbox: looser than /spots, a z14 viewport."""
    if not (0 < north - south <= 0.25 and 0 < east - west <= 0.25):
        raise HTTPException(400, "Bounding box must be 0-0.25° per side")
    return south, west, north, east


OverlayBbox = Annotated[tuple, Depends(_overlay_bbox)]


HIGH_FRAC = 0.5  # highline mode: share of the length that must be at least min_height_m up


def _may_be_high(p, max_rig: float, min_height_m: float) -> bool:
    """Coarse highline test on the 10 terrain samples, before the costly rig: both
    anchors at max_rig and no sag, so the line is never lower than this. The 0.2
    slack covers 10 coarse samples against the 51 that rig() uses."""
    g = p.terrain_elevs
    if not g or None in g:
        return False
    g = np.array(g)
    t = np.linspace(0, 1, len(g))
    top = (g[0] + max_rig) * (1 - t) + (g[-1] + max_rig) * t
    return float(np.mean(top - g >= min_height_m)) >= HIGH_FRAC - 0.2


def _rig_pairs(pairs: list, line: LineParams, min_height_m: float = 0.0) -> None:
    """Set p.rig: rig heights, the walker's least clearance and the largest anchor
    load (catenary.rig), and p.gap. With min_height_m, also p.rig["high_frac"]: the
    share of the 51 points where the walker is at least that high.
    Left None where the ground or the solver gives no answer."""
    if not pairs:
        return
    r = rig(np.array([p.distance_m for p in pairs]), ground_profiles(pairs),
            line.max_rig_m, line.min_clearance_m,
            line.pretension_n, line.w_npm, line.ea_n, line.walker_n, line.dyn_factor)
    for i, p in enumerate(pairs):
        if np.isnan(r["rig_a"][i]):
            continue
        p.rig = {
            "rig_a_m": round(float(r["rig_a"][i]), 2),
            "rig_b_m": round(float(r["rig_b"][i]), 2),
            "clearance_m": round(float(r["clearance"][i]), 2),
            "anchor_load_n": round(float(r["load"][i])),
            "rig_ok": bool(r["ok"][i] and r["load"][i] <= line.max_load_kn * 1000),
        }
        p.gap = r["gap"][i]
        if min_height_m > 0:
            p.rig["high_frac"] = round(float(np.mean(p.gap >= min_height_m)), 2)


_SNAP_M = 3.0  # a click this close to an anchor means that anchor


def _snap(lat: float, lon: float, anchors: list, custom_id: int) -> Anchor:
    """The anchor within _SNAP_M of (lat, lon), else a custom point there."""
    best = min(anchors, key=lambda x: haversine_m(x.lat, x.lon, lat, lon), default=None)
    if best is not None and haversine_m(best.lat, best.lon, lat, lon) <= _SNAP_M:
        return best
    return Anchor(custom_id, lat, lon, {}, "custom")


def _sse(msg: dict) -> str:
    return "data: " + json.dumps(msg) + "\n\n"


def _evt(status: str, pct: int) -> str:
    return _sse({"status": status, "pct": pct})


def _stream(gen) -> StreamingResponse:
    return StreamingResponse(
        gen, media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _fetch_all(bbox: tuple, pct: int, out: dict):
    """Fetch OSM, DEM (prefetch, non-fatal) and the landuse raster in parallel,
    yielding a progress event every second. Results land in out["osm"] and
    out["raster"] (landuse.labels of the image, or None); an OSM error is raised to the caller."""
    loop = asyncio.get_running_loop()
    osm, dem, raster = (loop.run_in_executor(None, fn, *bbox)
                        for fn in (fetch_osm, prefetch_dem, fetch_labels))
    t0 = time.perf_counter()
    yield _evt("Fetching OSM, DEM, landuse…", pct)
    while not (osm.done() and dem.done() and raster.done()):
        await asyncio.sleep(1)
        yield _evt(f"Fetching OSM, DEM, landuse… ({time.perf_counter() - t0:.0f}s)", pct)
    try:
        dem.result()
    except Exception as exc:
        print(f"DEM prefetch warning (non-fatal): {exc}", flush=True)
    out["osm"], out["raster"] = osm.result(), raster.result()


# ---------------------------------------------------------------------------
# Terrain tiles + map engine config
# ---------------------------------------------------------------------------

# The DSM (first return: tree tops, roofs) baked like the DTM, the DTM where a
# DSM sheet is not cached: the 3D terrain while the anchors' Surface is DSM.
_DSM_SOURCES = [{"name": "Trentino LiDAR DSM (PAT)", "resolution": "0.5 m", "color": "#2e7d32",
                 "attribution": "DSM &copy; Provincia autonoma di Trento (CC BY 4.0)",
                 "bbox": (10.4, 45.6, 12.0, 46.6), "paths": _dem.pat05_dsm_paths}] + list(_dem.SOURCES)


DSM_DOWNLOAD_Z = 15   # DSM tiles from this zoom download their missing sheets (z15: at most 3 x 3)
LIGHT_MAX_Z = 17      # outside the chosen areas: no tiles above this (Mapterhorn takes over), no downloads


@lru_cache(maxsize=512)
def _dem_tile(z: int, x: int, y: int, surface: str = "dtm", download: bool = True) -> bytes | None:
    if surface == "dsm" and z >= DSM_DOWNLOAD_Z and download:  # the 3D button's DSM mode works without the anchors
        w, s, e, n = _dem.transform_bounds("EPSG:3857", "EPSG:4326", *_dem.tile_bounds(z, x, y))
        _dem.pat05_dsm_prefetch([(w, s, e, n)], 9)
    # DSM display tiles (z18-19, finer than the 0.5 m data) are enlarged with a cubic
    # B-spline: round tree crowns, heights moved by ~0.2 m (median), tops ~0.7 m lower.
    # An interpolating cubic (exact at the raw points) was measured pointier than
    # bilinear: the spikes are in the data, so a curve through them keeps them and
    # overshoots. Display only: the anchor analysis reads the raw sheets.
    if surface == "dsm":
        return bake_tile(z, x, y, sources=_DSM_SOURCES, upsample=_dem.Resampling.cubic_spline)
    return bake_tile(z, x, y, sources=_dem.SOURCES)


@app.get("/dem/{z}/{x}/{y}.webp")
async def dem_tile(z: int, x: int, y: int, surface: Literal["dtm", "dsm"] = "dtm"):
    """High-res terrain-RGB tile from the PAT LiDAR files already cached (each
    search prefetches its bbox); 404 elsewhere, so the map falls through to its
    next DEM source. z >= 14 only: lower zooms would read too many files.
    surface=dsm: the DSM sheets first (tree tops, roofs), then the DTM."""
    if z < 14:
        raise HTTPException(404)
    inside = areas.covers_wgs(*_dem.transform_bounds("EPSG:3857", "EPSG:4326", *_dem.tile_bounds(z, x, y)))
    if z > LIGHT_MAX_Z and not inside:
        raise HTTPException(404)
    loop = asyncio.get_running_loop()
    tile = await loop.run_in_executor(None, _dem_tile, z, x, y, surface, inside)
    if tile is None:
        raise HTTPException(404)
    return Response(content=tile, media_type="image/webp", headers={"Cache-Control": "public, max-age=3600"})


# ---------------------------------------------------------------------------
# Map overlays and single-line endpoints
# ---------------------------------------------------------------------------

@app.get("/infra")
async def get_infra(bbox: OverlayBbox):
    """Aerial hazards (wires, lifts, tall structures, heliports, paragliding sites)
    as GeoJSON for the map overlay."""
    return await _overlay_geojson(infra.fetch, bbox)


@app.get("/climbing")
async def get_climbing(bbox: OverlayBbox):
    """Climbing sites, cliffs and bare rock as GeoJSON for the map overlay."""
    return await _overlay_geojson(climbing.fetch, bbox)


async def _overlay_geojson(fetch, bbox):
    try:
        return await asyncio.get_running_loop().run_in_executor(None, fetch, *bbox)
    except RuntimeError as exc:  # every Overpass mirror failed
        raise HTTPException(502, str(exc)) from exc


@app.get("/profile")
async def get_profile(e: Ends):
    """High-res ground profile (0.5 m step, <= 801 points) for one line's detail chart."""
    loop = asyncio.get_running_loop()
    return {"elevs": await loop.run_in_executor(None, profile, e.lat_a, e.lon_a, e.lat_b, e.lon_b)}


@app.get("/rig")
async def get_rig(line: Line, e: Ends):
    """Rig heights, clearance and anchor load of one line for new Line inputs
    (the detail panel; a search applies them to every line)."""
    pair = Pair(Anchor(-1, e.lat_a, e.lon_a, {}, "custom"), Anchor(-2, e.lat_b, e.lon_b, {}, "custom"),
                haversine_m(e.lat_a, e.lon_a, e.lat_b, e.lon_b), False)
    await asyncio.get_running_loop().run_in_executor(None, _rig_pairs, [pair], line)
    return pair.rig or {}


# ---------------------------------------------------------------------------
# Custom pair analysis endpoint
# ---------------------------------------------------------------------------

@app.get("/spot/pair")
async def get_spot_pair(
    line: Line,
    e: Ends,
    clearance_m: float = Query(default=1.0, ge=0, le=50),
    fetch_pad_m: float = Query(default=50.0, ge=5, le=500),
):
    """Analyse LOS and corridor features for an arbitrary pair of coordinates.

    Returns a single GeoJSON Feature wrapped in an SSE stream with progress events.
    The feature uses the same property schema as /spots results.
    """
    loop = asyncio.get_running_loop()
    lat_a, lon_a, lat_b, lon_b = e.lat_a, e.lon_a, e.lat_b, e.lon_b

    mid_lat = (lat_a + lat_b) / 2.0
    dist_m = haversine_m(lat_a, lon_a, lat_b, lon_b)
    pad_m = max(fetch_pad_m, dist_m * 0.6)
    pad_lat = pad_m / 111_000
    pad_lon = pad_m / (111_000 * max(math.cos(math.radians(mid_lat)), 0.001))
    bbox = (min(lat_a, lat_b) - pad_lat, min(lon_a, lon_b) - pad_lon,
            max(lat_a, lat_b) + pad_lat, max(lon_a, lon_b) + pad_lon)

    async def generate():
        got: dict = {}
        try:
            async for e in _fetch_all(bbox, 10, got):
                yield e
        except Exception as exc:
            yield _sse({"error": str(exc)})
            return
        raster = got["raster"]

        yield _evt("Building spatial index…", 40)
        anchors, elements, nodes_by_id, ways_by_id = parse_osm(got["osm"])
        # Each end snaps to the anchor the user meant (its id/tags then show in the
        # detail); every other anchor blocks the line, as in /spots.
        a = _snap(lat_a, lon_a, anchors, -1)
        b = _snap(lat_b, lon_b, anchors, -2)
        if a.id == b.id:  # both clicks near the same anchor
            b = Anchor(-2, lat_b, lon_b, {}, "custom")
        element_tree, records = build_all_indices(
            elements, nodes_by_id, ways_by_id, anchors, mid_lat=mid_lat,
        )
        pair = Pair(anchor_a=a, anchor_b=b, distance_m=round(haversine_m(a.lat, a.lon, b.lat, b.lon), 1),
                    over_water=False)

        yield _evt("Sampling elevation…", 60)
        await loop.run_in_executor(None, partial(fetch_elevations, [pair]))

        yield _evt("Checking line-of-sight…", 75)
        ok, pair.over_water = await loop.run_in_executor(
            None, partial(check_los, a, b, element_tree, records, clearance_m=clearance_m)
        )

        yield _evt("Rigging…", 80)
        await loop.run_in_executor(None, partial(_rig_pairs, [pair], line))

        yield _evt("Getting corridor features…", 85)
        pair.corridor_features = await loop.run_in_executor(
            None, partial(get_corridor_features, a, b, clearance_m, element_tree, records, mid_lat)
        )
        if raster is not None:
            await loop.run_in_executor(None, partial(compute_corridor_landuse, [pair], raster, *bbox))

        feature = _pair_to_feature(pair)
        feature["properties"]["los_blocked"] = not ok
        feature["properties"]["blocked_by_landuse"] = not filter_landuse_blockers([pair])
        feature["properties"]["custom_pair"] = True

        yield _sse({"result": feature, "pct": 100})

    return _stream(generate())


# ---------------------------------------------------------------------------
# Main /spots endpoint
# ---------------------------------------------------------------------------

@app.get("/spots")
async def get_spots(
    bbox: Bbox,
    line: Line,
    min_m: float = Query(default=15, ge=1, le=4000),
    max_m: float = Query(default=50, ge=1, le=4000),
    water: str = Query(default="any"),
    min_slope: float = Query(default=0, ge=0, le=90),
    max_slope: float = Query(default=5, ge=0, le=90),
    clearance_m: float = Query(default=1, ge=0, le=50),
    min_height_m: float = Query(default=0, ge=0, le=1000),  # > 0: highline mode
):
    if water not in ("any", "only", "exclude"):
        raise HTTPException(400, "water must be 'any', 'only', or 'exclude'")
    if min_m > max_m:
        raise HTTPException(400, "min_m must not be more than max_m")
    if min_slope > max_slope:
        raise HTTPException(400, "min_slope must not be more than max_slope")
    # Highline mode: rig before the blocker checks, keep lines at least min_height_m
    # up for more than HIGH_FRAC of the length, and count a blocker only below that.
    high = min_height_m > 0

    south, west, north, east = bbox.south, bbox.west, bbox.north, bbox.east
    loop = asyncio.get_running_loop()

    async def generate():
        got: dict = {}
        try:
            async for e in _fetch_all((south, west, north, east), 5, got):
                yield e
        except Exception as exc:
            yield _sse({"error": str(exc)})
            return
        data, raster = got["osm"], got["raster"]

        yield _evt(f"Filtering {len(data.get('elements', []))} elements…", 30)
        anchors, elements, nodes_by_id, ways_by_id = parse_osm(data)
        anchors = filter_anchors_by_terrain(anchors, raster, south, west, north, east)

        yield _evt(f"Building spatial index ({len(anchors)} anchors)…", 45)
        mid_lat = (south + north) / 2.0
        element_tree, records = build_all_indices(
            elements, nodes_by_id, ways_by_id, anchors, mid_lat=mid_lat,
        )

        yield _evt("Finding distance candidates…", 55)
        pairs = await loop.run_in_executor(None, partial(
            get_distance_candidates, anchors, min_m, max_m,
        ))

        if pairs:
            yield _evt(f"Sampling elevation for {len(pairs)} candidates…", 60)
            await loop.run_in_executor(None, partial(fetch_elevations, pairs))
        pairs = [p for p in pairs if p.slope_deg is None or min_slope <= p.slope_deg <= max_slope]
        if high:
            pairs = [p for p in pairs if _may_be_high(p, line.max_rig_m, min_height_m)]

        if pairs and not high:
            yield _evt(f"Landuse filter ({len(pairs)} pairs)…", 65)
            pairs = await loop.run_in_executor(None, lambda: [
                p for p in pairs
                if not check_landuse_blocker(
                    p.anchor_a.lat, p.anchor_a.lon, p.anchor_b.lat, p.anchor_b.lon,
                    south, west, north, east, raster, clearance_m,
                )
            ])

        if pairs and not high:
            yield _evt(f"LOS check ({len(pairs)} pairs)…", 70)
            pairs = await loop.run_in_executor(None, partial(
                apply_los_buffer, pairs, element_tree, records, clearance_m,
            ))

        if pairs:
            yield _evt(f"Rigging {len(pairs)} lines…", 78)
            await loop.run_in_executor(None, partial(_rig_pairs, pairs, line, min_height_m))
            if high:
                pairs = [p for p in pairs if p.rig and p.rig["rig_ok"] and p.rig["high_frac"] > HIGH_FRAC]
            else:
                pairs = [p for p in pairs if p.rig is None or p.rig["rig_ok"]]

        if pairs:
            yield _evt(f"Building corridor features for {len(pairs)} pairs…", 85)
            await loop.run_in_executor(None, partial(
                compute_corridor_features, pairs, element_tree, records, clearance_m, mid_lat,
            ))
            if raster is not None:
                await loop.run_in_executor(None, partial(
                    compute_corridor_landuse, pairs, raster, south, west, north, east,
                ))
            if high:
                pairs = filter_low_blockers(pairs, min_height_m)
                for p in pairs:  # no check_los in this mode
                    p.over_water = any(f["is_water"] and f["segments"] for f in p.corridor_features or [])
            else:
                pairs = filter_landuse_blockers(pairs)

        if water == "only":
            pairs = [p for p in pairs if p.over_water]
        elif water == "exclude":
            pairs = [p for p in pairs if not p.over_water]

        features = [_pair_to_feature(p) for p in pairs]

        yield _sse({"result": {"type": "FeatureCollection", "features": features}, "pct": 95})
        yield _evt(f"Done. {len(features)} line{'s' if len(features) != 1 else ''} found.", 100)

    return _stream(generate())


# ---------------------------------------------------------------------------
# Highline anchors (docs/anchor-finding.md)
# ---------------------------------------------------------------------------

class AnchorParams(BaseModel):
    """The anchor rules. W and the corridor change the cached march (a new one per
    tile); so does the surface (DSM: tree tops and roofs; DTM: bare ground). D, the
    sling max and the reach are applied to it live (anchors.evaluate)."""
    d: float = Field(15, ge=anchors.D_MIN, le=1000)          # minimum drop below the rig point...
    w: float = Field(10, ge=2, le=50)                         # ...at this horizontal distance
    h_max: float = Field(2, ge=0, le=anchors.H_LIMIT)         # sling max on trees/forest (bolts: 0 m)
    clearance_m: float = Field(1, ge=0, le=10)                # corridor half-width of the W stub
    reach_m: float = Field(anchors.REACH_DEFAULT[0], ge=0, le=anchors.REACH_M)  # max distance to the nearest path...
    reach_dz: float = Field(anchors.REACH_DEFAULT[1], ge=0, le=5000)            # ...and height difference to it
    surface: Literal["dsm", "dtm"] = "dsm"    # top surface of the clean/drop tests and the lines (a new march)

    @property
    def reach(self):
        return self.reach_m, self.reach_dz


AnchorRules = Annotated[AnchorParams, Query()]


@app.get("/anchors/heat/{z}/{x}/{y}.png")
def anchor_heat(z: int, x: int, y: int, p: AnchorRules):
    """Heat map tile (sync: FastAPI runs it in its thread pool). From zoom
    anchors.HEAT_COMPUTE_Z it prepares the missing 500 m tiles; below, cached only."""
    png = anchors.heat_tile(z, x, y, p.d, p.h_max, p.w, p.clearance_m, p.reach, p.surface)
    return Response(png or _EMPTY_PNG, media_type="image/png")


@app.get("/anchors/warm")
def anchor_warm(bbox: Bbox, p: AnchorRules):
    """Queue the tiles around the view for background preparation (returns at once)."""
    return {"queued": anchors.warm(bbox.south, bbox.west, bbox.north, bbox.east, p.w, p.clearance_m, p.surface)}


@app.get("/anchors/view")
def anchor_view(
    bbox: Bbox,
    p: AnchorRules,
    min_m: float = Query(default=15, ge=1, le=4000),     # line length range
    max_m: float = Query(default=50, ge=1, le=4000),
    min_slope: float = Query(default=0, ge=0, le=90),    # line angle range (between the rig points)
    max_slope: float = Query(default=90, ge=0, le=90),
    lines: bool = True,
):
    """Anchors and lines of a map view (zoom 16+ in the UI), from the cached tiles."""
    if min_m >= max_m or min_slope > max_slope:
        raise HTTPException(400, "min_m must be less than max_m, min_slope not more than max_slope")
    if max(haversine_m(bbox.south, bbox.west, bbox.north, bbox.west),
           haversine_m(bbox.south, bbox.west, bbox.south, bbox.east)) > 6000:
        raise HTTPException(400, "View too large for anchors: zoom in (max 6 km per side)")
    t0 = time.perf_counter()
    pts, lns, pending = anchors.view(bbox.south, bbox.west, bbox.north, bbox.east, p.d, p.h_max, p.w,
                                     p.clearance_m, (min_m, max_m), (min_slope, max_slope), lines, p.reach, p.surface)
    print(f"ANCHORS view {len(pts['features'])} points, {len(lns['features'])} lines in {time.perf_counter() - t0:.1f}s"
          + (f", {pending} tile(s) DTM until the DSM is in" if pending else ""), flush=True)
    return {"anchors": pts, "lines": lns, "dsm_pending": pending,
            "outside": not areas.covers_wgs(bbox.west, bbox.south, bbox.east, bbox.north)}


class DataArea(BaseModel):
    """An area as a lon/lat ring (the UI's view, pin + radius, or free drawing)."""
    area: list[tuple[float, float]] = Field(min_length=3, max_length=2000)


@app.post("/anchors/data")
def anchor_data(body: DataArea, p: AnchorRules):
    """What the area misses (OSM region, DTM/DSM sheets, prepared tiles) and a rough
    download size and time: the UI offers to download it in advance."""
    try:
        return prefetch.status(body.area, p.w, p.clearance_m, p.surface)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/anchors/prefetch")
def anchor_prefetch(body: DataArea, p: AnchorRules, osm: bool = True, tiles: bool = True):
    """Download the area's data in the background (one job at a time)."""
    try:
        started = prefetch.start(body.area, p.w, p.clearance_m, p.surface, osm, tiles)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not started:
        raise HTTPException(409, "A download is running already")
    return prefetch.job()


@app.get("/anchors/areas")
def anchor_areas():
    """The chosen areas (GeoJSON): there the anchor finder works in full."""
    return areas.geojson()


@app.delete("/anchors/areas")
def anchor_areas_clear():
    """Forget the chosen areas; the downloaded data stays on disk."""
    areas.clear()
    return areas.geojson()


@app.get("/anchors/prefetch")
def anchor_prefetch_job():
    return prefetch.job()


@app.delete("/anchors/prefetch")
def anchor_prefetch_cancel():
    prefetch.cancel()
    return prefetch.job()


_EMPTY_PNG = anchors.png(np.zeros((1, 1, 4), np.uint8))


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _pair_to_feature(p) -> dict:
    return {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [p.anchor_a.lon, p.anchor_a.lat],
                [p.anchor_b.lon, p.anchor_b.lat],
            ],
        },
        "properties": {
            "distance_m": round(p.distance_m, 1),
            "over_water": p.over_water,
            "anchor_a_id": p.anchor_a.id,
            "anchor_b_id": p.anchor_b.id,
            "anchor_a_tags": p.anchor_a.tags,
            "anchor_b_tags": p.anchor_b.tags,
            "anchor_a_kind": p.anchor_a.kind,
            "anchor_b_kind": p.anchor_b.kind,
            "anchor_a_terrain": p.anchor_a.terrain,
            "anchor_b_terrain": p.anchor_b.terrain,
            "elev_a": p.elev_a,
            "elev_b": p.elev_b,
            "slope_pct": p.slope_pct,
            "slope_deg": p.slope_deg,
            "terrain_elevs": p.terrain_elevs,
            "dem_lowres": p.dem_lowres,
            "corridor_features": p.corridor_features,
            **(p.rig or {}),
        },
    }


_APP_DIR = Path(__file__).parent.parent
_FRONTEND = _APP_DIR / "frontend"


# Frontend must be mounted last so /spots and other API routes are reachable
# follow_symlink: frontend/engine is a symlink to the monorepo's shared engine.
app.mount("/", StaticFiles(directory=str(_FRONTEND), html=True, follow_symlink=True), name="frontend")
