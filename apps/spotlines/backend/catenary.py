"""Elastic catenary of a slackline under a walker, and the rig heights that suit it.

Python port of frontend/js/catenary.js (same model), vectorised with numpy so a
whole /spots result solves at once.

Model: webbing of axial stiffness EA [N] and weight w [N/m] of natural length,
pre-tensioned to a horizontal tension H0 [N] with nobody on it; a walker adds a
vertical point load W [N]. The horizontal tension H is the same along the line
(it rises from H0 as the webbing stretches under the walker -- the effect that
matters: W·L/4H with H0 over-states the sag by up to ~100 %).

Coordinates per line: x along the span from anchor A, y DOWN from A (sag > 0);
B sits at (d, -h), h = B's height above A.
"""
from __future__ import annotations

import numpy as np

N_WALK = 24  # walker positions t = 1/25 .. 24/25, like the frontend's locus


def _cat_at(H, V, s, w, EA):
    """(x, y) at natural arc length s along an elastic catenary segment whose
    downward tension component is V at its start."""
    Vs = V - w * s
    x = H * s / EA + H / w * (np.arcsinh(V / H) - np.arcsinh(Vs / H))
    y = (V * s - w * s * s / 2) / EA + (np.hypot(H, V) - np.hypot(H, Vs)) / w
    return x, y


def _newton(f, x0, iters=80, tol=1e-7, dx=1e-6):
    """Vectorised Newton-Raphson, finite-difference Jacobian (as the JS solver).
    f maps (n, k) -> (n, k). Returns (x, ok); ok is False where it did not converge."""
    x = np.array(x0, dtype=float)
    n, k = x.shape
    ok = np.zeros(n, dtype=bool)
    with np.errstate(all="ignore"):
        for _ in range(iters):
            r = f(x)
            ok = np.all(np.abs(r) < tol, axis=1)
            todo = ~ok & np.all(np.isfinite(r), axis=1)
            if not todo.any():
                break
            step = dx * np.maximum(1.0, np.abs(x))  # relative: H is ~1e4 N, L1 ~1e1 m
            J = np.stack([(f(x + step[:, j:j + 1] * np.eye(k)[j]) - r) / step[:, j:j + 1]
                          for j in range(k)], axis=2)[todo]
            good = np.abs(np.linalg.det(J)) > 1e-14
            idx = np.flatnonzero(todo)[good]
            x[idx] -= np.linalg.solve(J[good], r[idx][..., None])[..., 0]
    return x, ok


def solve_unloaded(d, h, H0, w, EA):
    """Natural length L0 [m] of lines spanning (d, rise h) at horizontal tension H0
    with nobody on them. Arrays broadcast; NaN where the solver fails."""
    d, h = np.broadcast_arrays(np.asarray(d, float), np.asarray(h, float))
    Lg = np.hypot(d, h)

    def f(z):
        V, L = z[:, 0], z[:, 1]
        x, y = _cat_at(H0, V, L, w, EA)
        return np.where((L > 0)[:, None], np.stack([x - d.ravel(), y + h.ravel()], axis=1), 1e9)

    z0 = np.stack([(-H0 * h / d + w * Lg / 2).ravel(), (Lg * (1 - H0 / EA)).ravel()], axis=1)
    z, ok = _newton(f, z0)
    return np.where(ok, z[:, 1], np.nan).reshape(d.shape)


def solve_loaded(d, h, L0, w, EA, W, H0, t):
    """Walker at horizontal fraction t of the span (arrays broadcast together).
    Returns (sag, TA, TB): the walker's drop below A [m] (y down), and the static
    tension at each anchor [N]; NaN where the solver fails."""
    shape = np.broadcast_shapes(*(np.shape(v) for v in (d, h, L0, t)))
    d, h, L0, t = (a.ravel() for a in np.broadcast_arrays(*(np.asarray(v, float) for v in (d, h, L0, t))))
    xw = t * d

    def f(z):
        H, V1, L1 = z[:, 0], z[:, 1], z[:, 2]
        L2, V2 = L0 - L1, V1 - w * L1 - W
        x1, y1 = _cat_at(H, V1, L1, w, EA)
        x2, y2 = _cat_at(H, V2, L2, w, EA)
        r = np.stack([x1 - xw, x2 - (d - xw), y1 + y2 + h], axis=1)
        valid = (H >= 1) & (L1 > 0.005 * L0) & (L1 < 0.995 * L0)
        return np.where(valid[:, None], r, 1e9)

    # Taut-string guess: the walker's load shared by lever arms, plus half the rope.
    z0 = np.stack([np.full_like(d, H0), -H0 * h / d + W * (1 - t) + w * L0 / 2, t * L0], axis=1)
    z, ok = _newton(f, z0)
    H, V1, L1 = z[:, 0], z[:, 1], z[:, 2]
    _, sag = _cat_at(H, V1, L1, w, EA)
    TA = np.hypot(H, V1)
    TB = np.hypot(H, V1 - w * L0 - W)
    nan = lambda a: np.where(ok, a, np.nan).reshape(shape)
    return nan(sag), nan(TA), nan(TB)


def rig(d, ground, max_rig, min_clear, H0, w, EA, W, dyn=1.0):
    """Rig heights for many lines at once: as much space below and as little slope
    as the anchors allow.

    d: (P,) spans [m]. ground: (P, K) ground heights from A to B, K evenly spaced.
    The anchor on lower ground goes to max_rig (raising it helps both goals); the
    one on higher ground comes down towards a level line only as far as the walker
    keeps min_clear above the ground wherever they stand (static walker weight W).
    w is the weight per metre hanging on the main line: its own plus a backup's.
    The anchor load is the peak with the walker's force bounced to W·dyn (the
    pre-tension does not bounce, so scaling the tension itself would overstate it).

    Returns dict of (P,) arrays: rig_a, rig_b [m], clearance [m] (least walker-to-
    ground gap), load [N] (peak anchor tension, bouncing), ok (clearance reached),
    and gap: (P, K) walker-to-ground gap at each ground point (at the anchors: the
    rig height).
    NaN / False where the ground has gaps or the solver fails.
    """
    d = np.asarray(d, float)
    g = np.asarray(ground, float)
    P, K = g.shape
    tk = np.linspace(0, 1, K)
    inner = (tk >= 1 / (N_WALK + 1)) & (tk <= N_WALK / (N_WALK + 1))  # where a walker can stand
    tw = np.arange(1, N_WALK + 1) / (N_WALK + 1)
    eA, eB = g[:, 0], g[:, -1]
    a_high = eA > eB
    flip = lambda a, b: (np.where(a_high, b, a), np.where(a_high, a, b))

    # Work with "lo" = lower-ground anchor at max_rig, "hi" = the other; u = hi's weight.
    e_lo, e_hi = flip(eA, eB)
    u = np.where(a_high[:, None], 1 - tk, tk)
    level = np.clip(e_lo + max_rig - e_hi, 0, max_rig)
    rig_hi = level
    for _ in range(2):  # the sag depends a little on the rise: solve, re-rig, solve again
        rig_a, rig_b = flip(np.full(P, float(max_rig)), rig_hi)
        h = eB + rig_b - eA - rig_a
        L0 = solve_unloaded(d, h, H0, w, EA)
        sag_w, TA, TB = solve_loaded(d[:, None], h[:, None], L0[:, None], w, EA, W, H0, tw[None, :])
        chord_w = -h[:, None] * tw  # A→B straight line at the walker, y down
        below = np.concatenate([np.zeros((P, 1)), sag_w - chord_w, np.zeros((P, 1))], axis=1)
        drop = np.stack([np.interp(tk, np.r_[0, tw, 1], row) for row in below])  # sag below chord
        # gap(k) = line(k) - drop(k) - ground(k) >= min_clear, line linear in rig_hi:
        line_wo_hi = (e_lo + max_rig)[:, None] * (1 - u) + e_hi[:, None] * u
        need = np.where(inner, (min_clear + drop + g - line_wo_hi) / np.where(u > 0, u, np.nan), -np.inf)
        rig_hi = np.maximum(level, np.fmax.reduce(need, axis=1))
        rig_hi = np.where(np.isfinite(rig_hi), rig_hi, max_rig)
        rig_hi = np.clip(rig_hi, 0, None)
    ok_hi = rig_hi <= max_rig + 1e-6
    rig_hi = np.minimum(rig_hi, max_rig)
    rig_a, rig_b = flip(np.full(P, float(max_rig)), rig_hi)
    line = (eA + rig_a)[:, None] * (1 - tk) + (eB + rig_b)[:, None] * tk
    clearance = np.where(inner, line - drop - g, np.inf).min(axis=1)
    _, TA, TB = solve_loaded(d[:, None], h[:, None], L0[:, None], w, EA, W * dyn, H0, tw[None, :])
    load = np.fmax(np.fmax.reduce(TA, axis=1), np.fmax.reduce(TB, axis=1))
    bad = ~np.isfinite(g).all(axis=1) | np.isnan(sag_w).any(axis=1) | np.isnan(load)
    nan = lambda a: np.where(bad, np.nan, a)
    return {
        "rig_a": nan(rig_a), "rig_b": nan(rig_b),
        "clearance": nan(clearance), "load": nan(load),
        "ok": ~bad & ok_hi & (clearance >= min_clear - 1e-3),
        "gap": np.where(bad[:, None], np.nan, line - drop - g),
    }
