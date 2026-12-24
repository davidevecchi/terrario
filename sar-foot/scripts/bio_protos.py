"""The NSGA-II and GP prototypes on search tasks (wiki Results: Bio-inspired prototypes).

    python scripts/bio_protos.py                                   # synthetic: train on seed 0, test on seed 1
    python scripts/bio_protos.py --train ../SAREnv/sarenv_dataset/21 --test ../SAREnv/sarenv_dataset/20 --evals 3000

NSGA-II: the front of disc against the team-hours off the trails on the training area, with the single-objective
planners as points; writes OUT/pareto.pdf. GP: the evolved dispatch rule, and its fitness / greedy's on both areas.
"""
import argparse
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sarfoot import ALGOS, Problem, from_sarenv, synthetic
from sarfoot.algos.gp import GREEDY, gp, plan, text
from sarfoot.algos.nsga2 import nsga2, off_trail_h
from sarfoot.plots import save

ap = argparse.ArgumentParser()
ap.add_argument("--train", help="SAREnv dataset folder; none: synthetic seed 0")
ap.add_argument("--test", help="SAREnv dataset folder; none: synthetic seed 1")
ap.add_argument("--teams", type=int, default=4)
ap.add_argument("--hours", type=float, default=4.0)
ap.add_argument("--evals", type=int, default=1500)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"))
a = ap.parse_args()

area = {k: (from_sarenv(d, "medium", victim="hiker") if d else synthetic(seed=s)) for k, d, s in (("train", a.train, 0), ("test", a.test, 1))}
p, q = (Problem(area[k], a.teams, a.hours) for k in ("train", "test"))
ub = p.bound()["disc"]

front = nsga2(p, np.random.default_rng(a.seed), evals=a.evals)
pts = {n: ALGOS[n](p, np.random.default_rng(a.seed), evals=a.evals) for n in ("greedy", "ga", "cc", "climb")}
print("NSGA-II front (disc / bound, off-trail team-h):", ", ".join(f"{d / ub:.1%} {h:.1f}" for _, d, h in front))
fig, ax = plt.subplots(figsize=(5, 4))
ax.plot([h for *_, h in front], [d / ub for _, d, _ in front], "o-", ms=3, label="NSGA-II front")
for n, s in pts.items():
    h, d = off_trail_h(p, p.expand(s)), p.fitness(s) / ub
    print(f"{n}: {d:.1%} {h:.1f}")
    ax.plot(h, d, "s", label=n)
ax.set_xlabel("team-hours off the trails")
ax.set_ylabel("disc / bound")
ax.legend(fontsize=8)
fig.tight_layout()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
save(fig, out / "pareto.pdf", 130)

tree, f = gp([p], np.random.default_rng(a.seed), evals=a.evals // 2)
print(f"GP rule: {text(tree)}; fitness / greedy: train x{f:.3f}, "
      f"test x{q.fitness(plan(q, tree)) / q.fitness(plan(q, GREEDY)):.3f}")
print(f"wrote {out}/pareto.pdf")
