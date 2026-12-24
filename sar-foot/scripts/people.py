"""The evolving population of lost persons (population.evolve; wiki Results: A population of lost persons).

    python scripts/people.py --datasets ../SAREnv/sarenv_dataset/{21,20,16,23}

Evolves on all areas but one and scores the people on that one (one area only: it evolves on that area, thus the gap is not held out), against
the agents with one parameter set (PARAMS), the founders (no evolution), and evolution without pull and without the hike before getting lost. Writes
OUT/people.pdf. The gap: the total variation distances to the usual prior's shares per distance, elevation and category (population.target,
0 is the best). tables: agents.loss, Koester's raw tables, on the exact cells. map: the total variation
distance to the usual prior, both smoothed. IPP: the share within 300 m. time: the hours moved once lost / Koester's, in the circle. The figure: figure().
"""
import argparse
import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # the processes are the parallel part
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mapengine.sar import COLORS
from matplotlib.colors import LightSource, ListedColormap, LogNorm, SymLogNorm
from matplotlib.patches import Patch

from sarfoot import agents, from_sarenv, population, prior
from sarfoot.cmap import SUNSET
from sarfoot.plots import save

MODELS = {"one set": None, "founders": None, "evolved": {}, "no pull": {"off": ("pull",)},
          "no before": {"off": ("before",)}}


def smooth(t, m):
    return agents.spread(t, np.arange(m.size), w=m.ravel())


def run(job):
    """(the gap per table, (tables, map, IPP, time), the POA on the area that was held out, the genes)."""
    name, i, seed = job
    rng, t = np.random.default_rng(seed), areas[i]
    if name == "one set":
        par = agents.PARAMS["hiker"]
    elif name == "founders":
        par = population.founders(a.n, rng)
    else:
        par = population.evolve(areas[:i] + areas[i + 1:] or areas, rng, n=a.n, gens=a.gens, **MODELS[name])[0]
    (pos,), cell, gone, hours = agents._run(t, "hiker", a.n, (None,), t.koester["climate"], 1000 + seed, par)
    c, d, goal = cell[pos[~gone]], t.distance_km(), population.target(t)
    m, exact = agents.spread(t, c), np.bincount(c, minlength=goal.size).reshape(goal.shape) / len(c)
    parts = [population.fitness([b])[1] for b in population._bins(t, "hiker", goal, cell[pos], gone)]
    more = (agents.loss(t, "hiker", exact, d), np.abs(m - smooth(t, goal)).sum() / 2, (d.ravel()[c] < 0.3).mean(),
            hours[~gone, 0].sum() / hours[~gone, 1].sum())
    return parts, more, m, par


def figure(res):
    """One row per area: the ground, the usual prior as it is (exact cells) and smoothed as the people, the POA of the evolved
    population (seed 0), and this POA minus the smoothed prior. The POA maps have one log scale, in % of the finds in the circle per km²."""
    norm, diff = LogNorm(0.3, 100), SymLogNorm(1, vmin=-100, vmax=100)
    fig, axs = plt.subplots(len(areas), 5, figsize=(16.5, 3.45 * len(areas) + 1.3), squeeze=False)
    fig.subplots_adjust(left=0.025, right=0.995, top=1 - 0.5 / fig.get_figheight(), bottom=1.25 / fig.get_figheight(), wspace=0.03, hspace=0.16)
    colors = [COLORS[c] for c in prior.CATEGORIES]
    heads = ["Ground (Koester's categories)", "Original prior, exact cells", "Prior, smoothed 90 m", "Evolved population",
             "Evolved minus the smoothed prior"]
    for i, (t, (parts, more, poa, _)) in enumerate(zip(areas, res)):
        d, km2 = t.distance_km(), t.cell ** 2 / 1e6
        inside, goal = d <= t.koester["radius_km"], population.target(t)
        soft = smooth(t, goal)
        near = f"{goal[d < 0.3].sum():.0%} within 300 m of the IPP"
        maps = [None, goal, soft, poa, poa - soft]
        notes = ["", near, near, f"gap {sum(parts):.2f}, {more[2]:.0%} within 300 m of the IPP", f"{more[1]:.0%} of the probability is elsewhere"]
        row, col = np.nonzero(inside)
        for j, (ax, m) in enumerate(zip(axs[i], maps)):
            if j == 0:
                shade = LightSource(315, 45).hillshade(t.elev, dx=t.cell, dy=-t.cell, vert_exag=2)
                ax.imshow(np.ma.masked_where(~inside, shade), cmap="gray", origin="lower", vmin=-0.5, vmax=1)
                ax.imshow(np.ma.masked_where(~inside, t.category), cmap=ListedColormap(colors), vmin=-0.5, vmax=len(colors) - 0.5,
                          origin="lower", interpolation="nearest", alpha=0.65)
            else:
                y = np.where(inside, 100 * m / km2, np.nan)
                y = y if j == 4 else np.where(np.isnan(y), y, np.maximum(y, norm.vmin))
                im = ax.imshow(y, cmap="PuOr_r" if j == 4 else SUNSET, norm=diff if j == 4 else norm, origin="lower", interpolation="nearest")
                last = {**(last if j > 1 else {}), j: im}
            ax.contour(d, levels=[1.1], colors="k", linewidths=0.7, linestyles="--")
            ax.plot(t.start[1], t.start[0], "*", ms=11, color="white", mec="k", mew=0.9)
            ax.set(xlim=(col.min() - 1, col.max() + 1), ylim=(row.min() - 1, row.max() + 1))
            ax.set_title((heads[j] + "\n" if i == 0 else "") + notes[j], fontsize=10)
            ax.set_xticks([]), ax.set_yticks([])
            ax.spines[:].set_visible(False)
        axs[i, 0].set_ylabel(f"Area {names[i]}", fontsize=12, fontweight="bold")
        x0, y0 = col.min(), row.min() + 1
        axs[i, 0].plot([x0, x0 + 1000 / t.cell], [y0, y0], "k", lw=2.5)
        axs[i, 0].text(x0, y0 + 3, "1 km", fontsize=8)
    y = 0.62 / fig.get_figheight()
    h = 0.14 / fig.get_figheight()
    fig.colorbar(last[1], cax=fig.add_axes([0.36, y, 0.28, h]), orientation="horizontal", extend="both", format="%g",
                 ticks=[0.3, 1, 3, 10, 30, 100]).set_label("% of the finds in the circle, per km² (the same scale in columns 2 to 4)")
    fig.colorbar(last[4], cax=fig.add_axes([0.83, y, 0.15, h]), orientation="horizontal", ticks=[-100, -10, 0, 10, 100],
                 format="%g").set_label("too few     % per km²     too many")
    seen = np.unique(np.concatenate([t.category[t.distance_km() <= t.koester["radius_km"]] for t in areas]))
    fig.legend(handles=[Patch(color=colors[k], label=prior.CATEGORIES[k]) for k in seen], loc="lower left", bbox_to_anchor=(0.02, 0),
               ncol=4, fontsize=9, frameon=False)
    fig.text(0.665, y, "star: the IPP\ndashed: Koester's 25 % distance (1.1 km)", fontsize=9, va="center")
    return fig


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", nargs="+", required=True, help="SAREnv dataset folders (2 or more for a held-out score)")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--n", type=int, default=3000, help="people")
    ap.add_argument("--gens", type=int, default=30, help="generations")
    ap.add_argument("--no-ablation", action="store_true", help="only the evolved population: the figure")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="processes")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"))
    a = ap.parse_args()
    areas = [from_sarenv(d, "medium", victim="hiker") for d in a.datasets]
    names = [Path(d).name for d in a.datasets]
    models = ["evolved"] if a.no_ablation else MODELS
    jobs = [(m, i, s) for m in models for i in range(len(areas)) for s in range(a.seeds)]
    with ProcessPoolExecutor(a.jobs, mp_context=get_context("fork")) as ex:
        out = dict(zip(jobs, ex.map(run, jobs)))
    print(f"{'gap, held out' if len(areas) > 1 else 'gap, NOT held out':20}" + "".join(f"{n:>16}" for n in names) + f"{'mean':>8}   distance, elevation, category   tables    map    IPP   time")
    for m in models:
        L = np.array([[out[m, i, s][0] for s in range(a.seeds)] for i in range(len(areas))])  # area, seed, table
        tot = L.sum(2)
        print(f"{m:20}" + "".join(f"{x.mean():9.3f} ± {x.std():.3f}" for x in tot) + f"{tot.mean():8.3f}   "
              + ", ".join(f"{x:.2f}" for x in L.mean((0, 1))) + "         "
              + "".join(f"{x:7.2f}" for x in np.mean([out[m, i, s][1] for i in range(len(areas)) for s in range(a.seeds)], 0)))
    print("the prior within 300 m of the IPP:", ", ".join(f"{population.target(t)[t.distance_km() < 0.3].sum():.0%}" for t in areas))
    print("genes, mean ± sd (seed 0, the first area):")
    for m in [m for m in ("founders", "evolved") if m in models]:
        g = out[m, 0, 0][3]
        print(f"  {m:9}", ", ".join(f"{k} {x:.2f} ± {y:.2f}" for k, x, y in zip(agents.GENES, g.mean(0), g.std(0))))

    fig = figure([out["evolved", i, 0] for i in range(len(areas))])
    Path(a.out).mkdir(parents=True, exist_ok=True)
    save(fig, Path(a.out) / "people.pdf", 130)
    print(f"wrote {a.out}/people.pdf")
