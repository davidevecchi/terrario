"""A Genetic Algorithm on task sequences: tournament selection, one-point crossover per team, one move as mutation, a
greedy fill of the time left (vary), elitism.
ls: memetic (Moscato 1989): each generation, the best plan improves itself with local search (as many evaluations
as the population)."""
import numpy as np

from . import local_search, population, splice, tournament, vary


def ga(p, rng, evals=1500, pop=30, elite=2, seed_plan="greedy", ls=True):
    x = population(p, rng, pop, seed_plan)
    f = np.array([p.fitness(s) for s in x])
    for _ in range(max(1, evals // (pop * (1 + ls)) - 1)):
        if ls:
            b = int(np.argmax(f))
            x[b], f[b] = local_search(p, x[b], rng, pop, f[b])
        kids = []
        for _ in range(pop - elite):
            a, b = tournament(rng, x, f), tournament(rng, x, f)
            kids.append(vary(p, rng, [splice(rng, s, t) for s, t in zip(a, b)], int(rng.integers(p.teams))))
        top = np.argsort(-f)[:elite]
        x = [x[i] for i in top] + kids
        f = np.concatenate([f[top], [p.fitness(s) for s in kids]])
    return x[int(np.argmax(f))]
