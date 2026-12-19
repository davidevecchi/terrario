"""Pair enumeration: distance filter + line-of-sight check."""
from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional

import numpy as np
import shapely
from shapely.strtree import STRtree

from .geometry import EARTH_RADIUS, check_los, get_corridor_features
from .landuse import _ALLOWED, sample_landuse_along_line, type_at
from .overpass import Anchor


@dataclass
class Pair:
    anchor_a: Anchor
    anchor_b: Anchor
    distance_m: float
    over_water: bool
    elev_a: Optional[float] = None
    elev_b: Optional[float] = None
    slope_pct: Optional[float] = None
    slope_deg: Optional[float] = None
    terrain_elevs: Optional[list] = None
    dem_lowres: Optional[bool] = None  # some heights not from LiDAR (elevation.fetch_elevations)
    corridor_features: Optional[list] = None
    rig: Optional[dict] = None  # rig heights, clearance, anchor load (main._rig_pairs)
    gap: Optional[np.ndarray] = None  # walker-to-ground gap at 51 points A→B (main._rig_pairs)


# LOS and corridor checks; STRtree is read-only and thread-safe in Shapely 2.x.
_POOL = ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, 4))


def _candidates_numpy(
    lats: np.ndarray, lons: np.ndarray, min_m: float, max_m: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (ii, jj, dists) for all upper-triangle pairs within [min_m, max_m]."""
    if len(lats) < 2:
        return np.array([], dtype=int), np.array([], dtype=int), np.array([])
    # Near pairs from a tree in a plane scaled to equal degrees at the mean latitude
    # (valid for the ≤ 0.1° bbox the API enforces; 1 % margin), then the haversine.
    pts = shapely.points(lons * math.cos(math.radians(float(np.mean(lats)))), lats)
    ii, jj = STRtree(pts).query(pts, predicate="dwithin", distance=max_m / 111_111 * 1.01)
    ii, jj = ii[ii < jj], jj[ii < jj]
    la1, la2 = np.radians(lats[ii]), np.radians(lats[jj])
    a = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin(np.radians(lons[jj] - lons[ii]) / 2) ** 2
    d = 2 * EARTH_RADIUS * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    ok = (d >= min_m) & (d <= max_m)
    return ii[ok], jj[ok], d[ok]


def get_distance_candidates(
    anchors: list[Anchor],
    min_m: float,
    max_m: float,
) -> list[Pair]:
    """Return all anchor pairs within [min_m, max_m] with no geometry checks."""
    lats = np.array([a.lat for a in anchors])
    lons = np.array([a.lon for a in anchors])
    pairs = []
    for i, j, d in zip(*_candidates_numpy(lats, lons, min_m, max_m)):
        a, b = anchors[i], anchors[j]
        if b.lon < a.lon or (b.lon == a.lon and b.lat > a.lat):
            a, b = b, a
        pairs.append(Pair(a, b, float(d), False))
    return pairs


def apply_los_buffer(
    pairs: list[Pair],
    element_tree: STRtree,
    records: list,
    clearance_m: float = 0.0,
) -> list[Pair]:
    """Apply LOS + buffer check to a list of distance-valid pairs (up to 4 threads).

    Mutates each surviving pair's over_water field in-place.
    """
    def _check(p: Pair):
        return check_los(p.anchor_a, p.anchor_b, element_tree, records, clearance_m=clearance_m)

    kept = []
    for p, (ok, over_water) in zip(pairs, _POOL.map(_check, pairs)):
        if ok:
            p.over_water = over_water
            kept.append(p)
    return kept


def compute_corridor_landuse(
    pairs: list[Pair],
    lab,
    south: float, west: float, north: float, east: float,
) -> None:
    """Append landuse features (lab: landuse.labels output) to each pair's corridor_features."""
    for p in pairs:
        lu = sample_landuse_along_line(
            lab, (south, west, north, east),
            p.anchor_a.lat, p.anchor_a.lon, p.anchor_b.lat, p.anchor_b.lon,
        )
        if lu:
            p.corridor_features = (p.corridor_features or []) + lu


def compute_corridor_features(
    pairs: list[Pair],
    element_tree: STRtree,
    records: list,
    clearance_m: float,
    mid_lat: float,
) -> None:
    """Populate corridor_features on each pair in parallel (called after slope filtering)."""
    def _one(p: Pair):
        return get_corridor_features(p.anchor_a, p.anchor_b, clearance_m, element_tree, records, mid_lat)

    for p, features in zip(pairs, _POOL.map(_one, pairs)):
        p.corridor_features = features


def filter_anchors_by_terrain(
    anchors: list,
    lab,
    south: float, west: float, north: float, east: float,
) -> list:
    """Drop anchors whose position falls in a blocking landuse zone (lab:
    landuse.labels output, or None to keep all)."""
    if lab is None:
        return anchors
    kept = []
    for a in anchors:
        a.terrain = lu = type_at(lab, (south, west, north, east), a.lat, a.lon)
        if not lu or lu in _ALLOWED:
            kept.append(a)
    return kept


def filter_landuse_blockers(pairs: list[Pair]) -> list[Pair]:
    """Drop pairs whose centerline crosses a blocking landuse zone."""
    return [
        p for p in pairs
        if not any(
            f["is_blocker"] and f["segments"] and f["category"] == "osmlanduse"
            for f in (p.corridor_features or [])
        )
    ]


def filter_low_blockers(pairs: list[Pair], min_height_m: float) -> list[Pair]:
    """Drop pairs with a blocking corridor feature (OSM or landuse) where the walker
    is less than min_height_m above the ground. Higher up, the line passes over it.
    Needs p.gap (main._rig_pairs) and p.corridor_features."""
    def blocked(p: Pair) -> bool:
        low = p.gap < min_height_m
        k = len(low) - 1
        return any(
            low[math.floor(s["t_start"] * k):math.ceil(s["t_end"] * k) + 1].any()
            for f in p.corridor_features or [] if f["is_blocker"]
            for s in f["segments"]
        )
    return [p for p in pairs if not blocked(p)]
