"""NSGA-II (Deb et al. 2002), a prototype: plans that trade the find against the rescuers' risk.
Objectives (both minimised): -disc, and the team-hours off the trails (CNSAS: off the trails the risk to the rescuers
grows; at night they stay on the trails). The GA's operators; binary tournament on (rank, crowding);
(mu + lambda) survival. Returns the first front: [(plan, disc, off-trail h)], by disc."""
import numpy as np

from . import population, splice, vary


def off_trail_h(p, routes):
    tr = p.terrain.trail.ravel() > 0
    return sum(np.diff(t)[~tr[p.node_cell[c[1:]]]].sum() for c, t in routes) / 3600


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


def nsga2(p, rng, evals=1500, pop=30, seed_plan="greedy"):
    x = population(p, rng, pop, seed_plan)
    F = np.array([objectives(p, xi) for xi in x])
    for _ in range(max(1, evals // pop - 1)):
        rank = ranks(F)
        better = np.argsort(np.lexsort((-crowding(F, rank), rank)))  # 0: the best (lowest rank, then most crowding)
        kids = [vary(p, rng, [splice(rng, a, b) for a, b in zip(_binary(rng, x, better), _binary(rng, x, better))],
                     int(rng.integers(p.teams))) for _ in range(pop)]
        x, F = x + kids, np.vstack([F, [objectives(p, k) for k in kids]])
        rank = ranks(F)
        keep = np.lexsort((-crowding(F, rank), rank))[:pop]
        x, F = [x[i] for i in keep], F[keep]
    first = np.flatnonzero(ranks(F) == 0)
    first = first[np.argsort(F[first, 0])]
    _, u = np.unique(F[first].round(12), axis=0, return_index=True)
    return [(x[i], -F[i, 0], F[i, 1]) for i in first[np.sort(u)]]
