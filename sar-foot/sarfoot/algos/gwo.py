"""Grey Wolf Optimizer (Mirjalili et al. 2014): the predator-prey metaphor.

The three best plans (alpha, beta, delta wolves) estimate where the 'prey' (the best plan) is; every
wolf moves to the mean of three moves that encircle them. a falls from 2 to 0: wide encircling
(exploration, |A| > 1) first, then the attack (exploitation). Same encoding as PSO."""
import numpy as np

from . import population


def gwo(p, rng, evals=1500, pop=30, seed_plan="greedy"):
    x = population(p, rng, pop, seed_plan)
    f = np.array([p.fitness(p.decode(xi)) for xi in x])
    iters = max(1, evals // pop - 1)
    for it in range(iters):
        leaders = x[np.argsort(-f)[:3]]
        a = 2 * (1 - it / iters)
        moves = []
        for lead in leaders:
            A = a * (2 * rng.random(x.shape) - 1)
            C = 2 * rng.random(x.shape)
            moves.append(lead - A * np.abs(C * lead - x))
        new = np.clip(np.mean(moves, axis=0), 0, 1)
        nf = np.array([p.fitness(p.decode(xi)) for xi in new])
        up = nf > f  # greedy selection: a wolf keeps its place if the move is worse
        x[up], f[up] = new[up], nf[up]
    return p.decode(x[np.argmax(f)])
