"""Every planner: f(problem, rng, evals, **params) -> one hub sequence per team (problem.expand walks them).
evals: the fitness evaluations of a metaheuristic; the constructive planners ignore it."""
import numpy as np


def greedy(p, rng=None, evals=None, seqs=None):
    """Baseline (SAREnv's Greedy, lifted to hubs and walking time): the best discounted prize per hour. seqs: a plan to
    go on from."""
    return p.construct(lambda k, cur, cand, t: cand[np.argmax(p.eta(cur, cand, t))], seqs)


def random(p, rng, evals=None):
    """Baseline: any reachable free hub."""
    return p.construct(lambda k, cur, cand, t: rng.choice(cand))


def population(p, rng, pop, seed_plan):
    """pop random plans; seed_plan: "greedy", or any plan (e.g. ACO's) to refine, as the first member; None: from
    scratch."""
    x = [random(p, rng) for _ in range(pop)]
    if seed_plan is not None:
        x[0] = greedy(p) if seed_plan == "greedy" else p.feasible(seed_plan)
    return x


MOVES = ("drop", "insert", "replace", "reverse")
NEAR = 30  # the candidates of a move: the tasks closest (walk to the entry) to the task before


def neighbour(p, seqs, k, move, i, j):
    """The feasible plan after one move on team k's sequence at place i, or None (the move changes nothing):
      drop     take out task i;
      insert   put the j-th nearest task before place i; if another team has it, that team gives it (a transfer);
      replace  put it in place of task i; if another team has it, that team gets task i (a swap);
      reverse  walk the stretch i..j backwards, each sweep from its other end (i = j: turn one sweep)."""
    new = [list(q) for q in seqs]
    seq = new[k]
    if move == "drop":
        del seq[i]
    elif move == "reverse":
        seq[i:j + 1] = [int(p.twin[h]) for h in seq[i:j + 1][::-1]]
    else:
        prev = seq[i - 1] if i else p.start_hub[k]
        walk = p.T[prev] - p.serv_t
        walk[:p.n_ends] = np.inf
        walk[np.isin(p.task, p.task[seq])] = np.inf
        if j >= len(walk) or not np.isfinite(walk[h := int(np.argsort(walk, kind="stable")[j])]):
            return None
        old = seq[i:i + 1] if move == "replace" else []
        for q in new:
            at = next((n for n, x in enumerate(q) if p.task[x] == p.task[h]), None)
            if at is not None:
                q[at:at + 1] = old
        seq[i:i + len(old)] = [h]
    new = p.feasible(new)
    return None if new == seqs else new


def random_neighbour(p, rng, seqs, k):
    n = len(seqs[k])
    move = MOVES[rng.integers(len(MOVES))] if n else "insert"
    i = int(rng.integers(n + (move == "insert")))
    return neighbour(p, seqs, k, move, i, int(rng.integers(i, n)) if move == "reverse" else int(rng.integers(NEAR)))


def splice(rng, a, b):
    """One-point crossover of two routes: the head of a, then the tail of b (feasible() drops a task that comes twice)."""
    i = int(rng.integers(max(len(a), len(b)) + 1))
    return a[:i] + b[i:]


def give(p, seqs, k, route):
    """The plan with this route for team k; the other teams lose its tasks."""
    has = set(p.task[route])
    return [list(route) if n == k else [j for j in q if p.task[j] not in has] for n, q in enumerate(seqs)]


def vary(p, rng, seqs, k, fill=1.0):
    """A child: the plan with one random move on team k, then greedy uses the time left of every team (in a share `fill`
    of the children)."""
    seqs = p.feasible(seqs)
    seqs = random_neighbour(p, rng, seqs, k) or seqs
    return greedy(p, seqs=seqs) if fill >= 1 or rng.random() < fill else seqs


def tournament(rng, x, f, n=3):
    i = rng.integers(len(x), size=n)
    return x[i[np.argmax(np.asarray(f)[i])]]


def local_search(p, seqs, rng, evals, f=None, fill=0.0):
    """Stochastic hill climbing on task sequences, for climb, ACO (MMAS + local search, Stutzle & Hoos 2000), GA
    and CC (memetic, Moscato 1989): one random move (neighbour) per evaluation, and a move that raises the fitness stays.
    fill: the share of the moves after which greedy uses the time left of every team, as in the children of the GA and CC (vary).
    Returns (the feasible sequences, their fitness)."""
    seqs = p.feasible(seqs)
    f = p.fitness(seqs) if f is None else f
    for _ in range(evals):
        k = int(rng.integers(p.teams))
        trial = vary(p, rng, seqs, k, fill) if fill else random_neighbour(p, rng, seqs, k)
        if trial not in (None, seqs) and (ft := p.fitness(trial)) > f:
            seqs, f = trial, ft
    return seqs, f


def climb(p, rng=None, evals=1500, fill=0.0):
    """Hill climbing, the baseline: the greedy plan, then local search with every evaluation. No population. Without rng the
    seed is fixed: the same problem gives the same plan. fill=1: with the greedy fill of the GA and CC, the fair baseline for them."""
    return local_search(p, greedy(p), np.random.default_rng(0) if rng is None else rng, evals - 1, fill=fill)[0]


from .aco import aco  # last: they import greedy and population from here
from .cc import cc
from .ga import ga
from .hgs import hgs

ALGOS = {"random": random, "greedy": greedy, "aco": aco, "ga": ga, "cc": cc,
         "hgs": hgs, "climb": climb}  # levy: the field rule
