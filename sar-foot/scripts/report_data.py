"""The statistics and the figures of the course report, from the files of scripts/final.py (scripts/report.py makes the PDF)."""
import csv
import json
from collections import defaultdict

import matplotlib
import numpy as np
from scipy.stats import friedmanchisquare, mannwhitneyu, rankdata, wilcoxon

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import LightSource, LinearSegmentedColormap, PowerNorm
from matplotlib.patheffects import withStroke

from sarfoot.plots import save

ALGO = {"greedy": "Greedy", "climb": "HC", "climb fill": "HC + fill", "ga": "GA", "cc": "CC", "aco": "ACO"}
COLOUR = {"climb": "#257de0", "climb fill": "#257de0", "ga": "#f47230", "cc": "#00b894", "aco": "#f2a600",  # fixed per method
          "nsga2": "#f47230", "climb weighted": "#257de0", "careful greedy": "#8a8a8a"}
INK, SOFT = "#191919", "#666666"
AREAS = {"21": "21 Val Gardena", "20": "20 Austria", "16": "16 Switzerland", "23": "23 Switzerland", "Chegul": "Chegul", "Povo": "Povo",
         "R1": "R1", "R2": "R2", "R3": "R3", "R4": "R4"}
plt.rcParams.update({"font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 8, "axes.edgecolor": SOFT, "axes.linewidth": .6,
                     "text.color": INK, "axes.labelcolor": INK, "xtick.color": SOFT, "ytick.color": SOFT, "axes.spines.top": False,
                     "axes.spines.right": False, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": .5})


def holm(p):
    """Holm's correction of a dict of p values."""
    out, top = {}, 0
    for i, (k, v) in enumerate(sorted(p.items(), key=lambda x: x[1])):
        out[k] = top = max(top, min(1, v * (len(p) - i)))
    return out


def compare(x, areas, algos, ref):
    """x[area, algo]: the values over the seeds. Each algo against ref: per area (Mann-Whitney), and over the areas' means
    (Wilcoxon), each family with Holm's correction. Also the mean rank (1: the best) and Friedman's p over [ref, *algos]."""
    m = {a: np.array([np.mean(x[k, a]) for k in areas]) for a in (ref, *algos)}
    per = holm({(k, a): mannwhitneyu(x[k, a], x[k, ref]).pvalue for k in areas for a in algos})
    over = holm({a: wilcoxon(m[a], m[ref]).pvalue for a in algos}) if len(areas) > 4 else {}
    every = [ref, *algos]
    rank = dict(zip(every, rankdata([-m[a] for a in every], axis=0).mean(1)))
    return {"mean": m, "per": per, "over": over, "rank": rank, "friedman": friedmanchisquare(*m.values()).pvalue if len(every) > 2 and len(areas) > 2 else np.nan}


def hypervolume(front, ref):
    """The area under the front (the best POS with at most h hours off the trails) over h = 0..ref, divided by ref."""
    best = area = last = 0.0
    for f, h, *_ in sorted(front, key=lambda x: x[1]):
        if h >= ref:
            break
        area += best * (h - last)
        best, last = max(best, f), h
    return (area + best * (ref - last)) / ref


def at_most(front, h):
    return max((f for f, x, *_ in front if x <= h), default=0.0)


def load(d):
    """The files of final.py: (x[part, area, algo][field] values over the seeds, curves, checks, json with hv added)."""
    x, curves = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    for r in csv.DictReader(open(d / "runs.csv")):
        for f in ("evals", "value", "pos", "pos_bound", *["pos_day"] * ("pos_day" in r), "off_h", "calls", "s", "primary", "tasks_min", "tasks_max", "trail_tasks"):
            x[r["part"], r["area"], r["algo"]][f].append(float(r[f]))
    for part, area, algo, _, *v in csv.reader(open(d / "curves.csv")):
        if v:
            curves[part, area, algo].append([float(q) for q in v])
    checks = [{k: v if k == "area" else float(v) for k, v in r.items()} for r in csv.DictReader(open(d / "checks.csv"))]
    j = json.loads((d / "fronts.json").read_text())
    # ponytail: the files of Dec 25 have a part "night" (on the trails only) and no cell size; remove these 5 lines after the new run
    for part, area, algo in [k for k in x if k[0] == "night"]:
        x["trails", area, algo] = {**x[part, area, algo], "pos": x[part, area, algo]["pos_day"]}
    for v in j["areas"].values():
        v.setdefault("cell", 30.0), v.setdefault("cells", 42849)
    j["hv"] = defaultdict(list)
    for f in j["fronts"]:
        j["hv"][f["area"], f["algo"]].append(hypervolume(f["front"], j["areas"][f["area"]]["greedy_h"]))
    return x, curves, checks, j


def ends(ax, labels, gap):
    """Names at the right ends of lines, at least gap apart: labels = [(x, y, text, colour)]."""
    last = -np.inf
    for x, y, text, c in sorted(labels, key=lambda q: q[1]):
        last = max(y, last + gap)
        ax.annotate(text, (x, y), (x * 1.02, last), va="center", fontsize=8, color=INK, annotation_clip=False)
        ax.plot([x], [y], "o", ms=3.5, color=c, clip_on=False, zorder=5)


def fig_curves(curves, areas, evals, path):
    fig, ax = plt.subplots(figsize=(3.45, 2.05))
    t, labels = np.linspace(evals / 50, evals, 50), []
    for a in ("climb", "climb fill", "ga", "cc", "aco"):
        y = 100 * np.mean([np.mean(curves["pos", k, a], 0) for k in areas], 0)
        ax.plot(t, y, lw=1.6, color=COLOUR[a], ls=(0, (3, 1.5)) if a == "climb" else "-")  # dashed: without the fill
        labels.append((t[-1], y[-1], ALGO[a], COLOUR[a]))
    lo, hi = ax.get_ylim()
    ends(ax, labels, (hi - lo) * .085)
    ax.set_xlim(0, evals)
    ax.set_xlabel("Fitness evaluations")
    ax.set_ylabel("POS (% of the bound)")
    fig.tight_layout(pad=.3)
    fig.subplots_adjust(right=.81)
    save(fig, path)


def fig_fronts(j, area, areas, trails, cc, plan, path):
    """Left: the fronts of one area. Right: the NSGA-II front of each area as a share of CC, and their mean.
    trails[k]: the POS of the plan made only on the trails (0 h). cc[k]: (hours off the trails, POS) of CC.
    plan: (hours, POS) of the NSGA-II plan of the map figure."""
    ORANGE, BLUE, GREEN = COLOUR["nsga2"], COLOUR["climb weighted"], COLOUR["cc"]
    surf = lambda k, a, h: 100 * np.array([[at_most(f["front"], q) for q in h] for f in j["fronts"] if (f["area"], f["algo"]) == (k, a)])
    fig, (ax, al) = plt.subplots(1, 2, figsize=(3.45, 2.1))
    mark = {"ms": 4.5, "mec": INK, "mew": .8, "ls": "", "zorder": 7, "clip_on": False}
    h = np.linspace(0, cc[area][0] * 1.06, 500)
    y, low = surf(area, "nsga2", h), 100 * trails[area]
    ax.axhspan(0, low, color="black", alpha=.05, lw=0)
    ax.fill_between(h, y.min(0), y.max(0), color=ORANGE, alpha=.22, lw=0, step="post")
    ax.step(h, np.median(surf(area, "climb weighted", h), 0), color=BLUE, lw=1.1, where="post")
    ax.step(h, np.median(y, 0), color=ORANGE, lw=1.6, where="post")
    ax.plot(plan[0], 100 * plan[1], "o", color=ORANGE, **mark)
    ax.annotate("Fig. 1c", (plan[0], 100 * plan[1]), (plan[0] + .35, 100 * plan[1] - 3.2), fontsize=7)
    ax.plot(cc[area][0], 100 * cc[area][1], "s", color=GREEN, **mark)
    ax.annotate("CC", (cc[area][0], 100 * cc[area][1]), (cc[area][0] - .15, 100 * cc[area][1] + 1.3), fontsize=7, ha="right")
    ax.plot(0, low, "o", color="white", **mark)
    ax.text(h[-1], 31.5, "worse than\nonly trails", fontsize=7, color=SOFT, ha="right", va="bottom")
    ax.text(2.5, 46, "NSGA-II", color=ORANGE, fontsize=7.5)
    ax.text(2.5, 42.5, "Weighted HC", color=BLUE, fontsize=7.5)
    ax.set(xlim=(0, h[-1]), ylim=(30, 66), xlabel="Team-hours off the trails", ylabel="POS (% of the bound)")
    ax.set_title(AREAS[area], fontsize=8, pad=3)
    q, every = np.linspace(0, 1, 301), []
    for k in areas:
        every.append(surf(k, "nsga2", q * cc[k][0]).mean(0) / cc[k][1])
        al.step(100 * q, every[-1], color=ORANGE, lw=.6, alpha=.45, where="post")
        al.plot(0, 100 * trails[k] / cc[k][1], "o", color="white", **{**mark, "ms": 3.5})
    mean = np.mean(every, 0)
    al.step(100 * q, mean, color=ORANGE, lw=1.9, where="post")
    al.plot(100, 100, "s", color=GREEN, **mark)
    at = mean[75]  # a quarter of the exposure
    al.plot(25, at, "o", color=ORANGE, **{**mark, "ms": 4})
    al.annotate(f"{at:.0f} %", (25, at), (31, at - 9), fontsize=7.5)
    al.legend([plt.Line2D([], [], ls="", marker="o", ms=4, color="white", mec=INK, mew=.8), plt.Line2D([], [], color=ORANGE, lw=.6, alpha=.6),
               plt.Line2D([], [], color=ORANGE, lw=1.9)], ["only trails", "one area", "mean"], fontsize=7, frameon=False, loc="lower right",
              handlelength=1.1, borderaxespad=.1, labelspacing=.25)
    al.set(xlim=(0, 100), ylim=(20, 102), xlabel="Exposure (% of CC)")
    al.set_ylabel("POS (% of CC)", labelpad=1)
    al.set_title("All ten areas", fontsize=8, pad=3)
    fig.tight_layout(pad=.3, w_pad=.6)
    save(fig, path)


def task_kinds(p, ids):
    """How many of these tasks are zones, trail stretches, streams or power lines, and points."""
    k = [p.kind[i].split(":")[0] if p.kind[i] != "L:line" else "line" for i in ids]
    return {q: k.count(q) for q in ("Z", "L", "line", "P")}


def fig_map(p, plans, path):
    """The tasks (Z: zones, L: lines, P: points), then plans = [(title, plan)]: each its routes, with its tasks thick, and the time line of
    each team. Colour: blue on a trail, orange off the trails, green a zone."""
    from sarfoot.algos.nsga2 import off_trail
    from sarfoot.plots import zone_shapes
    ON, OFF, ZONE = "#1559b0", "#e85d10", "#1f8a4c"
    t, (H, W), off = p.terrain, p.shape, off_trail(p)
    plans = [(title, p.feasible(plan)) for title, plan in plans]
    xy = lambda cells: np.column_stack(np.divmod(cells, W))[:, ::-1]
    walk = lambda i: xy(np.r_[p.hubs[i], p.serv[i][0]])  # the service walk of a line
    every = [i for i in np.unique(p.task) if p.kind[i] != "end"]
    x, y = np.concatenate([xy(p.node_cell[c]) for _, plan in plans for c, _ in p.expand(plan)]).T
    m = 5  # cells around the routes
    x0, x1, y0, y1 = x.min() - m, x.max() + m, y.min() - m, y.max() + m
    side = 7.1 / 3
    top = side * (y1 - y0) / (x1 - x0)
    fig = plt.figure(figsize=(7.1, top + 1.28))
    grid = fig.add_gridspec(2, 3, height_ratios=(top, .86), left=0, right=1, top=1 - .18 / (top + 1.28), bottom=.24 / (top + 1.28), wspace=.03, hspace=.03)
    shade = LightSource(315, 45).hillshade(t.elev, dx=t.cell, dy=-t.cell)
    prior = LinearSegmentedColormap.from_list("prior", ["#ffffff", "#cfc6e6", "#9c8cc6", "#6a57a0"])

    def tasks(ax, ids, lw, fill):
        zones = [i for i in ids if p.kind[i] == "Z"]
        if zones:
            _, fine, rings = zone_shapes(p, zones)
            ax.imshow(np.ma.masked_equal(fine > 0, 0), cmap=LinearSegmentedColormap.from_list("z", [ZONE, ZONE]), alpha=fill, origin="lower",
                      extent=(-.5, W - .5, -.5, H - .5), interpolation="nearest", zorder=2)
            ax.add_collection(LineCollection(rings, colors=ZONE, linewidths=.6, zorder=2.5))
        for kind, c in (("L:line", OFF), ("L", ON)):
            lines = [walk(i) for i in ids if p.kind[i] == kind]
            if lines:
                ax.add_collection(LineCollection(lines, colors="white", linewidths=lw + 1, zorder=3, capstyle="round"))
                ax.add_collection(LineCollection(lines, colors=c, linewidths=lw, zorder=4, capstyle="round"))
                ax.scatter(*np.concatenate([q[[0, -1]] for q in lines]).T, s=3.2 * lw, c="white", edgecolors=c, linewidths=.5, zorder=5)
        points = [p.hubs[i] for i in ids if p.kind[i].startswith("P")]
        if points:
            ax.scatter(*xy(np.array(points)).T, s=17, marker="^", c="#ffd42a", edgecolors=INK, linewidths=.6, zorder=7)

    for col, (title, plan) in enumerate([("(a) The tasks", None), *plans]):
        ax = fig.add_subplot(grid[0, col])
        ax.imshow(shade, cmap="gray", origin="lower", vmin=-.6, vmax=1.1)
        if plan is not None:
            ax.imshow(np.ma.masked_equal(t.prob, 0), cmap=prior, origin="lower", alpha=.7, norm=PowerNorm(.6, 0, np.quantile(t.prob[t.prob > 0], .985)))
        ax.set_title(title, fontsize=8.5, pad=3)
        ax.set_axis_off()
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        r, c = divmod(int(p.hubs[p.start_hub[0]]), W)
        ax.plot(c, r, "o", ms=6, color="white", mec=INK, mew=1.2, zorder=9)
        if plan is None:
            tasks(ax, every, 1.1, .45)
            km = 500 / t.cell
            ax.plot([x0 + 4, x0 + 4 + km], [y0 + 3, y0 + 3], color=INK, lw=1.6, zorder=8)
            ax.text(x0 + 4 + km / 2, y0 + 4, "500 m", ha="center", va="bottom", fontsize=7.5, zorder=8, path_effects=[withStroke(linewidth=2, foreground="white")])
            continue
        tasks(ax, [i for q in plan for i in q], 2, .5)
        bar = fig.add_subplot(grid[1, col])
        far = []
        for k, (seq, (cells, times)) in enumerate(zip(plan, p.expand(plan))):
            way = xy(p.node_cell[cells])
            ax.add_collection(LineCollection(np.stack([way[:-1], way[1:]], 1), colors=np.where(off[cells[1:]], OFF, ON), linewidths=.7, zorder=3.5))
            d = np.hypot(*(way - (c, r)).T) - sum(50 / (1 + np.hypot(*(way - q).T)) for q in far)  # far from the start and from the other numbers
            far.append(way[np.argmax(d)])
            ax.text(*far[-1], str(k + 1), fontsize=7, weight="bold", color="white", ha="center", va="center", zorder=10,
                    bbox={"boxstyle": "circle,pad=.18", "fc": INK, "ec": "white", "lw": .6})
            h = times / 3600
            bar.add_collection(LineCollection([[(u, k), (v, k)] for u, v in zip(h[:-1], h[1:])], colors=np.where(off[cells[1:]], OFF, ON), linewidths=.9, zorder=2))
            end, at = 0.0, p.start_hub[k]
            for i in seq:
                end, at = end + p.T[at, i], i
                n = p.serv_t[i] / 3600  # the last part of the leg is the task
                if p.kind[i].startswith("P"):
                    bar.plot([end / 3600 - n / 2], [k], "^", ms=4.2, color="#ffd42a", mec=INK, mew=.5, zorder=5)
                    continue
                bar.barh(k, n, left=end / 3600 - n, height=.72, color={"L": ON, "Z": ZONE}.get(p.kind[i], OFF), edgecolor="white", linewidth=.6, zorder=3)
                if n > .13:
                    bar.text(end / 3600 - n / 2, k + .03, p.kind[i][0], fontsize=6.5, color="white", weight="bold", ha="center", va="center", zorder=4)
        bar.set_xlim(-.02, p.budget / 3600 + .02)
        bar.set_ylim(p.teams - .4, -.6)
        bar.set_yticks(range(p.teams), [f"{k + 1}" for k in range(p.teams)], fontsize=7)
        bar.set_xticks(range(int(p.budget // 3600) + 1), [f"{q} h" for q in range(int(p.budget // 3600) + 1)])
        bar.tick_params(length=0, pad=2)
        bar.grid(axis="y", visible=False)
        bar.spines[["left", "bottom"]].set_visible(False)
        b = bar.get_position()
        bar.set_position([b.x0 + .02, b.y0, b.width - .03, b.height])
    n = task_kinds(p, every)
    line = lambda c, lw: plt.Line2D([], [], color=c, lw=lw)
    fig.legend([plt.Rectangle((0, 0), 1, 1, fc=ZONE, alpha=.5, ec=ZONE), line(ON, 2.4), line(OFF, 2.4), plt.Line2D([], [], ls="", marker="^", ms=5, color="#ffd42a", mec=INK, mew=.6),
                line(ON, .8), line(OFF, .8), plt.Line2D([], [], ls="", marker="o", ms=5, color="white", mec=INK, mew=1.1)],
               [f"Z: zone ({n['Z']})", f"L: trail stretch ({n['L']})", f"L: stream or power line ({n['line']})", f"P: hut, shelter, lookout … ({n['P']})",
                "walk between tasks, on a trail", "walk between tasks, off the trails", "start and base"],
               loc="lower left", bbox_to_anchor=(.0, .0), ncol=1, frameon=False, fontsize=7.5, handlelength=1.8, labelspacing=.22, borderaxespad=.1)
    save(fig, path, 300)
