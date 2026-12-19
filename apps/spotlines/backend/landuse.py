"""Terrain classification via osmlanduse.org WMS.

One GetMap PNG per bbox covers all point and corridor classification.  Classification is a local nearest-colour lookup against the
hardcoded legend palette — zero extra HTTP requests after the initial fetch.

Legend extracted from:
  GetLegendGraphic?layer=osmlanduse:osm_lulc_combined_osm4eo&bgColor=0xFF0000
"""
from __future__ import annotations

import io
import json
import logging
import math
import pathlib
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import groupby

import numpy as np
import requests
from PIL import Image

from mapengine.dem import merc

log = logging.getLogger(__name__)

_WMS          = "https://maps.heigit.org/osmlanduse/wms"
_LAYER_CLASSIC = "osmlanduse:osm_lulc"
_LAYER_FILLED  = "osmlanduse:osm_lulc_combined_osm4eo"
_TIMEOUT = 15
_MAP_W   = 1024
_MAP_H   = 1024


# ── Type metadata from osmlanduse.json ───────────────────────────────────────

_TYPES: dict = json.loads(
    (pathlib.Path(__file__).parent / "osmlanduse.json").read_text()
)
_ALLOWED: frozenset[str] = frozenset(k for k, v in _TYPES.items() if v["allowed"])
_WATER:   frozenset[str] = frozenset(k for k, v in _TYPES.items() if v["water"])

# ── Legend palette ────────────────────────────────────────────────────────────
# Exact colours extracted from the WMS GetLegendGraphic PNG, mapped to short
# lowercase type labels consistent with existing OSM-based obs entries.

_PALETTE: list[tuple[tuple[int, int, int], str]] = [
    ((230,   0,  77), "urban"),           # Urban fabric
    ((255, 255, 168), "arable"),          # Arable land
    (( 77, 255,   0), "forest"),          # Forests
    ((204,  77, 242), "industrial"),      # Industrial, commercial and transport units
    ((255, 166, 255), "park"),            # Artificial, non-agricultural vegetated areas
    ((166,   0, 204), "quarry"),          # Mine, dump and construction sites
    ((230, 230,  77), "meadow"),          # Pastures
    ((230, 128,   0), "permanent_crops"), # Permanent crops
    ((  0, 204, 242), "water"),           # Water bodies
    ((230, 230, 230), "bare"),            # Open spaces with little or no vegetation
    ((204, 242,  77), "scrub"),           # Shrub and/or herbaceous vegetation associations
    ((166, 166, 255), "wetland"),         # Wetlands
    ((230, 230, 255), "coastal_wetland"), # Coastal wetlands
]

_LABELS = [t for _, t in _PALETTE]
_PAL = np.array([c for c, _ in _PALETTE], np.int32)
# Blocking flag per label index; the extra False at the end is what index -1 (no landuse) reads.
_BLOCKED = np.array([t not in _ALLOWED for t in _LABELS] + [False])


def labels(img: Image.Image) -> np.ndarray:
    """Nearest palette index per pixel, -1 where transparent. The filled WMS layer
    is exhaustive for all land, so no distance cutoff is needed."""
    rgba = np.asarray(img.convert("RGBA")).astype(np.int32)
    lab = np.stack([((rgba[..., :3] - c) ** 2).sum(-1) for c in _PAL]).argmin(0).astype(np.int16)
    lab[rgba[..., 3] < 128] = -1
    return lab


def type_at(lab: np.ndarray, bbox: tuple, lat: float, lon: float) -> str:
    """Landuse label of the pixel under (lat, lon) in labels() output; "" when none."""
    south, west, north, east = bbox
    h, w = lab.shape
    px = max(0, min(w - 1, int((lon - west) / (east - west) * w)))
    py = max(0, min(h - 1, int((north - lat) / (north - south) * h)))
    i = lab[py, px]
    return _LABELS[i] if i >= 0 else ""


# ── Raster fetch / cache ──────────────────────────────────────────────────────

def _fetch_layer(layer: str, bbox_str: str) -> Image.Image | None:
    params = {
        "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
        "LAYERS": layer, "STYLES": "",
        "FORMAT": "image/png", "TRANSPARENT": "TRUE",
        "WIDTH": _MAP_W, "HEIGHT": _MAP_H,
        "BBOX": bbox_str, "SRS": "EPSG:3857",
    }
    try:
        resp = requests.get(_WMS, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception as exc:
        log.warning("GetMap %s failed: %s", layer, exc)
        return None


def get_or_fetch_raster(south, west, north, east) -> Image.Image | None:
    """The landuse image (RGBA) for the bbox; None when the WMS gives nothing
    (not cached, so the next call tries again)."""
    try:
        return _raster(round(south, 3), round(west, 3), round(north, 3), round(east, 3))
    except RuntimeError:
        return None


def fetch_labels(south, west, north, east) -> np.ndarray | None:
    """labels() of the bbox's landuse image, or None."""
    img = get_or_fetch_raster(south, west, north, east)
    return None if img is None else labels(img)


@lru_cache(maxsize=16)
def _raster(south, west, north, east) -> Image.Image:
    x0, y0 = merc(west, south)
    x1, y1 = merc(east, north)
    bbox_str = f"{x0},{y0},{x1},{y1}"

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_classic = ex.submit(_fetch_layer, _LAYER_CLASSIC, bbox_str)
        f_filled  = ex.submit(_fetch_layer, _LAYER_FILLED,  bbox_str)
        classic, filled = f_classic.result(), f_filled.result()

    if classic is None and filled is None:
        raise RuntimeError("osmlanduse WMS gave no image")
    if classic is None:
        return filled
    if filled is None:
        return classic
    # Hard-threshold the classic alpha before compositing so partial-alpha
    # pixels (anti-aliased tile edges) don't produce blended RGB values that
    # fall outside every palette entry and are silently treated as unblocked.
    mask = classic.getchannel("A").point(lambda p: 255 if p >= 128 else 0)
    return Image.composite(classic, filled, mask)


def sample_landuse_along_line(
    lab: np.ndarray, bbox: tuple,
    lat_a: float, lon_a: float, lat_b: float, lon_b: float,
) -> list[dict]:
    """Sample landuse along the centreline and return tiling, non-overlapping segments.

    Classifies 51 equally-spaced points along the centreline (no perpendicular
    buffer). Consecutive same-type points merge into one run; the t-values
    tile [0, 1] exactly so the SVG strip and the bar strip always match.
    """
    N = 51   # number of sample points; step = 1/50
    types = [type_at(lab, bbox, lat_a + i / (N - 1) * (lat_b - lat_a),
                     lon_a + i / (N - 1) * (lon_b - lon_a)) for i in range(N)]

    features: list[dict] = []
    i = 0
    for lu, run in groupby(types):
        n = len(list(run))
        if lu:
            features.append({
                "category": "osmlanduse",
                "label":     lu.replace("_", " ").capitalize(),
                "name":      None,
                "is_blocker": lu not in _ALLOWED,
                "is_water":   lu in _WATER,
                "color":     _TYPES.get(lu, {}).get("color") or "#64748b",
                "tags":      {},
                "segments":  [{"t_start": round(i / (N - 1), 4),
                               "t_end": round(min((i + n) / (N - 1), 1.0), 4)}],
            })
        i += n
    return features


def check_landuse_blocker(
    lat_a: float, lon_a: float,
    lat_b: float, lon_b: float,
    south: float, west: float, north: float, east: float,
    lab: np.ndarray | None,
    clearance_m: float = 0.0,
) -> bool:
    """True if any pixel (labels() output) whose centre lies in the corridor
    rectangle (A to B, clearance_m each side, at least 0.5 m so the centreline
    pixels always count) is blocking landuse."""
    if lab is None:
        return False
    h, w = lab.shape
    clr = max(clearance_m, 0.5)
    mx = 111_111 * max(math.cos(math.radians((lat_a + lat_b) / 2)), 0.001)  # metres per degree of lon
    ppx, ppy = w / (east - west), h / (north - south)                         # pixels per degree
    # The corridor's bounding box in pixels, one pixel of margin
    c0 = max(0, int((min(lon_a, lon_b) - west - clr / mx) * ppx) - 1)
    c1 = min(w - 1, int((max(lon_a, lon_b) - west + clr / mx) * ppx) + 1)
    r0 = max(0, int((north - max(lat_a, lat_b) - clr / 111_111) * ppy) - 1)
    r1 = min(h - 1, int((north - min(lat_a, lat_b) + clr / 111_111) * ppy) + 1)
    # Pixel centres in metres from A (x east, y north), projected onto A→B
    x = ((np.arange(c0, c1 + 1) + 0.5) / ppx + west - lon_a)[None, :] * mx
    y = (north - (np.arange(r0, r1 + 1) + 0.5) / ppy - lat_a)[:, None] * 111_111
    dx, dy = (lon_b - lon_a) * mx, (lat_b - lat_a) * 111_111
    len2 = dx * dx + dy * dy
    if len2 == 0 or c0 > c1 or r0 > r1:
        return False
    t = (x * dx + y * dy) / len2
    inside = (t >= 0) & (t <= 1) & (np.hypot(x - t * dx, y - t * dy) <= clr)
    return bool(_BLOCKED[lab[r0:r1 + 1, c0:c1 + 1][inside]].any())
