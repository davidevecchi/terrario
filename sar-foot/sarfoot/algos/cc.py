"""The planner that we recommend: cooperative coevolution (Potter & De Jong 1994): one population per team, each evolving that team's task sequence
with the GA's operators. A member is scored in the context plan, the best plan so far: it takes its tasks from the
other teams there (give), and the greedy fill gives them other tasks for the time they win.
ls: as the GA (memetic): after each round over the teams, the context plan improves itself with local search."""
import numpy as np

from . import give, local_search, population, splice, tournament, vary


def cc(p, rng, evals=1500, pop=10, seed_plan="greedy", ls=True):
    x = population(p, rng, pop, seed_plan)
    best = x[0]  # the context plan (the seed plan first)
    best_f = p.fitness(best)
    x = [[plan[k] for plan in x] for k in range(p.teams)]
    f = np.full((p.teams, pop), -np.inf)
    f[:, 0] = best_f
    left = evals - 1
    while left > 0:
        for k in range(p.teams):
            kids, fk, context = [], [], best
            for _ in range(pop - 1):
                route = splice(rng, tournament(rng, x[k], f[k]), tournament(rng, x[k], f[k]))
                plan = vary(p, rng, give(p, context, k, route), k)
                kids.append(plan[k])
                fk.append(p.fitness(plan))
                if fk[-1] > best_f:
                    best, best_f = plan, fk[-1]
            x[k], f[k] = [best[k], *kids], [best_f, *fk]  # elitism: the context member stays
            left -= pop - 1
        if ls and left > 0:
            best, best_f = local_search(p, best, rng, pop, best_f)
            left -= pop
            for k in range(p.teams):
                x[k][0], f[k, 0] = best[k], best_f
    return best
