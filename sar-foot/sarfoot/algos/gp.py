"""Genetic programming (Koza 1992), a prototype: evolve the dispatch rule of a constructive planner, a hyper-heuristic
(Burke et al. 2013). The rule scores each task a team can still do and the team takes the best one: a formula that a
coordinator can read and check. Terminals, per candidate task (scale-free, so a rule moves to another area):
  v  its value / the largest value       w  hours to walk there and do it     b  hours from it back to the base
  r  hours left in the cycle             d  lam^(arrival h): the time discount
Functions: + - * / (protected) min max. Tree: a terminal, a constant, or (op, left, right).
Fitness: the mean of fitness(plan) / fitness(greedy plan) over the training problems. Greedy's rule (v d / w) is in the
first population and the best tree always stays (elitism), so the result is never below greedy on the training set."""
import numpy as np

from . import tournament

OPS = {"+": np.add, "-": np.subtract, "*": np.multiply, "min": np.minimum, "max": np.maximum,
       "/": lambda a, b: np.divide(a, b, out=np.ones(np.broadcast(a, b).shape), where=np.abs(b) > 1e-9)}
TERMS = ["v", "w", "b", "r", "d"]
GREEDY = ("/", ("*", "v", "d"), "w")


def run(tree, env):
    if isinstance(tree, str):
        return env[tree]
    if not isinstance(tree, tuple):
        return tree
    return OPS[tree[0]](run(tree[1], env), run(tree[2], env))


def text(tree):
    if isinstance(tree, tuple):
        return f"{tree[0]}({text(tree[1])}, {text(tree[2])})" if tree[0] in ("min", "max") else \
            f"({text(tree[1])} {tree[0]} {text(tree[2])})"
    return tree if isinstance(tree, str) else f"{tree:g}"


def plan(p, tree):
    """The plan that the rule builds on problem p."""
    vmax = p.prize.max() or 1.0

    def choose(k, cur, cand, t):
        T = p.T[cur, cand] / 3600
        env = {"v": p.prize[cand] / vmax, "w": T, "b": p.back[cand, k] / 3600, "r": (p.budget - t) / 3600 + 0 * T,
               "d": p.lam ** (t / 3600 + T)}
        s = np.nan_to_num(np.broadcast_to(run(tree, env), cand.shape).astype(float), nan=-np.inf)
        return cand[np.argmax(s)]

    return p.construct(choose)


def _random(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return TERMS[rng.integers(len(TERMS))] if rng.random() < 0.8 else float(rng.choice([0.5, 1.0, 2.0]))
    op = list(OPS)[rng.integers(len(OPS))]
    return op, _random(rng, depth - 1), _random(rng, depth - 1)


def _paths(tree, at=()):
    yield at
    if isinstance(tree, tuple):
        yield from _paths(tree[1], at + (1,))
        yield from _paths(tree[2], at + (2,))


def _get(tree, at):
    return tree if not at else _get(tree[at[0]], at[1:])


def _put(tree, at, sub):
    if not at:
        return sub
    t = list(tree)
    t[at[0]] = _put(tree[at[0]], at[1:], sub)
    return tuple(t)


def _depth(tree):
    return 1 + max(_depth(tree[1]), _depth(tree[2])) if isinstance(tree, tuple) else 0


def gp(problems, rng, evals=600, pop=30, max_depth=6):
    """Evolve a rule on the training problems. Returns (tree, its fitness)."""
    base = [p.fitness(plan(p, GREEDY)) for p in problems]

    def fit(tree):
        return float(np.mean([p.fitness(plan(p, tree)) / b for p, b in zip(problems, base)]))

    trees = [GREEDY] + [_random(rng, 4) for _ in range(pop - 1)]
    f = np.array([fit(t) for t in trees])
    for _ in range(max(1, evals // pop - 1)):
        kids = []
        while len(kids) < pop - 1:
            a = tournament(rng, trees, f)
            if rng.random() < 0.9:  # subtree crossover
                b = tournament(rng, trees, f)
                kid = _put(a, list(_paths(a))[rng.integers(sum(1 for _ in _paths(a)))],
                           _get(b, list(_paths(b))[rng.integers(sum(1 for _ in _paths(b)))]))
            else:  # subtree mutation
                kid = _put(a, list(_paths(a))[rng.integers(sum(1 for _ in _paths(a)))], _random(rng, 2))
            kids.append(kid if _depth(kid) <= max_depth else a)  # depth limit against bloat
        top = int(np.argmax(f))
        trees, f = [trees[top]] + kids, np.concatenate([[f[top]], [fit(t) for t in kids]])
    return trees[int(np.argmax(f))], float(f.max())
