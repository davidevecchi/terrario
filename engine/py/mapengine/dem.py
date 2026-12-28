"""Composite DEM: source files, terrain-RGB tile baking, point sampling.

The browser side (engine/js/dem.js) reads what bake_area() writes: Mapbox
terrain-RGB lossless WebP tiles plus an index.json (tile list, sources used,
coverage outlines). Spotlines bakes single tiles on demand (bake_tile) and
samples heights for its line-of-sight analysis (sample_points).

Two surfaces: DTM (bare ground) and DSM (first return: tree tops, roofs). Each
is a source list tried best first -- the Trentino LiDAR (PAT) only; the DSM's
list ends with the DTM's, so the DSM is the ground where it has no sheet. Where
no LiDAR file is cached, Mapterhorn (a DTM), then the Copernicus GLO-30 base fill
whatever is left of a tile; point samples fall back to Mapterhorn's tiles. Source files are downloaded once into CACHE_ROOT/dem/<source>/
(Copernicus COGs are read in place over HTTP, only the blocks needed).
"""
import hashlib
import heapq
import inspect
import itertools
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache, partial
from io import BytesIO

import numpy as np
import rasterio
from numpy.lib.stride_tricks import sliding_window_view
from rasterio.features import rasterize
from rasterio.transform import array_bounds, from_bounds, from_origin, rowcol
from rasterio.warp import reproject, Resampling, transform, transform_bounds
from PIL import Image
from shapely.geometry import box, mapping
from shapely.ops import unary_union
from shapely.prepared import prep

from . import cache
from .cache import CACHE_ROOT

DIM = 256
MINZOOM = 12
R = 6378137.0
ORIGIN = math.pi * R
CACHE_DIR = CACHE_ROOT / "dem"
USER_AGENT = "mapengine-dem"

# ---- tile math (EPSG:3857) ----

def tile_bounds(z, x, y):
    size = 2 * ORIGIN / 2 ** z
    return (-ORIGIN + x * size, ORIGIN - (y + 1) * size, -ORIGIN + (x + 1) * size, ORIGIN - y * size)


def merc(lon, lat):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def tiles_covering(geom, z):
    size = 2 * ORIGIN / 2 ** z
    minx, miny, maxx, maxy = geom.bounds
    pg = prep(geom)
    for x in range(int((minx + ORIGIN) // size), int((maxx + ORIGIN) // size) + 1):
        for y in range(int((ORIGIN - maxy) // size), int((ORIGIN - miny) // size) + 1):
            if pg.intersects(box(*tile_bounds(z, x, y))):
                yield x, y


# ---- sources ----

def copernicus_paths(bbox):
    """Copernicus GLO-30 (DSM, 1x1 degree COGs on AWS Open Data)."""
    w, s, e, n = bbox
    for lat in range(math.floor(s), math.floor(n) + 1):
        for lon in range(math.floor(w), math.floor(e) + 1):
            ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
            name = f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
            yield f"/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"


def _fetch(url, dest, missing=None, timeout=300, types=None, log=True, stop=None, paused=None):
    """url's body (shown as a download of dest, see cache.Download), or None: an HTTP
    error (a 404 with `missing` makes that marker file, so nobody asks again), no
    connection, a Content-Type without any of `types`, or stop() turned true. paused: a
    file for the bytes of a stopped download, which the next call continues (Range)."""
    head = b""
    if paused:
        try:
            head = paused.read_bytes()
        except FileNotFoundError:
            pass
    headers = {"User-Agent": USER_AGENT} | ({"Range": f"bytes={len(head)}-"} if head else {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            if types and not any(t in r.headers.get("Content-Type", "") for t in types):
                return None
            data = cache.read(r, dest, stop, head if r.status == 206 else b"")  # 200: sent whole
        if paused:
            paused.unlink(missing_ok=True)
        return data
    except cache.Stopped as err:
        if paused:
            _write_atomic(paused, err.data)
    except urllib.error.HTTPError as err:
        if paused:  # e.g. 416: the paused bytes are no use
            paused.unlink(missing_ok=True)
        if err.code == 404 and missing:
            missing.parent.mkdir(parents=True, exist_ok=True)
            missing.touch()
            return None
        if log:
            print(f"    skipped ({err}): {url[:120]}")
    except (urllib.error.URLError, TimeoutError) as err:
        if log:
            print(f"    skipped ({err}): {url[:120]}")
    return None


def _write_atomic(dest, data):
    """dest, written whole or not at all: other threads and processes may write it at the same time."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
    part.write_bytes(data)
    part.rename(dest)


def http_get(url, dest, params=None, types=("tif", "octet-stream")):
    """Fetch url (+ query params) into dest once; None if the server sent none of the content types."""
    if dest.exists():
        return dest
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    print(f"    fetch {dest.relative_to(CACHE_ROOT)}")
    data = _fetch(url, dest, types=types)
    if data is None:
        return None
    _write_atomic(dest, data)
    return dest


def utm32_keys(bbox, size, extent):
    """size-meter EPSG:25832 grid cells touching a WGS84 bbox, clipped to extent."""
    xs, ys = transform("EPSG:4326", "EPSG:25832", [bbox[0], bbox[2], bbox[0], bbox[2]], [bbox[1], bbox[1], bbox[3], bbox[3]])
    x0, x1 = max(min(xs), extent[0]), min(max(xs), extent[2])
    y0, y1 = max(min(ys), extent[1]), min(max(ys), extent[3])
    if x0 > x1 or y0 > y1:  # equal: a single point still has its cell
        return []
    return [(tx, ty) for tx in range(int(x0 // size), int(x1 // size) + 1)
            for ty in range(int(y0 // size), int(y1 // size) + 1)]


# Provincia autonoma di Trento LiDAR DTM 2014 (+2018 flights), open data
# (CC BY 4.0): 0.5 m ESRI ASCII grids, one per 500 m sheet in EPSG:25832,
# heights in centimetres. Each ~8 MB text sheet is converted once into a ~1 MB
# float GeoTIFF; a sheet the server doesn't have (Campolongo, parts of the
# Dolomites) leaves a .missing marker so reruns don't ask again.
PAT05_URL = "https://siatservices.provincia.tn.it/stemdata/2014_lidar_dtm_asc/5h{e:04d}{n:05d}_DTM.asc"
# The same flights' first-return surface (DSM: tree tops, roofs), same sheets and
# format. Found through the STEM portal's download index (geoserver/wfs, layers
# stem:inqlid2014_*), which also lists dsm_last, a building model (dbm) and laz.
PAT05_DSM_URL = "https://siatservices.provincia.tn.it/stemdata/2014_lidar_dsmfirst_asc/5h{e:04d}{n:05d}_DSMFirst.asc"
PAT05 = {"dtm": (PAT05_URL, "pat05"), "dsm": (PAT05_DSM_URL, "pat05_dsm")}  # surface -> (url, cache subdir)


_sheet_locks: dict = {}
_sheet_wanted: dict = {}  # dest -> the `gone` checks of the requests that wait for it
_sheet_locks_lock = threading.Lock()


def sheet_state(key, surface="dtm"):
    """A raw 0.5 m sheet on disk: "tif", "missing" (the server lacks it) or None (not asked yet)."""
    dest = CACHE_DIR / PAT05[surface][1] / f"{key[0]}_{key[1]}.tif"
    return "tif" if dest.exists() else "missing" if dest.with_suffix(".missing").exists() else None


# At most SHEET_SLOTS sheet downloads at once (per process), the lowest rank first --
# the time the request that needs it came in. The browser asks for the tiles closest to
# the camera first, thus their sheets finish first, instead of all sharing the bandwidth.
SHEET_SLOTS = 8
PAUSE_S = 5  # a download pauses once no request has wanted it this long: a tile the page drops and asks for again keeps it going
_slots = threading.Condition()
_slots_used = 0
_slots_queue = []  # heap of (rank, seq)
_slots_seq = itertools.count()


@contextmanager
def _sheet_slot(rank, stop=None):
    """Raises cache.Stopped if stop() turns true while it waits (checked every second)."""
    global _slots_used
    me = (rank, next(_slots_seq))
    with _slots:
        heapq.heappush(_slots_queue, me)
        while not (_slots_used < SHEET_SLOTS and _slots_queue[0] == me):
            if stop and stop():
                _slots_queue.remove(me)
                heapq.heapify(_slots_queue)
                _slots.notify_all()
                raise cache.Stopped
            _slots.wait(1)
        heapq.heappop(_slots_queue)
        _slots_used += 1
        _slots.notify_all()  # the next in the queue may fit too
    try:
        yield
    finally:
        with _slots:
            _slots_used -= 1
            _slots.notify_all()


def pat05_sheet(key, download=True, surface="dtm", rank=None, gone=None):
    """The sheet's GeoTIFF (surface "dtm" or "dsm"), downloaded once. Callers that ask
    for the same sheet at the same time (warm-up, requests, a prefetch job) wait for one
    download. rank: see _sheet_slot (None: now). gone: the caller's "nobody waits for me
    now" check (None: always wanted); once every caller of a sheet is gone for PAUSE_S,
    its download pauses (None returned), and the next call resumes it."""
    tx, ty = key
    url_fmt, subdir = PAT05[surface]
    dest = CACHE_DIR / subdir / f"{tx}_{ty}.tif"
    missing = dest.with_suffix(".missing")
    if dest.exists():
        return dest
    if missing.exists() or not download:
        return None
    with _sheet_locks_lock:
        lock = _sheet_locks.setdefault(dest, threading.Lock())
        wanted = _sheet_wanted.setdefault(dest, [])
        wanted.append(gone)

    since = None  # when the last caller went

    def stop():
        nonlocal since
        with _sheet_locks_lock:
            if not all(g is not None and g() for g in wanted):
                since = None
                return False
        since = since or time.monotonic()
        return time.monotonic() - since >= PAUSE_S

    try:
        while not lock.acquire(timeout=1):
            if gone is not None and gone():
                return None
        try:
            if dest.exists():  # another thread got it meanwhile
                return dest
            with _sheet_slot(time.monotonic() if rank is None else rank, stop):
                return _download_sheet(tx, ty, dest, missing, url_fmt, stop)
        except cache.Stopped:
            return None
        finally:
            lock.release()
    finally:
        with _sheet_locks_lock:
            wanted.remove(gone)
            if not wanted:
                del _sheet_wanted[dest]


def _download_sheet(tx, ty, dest, missing, url_fmt, stop=None):
    data = _fetch(url_fmt.format(e=tx * 5, n=ty * 5), dest, missing,  # sheet name = SW corner in hectometres
                  stop=stop, paused=dest.with_suffix(".paused"))
    if data is None:
        return None
    lines = data.decode("ascii").split("\n", 6)
    header = {k.lower(): float(v) for k, v in (line.split() for line in lines[:6])}
    rows, cols, cell = int(header["nrows"]), int(header["ncols"]), header["cellsize"]
    heights = np.array(lines[6].split(), dtype=np.float32).reshape(rows, cols)
    west = header["xllcenter"] - cell / 2
    north = header["yllcenter"] - cell / 2 + rows * cell
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")  # another process may write the same sheet
    with rasterio.open(part, "w", driver="GTiff", width=cols, height=rows, count=1, dtype="float32",
                       crs="EPSG:25832", transform=from_origin(west, north, cell, cell), nodata=header["nodata_value"],
                       compress="deflate", predictor=3, tiled=True) as ds:
        ds.write(heights, 1)
    part.rename(dest)
    return dest


def pat05_paths(bbox, download=True):
    for key in utm32_keys(bbox, 500, PAT_EXTENT):
        path = pat05_sheet(key, download)
        if path:
            yield str(path)


def _prefetch(bboxes, size, have, fetch, label, max_new, gone=None):
    """Download, 8 at a time, the size-meter PAT files over bboxes that have(key) says
    are not asked yet (None; else "tif", or "missing": the server lacks it) -- none if
    they are more than max_new; none started once gone() is true. Returns where the
    files still lack, for the next source: a WGS84 point bbox at each such file's
    centre. ponytail: points suit the PAT grids (500 m sheets nest in 1 km cells);
    send boxes if a finer fallback grid ever comes."""
    keys = sorted({k for bbox in bboxes for k in utm32_keys(bbox, size, PAT_EXTENT)})
    todo = [k for k in keys if have(k) is None]
    if todo and max_new is not None and len(todo) > max_new:
        print(f"  {label}: {len(todo)} file(s) missing, over the {max_new} limit -- not downloading")
    elif todo:
        if max_new is None:  # a batch job; a page's tile requests show in its Settings instead
            print(f"  {label}: {len(keys)} file(s) of {size} m, {len(todo)} to download")
        with ThreadPoolExecutor(8) as pool:
            for i, _ in enumerate(pool.map(lambda k: None if gone and gone() else fetch(k), todo), 1):
                if i % 100 == 0:
                    print(f"    {i}/{len(todo)} files")
    lack = [k for k in keys if have(k) != "tif"]
    if not lack:
        return []
    lons, lats = transform("EPSG:25832", "EPSG:4326", [(tx + 0.5) * size for tx, _ in lack], [(ty + 0.5) * size for _, ty in lack])
    return [(lon, lat, lon, lat) for lon, lat in zip(lons, lats)]


def pat05_prefetch(bboxes, max_new=None, surface="dtm", gone=None, rank=None):
    """~8 MB per sheet; the whole call shares one rank (see _sheet_slot; None: now)."""
    rank = time.monotonic() if rank is None else rank
    return _prefetch(bboxes, 500, partial(sheet_state, surface=surface), partial(pat05_sheet, surface=surface, rank=rank, gone=gone),
                     f"PAT 0.5 m {surface}", max_new, gone)


pat05_dsm_prefetch = partial(pat05_prefetch, surface="dsm")


# ---- PAT DSM (first return: tree tops, roofs), optionally despiked ----
#
# First returns also hit overhead wires: thin ridges 10-20 m over the ground. An
# app that knows where its wires are sets DSM_WIRES = fn(utm_bounds) -> [UTM
# LineString]; each sheet is then despiked once (the pixels within DESPIKE_M of a
# wire become the median of the 2 * DESPIKE_M square around them) and cached in a
# folder named after the filter's and the hook's code. Without the hook the raw
# sheets are read. Callers read through dsm_paths only.
DSM_WIRES = None
DESPIKE_M = 8.0  # band half-width and window half-side
DESPIKE_PCT = 50  # the median


def despike(a, tf, lines, nodata=None, radius=DESPIKE_M):
    """a (float32 grid, affine tf) with the pixels within `radius` m of the
    LineStrings `lines` (a's CRS) replaced by the DESPIKE_PCT percentile of the
    2 * radius square around them. Only the band pixels are computed (~0.1 s per
    wire on a 1000 px sheet; a full percentile_filter is ~8 s)."""
    if not lines:
        return a
    res = abs(tf.a)
    mask = rasterize([(ln.buffer(radius), 1) for ln in lines], a.shape, transform=tf,
                     dtype="uint8", all_touched=True).astype(bool)
    r = int(round(radius / res))
    bad = ~np.isfinite(a) if nodata is None else (~np.isfinite(a) | (a == nodata))
    # ponytail: nodata counts as +inf (a high value), so it lifts the percentile a little
    # near sheet holes; per-window valid counts if that matters.
    win = sliding_window_view(np.pad(np.where(bad, np.inf, a), r, mode="edge"), (2 * r + 1,) * 2)
    iy, ix = np.nonzero(mask & ~bad)
    n = (2 * r + 1) ** 2
    k = n * DESPIKE_PCT // 100
    out = a.copy()
    for s in range(0, len(iy), 4096):  # chunks: 4096 windows of 33 x 33 floats = 18 MB
        y, x = iy[s:s + 4096], ix[s:s + 4096]
        v = np.partition(win[y, x].reshape(-1, n), k, axis=1)[:, k]
        out[y, x] = np.where(np.isfinite(v), v, a[y, x])
    return out


def dsm_version():
    """"raw", or a hash of the despike filter and the wire hook: names the cleaned sheets' folder."""
    if DSM_WIRES is None:
        return "raw"
    src = inspect.getsource(despike) + inspect.getsource(DSM_WIRES) + repr((DESPIKE_M, DESPIKE_PCT))
    return hashlib.sha1(src.encode()).hexdigest()[:8]


def dsm_sheet(key, download=True):
    """The DSM sheet to read: raw, or its despiked copy (built on first use); None without the raw sheet."""
    raw = pat05_sheet(key, download, "dsm")
    if not raw or DSM_WIRES is None:
        return raw
    dest = CACHE_DIR / f"pat05_dsm_clean_{dsm_version()}" / f"{key[0]}_{key[1]}.tif"
    if dest.exists():
        return dest
    with rasterio.open(raw) as ds:
        prof, a = ds.profile, ds.read(1)
        x0, y0, x1, y1 = ds.bounds
        try:
            lines = DSM_WIRES((x0 - DESPIKE_M, y0 - DESPIKE_M, x1 + DESPIKE_M, y1 + DESPIKE_M))
        except Exception as err:  # no wires now: the raw sheet, not cached, so the next read tries again
            print(f"    despike: no wires for sheet {key} ({err}), raw sheet used", flush=True)
            return raw
        a = despike(a, ds.transform, lines, ds.nodata)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
    with rasterio.open(part, "w", **prof) as out:
        out.write(a, 1)
    part.rename(dest)
    return dest


def dsm_paths(bbox, download=True):
    for key in utm32_keys(bbox, 500, PAT_EXTENT):
        path = dsm_sheet(key, download)
        if path:
            yield str(path)


# Same DTM through the province's ArcGIS ImageServer: only whole meters
# (native S32), as 1 km cells -- kept as the gap filler for missing sheets.
PAT_URL = "https://geoservices.provincia.tn.it/agol/rest/services/raster/DTM/ImageServer/exportImage"
PAT_EXTENT = (611989.0, 5057990.0, 732009.0, 5158010.0)


def pat_cell(key, download=True):
    tx, ty = key
    x0, y0 = tx * 1000, ty * 1000
    dest = CACHE_DIR / "pat" / f"{tx}_{ty}.tif"
    if not download:
        return dest if dest.exists() else None
    return http_get(PAT_URL, dest, {
        "bbox": f"{x0},{y0},{x0 + 1000},{y0 + 1000}", "bboxSR": 25832, "imageSR": 25832,
        "size": "1000,1000", "format": "tiff", "pixelType": "S16", "compression": "LZ77",
        "interpolation": "RSP_NearestNeighbor", "noData": -9999, "f": "image",
    })


def pat_paths(bbox, download=True):
    for key in utm32_keys(bbox, 1000, PAT_EXTENT):
        path = pat_cell(key, download)
        if path:
            yield str(path)


def pat_prefetch(bboxes, max_new=None, gone=None, rank=None):
    """~10 s per cell server-side. rank: unused (no download slots here)."""
    return _prefetch(bboxes, 1000, lambda k: "tif" if pat_cell(k, download=False) else None, pat_cell,
                     "PAT 1 m", max_new, gone)


# Best first, per surface. Each: name, resolution (label), attribution (HTML, shown in the
# map's attribution), color (coverage outline), bbox (WGS84 w,s,e,n quick
# filter), paths(bbox, download) -> GDAL-openable paths of the files touching
# bbox (download=False: only what's already cached), and optionally
# prefetch(bboxes, max_new) to download a whole area in parallel, and
# interactive_max: how many new files prefetch_bbox may download for one
# request (the PAT sheet server gives ~140 KB/s per connection, ~1 min per
# 8 MB sheet).
DTM = [
    {"name": "TN LiDAR (PAT)", "resolution": "0.5 m", "color": "#e53935",
     "attribution": "DTM &copy; Provincia autonoma di Trento (CC BY 4.0)",
     "bbox": (10.4, 45.6, 12.0, 46.6), "paths": pat05_paths, "prefetch": pat05_prefetch, "interactive_max": 40},
    {"name": "TN LiDAR (PAT, 1 m integer)", "resolution": "1 m", "color": "#fb8c00",
     "attribution": "DTM &copy; Provincia autonoma di Trento (CC BY 4.0)",
     "bbox": (10.4, 45.6, 12.0, 46.6), "paths": pat_paths, "prefetch": pat_prefetch, "interactive_max": 150},
]
# The DSM where its sheets are cached, the ground (DTM) elsewhere.
DSM_LIDAR = {"name": "TN LiDAR DSM (PAT)", "resolution": "0.5 m", "color": "#2e7d32",
             "attribution": "DSM &copy; Provincia autonoma di Trento (CC BY 4.0)",
             "bbox": (10.4, 45.6, 12.0, 46.6), "paths": dsm_paths, "prefetch": pat05_dsm_prefetch, "interactive_max": 9}
DSM = [DSM_LIDAR] + DTM
SURFACES = {"dtm": DTM, "dsm": DSM}
# What prefetch_bbox downloads per surface: the DSM's own sheets only, thus a page that
# shows the DSM never waits for DTM sheets (its gaps take the DTM already cached, else Mapterhorn).
DOWNLOADS = {"dtm": DTM, "dsm": [DSM_LIDAR]}
# How a surface is enlarged past its data (display tiles finer than 0.5 m). The
# DSM: a cubic B-spline, round tree crowns, heights moved by ~0.2 m (median), tops
# ~0.7 m lower; an interpolating cubic (exact at the raw points) was measured
# pointier than bilinear: the spikes are in the data, so a curve through them
# keeps them and overshoots.
UPSAMPLE = {"dtm": Resampling.bilinear, "dsm": Resampling.cubic_spline}


# ---- rendering ----

_local = threading.local()  # GDAL handles aren't thread-safe: one cache per thread


def open_ds(path):
    cache = _local.__dict__.setdefault("datasets", {})
    if path not in cache:
        try:
            cache[path] = rasterio.open(path)
        except rasterio.errors.RasterioIOError:
            cache[path] = None  # e.g. an ocean Copernicus cell that doesn't exist
    return cache[path]


def warp_fill(dst, paths, bounds, upsample=Resampling.bilinear):
    """Warp every dataset in `paths` into the still-NaN pixels of dst.
    upsample: how data coarser than the tile is enlarged (cubic: an interpolating
    spline, smooth between the source points and exact at them)."""
    filled = False
    lat = math.degrees(math.atan(math.sinh((bounds[1] + bounds[3]) / 2 / R)))
    dst_m = (bounds[2] - bounds[0]) / DIM * math.cos(math.radians(lat))
    for path in paths:
        ds = open_ds(path)
        if ds is None:
            continue
        # Average when shrinking finer data (0.5 m LiDAR into ~0.8 m pixels),
        # so slope isn't aliased; bilinear when enlarging coarser data.
        src_m = ds.res[0] * (111_000 if ds.crs.is_geographic else 1)
        filled |= warp_into(dst, rasterio.band(ds, 1), ds.nodata, from_bounds(*bounds, DIM, DIM), "EPSG:3857",
                            Resampling.average if src_m < dst_m else upsample)
        if not np.isnan(dst).any():
            break
    return filled


def render(z, x, y, sources, download=True, upsample=Resampling.bilinear):
    """Heights for one tile and the names of the high-res sources in it (None if none)."""
    bounds = tile_bounds(z, x, y)
    bbox = transform_bounds("EPSG:3857", "EPSG:4326", *bounds)
    h = np.full((DIM, DIM), np.nan, dtype=np.float32)
    used = []
    for src in sources:
        w, s, e, n = src["bbox"]
        if bbox[2] < w or bbox[0] > e or bbox[3] < s or bbox[1] > n:
            continue
        if warp_fill(h, list(src["paths"](bbox, download)), bounds, upsample):
            used.append(src["name"])
        if not np.isnan(h).any():
            break
    if not used:
        return None, used
    fill_base(h, z, x, y)
    return h, used


def warp_into(dst, source, nodata, dst_transform, dst_crs, resampling, **src):
    """Warp `source` (a rasterio band, or an array with src_transform/src_crs) into
    the still-NaN pixels of dst; True if it filled any."""
    tmp = np.full_like(dst, np.nan)
    reproject(source=source, destination=tmp, src_nodata=nodata, dst_nodata=np.nan,
              dst_transform=dst_transform, dst_crs=dst_crs, resampling=resampling, **src)
    # Some DTMs mark nodata with a huge negative instead of a nodata tag.
    tmp[(tmp < -1000) | (tmp > 9000)] = np.nan
    hole = np.isnan(dst) & ~np.isnan(tmp)
    dst[hole] = tmp[hole]
    return bool(hole.any())


def lidar_grid(shape, dst_transform, dst_crs, sources, resampling=Resampling.bilinear):
    """Heights on a grid from the cached files of `sources` only (no download, no
    fallback): NaN where none covers a pixel."""
    wsen = transform_bounds(dst_crs, "EPSG:4326", *array_bounds(*shape, dst_transform))
    z = np.full(shape, np.nan, np.float32)
    for src in sources:
        for path in src["paths"](wsen, False):
            ds = open_ds(path)
            if ds is not None:
                warp_into(z, rasterio.band(ds, 1), ds.nodata, dst_transform, dst_crs, resampling)
    return z


def fill_base(h, z, x, y):
    """Fill the NaN pixels of tile (z, x, y) from Mapterhorn -- a DTM that matches
    the LiDAR and is what the browser shows past the baked tiles, so zooming
    doesn't swap surfaces -- or Copernicus if it's unreachable. Copernicus is a
    DSM: as a fill it sat ~8 m (up to 40 m) above the ground, on tree tops."""
    if not np.isnan(h).any():
        return
    for k in range(1, 6):  # k levels up; at k=1 a 512 px tile holds this one at 256 px
        t = _mapterhorn_tile(z - k, x >> k, y >> k)
        if t is not None:
            n, m = 512 >> k, (1 << k) - 1
            crop = t[(y & m) * n:((y & m) + 1) * n, (x & m) * n:((x & m) + 1) * n]
            if n != DIM:
                crop = np.asarray(Image.fromarray(np.ascontiguousarray(crop), "F").resize((DIM, DIM), Image.BILINEAR))
            hole = np.isnan(h)
            h[hole] = crop[hole]
            break
    else:
        bounds = tile_bounds(z, x, y)
        warp_fill(h, list(copernicus_paths(transform_bounds("EPSG:3857", "EPSG:4326", *bounds))), bounds)
    h[np.isnan(h)] = 0


def base_mosaic(wsen, z=15):
    """Mapterhorn (else Copernicus) heights over a WGS84 bbox as one EPSG:3857
    array and its transform; NaN where nothing answers -- the fallback under
    lidar_grid."""
    w, s, e, n = wsen
    size = 2 * ORIGIN / 2 ** z
    (mx0, my0), (mx1, my1) = merc(w, s), merc(e, n)
    tx0, tx1 = int((mx0 + ORIGIN) // size), int((mx1 + ORIGIN) // size)
    ty0, ty1 = int((ORIGIN - my1) // size), int((ORIGIN - my0) // size)
    m = np.empty(((ty1 - ty0 + 1) * DIM, (tx1 - tx0 + 1) * DIM), np.float32)
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            h = np.full((DIM, DIM), np.nan, np.float32)
            fill_base(h, z, tx, ty)
            m[(ty - ty0) * DIM:(ty - ty0 + 1) * DIM, (tx - tx0) * DIM:(tx - tx0 + 1) * DIM] = h
    m[m == 0] = np.nan  # fill_base's "nothing answered"; no real 0 m ground in the Alps
    return m, from_origin(-ORIGIN + tx0 * size, ORIGIN - ty0 * size, size / DIM, size / DIM)


def downsample_children(out_dir, z, x, y, built):
    """Parent tile from its built children (2x2 mean); NaN where a child is missing."""
    h = np.full((DIM, DIM), np.nan, dtype=np.float32)
    half = DIM // 2
    for dy in (0, 1):
        for dx in (0, 1):
            key = (z + 1, 2 * x + dx, 2 * y + dy)
            if key in built:
                c = decode(tile_path(out_dir, *key))
                h[dy * half:(dy + 1) * half, dx * half:(dx + 1) * half] = c.reshape(half, 2, half, 2).mean(axis=(1, 3))
    return h


def tile_path(out_dir, z, x, y):
    return out_dir / str(z) / str(x) / f"{y}.webp"


def encode_bytes(h):
    """Heights -> Mapbox terrain-RGB lossless WebP."""
    v = np.clip(np.round((h.astype(np.float64) + 10000) * 10), 0, 2 ** 24 - 1).astype(np.uint32)
    rgb = np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], axis=-1).astype(np.uint8)
    out = BytesIO()
    Image.fromarray(rgb, "RGB").save(out, "WEBP", lossless=True, quality=100, method=4)
    return out.getvalue()


def encode(h, path):
    # Through a .part file, flushed before the rename: neither a killed bake nor
    # a power cut (seen: empty tiles) leaves a broken tile for a resumed bake to keep.
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")
    with open(part, "wb") as f:
        f.write(encode_bytes(h))
        os.fsync(f.fileno())
    part.rename(path)


def decode(path):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float64)
    return (-10000 + (rgb[..., 0] * 65536 + rgb[..., 1] * 256 + rgb[..., 2]) * 0.1).astype(np.float32)


# ---- entry points ----

def _bake_tile_to(out_dir, z, sources, resume, xy):
    """bake_area worker: render + write one tile, return the sources used (None if empty)."""
    if resume and tile_path(out_dir, z, *xy).exists():
        # Not rendered again, so the sources used aren't known (they only feed
        # the coverage outlines): as render(), best first, stopping at the
        # first source whose cached files cover the whole tile.
        # ponytail: file extents, not their nodata -- a sheet with a hole still
        # counts as covering; render the tile if the outlines must be exact.
        tile = box(*tile_bounds(z, *xy))
        bbox = transform_bounds("EPSG:3857", "EPSG:4326", *tile.bounds)
        used = []
        for src in sources:
            datasets = [ds for ds in map(open_ds, src["paths"](bbox, False)) if ds is not None]
            if not datasets:
                continue
            used.append(src["name"])
            if unary_union([box(*transform_bounds(ds.crs, "EPSG:3857", *ds.bounds)) for ds in datasets]).contains(tile):
                break
        return used
    h, used = render(z, *xy, sources)
    if h is None:
        return None
    encode(h, tile_path(out_dir, z, *xy))
    return used


def _downsample_to(out_dir, z, item):
    """bake_area worker: one parent tile from its built children, base-filled."""
    (x, y), kids = item
    h = downsample_children(out_dir, z, x, y, kids)
    fill_base(h, z, x, y)
    encode(h, tile_path(out_dir, z, x, y))


def bake_area(area, out_dir, maxzoom=17, sources=DTM, minzoom=MINZOOM, resume=False):
    """Bake every maxzoom tile touching `area` (an EPSG:3857 geometry) that has
    high-res data, then each lower zoom down to minzoom from its children, into
    out_dir/{z}/{x}/{y}.webp plus out_dir/index.json for engine/js/dem.js.
    resume: keep the maxzoom tiles already in out_dir (an interrupted bake);
    the lower zooms are always rebuilt, since they come from their children."""
    built = set()
    footprints = {s["name"]: [] for s in sources}
    todo = list(tiles_covering(area, maxzoom))
    print(f"z{maxzoom}: {len(todo)} tile(s) in area")
    _prefetch_chain([transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(maxzoom, x, y)) for x, y in todo], sources)
    # One process per core: threads stall on the GIL (measured 1.8x on 22 cores).
    with ProcessPoolExecutor() as pool:
        job = partial(_bake_tile_to, out_dir, maxzoom, sources, resume)
        for i, ((x, y), used) in enumerate(zip(todo, pool.map(job, todo, chunksize=16))):
            if used is not None:
                built.add((maxzoom, x, y))
                for name in used:
                    footprints[name].append(box(*transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(maxzoom, x, y))))
            if i % 200 == 0:
                print(f"  {i}/{len(todo)} ({len(built)} built)")

        # Lower zooms from their children; gaps (a child outside the area) via fill_base.
        for z in range(maxzoom - 1, minzoom - 1, -1):
            parents = {}
            for cz, x, y in built:
                if cz == z + 1:
                    parents.setdefault((x >> 1, y >> 1), set()).add((cz, x, y))
            list(pool.map(partial(_downsample_to, out_dir, z), parents.items(), chunksize=16))
            built.update((z, x, y) for x, y in parents)
            print(f"z{z}: {len(parents)} tile(s)")

    used_sources = [s for s in sources if footprints[s["name"]]]
    index = {
        "minzoom": minzoom,
        "maxzoom": maxzoom,
        "tiles": sorted(f"{z}/{x}/{y}" for z, x, y in built),
        "sources": [{k: s[k] for k in ("name", "resolution", "attribution", "color")} for s in used_sources],
        "coverage": {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": s["name"], "color": s["color"]},
             "geometry": mapping(unary_union(footprints[s["name"]]).simplify(0.0005))}
            for s in used_sources
        ]},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    print(f"Wrote {len(built)} tile(s) + index.json to {out_dir}")
    return index


def bake_tile(z, x, y, surface="dtm", download=False):
    """One terrain-RGB WebP tile of a surface ("dtm" or "dsm") straight from its
    sources (any zoom: finer data is area-averaged), or None where no high-res
    source has data. By default only from files already cached -- see prefetch_bbox."""
    h, _ = render(z, x, y, SURFACES[surface], download, UPSAMPLE[surface])
    return None if h is None else encode_bytes(h)


def _prefetch_chain(bboxes, sources, interactive=False, gone=None):
    """Each source's prefetch over WGS84 bboxes, best first: a fallback only where the
    sources before it lack files (and past their bbox). interactive: at most each
    source's interactive_max new files (then the cached ones and the fallbacks have to
    do). gone: see pat05_sheet. One rank for all (see _sheet_slot)."""
    rank = time.monotonic()
    for src in sources:
        if not bboxes or (gone and gone()):
            return
        if "prefetch" not in src:
            continue
        w, s, e, n = src["bbox"]
        out = [b for b in bboxes if b[2] < w or b[0] > e or b[3] < s or b[1] > n]
        inside = [b for b in bboxes if b not in out]
        bboxes = out + (src["prefetch"](inside, src.get("interactive_max") if interactive else None, gone=gone, rank=rank) if inside else [])


def prefetch_bbox(south, west, north, east, surface="dtm", gone=None):
    """Download what a surface's sources have for a WGS84 bbox (DOWNLOADS): see _prefetch_chain."""
    _prefetch_chain([(west, south, east, north)], DOWNLOADS[surface], True, gone)


def missing_sheets(south, west, north, east, surface="dtm"):
    """How many of the surface's 0.5 m sheets over a WGS84 bbox are not on disk yet (not
    asked, or downloading): a tile over them is partial, it can still change.
    prefetch_bbox downloads them when they are at most DOWNLOADS[surface][0]'s interactive_max.
    ponytail: the first source only; a 1 m PAT fallback cell can still arrive after it."""
    return sum(sheet_state(k, surface) is None for k in utm32_keys((west, south, east, north), 500, PAT_EXTENT))


# Mapterhorn: open terrain tiles (terrarium WebP, 512 px), a composite of the
# national LiDAR DTMs (AT/SI/SK 1 m up to z16, Alto Adige 2.5 m, Trentino 5 m,
# TINITALY 10 m) over Copernicus 30 m (z12, global). Tiles 404 above each
# area's own max zoom, so sampling walks down from z16. Cached on disk, 404s
# remembered with a .missing marker.
MAPTERHORN_URL = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"
MAPTERHORN_ZOOMS = range(16, 11, -1)


@lru_cache(maxsize=64)
def _mapterhorn_tile(z, x, y):
    path = CACHE_DIR / "mapterhorn" / str(z) / str(x) / f"{y}.webp"
    missing = path.with_suffix(".missing")
    if missing.exists():
        return None
    if not path.exists():
        data = _fetch(MAPTERHORN_URL.format(z=z, x=x, y=y), path, missing, timeout=60, log=False)
        if data is None:
            return None
        _write_atomic(path, data)
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    return rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768


def _sample_mapterhorn(lat, lon):
    """Bilinear between the 4 nearest pixel centres (clamped inside the tile): the
    tiles are coarser than a dense profile's step, and nearest-pixel draws stairs."""
    for z in MAPTERHORN_ZOOMS:
        n = 2 ** z
        fx = (lon + 180) / 360 * n
        fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
        h = _mapterhorn_tile(z, int(fx), int(fy))
        if h is not None:
            size = h.shape[0]
            u, v = fx % 1 * size - 0.5, fy % 1 * size - 0.5
            c, r = min(max(math.floor(u), 0), size - 2), min(max(math.floor(v), 0), size - 2)
            du, dv = min(max(u - c, 0.0), 1.0), min(max(v - r, 0.0), 1.0)
            top = h[r, c] * (1 - du) + h[r, c + 1] * du
            bottom = h[r + 1, c] * (1 - du) + h[r + 1, c + 1] * du
            return float(top * (1 - dv) + bottom * dv)
    return None


def sample_points(lats, lons, sources=DTM, download=False, with_source=False, fallback=True):
    """Heights (m) at WGS84 points: the best source covering each (by default only
    from files already cached -- see prefetch_bbox), else Mapterhorn's tiles
    (fallback=False: not); None where nothing answers. Nearest cell for the cached files (0.5-1 m);
    bilinear on Mapterhorn's coarser tiles. with_source: also return the name of
    the source that answered each point ("Mapterhorn", or None)."""
    out = [None] * len(lats)
    src_of = [None] * len(lats)
    for src in sources:
        todo = [i for i, v in enumerate(out) if v is None]
        if not todo:
            break
        # Files per 0.001° cell (~100 m), not per point: the lookup costs more than
        # the read. A cell's files may not hold all its points -- the bounds test does.
        by_cell = {}
        w, s, e, n = src["bbox"]
        for i in todo:
            if w <= lons[i] <= e and s <= lats[i] <= n:
                by_cell.setdefault((math.floor(lons[i] * 1000), math.floor(lats[i] * 1000)), []).append(i)
        by_path = {}
        for (cx, cy), idxs in by_cell.items():
            for path in src["paths"]((cx / 1000, cy / 1000, (cx + 1) / 1000, (cy + 1) / 1000), download):
                by_path.setdefault(path, []).extend(idxs)
        for path, idxs in by_path.items():
            ds = open_ds(path)
            if ds is None:
                continue
            idxs = [i for i in idxs if out[i] is None]
            xs, ys = transform("EPSG:4326", ds.crs, [lons[i] for i in idxs], [lats[i] for i in idxs])
            left, bottom, right, top = ds.bounds
            inside = [(i, x, y) for i, x, y in zip(idxs, xs, ys) if left <= x < right and bottom < y <= top]
            if not inside:
                continue
            # One window read for all of this file's points, nearest cell (as ds.sample)
            rows, cols = rowcol(ds.transform, [x for _, x, _ in inside], [y for _, _, y in inside])
            rows, cols = np.asarray(rows), np.asarray(cols)
            r0, c0 = rows.min(), cols.min()
            win = ds.read(1, window=((r0, rows.max() + 1), (c0, cols.max() + 1)))
            for (i, _, _), v in zip(inside, win[rows - r0, cols - c0].tolist()):
                if v != ds.nodata and -1000 < v < 9000:
                    out[i], src_of[i] = float(v), src["name"]
    for i, v in enumerate(out):
        if v is None and fallback:
            out[i] = _sample_mapterhorn(lats[i], lons[i])
            src_of[i] = "Mapterhorn" if out[i] is not None else None
    return (out, src_of) if with_source else out
