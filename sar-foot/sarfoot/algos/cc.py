"""Cooperative coevolution (Potter & De Jong 1994): one population per team, each evolving that team's waypoints
(the GA's encoding and operators). A member is scored in the context of the best member of every other population,
so the teams split the area between them through the shared fitness (the overlap counts once). The plan splits by
team on its own: a search is several teams, each with its own route.
ls: as the GA (memetic): after each round over the teams, the context plan improves itself with local search."""
import numpy as np

from . import local_search, population, tournament, vary


def cc(p, rng, evals=1500, pop=10, sigma=0.05, seed_plan="greedy", ls=True):
    x = population(p, rng, pop, seed_plan).reshape(pop, p.teams, -1)
    best = x[0].copy()  # the context: the best member of each population (the seed plan first)
    best_f = p.fitness(p.decode(best.ravel()))
    f = np.full((p.teams, pop), -np.inf)
    f[:, 0] = best_f
    left = evals - 1
    while left > 0:
        for k in range(p.teams):
            kids = [vary(p, rng, tournament(rng, x[:, k], f[k]), tournament(rng, x[:, k], f[k]), sigma)
                    for _ in range(pop - 1)]
            fk = []
            for kid in kids:
                plan = best.copy()
                plan[k] = kid
                fk.append(p.fitness(p.decode(plan.ravel())))
                if fk[-1] > best_f:
                    best[k], best_f = kid, fk[-1]
            x[0, k], x[1:, k] = best[k], kids  # elitism: the context member stays
            f[k] = [best_f, *fk]
            left -= pop - 1
        if ls and left > 0:
            seqs, _ = local_search(p, p.decode(best.ravel()), rng, pop)
            left -= pop
            new = p.encode(seqs).reshape(p.teams, -1)
            fn = p.fitness(p.decode(new.ravel()))  # the encoding keeps k waypoints: score what it keeps
            if fn > best_f:
                best, best_f = new, fn
                x[0], f[:, 0] = best, best_f
    return p.decode(best.ravel())
