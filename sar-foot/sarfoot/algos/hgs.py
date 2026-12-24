"""Hybrid genetic search (Vidal et al. 2012, for vehicle routing), on task sequences: a GA that also rewards a plan for
being different from the others, and that improves every child with local search (the education).
- biased fitness: the rank by fitness + (1 - elite / size) x the rank by diversity (the mean distance to the `close`
  nearest plans). Distance: the share of the legs (task to task) that two plans do not share (broken pairs). It picks
  the parents (binary tournament) and the survivors;
- survivors: when mu + lam plans are there, clones go first, then the worst biased fitness, until mu are left.
Not from Vidal: no infeasible subpopulation (Problem.feasible repairs every plan), and no restart.
For long runs (50 000 evals): at 5000 it educates about 30 plans, and climb is better (wiki Results)."""
import numpy as np

from . import greedy, local_search, population, splice


def legs(p, seqs):
    return {(int(a), int(b)) for k, q in enumerate(seqs)
            for a, b in zip(p.task[[p.start_hub[k], *q]], p.task[[*q, p.base_hub[k]]])}


def biased(f, D, elite, close):
    """The biased fitness of each plan (small is good), from the fitness f and the distances D."""
    n = len(f)
    near = np.sort(D + np.diag(np.full(n, np.inf)), 1)[:, :min(close, n - 1)].mean(1)
    rank = lambda v: np.argsort(np.argsort(-v, kind="stable"), kind="stable") / n
    return rank(np.asarray(f)) + (1 - min(elite, n) / n) * rank(near)


def hgs(p, rng, evals=1500, mu=10, lam=20, elite=4, close=3, educate=150, seed_plan="greedy"):
    x, f, L = [], [], []

    def add(plan, n):
        plan, fp = local_search(p, plan, rng, n)
        x.append(plan)
        f.append(fp)
        L.append(legs(p, plan))
        return n + 1

    def dist():
        return np.array([[1 - len(a & b) / max(len(a), len(b), 1) for b in L] for a in L])

    left = evals
    for plan in population(p, rng, mu, seed_plan):
        left -= add(plan, min(educate, left - 1))
        if left < 2:
            break
    while left > 1:
        score = biased(f, dist(), elite, close)
        a, b = (x[min(rng.integers(len(x), size=2), key=lambda i: score[i])] for _ in range(2))
        kid = [splice(rng, s, t) for s, t in zip(a, b)]
        left -= add(greedy(p, seqs=kid), min(educate, left - 1))
        if len(x) >= mu + lam:
            while len(x) > mu:
                D = dist()
                score = biased(f, D, elite, close)
                clone = ((D + np.eye(len(x))) == 0).any(1)
                score[int(np.argmax(f))] = -1  # the best plan stays
                i = int(np.argmax(score + 10 * clone * (score >= 0)))
                del x[i], f[i], L[i]
    return x[int(np.argmax(f))]
