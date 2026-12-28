"""The final experiments of the course report (wiki Results: Final experiments). scripts/report.py makes the PDF from them.

    python scripts/final.py                       # 17 areas, 10 seeds, 5000 evaluations
    python scripts/final.py --seeds 2 --evals 300 # a fast trial

Areas: 4 on which the methods were chosen (SAREnv 21, 20, 16, 23) and 13 that were not used for it: Chegul, Povo, the first
4 random points in Trentino-Alto Adige with a trail within 300 m, and SAREnv 17 (French Alps), 25 (Carpathians),
27 (Scotland), 46 (Sierra Nevada), 47 (Sierra de Cazorla), 51 (Sardinia) and 56 (Aspromonte); 46, 47, 51 and 56 have Koester's
distances for a dry climate. All: hiker, 'medium' circle, 20 m cells, 4 teams, 4 hours.
Parts: "pos" the planners, with the chance to find the person as fitness; "late" the same with SAREnv's discount; "two" the
find against the hours off the trails; "trails" the best planner with no route off the trails; "check" the
simulator against a sum by geometry, and the planners against an optimum by enumeration.
"climb fill" is the climber with the greedy fill that the children of the GA and CC get: the fair baseline for them.
Writes OUT/runs.csv, OUT/curves.csv, OUT/checks.csv and OUT/fronts.json.
"""
import argparse
import csv
import itertools
import json
import logging
import multiprocessing as mp
import time
import warnings
from functools import partial
from pathlib import Path

import numpy as np
from scipy import ndimage

from sarfoot import ALGOS, Problem, from_point, from_sarenv
from sarfoot.algos import greedy, vary
from sarfoot.algos.nsga2 import flip, nsga2, off_trail_h, starts
from sarfoot.terrain import DATASETS

ROOT = Path(__file__).resolve().parents[1]
TUNED = ("21", "20", "16", "23")
UNSEEN = ("chegul", "povo", "17", "25", "27", "46", "47", "51", "56")
WEIGHTS = (0, .003, .006, .01, .015, .02, .03, .05, .1, .3)  # share of the bound that one team-hour off the trails costs
NSGA = {"nsga2": {}, "nsga2 first": {"levels": False}}  # the last: the GA's operators only
PLAN = {**ALGOS, "climb fill": partial(ALGOS["climb"], fill=True)}
P = {}  # area: Problem; shared with the workers (fork)


def points(n=4):
    """The first n random points of a box inside Trentino-Alto Adige with a trail within 300 m."""
    out = {}
    for lon, lat in np.random.default_rng(0).uniform((10.9, 46.1), (11.7, 46.7), (12, 2)).round(4):
        t = from_point(lon, lat, "medium")
        if ndimage.distance_transform_edt(~((t.trail > 0) & t.passable))[t.start] * t.cell <= 300:
            out[f"R{len(out) + 1}"] = t
        if len(out) == n:
            return out


def front(plans):
    """The non-dominated plans of [(value, hours, plan, level)], by hours."""
    out = []
    for x in sorted(plans, key=lambda x: (x[1], -x[0])):
        if not out or x[0] > out[-1][0]:
            out.append(x)
    return out


def weighted(p, rng, evals, ub):
    """The baseline of NSGA-II: hill climbing on find - w x exposure, one run per weight, from the best of the plans that NSGA-II
    starts from, with NSGA-II's operators (flip, one move, fill). Returns every plan that it scored, and the start plans."""
    def val(s, level):
        q = p.at_level(level)
        return q.fitness(s) / ub, off_trail_h(q, q.expand(s)), s, level
    start = [val(*x) for x in starts(p)]
    out = list(start)
    for w in WEIGHTS:
        def worth(x):
            return x[0] - w * x[1]
        best = max(start, key=worth)
        for _ in range(evals // len(WEIGHTS)):
            level = flip(p, rng, best[3])
            out.append(val(vary(p.at_level(level), rng, best[2], int(rng.integers(p.teams))), level))
            best = max(best, out[-1], key=worth)
    return out, start


def by_geometry(p, plan):
    """The pos of a plan from the simulator, and from the distances between the routes and every cell (no Problem.sightings or gain)."""
    (H, W), a = p.shape, p.terrain.cell
    routes = p.expand(plan)
    r0, c0 = np.divmod(np.arange(H * W), W)
    miss = np.ones(H * W)
    for cells, _ in routes:
        near, chance = np.zeros(H * W, bool), np.zeros(H * W)
        last = -1
        for g in p.node_cell[cells[p.node_level[cells] >= 0]]:
            reach = np.minimum(p.R[g], p.R)
            see = ~near & (np.hypot(r0 - g // W, c0 - g % W) * a <= reach)
            near |= see
            chance[see] = (p.pod * np.minimum(1, 2 * reach / a))[see]
            if p.inspect[g] and g == last:  # it stays there: a check
                miss[g] = 0
            last = g
        miss *= 1 - chance
    return p.score(routes)["pos"], (p.prob * (1 - miss)).sum()


def optimum(terrain, seed):
    """7 hubs, 2 teams, 2 hours: each planner's fitness as a share of the best of all plans."""
    p = Problem(terrain, 2, 2.0, hubs=7, nodes="hubs")
    ids = range(p.n_ends, len(p.hubs))
    plans = {tuple(map(tuple, p.feasible([q[:i], q[i:]]))) for q in itertools.permutations(ids) for i in range(len(ids) // 2 + 1)}
    best = max(p.fitness(s) for s in plans)
    return len(plans), {a: p.fitness(PLAN[a](p, np.random.default_rng(seed), evals=1000)) / best for a in ("greedy", "climb", "climb fill", "ga", "cc", "aco")}


def orders(p, plan, routes):
    """What a coordinator checks: the share of the primary zones that a team sees (the best cells that hold half of the probability; CNSAS 2010,
    p. 16: the first cycle covers them all), the tasks of the teams, and the share of these tasks that are trail walks."""
    best = np.argsort(-p.prob, kind="stable")
    best = best[:np.searchsorted(np.cumsum(p.prob[best]), p.prob.sum() / 2) + 1]
    seen = np.zeros(p.prob.size, bool)
    seen[p.sightings(routes)[0]] = True
    n = [len(q) for q in p.feasible(plan)]
    return {"primary": p.prob[best][seen[best]].sum() / p.prob[best].sum(), "tasks_min": min(n), "tasks_max": max(n),
            "trail_tasks": sum(p.kind[j] == "L" for q in plan for j in q) / max(sum(n), 1)}


def run(job):
    part, area, algo, seed, evals = job
    p, rng, t0 = P[area].at_level(int(part == "trails")), np.random.default_rng(seed), time.time()  # a copy; level 1: no route leaves the trails
    if part == "check":
        return job, by_geometry(p, ALGOS["cc"](p, rng, evals=500)), optimum(p.terrain, seed)
    p.lam = 0.05 ** (3600 / p.budget) if part == "late" else 1.0
    b = p.bound()
    ub, one = b["disc"], p.fitness
    if part == "two":
        if algo == "climb weighted":
            plans, start = weighted(p, rng, evals, ub)
            res = {algo: front(plans), "greedy levels": front(start)}
        else:
            res = {algo: front([(f / ub, h, s, level) for s, f, h, level in nsga2(p, rng, evals=evals, **NSGA[algo])])}
        return job, res, time.time() - t0
    best = []  # the best fitness after each evaluation

    def fitness(s):
        f = one(s)
        best.append(max(f, best[-1]) if best else f)
        return f
    p.fitness = fitness
    s = PLAN[algo](p, rng, evals=evals)
    dt, routes = time.time() - t0, p.expand(s)
    m = p.score(routes)
    curve = [best[min(len(best), k) - 1] / ub for k in np.linspace(evals / 50, evals, 50).astype(int)] if best else []
    return job, {"value": m["disc"] / ub, "pos": m["pos"] / p.prob.sum(), "pos_bound": m["pos"] / b["pos"], "off_h": off_trail_h(p, routes),
                 "calls": len(best), "s": dt, **orders(p, p.feasible(s), routes)}, curve, s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--evals", type=int, default=5000)
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--parts", default="pos,late,two,trails,check")
    ap.add_argument("--areas", help="only these, e.g. 21,Povo")
    ap.add_argument("--out", default=str(ROOT / "out" / "final"))
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    out, t0 = Path(a.out), time.time()
    out.mkdir(parents=True, exist_ok=True)

    sets = {d.capitalize(): d for d in (*TUNED, *UNSEEN)}
    want = a.areas.split(",") if a.areas else None
    terrain = {k: from_sarenv(DATASETS / d, "medium", victim="hiker")
               for k, d in sets.items() if not want or k in want}
    if not want or any(x.startswith("R") for x in want):
        terrain |= {k: t for k, t in points().items() if not want or k in want}
    P.update({k: Problem(t, 4, 4.0) for k, t in terrain.items()})
    info = {k: {"tuned": k in TUNED, "cell": p.terrain.cell, "cells": p.prob.size, "tasks": len(np.unique(p.task)) - p.n_ends, "bound": p.bound()["pos"] / p.prob.sum(), "row": p.terrain.row,
                "ipp": p.terrain.koester["ipp_xy"], "crs": p.terrain.crs, "greedy_h": off_trail_h(p, p.expand(greedy(p)))} for k, p in P.items()}
    print(f"{len(P)} areas in {time.time() - t0:.0f} s:", {k: (v["tasks"], round(v["bound"], 3), round(v["greedy_h"], 1)) for k, v in info.items()}, flush=True)

    jobs = []
    for part in a.parts.split(","):
        algos = {"two": [*NSGA, "climb weighted"], "check": ["check"], "trails": ["cc"]}.get(part, ["random", "climb", "climb fill", "ga", "cc", "aco"])
        jobs += [(part, k, algo, s, a.evals) for s in range(1 if part == "check" else a.seeds) for k in P for algo in algos]
        jobs += [(part, k, "greedy", 0, a.evals) for k in P if part in ("pos", "late")]
    runs, curves, checks, fronts, plans = [], [], [], [], []
    with mp.get_context("fork").Pool(a.jobs, maxtasksperchild=20) as pool:
        for i, (job, *r) in enumerate(pool.imap_unordered(run, jobs, chunksize=1), 1):
            part, area, algo, seed, evals = job
            if part == "check":
                checks.append({"area": area, "model": r[0][0], "geometry": r[0][1], "plans": r[1][0], **r[1][1]})
            elif part == "two":
                fronts += [{"area": area, "algo": n, "seed": seed, "s": r[1], "front": [(f, h, s, level.astype(int).tolist()) for f, h, s, level in x]} for n, x in r[0].items()]
            else:
                runs.append({"part": part, "area": area, "algo": algo, "seed": seed, "evals": evals, **r[0]})
                curves.append([part, area, algo, seed, *r[1]])
                if part == "pos" and seed == 0:
                    plans.append({"area": area, "algo": algo, "plan": r[2]})
            if i % 100 == 0 or i == len(jobs):
                print(f"{i} of {len(jobs)} runs, {time.time() - t0:.0f} s", flush=True)
    for name, rows in (("runs", runs), ("checks", checks)):
        if rows:
            with open(out / f"{name}.csv", "w", newline="") as f:
                w = csv.DictWriter(f, rows[0])
                w.writeheader()
                w.writerows(sorted(rows, key=lambda x: (*(str(v) for v in list(x.values())[:3]), x.get("seed", 0))))
    if curves:
        with open(out / "curves.csv", "w", newline="") as f:
            csv.writer(f).writerows(sorted(curves, key=lambda x: x[:4]))
    if fronts or plans:
        (out / "fronts.json").write_text(json.dumps({"areas": info, "fronts": fronts, "plans": plans}, default=lambda x: x.item()))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
