"""The MAP-Elites prototype on search tasks (wiki Results: MAP-Elites).

    python scripts/elites.py --dataset ../SAREnv/sarenv_dataset/21 --evals 5000      # none: the synthetic scenario

1. The archive against the NSGA-II front, the same evaluations: the boxes filled, and the best disc under a cap on the
   off-trail team-hours. Writes OUT/elites.pdf (the archive of seed 0).
2. A clue changes the prior before the teams leave: plan again with few evaluations, from the archive's best plan (its
   scoring costs evaluations too), from the old climb plan, and from greedy (climb). The clue's place is drawn from
   the prior, and the prior is multiplied by a Gaussian around it (CLUE_M) plus a floor (FLOOR: the clue can be false).
"""
import argparse
import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # the processes are the parallel part
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sarfoot import ALGOS, Problem, from_sarenv, synthetic
from sarfoot.algos import local_search
from sarfoot.algos.mapelites import STEP, archive, features, mapelites, move
from sarfoot.algos.nsga2 import nsga2
from sarfoot.plots import save

CLUE_M, FLOOR = 500.0, 0.1  # assumptions, no source


def plans(seed):
    """(archive, the NSGA-II front in the same grid, the climb plan) of one seed."""
    rng = lambda: np.random.default_rng(seed)
    front = archive((s, *features(p, s)) for s, *_ in nsga2(p, rng(), evals=a.evals))
    return mapelites(p, rng(), evals=a.evals), front, ALGOS["climb"](p, rng(), evals=a.evals)


def clue(i, grid, old):
    """disc / bound on the new prior: {(start, evaluations): value}."""
    rng = np.random.default_rng(1000 + i)
    H, W = p.shape
    r, c = divmod(int(rng.choice(H * W, p=p.prob / p.prob.sum())), W)
    y, x = np.mgrid[:H, :W]
    d2 = ((y - r) ** 2 + (x - c) ** 2) * p.terrain.cell ** 2
    prob = p.terrain.prob * (FLOOR + np.exp(-d2 / (2 * CLUE_M ** 2)))
    q = Problem(replace(p.terrain, prob=prob / prob.sum()), a.teams, a.hours)
    ub = q.bound()["disc"]
    moved = [move(p, q, e[0]) for e in grid.values()]
    f = [q.fitness(s) for s in moved]
    out = {}
    for n in a.replan:
        left = n - len(moved)
        best = moved[int(np.argmax(f))]
        out["archive", n] = local_search(q, best, np.random.default_rng(i), left, max(f))[1] / ub if left >= 0 else np.nan
        out["old climb plan", n] = local_search(q, move(p, q, old), np.random.default_rng(i), n - 1)[1] / ub
        out["greedy", n] = q.fitness(ALGOS["climb"](q, np.random.default_rng(i), evals=n)) / ub
    return out


def draw(grid, ub, path):
    n = np.array(list(grid)).max(0) + 1
    z = np.full(n, np.nan)
    for box, e in grid.items():
        z[box] = 100 * e[1] / ub
    fig, ax = plt.subplots(figsize=(7, 4.5))
    im = ax.imshow(z.T, origin="lower", aspect="auto", cmap="viridis", extent=(0, n[0] * STEP[0], 0, 100 * n[1] * STEP[1]))
    lo = np.array(list(grid)).min(0)
    ax.set_xlim(lo[0] * STEP[0], n[0] * STEP[0])
    ax.set_ylim(100 * lo[1] * STEP[1], 100 * n[1] * STEP[1])
    ax.set_xlabel("team-hours off the trails")
    ax.set_ylabel("share of the find in the first hour (%)")
    ax.set_title("The best plan of each box (MAP-Elites)")
    fig.colorbar(im, label="disc (% of the bound)")
    fig.tight_layout()
    save(fig, path, 130)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", help="SAREnv dataset folder; none: synthetic")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=5000)
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--clues", type=int, default=20)
    ap.add_argument("--replan", type=int, nargs="+", default=[300, 3000], help="evaluations after the clue")
    ap.add_argument("--jobs", type=int, default=max(1, os.cpu_count() // 2), help="processes; each clue builds its own Problem")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"))
    a = ap.parse_args()
    p = Problem(from_sarenv(a.dataset, "medium", victim="hiker") if a.dataset else synthetic(seed=0), a.teams, a.hours)
    ub = p.bound()["disc"]
    with ProcessPoolExecutor(a.jobs, mp_context=get_context("fork")) as ex:  # fork: the workers share p
        runs = list(ex.map(plans, range(a.seeds)))
        ms = lambda v: f"{np.mean(v):.1%} ± {np.std(v):.1%}" if np.isfinite(v).all() else \
            f"none in {np.isnan(v).sum()} of {len(v)} seeds"
        print("boxes filled: MAP-Elites", [len(g) for g, *_ in runs], " NSGA-II front", [len(f) for _, f, _ in runs])
        print("climb:", ms([p.fitness(s) / ub for *_, s in runs]))
        for cap in (3, 4, 5, 6, 8, 99):
            row = [[max((e[1] for e in g.values() if e[2] <= cap), default=np.nan) / ub for g in gs]
                   for gs in list(zip(*runs))[:2]]
            print(f"best disc, off-trail h <= {cap}: MAP-Elites {ms(row[0])}   NSGA-II {ms(row[1])}")
        i = range(a.clues)
        res = list(ex.map(clue, i, [runs[j % a.seeds][0] for j in i], [runs[j % a.seeds][2] for j in i]))
    for n in a.replan:
        v = {s: np.array([r[s, n] for r in res]) for s in ("archive", "old climb plan", "greedy")}
        print(f"after a clue, {n} evals: " + "   ".join(f"{s} {ms(x)}" for s, x in v.items()))
        for s in ("old climb plan", "greedy"):
            d = v["archive"] - v[s]
            print(f"    archive - {s}: {100 * d.mean():+.1f} points ± {100 * d.std(ddof=1) / len(d) ** .5:.1f} (s.e.), "
                  f"better in {(d > 0).sum()} of {len(d)}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    draw(runs[0][0], ub, out / "elites.pdf")
    print(f"wrote {out}/elites.pdf")
