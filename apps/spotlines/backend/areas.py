"""The areas the user chose to download ("Download data…"): there the anchor
finder prepares tiles and downloads LiDAR sheets by itself. Outside, the app
stays light: cached tiles only, no sheet downloads, terrain tiles to z17.
Kept on disk as lon/lat rings; tested in UTM (EPSG:25832)."""
from __future__ import annotations

import json
import os
import threading
import time

import shapely
from rasterio.warp import transform
from shapely.geometry import Polygon

from mapengine.cache import CACHE_ROOT

PATH = CACHE_ROOT / "anchors" / "areas.json"
UTM = "EPSG:25832"
_lock = threading.Lock()
_areas: list | None = None   # [{"ring": [[lon, lat], ...], "km2": float, "added": epoch s}]
_union = None                # their union in UTM, prepared; None: no area


def to_utm(ring):
    """A lon/lat ring as a valid UTM (multi)polygon (a self-crossing one keeps all its lobes)."""
    xs, ys = transform("EPSG:4326", UTM, [float(p[0]) for p in ring], [float(p[1]) for p in ring])
    return shapely.make_valid(Polygon(list(zip(xs, ys))))


def _load():
    global _areas, _union
    if _areas is None:
        try:
            _areas = json.loads(PATH.read_text())
        except (OSError, ValueError):
            _areas = []
        _rebuild()


def _rebuild():
    global _union
    _union = shapely.union_all([to_utm(a["ring"]) for a in _areas]) if _areas else None
    if _union is not None:
        shapely.prepare(_union)


def _save():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(json.dumps(_areas))
    tmp.rename(PATH)


def add(ring, km2):
    with _lock:
        _load()
        _areas.append({"ring": [list(map(float, p)) for p in ring], "km2": km2, "added": int(time.time())})
        _rebuild()
        _save()


def clear():
    """Forget every area (the downloaded data stays on disk)."""
    global _areas
    with _lock:
        _areas = []
        _rebuild()
        _save()


def geojson():
    with _lock:
        _load()
        return {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"km2": a["km2"], "added": a["added"]},
             "geometry": {"type": "Polygon", "coordinates": [a["ring"]]}} for a in _areas]}


def covers(geom_utm) -> bool:
    """Whether a UTM geometry touches any chosen area."""
    with _lock:
        _load()
        return _union is not None and _union.intersects(geom_utm)


def covers_box(x0, y0, x1, y1) -> bool:
    return covers(shapely.box(x0, y0, x1, y1))


def covers_wgs(west, south, east, north) -> bool:
    xs, ys = transform("EPSG:4326", UTM, [west, east, west, east], [south, south, north, north])
    return covers_box(min(xs), min(ys), max(xs), max(ys))


def inside(geom_utm, tol=0.01) -> bool:
    """Whether a UTM geometry lies (almost) all within the chosen areas."""
    with _lock:
        _load()
        return _union is not None and geom_utm.difference(_union).area <= tol * max(geom_utm.area, 1.0)
