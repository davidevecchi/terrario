"""Download in advance what the anchor finder needs for an area: the OSM region
extract, the PAT DTM and DSM sheets, then the prepared 500 m tiles. The area is
a lon/lat ring (the UI's view, pin + radius or free drawing). One job at a time,
in a background thread; the UI polls status() and job()."""
from __future__ import annotations

import math
import threading
from concurrent.futures import ThreadPoolExecutor

import shapely

from mapengine import dem, osm

from . import anchors, areas, osm_local

SHEET_MB = 8          # one PAT sheet download (ASCII grid); ~1 MB on disk after conversion
SHEETS_PER_MIN = 4    # measured 1-5 min per sheet on the PAT server, 8 connections at a time
TILE_S = 0.6          # s per prepared tile with the process pool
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


def _missing_tiles(g, w, clearance, surface):
    keys = _cells(g)
    k = lambda t: (t[0], t[1], round(w, 1), round(clearance, 2), surface)
    return [t for t in keys if k(t) not in anchors._tiles and not anchors._tile_path(k(t)).exists()], len(keys)


def _regions(ring):
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    return osm.regions_for_bbox(min(lats), min(lons), max(lats), max(lons))


def status(ring, w, clearance, surface):
    """What is missing for the area, and a rough download size and time."""
    g = area_utm(ring)
    sheet_area = g.buffer(math.ceil(w) + 5)  # a tile reads W + 5 m around itself
    regions = _regions(ring)
    osm_missing = [r for r in regions if osm.region_path(r, download_missing=False) is None]
    dtm, dtm_n = _missing_sheets(sheet_area, "pat05")
    dsm, dsm_n = _missing_sheets(sheet_area, "pat05_dsm") if surface == "dsm" else ([], 0)
    tiles, tiles_n = _missing_tiles(g, w, clearance, surface)
    sheets = len(dtm) + len(dsm)
    return {
        "km2": round(g.area / 1e6, 1), "in_areas": areas.inside(g),
        "osm_regions": regions, "osm_missing": osm_missing,
        "dtm": [len(dtm), dtm_n], "dsm": [len(dsm), dsm_n], "tiles": [len(tiles), tiles_n],
        "download_mb": sheets * SHEET_MB + 600 * len(osm_missing),
        "minutes": round(sheets / SHEETS_PER_MIN + len(tiles) * TILE_S / 60 + REGION_MIN * len(osm_missing), 1),
    }


_job: dict = {"state": "idle"}  # idle | running | done | cancelled | error
_cancel = threading.Event()
_lock = threading.Lock()


def job():
    return dict(_job)


def cancel():
    _cancel.set()


def start(ring, w, clearance, surface, get_osm=True, tiles=True):
    """Start the download job; False if one is running already. ValueError: a bad area."""
    global _job
    g = area_utm(ring)
    with _lock:
        if _job["state"] == "running":
            return False
        _cancel.clear()
        _job = {"state": "running", "stage": "starting", "done": 0, "total": 0, "error": None,
                "km2": round(g.area / 1e6, 1), "surface": surface}
    areas.add(ring, round(g.area / 1e6, 1))  # from now the app works in full here
    threading.Thread(target=_run, args=(ring, g, w, clearance, surface, get_osm, tiles),
                     name="anchor-prefetch", daemon=True).start()
    return True


def _stage(name, items, fn, workers):
    """Run fn on each item in a pool; count them in the job; stop early on cancel."""
    _job.update(stage=name, done=0, total=len(items))
    def one(item):
        if _cancel.is_set():
            return
        fn(item)
        with _lock:
            _job["done"] += 1
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, items))


def _run(ring, g, w, clearance, surface, get_osm, tiles):
    try:
        if get_osm:
            regions = [r for r in _regions(ring) if osm.region_path(r, download_missing=False) is None]
            _stage("OSM region extract", regions, osm_local.setup, 1)
        for surf in ("dtm", "dsm") if surface == "dsm" else ("dtm",):
            url, subdir = SHEETS[surf]
            keys, _ = _missing_sheets(g.buffer(math.ceil(w) + 5), subdir)
            _stage(f"{surf.upper()} sheets", keys, lambda k: dem.pat05_sheet(k, True, url, subdir), 8)
        if tiles:
            keys, _ = _missing_tiles(g, w, clearance, surface)
            _stage("anchor tiles", keys, lambda t: anchors.get_tile(*t, w, clearance, surface=surface),
                   anchors.PROCS)
        _job["state"] = "cancelled" if _cancel.is_set() else "done"
    except Exception as exc:
        _job.update(state="error", error=str(exc))
        print(f"anchor prefetch failed: {exc}", flush=True)
