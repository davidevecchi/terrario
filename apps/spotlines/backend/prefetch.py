"""The Highline Search job: fetch and prepare what the anchor finder needs for an
area -- the OSM region extract, then tile by tile (nearest the centre first, so
results show while the rest loads) the PAT DTM and DSM sheets and the prepared
500 m tile. The area is a lon/lat ring. One job at a time, in a background
thread: a new job stops the previous one. The UI polls status() and job();
coverage_tile() shows per 500 m tile what the server has."""
from __future__ import annotations

import math
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely
from rasterio.warp import transform

from mapengine import dem, osm

from . import anchors, areas, osm_local

SHEET_MB = 8          # one PAT sheet download (ASCII grid); ~1 MB on disk after conversion
SHEETS_PER_MIN = 4    # measured 1-5 min per sheet on the PAT server, 8 connections at a time
TILE_S = 1.4          # s per prepared tile with the process pool (take-off march, 6 processes: 16 tiles in 22 s, 2026-12-01)
REGION_MIN = 3        # min to download and filter one OSM region (~600 MB)
SHEETS = {"dtm": (dem.PAT05_URL, "pat05"), "dsm": (dem.PAT05_DSM_URL, "pat05_dsm")}
MAX_KM2 = 100         # largest area of one job (~400 tiles, ~800 sheets with the DSM)


def area_utm(ring):
    """A lon/lat ring as a valid UTM polygon; ValueError if empty or too large."""
    if len(ring) < 3:
        raise ValueError("The area needs at least 3 points")
    g = areas.to_utm(ring)
    if g.is_empty:
        raise ValueError("The area is empty")
    if g.area > MAX_KM2 * 1e6:
        raise ValueError(f"The area is {g.area / 1e6:.0f} km²: at most {MAX_KM2} km² at a time")
    return g


def _cells(g):
    """The 500 m UTM cells (tiles and PAT sheets share this grid) that touch g."""
    keys = anchors.tiles_for(*g.bounds)
    m = anchors.TILE_M
    boxes = shapely.box(*(([k[0] * m for k in keys], [k[1] * m for k in keys],
                           [(k[0] + 1) * m for k in keys], [(k[1] + 1) * m for k in keys])))
    return [k for k, hit in zip(keys, shapely.intersects(boxes, g)) if hit]


def _missing_sheets(g, subdir):
    """(missing keys, total) of the PAT sheets under g (only those in the PAT extent)."""
    x0, y0, x1, y1 = dem.PAT_EXTENT
    keys = [k for k in _cells(g) if k[0] * 500 < x1 and (k[0] + 1) * 500 > x0 and k[1] * 500 < y1 and (k[1] + 1) * 500 > y0]
    d = dem.CACHE_DIR / subdir
    return [k for k in keys if not (d / f"{k[0]}_{k[1]}.tif").exists()
            and not (d / f"{k[0]}_{k[1]}.missing").exists()], len(keys)


def _missing_tiles(g, clearance, surface, reach):
    keys = _cells(g)
    k = lambda t: anchors.tile_key(t[0], t[1], clearance, surface, reach)
    return [t for t in keys if k(t) not in anchors._tiles and not anchors._tile_path(k(t)).exists()], len(keys)


def _regions(ring):
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    return osm.regions_for_bbox(min(lats), min(lons), max(lats), max(lons))


def status(ring, clearance, surface, reach=anchors.REACH_DEFAULT):
    """What is missing for the area, and a rough download size and time."""
    g = area_utm(ring)
    sheet_area = g.buffer(anchors.MARCH_PAD)  # a tile reads MARCH_PAD around itself
    regions = _regions(ring)
    osm_missing = [r for r in regions if osm.region_path(r, download_missing=False) is None]
    dtm, dtm_n = _missing_sheets(sheet_area, "pat05")
    dsm, dsm_n = _missing_sheets(sheet_area, "pat05_dsm") if surface == "dsm" else ([], 0)
    tiles, tiles_n = _missing_tiles(g, clearance, surface, reach)
    sheets = len(dtm) + len(dsm)
    return {
        "km2": round(g.area / 1e6, 1), "in_areas": areas.inside(g),
        "osm_regions": regions, "osm_missing": osm_missing,
        "dtm": [len(dtm), dtm_n], "dsm": [len(dsm), dsm_n], "tiles": [len(tiles), tiles_n],
        "download_mb": sheets * SHEET_MB + 600 * len(osm_missing),
        "minutes": round(sheets / SHEETS_PER_MIN + len(tiles) * TILE_S / 60 + REGION_MIN * len(osm_missing), 1),
        "parts": {"osm": REGION_MIN * len(osm_missing), "dtm": round(len(dtm) / SHEETS_PER_MIN, 2),
                  "dsm": round(len(dsm) / SHEETS_PER_MIN, 2), "tiles": round(len(tiles) * TILE_S / 60, 2)},
    }


_job: dict = {"state": "idle"}  # idle | running | done | cancelled | error; "cancel": its Event
_lock = threading.Lock()


def job():
    return {k: v for k, v in _job.items() if k != "cancel"}


def cancel():
    if "cancel" in _job:
        _job["cancel"].set()


def start(ring, clearance, surface, get_osm=True, tiles=True, reach=anchors.REACH_DEFAULT):
    """Start the job for an area; a running one stops (after its tiles in progress).
    ValueError: a bad area."""
    global _job
    g = area_utm(ring)
    with _lock:
        cancel()
        _job = {"state": "running", "stage": "starting", "done": 0, "total": 0, "error": None,
                "km2": round(g.area / 1e6, 1), "surface": surface, "cancel": threading.Event()}
        job_ = _job
    areas.add(ring, round(g.area / 1e6, 1))  # from now the app works in full here
    threading.Thread(target=_run, args=(job_, ring, g, clearance, surface, get_osm, tiles, reach),
                     name="anchor-prefetch", daemon=True).start()


def _stage(job_, name, items, fn, workers):
    """Run fn on each item in a pool; count them in the job; stop early on cancel."""
    job_.update(stage=name, done=0, total=len(items))
    def one(item):
        if job_["cancel"].is_set():
            return
        fn(item)
        with _lock:
            job_["done"] += 1
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, items))


def _run(job_, ring, g, clearance, surface, get_osm, tiles, reach):
    try:
        if get_osm:
            regions = [r for r in _regions(ring) if osm.region_path(r, download_missing=False) is None]
            _stage(job_, "OSM region extract", regions, osm_local.setup, 1)
        pad = anchors.MARCH_PAD  # a tile reads MARCH_PAD around itself
        subdirs = [SHEETS[s] for s in (("dtm", "dsm") if surface == "dsm" else ("dtm",))]
        cx, cy = g.centroid.x, g.centroid.y
        m = anchors.TILE_M
        keys = sorted(_cells(g), key=lambda k: math.hypot((k[0] + 0.5) * m - cx, (k[1] + 0.5) * m - cy))

        def one(t):  # its sheets (shared ones are downloaded once: dem locks them), then the tile
            box = shapely.box(t[0] * m, t[1] * m, (t[0] + 1) * m, (t[1] + 1) * m).buffer(pad)
            for url, subdir in subdirs:
                for k in _missing_sheets(box, subdir)[0]:
                    dem.pat05_sheet(k, True, url, subdir)
            if tiles:
                anchors.get_tile(*t, clearance, surface=surface, reach=reach)
        _stage(job_, "tiles", keys, one, 8)  # 8 sheet downloads at a time, as the PAT server allows
        job_["state"] = "cancelled" if job_["cancel"].is_set() else "done"
    except Exception as exc:
        job_.update(state="error", error=str(exc))
        print(f"anchor prefetch failed: {exc}", flush=True)


# Coverage map: per 500 m tile, what the server has for the current corridor / surface / reach.
COVER_RGBA = {"ready": (79, 138, 99, 120), "data": (117, 146, 153, 110),
              "fetch": (211, 154, 51, 110), "coarse": (168, 162, 158, 90)}
COVER_MIN_Z = 11


def cell_state(tx, ty, clearance, surface, reach=anchors.REACH_DEFAULT):
    """ready: tile prepared; data: its sheets on disk; fetch: sheets to download;
    coarse: no PAT LiDAR here (outside the extent, or the server lacks the sheet)."""
    key = anchors.tile_key(tx, ty, clearance, surface, reach)
    if key in anchors._tiles or anchors._tile_path(key).exists():
        return "ready"
    x0, y0, x1, y1 = dem.PAT_EXTENT
    m = anchors.TILE_M
    if not (tx * m < x1 and (tx + 1) * m > x0 and ty * m < y1 and (ty + 1) * m > y0):
        return "coarse"
    dtm = dem.CACHE_DIR / "pat05" / f"{tx}_{ty}"
    if dtm.with_suffix(".missing").exists():
        return "coarse"
    if not dtm.with_suffix(".tif").exists():
        return "fetch"
    dsm = dem.CACHE_DIR / "pat05_dsm" / f"{tx}_{ty}"
    if surface == "dsm" and not dsm.with_suffix(".tif").exists() and not dsm.with_suffix(".missing").exists():
        return "fetch"
    return "data"


def coverage_tile(z, x, y, clearance, surface, reach=anchors.REACH_DEFAULT):
    """PNG (256 px, EPSG:3857) of cell_state per 500 m tile, or None below COVER_MIN_Z."""
    if z < COVER_MIN_Z:
        return None
    x0, y0, x1, y1 = dem.tile_bounds(z, x, y)
    c = (np.arange(256) + 0.5) / 256
    mx, my = np.meshgrid(x0 + c * (x1 - x0), y1 - c * (y1 - y0))
    ux, uy = transform("EPSG:3857", anchors.UTM, mx.ravel(), my.ravel())
    cells = np.floor(np.stack([ux, uy], 1) / anchors.TILE_M).astype(np.int64)
    keys, inv = np.unique(cells, axis=0, return_inverse=True)
    rgba = np.array([COVER_RGBA[cell_state(int(a), int(b), clearance, surface, reach)] for a, b in keys], np.uint8)
    return anchors.png(rgba[inv.ravel()].reshape(256, 256, 4))
