"""MAP-Elites (Mouret & Clune 2015), a prototype: a catalogue of good plans that differ in ways a coordinator cares about.
The archive is a grid over two features of a plan; each box keeps the plan with the best disc that falls in it:
- the team-hours off the trails (nsga2.off_trail_h: the rescuers' risk), in steps of STEP[0];
- the share of the plan's find (pos) that comes in the first hour, in steps of STEP[1].
The parents are drawn uniformly from the boxes. Half of the children come from the GA's operators (two parents, greedy
fills the time left), half from one move on one parent, with no fill: only these can give time back, thus reach the
boxes with few hours off the trails. Returns {box: (plan, disc, off-trail h, first-hour share)}.
move takes a plan to a new prior (after a clue). There, a climb from the archive's best plan is not better than one from
greedy (wiki Results)."""
import numpy as np

from . import population, random_neighbour, splice, vary
from .nsga2 import off_trail_h

STEP = 1.0, 0.1


def features(p, seqs):
    """(disc, off-trail team-h, first-hour share of the find), from one simulation."""
    routes = p.expand(seqs)
    ids, ts, q = p.sightings(routes)
    g = p.gain(ids, q)
    return (float((g * p.lam ** (ts / 3600)).sum()), float(off_trail_h(p, routes)),
            float(g[ts <= 3600].sum() / max(g.sum(), 1e-12)))


def archive(entries):
    """The best (plan, disc, off-trail h, first-hour share) of each box."""
    out = {}
    for e in entries:
        box = int(e[2] / STEP[0]), int(e[3] / STEP[1])
        if box not in out or e[1] > out[box][1]:
            out[box] = e
    return out


def mapelites(p, rng, evals=1500, pop=30, seed_plan="greedy"):
    grid = archive((s, *features(p, s)) for s in population(p, rng, pop, seed_plan))
    for _ in range(evals - pop):
        x = list(grid.values())
        a, b = (x[i][0] for i in rng.integers(len(x), size=2))
        k = int(rng.integers(p.teams))
        kid = vary(p, rng, [splice(rng, s, t) for s, t in zip(a, b)], k) if rng.random() < 0.5 else \
            random_neighbour(p, rng, a, k) or a
        grid = archive([*x, (kid, *features(p, kid))])
    return grid


def move(p, q, seqs):
    """The plan of problem p on problem q, the same area with another prior: the tasks have the same cuts, but q numbers
    them by its own values and keeps its own best ones. A task that q does not have is dropped."""
    key = lambda r, i: (int(r.hubs[i]), int(r.exit[i]), r.kind[i])
    at = {key(q, i): i for i in range(q.n_ends, len(q.hubs))}
    return q.feasible([[at[key(p, i)] for i in s if key(p, i) in at] for s in seqs])
