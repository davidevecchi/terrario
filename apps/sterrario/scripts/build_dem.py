#!/usr/bin/env python3
"""Bake high-res terrain tiles along the track corridors into data/.generated/dem/.

Only where no ready-made tile service is as good: the viewer already reads
Mapterhorn (AT/SI/SK 1 m, Alto Adige 2.5 m, TINITALY 10 m) at runtime, but
it has Trentino at 5 m only -- so SOURCES is the PAT 1 m LiDAR, sampled to
~3.3 m (z15). Add a source here to bake another region the same way.

For every web-mercator tile (MINZOOM..MAXZOOM) within --buffer meters of a
track, warps the best open LiDAR DTM covering it (SOURCES, best first) into a
256px Mapbox terrain-RGB lossless WebP. Gaps inside a tile (a region border,
LiDAR holes) are filled from the Copernicus GLO-30 base. Tiles without a
single high-res pixel are skipped: the viewer falls back to its other DEM
sources there (see js/map-layers-data.js's demCandidates).

Writes data/.generated/dem/index.json next to the tiles: the tile list, the
sources used (name/resolution/attribution/color) and their coverage outlines
for the layer menu's "Sorgenti DEM".

Source files are downloaded once into cache/dem/<source>/ (COGs are read in
place over HTTP, only the blocks needed).

Usage:
    python3 build_dem.py [--buffer 1500] [--maxzoom 15] [--only NAME] [path/to/file.gpx ...]
"""
import json
import math
import argparse
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling, transform, transform_bounds
from PIL import Image
from shapely.geometry import LineString, box, mapping
from shapely.ops import unary_union
from shapely.prepared import prep

DIM = 256
MINZOOM = 12
R = 6378137.0
ORIGIN = math.pi * R

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_DIR / "data" / ".generated" / "dem"
CACHE_DIR = PROJECT_DIR / "cache" / "dem"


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


# ---- track corridor ----

def track_lines(gpx_paths):
    for path in gpx_paths:
        root = ET.parse(path).getroot()
        for seg in root.iter():
            if not seg.tag.endswith("trkseg"):
                continue
            pts = [(float(p.get("lon")), float(p.get("lat"))) for p in seg if p.tag.endswith("trkpt")]
            if len(pts) >= 2:
                yield pts


def corridor(gpx_paths, buffer_m):
    """Union of every track buffered by buffer_m ground meters, in EPSG:3857."""
    parts = []
    for pts in track_lines(gpx_paths):
        lat = sum(p[1] for p in pts) / len(pts)
        # Mercator meters are ground meters / cos(lat).
        line = LineString([merc(*p) for p in pts]).simplify(20)
        parts.append(line.buffer(buffer_m / math.cos(math.radians(lat)), resolution=4))
    return unary_union(parts)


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

# Spotlines (../spotlines/backend/dem.py) caches the same PAT cells (at 1 m);
# reused when present instead of downloading them again.
SPOTLINES_DEM_CACHE = Path.home() / ".cache" / "spotfinder" / "dem"


def http_get(url, dest, params=None):
    """Fetch url (+ query params) into dest once; None if the server sent no raster."""
    if dest.exists():
        return dest
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    print(f"    fetch {dest.relative_to(PROJECT_DIR)}")
    req = urllib.request.Request(url, headers={"User-Agent": "sterrario-build-dem"})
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
    if x0 >= x1 or y0 >= y1:
        return []
    return [(tx, ty) for tx in range(int(x0 // size), int(x1 // size) + 1)
            for ty in range(int(y0 // size), int(y1 // size) + 1)]


# Provincia autonoma di Trento LiDAR DTM, ArcGIS ImageServer (EPSG:25832).
# Fetched as native 1 m cells: the service only serves whole meters, so any
# coarser server-side sampling aliases those 1 m terraces into stripes --
# area-averaging 1 m down to the ~3.3 m z15 pixels (warp_fill) smooths them.
PAT_URL = "https://geoservices.provincia.tn.it/agol/rest/services/raster/DTM/ImageServer/exportImage"
PAT_EXTENT = (611989.0, 5057990.0, 732009.0, 5158010.0)


def pat_cell(key):
    tx, ty = key
    spot = SPOTLINES_DEM_CACHE / "pat" / f"{tx}_{ty}.tif"  # same grid and format
    if spot.exists():
        return spot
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
    {"name": "Trentino LiDAR (PAT)", "resolution": "1 m", "color": "#e53935",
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
        # Average when shrinking finer data (1 m LiDAR into ~6 m pixels), so
        # slope isn't aliased; bilinear when enlarging coarser data.
        src_m = ds.res[0] * (111_000 if ds.crs.is_geographic else 1)
        dst_m = (bounds[2] - bounds[0]) / DIM * math.cos(math.radians(46))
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


def downsample_children(z, x, y, built):
    """Parent tile from its built children (2x2 mean); NaN where a child is missing."""
    h = np.full((DIM, DIM), np.nan, dtype=np.float32)
    half = DIM // 2
    for dy in (0, 1):
        for dx in (0, 1):
            key = (z + 1, 2 * x + dx, 2 * y + dy)
            if key in built:
                c = decode(tile_path(*key))
                h[dy * half:(dy + 1) * half, dx * half:(dx + 1) * half] = c.reshape(half, 2, half, 2).mean(axis=(1, 3))
    return h


def tile_path(z, x, y):
    return OUT_DIR / str(z) / str(x) / f"{y}.webp"


def encode(h, path):
    v = np.clip(np.round((h.astype(np.float64) + 10000) * 10), 0, 2 ** 24 - 1).astype(np.uint32)
    rgb = np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], axis=-1).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, "RGB").save(path, "WEBP", lossless=True, quality=100, method=4)


def decode(path):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float64)
    return (-10000 + (rgb[..., 0] * 65536 + rgb[..., 1] * 256 + rgb[..., 2]) * 0.1).astype(np.float32)


def main():
    global OUT_DIR
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gpx", nargs="*", type=Path)
    ap.add_argument("--buffer", type=float, default=1500, help="corridor half-width, ground meters")
    ap.add_argument("--maxzoom", type=int, default=15)
    ap.add_argument("--only", help="build just this source (by name) for a quick test")
    ap.add_argument("--out", type=Path, default=OUT_DIR, help="output dir (the viewer reads data/.generated/dem)")
    args = ap.parse_args()
    OUT_DIR = args.out

    gpx_paths = args.gpx or sorted(p for p in (PROJECT_DIR / "data").glob("*.gpx") if not p.name.startswith("."))
    sources = [s for s in SOURCES if not args.only or s["name"] == args.only]
    area = corridor(gpx_paths, args.buffer)
    print(f"{len(gpx_paths)} GPX file(s), corridor {area.area / 1e6:.0f} km² (mercator), sources: {', '.join(s['name'] for s in sources)}")

    built = set()
    footprints = {s["name"]: [] for s in sources}
    todo = list(tiles_covering(area, args.maxzoom))
    print(f"z{args.maxzoom}: {len(todo)} tile(s) in corridor")
    bboxes = [transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(args.maxzoom, x, y)) for x, y in todo]
    for src in sources:
        if "prefetch" in src:
            w, s_, e, n = src["bbox"]
            src["prefetch"]([b for b in bboxes if not (b[2] < w or b[0] > e or b[3] < s_ or b[1] > n)])
    for i, (x, y) in enumerate(todo):
        h, used = render(args.maxzoom, x, y, sources)
        if h is not None:
            encode(h, tile_path(args.maxzoom, x, y))
            built.add((args.maxzoom, x, y))
            for name in used:
                footprints[name].append(box(*transform_bounds("EPSG:3857", "EPSG:4326", *tile_bounds(args.maxzoom, x, y))))
        if i % 200 == 0:
            print(f"  {i}/{len(todo)} ({len(built)} built)")

    # Lower zooms from their children. Gaps (a child outside the corridor)
    # come from the base only, so no high-res files outside it get fetched.
    for z in range(args.maxzoom - 1, MINZOOM - 1, -1):
        parents = {(x >> 1, y >> 1) for (cz, x, y) in built if cz == z + 1}
        for x, y in sorted(parents):
            h = downsample_children(z, x, y, built)
            if np.isnan(h).any():
                bounds = tile_bounds(z, x, y)
                bbox = transform_bounds("EPSG:3857", "EPSG:4326", *bounds)
                warp_fill(h, list(BASE["paths"](bbox)), bounds)
                h[np.isnan(h)] = 0
            encode(h, tile_path(z, x, y))
            built.add((z, x, y))
        print(f"z{z}: {len(parents)} tile(s)")

    used_sources = [s for s in sources if footprints[s["name"]]]
    index = {
        "minzoom": MINZOOM,
        "maxzoom": args.maxzoom,
        "tiles": sorted(f"{z}/{x}/{y}" for z, x, y in built),
        "sources": [{k: s[k] for k in ("name", "resolution", "attribution", "color")} for s in used_sources],
        "coverage": {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": s["name"], "color": s["color"]},
             "geometry": mapping(unary_union(footprints[s["name"]]).simplify(0.0005))}
            for s in used_sources
        ]},
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    print(f"Wrote {len(built)} tile(s) + index.json to {OUT_DIR}")


if __name__ == "__main__":
    main()
