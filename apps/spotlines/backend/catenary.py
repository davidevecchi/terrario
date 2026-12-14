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


_GL3 = ((-np.sqrt(0.6), 5 / 9), (0.0, 8 / 9), (np.sqrt(0.6), 5 / 9))  # 3-point Gauss rule on [-1, 1]


def strain_fn(el):
    """strain(T) of a webbing from its elongation table el = [(kN, %), ...]: T in N, strain a
    fraction, arrays in and out. A monotone cubic through (0, 0) and the points (slopes: the
    harmonic mean of the neighbouring secants, the end secants at the ends), straight on past the
    last point; one point = a linear webbing. A point that does not raise the strain is dropped.
    `.ea` = the secant stiffness at the last point [N]. The frontend's constants.js strainFn."""
    x, y = [0.0], [0.0]
    for k, p in sorted((float(k), float(p)) for k, p in el if k > 0 and p > 0):
        if k * 1000 > x[-1] and p / 100 > y[-1]:
            x.append(k * 1000)
            y.append(p / 100)
    if len(x) < 2:
        x, y = [0.0, 5000.0], [0.0, 0.0333]
    x, y = np.array(x), np.array(y)
    h = np.diff(x)
    dl = np.diff(y) / h
    d = np.empty_like(x)
    d[0], d[-1] = dl[0], dl[-1]
    d[1:-1] = 2 * dl[:-1] * dl[1:] / (dl[:-1] + dl[1:])

    def f(T):
        T = np.maximum(np.asarray(T, float), 0.0)
        i = np.clip(np.searchsorted(x, T, side="right") - 1, 0, len(x) - 2)
        t = (T - x[i]) / h[i]
        t2, t3 = t * t, t ** 3
        inside = ((2 * t3 - 3 * t2 + 1) * y[i] + (t3 - 2 * t2 + t) * h[i] * d[i]
                  + (3 * t2 - 2 * t3) * y[i + 1] + (t3 - t2) * h[i] * d[i + 1])
        return np.where(T > x[-1], y[-1] + d[-1] * (T - x[-1]), inside)

    f.ea = x[-1] / y[-1]
    return f


def secant(EA):
    """Stiffness [N] of a model: the number, or a strain function's `.ea`."""
    return EA.ea if callable(EA) else EA


def _cat_at(H, V, s, w, EA):
    """(x, y) at natural arc length s along an elastic catenary segment whose
    downward tension component is V at its start. EA: stiffness [N] (strain = T / EA, closed
    form) or a strain(T) function (the stretch is integrated along the arc)."""
    Vs = V - w * s
    if callable(EA):
        ex = ey = 0.0
        for u, g in _GL3:
            Vi = V - w * s * (1 + u) / 2
            Ti = np.hypot(H, Vi)
            e = EA(Ti)
            ex = ex + g * e * H / Ti
            ey = ey + g * e * Vi / Ti
        ex, ey = ex * s / 2, ey * s / 2
    else:
        ex = H * s / EA
        ey = (V * s - w * s * s / 2) / EA
    x = ex + H / w * (np.arcsinh(V / H) - np.arcsinh(Vs / H))
    y = ey + (np.hypot(H, V) - np.hypot(H, Vs)) / w
    return x, y


def _arc(H, V, s, w, EA):
    """Stretched length of a segment of natural length s whose downward tension component is V at
    its start: s × (1 + the mean strain along it), 3-point Gauss as _cat_at."""
    e = 0.0
    for u, g in _GL3:
        T = np.hypot(H, V - w * s * (1 + u) / 2)
        e = e + g * (EA(T) if callable(EA) else T / EA)
    return s * (1 + e / 2)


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
    with nobody on them. Arrays broadcast (H0 too: one tension per line); NaN where the solver fails."""
    d, h, H0 = np.broadcast_arrays(np.asarray(d, float), np.asarray(h, float), np.asarray(H0, float))
    Lg = np.hypot(d, h)
    H0r = H0.ravel()

    def f(z):
        V, L = z[:, 0], z[:, 1]
        x, y = _cat_at(H0r, V, L, w, EA)
        return np.where((L > 0)[:, None], np.stack([x - d.ravel(), y + h.ravel()], axis=1), 1e9)

    z0 = np.stack([(-H0 * h / d + w * Lg / 2).ravel(), (Lg * (1 - H0 / secant(EA))).ravel()], axis=1)
    z, ok = _newton(f, z0)
    return np.where(ok, z[:, 1], np.nan).reshape(d.shape)


def solve_loaded(d, h, L0, w, EA, W, H0, t, arc=False):
    """Walker at horizontal fraction t of the span (arrays broadcast together).
    Returns (sag, TA, TB): the walker's drop below A [m] (y down), and the static
    tension at each anchor [N]; NaN where the solver fails. arc: also the line's stretched length [m]."""
    shape = np.broadcast_shapes(*(np.shape(v) for v in (d, h, L0, t, H0)))
    d, h, L0, t, H0 = (a.ravel() for a in np.broadcast_arrays(*(np.asarray(v, float) for v in (d, h, L0, t, H0))))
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
    z0 = np.stack([H0, -H0 * h / d + W * (1 - t) + w * L0 / 2, t * L0], axis=1)
    z, ok = _newton(f, z0)
    H, V1, L1 = z[:, 0], z[:, 1], z[:, 2]
    _, sag = _cat_at(H, V1, L1, w, EA)
    TA = np.hypot(H, V1)
    TB = np.hypot(H, V1 - w * L0 - W)
    nan = lambda a: np.where(ok, a, np.nan).reshape(shape)
    if arc:
        return nan(sag), nan(TA), nan(TB), nan(_arc(H, V1, L1, w, EA) + _arc(H, V1 - w * L1 - W, L0 - L1, w, EA))
    return nan(sag), nan(TA), nan(TB)


def solve_h0_for_sag(d, h, w, EA, W, sag, iters=14):
    """Pre-tension H0 [N] of each line at which the walker W at mid-span hangs `sag` (a fraction
    of the span) below the chord; NaN where there is none. Bisection on log H0 for all lines
    at once (the sag falls as H0 rises; a failed solve counts as too soft), as the frontend's
    `_solveH0ForSag`."""
    d, h = np.broadcast_arrays(np.asarray(d, float), np.asarray(h, float))
    sag_at = lambda H0: np.where(np.isnan(s := solve_loaded(d, h, solve_unloaded(d, h, H0, w, EA), w, EA, W, H0, 0.5)[0]),
                                 np.inf, (s + h / 2) / d)
    lo, hi = np.full(d.shape, np.log(50.0)), np.full(d.shape, np.log(min(0.3 * secant(EA), 1e6)))
    for _ in range(iters):
        mid = (lo + hi) / 2
        soft = sag_at(np.exp(mid)) > sag
        lo, hi = np.where(soft, mid, lo), np.where(soft, hi, mid)
    H0 = np.exp(hi)
    return np.where(np.abs(sag_at(H0) - sag) < 0.01 * sag, H0, np.nan)


def rig(d, ground, rig_a, rig_b, min_clear, H0, w, EA, W, dyn=1.0, sag=None):
    """Clearance and anchor load for many lines at once, rigged at the given heights.

    d: (P,) spans [m]. ground: (P, K) ground heights from A to B, K evenly spaced.
    rig_a, rig_b: (P,) or scalar rig heights above the ends' ground [m]
    (anchors.rig_height: max(1.5 m, CHM / 4)). The walker (static weight W) must keep
    min_clear above the ground wherever they stand.
    w is the weight per metre hanging on the main line: its own plus a backup's.
    With sag (the walker's mid-span sag as a fraction of the span) the pre-tension is solved
    per line from it (solve_h0_for_sag; H0 is then ignored): a long line weighs more.
    The anchor load is the peak with the walker's force bounced to W·dyn (the
    pre-tension does not bounce, so scaling the tension itself would overstate it).

    Returns dict of (P,) arrays: h0 [N] (the pre-tension used), rig_a, rig_b [m], clearance [m] (least walker-to-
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
    rig_a, rig_b = (np.broadcast_to(np.asarray(r, float), (P,)) for r in (rig_a, rig_b))
    h = eB + rig_b - eA - rig_a
    H0 = solve_h0_for_sag(d, h, w, EA, W, sag) if sag is not None else np.full(P, float(H0))
    L0 = solve_unloaded(d, h, H0, w, EA)
    sag_w, _, _ = solve_loaded(d[:, None], h[:, None], L0[:, None], w, EA, W, H0[:, None], tw[None, :])
    chord_w = -h[:, None] * tw  # A→B straight line at the walker, y down
    below = np.concatenate([np.zeros((P, 1)), sag_w - chord_w, np.zeros((P, 1))], axis=1)
    drop = np.stack([np.interp(tk, np.r_[0, tw, 1], row) for row in below])  # sag below chord
    line = (eA + rig_a)[:, None] * (1 - tk) + (eB + rig_b)[:, None] * tk
    clearance = np.where(inner, line - drop - g, np.inf).min(axis=1)
    _, TA, TB = solve_loaded(d[:, None], h[:, None], L0[:, None], w, EA, W * dyn, H0[:, None], tw[None, :])
    load = np.fmax(np.fmax.reduce(TA, axis=1), np.fmax.reduce(TB, axis=1))
    bad = ~np.isfinite(g).all(axis=1) | ~np.isfinite(h) | np.isnan(sag_w).any(axis=1) | np.isnan(load)
    nan = lambda a: np.where(bad, np.nan, a)
    return {
        "h0": nan(H0), "rig_a": nan(rig_a), "rig_b": nan(rig_b),
        "clearance": nan(clearance), "load": nan(load),
        "ok": ~bad & (clearance >= min_clear - 1e-3),
        "gap": np.where(bad[:, None], np.nan, line - drop - g),
    }
