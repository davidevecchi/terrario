"""Every planner: f(problem, rng, evals, **params) -> one hub sequence per team (problem.expand walks them).
evals: the fitness evaluations of a metaheuristic; the constructive planners ignore it."""
import numpy as np


def greedy(p, rng=None, evals=None):
    """Baseline (SAREnv's Greedy, lifted to hubs and walking time): the best discounted prize per hour."""
    return p.construct(lambda k, cur, cand, t: cand[np.argmax(p.eta(cur, cand, t))])


def random(p, rng, evals=None):
    """Baseline: any reachable free hub."""
    return p.construct(lambda k, cur, cand, t: rng.choice(cand))


def population(p, rng, pop, seed_plan):
    """pop random plans in the continuous encoding (PSO, GWO, GA); seed_plan: "greedy", or any plan (e.g. ACO's) to
    refine, as the first member; None: from scratch."""
    x = rng.random((pop, p.dim))
    if seed_plan is not None:
        x[0] = p.encode(greedy(p) if seed_plan == "greedy" else seed_plan)
    return x


from .aco import aco  # last: they import greedy and population from here
from .ga import ga
from .gwo import gwo
from .levy import levy
from .pso import pso

ALGOS = {"random": random, "greedy": greedy, "levy": levy, "aco": aco, "pso": pso, "gwo": gwo, "ga": ga}
