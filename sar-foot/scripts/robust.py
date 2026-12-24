"""The competitive coevolution prototype: plans against uncertain priors (wiki Results: Competitive coevolution).

    python scripts/robust.py --dataset ../SAREnv/sarenv_dataset/21
    python scripts/robust.py --dataset ../SAREnv/sarenv_dataset/21 --fit ../SAREnv/sarenv_dataset/{20,16,23}

--fit: the scenarios are the usual prior and the agent behaviours that explain Koester's tables on these other areas
(agents.plausible), with the usual even share and hub POD: no range without a source.

Planners with the same evaluations: climb on the usual prior (nominal), climb on the mean of the scenarios (mean),
climb and the GA on the worst regret (minimax, ga minimax), coev with
its parasites frozen at equal shares (frozen: the control), and coev. Regret: 1 - disc / the best disc known on that prior (climb on it, or any
plan of this run). "unseen": the worst regret on categories that no planner saw (UNSEEN).
"""
import argparse
import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # the processes are the parallel part
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context

import numpy as np

from sarfoot import ALGOS, Problem, agents, from_sarenv, prior
from sarfoot.algos import greedy, local_search
from sarfoot.algos.coev import against, coev, scenarios, values

UNSEEN = ("dementia", "climber", "child10-12")


def on(q):
    return Problem(replace(terrain, prob=q.reshape(terrain.prob.shape)), a.teams, a.hours)


def area_loss(par):
    return float(np.mean([agents.loss(t, "hiker", agents.simulate(t, "hiker", 1500, par=par)[0], d) for t, d in fit]))


def reference(i):
    q = on(ALL[:, i])
    return values(q, ALL, ALGOS["climb"](q, evals=a.evals))


def run(job):
    name, seed, eta = job
    rng = np.random.default_rng(seed)
    n = K.shape[1]
    y = None
    p = nominal if name == "nominal" else mean
    if name in ("nominal", "mean"):
        plan = ALGOS["climb"](p, rng, evals=a.evals)
    elif name == "minimax":
        plan = local_search(against(p, K, ref[:n]), greedy(p), rng, a.evals - 1)[0]
    elif name == "ga minimax":
        plan = ALGOS["ga"](against(p, K, ref[:n]), rng, evals=a.evals)
    else:
        plan, y = coev(p, K, ref[:n], rng, evals=a.evals, eta=eta)
    return values(p, ALL, plan), y


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, help="SAREnv dataset folder (the scenarios need its terrain)")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=5000)
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--eta", type=float, nargs="+", default=[10.0], help="coev: the parasites' growth rate(s)")
    ap.add_argument("--fit", nargs="+", metavar="DATASET", help="fit a set of behaviours on these areas; they are the scenarios")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="processes")
    a = ap.parse_args()
    terrain = from_sarenv(a.dataset, "medium", victim="hiker")
    fork = get_context("fork")  # the workers share the arrays and the Problems
    if a.fit:
        fit = [(t, t.distance_km()) for t in (from_sarenv(d, "medium", victim="hiker") for d in a.fit)]
        with ProcessPoolExecutor(a.jobs, mp_context=fork) as ex:
            found = agents.plausible(area_loss, agents.PARAMS["hiker"], np.random.default_rng(0), run=ex.map)
        print(f"{len(found)} plausible behaviours (random/route/direction: loss):", ", ".join(
            "/".join(f"{x:.0%}" for x in par["mix"]) + f": {f:.2f}" for par, f in found))
        sc = scenarios(terrain, ("hiker",), (prior.EPS,), (prior.HUB_POD,), behaviours=[par for par, _ in found])
    else:
        sc = scenarios(terrain)
    K = np.column_stack(list(sc.values()))
    new = scenarios(terrain, UNSEEN, eps=(0.05,), hub_pod=(0.6,))
    ALL = np.column_stack([K, *[new[f"{v}, eps 0.05, hub 0.6"] for v in UNSEEN], terrain.prob.ravel()])
    n, names = K.shape[1], list(sc)
    nominal, mean = on(terrain.prob), on(K.mean(1))
    with ProcessPoolExecutor(a.jobs, mp_context=fork) as ex:
        V0 = np.array(list(ex.map(reference, range(ALL.shape[1]))))
    ref = V0.max(0)  # the best known: a plan made for another prior can be better
    jobs = [(m, s, None) for m in ("nominal", "mean", "minimax", "ga minimax") for s in range(a.seeds)]
    jobs += [("frozen", s, 0.0) for s in range(a.seeds)] + [("coev", s, e) for e in a.eta for s in range(a.seeds)]
    with ProcessPoolExecutor(a.jobs, mp_context=fork) as ex:
        out = list(ex.map(run, jobs))
    V = np.array([v for v, _ in out])
    ref = np.maximum(ref, V.max(0))
    R = 1 - V / ref
    print(f"{n} scenarios; a plan made for one, on the others: median regret {np.median(1 - V0[:n, :n] / ref[:n]):.1%}")
    print(f"{'':12}{'worst regret':>16}{'mean regret':>16}{'unseen, worst':>16}{'usual prior':>16}   the worst scenario")
    ms = lambda v: f"{100 * v.mean():.1f} ± {100 * v.std():.1f} %"
    for key in dict.fromkeys((m, e) for m, _, e in jobs):
        i = [j for j, (m, _, e) in enumerate(jobs) if (m, e) == key]
        w = [names[k] for k in R[i][:, :n].argmax(1)]
        print(f"{key[0] + (f' {key[1]:g}' if key[1] else ''):12}{ms(R[i][:, :n].max(1)):>16}{ms(R[i][:, :n].mean(1)):>16}"
              f"{ms(R[i][:, n:-1].max(1)):>16}{ms(R[i][:, -1]):>16}   {max(set(w), key=w.count)}")
    y = np.mean([y for (_, y), (m, *_) in zip(out, jobs) if m == "coev"], 0)
    worst = {k: R[[j for j, (m, _, e) in enumerate(jobs) if (m, e) == k]][:, :n].max(1) for k in dict.fromkeys((m, e) for m, _, e in jobs)}
    last = worst["coev", a.eta[-1]]
    print("worst regret, coev - the other (points, mean ± s.e.):", ", ".join(
        f"{k[0]} {100 * (last.mean() - w.mean()):+.1f} ± {100 * np.sqrt((last.var(ddof=1) + w.var(ddof=1)) / len(w)):.1f}"
        for k, w in worst.items() if k[0] != "coev"))
    print("the parasites at the end:", ", ".join(f"{names[k]} {y[k]:.0%}" for k in np.argsort(-y)[:5]))
