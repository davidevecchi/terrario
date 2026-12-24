"""Competitive coevolution (Hillis 1990), a prototype: search plans (hosts) against lost-person priors (parasites), for a plan
that is good whichever prior is right.
Regret of a plan on a prior: 1 - its disc / the disc of a plan made for that prior (ref). Not the raw disc: the parasites
would only move the person out of reach.
- Parasites: the share of each scenario (scenarios()) in a population, by replicator dynamics: a scenario on which the
  leading plan has a large regret grows. MUT keeps every scenario alive.
- Hosts: the memetic GA; a plan's fitness is its mean regret over the parasites' shares.
- Hall of fame (the generational memory): the plan with the smallest worst regret over all scenarios is returned.
disc is linear in the prior, and the best disc is convex in it. Thus over all mixtures of the scenarios the worst relative
regret is at a scenario itself: a finite set of extreme priors is enough, and against(p, S, ref) with climb is the direct way."""
import copy

import numpy as np

from .. import agents, prior
from . import local_search, population, splice, tournament, vary

MUT = 0.01
# The extremes. No source for EPS_MAX and HUB_MAX (the prior's EPS is 0.05, its HUB_POD 0.6): they set how wide the doubt is
EPS_MAX, HUB_MAX = 0.2, 0.9


def scenarios(terrain, victims=("hiker", "hunter", "gatherer", "despondent"), eps=(0, EPS_MAX), hub_pod=(0, HUB_MAX), n=20000,
              behaviours=None):
    """{name: flat prior, sum 1}: each find model x the even share eps x the POD of the hub search. The models: Koester's
    raked map of each category, the first one's with straight rings, and its agents with one strategy only.
    behaviours: parameters of agents.plausible: then the models are the raked maps and these agents, nothing else."""
    v = victims[0]
    inside = prior.model(terrain, v)[1]["inside"][:terrain.prob.size]
    maps = {c: prior.composite(prior.model(terrain, c, eps=0, hub_pod=0)[0]).ravel() for c in victims}
    if behaviours:
        for par in behaviours:
            name = "agents " + "/".join(f"{x:.0%}" for x in par["mix"])
            maps[f"{name} #{len(maps)}"] = agents.simulate(terrain, v, n=n, par=par)[0].ravel()
    else:
        maps[f"{v} straight"] = prior.composite(prior.model(terrain, v, walk_dist=False, eps=0, hub_pod=0)[0]).ravel()
    if v in agents.PARAMS and not behaviours:
        for i, s in enumerate(("random", "route", "direction")):
            par = {**agents.PARAMS[v], "mix": tuple(np.eye(3)[i])}
            maps[f"agents {s}"] = agents.simulate(terrain, v, n=n, par=par)[0].ravel()
    out = {}
    for h in hub_pod:
        hub = prior.model(terrain, v, hub_pod=h)[1]["hub"][:terrain.prob.size]
        for e in eps:
            for name, m in maps.items():
                q = ((1 - e) * m + e * inside / inside.sum()) * hub
                out[f"{name}, eps {e:g}, hub {h:g}"] = q / q.sum()
    return out


def values(p, S, seqs):
    """The plan's disc on each prior (the columns of S: cells x scenarios), from one simulation."""
    ids, ts, q = p.sightings(p.expand(seqs))
    unit = copy.copy(p)
    unit.prob = np.ones_like(p.prob)
    return (unit.gain(ids, q) * p.lam ** (ts / 3600)) @ S[ids]


def against(p, S, ref, y=None):
    """The problem with the fitness - regret: the worst over the scenarios, or the mean by the shares y. Any planner of
    ALGOS that starts from a plan runs on it."""
    r = copy.copy(p)
    r.fitness = lambda seqs: -float((lambda g: g.max() if y is None else g @ y)(1 - values(p, S, seqs) / ref))
    return r


def coev(p, S, ref, rng, evals=1500, pop=30, elite=2, eta=10.0, seed_plan="greedy"):
    """Returns (plan, the parasites' shares at the end)."""
    regret = lambda s: 1 - values(p, S, s) / ref
    x = population(p, rng, pop, seed_plan)
    R = np.array([regret(s) for s in x])
    y = np.full(S.shape[1], 1 / S.shape[1])
    fame = min(zip(R.max(1), range(pop), x))
    for _ in range(max(1, evals // (2 * pop) - 1)):
        b = int(np.argmin(R @ y))
        x[b], _ = local_search(against(p, S, ref, y), x[b], rng, pop, -float(R[b] @ y))
        R[b] = regret(x[b])
        y = y * np.exp(eta * R[b])
        y = (1 - MUT) * y / y.sum() + MUT / len(y)
        f = -R @ y
        top = np.argsort(-f)[:elite]
        kids = []
        for _ in range(pop - elite):
            a, c = tournament(rng, x, f), tournament(rng, x, f)
            kids.append(vary(p, rng, [splice(rng, s, t) for s, t in zip(a, c)], int(rng.integers(p.teams))))
        fame = min(fame, (R[b].max(), b, x[b]))
        x, R = [x[i] for i in top] + kids, np.vstack([R[top], [regret(s) for s in kids]])
        i = int(np.argmin(R.max(1)))
        fame = min(fame, (R[i].max(), i, x[i]))
    return fame[2], y
