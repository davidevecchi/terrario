"""backend/catenary.py: elastic catenary under a walker, and rig heights."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import pytest

from backend.catenary import rig, solve_h0_for_sag, solve_loaded, solve_unloaded, strain_fn

G = 9.81
TUBULAR = dict(EA=150e3, w=0.70)
WALKER = 80 * G


def _sag(d, h, H0, t, EA, w, W=WALKER):
    L0 = solve_unloaded(d, h, H0, w, EA)
    return solve_loaded(d, h, L0, w, EA, W, H0, t)


@pytest.mark.parametrize("EA, w, d, H0, t, want", [
    # independent scipy solver (old/compare_sag_models.py), level span, 80 kg
    (150e3, 0.70, 20, 4000, 0.5, 0.8677),
    (150e3, 0.70, 20, 4000, 0.1, 0.3365),
    (1.5e6, 0.07, 30, 3000, 0.5, 0.9660),
    (1.5e6, 0.07, 50, 10000, 0.8, 0.5906),
])
def test_walker_sag_matches_reference(EA, w, d, H0, t, want):
    sag, _, _ = _sag(d, 0.0, H0, t, EA, w)
    assert float(sag) == pytest.approx(want, abs=2e-4)


def test_sloped_line_matches_frontend_solver():
    """B 3 m above A over 20 m (frontend/js/catenary.js gives the same to 1e-7;
    its old initial guess had the slope's sign wrong and failed here)."""
    sag, TA, TB = _sag(20, 3.0, 4000, 0.5, **TUBULAR)
    assert float(sag) == pytest.approx(-0.6274, abs=2e-4)  # y down: the walker is above A
    assert (float(TA), float(TB)) == pytest.approx((4545, 4663), abs=2)


def test_level_line_is_symmetric():
    t = np.array([0.1, 0.3, 0.7, 0.9])
    sag, TA, TB = _sag(20, 0.0, 4000, t, **TUBULAR)
    assert np.allclose(sag, sag[::-1], atol=1e-6)
    assert np.allclose(TA, TB[::-1], rtol=1e-6)


def test_massless_midpoint_matches_v_model():
    """No rope weight: two straight elastic halves, T = EA(2s/L0 - 1), 2T·f/s = W."""
    d, H0, EA = 20.0, 4000.0, 150e3
    L0 = d / (1 + H0 / EA)
    lo, hi = 1e-3, 5.0
    for _ in range(100):
        f = (lo + hi) / 2
        s = np.hypot(d / 2, f)
        lo, hi = (f, hi) if 2 * EA * (2 * s / L0 - 1) * f / s < WALKER else (lo, f)
    sag, _, _ = _sag(d, 0.0, H0, 0.5, EA, 1e-2)  # 1 g/m: weight negligible, (T0-Ts)/w still well-conditioned
    assert float(sag) == pytest.approx(f, abs=1e-3)


def test_tension_rises_under_load():
    """Point-load sag with the pre-tension (W·L/4·H0) over-states the sag."""
    sag, TA, _ = _sag(20, 0.0, 4000, 0.5, **TUBULAR)
    assert float(TA) > 4000 + WALKER / 2
    assert float(sag) < WALKER * 20 / (4 * 4000)


def _rig(ground, d=20.0, rig_a=1.5, rig_b=1.5, min_clear=0.3):
    g = np.atleast_2d(np.asarray(ground, float))
    r = rig(np.full(len(g), d), g, rig_a, rig_b, min_clear, 4000, TUBULAR["w"], TUBULAR["EA"], WALKER)
    return {k: v[0] for k, v in r.items()}


T = np.linspace(0, 1, 51)


def test_rig_level_ground_at_the_given_heights():
    r = _rig(np.full(51, 100.0))
    assert (r["rig_a"], r["rig_b"], r["ok"]) == (1.5, 1.5, True)
    assert r["clearance"] == pytest.approx(1.5 - 0.8677, abs=0.01)  # walker mid-span


def test_rig_keeps_the_heights_it_is_given():
    """No solve: each end stays at its own height (a tree's 1.5 m + CHM / 4), mirrored the same."""
    r = _rig(100 + 3 * T, rig_a=1.5, rig_b=4.0)
    assert (r["rig_a"], r["rig_b"]) == (1.5, 4.0) and r["ok"]
    m = _rig(100 + 3 * (1 - T), rig_a=4.0, rig_b=1.5)
    assert m["clearance"] == pytest.approx(r["clearance"], abs=1e-3)
    assert _rig(np.full(51, 100.0), rig_a=0.5, rig_b=0.5)["ok"] == False  # too low: the walker hits the ground


def test_rig_bump_too_high_is_not_ok():
    r = _rig(100 + 2.0 * np.exp(-((T - 0.5) / 0.08) ** 2))
    assert not r["ok"] and r["clearance"] < 0.3


def test_rig_bounce_raises_load_less_than_proportionally():
    """Only the walker's force bounces, not the pre-tension."""
    g = np.full((1, 51), 100.0)
    load = [rig(np.array([20.0]), g, 1.5, 1.5, 0.3, 4000, 0.7, 150e3, WALKER, dyn)["load"][0] for dyn in (1.0, 2.0)]
    assert load[0] < load[1] < 2 * load[0]


def test_rig_backup_weight_adds_sag():
    g = np.full((1, 51), 100.0)
    main, both = (rig(np.array([60.0]), g, 1.5, 1.5, 0.3, 4000, w, 150e3, WALKER)["clearance"][0] for w in (0.7, 1.4))
    assert both < main


def test_rig_ground_gap_is_unknown():
    g = np.full(51, 100.0)
    g[10] = np.nan
    r = _rig(g)
    assert np.isnan(r["rig_a"]) and not r["ok"]


def test_rig_solves_the_pretension_per_line_from_the_sag():
    """Sag % mode: each line gets the tension at which the walker hangs sag × span at mid-span
    (a long line's own weight needs more tension), and it matches the frontend solver."""
    from backend.catenary import solve_h0_for_sag, solve_loaded, solve_unloaded
    W, w, EA = 70 * 9.81, 1.4, 150e3
    d = np.array([20.0, 100.0, 300.0])
    r = rig(d, np.zeros((3, 51)), 1.5, 1.5, 0.3, 8000, w, EA, W, 2, sag=0.03)
    assert np.all(np.diff(r["h0"]) > 0)  # the heavier the line, the more tension at the same sag
    L0 = solve_unloaded(d, 0.0, r["h0"], w, EA)
    s, _, _ = solve_loaded(d, 0.0, L0, w, EA, W, r["h0"], 0.5)
    assert np.allclose(s / d, 0.03, rtol=0.01)
    assert r["h0"][1] == pytest.approx(solve_h0_for_sag(100.0, 0.0, w, EA, W, 0.03), rel=0.01)  # rig re-rigs: a hair of rise
    assert np.isnan(solve_h0_for_sag(20.0, 0.0, w, EA, W, 1e-9))  # no tension gives that sag
    assert np.allclose(rig(d, np.zeros((3, 51)), 1.5, 1.5, 0.3, 8000, w, EA, W)["h0"], 8000)  # no sag: the one tension


def test_nonlinear_webbing_matches_the_frontend_solver():
    """The elongation table: strain_fn, the integrated stretch in the catenary, and the sag solve
    give the numbers node tests/sag.test.mjs pins (the two solvers are the same model)."""
    f = strain_fn([(1, 1.2), (5, 3.6), (10, 6)])
    assert np.allclose(f(np.array([500, 1000, 3000, 7500, 12000])), [0.0065, 0.012, 0.025333333333333336, 0.04833333333333334, 0.0696])
    W, w = 70 * 9.81, 0.9
    L0 = solve_unloaded(100.0, 5.0, 4000.0, w, f)
    sag, TA, TB = solve_loaded(100.0, 5.0, L0, w, f, W, 4000.0, 0.5)
    assert L0 == pytest.approx(97.13734281991117, abs=1e-6) and sag == pytest.approx(1.4704891314841488, abs=1e-6)
    assert solve_h0_for_sag(100.0, 5.0, w, f, W, 0.04) == pytest.approx(3957.38, rel=1e-3)  # the JS bisection's (50 steps): 3957.380
    one = strain_fn([(5, 3.33)])  # one point: linear, the number EA
    assert solve_unloaded(100.0, 5.0, 4000.0, w, one) == pytest.approx(solve_unloaded(100.0, 5.0, 4000.0, w, 5000 / 0.0333), abs=1e-6)
