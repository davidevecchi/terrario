"""A real-coded Genetic Algorithm (as Trojanowski et al. 2024, cited by SAREnv, for UAV teams):
tournament selection, uniform crossover per waypoint, Gaussian mutation, elitism. Same encoding as PSO."""
import numpy as np

from . import population


def ga(p, rng, evals=1500, pop=30, elite=2, sigma=0.05, seed_plan="greedy"):
    x = population(p, rng, pop, seed_plan)
    f = np.array([p.fitness(p.decode(xi)) for xi in x])
    for _ in range(max(1, evals // pop - 1)):
        def pick(x=x, f=f):
            i = rng.integers(pop, size=3)
            return x[i[np.argmax(f[i])]]
        kids = []
        for _ in range(pop - elite):
            a, b = pick(), pick()
            gene = np.repeat(rng.random(p.dim // 2) < 0.5, 2)  # a waypoint (x, y) is one gene
            kid = np.where(gene, a, b)
            mut = np.repeat(rng.random(p.dim // 2) < 2 / p.k, 2)
            kids.append(np.clip(kid + mut * rng.normal(0, sigma, p.dim), 0, 1))
        top = np.argsort(-f)[:elite]
        x = np.vstack([x[top], kids])
        f = np.concatenate([f[top], [p.fitness(p.decode(xi)) for xi in kids]])
    return p.decode(x[np.argmax(f)])
