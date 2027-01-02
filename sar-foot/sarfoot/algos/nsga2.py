"""NSGA-II (Deb et al. 2002): plans that trade the find against the rescuers' exposure.
Objectives (both minimised): -fitness, and the team-hours off the trails (CNSAS: off the trails the risk to the rescuers
grows; at night they stay on the trails). It is an exposure, not a risk: a meadow counts as a steep wood. The GA's
operators; binary tournament on (rank, crowding); (mu + lambda) survival without duplicates.
An individual is a plan and a level per team (Problem.at_level): free, or only on the trails. So one plan mixes teams of both
kinds. A child gets the level of each team from one of its two parents, then flip(). The first population has the greedy plan for
0, 1, ... teams that stay on the trails. Without the levels, greedy's fill adds zones off the trails to every child, and the
walks between the tasks leave the trails: the plans with a low exposure are then poor.
The sum of the hours does not see who takes them. most limits them per team: caps().
Returns the first front: [(plan, fitness, off-trail h, level)], by fitness; a plan is valid only on p.at_level(level)."""
import numpy as np

from . import cc, greedy, population, random_neighbour, splice, tournament, vary


def off_trail(p):
    """Per node: no trail or road there (bridges and tunnels are ways)."""
    return (p.terrain.trail.ravel()[p.node_cell] == 0) & (p.node_level == 0)


def off_trail_s(p, routes):
    """Per team: the seconds of walking off the trails. The time of a check (a repeated node) does not count: a team in a hut is not at risk."""
    off = off_trail(p)
    return [np.diff(t)[off[c[1:]] & (c[1:] != c[:-1])].sum() for c, t in routes]


def off_trail_h(p, routes):
    """The team-hours of walking off the trails."""
    return sum(off_trail_s(p, routes)) / 3600


def caps(most, teams):
    """The most hours off the trails of the most exposed team, of the second, ...: most / k. More hours for fewer teams: at most k teams
    can have most / k hours or more. The rule is our choice: no source gives it."""
    return most / np.arange(1, teams + 1)


def starts(p):
    """The greedy plan with 0, 1, ... all teams only on the trails: [(plan, level)]."""
    levels = [(np.arange(p.teams) < n) & p.can_stay for n in range(p.teams + 1)]
    return [(greedy(p.at_level(level)), level) for level in levels]


def flip(p, rng, level):
    """Each team changes its level with the chance 1 / teams (a team that cannot stay on the trails is free)."""
    return (level ^ (rng.random(p.teams) < 1 / p.teams)) & p.can_stay


def off_share(p):
    """Per task: the share of its nodes (entry and sweep) that are off the trails."""
    off = off_trail(p)
    return np.array([off[np.r_[h, p.serv[i][0]].astype(int)].mean() for i, h in enumerate(p.hubs)])


def risk_vary(p, rng, seqs, k, off, risk):
    """As vary(), but the greedy fill lowers the score of the tasks off the trails, by a random weight per child."""
    seqs = p.feasible(seqs)
    seqs = random_neighbour(p, rng, seqs, k) or seqs
    w = risk * rng.random()

    def choose(team, cur, cand, t):
        return cand[np.argmax(p.eta(team, cur, cand, t) * (1 - w * off[cand]))]

    return p.construct(choose, seqs)


def objectives(p, seqs, most=None):
    """-fitness, the team-hours off the trails, and the hours over the caps (0: none)."""
    s = off_trail_s(p, p.expand(seqs))
    over = 0 if most is None else np.maximum(np.sort(s)[::-1] / 3600 - caps(most, p.teams), 0).sum()
    return np.array([-p.fitness(seqs), sum(s) / 3600, over])


def ranks(F):
    """Non-dominated sorting: 0 for the first front. The last column is the violation of the caps: less of it dominates, and the objectives
    decide between equals (constrained domination, Deb et al. 2002, Definition 1)."""
    F, v = F[:, :-1], F[:, -1]
    dom = (F[:, None] <= F[None]).all(-1) & (F[:, None] < F[None]).any(-1)  # dom[i, j]: i dominates j
    dom = (v[:, None] < v) | (v[:, None] == v) & dom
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
        for m in range(F.shape[1] - 1):  # not the violation
            o = i[np.argsort(F[i, m])]
            span = F[o[-1], m] - F[o[0], m] or 1.0
            d[o[[0, -1]]] = np.inf
            d[o[1:-1]] += (F[o[2:], m] - F[o[:-2], m]) / span
    return d


def nsga2(p, rng, evals=1500, pop=30, levels=True, most=None, cc_share=0.2, risk=0.0):
    """levels=False: all teams are free (the ablation of scripts/final.py). most: the hours off the trails that the most exposed team can
    have; the others get less (caps()). None: no limit."""
    free = np.zeros(p.teams, bool)
    x = [(s, free) for s in population(p, rng, pop)]
    if levels:
        first = starts(p)[:pop]
        x[:len(first)] = first
    cc_evals = int(evals * cc_share)
    if cc_evals:
        # CC with free teams and CC on the trails, in place of the last random plans
        seeds = [free, p.can_stay.copy()] if levels and p.can_stay.any() else [free]
        x[-len(seeds):] = [(cc(p.at_level(level), rng, cc_evals), level) for level in seeds]
        evals -= len(seeds) * cc_evals
    off = off_share(p)
    F = np.array([objectives(p.at_level(level), s, most) for s, level in x])
    for _ in range(max(1, evals // pop - 1)):
        rank = ranks(F)
        better = np.argsort(np.lexsort((-crowding(F, rank), rank)))  # 0: the best (lowest rank, then most crowding)
        kids = []
        for _ in range(pop):
            (a, la), (b, lb) = tournament(rng, x, -better, 2), tournament(rng, x, -better, 2)
            level = flip(p, rng, np.where(rng.random(p.teams) < .5, la, lb)) if levels else free
            route = [splice(rng, r, s) for r, s in zip(a, b)]
            q, k = p.at_level(level), int(rng.integers(p.teams))
            kids.append((risk_vary(q, rng, route, k, off, risk) if risk else vary(q, rng, route, k), level))
        x, F = x + kids, np.vstack([F, [objectives(p.at_level(level), s, most) for s, level in kids]])
        _, u = np.unique(F.round(12), axis=0, return_index=True)  # a clone takes a place and adds no plan
        x, F = [x[i] for i in u], F[u]
        rank = ranks(F)
        keep = np.lexsort((-crowding(F, rank), rank))[:pop]
        x, F = [x[i] for i in keep], F[keep]
    first = np.flatnonzero((ranks(F) == 0) & (F[:, -1] == 0))
    if not first.size:
        raise ValueError(f"no plan found within {most:g} h off the trails: more hours or more evaluations")
    return [(x[i][0], -F[i, 0], F[i, 1], x[i][1]) for i in first[np.argsort(F[first, 0])]]
