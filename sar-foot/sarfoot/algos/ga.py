"""A real-coded Genetic Algorithm (as Trojanowski et al. 2024, cited by SAREnv, for UAV teams):
tournament selection, uniform crossover per waypoint, Gaussian mutation, elitism. Same encoding as PSO.
ls: memetic (Moscato 1989): each generation, the best plan improves itself with local search (as many evaluations
as the population)."""
import numpy as np

from . import local_search, population, tournament, vary


def ga(p, rng, evals=1500, pop=30, elite=2, sigma=0.05, seed_plan="greedy", ls=True):
    x = population(p, rng, pop, seed_plan)
    f = np.array([p.fitness(p.decode(xi)) for xi in x])
    for _ in range(max(1, evals // (pop * (1 + ls)) - 1)):
        if ls:
            b = int(np.argmax(f))
            x[b] = p.encode(local_search(p, p.decode(x[b]), rng, pop, f[b])[0])
            f[b] = p.fitness(p.decode(x[b]))  # the encoding keeps k waypoints: score what it keeps
        kids = [vary(p, rng, tournament(rng, x, f), tournament(rng, x, f), sigma) for _ in range(pop - elite)]
        top = np.argsort(-f)[:elite]
        x = np.vstack([x[top], kids])
        f = np.concatenate([f[top], [p.fitness(p.decode(xi)) for xi in kids]])
    return p.decode(x[np.argmax(f)])
