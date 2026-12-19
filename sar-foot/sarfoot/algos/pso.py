"""Particle Swarm Optimisation (Kennedy & Eberhart 1995), constriction form (Clerc & Kennedy 2002).

A particle is the whole plan: k waypoints per team in [0, 1]^2, each snapped to the nearest hub
(problem.decode). Good when a planner wants a few waypoints per team ('search around these spots'),
and as a refiner of a constructed plan (seed_plan)."""
import numpy as np

from . import population


def pso(p, rng, evals=1500, pop=30, w=0.729, c1=1.49445, c2=1.49445, seed_plan="greedy"):
    x = population(p, rng, pop, seed_plan)
    v = np.zeros_like(x)
    pb, pf = x.copy(), np.array([p.fitness(p.decode(xi)) for xi in x])
    for _ in range(max(1, evals // pop - 1)):
        g = pb[np.argmax(pf)]
        v = w * v + c1 * rng.random(x.shape) * (pb - x) + c2 * rng.random(x.shape) * (g - x)
        x = np.clip(x + v, 0, 1)
        f = np.array([p.fitness(p.decode(xi)) for xi in x])
        up = f > pf
        pb[up], pf[up] = x[up], f[up]
    return p.decode(pb[np.argmax(pf)])
