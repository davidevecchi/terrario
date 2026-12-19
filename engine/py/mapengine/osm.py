"""OSM data for an area, as Overpass-shaped JSON elements.

Local first: the smallest Geofabrik region (country or subdivision) holding
the area is downloaded once and kept (CACHE_ROOT/osm/geofabrik/<id>.osm.pbf,
never refreshed automatically -- `python -m mapengine.osm download --refresh`
does that), filtered once per tag-key set with `osmium tags-filter`, then cut
to the area with `osmium extract --strategy smart` (complete ways/relations)
and read back as OPL. Small areas are cut from 0.5 degree cells of the
filtered file, cut lazily, so interactive bbox queries stay fast.

Where a region isn't downloaded yet and the caller doesn't want to wait
(fetch_bbox(download=False)), Overpass answers instead, cached on disk in
0.025 degree tiles for 30 days.

Elements look like Overpass `nwr[keys](area); out body; >; out skel qt;`:
nodes {type, id, lat, lon, tags?}, ways {type, id, nodes, tags?}, relations
{type, id, members: [{type, ref, role}], tags?}, untagged skeleton nodes and
ways included so geometry can be built.

Needs the `osmium` CLI (osmium-tool) for the local path.
"""
import gzip
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from threading import Lock

from shapely.geometry import Point, box, mapping, shape
from shapely.prepared import prep
from shapely.strtree import STRtree

from . import cache
from .cache import CACHE_ROOT

GEOFABRIK_DIR = CACHE_ROOT / "osm" / "geofabrik"
OVERPASS_DIR = CACHE_ROOT / "osm" / "overpass"
USER_AGENT = "mapengine/1.0"

GEOFABRIK_INDEX_URL = "https://download.geofabrik.de/index-v1.json"
GEOFABRIK_INDEX_MAX_AGE_DAYS = 30  # re-fetch the region catalog once it's this stale
REGION_CONTAINMENT_BUFFER_DEG = 0.02  # ~2km slack for a point landing in a small gap/
                                       # overlap between neighboring regions' polygons
# Geofabrik "special" regions (alps, dach, britain-and-ireland, ...) sit in the catalog
# at the same tree depth as real countries and have no children either, so a plain
# "leaf = nobody's parent" rule would wrongly admit them as candidates even though their
# polygons overlap several real countries'. Filled in by hand after inspecting the
# fetched index-v1.json for such cross-cutting ids.
GEOFABRIK_EXCLUDED_REGION_IDS = frozenset({"alps", "dach", "britain-and-ireland"})

CELL_DEG = 0.5
MAX_CELLS = 4  # areas spanning more cells are cut from the whole filtered region
# ponytail: one global lock; every osmium extract needs ~3.5 GB RAM (ID sets sized
# by max node ID), so they run one at a time.
_OSMIUM_LOCK = Lock()


# ---- downloads ----

def _retry_after_s(exc):
    """Seconds from a 429's Retry-After header, or None."""
    headers = getattr(exc, "headers", None)
    try:
        value = headers.get("Retry-After") if headers is not None else None
        return float(value) if value is not None else None
    except ValueError:
        return None


def download(url, dest, on_progress=None):
    """Streams `url` into `dest` (via a .tmp file), retrying with backoff (honoring
    a 429's Retry-After). on_progress(str), if given, gets short status updates."""
    tmp = dest.with_name(dest.name + ".tmp")
    dest.parent.mkdir(parents=True, exist_ok=True)
    wait_s = 15.0
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=320) as resp, open(tmp, "wb") as f:
                total = resp.headers.get("Content-Length")
                total_mb = int(total) / 2 ** 20 if total else None
                done, last = 0, 0.0
                with cache.Download(dest, int(total) if total else None) as shown:
                    while chunk := resp.read(2 ** 20):
                        f.write(chunk)
                        done += len(chunk)
                        shown.add(len(chunk))
                        if on_progress and time.monotonic() - last >= 0.2:
                            mb = done / 2 ** 20
                            on_progress(f"{mb:.0f}/{total_mb:.0f} MB ({100 * mb / total_mb:.0f}%)" if total_mb else f"{mb:.0f} MB")
                            last = time.monotonic()
            tmp.replace(dest)
            return dest
        except Exception as exc:
            if attempt == 4:
                raise
            wait_s = _retry_after_s(exc) or wait_s
            print(f"\n  download failed ({exc}), retrying in {wait_s:.0f}s...")
            time.sleep(wait_s)
            wait_s = min(wait_s * 2, 120.0)


# ---- Geofabrik regions ----

@lru_cache(maxsize=1)
def region_catalog():
    """{id: {id, parent, name, pbf_url, geometry}} from Geofabrik's index."""
    path = GEOFABRIK_DIR / "geofabrik-index.json"
    if not path.exists() or (time.time() - path.stat().st_mtime) / 86400 > GEOFABRIK_INDEX_MAX_AGE_DAYS:
        print("  Fetching Geofabrik region catalog...")
        download(GEOFABRIK_INDEX_URL, path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {f["properties"]["id"]: {
        "id": f["properties"]["id"],
        "parent": f["properties"].get("parent"),
        "name": f["properties"]["name"],
        "pbf_url": f["properties"]["urls"]["pbf"],
        "geometry": f["geometry"],
    } for f in raw["features"]}


@lru_cache(maxsize=1)
def _leaf_index():
    """Leaf regions (nobody's parent, minus the cross-cutting specials) in an STRtree."""
    catalog = region_catalog()
    parents = {r["parent"] for r in catalog.values() if r["parent"]}
    leaves = [r for r in catalog.values() if r["id"] not in parents and r["id"] not in GEOFABRIK_EXCLUDED_REGION_IDS]
    polys = [shape(r["geometry"]) for r in leaves]
    entries = [(r["id"], poly, prep(poly), poly.buffer(REGION_CONTAINMENT_BUFFER_DEG)) for r, poly in zip(leaves, polys)]
    return STRtree(polys), entries


def region_for_point(lat, lon):
    """Leaf region id containing (lat, lon) -- within a ~2 km slack -- or None."""
    tree, entries = _leaf_index()
    point = Point(lon, lat)
    candidates = [entries[i] for i in tree.query(point.buffer(REGION_CONTAINMENT_BUFFER_DEG))]
    for region_id, _, prepared, _ in candidates:
        if prepared.contains(point):
            return region_id
    for region_id, _, _, buffered in candidates:
        if buffered.contains(point):
            return region_id
    return None


def regions_for_bbox(south, west, north, east):
    """Leaf region ids whose polygon intersects the bbox."""
    tree, entries = _leaf_index()
    area = box(west, south, east, north)
    return sorted(entries[i][0] for i in tree.query(area) if entries[i][2].intersects(area))


def region_path(region_id, download_missing=True, on_progress=None):
    """Local .osm.pbf of a region, downloaded once; None if missing and not downloading."""
    path = GEOFABRIK_DIR / f"{region_id}.osm.pbf"
    if path.exists():
        return path
    if not download_missing:
        return None
    return download(region_catalog()[region_id]["pbf_url"], path, on_progress)


def keyhash(keys):
    """Short id of a tag-key set: names the filtered extracts and Overpass tile dirs."""
    return hashlib.sha1(",".join(sorted(keys)).encode()).hexdigest()[:8]


def _osmium(*args, capture=False):
    run = subprocess.run(["osmium", *args, "--no-progress"], check=True, capture_output=True, text=capture)
    return run.stdout if capture else None


def filtered_path(region_id, keys, download_missing=True, on_progress=None):
    """The region reduced to objects with any of `keys` (plus what they reference,
    untagged), cached per key set; None if the region isn't available."""
    src = region_path(region_id, download_missing, on_progress)
    if src is None:
        return None
    path = GEOFABRIK_DIR / f"{region_id}-{keyhash(keys)}.osm.pbf"
    with _OSMIUM_LOCK:
        if not path.exists() or path.stat().st_mtime < src.stat().st_mtime:
            tmp = path.with_name(path.name + ".tmp.osm.pbf")
            _osmium("tags-filter", "-O", "-t", str(src), *[f"nwr/{k}" for k in sorted(keys)], "-o", str(tmp))
            tmp.replace(path)
            for cell in (GEOFABRIK_DIR / f"{path.name[:-8]}-cells").glob("*.osm.pbf"):
                cell.unlink()  # cut from the old filtered file
    return path


def _cell(filtered, i, j):
    """A 0.5 degree cell of a filtered region, cut once. smart + types=any keeps every
    way and relation touching the cell complete, so any area inside it extracts the
    same as from the whole region."""
    path = GEOFABRIK_DIR / f"{filtered.name[:-8]}-cells" / f"{i}_{j}.osm.pbf"
    with _OSMIUM_LOCK:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp.osm.pbf")
            s, w = i * CELL_DEG, j * CELL_DEG
            _osmium("extract", "-O", "-s", "smart", "-S", "types=any",
                    "-b", f"{w},{s},{w + CELL_DEG},{s + CELL_DEG}", str(filtered), "-f", "pbf", "-o", str(tmp))
            tmp.replace(path)
    return path


def extract(region_id, keys, area, download_missing=True, on_progress=None):
    """Overpass-shaped elements with any of `keys` in `area` (a WGS84 shapely
    geometry, or a (south, west, north, east) bbox) from one region's extract;
    None if the region isn't available."""
    filtered = filtered_path(region_id, keys, download_missing, on_progress)
    if filtered is None:
        return None
    if isinstance(area, tuple):
        area = box(area[1], area[0], area[3], area[2])
    west, south, east, north = area.bounds
    idx = lambda deg: math.floor(deg / CELL_DEG + 1e-9)
    cells = [(i, j) for i in range(idx(south), idx(north) + 1) for j in range(idx(west), idx(east) + 1)]
    with tempfile.TemporaryDirectory() as tmp:
        if len(cells) == 1:
            src = _cell(filtered, *cells[0])
        elif len(cells) <= MAX_CELLS:
            src = Path(tmp) / "merged.osm.pbf"  # merge dedupes objects shared by cells
            _osmium("merge", "-O", *[str(_cell(filtered, *c)) for c in cells], "-o", str(src))
        else:
            src = filtered
        if area.equals(area.envelope):
            where = ["-b", f"{west},{south},{east},{north}"]
        else:
            poly = Path(tmp) / "area.geojson"
            poly.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": mapping(area)}))
            where = ["--polygon", str(poly)]
        with _OSMIUM_LOCK:
            opl = _osmium("extract", "-s", "smart", "-S", "types=any", *where,
                          "-f", "opl,add_metadata=false", "-o", "-", str(src), capture=True)
    return parse_opl(opl)


# ---- OPL ----

_ESC = re.compile(r"%([0-9a-fA-F]+)%")


def _unesc(s):
    return _ESC.sub(lambda m: chr(int(m.group(1), 16)), s)


def _tags(field):
    return dict(_unesc(kv).split("=", 1) for kv in field.split(",")) if field else {}


def parse_opl(text):
    """osmium OPL (no metadata) -> Overpass-shaped elements."""
    out = []
    for line in text.splitlines():
        if not line:
            continue
        fields = {f[0]: f[1:] for f in line.split(" ")}
        kind = line[0]
        oid = int(fields[kind])
        tags = _tags(fields.get("T", ""))
        if kind == "n":
            el = {"type": "node", "id": oid, "lat": float(fields["y"]), "lon": float(fields["x"])}
        elif kind == "w":
            nds = fields.get("N", "")
            el = {"type": "way", "id": oid, "nodes": [int(n[1:]) for n in nds.split(",")] if nds else []}
        elif kind == "r":
            ms = fields.get("M", "")
            el = {"type": "relation", "id": oid, "members": [
                {"type": {"n": "node", "w": "way", "r": "relation"}[m[0]],
                 "ref": int(m[1:m.index("@")]), "role": _unesc(m[m.index("@") + 1:])}
                for m in ms.split(",")] if ms else []}
        else:
            continue
        if tags:
            el["tags"] = tags
        out.append(el)
    return out


def merge_elements(parts):
    """Union of element lists, deduped by (type, id), preferring a tagged copy (an
    element can arrive as a bare skeleton member in one part and tagged in another)."""
    merged = {}
    for elements in parts:
        for el in elements:
            k = (el["type"], el["id"])
            if k not in merged or (el.get("tags") and not merged[k].get("tags")):
                merged[k] = el
    return list(merged.values())


# ---- Overpass fallback ----

# Mutable order: a mirror that fails is moved to the back, so dead ones stop costing a timeout.
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter",
]
_ENDPOINTS_LOCK = Lock()
TILE_DEG = 0.025         # ~2.8 x 1.9 km: stays well under Overpass' 90 s limit even in towns
TILE_TTL = 30 * 86400
TILE_WORKERS = 2         # overpass-api.de allows 2 concurrent slots per IP
RETRY_WAIT_S = 10


def _overpass_query(keys, south, west, north, east):
    b = f"{south},{west},{north},{east}"
    parts = [f'  nwr["{key}"]({b});' for key in sorted(keys)]
    return "[out:json][timeout:90];\n(\n" + "\n".join(parts) + "\n);\nout body; >; out skel qt;"


def _overpass_tile(keys, tile):
    path = OVERPASS_DIR / keyhash(keys) / f"{tile[0]}_{tile[1]}.json.gz"
    if path.exists() and time.time() - path.stat().st_mtime < TILE_TTL:
        return json.loads(gzip.decompress(path.read_bytes()))["elements"]
    s, w = round(tile[0] * TILE_DEG, 6), round(tile[1] * TILE_DEG, 6)
    body = urllib.parse.urlencode({"data": _overpass_query(keys, s, w, round(s + TILE_DEG, 6), round(w + TILE_DEG, 6))}).encode()
    last_exc = None
    # Two passes over the mirrors; public servers often 429/504 under load and recover in seconds.
    for attempt, endpoint in enumerate(list(OVERPASS_ENDPOINTS) * 2):
        if attempt == len(OVERPASS_ENDPOINTS):
            time.sleep(RETRY_WAIT_S)
        try:
            req = urllib.request.Request(endpoint, data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=100) as resp:
                content = cache.read(resp, path)
            data = json.loads(content)
            if "error" in data.get("remark", ""):  # 200 with partial data on server timeout
                raise RuntimeError(data["remark"])
            break
        except (urllib.error.URLError, TimeoutError, ValueError, RuntimeError) as exc:
            last_exc = exc
            print(f"Overpass tile {tile} failed on {endpoint}: {exc}", flush=True)
            with _ENDPOINTS_LOCK:
                if endpoint in OVERPASS_ENDPOINTS:
                    OVERPASS_ENDPOINTS.remove(endpoint)
                    OVERPASS_ENDPOINTS.append(endpoint)
    else:
        # Tiles already saved stay cached, so a retry only refetches what's missing.
        raise RuntimeError(f"Overpass failed for OSM tile {tile}: {last_exc}") from last_exc
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(gzip.compress(content, compresslevel=3))
    tmp.replace(path)
    return data["elements"]


def overpass_bbox(south, west, north, east, keys):
    idx = lambda deg: math.floor(deg / TILE_DEG + 1e-9)  # 46.05 / 0.025 is 1841.999... in floats
    tiles = [(i, j) for i in range(idx(south), idx(north) + 1) for j in range(idx(west), idx(east) + 1)]
    with ThreadPoolExecutor(TILE_WORKERS) as pool:
        return merge_elements(pool.map(lambda t: _overpass_tile(keys, t), tiles))


# ---- entry point for bbox queries ----

def fetch_bbox(south, west, north, east, keys, download_missing=False):
    """{"elements", "bbox", "regions"} for a bbox: local extracts when every region
    it touches is available (or download_missing) -- "regions" lists them -- else
    Overpass ("regions" empty)."""
    regions = regions_for_bbox(south, west, north, east)
    if regions and all(region_path(r, download_missing) for r in regions):
        parts = [extract(r, keys, (south, west, north, east)) for r in regions]
        elements = parts[0] if len(parts) == 1 else merge_elements(parts)
    else:
        regions = []
        elements = overpass_bbox(south, west, north, east, keys)
    return {"elements": elements, "bbox": (south, west, north, east), "regions": regions}


if __name__ == "__main__":
    # python -m mapengine.osm download [--refresh] <region-id | lat,lon> ...
    args = sys.argv[1:]
    if not args or args[0] != "download":
        sys.exit(__doc__.split("\n")[0] + "\nusage: python -m mapengine.osm download [--refresh] <region-id | lat,lon> ...")
    refresh = "--refresh" in args
    for arg in [a for a in args[1:] if a != "--refresh"]:
        region_id = region_for_point(*map(float, arg.split(","))) if "," in arg else arg
        path = GEOFABRIK_DIR / f"{region_id}.osm.pbf"
        if refresh and path.exists():
            path.unlink()
        print(f"{region_id}: {region_path(region_id, on_progress=lambda s: print(f'  {s}', end='\r'))}")
