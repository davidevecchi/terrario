"""Elevation sampling: the engine's DEM sources (mapengine.dem) with Open-Meteo API fallback."""
from __future__ import annotations

import math
import time
from typing import Optional

import numpy as np
import requests
from numpy.lib.stride_tricks import sliding_window_view

from .analysis import Pair
from .geometry import haversine_m
from mapengine.dem import SOURCES, sample_points

_LIDAR = {s["name"] for s in SOURCES}

_SAMPLES = 10

_OM_URL   = "https://api.open-meteo.com/v1/elevation"
_OM_BATCH = 100
_OM_SLEEP = 0.15


def fetch_elevations(pairs: list[Pair]) -> None:
    """Sample terrain elevations and mutate pairs in-place.

    Uses the engine's DEM (cached PAT LiDAR, else Mapterhorn tiles); falls back
    to the Open-Meteo API for any point nothing answered.
    """
    if not pairs:
        return

    # One sample per distinct point: pairs share their anchors.
    idx: dict[tuple[float, float], int] = {}
    keys = [[idx.setdefault((round(la, 7), round(lo, 7)), len(idx))
             for la, lo in _interpolate(p.anchor_a.lat, p.anchor_a.lon, p.anchor_b.lat, p.anchor_b.lon, _SAMPLES)]
            for p in pairs]
    elevs, srcs = _heights([k[0] for k in idx], [k[1] for k in idx])
    for pair, ks in zip(pairs, keys):
        terrain = [None if elevs[i] is None else round(elevs[i], 1) for i in ks]
        pair.terrain_elevs, pair.elev_a, pair.elev_b = terrain, terrain[0], terrain[-1]
        pair.dem_lowres = any(srcs[i] not in _LIDAR for i in ks)
        if terrain[0] is not None and terrain[-1] is not None and pair.distance_m > 0:
            diff = abs(terrain[-1] - terrain[0])
            pair.slope_pct = round(diff / pair.distance_m * 100, 1)
            pair.slope_deg = round(math.degrees(math.atan(diff / pair.distance_m)), 1)


def profile(lat_a: float, lon_a: float, lat_b: float, lon_b: float,
            step_m: float = 0.5, max_n: int = 801) -> list[Optional[float]]:
    """Ground heights every step_m from A to B (both ends included, at most
    max_n points): the high-res profile for one line's detail chart.
    Same sources as fetch_elevations, so the ends match elev_a / elev_b."""
    n = min(max_n, max(2, math.ceil(haversine_m(lat_a, lon_a, lat_b, lon_b) / step_m) + 1))
    pts = _interpolate(lat_a, lon_a, lat_b, lon_b, n)
    return [round(e, 2) if e is not None else None
            for e in _heights([p[0] for p in pts], [p[1] for p in pts])[0]]


OWN_CROWN_M = 3.0  # an anchor's own tree: the DSM is ignored this close to each end


def merge_surface(ground, dsm):
    """The surface a line must clear: the DSM (tree tops, roofs) where known, never below the ground."""
    ground, dsm = np.asarray(ground, float), np.asarray(dsm, float)
    return np.where(np.isfinite(dsm), np.fmax(dsm, ground), ground)


def ground_profiles(pairs: list[Pair], k: int = 51, step_m: float = 0.5, surface=None) -> np.ndarray:
    """(len(pairs), k) ground heights from A to B, evenly spaced; NaN where nothing answers.
    Each inner point is the highest ground within half a spacing of it, sampled about
    every step_m, so a rock or ridge between two points still limits the clearance.
    The ends stay the anchors' own ground. Open-Meteo fills only the k points:
    one request per 100 points would make the dense samples too slow.
    surface: optional (lats, lons) -> DSM heights (NaN: unknown); the profile is then the
    surface (`merge_surface`), the ground within OWN_CROWN_M of each end."""
    ms = [max(1, math.ceil(p.distance_m / step_m / (k - 1))) for p in pairs]
    pts = [pt for p, m in zip(pairs, ms)
           for pt in _interpolate(p.anchor_a.lat, p.anchor_a.lon, p.anchor_b.lat, p.anchor_b.lon, (k - 1) * m + 1)]
    g = np.array(sample_points([la for la, _ in pts], [lo for _, lo in pts]), float)  # None -> NaN
    dsm = np.asarray(surface([la for la, _ in pts], [lo for _, lo in pts]), float) if surface else None
    out = np.empty((len(pairs), k))
    i = 0
    for row, m, p in zip(out, ms, pairs):
        n = (k - 1) * m + 1
        gp = g[i:i + n]
        hole = [j for j in range(0, n, m) if np.isnan(gp[j])]
        if hole:
            om = _fetch_open_meteo([pts[i + j][0] for j in hole], [pts[i + j][1] for j in hole])
            gp[hole] = [np.nan if e is None else e for e in om]
        ends = row[0], row[-1] = gp[0], gp[-1]
        if dsm is not None:
            along = np.linspace(0, p.distance_m, n)
            inner = (along >= OWN_CROWN_M) & (along <= p.distance_m - OWN_CROWN_M)
            gp = np.where(inner, merge_surface(gp, dsm[i:i + n]), gp)
        h = m // 2
        # window j*m covers the dense samples j*m - h .. j*m + h; fmax skips NaN in a window
        row[:] = np.fmax.reduce(sliding_window_view(np.pad(gp, h, mode="edge"), 2 * h + 1)[::m], axis=1)
        row[0], row[-1] = ends
        i += n
    return out


def _heights(lats: list[float], lons: list[float]) -> tuple[list[Optional[float]], list[Optional[str]]]:
    """DEM heights and the source of each; Open-Meteo for any point the DEM couldn't cover."""
    elevs, srcs = sample_points(lats, lons, with_source=True)
    missing = [i for i, e in enumerate(elevs) if e is None]
    if missing:
        om = _fetch_open_meteo([lats[i] for i in missing], [lons[i] for i in missing])
        for idx, e in zip(missing, om):
            if e is not None:
                elevs[idx], srcs[idx] = e, "Open-Meteo"
    return elevs, srcs


def _fetch_open_meteo(lats: list[float], lons: list[float]) -> list[Optional[float]]:
    result: list[Optional[float]] = [None] * len(lats)
    for start in range(0, len(lats), _OM_BATCH):
        end = min(start + _OM_BATCH, len(lats))
        lat_str = ",".join(f"{v:.5f}" for v in lats[start:end])
        lon_str = ",".join(f"{v:.5f}" for v in lons[start:end])
        for attempt in range(3):
            try:
                resp = requests.get(
                    f"{_OM_URL}?latitude={lat_str}&longitude={lon_str}", timeout=30
                )
                resp.raise_for_status()
                for i, elev in enumerate(resp.json().get("elevation", [])):
                    result[start + i] = float(elev)
                break
            except Exception:
                if attempt < 2:
                    time.sleep(0.5)
        if end < len(lats):
            time.sleep(_OM_SLEEP)
    return result


def _interpolate(
    lat1: float, lon1: float,
    lat2: float, lon2: float,
    n: int,
) -> list[list[float]]:
    """n points [lat, lon] evenly spaced from point 1 to point 2."""
    return np.linspace((lat1, lon1), (lat2, lon2), n).tolist()
