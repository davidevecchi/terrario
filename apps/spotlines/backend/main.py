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
from .catenary import rig, strain_fn
from .elevation import _interpolate, fetch_elevations, ground_profiles, merge_surface, profile
from .geometry import build_all_indices, check_los, get_corridor_features, haversine_m
from .overpass import Anchor, fetch_osm, parse_osm
from shapely.geometry import Polygon

from . import anchors, areas, climbing, dsm_clean, infra, prefetch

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
    ea_n: float = Field(150_000, gt=0)          # axial stiffness EA (linear webbing)
    el: str | None = None                       # the webbing's elongation table "kN:%;kN:%;..." (replaces ea_n: nonlinear)
    w_npm: float = Field(0.70, gt=0)            # weight per metre on the main: main + backup
    pretension_n: float = Field(8_000, gt=0)    # horizontal tension, nobody on it
    walker_n: float = Field(70 * 9.81, gt=0)
    dyn_factor: float = Field(2.0, ge=1, le=5)  # walker's force × this for the peak anchor load (bounce)
    min_clearance_m: float = Field(0.3, ge=0, le=10)  # the Park line's Max drop: the walker's least gap over the DSM
    sag_pct: float | None = Field(None, gt=0, le=30)  # "Sag %" mode: walker's mid-span sag as % of the span (the ISA test reads it, no solve)
    backup: bool = False  # a backup (anchors.backup_sag: its length from the main's under the bounce): the ISA's S is its loaded sag


Line = Annotated[LineParams, Query()]


def _stiffness(line: LineParams):
    """The solvers' stiffness: the strain function of `el`, else the number `ea_n`."""
    if not line.el:
        return line.ea_n
    try:
        return strain_fn([tuple(map(float, p.split(":"))) for p in line.el.split(";")])
    except ValueError:
        raise HTTPException(400, 'el: "kN:%;kN:%;..."')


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


def _ends_rig(pairs: list, ga, gb):
    """(rig_a, rig_b): each end's rig height (anchors.rig_height) over its ground ga, gb, in one DSM read."""
    P = len(pairs)
    lats = [p.anchor_a.lat for p in pairs] + [p.anchor_b.lat for p in pairs]
    lons = [p.anchor_a.lon for p in pairs] + [p.anchor_b.lon for p in pairs]
    r = anchors.rig_height(lats, lons, np.r_[ga, gb])
    return r[:P], r[P:]


def _may_be_high(pairs: list, min_height_m: float) -> list:
    """Coarse highline test on the 10 terrain samples, before the costly rig: the
    straight chord between the rig points (no sag), so the line is never higher
    than this. The 0.2 slack covers 10 coarse samples against the 51 that rig() uses."""
    pairs = [p for p in pairs if p.terrain_elevs and None not in p.terrain_elevs]
    if not pairs:
        return []
    g = np.array([p.terrain_elevs for p in pairs], float)
    ra, rb = _ends_rig(pairs, g[:, 0], g[:, -1])
    t = np.linspace(0, 1, g.shape[1])
    top = (g[:, :1] + ra[:, None]) * (1 - t) + (g[:, -1:] + rb[:, None]) * t
    return [p for p, f in zip(pairs, np.mean(top - g >= min_height_m, axis=1)) if f >= HIGH_FRAC - 0.2]


def _rig_pairs(pairs: list, line: LineParams, min_height_m: float = 0.0) -> None:
    """Set p.rig: rig heights, the walker's least clearance and the largest anchor
    load (catenary.rig), and p.gap. With min_height_m, also p.rig["high_frac"]: the
    share of the 51 points where the walker is at least that high.
    Left None where the ground or the solver gives no answer."""
    if not pairs:
        return
    g = ground_profiles(pairs, surface=anchors.dsm_along)  # the DSM, as the ISA test
    r = rig(np.array([p.distance_m for p in pairs]), g, *_ends_rig(pairs, g[:, 0], g[:, -1]), line.min_clearance_m,
            line.pretension_n, line.w_npm, _stiffness(line), line.walker_n, line.dyn_factor,
            sag=line.sag_pct / 100 if line.sag_pct else None)  # Sag %: the pre-tension per line
    for i, p in enumerate(pairs):
        if np.isnan(r["rig_a"][i]):
            continue
        p.rig = {
            "rig_a_m": round(float(r["rig_a"][i]), 2),
            "rig_b_m": round(float(r["rig_b"][i]), 2),
            "clearance_m": round(float(r["clearance"][i]), 2),
            "anchor_load_n": round(float(r["load"][i])),
            "rig_ok": bool(r["ok"][i]),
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
# DSM sheet is not cached (the sheets are despiked around wires, dsm_clean): the 3D terrain while the anchors' Surface is DSM.
_DSM_SOURCES = [{"name": "Trentino LiDAR DSM (PAT)", "resolution": "0.5 m", "color": "#2e7d32",
                 "attribution": "DSM &copy; Provincia autonoma di Trento (CC BY 4.0)",
                 "bbox": (10.4, 45.6, 12.0, 46.6), "paths": dsm_clean.paths}] + list(_dem.SOURCES)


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


_NDSM_STOPS = np.array([0, 3, 8, 15, 30], float)  # m, stretched: most objects are 3-20 m
_NDSM_RGB = np.array([[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]], float)  # viridis


@lru_cache(maxsize=256)
def _ndsm_tile(z: int, x: int, y: int) -> bytes | None:
    """Surface height above ground (DSM - DTM) as a transparent PNG: clear under 1 m, viridis up to 30 m."""
    dsm, _ = _dem.render(z, x, y, _DSM_SOURCES, False)
    dtm, used = _dem.render(z, x, y, _dem.SOURCES, False)
    if dsm is None or dtm is None:
        return None
    ndsm = np.clip(dsm - dtm, 0, None)
    rgba = np.zeros(ndsm.shape + (4,), np.uint8)
    for c in range(3):
        rgba[..., c] = np.interp(ndsm, _NDSM_STOPS, _NDSM_RGB[:, c])
    rgba[..., 3] = np.where(ndsm >= 1, 170, 0)
    return anchors.png(rgba)


@app.get("/ndsm/{z}/{x}/{y}.png")
async def ndsm_tile(z: int, x: int, y: int):
    """Surface height overlay tile, from the PAT sheets already on disk; 404 elsewhere."""
    if z < 14 or z > LIGHT_MAX_Z:
        raise HTTPException(404)
    png = await asyncio.get_running_loop().run_in_executor(None, _ndsm_tile, z, x, y)
    if png is None:
        raise HTTPException(404)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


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


LEASH_M = 2.0      # the free-height test's default leash: need = 2 leash + S


def _isa_verdict(line: LineParams, e, leash_m: float, max_drop_m: float | None,
                 top_a: float | None = None, top_b: float | None = None, fail_frac: float = anchors.FAIL_FRAC) -> dict:
    """The fall test along one line (the finder's `find_pairs` rule along the chord): the line
    must hang `need` above the surface, need = max_drop_m, else 2 leash + sag(t), sag(t) =
    mid-span sag 4 t (1 - t); it may fail only at the ends, on fail_frac of the line in all,
    and it must stay CLEAR_MIN above the surface outside each end's own crown (max(CROWN_R, rig - RIG_BASE):
    max(3 m, CHM / 4), as find_pairs' _crown). The surface is
    the DSM (tree tops, roofs) where its sheets are cached, else the ground; the sideways
    cylinder is not checked (the finder does).
    The ends are at top_a / top_b (absolute heights: a finder line's anchors), else the ground + anchors.rig_height.
    need: 2 leash + sag(t) (looser than the ISA's). Without max_drop_m, the ISA's own
    2 (anchors.ISA_LEASH_M + sag(t)) is reported too, with the same fail zones rule: isa_std_need_m, isa_std_ok.
    Returns isa_need_m (at mid-span), isa_free_m (least height over the surface where the test passes),
    isa_ok, isa_surface, isa_fail_m ([at A, at B]: where the test fails)."""
    d = haversine_m(e.lat_a, e.lon_a, e.lat_b, e.lon_b)
    g = np.array([np.nan if v is None else v for v in profile(e.lat_a, e.lon_a, e.lat_b, e.lon_b)], float)
    if len(g) < 2 or d <= 0:
        return {}
    if top_a is None or top_b is None:  # ends not given: ground + the rig height (1.5 m + CHM / 4)
        if np.isnan(g[[0, -1]]).any():
            return {}
        ra, rb = anchors.rig_height([e.lat_a, e.lat_b], [e.lon_a, e.lon_b], g[[0, -1]])
        top_a = g[0] + ra if top_a is None else top_a
        top_b = g[-1] + rb if top_b is None else top_b
    f = np.linspace(0, 1, len(g))
    pts = np.array(_interpolate(e.lat_a, e.lon_a, e.lat_b, e.lon_b, len(g)))
    dsm = anchors.dsm_along(pts[:, 0], pts[:, 1])
    known = np.isfinite(dsm)
    surf = merge_surface(g, dsm)
    if known.any():  # a crown is wider than a sample: the highest within 1 m
        surf = np.nanmax(np.lib.stride_tricks.sliding_window_view(np.pad(surf, 2, mode="edge"), 5), axis=1)
    free = top_a + (top_b - top_a) * f - surf
    S = float(anchors.isa_sag(np.array([d]), np.array([top_b - top_a]), dict(line.model_dump(), ea_n=_stiffness(line), leash_m=leash_m))[0])
    if not np.isfinite(S):
        return {}
    t, step, half = f * d, d / (len(g) - 1), d / 2
    sag = S * 4 * f * (1 - f)
    need = np.full_like(f, max_drop_m) if max_drop_m is not None else 2 * leash_m + sag
    # Each end's own crown, as find_pairs' _crown: max(CROWN_R, rig - RIG_BASE) = max(3 m, CHM / 4)
    ca, cb = (max(anchors.CROWN_R, float(np.nan_to_num(top - g0 - anchors.RIG_BASE))) for top, g0 in ((top_a, g[0]), (top_b, g[-1])))
    inner = (t > ca) & (t < d - cb)
    if not np.isfinite(free[inner]).any():
        return {}
    touch = bool(((free < anchors.CLEAR_MIN) & inner).any())

    def zones(need):
        fail = ~(free >= need)  # no data: fails
        za = float(np.max(np.where(fail & (t < half), np.minimum(t + step, half), 0)))
        zb = float(np.max(np.where(fail & (t >= half), d - np.maximum(t - step, half), 0)))
        return za, zb, not touch and za + zb <= fail_frac * d

    za, zb, ok = zones(need)
    passing = (t >= za) & (t <= d - zb)
    out = {"isa_need_m": round(float(need.max()), 1), "isa_free_m": round(float(np.nanmin(free[passing])), 1) if passing.any() else None,
           "isa_ok": ok, "isa_surface": "dsm" if known.any() else "ground", "isa_fail_m": [round(za, 1), round(zb, 1)]}
    if max_drop_m is None:
        std = 2 * (anchors.ISA_LEASH_M + sag)
        out |= {"isa_std_need_m": round(float(std.max()), 1), "isa_std_ok": zones(std)[2]}
    return out


@app.get("/isa")
async def get_isa(
    line: Line,
    e: Ends,
    leash_m: float = Query(default=LEASH_M, ge=0, le=5),
    max_drop_m: float | None = Query(default=None, ge=0, le=500),
    top_a_m: float | None = None,  # the ends' absolute heights (a finder line's anchors); else ground + rig
    top_b_m: float | None = None,
    fail_pct: float = Query(default=anchors.FAIL_FRAC * 100, ge=0, le=45),  # the fall test may fail on this % of the line, at the ends
):
    """Fall verdict of one line, kept whatever it says (the selected line, a line by hand):
    a search drops the failing lines, this only reports. See `_isa_verdict`."""
    return await asyncio.get_running_loop().run_in_executor(None, _isa_verdict, line, e, leash_m, max_drop_m, top_a_m, top_b_m, fail_pct / 100)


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
            pairs = await loop.run_in_executor(None, _may_be_high, pairs, min_height_m)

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
    """The scan settings: the corridor and the reach change the cached march (a new one
    per tile). The surface is always the DSM (tree tops and roofs): the UI's Surface
    pill only switches the 3D map."""
    clearance_m: float = Field(1.5, ge=0, le=10)              # corridor half-width of the take-off march
    reach_m: float = Field(anchors.REACH_DEFAULT[0], ge=0, le=anchors.REACH_M)  # max distance to the nearest path...
    reach_dz: float = Field(anchors.REACH_DEFAULT[1], ge=0, le=5000)            # ...and height difference to it
    # The searched area: heat, anchors, lines and warm-up stay inside it. A box
    # "west,south,east,north", or a ring "lon,lat;lon,lat;..." (pin + radius, freehand)
    area: str | None = Field(None, max_length=6000,
                             pattern=r"^(-?[\d.]+(,-?[\d.]+){3}|(-?[\d.]+,-?[\d.]+;){2,}-?[\d.]+,-?[\d.]+)$")

    @property
    def reach(self):
        return self.reach_m, self.reach_dz

    @property
    def surface(self):
        """The top surface of the clean and drop tests and of the lines: the DSM only, for now."""
        return "dsm"

    @property
    def wsen(self):
        """The area for anchors.area_poly: a (west, south, east, north) box or a polygon."""
        if not self.area:
            return None
        if ";" not in self.area:
            return tuple(map(float, self.area.split(",")))
        return Polygon([tuple(map(float, pt.split(","))) for pt in self.area.split(";")])


AnchorRules = Annotated[AnchorParams, Query()]


class FallParams(BaseModel):
    """The fall rules (anchors.fall_rules, find_pairs), applied live on the cached march:
    the fall test may fail on fail_pct % of a line, at its ends only."""
    leash_m: float = Field(LEASH_M, ge=0, le=5)          # need = 2 leash + sag (rig from `line`)...
    max_drop_m: float | None = Field(None, ge=0, le=500)  # ...or this, as given
    fail_pct: float = Field(anchors.FAIL_FRAC * 100, ge=0, le=45)
    min_m: float = Field(15, ge=1, le=4000)              # line length range (the anchors use its mean)
    max_m: float = Field(50, ge=1, le=4000)

    def isa(self, line: LineParams) -> dict:
        """The rule dict of anchors.fall_rules / find_pairs."""
        return dict(line.model_dump(), ea_n=_stiffness(line), leash_m=self.leash_m, max_drop_m=self.max_drop_m,
                    fail_frac=self.fail_pct / 100)

    @property
    def lengths(self):
        return self.min_m, self.max_m


FallRules = Annotated[FallParams, Query()]


@app.get("/anchors/heat/{z}/{x}/{y}.png")
def anchor_heat(z: int, x: int, y: int, p: AnchorRules, f: FallRules, line: Line):
    """Heat map tile (sync: FastAPI runs it in its thread pool). From zoom
    anchors.HEAT_COMPUTE_Z it prepares the missing 500 m tiles; below, cached only."""
    png = anchors.heat_tile(z, x, y, anchors.fall_rules(f.isa(line), f.lengths), p.clearance_m, p.reach, p.surface, p.wsen)
    return Response(png or _EMPTY_PNG, media_type="image/png")


@app.get("/anchors/warm")
def anchor_warm(bbox: Bbox, p: AnchorRules):
    """Queue the tiles around the view for background preparation (returns at once)."""
    return {"queued": anchors.warm(bbox.south, bbox.west, bbox.north, bbox.east, p.clearance_m, p.surface, p.wsen, p.reach)}


@app.get("/anchors/view")
def anchor_view(
    bbox: Bbox,
    p: AnchorRules,
    f: FallRules,
    line: Line,
    min_slope: float = Query(default=0, ge=0, le=90),    # line angle range (between the rig points)
    max_slope: float = Query(default=90, ge=0, le=90),
    lines: bool = True,
):
    """Anchors and lines of a map view (per 0.02° area cell in the UI), from the cached tiles."""
    if f.min_m >= f.max_m or min_slope > max_slope:
        raise HTTPException(400, "min_m must be less than max_m, min_slope not more than max_slope")
    if max(haversine_m(bbox.south, bbox.west, bbox.north, bbox.west),
           haversine_m(bbox.south, bbox.west, bbox.south, bbox.east)) > 12000:
        raise HTTPException(400, "View too large for anchors: zoom in (max 12 km per side)")
    t0 = time.perf_counter()
    pts, lns, hulls, pending = anchors.view(bbox.south, bbox.west, bbox.north, bbox.east, p.clearance_m, f.lengths,
                                     (min_slope, max_slope), lines, p.reach, p.surface, p.wsen, isa=f.isa(line))
    print(f"ANCHORS view {len(pts['features'])} anchors, {len(lns['features'])} lines in {time.perf_counter() - t0:.1f}s"
          + (f", {pending} tile(s) DTM until the DSM is in" if pending else ""), flush=True)
    return {"anchors": pts, "lines": lns, "hulls": hulls, "dsm_pending": pending,
            "outside": not areas.covers_wgs(bbox.west, bbox.south, bbox.east, bbox.north)}


class DataArea(BaseModel):
    """An area as a lon/lat ring (the UI's view, pin + radius, or free drawing)."""
    area: list[tuple[float, float]] = Field(min_length=3, max_length=2000)


@app.post("/anchors/data")
def anchor_data(body: DataArea, p: AnchorRules):
    """What the area misses (OSM region, DTM/DSM sheets, prepared tiles) and a rough
    download size and time: the UI offers to download it in advance."""
    try:
        return prefetch.status(body.area, p.clearance_m, p.surface, p.reach)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/anchors/prefetch")
def anchor_prefetch(body: DataArea, p: AnchorRules, osm: bool = True, tiles: bool = True):
    """The Highline Search job: fetch and prepare the area in the background, nearest
    the centre first (one job at a time: this one replaces a running one)."""
    try:
        prefetch.start(body.area, p.clearance_m, p.surface, osm, tiles, p.reach)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return prefetch.job()


@app.get("/anchors/coverage/{z}/{x}/{y}.png")
def anchor_coverage(z: int, x: int, y: int, p: AnchorRules):
    """What the server has per 500 m tile (prefetch.cell_state), from zoom 11."""
    png = prefetch.coverage_tile(z, x, y, p.clearance_m, p.surface, p.reach)
    return Response(png or _EMPTY_PNG, media_type="image/png")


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
