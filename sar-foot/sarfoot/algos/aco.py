"""MAX-MIN Ant System (Stutzle & Hoos 2000) for the team orienteering problem.

The search space is a graph (trails, passes, valleys) and a route is a sequence of choices on it, which is what ants
build. On the search tasks it is still behind the GA and CC, and slower (wiki Results): an ant chooses among all the
tasks that it can reach, about 500. The pheromone tau[i, j] learns which hub-to-hub
legs good plans share; the heuristic eta (prize per hour, discounted at arrival) keeps each choice
sensible; the teams share one 'taken' set, so the ants of one colony split the area between the teams.
ls: the iteration best improves itself with local search (as many evaluations as the ants) before it deposits:
MMAS reaches its best results only with a local search (Stutzle & Hoos 2000).
"""
import numpy as np

from . import greedy, local_search


def aco(p, rng, evals=1500, ants=20, alpha=1.0, beta=2.0, rho=0.1, ls=True):
    M = len(p.hubs)
    tau_max = 1 / rho
    tau = np.full((M, M), tau_max)
    best = greedy(p)  # one deterministic ant: the colony starts from the greedy plan, never ends below it
    best_f = p.fitness(best)

    def choose(k, cur, cand, t):
        w = tau[cur, cand] ** alpha * p.eta(cur, cand, t) ** beta
        return rng.choice(cand, p=w / w.sum()) if w.sum() > 0 else rng.choice(cand)

    for it in range(max(1, evals // (ants * (1 + ls)))):
        colony = [p.construct(choose) for _ in range(ants)]
        fs = [p.fitness(s) for s in colony]
        i = int(np.argmax(fs))
        if ls:
            colony[i], fs[i] = local_search(p, colony[i], rng, ants, fs[i])
        if fs[i] > best_f:
            best, best_f = colony[i], fs[i]
        # MMAS: evaporate, then only the iteration best (every 5th iteration: the best so far) deposits
        tau *= 1 - rho
        dep, f = (best, best_f) if it % 5 == 4 else (colony[i], fs[i])
        for k, seq in enumerate(dep):
            legs = np.array([p.start_hub[k], *seq])
            tau[legs[:-1], legs[1:]] += f / max(best_f, 1e-12)
        np.clip(tau, tau_max / (2 * M), tau_max, out=tau)
    return best
