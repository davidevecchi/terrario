"""The Koester prior (sarfoot.prior) on a terrain, and a comparison with a baseline.

Baseline: SAREnv's heatmap (--dataset), or the same Koester prior on the straight distance (--point).

python -m sarfoot.poa --cell 10                  # the default dataset: Chegul (make_dataset.py chegul 11.1861 46.0501)
python -m sarfoot.poa --dataset ../SAREnv/sarenv_dataset/povo --cell 10
python -m sarfoot.poa --point 11.150,46.065 --cell 10 --victim gatherer
"""
import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import ALGOS, Problem, from_point, from_sarenv, prior
from .plots import plot, plot_easiest
from .terrain import SIZES

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "SAREnv" / "sarenv_dataset" / "chegul"  # Chegul peak, 11.1861 46.0501


def wquantile(x, w, qs):
    o = np.argsort(x.ravel())
    cum = np.cumsum(w.ravel()[o])
    return np.interp(qs, cum / cum[-1], x.ravel()[o])


def report(terrain, base, mod, victim="hiker", parts=None, hub_pod=prior.HUB_POD):
    """The mass per category (Koester, baseline, model), the distances, and how far the two maps are apart."""
    ma, mb = base / base.sum(), mod / mod.sum()
    sh = prior.shares(victim)
    ca, cb = prior.category_mass(terrain, ma), prior.category_mass(terrain, mb)
    area = np.bincount(terrain.category.ravel(), minlength=len(prior.CATEGORIES)) / ma.size
    print(f"{'category':10} {'Koester':>8} {'baseline':>9} {'model':>7} {'area':>6}")
    for i, name in enumerate(prior.CATEGORIES):
        print(f"{name:10} {sh[i]:8.1%} {ca[i]:9.1%} {cb[i]:7.1%} {area[i]:6.1%}")
    both = (ma > 0) & (mb > 0)
    k = terrain.koester
    env = (victim, k["env"], k["climate"])
    d = terrain.distance_km()
    qs = np.array([0.25, 0.5, 0.75, 0.95])
    held = prior.cdf(k["radius_km"], *env)
    print(f"total variation {0.5 * np.abs(ma - mb).sum():.3f}   KL(model||baseline) {(mb[both] * np.log(mb[both] / ma[both])).sum():.3f}"
          f"   model mass where the baseline has none {mb[ma == 0].sum():.1%}")
    print(f"the circle ({k['radius_km']:g} km) holds {held:.0%} of Koester's finds: the rest of the world (ROW) is {1 - held:.0%}"
          " (pp. 77, 313); every share below is of the circle")
    if hub_pod and parts:
        print(f"hub (soft, R {min(prior.quantiles(*env)[0], prior.HUB_KM):g} km) searched with POD {hub_pod:g} at the IPP:"
              f" the prior is after it (p. 318), and the ROW is {parts['row']:.0%}")
    print(f"distance quantiles (km) 25/50/75/95: Koester in the circle {np.round(prior.ppf(qs * held, *env), 2)}"
          f"  straight: baseline {np.round(wquantile(d, ma, qs), 2)}  model {np.round(wquantile(d, mb, qs), 2)}"
          + (f"  equal-area: model {np.round(wquantile(parts['r'][parts['inside']], parts['p'][parts['inside']], qs), 2)}"
             if parts else ""))
    elev = [prior.VICTIMS[v]["elev"] for v, _ in prior.mix(victim)]
    print("elevation change up/down/same: Koester " + ("no table" if None in elev else "/".join(
        f"{x:.0f}%" for x in np.average(elev, 0, [w for _, w in prior.mix(victim)]))) + "".join(
        f"  {name} " + "/".join(f"{x:.0%}" for x in prior.elevation_split(terrain, m)) for name, m in (("baseline", ma), ("model", mb))))


def cross(terrain, a, b, rescuer, teams, hours, evals, seed):
    """Plan on each prior, score each plan on both: the share of the prior found, time-discounted (disc)."""
    pa, pb = (Problem(replace(terrain, prob=x / x.sum()), teams, hours, profile=rescuer, nodes="hubs") for x in (a, b))  # hubs: half the memory at 10 m
    print(f"{'planner':8} {'plan on baseline':>30}   {'plan on model':>30}\n{'':8} {'scored baseline':>15} {'scored model':>15}   {'scored baseline':>15} {'scored model':>15}")
    for name, algo in ALGOS.items():
        row = []
        for p in (pa, pb):
            routes = p.expand(algo(p, rng=np.random.default_rng(seed), evals=evals))
            row += [q.score(routes)["disc"] for q in (pa, pb)]
        print(f"{name:8} {row[0]:15.2%} {row[1]:15.2%}   {row[2]:15.2%} {row[3]:15.2%}")


def main():
    ap = argparse.ArgumentParser()
    where = ap.add_mutually_exclusive_group()  # neither: the Chegul dataset
    where.add_argument("--dataset", help=f"a SAREnv dataset: its heatmap is the baseline (default: {DEFAULT_DATASET})")
    where.add_argument("--point", help="lon,lat of the IPP: no dataset; the baseline is the model without the walk")
    ap.add_argument("--size", default="medium", choices=SIZES)
    ap.add_argument("--env", default="mountainous", choices=["mountainous", "flat"], help="with --point")
    ap.add_argument("--climate", default="temperate", choices=["temperate", "dry"], help="with --point")
    ap.add_argument("--cell", type=float, default=10.0)
    ap.add_argument("--victim", default="hiker", type=prior.victim_arg, help="Koester's category, or a blend: hunter:0.5,despondent:0.5")
    ap.add_argument("--elapsed", type=float, metavar="H", help="hours since the person was last seen: draws how far a walker can be (for the containment, p. 78)")
    ap.add_argument("--relief", action=argparse.BooleanOptionalAction, default=True,
                    help="times Jacobs' relief factor: low and high points (elevation rank in 2 km), mixed by the status (hiker x2.25, x1.71; default on)")
    ap.add_argument("--eps", type=float, default=prior.EPS, help="share spread evenly over the reachable cells")
    ap.add_argument("--hub-pod", type=float, default=prior.HUB_POD,
                    help="POD at the IPP of the reflex hub search before the planners (0: none, the prior before any search)")
    ap.add_argument("--model", default="raked", choices=["agents", "raked"],
                    help="the walking-distance prior (right of the baseline): Monte Carlo agents (route, random, direction) or the raked fit")
    ap.add_argument("--pace", type=float, help="agents: share of the walking speed (default: fitted to Koester's median distance)")
    ap.add_argument("--cross", action="store_true", help="also plan on each prior and score each plan on both (slow)")
    ap.add_argument("--rescuer", default="hiker", choices=["hiker", "climber"])
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"), help="output folder (default: sar-foot/out)")
    a = ap.parse_args()
    if not (a.dataset or a.point):
        a.dataset = str(DEFAULT_DATASET)
    if a.dataset:
        terrain = from_sarenv(a.dataset, a.size, cell=a.cell)
        base = terrain.prob  # SAREnv's heatmap
    else:
        lon, lat = map(float, a.point.split(","))
        terrain = from_point(lon, lat, a.size, a.cell, a.env, a.climate, victim=a.victim)
        base = prior.composite(prior.model(terrain, a.victim, False, a.eps, a.hub_pod, a.relief)[0])  # the straight distance
    maps, parts = prior.model(terrain, a.victim, True, a.eps, a.hub_pod, a.relief)  # its parts: the factor panels in both modes
    if a.model == "agents":  # the agents' map in the product panel only, not in the baseline
        from . import agents
        none = np.full(terrain.prob.shape, np.nan)
        maps = {-1: none, 0: agents.simulate(terrain, a.victim, 60000, a.pace, [None], seed=a.seed)[0], 1: none}
    report(terrain, base, prior.composite(maps), a.victim, parts if a.model == "raked" else None, a.hub_pod)
    if a.elapsed:
        far = parts["t"] > a.elapsed * 3600
        print(f"a walker can be at most at the {a.elapsed:g} h isochrone; {parts['p'][far].sum():.0%} of the prior is past it"
              " (not removed: for the containment, p. 78)")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    model = prior.composite(maps)
    search = Problem(replace(terrain, prob=model / model.sum()), a.teams, a.hours, profile=a.rescuer)
    plan = ALGOS["climb"](search, np.random.default_rng(a.seed), evals=a.evals)  # the default planner (wiki Planners)
    plot(terrain, base, maps, parts, out / "poa.pdf", a.victim, sarenv=bool(a.dataset), relief=a.relief,
         elapsed=a.elapsed, agents=a.model == "agents", search=search, plan=plan, plan_name="hill climbing")
    plot_easiest(terrain, out / "easiest.pdf", a.victim)
    print(f"wrote {out}/poa.pdf, easiest.pdf")
    if a.cross:
        cross(terrain, base, np.nan_to_num(maps[0]), a.rescuer, a.teams, a.hours, a.evals, a.seed)


if __name__ == "__main__":
    main()
