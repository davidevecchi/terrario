"""Lost-person Monte Carlo: Koester's way-finding strategies (Lost Person Behavior, ch. 5) as agents on the walking graph.

One run is one subject category (prior.VICTIMS: the tables as printed, nothing averaged, no table borrowed from another
category). Each agent:
- draws its time moving from Koester's mobility quartiles (a quarter of the hikers do not move: staying put);
- has one strategy, drawn from the category's mix: "random" (path of least resistance, some persistence), "route"
  (follows trails, does not reverse, goes random where there is no trail) or "direction" (a fixed bearing, cross-country);
- walks the profile's graph at `pace` x the walking speed until its time is up.
The map is where the agents stop (or are at hour h). Koester's distance, elevation and find-location tables are not
inputs: `report` compares them with the result, and `tune` fits the parameters below to them.

python -m sarfoot.agents --point lon,lat --victim hiker [--tune]
"""
import argparse

import numpy as np
from mapengine import walk
from scipy import ndimage

from . import prior
from .terrain import SIZES

RANDOM, ROUTE, DIRECTION = 0, 1, 2
# Per category: mix (shares of random, route, direction), persist, focus, uphill, min_h and pace: one table with the
# engine (mapengine/data/walk_tables.json "victims", its "_victims_doc" says what each is and how they were tuned).
PARAMS = {k: v["agents"] for k, v in walk.VICTIMS.items() if "agents" in v}
BOX = dict(persist=(0, 10), focus=(2, 16), uphill=(-1, 4), min_h=(0, 1.5), pace=(0.1, 1.0))  # mix: softmax of 2 logits, +-3
_NET = {}


def _net(terrain, profile):
    """Per node: the dense neighbour ids and times, its cell, row and column, whether it is on a way, its height."""
    key = (id(terrain), profile)
    if key not in _NET:
        G = terrain.graph(profile).tocsr()
        deg = np.diff(G.indptr)
        nbr = np.zeros((G.shape[0], deg.max()), np.int32)
        tm = np.full(nbr.shape, np.inf, np.float32)
        row = np.repeat(np.arange(G.shape[0]), deg)
        col = np.arange(len(G.indices)) - np.repeat(G.indptr[:-1], deg)
        nbr[row, col], tm[row, col] = G.indices, G.data
        H, W = terrain.prob.shape
        cell = np.concatenate([np.arange(H * W), terrain.level_nodes()[0]])
        rc = np.column_stack(np.divmod(cell, W)).astype(np.float32)
        trail = np.concatenate([terrain.trail.ravel() > 0, np.ones(len(cell) - H * W, bool)])  # bridges and tunnels: ways
        _NET.clear()  # one terrain at a time
        _NET[key] = nbr, tm, cell, rc, trail, terrain.elev.ravel()[cell].astype(np.float32)
    return _NET[key]


def _run(terrain, victim, n, hours, climate, seed, par, pace=None):
    """(node of each agent at the end, or at each of hours), and node -> cell."""
    v = prior.VICTIMS.get(victim, {"mobility": None})  # a blend has no agents
    mob = (climate == "dry" and v.get("mobility_dry")) or v["mobility"]
    if mob is None or victim not in PARAMS:
        raise ValueError(f"Koester has no mobility table or no parameters for {victim}: not averaged in from others")
    par = par or PARAMS[victim]
    pace = pace or par["pace"]
    rng = np.random.default_rng(seed)
    W = terrain.prob.shape[1]
    nbr, tm, cell, rc, trail, z = _net(terrain, v["profile"])
    T = np.interp(rng.random(n), [0, *prior.Q, 1], [0, *mob, 1.5 * mob[-1]]) * 3600  # ponytail: tail past the 95 % is a guess
    T = np.maximum(T, par["min_h"] * 3600)
    kind = rng.choice(3, n, p=par["mix"])
    th = rng.uniform(0, 2 * np.pi, n)
    goal = np.column_stack([np.sin(th), np.cos(th)]).astype(np.float32)
    pos = np.full(n, terrain.start[0] * W + terrain.start[1])
    far = np.hypot(*(rc - rc[pos[0]]).T) * terrain.cell / 1000 > terrain.koester["radius_km"]  # per node
    gone = np.zeros(n, bool)  # left the circle: not in the map (Koester's tables end at the circle too)
    last, t = np.zeros((n, 2), np.float32), np.zeros(n)
    snaps = [pos.copy() for _ in hours]
    alive = np.arange(n)
    while alive.size:
        p, nb = pos[alive], nbr[pos[alive]]
        dt = tm[p] / pace
        off = rc[nb] - rc[p][:, None]
        norm = np.maximum(np.hypot(off[..., 0], off[..., 1]), 1e-6)
        ln = np.maximum(np.hypot(*last[alive].T), 1e-6)[:, None]
        turn = (off * last[alive][:, None]).sum(-1) / norm / ln  # cos of the turn (0 at the start)
        speed = norm / dt  # 0 where there is no edge
        up = np.exp(par["uphill"] * np.clip((z[nb] - z[p][:, None]) / (norm * terrain.cell), -1, 1))
        w_rand = speed ** 2 * np.exp(par["persist"] * turn) * up
        w_route = w_rand * (trail[nb] & trail[p][:, None] & (turn > -.5))
        w_dir = (speed > 0) * np.exp(par["focus"] * (off * goal[alive][:, None]).sum(-1) / norm) * up
        k = kind[alive][:, None]
        w = np.where(k == RANDOM, w_rand, np.where(k == ROUTE, w_route, w_dir))
        w = np.where((k == ROUTE) & (w_route.sum(1, keepdims=True) == 0), w_rand, w)  # no trail here: random
        cum = np.cumsum(w, 1)
        j = np.minimum((cum < (rng.random(alive.size) * cum[:, -1])[:, None]).sum(1), nb.shape[1] - 1)
        a = np.arange(alive.size)
        t_new = t[alive] + dt[a, j]
        ok = (cum[:, -1] > 0) & (t_new <= T[alive])  # the others stop where they are
        idx = alive[ok]
        pos[idx], last[idx], t[idx] = nb[a, j][ok], off[a, j][ok], t_new[ok]
        out = far[pos[idx]]
        gone[idx[out]] = True
        idx = idx[~out]
        for s, h in zip(snaps, hours):
            if h is not None:
                m = idx[t[idx] <= h * 3600]
                s[m] = pos[m]
        alive = idx
    return [(pos if h is None else s)[~gone] for s, h in zip(snaps, hours)], cell


def simulate(terrain, victim="hiker", n=20000, pace=None, hours=(None,), climate=None, seed=0, sigma_m=90.0, par=None):
    """[(H, W) map per entry of hours, sum 1]: where the agents are t hours after they got lost (None: where they stop).
    par: the parameters (default PARAMS[victim]); pace: overrides par["pace"]."""
    climate = climate or terrain.koester["climate"]
    nodes, cell = _run(terrain, victim, n, hours, climate, seed, par, pace)
    H, W = terrain.prob.shape
    out = []
    for pos in nodes:
        m = np.bincount(cell[pos], minlength=H * W).reshape(H, W).astype(float)
        m = ndimage.gaussian_filter(m, sigma_m / terrain.cell)
        out.append(m / m.sum())
    return out


def _tables(terrain, victim, m, d):
    """Koester's tables and the map m against them, as shares (sum 1 each): (model, Koester) for the distance bins up to
    the circle (Koester's cdf over its value at the radius), the elevation change and the find location."""
    k = terrain.koester
    r = prior.VICTIMS[victim]
    km = prior.quantiles(victim, k["env"], k["climate"])
    inside = np.interp(k["radius_km"], [0, *km], [0, *prior.Q])
    x = [e for e in km if e < k["radius_km"]]
    out = {"distance": ([(m[d <= e]).sum() for e in x], list(np.interp(x, [0, *km], [0, *prior.Q]) / inside))}
    out["elevation"] = (prior.elevation_split(terrain, m), list(np.array(r["elev"][:3]) / 100))
    if terrain.category is not None:
        out["find"] = (list(prior.category_mass(terrain, m)),
                       list(prior.shares(victim)))  # as the raked prior: brush holds the scrub share (one class)
    return out


def loss(terrain, victim, m, d):
    """Distance: the gaps of the cdf at Koester's quartiles inside the circle. Elevation and find location: the total
    variation distance. Summed."""
    t = _tables(terrain, victim, m, d)
    return sum(np.abs(np.subtract(a, b)).sum() / (1 if name == "distance" else 2) for name, (a, b) in t.items())


def _par(x):
    l = np.array([x["mix_logit"][0], x["mix_logit"][1], 0.0])
    e = np.exp(l - l.max())
    return {**{k: x[k] for k in BOX}, "mix": tuple(e / e.sum())}


def tune(terrain, victim="hiker", evals=80, n=3000, seed=0):
    """Fit PARAMS[victim] to Koester's tables (loss): a random search, then a (1+1) evolution strategy; the same
    random numbers in every run, so the loss does not jitter. Returns the best parameters and their loss."""
    rng = np.random.default_rng(seed)
    d = terrain.distance_km()
    lo = np.array([BOX[k][0] for k in BOX] + [-3, -3], float)
    hi = np.array([BOX[k][1] for k in BOX] + [3, 3], float)

    def unpack(v):
        return _par({**dict(zip(BOX, v[:-2])), "mix_logit": v[-2:]})

    def f(v):
        return loss(terrain, victim, simulate(terrain, victim, n, par=unpack(v), seed=seed)[0], d)

    start = PARAMS[victim]
    p0 = np.log(np.array(start["mix"])[:2] / start["mix"][2])
    best = np.array([start[k] for k in BOX] + list(p0))
    fb = f(best)
    for i in range(evals):
        if i < evals // 3:
            v = rng.uniform(lo, hi)
        else:
            v = np.clip(best + rng.normal(0, 0.15 * (hi - lo) * 0.97 ** (i - evals // 3), len(lo)), lo, hi)
        fv = f(v)
        if fv < fb:
            best, fb = v, fv
            print(f"  eval {i:3d}  loss {fb:.3f}", flush=True)
    return unpack(best), fb


def report(terrain, victim, m):
    """The map m (sum 1) against the Koester tables, and the loss."""
    d = terrain.distance_km()
    for name, (a, b) in _tables(terrain, victim, m, d).items():
        labels = {"distance": [f"<{e:g} km" for e in prior.quantiles(victim, terrain.koester["env"],
                                                                     terrain.koester["climate"])[:len(a)]],
                  "elevation": ["up", "down", "same"], "find": prior.CATEGORIES}[name]
        print(f"{name}: " + "  ".join(f"{lab} {x:.0%}/{y:.0%}" for lab, x, y in zip(labels, a, b) if x > .005 or y > .005)
              + "   (agents/Koester)")
    print(f"loss {loss(terrain, victim, m, d):.3f}")


if __name__ == "__main__":
    from .terrain import from_point
    ap = argparse.ArgumentParser()
    ap.add_argument("--point", required=True, help="lon,lat of the IPP")
    ap.add_argument("--victim", default="hiker", choices=list(PARAMS))
    ap.add_argument("--cell", type=float, default=30.0)
    ap.add_argument("--size", default="large", choices=SIZES,
                    help="the area: Koester's distance quartile or 95 pct as the radius")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--tune", type=int, default=0, metavar="EVALS", help="fit the parameters first (about 3 s each)")
    a = ap.parse_args()
    terr = from_point(*map(float, a.point.split(",")), size=a.size, cell=a.cell, victim=a.victim)
    par = PARAMS[a.victim]
    if a.tune:
        par, fb = tune(terr, a.victim, a.tune)
        print(f"tuned: {par}")
    report(terr, a.victim, simulate(terr, a.victim, a.n, par=par)[0])
