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
# A person of the population (sarfoot.population): the weights of one rule for each step, exp(speed log(v) + persist cos(turn) + bearing
# cos(to the own bearing) + trail (both cells on a trail) + uphill slope), the pace, and pull: an hour on a cell uses
# PDEN^pull hours of the time moving, thus people stop more at trails, huts and water (0: as PARAMS). before: the hours that the
# person hikes from the IPP (HIKE, at the full pace) before getting lost or hurt: only then the time moving starts. Koester's 0 h
# is not a stop at the IPP. No source gives before: the evolution fits it to the distances
GENES = dict(speed=(0, 3), persist=(0, 10), bearing=(0, 16), trail=(0, 10), uphill=(-1, 4), pace=(0.1, 1), pull=(0, 2),
             before=(0, 4))
HIKE = np.array([2, 9.8, 0, 8, 0], np.float32)  # the first 5 genes of a hiker who is not lost: along the trails, onward
LO, HI = np.array([*BOX.values(), (-3, 3), (-3, 3)], float).T  # the bounds of _vec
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
        grade = terrain.trail.ravel()
        way = (grade > 0) & (grade <= walk.Profile.get(profile).max_grade)  # a harder trail is off-trail ground, as in walk.graph
        trail = np.concatenate([way, np.ones(len(cell) - H * W, bool)])  # bridges and tunnels: ways
        _NET.clear()  # one terrain at a time
        _NET[key] = nbr, tm, cell, rc, trail, terrain.elev.ravel()[cell].astype(np.float32)
    return _NET[key]


def _run(terrain, victim, n, hours, climate, seed, par, pace=None, track=None, life=None):
    """(node of each agent at the end, or at each of hours), node -> cell, who left the circle, and per agent (the hours moved once
    lost, the time moving that was drawn).
    par: one dict for all (PARAMS), or a row of GENES per agent. track: a list that gets each step (agents, nodes, times s).
    life: None: all chance is drawn from seed. Else the chance of each agent: "u" (quantile of the time moving), "bearing" (rad
    from north), and optional "noise" (n, steps; uniform; the steps after them are drawn) and "ratio" (fixes sums[0] / sums[1],
    thus a walk does not depend on the other agents). It gets "sums"."""
    v = prior.VICTIMS.get(victim, {"mobility": None})  # a blend has no agents
    mob = (climate == "dry" and v.get("mobility_dry")) or v["mobility"]
    if mob is None or victim not in PARAMS:
        raise ValueError(f"Koester has no mobility table or no parameters for {victim}: not averaged in from others")
    par = PARAMS[victim] if par is None else par
    genes = None if isinstance(par, dict) else np.asarray(par, np.float32)
    pace = np.full(n, pace or par["pace"]) if genes is None else genes[:, 5]
    lead = np.zeros(n) if genes is None else genes[:, 7] * 3600.0  # s before getting lost
    rng = np.random.default_rng(seed)
    W = terrain.prob.shape[1]
    nbr, tm, cell, rc, trail, z = _net(terrain, v["profile"])
    u = rng.random(n) if life is None else life["u"]
    T = np.interp(u, [0, *prior.Q, 1], [0, *mob, 1.5 * mob[-1]]) * 3600  # ponytail: tail past the 95 % is a guess
    T = np.maximum(T, (PARAMS[victim] if genes is not None else par)["min_h"] * 3600)
    if genes is None:
        kind = rng.choice(3, n, p=par["mix"])
    pden = np.ones(len(cell)) if genes is None or terrain.category is None else \
        np.maximum(prior.pden(victim)[terrain.category.ravel()[cell]], 0.1)  # not 0: nobody walks for ever
    th = rng.uniform(0, 2 * np.pi, n) if life is None else life["bearing"]
    goal = np.column_stack([np.sin(th), np.cos(th)]).astype(np.float32)
    pos = np.full(n, terrain.start[0] * W + terrain.start[1])
    far = np.hypot(*(rc - rc[pos[0]]).T) * terrain.cell / 1000 > terrain.koester["radius_km"]  # per node
    gone = np.zeros(n, bool)  # left the circle: not in the map (Koester's tables end at the circle too)
    last, t, used = np.zeros((n, 2), np.float32), np.zeros(n), np.zeros(n)  # used: of the time moving T
    lost, sums = np.zeros(n), np.zeros(2)  # lost: s moved once lost; sums: of it, of used (their ratio keeps Koester's time moving)
    hop = np.zeros(n, bool)  # the last step was onto or off a bridge or tunnel, in one cell (it takes no time)
    snaps = [pos.copy() for _ in hours]
    alive, step_no = np.arange(n), -1
    noise, ratio = (None, None) if life is None else (life.get("noise"), life.get("ratio"))
    while alive.size:
        step_no += 1
        p, nb = pos[alive], nbr[pos[alive]]
        here = cell[nb] == cell[p][:, None]
        early = t[alive] < lead[alive]
        dt = np.where(here & hop[alive][:, None], np.inf, tm[p] / np.where(early, 1, pace[alive])[:, None])  # not straight back: it would jump for ever
        off = rc[nb] - rc[p][:, None]
        norm = np.maximum(np.hypot(off[..., 0], off[..., 1]), 1e-6)
        ln = np.maximum(np.hypot(*last[alive].T), 1e-6)[:, None]
        turn = (off * last[alive][:, None]).sum(-1) / norm / ln  # cos of the turn (0 at the start)
        speed = norm / dt  # 0 where there is no edge
        ahead = (off * goal[alive][:, None]).sum(-1) / norm  # cos to the bearing
        slope = np.clip((z[nb] - z[p][:, None]) / (norm * terrain.cell), -1, 1)
        way = trail[nb] & trail[p][:, None]
        if genes is None:
            up = np.exp(par["uphill"] * slope)
            w_rand = speed ** 2 * np.exp(par["persist"] * turn) * up
            w_route = w_rand * (way & (turn > -.5))
            w_dir = (speed > 0) * np.exp(par["focus"] * ahead) * up
            k = kind[alive][:, None]
            w = np.where(k == RANDOM, w_rand, np.where(k == ROUTE, w_route, w_dir))
            w = np.where((k == ROUTE) & (w_route.sum(1, keepdims=True) == 0), w_rand, w)  # no trail here: random
        else:
            g = np.where(early[:, None], HIKE, genes[alive, :5]).T[:, :, None]
            w = g[0] * np.log(np.maximum(speed, 1e-9)) + g[1] * turn + g[2] * ahead + g[3] * way + g[4] * slope
            w = np.where(speed > 0, w, -np.inf)
            w = np.exp(w - np.maximum(w.max(1, keepdims=True), -1e9))  # all 0: no way on
        cum = np.cumsum(w, 1)
        dice = rng.random(alive.size) if noise is None or step_no >= noise.shape[1] else noise[alive, step_no]
        j = np.minimum((cum < (dice * cum[:, -1])[:, None]).sum(1), nb.shape[1] - 1)
        a = np.arange(alive.size)
        t_new = t[alive] + dt[a, j]
        step = np.where(early, 0, dt[a, j])
        cost = step if genes is None else step * pden[p] ** genes[alive, 6]
        spent = used[alive] + cost * (ratio or (sums[0] / sums[1] if sums[1] > 0 else 1))
        ok = (cum[:, -1] > 0) & (spent <= T[alive])  # the others stop where they are
        idx = alive[ok]
        pos[idx], t[idx], used[idx], hop[idx] = nb[a, j][ok], t_new[ok], spent[ok], here[a, j][ok]
        lost[idx] += step[ok]
        if genes is not None:
            sums += step[ok].sum(), cost[ok].sum()
        if track is not None:
            track.append((idx, pos[idx], t[idx]))
        last[idx[~hop[idx]]] = off[a, j][ok][~hop[idx]]  # a hop has no direction: keep the one before
        out = far[pos[idx]]
        gone[idx[out]] = True
        idx = idx[~out]
        for s, h in zip(snaps, hours):
            if h is not None:
                m = idx[t[idx] <= h * 3600]
                s[m] = pos[m]
        alive = idx
    if life is not None:
        life["sums"] = sums
    return [pos if h is None else s for s, h in zip(snaps, hours)], cell, gone, np.column_stack([lost, T]) / 3600


def simulate(terrain, victim="hiker", n=20000, pace=None, hours=(None,), climate=None, seed=0, sigma_m=90.0, par=None):
    """[(H, W) map per entry of hours, sum 1]: where the agents are t hours after they got lost (None: where they stop).
    par: the parameters (default PARAMS[victim]), or n rows of GENES; pace: overrides par["pace"]."""
    climate = climate or terrain.koester["climate"]
    nodes, cell, gone, _ = _run(terrain, victim, n, hours, climate, seed, par, pace)
    return [spread(terrain, cell[pos[~gone]], sigma_m) for pos in nodes]


def spread(terrain, cells, sigma_m=90.0, w=None):
    """The map (sum 1) of people on these cells, with the weights w, smoothed."""
    H, W = terrain.prob.shape
    m = ndimage.gaussian_filter(np.bincount(cells, w, H * W).reshape(H, W).astype(float), sigma_m / terrain.cell)
    return m / m.sum()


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


def _par(v):
    """The parameters of a vector (BOX, then 2 logits of the mix)."""
    e = np.exp([*v[-2:], 0.0])
    return {**{k: float(x) for k, x in zip(BOX, v)}, "mix": tuple(e / e.sum())}


def _vec(par):
    return np.array([par[k] for k in BOX] + list(np.log(np.array(par["mix"])[:2] / par["mix"][2])))


def tune(terrain, victim="hiker", evals=80, n=3000, seed=0):
    """Fit PARAMS[victim] to Koester's tables (loss): a random search, then a (1+1) evolution strategy; the same
    random numbers in every run, so the loss does not jitter. Returns the best parameters and their loss."""
    rng = np.random.default_rng(seed)
    d = terrain.distance_km()

    def f(v):
        return loss(terrain, victim, simulate(terrain, victim, n, par=_par(v), seed=seed)[0], d)

    best = _vec(PARAMS[victim])
    fb = f(best)
    for i in range(evals):
        if i < evals // 3:
            v = rng.uniform(LO, HI)
        else:
            v = np.clip(best + rng.normal(0, 0.15 * (HI - LO) * 0.97 ** (i - evals // 3), len(LO)), LO, HI)
        fv = f(v)
        if fv < fb:
            best, fb = v, fv
            print(f"  eval {i:3d}  loss {fb:.3f}", flush=True)
    return _par(best), fb


def plausible(f, start, rng, evals=600, batch=24, step=0.2, run=map):
    """The behaviours that explain Koester's tables at least as well as `start` (POET's minimal criterion), and differ:
    MAP-Elites (Mouret & Clune 2015) over the shares of "route" and "direction" in the mix, in boxes of `step`. The tables are
    totals, thus many behaviours can give them: the archive shows the doubt, tune() only one point of it.
    f: parameters -> loss, the mean over some areas (loss()). run: map, or the map of a process pool.
    Returns [(parameters, loss)], the best first; the best of each box, `start` or better."""
    limit, grid = f(start), {}

    def put(vs):
        for v, fv in zip(vs, run(f, [_par(v) for v in vs])):
            box = tuple((np.array(_par(v)["mix"][1:]) / step).astype(int))
            if box not in grid or fv < grid[box][1]:
                grid[box] = v, fv

    put([_vec(start)])
    for i in range(0, evals, batch):
        if i < evals // 3:
            put(list(rng.uniform(LO, HI, (batch, len(LO)))))
        else:
            x = [v for v, _ in grid.values()]
            put([np.clip(x[rng.integers(len(x))] + rng.normal(0, 0.1 * (HI - LO)), LO, HI) for _ in range(batch)])
    return sorted(((_par(v), fv) for v, fv in grid.values() if fv <= limit), key=lambda e: e[1])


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
    ap.add_argument("--size", default="large", choices=SIZES,
                    help="the area: Koester's distance quartile or 95 pct as the radius")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--tune", type=int, default=0, metavar="EVALS", help="fit the parameters first (about 3 s each)")
    a = ap.parse_args()
    terr = from_point(*map(float, a.point.split(",")), size=a.size, victim=a.victim)
    par = PARAMS[a.victim]
    if a.tune:
        par, fb = tune(terr, a.victim, a.tune)
        print(f"tuned: {par}")
    report(terr, a.victim, simulate(terr, a.victim, a.n, par=par)[0])
