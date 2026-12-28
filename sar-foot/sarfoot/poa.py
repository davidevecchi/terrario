"""The Koester prior (sarfoot.prior) on a terrain, and a comparison with a baseline.

Baseline: SAREnv's heatmap (--dataset), or the same Koester prior on the straight distance (--point).

python -m sarfoot.poa                            # the default dataset: Chegul (make_dataset.py chegul 11.1861 46.0501)
python -m sarfoot.poa --dataset ../SAREnv/sarenv_dataset/povo
python -m sarfoot.poa --point 11.150,46.065 --victim gatherer
"""
import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import ALGOS, Problem, prior
from .cli import common, load
from .plots import plot


def wquantile(x, w, qs):
    o = np.argsort(x.ravel())
    cum = np.cumsum(w.ravel()[o])
    return np.interp(qs, cum / cum[-1], x.ravel()[o])


def report(terrain, base, mod, victim="hiker", parts=None):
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
    print(f"distance quantiles (km) 25/50/75/95: Koester in the circle {np.round(prior.ppf(qs * held, *env), 2)}"
          f"  straight: baseline {np.round(wquantile(d, ma, qs), 2)}  model {np.round(wquantile(d, mb, qs), 2)}"
          + (f"  equal-area: model {np.round(wquantile(parts['r'][parts['inside']], parts['p'][parts['inside']], qs), 2)}"
             if parts else ""))
    elev = [prior.VICTIMS[v]["elev"] for v, _ in prior.mix(victim)]
    print("elevation change up/down/same: Koester " + ("no table" if None in elev else "/".join(
        f"{x:.0f}%" for x in np.average(elev, 0, [w for _, w in prior.mix(victim)]))) + "".join(
        f"  {name} " + "/".join(f"{x:.0%}" for x in prior.elevation_split(terrain, m)) for name, m in (("baseline", ma), ("model", mb))))


def main():
    ap = argparse.ArgumentParser(parents=[common()])
    ap.add_argument("--elapsed", type=float, metavar="H", help="hours since the person was last seen: draws how far a walker can be (for the containment, p. 78)")
    ap.add_argument("--relief", action=argparse.BooleanOptionalAction, default=True,
                    help="times Jacobs' relief factor: low and high points (elevation rank in 2 km), mixed by the status (hiker x2.25, x1.71; default on)")
    ap.add_argument("--eps", type=float, default=prior.EPS, help="share spread evenly over the reachable cells")
    a = ap.parse_args()
    terrain = load(a, None, 1)
    # the baseline: SAREnv's heatmap, or the same prior on the straight distance
    base = prior.model(terrain, a.victim, False, a.eps, a.relief)[0] if a.point else terrain.prob
    model, parts = prior.model(terrain, a.victim, True, a.eps, a.relief)  # its parts: the factor panels in both modes
    report(terrain, base, model, a.victim, parts)
    if a.elapsed:
        far = parts["t"] > a.elapsed * 3600
        print(f"a walker can be at most at the {a.elapsed:g} h isochrone; {parts['p'][far].sum():.0%} of the prior is past it"
              " (not removed: for the containment, p. 78)")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    search = Problem(replace(terrain, prob=model), a.teams, a.hours, profile=a.rescuer)
    plan = ALGOS["cc"](search, np.random.default_rng(a.seed), evals=a.evals)  # the default planner (wiki Planners)
    plot(terrain, base, model, parts, out / "poa.pdf", a.victim, sarenv=not a.point, relief=a.relief,
         elapsed=a.elapsed, search=search, plan=plan, plan_name="CC")
    print(f"wrote {out}/poa.pdf")


if __name__ == "__main__":
    main()
