"""Composite DEM: source files, terrain-RGB tile baking, point sampling.

The browser side (engine/js/dem.js) reads what bake_area() writes: Mapbox
terrain-RGB lossless WebP tiles plus an index.json (tile list, sources used,
coverage outlines). Spotlines bakes single tiles on demand (bake_tile) and
samples heights for its line-of-sight analysis (sample_points).

Sources are tried best first (SOURCES), then the Copernicus GLO-30 base fills
whatever is left. Source files are downloaded once into CACHE_ROOT/dem/<source>/
(Copernicus COGs are read in place over HTTP, only the blocks needed).
"""
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import numpy as np
import rasterio
from rasterio.transform import from_bounds, from_origin
from rasterio.warp import reproject, Resampling, transform, transform_bounds
from PIL import Image
from shapely.geometry import box, mapping
from shapely.ops import unary_union
from shapely.prepared import prep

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


BASE = {"name": "Copernicus GLO-30", "paths": copernicus_paths}

def http_get(url, dest, params=None):
    """Fetch url (+ query params) into dest once; None if the server sent no raster."""
    if dest.exists():
        return dest
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    print(f"    fetch {dest.relative_to(CACHE_ROOT)}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            if "tif" not in r.headers.get("Content-Type", "") and "octet-stream" not in r.headers.get("Content-Type", ""):
                return None
            data = r.read()
    except urllib.error.URLError as err:
        print(f"    skipped ({err}): {url[:120]}")
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.with_suffix(".part").write_bytes(data)
    dest.with_suffix(".part").rename(dest)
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


def pat05_sheet(key):
    tx, ty = key
    dest = CACHE_DIR / "pat05" / f"{tx}_{ty}.tif"
    missing = dest.with_suffix(".missing")
    if dest.exists():
        return dest
    if missing.exists():
        return None
    url = PAT05_URL.format(e=tx * 5, n=ty * 5)  # sheet name = SW corner in hectometres
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=300) as r:
            text = r.read().decode("ascii")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            missing.parent.mkdir(parents=True, exist_ok=True)
            missing.touch()
        else:
            print(f"    skipped ({err}): {url}")
        return None
    except (urllib.error.URLError, TimeoutError) as err:
        print(f"    skipped ({err}): {url}")
        return None
    lines = text.split("\n", 6)
    header = {k.lower(): float(v) for k, v in (line.split() for line in lines[:6])}
    rows, cols, cell = int(header["nrows"]), int(header["ncols"]), header["cellsize"]
    heights = np.array(lines[6].split(), dtype=np.float32).reshape(rows, cols)
    west = header["xllcenter"] - cell / 2
    north = header["yllcenter"] - cell / 2 + rows * cell
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    with rasterio.open(part, "w", driver="GTiff", width=cols, height=rows, count=1, dtype="float32",
                       crs="EPSG:25832", transform=from_origin(west, north, cell, cell), nodata=header["nodata_value"],
                       compress="deflate", predictor=3, tiled=True) as ds:
        ds.write(heights, 1)
    part.rename(dest)
    return dest


def pat05_paths(bbox):
    for key in utm32_keys(bbox, 500, PAT_EXTENT):
        path = pat05_sheet(key)
        if path:
            yield str(path)


def pat05_prefetch(bboxes):
    keys = sorted({k for bbox in bboxes for k in utm32_keys(bbox, 500, PAT_EXTENT)})
    todo = [k for k in keys if not (CACHE_DIR / "pat05" / f"{k[0]}_{k[1]}.tif").exists()
            and not (CACHE_DIR / "pat05" / f"{k[0]}_{k[1]}.missing").exists()]
    print(f"  PAT 0.5 m: {len(keys)} sheet(s) of 500 m, {len(todo)} to download (~8 MB each)")
    with ThreadPoolExecutor(8) as pool:
        for i, _ in enumerate(pool.map(pat05_sheet, todo), 1):
            if i % 100 == 0:
                print(f"    {i}/{len(todo)} sheets")


# Same DTM through the province's ArcGIS ImageServer: only whole meters
# (native S32), as 1 km cells -- kept as the gap filler for missing sheets.
PAT_URL = "https://geoservices.provincia.tn.it/agol/rest/services/raster/DTM/ImageServer/exportImage"
PAT_EXTENT = (611989.0, 5057990.0, 732009.0, 5158010.0)


def pat_cell(key):
    tx, ty = key
    x0, y0 = tx * 1000, ty * 1000
    return http_get(PAT_URL, CACHE_DIR / "pat" / f"{tx}_{ty}.tif", {
        "bbox": f"{x0},{y0},{x0 + 1000},{y0 + 1000}", "bboxSR": 25832, "imageSR": 25832,
        "size": "1000,1000", "format": "tiff", "pixelType": "S16", "compression": "LZ77",
        "interpolation": "RSP_NearestNeighbor", "noData": -9999, "f": "image",
    })


def pat_paths(bbox):
    for key in utm32_keys(bbox, 1000, PAT_EXTENT):
        path = pat_cell(key)
        if path:
            yield str(path)


def pat_prefetch(bboxes):
    """~10 s per cell server-side, so fetch the whole corridor 8 at a time."""
    keys = sorted({k for bbox in bboxes for k in utm32_keys(bbox, 1000, PAT_EXTENT)})
    print(f"  PAT: {len(keys)} cell(s) of 1 km")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(pat_cell, keys))


# Best first. Each: name, resolution (label), attribution (HTML, shown in the
# map's attribution), color (coverage outline), bbox (WGS84 w,s,e,n quick
# filter), paths(bbox) -> GDAL-openable paths of the files touching bbox,
# and optionally prefetch(bboxes) to download a whole corridor in parallel.
SOURCES = [
    {"name": "Trentino LiDAR (PAT)", "resolution": "0.5 m", "color": "#e53935",
     "attribution": "DTM &copy; Provincia autonoma di Trento (CC BY 4.0)",
     "bbox": (10.4, 45.6, 12.0, 46.6), "paths": pat05_paths, "prefetch": pat05_prefetch},
    {"name": "Trentino LiDAR (PAT, 1 m integer)", "resolution": "1 m", "color": "#fb8c00",
     "attribution": "DTM &copy; Provincia autonoma di Trento (CC BY 4.0)",
     "bbox": (10.4, 45.6, 12.0, 46.6), "paths": pat_paths, "prefetch": pat_prefetch},
]


# ---- rendering ----

_datasets = {}


def open_ds(path):
    if path not in _datasets:
        try:
            _datasets[path] = rasterio.open(path)
        except rasterio.errors.RasterioIOError:
            _datasets[path] = None  # e.g. an ocean Copernicus cell that doesn't exist
    return _datasets[path]


def warp_fill(dst, paths, bounds):
    """Warp every dataset in `paths` into the still-NaN pixels of dst."""
    filled = False
    for path in paths:
        ds = open_ds(path)
        if ds is None:
            continue
        tmp = np.full_like(dst, np.nan)
        # Average when shrinking finer data (0.5 m LiDAR into ~0.8 m pixels),
        # so slope isn't aliased; bilinear when enlarging coarser data.
        src_m = ds.res[0] * (111_000 if ds.crs.is_geographic else 1)
        lat = math.degrees(math.atan(math.sinh((bounds[1] + bounds[3]) / 2 / R)))
        dst_m = (bounds[2] - bounds[0]) / DIM * math.cos(math.radians(lat))
        reproject(
            source=rasterio.band(ds, 1), destination=tmp,
            src_nodata=ds.nodata, dst_nodata=np.nan,
            dst_transform=from_bounds(*bounds, DIM, DIM), dst_crs="EPSG:3857",
            resampling=Resampling.average if src_m < dst_m else Resampling.bilinear,
        )
        # Some DTMs mark nodata with a huge negative instead of a nodata tag.
        tmp[(tmp < -1000) | (tmp > 9000)] = np.nan
        hole = np.isnan(dst) & ~np.isnan(tmp)
        if hole.any():
            dst[hole] = tmp[hole]
            filled = True
        if not np.isnan(dst).any():
            break
    return filled


def render(z, x, y, sources):
    """Heights for one tile and the names of the high-res sources in it (None if none)."""
    bounds = tile_bounds(z, x, y)
    bbox = transform_bounds("EPSG:3857", "EPSG:4326", *bounds)
    h = np.full((DIM, DIM), np.nan, dtype=np.float32)
    used = []
    for src in sources:
        w, s, e, n = src["bbox"]
        if bbox[2] < w or bbox[0] > e or bbox[3] < s or bbox[1] > n:
            continue
        if warp_fill(h, list(src["paths"](bbox)), bounds):
            used.append(src["name"])
        if not np.isnan(h).any():
            break
    if not used:
        return None, used
    # ponytail: Copernicus is a DSM (tree/roof tops), so filled gaps sit a
    # few meters high -- swap in a DTM base (e.g. Sonny's) if steps show.
    if np.isnan(h).any():
        warp_fill(h, list(BASE["paths"](bbox)), bounds)
    h[np.isnan(h)] = 0
    return h, used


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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_bytes(h))


def decode(path):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float64)
    return (-10000 + (rgb[..., 0] * 65536 + rgb[..., 1] * 256 + rgb[..., 2]) * 0.1).astype(np.float32)


# ---- entry points ----

def bake_area(area, out_dir, maxzoom=17, sources=SOURCES, minzoom=MINZOOM):
    """Bake every maxzoom tile touching `area` (an EPSG:3857 geometry) that has
    high-res data, then each lower zoom down to minzoom from its children, into
    out_dir/{z}/{x}/{y}.webp plus out_dir/index.json for engine/js/dem.js."""
    built = set()
    footprints = {s["name"]: [] for s in sources}
    todo = list(tiles_covering(area, maxzoom))
    print(f"z{maxzoom}: {len(todo)} tile(s) in area")
    bboxes = [transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(maxzoom, x, y)) for x, y in todo]
    for src in sources:
        if "prefetch" in src:
            w, s_, e, n = src["bbox"]
            src["prefetch"]([b for b in bboxes if not (b[2] < w or b[0] > e or b[3] < s_ or b[1] > n)])
    for i, (x, y) in enumerate(todo):
        h, used = render(maxzoom, x, y, sources)
        if h is not None:
            encode(h, tile_path(out_dir, maxzoom, x, y))
            built.add((maxzoom, x, y))
            for name in used:
                footprints[name].append(box(*transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(maxzoom, x, y))))
        if i % 200 == 0:
            print(f"  {i}/{len(todo)} ({len(built)} built)")

    # Lower zooms from their children. Gaps (a child outside the area) come
    # from the base only, so no high-res files outside it get fetched.
    for z in range(maxzoom - 1, minzoom - 1, -1):
        parents = {(x >> 1, y >> 1) for (cz, x, y) in built if cz == z + 1}
        for x, y in sorted(parents):
            h = downsample_children(out_dir, z, x, y, built)
            if np.isnan(h).any():
                bounds = tile_bounds(z, x, y)
                bbox = transform_bounds("EPSG:3857", "EPSG:4326", *bounds)
                warp_fill(h, list(BASE["paths"](bbox)), bounds)
                h[np.isnan(h)] = 0
            encode(h, tile_path(out_dir, z, x, y))
            built.add((z, x, y))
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


def bake_tile(z, x, y, sources=SOURCES):
    """One terrain-RGB WebP tile straight from the sources (any zoom: finer
    data is area-averaged), or None where no high-res source has data."""
    h, _ = render(z, x, y, sources)
    return None if h is None else encode_bytes(h)


def sample_points(lats, lons, sources=SOURCES):
    """Heights (m) at WGS84 points from the best source covering each, else the
    Copernicus base; None where nothing answers. Nearest cell, no interpolation
    (sources are 0.5-30 m, far finer than what callers sample at)."""
    out = [None] * len(lats)
    for src in [*sources, BASE]:
        todo = [i for i, v in enumerate(out) if v is None]
        if not todo:
            break
        by_path = {}
        for i in todo:
            if "bbox" in src:
                w, s, e, n = src["bbox"]
                if not (w <= lons[i] <= e and s <= lats[i] <= n):
                    continue
            for path in src["paths"]((lons[i], lats[i], lons[i], lats[i])):
                by_path.setdefault(path, []).append(i)
        for path, idxs in by_path.items():
            ds = open_ds(path)
            if ds is None:
                continue
            idxs = [i for i in idxs if out[i] is None]
            xs, ys = transform("EPSG:4326", ds.crs, [lons[i] for i in idxs], [lats[i] for i in idxs])
            left, bottom, right, top = ds.bounds
            inside = [(i, x, y) for i, x, y in zip(idxs, xs, ys) if left <= x < right and bottom < y <= top]
            for (i, _, _), (v,) in zip(inside, ds.sample([(x, y) for _, x, y in inside])):
                if v != ds.nodata and -1000 < v < 9000:
                    out[i] = float(v)
    return out
