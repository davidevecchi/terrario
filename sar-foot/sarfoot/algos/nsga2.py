"""NSGA-II (Deb et al. 2002): plans that trade the find against the rescuers' exposure.
Objectives (both minimised): -fitness, and the team-hours off the trails (CNSAS: off the trails the risk to the rescuers
grows; at night they stay on the trails). It is an exposure, not a risk: a meadow counts as a steep wood. The GA's
operators; binary tournament on (rank, crowding); (mu + lambda) survival without duplicates.
Two things reach the plans with a low exposure, which the GA's operators almost never make:
- greedy fills the time left in only half of the children (fill), because its fill adds zones off the trails;
- careful() plans in the first population: greedy with a cap on the exposure, halved from plan to plan (caps), and one that never
  leaves the trails (CNSAS 2010, p. 17: at night, stay on the marked trails).
Returns the first front: [(plan, fitness, off-trail h)], by fitness."""
import numpy as np

from . import population, splice, vary


def off_trail(p):
    """Per node: no trail or road there (bridges and tunnels are ways)."""
    return (p.terrain.trail.ravel()[p.node_cell] == 0) & (p.node_level == 0)


def off_trail_h(p, routes):
    off = off_trail(p)
    return sum(np.diff(t)[off[c[1:]]].sum() for c, t in routes) / 3600


def careful(p, cap_h):
    """The greedy plan in which each team spends at most cap_h hours off the trails, the way back included."""
    off, legs, used = off_trail(p), {}, np.zeros(p.teams)

    def leg(i, j):  # the hours off the trails from task i to the end of task j
        if (i, j) not in legs:
            c, t = p.path(i, j)
            legs[i, j] = np.diff(np.r_[0, t])[off[c]].sum() / 3600
        return legs[i, j]

    def choose(k, cur, cand, t):
        for j in cand[np.argsort(-p.eta(cur, cand, t))]:
            if used[k] + leg(cur, j) + leg(j, p.base_hub[k]) <= cap_h:
                used[k] += leg(cur, j)
                return j
        return None
    return p.construct(choose)


def careful_plans(p, caps=6):
    """careful() for the caps budget / 2, / 4, ... (caps of them), and for 0: only trails. caps=0: none."""
    return [careful(p, h) for h in (*(p.budget / 3600 / 2 ** k for k in range(1, caps + 1)), 0)] if caps else []


def objectives(p, seqs):
    return np.array([-p.fitness(seqs), off_trail_h(p, p.expand(seqs))])


def ranks(F):
    """Non-dominated sorting: 0 for the first front."""
    dom = (F[:, None] <= F[None]).all(-1) & (F[:, None] < F[None]).any(-1)  # dom[i, j]: i dominates j
    rank, n, r = np.full(len(F), -1), dom.sum(0), 0
    while (rank < 0).any():
        cur = np.flatnonzero((n == 0) & (rank < 0))
        rank[cur] = r
        n = n - dom[cur].sum(0)
        r += 1
    return rank


def crowding(F, rank):
    d = np.zeros(len(F))
    for r in np.unique(rank):
        i = np.flatnonzero(rank == r)
        for m in range(F.shape[1]):
            o = i[np.argsort(F[i, m])]
            span = F[o[-1], m] - F[o[0], m] or 1.0
            d[o[[0, -1]]] = np.inf
            d[o[1:-1]] += (F[o[2:], m] - F[o[:-2], m]) / span
    return d


def _binary(rng, x, better):
    i = rng.integers(len(x), size=2)
    return x[i[np.argmin(better[i])]]


def nsga2(p, rng, evals=1500, pop=30, fill=0.5, caps=6):
    x = population(p, rng, pop, "greedy")
    start = careful_plans(p, caps)
    x[1:1 + len(start)] = start
    F = np.array([objectives(p, xi) for xi in x])
    for _ in range(max(1, evals // pop - 1)):
        rank = ranks(F)
        better = np.argsort(np.lexsort((-crowding(F, rank), rank)))  # 0: the best (lowest rank, then most crowding)
        kids = [vary(p, rng, [splice(rng, a, b) for a, b in zip(_binary(rng, x, better), _binary(rng, x, better))],
                     int(rng.integers(p.teams)), fill) for _ in range(pop)]
        x, F = x + kids, np.vstack([F, [objectives(p, k) for k in kids]])
        _, u = np.unique(F.round(12), axis=0, return_index=True)  # a clone takes a place and adds no plan
        x, F = [x[i] for i in u], F[u]
        rank = ranks(F)
        keep = np.lexsort((-crowding(F, rank), rank))[:pop]
        x, F = [x[i] for i in keep], F[keep]
    first = np.flatnonzero(ranks(F) == 0)
    first = first[np.argsort(F[first, 0])]
    _, u = np.unique(F[first].round(12), axis=0, return_index=True)
    return [(x[i], -F[i, 0], F[i, 1]) for i in first[np.sort(u)]]
