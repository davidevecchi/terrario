"""Walking model on a raster: the time to walk between neighbouring cells.

Speed on an edge: v = Tobler(slope) x min(ground factor, the profile's pace) x profile scale (at least v_min).
- on a trail (both cells trail, grade <= the profile's max_grade): factor from the trail grade (1 easy .. 6 hard);
- else: the harmonic mean of the two cells' cover factors (cover class -> factor; 0 = impassable, e.g. water);
- off the trails, a slope above max_slope (a hiker: 40 degrees) and a cliff have no edge; a climber has no limit.
  A trail has no limit: on a 10-30 m DEM a switchback trail climbs the fall line, and Tobler already makes it slow.

Layers (numpy, row 0 = the first row of the grid; the same shape):
  elev (m), passable (bool: for a hiker), trail (uint8 grade, 0 = no trail), cover (uint8 index into COVER).
  cliff (optional, bool): the cells of passable that are False only for a cliff: a climber crosses them.
  levels (optional): bridges (+1) and tunnels (-1), [{"cells": flat cell ids along the way, "level": +-1, "grade": 1..6}].
  Each cell of a level is an extra node (ids from H*W up, in list order). The way is joined to the ground at its two
  end cells only, and its height is a straight line between them: a deck does not follow the gorge below, a tunnel
  does not follow the mountain above.
Tables: data/walk_tables.json (starting values, not calibrated).
"""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import ndimage, sparse

TABLES = json.loads((Path(__file__).parent / "data" / "walk_tables.json").read_text())
TOBLER = TABLES["tobler"]
COVER = list(TABLES["cover"])  # name -> code is the index; "default" is 0
COVER_FACTOR = np.array([TABLES["cover"][c] for c in COVER], np.float32)  # per cover code
GRADE_FACTOR = np.array([0.0] + [TABLES["grade_factor"][str(g)] for g in range(1, 7)], np.float32)
VICTIMS = TABLES["victims"]  # Koester's subject categories: the walk profile of each

# 8 neighbours plus the knight moves: the direction bias drops from ~8 % to ~3 %
NEIGHBOURS = [(dr, dc) for dr in range(-2, 3) for dc in range(-2, 3) if (dr, dc) != (0, 0) and abs(dr) + abs(dc) < 4
              and not (abs(dr) == 2 and abs(dc) == 0) and not (abs(dr) == 0 and abs(dc) == 2)]


@dataclass
class Profile:
    scale: float = 1.0
    max_grade: int = 4
    max_slope: float = 0.84  # None (inf): no limit, and the cliffs are open (a climber)
    v_min: float = 0.05
    pace: float = 1.0  # the share of Tobler's speed that this walker takes at most: on a trail (a search team looks around)
    pace_off: float = 1.0  # and off the trails

    def __post_init__(self):
        if self.max_slope is None:
            self.max_slope = float("inf")

    @classmethod
    def get(cls, name):
        return cls(**TABLES["profiles"][name]) if isinstance(name, str) else name

    @property
    def flat_speed(self):
        return tobler(0) * self.scale  # m/s


def tobler(slope):
    """Walking speed (m/s) on a slope (rise / run): kmh exp(-k |s + offset|), fastest at -5 % (TABLES["tobler"])."""
    return TOBLER["kmh"] / 3.6 * np.exp(-TOBLER["k"] * np.abs(slope + TOBLER["offset"]))


def edge_speed(slope, factor, p):
    """Speed (m/s) on an edge: Tobler x ground factor x profile scale, at least v_min."""
    return np.maximum(tobler(slope) * factor * p.scale, p.v_min)


def _at(a, dr, dc):
    """The window a (row and column slices) moved by (dr, dc)."""
    return slice(a[0].start + dr, a[0].stop + dr), slice(a[1].start + dc, a[1].stop + dc)


def level_nodes(layers):
    """(ground cell, level) of every extra node, in graph() order: two int arrays (empty without levels)."""
    lv = layers.get("levels", [])
    if not lv:
        return np.zeros(0, np.int64), np.zeros(0, np.int8)
    return (np.concatenate([np.asarray(x["cells"], np.int64) for x in lv]),
            np.concatenate([np.full(len(x["cells"]), x["level"], np.int8) for x in lv]))


def passable(layers, p):
    """bool raster: the layers' passable cells for Profile p (the cliffs too if it has no slope limit)."""
    return layers["passable"] | layers["cliff"] if p.max_slope == np.inf and "cliff" in layers else layers["passable"]


def graph(layers, cell, profile="hiker"):
    """Sparse directed matrix of walking times (s) between neighbouring cells (flat index r * W + c); up != down."""
    p = Profile.get(profile)
    elev, can = layers["elev"], passable(layers, p)
    trail = layers.get("trail")
    H, W = elev.shape
    cover = layers.get("cover", np.zeros((H, W), np.uint8))
    cf = COVER_FACTOR[cover]
    idx = np.arange(H * W, dtype=np.int32).reshape(H, W)
    free = can & (cf > 0)
    rows, cols, times = [], [], []
    for dr, dc in NEIGHBOURS:
        a = (slice(max(0, -dr), H - max(0, dr)), slice(max(0, -dc), W - max(0, dc)))
        b = _at(a, dr, dc)
        run = np.float32(cell * np.hypot(dr, dc))
        slope = (elev[b] - elev[a]) / run
        fa, fb = cf[a], cf[b]
        factor = np.where((fa > 0) & (fb > 0), 2 * fa * fb / np.maximum(fa + fb, 1e-9), 0)  # harmonic mean
        factor, limit = np.minimum(factor, p.pace_off), p.max_slope
        if trail is not None:
            g = np.maximum(trail[a], trail[b])
            on = (trail[a] > 0) & (trail[b] > 0) & (g <= p.max_grade)
            factor = np.where(on, np.minimum(GRADE_FACTOR[g], p.pace), factor)
            limit = np.where(on, np.inf, limit)
        ok = can[a] & can[b] & (factor > 0) & (np.abs(slope) <= limit)
        if abs(dr) + abs(dc) == 3:  # a knight move must not jump over a one-cell river: its two side cells are free
            m = (0, dc // 2) if abs(dc) == 2 else (dr // 2, 0)
            n2 = (dr, dc // 2) if abs(dc) == 2 else (dr // 2, dc)
            ok &= free[_at(a, *m)] & free[_at(a, *n2)]
        elif abs(dr) == abs(dc) == 1:  # a diagonal must not slip between two blocked cells that touch at a corner
            ok &= free[_at(a, 0, dc)] | free[_at(a, dr, 0)]
        v = edge_speed(slope, factor, p)
        rows.append(idx[a][ok])
        cols.append(idx[b][ok])
        times.append((run / v[ok]).astype(np.float32))
    n = H * W
    for lv in layers.get("levels", []):
        cells = np.asarray(lv["cells"], np.int64)
        ids = n + np.arange(len(cells), dtype=np.int32)
        n += len(cells)  # the node ids exist for every level, usable or not
        if lv["grade"] > p.max_grade:
            continue
        rc = np.column_stack(np.divmod(cells, W))
        run = np.hypot(*np.diff(rc, axis=0).T) * cell
        z = np.linspace(elev.flat[cells[0]], elev.flat[cells[-1]], len(cells))
        slope = np.clip(np.diff(z) / run, -p.max_slope, p.max_slope)
        for sgn, a_, b_ in ((1, ids[:-1], ids[1:]), (-1, ids[1:], ids[:-1])):
            s_ = sgn * slope
            v = edge_speed(s_, min(GRADE_FACTOR[lv["grade"]], p.pace), p)
            rows.append(a_)
            cols.append(b_)
            times.append((run / v).astype(np.float32))
        for end in (0, -1):  # the portals: ground <-> level, free (an epsilon: a stored 0 is not an edge)
            for a_, b_ in ((cells[end], ids[end]), (ids[end], cells[end])):
                rows.append(np.array([a_], np.int32))
                cols.append(np.array([b_], np.int32))
                times.append(np.full(1, 1e-3, np.float32))
    r, c = np.concatenate(rows), np.concatenate(cols)
    T = sparse.csr_matrix((np.concatenate(times), (r, c)), shape=(n, n))
    return T


ANGLES = np.arctan2(*np.array(NEIGHBOURS, float).T)  # each NEIGHBOURS step's direction (rad; x = column, y = row)


def step_speeds(T, shape, cell, k, only=None):
    """Per block of k x k cells and per step direction (NEIGHBOURS) on graph() T: V, the mean speed (m/s) of the
    block's cells that have the step (0: none has it: water, a cliff, a slope past the limit), and S, the share of the
    block's cells with any step that have this one (a diagonal at a trail junction: few). only: a bool mask (e.g. the
    trails): only steps between two of its cells count, so a trail one cell wide is not diluted by the ground beside
    it. Levels (bridges, tunnels) left out. Returns V, S: (H // k, W // k, len(NEIGHBOURS))."""
    H, W = shape
    T = T[:H * W, :H * W].tocoo()
    r, c, t = T.row, T.col, T.data
    if only is not None:
        keep = only.ravel()[r] & only.ravel()[c]
        r, c, t = r[keep], c[keep], t[keep]
    dr, dc = c // W - r // W, c % W - r % W
    j = np.full((5, 5), -1)
    j[tuple(np.array(NEIGHBOURS).T + 2)] = np.arange(len(NEIGHBOURS))
    Vc = np.zeros((H * W, len(NEIGHBOURS)))
    Vc[r, j[dr + 2, dc + 2]] = cell * np.hypot(dr, dc) / t
    h, w = H // k, W // k
    block = lambda a: a.reshape(H, W, -1)[:h * k, :w * k].reshape(h, k, w, k, -1).mean((1, 3))
    rr, cc = np.divmod(np.arange(H * W), W)
    nb = np.array(NEIGHBOURS)
    on_grid = ((0 <= rr[:, None] + nb[:, 0]) & (rr[:, None] + nb[:, 0] < H)  # a step off the grid is unknown, not
               & (0 <= cc[:, None] + nb[:, 1]) & (cc[:, None] + nb[:, 1] < W))  # impossible: the edge has no bias
    has, net = block(Vc > 0), block(Vc.any(-1, keepdims=True) & on_grid)
    div = lambda a, b: np.divide(a, b, out=np.zeros(has.shape), where=b > 0)
    return div(block(Vc), has), div(has, net)


def step_fans(V, S, p_min=1.1, n=72):
    """The likely directions of each block (step_speeds' V, S). p: the speed x the share of cells that have the step
    (interpolated around the circle at n angles) over its mean around the circle: how much more likely than average a
    walker who takes the easy way heads there (1: every direction alike). A fan: a range where p >= p_min. One down a
    gentle slope, two across a steep one (the traverse, both senses) or along a trail, more at a junction; none on
    flat, even ground or where no step is left. Returns {(i, j): [(angles (rad, x = column, y = row), speeds there
    (m/s, V), p there)]}, one entry per fan, in angle order."""
    order = np.argsort(ANGLES)
    a = np.linspace(-np.pi, np.pi, n, endpoint=False)
    h, w, m = V.shape
    at = lambda X: np.array([np.interp(a, ANGLES[order], x[order], period=2 * np.pi) for x in X.reshape(-1, m)])
    E, Va = at(V * S), at(V)
    mean = E.mean(1, keepdims=True)
    P = np.divide(E, mean, out=np.zeros_like(E), where=mean > 0)
    ok = P >= p_min
    out = {}
    for b in np.flatnonzero(ok.any(1) & ~ok.all(1)):
        start = int(np.flatnonzero(~ok[b])[0])  # roll to a gap, so no fan wraps around the end
        idx = np.roll(np.arange(n), -start)
        edges = np.flatnonzero(np.diff(np.r_[0, ok[b, idx].astype(int), 0]))
        out[divmod(int(b), w)] = [(np.unwrap(a[idx[s:e]]), Va[b, idx[s:e]], P[b, idx[s:e]])
                                  for s, e in zip(edges[::2], edges[1::2])]
    return out


def step_axis(V, S, frac=0.9, sigma=1.0):
    """The easy axis of each cell (step_speeds' V, S with k = 1): the doubled-angle mean of the directions within
    frac of the best (speed x share, as step_fans), each cell weighing 1, smoothed (Gaussian, sigma cells). Two
    opposite fans (across a steep slope, along a trail) agree; every way easy (flat, even ground) or a crossing
    cancels. Returns theta (rad, the axis, mod pi; x = column, y = row), coherence (0..1: 1 one axis, 0 none) and v
    (m/s: the mean speed of the easy directions, 0 where no step)."""
    E = V * S
    w = np.maximum(E - frac * E.max(-1, keepdims=True), 0)
    tot = w.sum(-1)
    u = w / np.maximum(tot, 1e-12)[..., None]
    a, b, n = (ndimage.gaussian_filter(x, sigma) for x in (u @ np.cos(2 * ANGLES), u @ np.sin(2 * ANGLES), (tot > 0) * 1.0))
    return 0.5 * np.arctan2(b, a), np.hypot(a, b) / np.maximum(n, 1e-12), (w * V).sum(-1) / np.maximum(tot, 1e-12)


def speed_at(V, angle):
    """step_speeds' V (..., 16) at a heading: angle (rad, x = column, y = row; one value, or one per cell), between the
    two steps that hold it, linear in the angle; the open one where the other is missing; 0 where both are (too steep,
    a barrier)."""
    order = np.argsort(ANGLES)
    A = np.r_[ANGLES[order][-1] - 2 * np.pi, ANGLES[order], ANGLES[order][0] + 2 * np.pi]
    Vs = V[..., order]
    Vs = np.concatenate([Vs[..., -1:], Vs, Vs[..., :1]], -1)
    t = np.broadcast_to((np.asarray(angle) + np.pi) % (2 * np.pi) - np.pi, V.shape[:-1])
    j = np.clip(np.searchsorted(A, t), 1, len(A) - 1)
    f = (t - A[j - 1]) / (A[j] - A[j - 1])
    a, b = (np.take_along_axis(Vs, k[..., None], -1)[..., 0] for k in (j - 1, j))
    return np.where((a > 0) & (b > 0), a * (1 - f) + b * f, np.maximum(a, b))


def impassable(layers, cell, profile="hiker"):
    """bool raster of the cells a walker cannot cross, as graph() and the page's Impassable overlay see them: no DEM,
    water and cliffs (passable()), a cover with factor 0, and off the trails ground steeper (on the fall line)
    than the profile's max_slope: too steep to climb straight."""
    p = Profile.get(profile)
    elev = layers["elev"]
    cover = layers.get("cover", np.zeros(elev.shape, np.uint8))
    gy, gx = np.gradient(elev.astype(np.float64), cell)
    trail = layers.get("trail")
    steep = np.hypot(gx, gy) > p.max_slope
    if trail is not None:
        steep &= trail == 0
    return ~passable(layers, p) | (COVER_FACTOR[cover] <= 0) | steep
