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
    """pop random plans in the continuous encoding (PSO, GA); seed_plan: "greedy", or any plan (e.g. ACO's) to
    refine, as the first member; None: from scratch."""
    x = rng.random((pop, p.dim))
    if seed_plan is not None:
        x[0] = p.encode(greedy(p) if seed_plan == "greedy" else seed_plan)
    return x


def vary(p, rng, a, b, sigma):
    """One child of a and b in the continuous encoding (a whole plan or one team's part): uniform crossover per
    waypoint, then Gaussian mutation of about 2 waypoints per team."""
    n = a.size // 2
    kid = np.where(np.repeat(rng.random(n) < 0.5, 2), a, b)
    mut = np.repeat(rng.random(n) < 2 / p.k, 2)
    return np.clip(kid + mut * rng.normal(0, sigma, a.size), 0, 1)


def tournament(rng, x, f, n=3):
    i = rng.integers(len(x), size=n)
    return x[i[np.argmax(f[i])]]


def local_search(p, seqs, rng, evals, f=None, near=8):
    """Stochastic hill climbing on hub sequences, for ACO (MMAS + local search, Stutzle & Hoos 2000) and GA (memetic,
    Moscato 1989). One move per evaluation: drop a hub, insert or put in place a free hub (one of the `near` closest
    to the one before), or reverse a stretch of one team's sequence. A move that raises the fitness stays.
    Returns (the feasible sequences, their fitness)."""
    seqs = p.feasible(seqs)
    f = p.fitness(seqs) if f is None else f
    for _ in range(evals):
        k = int(rng.integers(p.teams))
        new = list(seqs[k])
        move = int(rng.integers(4)) if new else 1
        i = int(rng.integers(len(new) + (move == 1)))
        if move == 0:
            del new[i]
        elif move == 3:
            j = int(rng.integers(i, len(new))) + 1
            new[i:j] = new[i:j][::-1]
        else:
            used = {h for q in seqs for h in q}
            prev = new[i - 1] if i else p.start_hub[k]
            free = [h for h in np.argsort(p.T[prev]) if h >= p.n_ends and h not in used][:near]
            if not free:
                continue
            h = int(free[rng.integers(len(free))])
            if move == 1:
                new.insert(i, h)
            else:
                new[i] = h
        trial = p.feasible(seqs[:k] + [new] + seqs[k + 1:])
        ft = p.fitness(trial)
        if ft > f:
            seqs, f = trial, ft
    return seqs, f


from .aco import aco  # last: they import greedy and population from here
from .cc import cc
from .ga import ga
from .pso import pso

ALGOS = {"random": random, "greedy": greedy, "aco": aco, "pso": pso, "ga": ga, "cc": cc}  # levy: the field rule
