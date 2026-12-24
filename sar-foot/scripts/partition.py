"""The search tasks on a map: zones (Z), lines (L) and points (P), numbered by priority as CNSAS asks (1: the most probable).

    python scripts/partition.py [--dataset DIR] [--cell 10] [--victim hiker] [--teams 4] [--hours 4]      # default: Chegul

The colour of a zone or line: the detectable prior per hour of search. Red circles: Koester's distances from the IPP (the
quartiles inside the map). No planner runs. Writes OUT/partition.pdf (the lines are vectors: zoom in).
"""
import argparse
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.colors import LightSource, LogNorm
from matplotlib.patheffects import withStroke
from scipy import ndimage
from scipy.cluster.hierarchy import fcluster, linkage

from sarfoot import Problem, from_sarenv, prior
from sarfoot.plots import SUNSET, save, zone_shapes
from sarfoot.poa import DEFAULT_DATASET

ap = argparse.ArgumentParser()
ap.add_argument("--dataset", default=str(DEFAULT_DATASET))
ap.add_argument("--cell", type=float, default=10.0)
ap.add_argument("--victim", default="hiker", type=prior.victim_arg)
ap.add_argument("--teams", type=int, default=4)
ap.add_argument("--hours", type=float, default=4.0)
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"))
args = ap.parse_args()
victim, out = args.victim, Path(args.out)
out.mkdir(parents=True, exist_ok=True)
t = from_sarenv(args.dataset, "medium", cell=args.cell)
m = prior.composite(prior.model(t, victim, True, prior.EPS, prior.HUB_POD, True)[0])  # as sarfoot.poa
p = Problem(replace(t, prob=m / m.sum()), args.teams, args.hours, plan=False)


def per_hour(i):  # % of the prior per hour of search (at least 10 min)
    return 100 * p.prize[i] / np.maximum(p.serv_t[i] / 3600, 1 / 6)


H, W = p.shape; a = t.cell
kind = np.array(p.kind)[np.unique(p.task)]
Z = np.flatnonzero(kind == "Z"); Z = Z[np.argsort(-p.prize[Z])]            # Z1: the most probable
rate = per_hour(Z)
U = 5  # fine pixels per cell
lab, fine, rings = zone_shapes(p, Z, U)
fig, ax = plt.subplots(figsize=(20, 20), layout="constrained")
ax.imshow(LightSource(315, 45).hillshade(t.elev, vert_exag=1.5, dx=a, dy=a), cmap="gray", vmin=-.6, vmax=1, origin="lower")
fill = np.ma.masked_equal(np.r_[0, rate][fine], 0)
ext = (-.5, W-.5, -.5, H-.5)
ax.imshow(np.ma.masked_equal(p.blocked, 0), cmap="gray", vmin=-1, vmax=6, origin="lower", interpolation="nearest", zorder=2)
ax.add_patch(plt.Rectangle((-99, -99), 1, 1, color=plt.get_cmap("gray")(2 / 7), label="impassable: water, cliff, too steep"))
L = np.flatnonzero(np.char.startswith(kind, "L"))
L = L[np.argsort(-p.prize[L])]
lrate = per_hour(L)
NORM = np.quantile(np.r_[rate, lrate], [.03, .97])
im = ax.imshow(fill, cmap=SUNSET, norm=LogNorm(*NORM), alpha=.55, origin="lower", interpolation="nearest", extent=ext)
ax.add_collection(LineCollection(rings, colors="w", linewidths=4, zorder=3, alpha=.9))
ax.add_collection(LineCollection(rings, colors="k", linewidths=1.6, zorder=3.1, label="Z: zone"))
paths = [np.column_stack(np.divmod(np.r_[p.hubs[i], p.serv[i][0]], W)[::-1]) for i in L]
water = kind[L] == "L:line"
for m, edge, name in ((~water, "k", "L: trail stretch"), (water, "#0050ff", "L: stream or power line")):
    q = [paths[k] for k in np.flatnonzero(m)]
    if q:
        ax.add_collection(LineCollection(q, colors=edge, linewidths=6.5, zorder=4, label=name, capstyle="round"))
        ax.add_collection(LineCollection(q, array=lrate[m], cmap=SUNSET, norm=im.norm, linewidths=3.8, zorder=4.1, capstyle="round"))
        e = np.concatenate([x[[0, -1]] for x in q]); ax.scatter(*e.T, s=34, c="w", edgecolors=edge, linewidths=1.3, zorder=5)
taken = [np.divmod(p.hubs[i], W)[::-1] for i in np.flatnonzero(np.char.startswith(kind, "P:"))]
for n, q in enumerate(paths, 1):
    if len(q) * a < 150: continue
    mid = q[len(q)//4:max(3*len(q)//4, len(q)//4+1)]
    x = mid[np.argmax(np.minimum(np.hypot(*(mid[:, None] - np.array(taken)[None]).transpose(2, 0, 1)).min(1), 14))]; taken.append(tuple(x))
    ax.text(*x, f"L{n}", ha="center", va="center", fontsize=7.5, color="w", weight="bold", zorder=7.5, bbox=dict(boxstyle="round,pad=.15", fc="#0050ff" if water[n-1] else "k", ec="none", alpha=.85))
P = np.flatnonzero(np.char.startswith(kind, "P:")); P = P[np.argsort(-p.prize[P])]
for k, (mk, col) in {"hut": ("s", "#ffd400"), "shelter": ("p", "#ff9a3c"), "lookout": ("^", "#00d5ff"), "cave": ("D", "#ff7ad9"), "well": ("o", "#7dff6a")}.items():
    m = kind[P] == "P:" + k
    if m.any():
        r, c = np.divmod(np.concatenate([p.area[i] for i in P[m]]), W)
        ax.scatter(c, r, s=120, marker=mk, c=col, edgecolors="k", linewidths=1.6, zorder=8, label=f"P: {k}")
xy = np.column_stack(np.divmod(p.hubs[P], W)[::-1]).astype(float)
grp = fcluster(linkage(xy, "single"), 12, "distance")                      # close points: every marker stays, the labels share one line
for g in np.unique(grp):
    m = np.flatnonzero(grp == g)
    taken += [(xy[m, 0].max() + 6 + 10 * k, xy[m, 1].mean()) for k in range(len(m))]
    ax.annotate(", ".join(f"P{k+1}" for k in m), (xy[m, 0].max(), xy[m, 1].mean()), (9, 0), textcoords="offset points", va="center", fontsize=9, weight="bold", zorder=9, path_effects=[withStroke(linewidth=2.5, foreground="w")])
ax.plot(t.start[1], t.start[0], "*", ms=34, color="red", mec="w", mew=1.5, zorder=7.9, ls="", label="IPP")
for n, sl in enumerate(ndimage.find_objects(lab), 1):  # the zone's number: deep inside, away from the other numbers
    q = ndimage.distance_transform_edt(np.pad(lab[sl] == n, 1))[1:-1, 1:-1]
    y, x = np.nonzero(q >= min(4, q.max()))
    gap = np.min([np.hypot((x + sl[1].start - u) / 1.6, y + sl[0].start - v) for u, v in taken], 0) if taken else 99
    k = np.argmax(np.minimum(q[y, x], gap))
    if q.max() >= 4:
        ax.text(x[k] + sl[1].start, y[k] + sl[0].start, f"Z{n}", ha="center", va="center", fontsize=9, weight="bold", zorder=8, path_effects=[withStroke(linewidth=2.5, foreground="w")])
for q, share in zip(prior.quantiles(victim, t.koester["env"], t.koester["climate"]), (25, 50, 75)):  # Koester's distances from the IPP
    if q * 1000 / a <= max(H, W) / 2 + 1:
        for style in (dict(ec="w", lw=5, alpha=.8), dict(ec="#d00000", lw=2.2, ls=(0, (6, 4)), label="Koester's quartile distances from the IPP" if share == 25 else None)):
            ax.add_patch(plt.Circle(t.start[::-1], q * 1000 / a, fill=False, zorder=6, **style))
        o = q * 1000 / a * .5 ** .5
        ax.text(t.start[1] - o, t.start[0] + o, f"{q:g} km", color="#d00000", fontsize=13, weight="bold", ha="right", va="bottom", zorder=10, path_effects=[withStroke(linewidth=3.5, foreground="w")])
ax.set_xlim(-8, W + 8); ax.set_ylim(-8, H + 8)
for q in (ax.xaxis, ax.yaxis):
    q.set_major_locator(plt.MultipleLocator(500 / a))
    q.set_major_formatter(lambda v, _: f"{v * a / 1000:.1f}")
ax.set_xlabel("km")
ax.set_ylabel("km")
ax.set_title(f"Search tasks: {len(Z)} zones, {(~water).sum()} trail stretches, {water.sum()} streams and lines, {len(P)} points (1: the most probable)", fontsize=15)
ax.legend(loc="upper right", fontsize=12, framealpha=1).set_zorder(20)
fig.colorbar(im, ax=ax, shrink=.6, extend="both", label="zones and lines: detectable prior per hour of search (%/h)")
im.colorbar.ax.yaxis.set_major_formatter("{x:g}")
im.colorbar.ax.yaxis.set_minor_formatter("{x:.1g}")
save(fig, out / "partition.pdf", 300)
print(f"wrote {out}/partition.pdf")
