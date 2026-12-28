"""NSGA-II (Deb et al. 2002): plans that trade the find against the rescuers' exposure.
Objectives (both minimised): -fitness, and the team-hours off the trails (CNSAS: off the trails the risk to the rescuers
grows; at night they stay on the trails). It is an exposure, not a risk: a meadow counts as a steep wood. The GA's
operators; binary tournament on (rank, crowding); (mu + lambda) survival without duplicates.
An individual is a plan and a level per team (Problem.at_level): free, or only on the trails. So one plan mixes teams of both
kinds. A child gets the level of each team from one of its two parents, then flip(). The first population has the greedy plan for
0, 1, ... teams that stay on the trails. Without the levels, greedy's fill adds zones off the trails to every child, and the
walks between the tasks leave the trails: the plans with a low exposure are then poor.
Returns the first front: [(plan, fitness, off-trail h, level)], by fitness; a plan is valid only on p.at_level(level)."""
import numpy as np

from . import greedy, population, splice, tournament, vary


def off_trail(p):
    """Per node: no trail or road there (bridges and tunnels are ways)."""
    return (p.terrain.trail.ravel()[p.node_cell] == 0) & (p.node_level == 0)


def off_trail_h(p, routes):
    """The team-hours of walking off the trails. The minutes of a check (a repeated node) do not count: a team in a hut is not at risk."""
    off = off_trail(p)
    return sum(np.diff(t)[off[c[1:]] & (c[1:] != c[:-1])].sum() for c, t in routes) / 3600


def starts(p):
    """The greedy plan with 0, 1, ... all teams only on the trails: [(plan, level)]."""
    levels = [(np.arange(p.teams) < n) & p.can_stay for n in range(p.teams + 1)]
    return [(greedy(p.at_level(level)), level) for level in levels]


def flip(p, rng, level):
    """Each team changes its level with the chance 1 / teams (a team that cannot stay on the trails is free)."""
    return (level ^ (rng.random(p.teams) < 1 / p.teams)) & p.can_stay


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


def nsga2(p, rng, evals=1500, pop=30, levels=True):
    """levels=False: all teams are free (the ablation of scripts/final.py)."""
    free = np.zeros(p.teams, bool)
    x = [(s, free) for s in population(p, rng, pop)]
    if levels:
        first = starts(p)[:pop]
        x[:len(first)] = first
    F = np.array([objectives(p.at_level(level), s) for s, level in x])
    for _ in range(max(1, evals // pop - 1)):
        rank = ranks(F)
        better = np.argsort(np.lexsort((-crowding(F, rank), rank)))  # 0: the best (lowest rank, then most crowding)
        kids = []
        for _ in range(pop):
            (a, la), (b, lb) = tournament(rng, x, -better, 2), tournament(rng, x, -better, 2)
            level = flip(p, rng, np.where(rng.random(p.teams) < .5, la, lb)) if levels else free
            route = [splice(rng, r, s) for r, s in zip(a, b)]
            kids.append((vary(p.at_level(level), rng, route, int(rng.integers(p.teams))), level))
        x, F = x + kids, np.vstack([F, [objectives(p.at_level(level), s) for s, level in kids]])
        _, u = np.unique(F.round(12), axis=0, return_index=True)  # a clone takes a place and adds no plan
        x, F = [x[i] for i in u], F[u]
        rank = ranks(F)
        keep = np.lexsort((-crowding(F, rank), rank))[:pop]
        x, F = [x[i] for i in keep], F[keep]
    first = np.flatnonzero(ranks(F) == 0)
    return [(x[i][0], -F[i, 0], F[i, 1], x[i][1]) for i in first[np.argsort(F[first, 0])]]
