"""Tests for elevation.py -- the rig's ground profile keeps narrow bumps."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np

from backend import elevation
from backend.analysis import Pair
from backend.overpass import Anchor


def test_ground_profile_keeps_bump_between_points(monkeypatch):
    # 200 m line due north at 100 m ground, with a 0.5 m wide, 8 m high rock at 41.2 % of
    # the span: between two of the 51 points (4 m apart), so plain sampling misses it.
    lat0, lon0, d = 46.0, 11.0, 200.0
    dlat = d / 111_195
    rock = lat0 + 0.412 * dlat

    def fake(lats, lons, **_):
        return [108.0 if abs(la - rock) * 111_195 < 0.3 else 100.0 for la in lats]

    monkeypatch.setattr(elevation, "sample_points", fake)
    p = Pair(Anchor(1, lat0, lon0, {}, "tree"), Anchor(2, lat0 + dlat, lon0, {}, "tree"), d, False)
    g = elevation.ground_profiles([p])
    assert g.shape == (1, 51)
    assert g[0].max() == 108.0                       # the rock is seen...
    assert (g[0] == 108.0).sum() == 1                # ...at the nearest point only
    assert np.argmax(g[0]) == round(0.412 * 50)
    assert g[0, 0] == g[0, -1] == 100.0              # ends stay the anchors' ground


def test_ground_profile_uses_the_dsm_but_not_at_the_anchors(monkeypatch):
    lat0, lon0, d = 46.0, 11.0, 100.0
    dlat = d / 111_195
    monkeypatch.setattr(elevation, "sample_points", lambda lats, lons, **_: [100.0] * len(lats))
    p = Pair(Anchor(1, lat0, lon0, {}, "tree"), Anchor(2, lat0 + dlat, lon0, {}, "tree"), d, False)
    # 110 m everywhere (a forest canopy), unknown (NaN) in the last third
    dsm = lambda lats, lons: [110.0 if la < lat0 + 0.66 * dlat else np.nan for la in lats]
    g = elevation.ground_profiles([p], surface=dsm)[0]
    assert g[0] == g[-1] == 100.0                    # the ends stay the anchors' ground
    assert g[0] == 100.0 and g[10] == 110.0                            # canopy in the span
    assert g[-5] == 100.0                            # no DSM: the ground
