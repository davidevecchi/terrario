"""The charts of the wiki, drawn for the page that shows them (scripts/wiki_images.py writes them all). Each function returns one figure."""
import csv
from collections import Counter
from functools import cache
from itertools import pairwise
from pathlib import Path

import numpy as np
from cases import CLUES, wilson
from mapengine import walk
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import (
    BoundaryNorm,
    LinearSegmentedColormap,
    ListedColormap,
    LogNorm,
)
from matplotlib.patches import Circle, Rectangle
from matplotlib.patheffects import withStroke
from report_data import AREAS, at_most, load

from sarfoot import ALGOS, Problem, from_sarenv, prior
from sarfoot.cli import DEFAULT
from sarfoot.plots import hillshade
from sarfoot.problem import HASTY, SEARCH, SIGHT

with plt.rc_context():  # maps.py sets its own style: do not let it change the other figures
    from maps import HEAT

ROOT = Path(__file__).resolve().parents[1]
INK, SOFT, GRID, BLUE, ORANGE, GREEN, GREY = "#191919", "#666666", "#e7e7e7", "#257de0", "#f47230", "#00b894", "#b4b4b4"
STYLE = {"font.family": ["Open Sans", "DejaVu Sans"], "font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "axes.edgecolor": "#c2c2c2", "axes.linewidth": .8,
         "xtick.color": SOFT, "ytick.color": SOFT, "xtick.labelsize": 9, "ytick.labelsize": 9, "axes.labelsize": 9.5, "axes.titlesize": 10.5, "axes.titleweight": "semibold",
         "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": .8,
         "xtick.major.size": 0, "ytick.major.size": 0, "lines.solid_capstyle": "round", "mathtext.fontset": "dejavusans"}
HEATMAP = LinearSegmentedColormap.from_list("heat", HEAT)
TEAMS = plt.colormaps["tab10"].colors[:4]  # one colour per team
HALO = [withStroke(linewidth=2.5, foreground="white")]


def rows(ax, names):
    """One row per name, the first on top, with no lines between them."""
    ax.set_yticks(range(len(names)), names, color=INK)
    ax.set_ylim(len(names) - .5, -.5)
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)


# ---- Lost-person prior ----

def who_where():
    """Left: Koester's distances per category. Right: prior.pden per category and feature."""
    names = {"hiker": "Hiker", "gatherer": "Gatherer", "hunter": "Hunter", "climber": "Climber", "dementia": "Dementia", "despondent": "Despondent", "child1-3": "Child 1–3",
             "child4-6": "Child 4–6", "child7-9": "Child 7–9", "child10-12": "Child 10–12", "youth": "Youth 13–15"}
    who = sorted(names, key=lambda v: (prior.VICTIMS[v]["km"][1], prior.VICTIMS[v]["km"][2]))
    fig, (ax, al) = plt.subplots(1, 2, figsize=(10, 4.9), width_ratios=(1.15, 1), layout="constrained")
    for y, v in enumerate(who):
        a, b, c, d = prior.VICTIMS[v]["km"]
        ax.plot([c, d], [y, y], color=BLUE, lw=1.6, alpha=.5)
        ax.plot([d], [y], "|", color=BLUE, ms=8, mew=1.6, alpha=.6)
        ax.plot([a, c], [y, y], color=BLUE, lw=8, alpha=.35, solid_capstyle="butt")
        ax.plot([b], [y], "o", color=BLUE, ms=9, mec="white", mew=1.5, zorder=4)
    rows(ax, [names[v] for v in who])
    ax.set_xscale("log")
    ax.set_xticks([.1, .3, 1, 3, 10, 20], ["0.1", "0.3", "1", "3", "10", "20"])
    ax.minorticks_off()
    ax.set_xlabel("km from the last known point (log scale)")
    ax.set_title("How far?", pad=31)
    ax.legend([plt.Line2D([], [], ls="", marker="o", ms=8, color=BLUE), plt.Line2D([], [], color=BLUE, lw=8, alpha=.35, solid_capstyle="butt"), plt.Line2D([], [], color=BLUE, lw=1.6, alpha=.5)],
              ["half are nearer", "25–75 %", "up to 95 %"], loc="lower center", bbox_to_anchor=(.5, -.25), ncol=3, frameon=False, fontsize=9, handlelength=1.4, columnspacing=1.4)
    cols = {"linear": "trail", "road": "road", "structure": "building", "drainage": "stream,\ngully", "water": "shore", "woodland": "other\nground"}
    m = np.array([[prior.pden(v)[prior.CATEGORIES.index(c)] for c in cols] for v in who])
    norm = LogNorm(.25, 8)
    al.pcolormesh(m, cmap=HEATMAP, norm=norm, edgecolors="white", lw=2)
    for (y, x), v in np.ndenumerate(m):
        al.text(x + .5, y + .5, f"{v:.1f}", ha="center", va="center", fontsize=9, color="white" if norm(v) > .62 else INK)
    al.set_xticks(np.arange(len(cols)) + .5, cols.values(), color=INK)
    al.xaxis.tick_top()
    al.set_yticks([])
    al.set_ylim(len(who), 0)
    al.grid(visible=False)
    al.spines[:].set_visible(False)
    al.set_xlabel("times the find density of average ground (1 = average)")
    al.set_title("Near what?", pad=9)
    return fig


@cache
def gardena(f=2):
    return from_sarenv(DEFAULT, "medium", victim="hiker", f=f)


def frame(ax, t, title):
    """A map of the search circle, with the IPP."""
    (r, c), q = t.start, t.koester["radius_km"] * 1010 / t.cell
    ax.set(xlim=(c - q, c + q), ylim=(r - q, r + q))
    ax.set_title(title)
    ax.axis("off")
    ax.plot(c, r, "*", ms=14, color="#c8102e", mec="white", mew=1.1, zorder=9)


def scale_bar(ax, t, km=1):
    (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
    x, y, w = x0 + .03 * (x1 - x0), y0 + .03 * (y1 - y0), km * 1000 / t.cell
    ax.plot([x, x + w], [y, y], color=INK, lw=2.2, zorder=9, solid_capstyle="butt", path_effects=[withStroke(linewidth=4.5, foreground="white")])
    ax.text(x + w / 2, y + .015 * (y1 - y0), f"{km} km", ha="center", va="bottom", fontsize=9, zorder=9, path_effects=HALO)


def prior_steps():
    """The distance alone, the ground alone, and the prior: each over its mean in the circle, one colour scale."""
    t = gardena(1)  # the 10 m grid of the model
    p, parts = prior.model(t, "hiker")
    n, inside = p.size, t.distance_km() <= t.koester["radius_km"]
    maps = [("1  How far: Koester's distances", parts["radial"]), ("2  Near what: trails, streams, low ground", parts["factor"]), ("3  Together: the prior", p)]
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.75), layout="constrained")
    edges = [0, .1, .25, .5, 1, 2, 4, 8, 16, 1e9]
    cmap, norm = ListedColormap(HEATMAP(np.linspace(0, 1, 9))), BoundaryNorm(edges, 9)
    shade = np.clip(1 - hillshade(t, 2), 0, 1) * .3 * inside
    for ax, (title, m) in zip(axs, maps):
        y = np.where(inside, np.asarray(m).ravel()[:n].reshape(p.shape), np.nan)
        im = ax.imshow(y / np.nanmean(y), origin="lower", cmap=cmap, norm=norm, interpolation="nearest")
        ax.imshow(np.dstack([np.zeros((*p.shape, 3)), shade]), origin="lower")
        frame(ax, t, title)
    scale_bar(axs[0], t)
    bar = fig.colorbar(im, ax=axs, orientation="horizontal", shrink=.5, aspect=45, spacing="uniform", ticks=edges[1:-1], format=lambda v, _: f"{v:g}", pad=.02)
    bar.set_label("times more likely than the average cell")
    bar.outline.set_visible(False)
    bar.minorticks_off()
    return fig


# ---- Terrain and walk model ----

def speed():
    """Left: the speed against the slope. Right: the speed on flat ground, per ground, of a person and of a team."""
    fig, (ax, al) = plt.subplots(1, 2, figsize=(10, 4.4), width_ratios=(1.25, 1), layout="constrained")
    slope = np.linspace(-80, 80, 801)  # %, rise / run: Tobler's variable
    v = 3.6 * walk.tobler(slope / 100)
    wood = walk.TABLES["cover"]["wood"]
    for f, c, ls in ((1, BLUE, "-"), (HASTY, ORANGE, "-"), (wood, BLUE, (0, (4, 2))), (SEARCH, ORANGE, (0, (4, 2)))):
        ax.plot(slope, f * v, color=c, ls=ls, lw=2)
    top = -100 * walk.TOBLER["offset"]  # Tobler's fastest slope: a small descent
    ax.axvline(top, color=SOFT, lw=1.2, ls=(0, (4, 3)), zorder=1)
    ax.plot(top, walk.TOBLER["kmh"], "o", ms=8, color=BLUE, mec="white", mew=1.5, zorder=5)
    ax.annotate(f"fastest at −{abs(top):.0f} %: a small descent", (top, walk.TOBLER["kmh"]), xytext=(10, 2), textcoords="offset points", va="center", fontsize=9.5, path_effects=HALO)
    ax.legend([plt.Line2D([], [], color=c, lw=2, ls=ls) for c, ls in ((BLUE, "-"), (BLUE, (0, (4, 2))), (ORANGE, "-"), (ORANGE, (0, (4, 2))))],
              ["person, easy trail", "person, wood", "team, easy trail", "team, wood"], frameon=False, fontsize=9, loc="upper left", handlelength=2.2, borderaxespad=0)
    ax.set(xlim=(-80, 80), ylim=(0, 6.4), ylabel="km/h", xlabel="downhill      ←      slope along the step      →      uphill")
    ax.set_xticks(range(-80, 81, 40), [f"{abs(d)} %" for d in range(-80, 81, 40)])
    ax.tick_params(axis="x", pad=7)
    ax.set_title("The slope sets the speed")
    flat = 3.6 * walk.tobler(0)
    ground = [("Easy trail (T1)", 1, HASTY), *((f"Trail T{g}", walk.TABLES["grade_factor"][str(g)], HASTY) for g in (2, 3, 4)),
              *((n.capitalize(), walk.TABLES["cover"][n], SEARCH) for n in ("meadow", "wood", "rock", "scree", "scrub"))]
    for y, (_, f, pace) in enumerate(ground):
        a, b = min(f, pace) * flat, f * flat
        al.plot([a, b], [y, y], color=GRID, lw=5, zorder=1)
        al.plot(b, y, "o", ms=10, color=BLUE, mec="white", mew=1.5, zorder=3)
        al.plot(a, y, "o", ms=10 if b - a > .05 else 5.5, color=ORANGE, mec="white", mew=1.5 if b - a > .05 else 0, zorder=4)
    rows(al, [g[0] for g in ground])
    al.axhline(3.5, color="#c2c2c2", lw=.8)
    al.set(xlim=(0, 5.4), xlabel="km/h on flat ground")
    al.set_title("The ground slows the walk")
    al.legend([plt.Line2D([], [], ls="", marker="o", ms=8, color=c) for c in (BLUE, ORANGE)], ["person", "search team"], frameon=False, fontsize=9, loc="lower right", handletextpad=.2)
    return fig


# ---- Search problem ----

def sight():
    """To scale: the strip that one team sees (2R), as it walks for 10 minutes on flat ground off the trails."""
    flat = 3.6 * walk.tobler(0)
    kinds = [("Meadow, rock, scree", "meadow", "#cfe3a8"), ("Wood in leaf", "wood", "#8fbf8a"), ("Scrub", "scrub", "#c9b98a")]
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    y, rng = 0, np.random.default_rng(3)
    for name, k, c in kinds:
        R, pod = SIGHT[k]
        kmh = flat * min(walk.TABLES["cover"][k], SEARCH)
        length = kmh * 1000 / 6
        y -= R
        ax.add_patch(Rectangle((0, y - R), length, 2 * R, fc=c, ec="none"))
        at = np.column_stack([rng.uniform(8, length - 8, 400), rng.uniform(y - R + 5, y + R - 5, 400)])
        keep = []
        for q in at:  # 20 persons, apart from each other and from the walk
            if abs(q[1] - y) > 9 and all(np.hypot(*(q - o)) > 20 for o in keep) and len(keep) < 20:
                keep.append(q)
        seen = np.arange(20) < round(20 * pod)
        keep = np.array(keep)
        ax.scatter(*keep[seen].T, s=34, c=INK, linewidths=0, zorder=4)
        ax.scatter(*keep[~seen].T, s=30, c="white", edgecolors=INK, linewidths=1.2, zorder=4)
        ax.annotate("", (length + 4, y), (0, y), arrowprops={"arrowstyle": "-|>", "color": ORANGE, "lw": 2.4, "shrinkA": 0, "shrinkB": 0}, zorder=3)
        ax.annotate("", (-9, y - R), (-9, y + R), arrowprops={"arrowstyle": "<->", "color": SOFT, "lw": 1, "shrinkA": 0, "shrinkB": 0})
        ax.text(-15, y, f"{2 * R} m", ha="right", va="center", color=SOFT, fontsize=9.5)
        ax.text(355, y + 1, name, fontsize=11, weight="semibold", va="bottom")
        ax.text(355, y - 3, f"finds {100 * pod:.0f} % · {kmh:.1f} km/h · {2 * R * kmh / 10:.0f} ha per hour", fontsize=9.5, color=SOFT, va="top")
        y -= R + 22
    ax.set(xlim=(-55, 590), ylim=(y + 5, 6), aspect="equal")
    ax.axis("off")
    ax.legend([plt.Line2D([], [], color=ORANGE, lw=2.4), plt.Line2D([], [], ls="", marker="o", ms=6, color=INK), plt.Line2D([], [], ls="", marker="o", ms=6, color="white", mec=INK, mew=1.2)],
              ["the team, 10 minutes", "a person that it finds", "a person that it misses"], ncol=3, frameon=False, fontsize=9.5, loc="lower left", bbox_to_anchor=(.07, -.06))
    return fig


# ---- Field operations ----

def shifts():
    """The probability before the search and after each of two CC shifts, with the finds outside the circle (Problem.searched)."""
    t, maps, routes = gardena(), [], None
    for n in range(3):
        maps.append((t, routes))
        if n < 2:
            p = Problem(t, len(TEAMS), 4.0)
            routes = p.expand(ALGOS["cc"](p, np.random.default_rng(0), evals=3000))
            t = p.searched(routes)
            routes = [np.column_stack(np.divmod(c, p.shape[1]))[:, ::-1] for c, _ in p.ground(routes)]
    fig = plt.figure(figsize=(12, 4.5), layout="constrained")
    grid = fig.add_gridspec(2, 3, height_ratios=(12, 1))
    edges = [0, .01, .02, .05, .1, .2, 1e9]
    cmap, norm = ListedColormap(HEATMAP(np.linspace(0, .9, 6))), BoundaryNorm(edges, 6)
    axs = []
    for k, ((t, way), title) in enumerate(zip(maps, ("Before the search", "After shift 1", "After shift 2"))):
        ax = fig.add_subplot(grid[0, k])
        axs.append(ax)
        im = ax.imshow(np.where(t.distance_km() <= t.koester["radius_km"], 100 * (1 - t.row) * t.prob / (t.cell / 100) ** 2, np.nan), origin="lower", cmap=cmap, norm=norm, interpolation="nearest")
        ax.imshow(np.dstack([np.zeros((*t.prob.shape, 3)), np.clip(1 - hillshade(t, 2), 0, 1) * .25 * (t.distance_km() <= t.koester["radius_km"])]), origin="lower")
        ax.add_patch(Circle(t.start[::-1], t.koester["radius_km"] * 1000 / t.cell, fill=False, ec=INK, lw=1.2, ls=(0, (5, 3)), zorder=5))
        if way:
            ax.add_collection(LineCollection(way, colors="white", linewidths=2.8, zorder=3))
            ax.add_collection(LineCollection(way, colors=TEAMS, linewidths=1.5, zorder=4))
        frame(ax, t, title)
        bar, inside = fig.add_subplot(grid[1, k]), 100 * (1 - t.row)
        bar.barh(0, inside - .4, color=ORANGE, height=1)
        bar.barh(0, 100 - inside, left=inside, color="#d9d9d9", height=1)
        bar.text(1.5, 0, f"{inside:.0f} % in the circle", va="center", fontsize=9)
        bar.text(98.5, 0, f"{100 - inside:.0f} % elsewhere", va="center", ha="right", fontsize=9)
        bar.set(xlim=(0, 100), ylim=(-.5, .5))
        bar.axis("off")
        print(f"{title}: ROW {t.row:.3f}")
    scale_bar(axs[0], t)
    fig.legend([plt.Line2D([], [], color=c, lw=2.5) for c in TEAMS], [f"team {k + 1}" for k in range(len(TEAMS))], loc="outside lower center", ncol=len(TEAMS), frameon=False, fontsize=9.5)
    c = fig.colorbar(im, ax=axs, orientation="vertical", shrink=.75, aspect=28, spacing="uniform", ticks=edges[1:-1], format=lambda v, _: f"{v:g}", pad=.01)
    c.set_label("chance that the person is there,\n% per hectare")
    c.outline.set_visible(False)
    c.minorticks_off()
    return fig


# ---- Results ----

@cache
def final():
    x, curves, _, j = load(ROOT / "out" / "final")
    return x, curves, j, [k for k in AREAS if k in j["areas"]]


def areas():
    x, _, _, ks = final()
    m = {a: {k: 100 * np.mean(x["pos", k, a]["value"]) for k in ks} for a in ("greedy", "climb fill", "cc")}
    ks = sorted(ks, key=lambda k: -m["cc"][k])
    fig, ax = plt.subplots(figsize=(8.6, 5.6), layout="constrained")
    for y, k in enumerate(ks):
        ax.plot([m["greedy"][k], m["cc"][k]], [y, y], color=GRID, lw=5, zorder=1)
        for a, c in (("greedy", GREY), ("climb fill", BLUE), ("cc", GREEN)):
            ax.plot(m[a][k], y, "o", ms=9, color=c, mec="white", mew=1.5, zorder=3)
    rows(ax, [AREAS[k] for k in ks])
    v = [q for by_area in m.values() for q in by_area.values()]
    lo, hi = 5 * int(min(v) // 5), 5 * int(max(v) // 5 + 2)
    ax.set(xlim=(lo, hi), xlabel=f"find, % of the upper bound (mean of {len(x['pos', ks[0], 'cc']['value'])} seeds; the axis starts at {lo} %)")
    ax.legend([plt.Line2D([], [], ls="", marker="o", ms=9, color=c) for c in (GREY, BLUE, GREEN)], ["greedy", "hill climbing + fill", "CC"], ncol=3, frameon=False, fontsize=9.5,
              loc="lower left", bbox_to_anchor=(-.01, 1), handletextpad=.2, columnspacing=1.4)
    return fig


def progress():
    x, curves, _, ks = final()
    evals = int(x["pos", ks[0], "cc"]["evals"][0])
    fig, ax = plt.subplots(figsize=(8.6, 4), layout="constrained")
    t = np.linspace(evals / 50, evals, 50)
    ends = []
    for a, name, c, ls in (("cc", "CC", GREEN, "-"), ("ga", "GA", ORANGE, "-"), ("aco", "ACO", "#6a4ce2", "-"), ("climb fill", "hill climbing + fill", BLUE, "-"), ("climb", "hill climbing", BLUE, (0, (4, 2)))):
        y = 100 * np.mean([np.mean(curves["pos", k, a], 0) for k in ks], 0)
        ax.plot(t, y, color=c, lw=2, ls=ls)
        ends.append([y[-1], y[-1], name, c])
    ends.sort()
    for a, b in pairwise(ends):
        b[1] = max(b[1], a[1] + .45)
    for y, at, name, c in ends:
        ax.plot(evals, y, "o", ms=8, color=c, mec="white", mew=1.5, zorder=5, clip_on=False)
        ax.annotate(name, (evals, y), (1.026 * evals, at), va="center", fontsize=9.5, annotation_clip=False)
    ax.set(xlim=(0, evals), xlabel="plans tested (fitness evaluations)", ylabel="find, % of the upper bound")
    ax.set_xticks(ticks := range(0, evals + 1, evals // 5), [f"{v:,}" for v in ticks])
    return fig


def off_trails():
    """Per area: the find of NSGA-II against the hours off the trails, as a share of the find of CC; the plan of CC only on the trails."""
    x, _, j, ks = final()
    cc, trail = ({k: np.mean(x[part, k, "cc"]["pos"]) for k in ks} for part in ("pos", "trails"))
    value = {k: np.mean(x["pos", k, "cc"]["value"]) for k in ks}
    hours, near = ({k: np.mean(x[part, k, "cc"]["off_h"]) for k in ks} for part in ("pos", "trails"))
    ks = sorted(ks, key=lambda k: -trail[k] / cc[k])
    fig, axs = plt.subplots(3, 6, figsize=(12, 6), sharex=True, sharey=True, layout="constrained")
    end = max(hours.values()) + .5
    h = np.linspace(0, end, 561)
    for ax, k in zip(axs.flat, ks):
        q = h[h <= hours[k]]
        y = 100 * np.mean([[at_most(f["front"], v) for v in q] for f in j["fronts"] if (f["area"], f["algo"]) == (k, "nsga2")], 0) / value[k]
        share = 100 * trail[k] / cc[k]
        ax.fill_between(q, y, color=ORANGE, alpha=.12, lw=0, step="post")
        ax.step(q, y, color=ORANGE, lw=2, where="post")
        ax.plot(near[k], share, "o", ms=9, color=BLUE, mec="white", mew=1.5, clip_on=False, zorder=6)
        ax.plot(hours[k], 100, "s", ms=7.5, color=GREEN, mec="white", mew=1.2, clip_on=False, zorder=6)
        ax.set_title(AREAS[k], fontsize=9.5, pad=9)
        ax.set_title(f"{share:.0f} %", fontsize=9.5, pad=9, loc="right", color=SOFT)
    axs[0, 0].set(xlim=(-.05 * end, end), ylim=(0, 105), xticks=(0, 5, 10), yticks=(0, 50, 100))
    last = axs[2, 5]
    last.axis("off")
    axs[1, 5].tick_params(labelbottom=True)
    last.legend([plt.Line2D([], [], ls="", marker="o", ms=8, color=BLUE), plt.Line2D([], [], color=ORANGE, lw=2), plt.Line2D([], [], ls="", marker="s", ms=7, color=GREEN)],
                ["only on the trails\n(the number)", "NSGA-II: at most\nthese hours off them", "CC, free"], frameon=False, fontsize=9.5, loc="center left", bbox_to_anchor=(-.12, .5), labelspacing=.9)
    fig.supxlabel("team-hours off the trails", fontsize=9.5, color=SOFT)
    fig.supylabel("find, % of the find of CC", fontsize=9.5, color=SOFT)
    return fig


# ---- Italian SAR cases ----

@cache
def cases():
    return [r for r in csv.DictReader((ROOT / "data" / "italian_cases.csv").open()) if r["status"] != "F"]


def case_time():
    fig, ax = plt.subplots(figsize=(8.6, 4), layout="constrained")
    for name, s, c in (("alive", "WI", BLUE), ("dead", "D", ORANGE)):
        h = np.sort([float(r["hours"]) for r in cases() if r["hours"] and r["status"] in s])
        ax.step(np.r_[.1, h], 100 * np.arange(len(h) + 1) / len(h), color=c, lw=2, where="post")
        half = np.median(h)
        ax.plot(half, 50, "o", ms=9, color=c, mec="white", mew=1.5, zorder=5)
        ax.annotate(f"{name} (n {len(h)}):\nhalf within {half:g} h", (half, 50), xytext=(-12, 12) if s == "WI" else (12, -12), textcoords="offset points", ha="right" if s == "WI" else "left",
                    va="bottom" if s == "WI" else "top", fontsize=9.5, path_effects=HALO)
    ax.set_xscale("log")
    ax.set_xticks([.25, 1, 3, 6, 12, 24, 72, 168, 720], ["15 min", "1 h", "3 h", "6 h", "12 h", "1 day", "3 days", "1 week", "1 month"])
    ax.set_xlim(.2, 1.15 * max(float(r["hours"]) for r in cases() if r["hours"]))
    ax.minorticks_off()
    ax.set(ylim=(0, 101), ylabel="% of the finds in the group", xlabel="time from the call to the find (log scale)")
    return fig


def case_clues():
    real = cases()
    n = len(real)
    fig, (ax, al) = plt.subplots(1, 2, figsize=(10, 3.7), layout="constrained")
    names = {"phone gives a place (any)": "Phone gives a place", "vehicle found": "Vehicle", "object or trace": "Object or trace", "witness": "Witness", "voice, whistle, light, bark": "Voice, light, bark",
             "dog indication": "Dog", "camera": "Camera"}
    led = Counter(r["led"] for r in real if r["status"] != "N" and r["led"])
    lead = {"area": "Search of the area", "phone": "Phone", "object": "Object or trace", "voice": "Voice", "dog": "Dog", "witness": "Witness"}
    assert set(led) <= set(lead), led
    for a, data, total, c, title in ((ax, [(v, sum(map(CLUES[k], real))) for k, v in names.items()], n, BLUE, f"The clue exists ({n} cases)"),
                                     (al, [(v, led[k]) for k, v in lead.items()], led.total(), ORANGE, f"It led to the person ({led.total()} finds)")):
        data.sort(key=lambda q: -q[1])
        for y, (name, k) in enumerate(data):
            lo, hi = wilson(k, total)
            a.barh(y, 100 * k / total, height=.58, color=GREY if name.startswith("Search") else c)
            a.plot([100 * lo, 100 * hi], [y, y], color=INK, lw=1.2)
            a.text(100 * hi + 1.2, y, f"{100 * k / total:.0f} %", va="center", fontsize=9.5)
        rows(a, [q[0] for q in data])
        a.set(ylim=(6.5, -.5), xlim=(0, 70), xticks=(0, 20, 40, 60))
        a.set_xticklabels(["0", "20", "40", "60 %"])
        a.set_title(title)
    return fig


CHARTS = {"who-where": who_where, "prior-steps": prior_steps, "speed": speed, "sight": sight, "shifts": shifts, "areas": areas, "progress": progress, "off-trails": off_trails,
          "case-time": case_time, "case-clues": case_clues}


def draw(name, path):
    default = {k: v for k, v in plt.rcParamsDefault.items() if k != "backend"}  # rc_context does not put the backend back
    with plt.rc_context(default | STYLE):
        fig = CHARTS[name]()
        fig.savefig(path, dpi=160, facecolor="white", bbox_inches="tight", pad_inches=.12)
        plt.close(fig)
