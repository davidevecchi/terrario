"""The figures of sarfoot.poa: poa.pdf (the prior and its parts), and the shared drawing tools. save(): every PDF."""
import os
import shutil
import subprocess
import tempfile

import numpy as np
import shapely
from mapengine import walk
from matplotlib.colors import LightSource, LinearSegmentedColormap
from matplotlib.patches import PathPatch
from matplotlib.path import Path as Outline
from scipy import ndimage

from . import prior

SUNSET = LinearSegmentedColormap.from_list("sunset", [  # the colour map of every prior: Paul Tol's "sunset" (blue, pale yellow, red)
    "#364B9A", "#4A7BB7", "#6EA6CD", "#98CAE1", "#C2E4EF", "#EAECCC", "#FEDA8B", "#FDB366", "#F67E4B", "#DD3D2D", "#A50026"])


def save(figs, path, dpi=200, **kw):
    """The one way to write a figure (or a list: one page each) as a small PDF: TrueType fonts, the most compression, then
    Ghostscript, if it is installed (photo-like images as JPEG, shared fonts). The smaller file stays."""
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    with tempfile.TemporaryDirectory() as tmp, plt.rc_context({"pdf.compression": 9, "pdf.fonttype": 42}):
        raw, small = os.path.join(tmp, "raw.pdf"), os.path.join(tmp, "small.pdf")
        with PdfPages(raw) as pdf:
            for f in figs if isinstance(figs, (list, tuple)) else [figs]:
                pdf.savefig(f, dpi=dpi, **kw)
                plt.close(f)
        if shutil.which("gs"):
            done = subprocess.run(["gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-sDEVICE=pdfwrite", "-dPDFSETTINGS=/printer",
                                   "-dCompatibilityLevel=1.7", "-dAutoRotatePages=/None", f"-sOutputFile={small}",
                                   "-c", "<</ColorACSImageDict <</QFactor .76 /Blend 1 /HSamples [2 1 1 2] /VSamples [2 1 1 2]>>>> setdistillerparams",  # JPEG quality: half the size of /printer
                                   "-f", raw], check=False)
            if done.returncode == 0 and os.path.getsize(small) < os.path.getsize(raw):
                raw = small
        shutil.copyfile(raw, path)


def hillshade(t, exag=1):
    """The relief of a Terrain, light from the north-west. Row 0 is the south: matplotlib wants dy below 0 for it."""
    return LightSource(315, 45).hillshade(t.elev, vert_exag=exag, dx=t.cell, dy=-t.cell)


def outlines(lab):
    """The boundaries between the classes of lab as segments (n, 2, xy) in cells, from the corner of the first cell: marching squares, so a staircase is a diagonal."""
    q = np.pad(lab, 1)
    a, b, c, d = q[:-1, :-1], q[:-1, 1:], q[1:, :-1], q[1:, 1:]  # each block of 2 x 2 cells
    differ = np.stack([a != b, b != d, c != d, a != c])  # its sides: south, east, north, west
    n = differ.sum(0)
    mid = np.array([(.5, 0), (1, .5), (.5, 1), (0, .5)])
    out = []
    for i in range(4):  # two sides: join them
        for j in range(i + 1, 4):
            r, k = np.nonzero((n == 2) & differ[i] & differ[j])
            out.append(np.column_stack([k, r])[:, None] - .5 + mid[[i, j]])
        r, k = np.nonzero((n > 2) & differ[i])  # a junction: to the middle
        out.append(np.column_stack([k, r])[:, None] - .5 + np.array([mid[i], (.5, .5)]))
    return np.concatenate(out)


def zone_labels(p, zones):
    """(H, W): the number of the zone (task ids of the Problem p, the first is 1) on each cell, 0: none."""
    lab = np.zeros(p.shape, int)
    for n, i in enumerate(zones, 1):
        lab.flat[p.area[i]] = n
    return lab


def zone_polygons(p, zones):
    """A shapely polygon per zone, (x, y) in cells, a cell centre on whole numbers (outlines(): on halves), with the outlines() as its edges."""
    lab = zone_labels(p, zones)
    faces = shapely.get_parts(shapely.polygonize(shapely.linestrings(outlines(lab) - .5)))
    return [faces[shapely.contains_xy(faces, *np.argwhere(lab == n)[0][::-1])][0] for n in range(1, len(zones) + 1)]  # a zone is one piece


def patch(polygons, **kw):
    """Shapely polygons, with their holes, as one matplotlib patch."""
    rings = [r.coords for q in shapely.orient_polygons(polygons) for r in (q.exterior, *q.interiors)]  # a hole turns the other way
    return PathPatch(Outline.make_compound_path(*(Outline(r, closed=True) for r in rings)), **kw)


def _outline(ax, terrain):
    cells, level = terrain.level_nodes()
    for lev, col in ((1, "white"), (-1, "black")):  # a one-cell way is invisible: outline its dilated cells
        m = np.zeros(terrain.prob.shape, bool)
        m.flat[cells[level == lev]] = True
        if m.any():
            ax.contour(ndimage.binary_dilation(m, iterations=2), levels=[0.5], colors=col, linewidths=0.9, origin="lower")


def _ipp(ax, start):
    """The IPP as a red star on a map (row, col; origin lower)."""
    ax.plot(start[1], start[0], marker="*", ms=14, color="red", mec="white", mew=1, zorder=5)


def sarenv_parts(terrain, mpb=30.0):
    """SAREnv's heatmap (terrain.prob from from_sarenv) split into its two factors. SAREnv (generation.py, export_dataset)
    multiplies the log-normal pdf of the straight distance (each bin's lower-left corner to the IPP; its own mu, sigma)
    by its feature map and normalises: the feature map is the heatmap over the distance map.
    Returns SAREnv's own units on our grid: (heatmap / pdf, the pdf (1/km, before its normalisation), the heatmap per
    30 m bin, as in heatmap.npy: its medium clip sums to ~0.5, the share of its master map)."""
    from sarenv.core.generation import DataGenerator
    from scipy.stats import lognorm
    k = terrain.koester
    mu, sigma = DataGenerator()._lognormal_distribution_estimation(k["climate"], k["env"])  # its own code
    H, W = terrain.prob.shape
    f = max(1, round(mpb / terrain.cell))  # from_sarenv splits each 30 m bin into f x f cells
    r, c = np.mgrid[0:H, 0:W] // f * f
    x0, y0 = terrain.bounds[:2]
    ix, iy = k["ipp_xy"]
    d = np.maximum(np.hypot(x0 + c * terrain.cell - ix, y0 + r * terrain.cell - iy) / 1000, 1e-6)
    dist = np.where(terrain.distance_km() <= k["radius_km"], lognorm.pdf(d, sigma, scale=np.exp(mu)), 0)  # its clip
    heat = terrain.prob * f ** 2  # from_sarenv gave each cell 1 / f^2 of its bin
    # 0 (no data): no SAREnv feature, or within 100 m of the IPP, where the pdf goes to 0 and the ratio is noise
    return np.divide(heat, dist, out=np.zeros_like(dist), where=(dist > 0) & (d > 0.1)), dist, heat


def plot(terrain, base, model, parts, path, victim="hiker", sarenv=False, relief=True, elapsed=None, search=None,
         plan=None, plan_name="GA"):
    """2 x 3. Top: Koester's category of each cell (mapengine.sar.COLORS), the elevation (10 m contours) and the slope
    (the victim's slope limit as a line). Bottom, from model()'s parts: the category factor per cell (prior.pden: Jacobs'
    PDEN fitted to Koester's find shares; no distance or time, before the raking), Koester's ring mass on the equal-area walking distance
    (prior.ring_mass), and the product: the prior, as the sum of the three levels (a bridge
    outlined in white, a tunnel in black). sarenv (base is SAREnv's heatmap): the second row, before the model's: SAREnv's own output in the
    same order: its feature map, its log-normal f(d) on each cell (the straight distance) and its heatmap.
    Every map is in times more likely than average (its density over its mean in the circle: 1 = average); the SAREnv row is SAREnv's own maps (sarenv_parts)
    times one constant each. search (a Problem on the model's prior): two more rows, the search steps (_search_rows),
    with plan (one task or hub sequence per team, planned by plan_name) on the hub map; none for SAREnv. Every panel has a log scale from its 1st to its 99th percentile, over SUNSET from its 0.1 to its 0.9, with 1 on its middle (ticks: 1 and 3 a side, evenly in the log, the last on the end, 2 significant digits; arrows: beyond). White: outside the circle. Grey (SAREnv row): no data (no SAREnv feature; in its feature map also within 100 m of the IPP, where its pdf goes to 0), left out of the sum. A red star: the IPP."""
    import matplotlib.pyplot as plt
    from mapengine.sar import COLORS
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import (
        FuncNorm,
        ListedColormap,
        Normalize,
    )
    from matplotlib.patches import Circle, Patch
    from matplotlib.patheffects import withStroke
    category, start = terrain.category, terrain.start
    rows = 2 + sarenv + 2 * (search is not None)
    fig, ax = plt.subplots(rows, 3, figsize=(16, 5 * rows), layout="compressed")
    circle = terrain.distance_km() <= terrain.koester["radius_km"]  # every colour scale from the circle only
    colors = [COLORS[c] for c in prior.CATEGORIES]  # the engine's SAREnv overlay has the same
    ax[0, 0].imshow(np.ma.masked_where(~circle, category), origin="lower", interpolation="nearest",
                    cmap=ListedColormap(colors), vmin=-0.5, vmax=len(colors) - 0.5)
    ax[0, 0].set_title("Land cover: Koester category", fontsize=9)
    area = np.bincount(category[(model > 0) | (base > 0)], minlength=len(colors))
    ax[0, 0].legend(handles=[Patch(color=c, label=n) for c, n, k in zip(colors, prior.CATEGORIES, area) if k],
                    loc="center left", bbox_to_anchor=(-0.25, 0.5), fontsize=8, frameon=False)
    z = terrain.elev
    zlo, zhi = z[circle].min(), z[circle].max()
    ls = LightSource(azdeg=315, altdeg=45)  # hillshade under the gist_earth map
    earth = ListedColormap(plt.get_cmap("gist_earth")(np.linspace(0.15, 1, 256)))  # from its steel blue, without the black and navy start
    im = ax[0, 1].imshow(ls.shade(z, earth, blend_mode="soft", vert_exag=2, dx=terrain.cell,
                                  dy=-terrain.cell, vmin=zlo, vmax=zhi), origin="lower")
    def contours(a, color):  # minor lines every 10 m, major every 100 m
        for step, lw in ((10, 0.15), (100, 0.4)):
            a.contour(z, levels=np.arange(np.floor(z.min() / step) * step, z.max() + step, step), colors=color,
                      linewidths=lw, alpha=0.5, origin="lower")

    contours(ax[0, 1], "k")
    ax[0, 1].set_title("Elevation (10 m contours)", fontsize=9)
    fig.colorbar(ScalarMappable(Normalize(zlo, zhi), earth), ax=ax[0, 1], shrink=0.7, label="m")
    gy, gx = np.gradient(z, terrain.cell)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    limit = np.degrees(np.arctan(walk.Profile.get(prior.VICTIMS[prior.main_category(victim)]["profile"]).max_slope))
    bins = sorted({*range(0, 61, 10), round(limit)})  # colour-bar ticks: every 10°, and the victim's limit off the trails
    im = ax[0, 2].imshow(slope, origin="lower", cmap="viridis_r", vmin=0, vmax=60)
    contours(ax[0, 2], "k")
    ax[0, 2].set_title("Slope" + (f" (dark: over {limit:.0f}° off trails)" if limit < 90 else ""), fontsize=9)
    fig.colorbar(im, ax=ax[0, 2], shrink=0.7, label="degrees", ticks=bins, format="%.0f")
    H, W = category.shape
    own = ax[1 + sarenv]  # the model's row: after SAREnv's
    radial = parts["radial"][:H * W].reshape(H, W)  # the ground nodes: the cells
    pf = parts["factor"][:H * W].reshape(H, W)  # the plain category factor (pden()): it has no distance or time

    def dens(y, nodata=False):  # times more likely than average: the map over its mean in the circle (1 = average); nodata: 0 in the circle is NaN (no data)
        y = np.where(circle, np.where(y > 0, y, np.nan) if nodata else y, 0)
        return y / np.nanmean(y[circle])

    # (row, col, map, title): every map in times more likely than average
    panels = [(1 + sarenv, 0, dens(pf), "Features: category factor" + (" x relief" * relief)),
              (1 + sarenv, 1, dens(radial), "Distance: walking rings"),
              (1 + sarenv, 2, dens(model), "Product: prior")]
    if sarenv:  # SAREnv's own maps (sarenv_parts), times one constant each
        feat, dist, heat = sarenv_parts(terrain)
        panels += [(1, 0, dens(feat, True), "SAREnv features"),
                   (1, 1, dens(dist, True), "SAREnv distance: log-normal"),
                   (1, 2, dens(heat, True), f"SAREnv heatmap (sum {terrain.prob[circle].sum():.2f})")]

    cmap = ListedColormap(SUNSET(np.linspace(0.1, 0.9, 256))).with_extremes(bad="0.8")  # SUNSET from 0.1 to 0.9: 1 on its middle
    for r, c, y, t in panels:
        # log, from the panel's 1st to its 99th percentile in the circle, 1 on the middle of the colours (beyond: arrows)
        lo, hi = np.nanpercentile(y[circle & (y > 0)], [1, 99])
        k = np.log([min(lo, 0.99), 1, max(hi, 1.01)])
        norm = FuncNorm((lambda v, k=k: np.interp(np.ma.log(v).filled(-np.inf), k, [0, 0.5, 1]),
                         lambda u, k=k: np.exp(np.interp(u, [0, 0.5, 1], k))), lo, hi)
        im = ax[r, c].imshow(y, origin="lower", cmap=cmap, norm=norm)  # grey: no data (SAREnv row)
        ax[r, c].set_title(t, fontsize=9)
        # ticks: 1 and 3 a side, evenly in the log, the last on the end (lo, hi): every sixth of the bar
        ticks = [lo ** (k / 3) for k in (3, 2, 1)] + [1] + [hi ** (k / 3) for k in (1, 2, 3)]
        bar = fig.colorbar(im, ax=ax[r, c], shrink=0.7, ticks=ticks, format=lambda v, _: f"{v:#.2g}".rstrip("."),  # 2 significant digits, also 1.0 and 0.50
                           label="times more likely than avg", extend="both")
        bar.minorticks_off()
    _outline(own[2], terrain)
    if search is not None:
        _search_rows(fig, ax[2 + sarenv:], search, circle, plan, plan_name)
    hs = hillshade(terrain, 2)  # the relief, instead of contour lines
    shade = np.zeros(z.shape + (4,))
    shade[..., 3] = np.clip((1 - hs) * 0.35, 0, 1)  # black, darker on the slopes away from the light
    for x in (ax[0, 0], *ax[1:].flat):
        x.imshow(shade, origin="lower", zorder=2)
    tm = np.where(np.isfinite(parts["t"][:H * W]), parts["t"][:H * W], np.nan).reshape(H, W) / 60  # walking time (min)
    r = terrain.koester["radius_km"] * 1000 / terrain.cell
    own[1].contour(tm, levels=[m for m in range(5, 121, 5) if m % 15], colors="k", linewidths=0.15, origin="lower")  # the walking-time isochrones: 5 min thin,
    top = int(np.nanmax(np.where(circle, tm, np.nan)) // 15 * 15)  # the last full 15 min inside the circle
    cs = own[1].contour(np.where(circle, tm, np.nan), levels=range(15, top + 1, 15), colors="k", origin="lower",  # 15 min wider, 30 min 1 px wider again (at 250 dpi)
                          linewidths=[0.4 + 72 / 250 * (m % 30 == 0) for m in range(15, top + 1, 15)])
    if elapsed:  # the farthest a walker can be (Koester p. 78: the theoretical zone, for the containment)
        for x in own[1:3]:
            x.contour(tm, levels=[elapsed * 60], colors="red", linewidths=1.2, origin="lower", zorder=4)
    rings = [q for q in prior.quantiles(victim, terrain.koester["env"], terrain.koester["climate"])[:3] if q * 1000 / terrain.cell < r]
    for q in own[1].clabel(cs, fontsize=6, fmt=lambda m: f"{m:.0f}'", inline_spacing=2):
        q.set(path_effects=[withStroke(linewidth=1.5, foreground=(1, 1, 1, 0.7))], zorder=5)
    # grey: where a searcher cannot walk (water, cliffs, steep ground); the walking-distance panel only, it keeps the borrowed time's probability
    own[1].imshow(np.ma.masked_where(parts["walked"], np.ones(category.shape)), origin="lower", cmap="Greys", vmin=0, vmax=2, zorder=1)
    for x in ax.flat:  # every panel on the circle, Koester's ROI
        for art in (*x.get_images(), *x.collections):
            art.set_clip_path(Circle((start[1], start[0]), r, transform=x.transData))
        for q in rings:  # Koester's small, medium and large distances: dashed rings round the IPP
            c = (start[1], start[0])  # a white line under a thicker dashed black one: readable on any colour
            x.add_patch(Circle(c, q * 1000 / terrain.cell, fill=False, lw=1.6, ec="w", alpha=0.8, zorder=4))
            x.add_patch(Circle(c, q * 1000 / terrain.cell, fill=False, ls=(0, (4, 3)), lw=0.8, ec="k", zorder=5))
        x.add_patch(Circle((start[1], start[0]), r, fill=False, lw=0.5, ec="k", alpha=0.5, zorder=6))  # the ROI, also where the data ends before it
        _ipp(x, start)
        x.set_xlim(start[1] - r * 1.02, start[1] + r * 1.02)  # the whole circle, with a margin
        x.set_ylim(start[0] - r * 1.02, start[0] + r * 1.02)
        x.axis("off")
    halo = [withStroke(linewidth=2, foreground="white")]  # readable on the dark land cover
    for x in ax[:, 0]:  # the first column only: the radius in km, outside each ring (at its NE point); the circle's own, outside its NE edge
        for q in rings:
            x.annotate(f"{q:.1f} km", (start[1] + q * 707.1 / terrain.cell, start[0] + q * 707.1 / terrain.cell), xytext=(2, 2), textcoords="offset points",
                       ha="left", va="bottom", fontsize=7, path_effects=halo)
        x.annotate(f"{terrain.koester['radius_km']:.1f} km", (start[1] + r * 0.7071, start[0] + r * 0.7071), xytext=(2, 2),
                   textcoords="offset points", ha="left", va="bottom", fontsize=7, path_effects=halo)
    fig.get_layout_engine().set(w_pad=0.08, h_pad=0.12, wspace=0.06, hspace=0.12)  # room for the labels and the titles
    save(fig, path, 250, bbox_inches="tight", pad_inches=0.15)


def _search_rows(fig, ax, p, circle, plan=None, plan_name="GA"):
    """The search steps (sarfoot.problem) on two rows. First: the sight range R and the POD per pass (SIGHT, from the
    cover; a team sees min(R) of its cell and the target's), and the fastest step into each cell (Tobler on the trails:
    a hasty search; at most search_kmh off them). Second: the detectable prior (prior x POD) with the hubs (circles, by
    prize) or the tasks (zones outlined, trail stretches as black lines, streams and power lines as blue ones, points as
    triangles; a dot at each end of a line), and the plan's routes (one colour per team; a zone that a team sweeps in its colour), the walk out and back (the budget as a line: the reach), and the upper bound's
    effort (passes per cell)."""
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap, LogNorm
    H, W = p.shape
    budget = p.budget / 3600

    def grid(v):
        return np.where(circle, np.asarray(v, float)[:H * W].reshape(H, W), np.nan)

    def show(a, y, title, label, ticks=None, **kw):
        im = a.imshow(y, origin="lower", **kw)
        a.set_title(title, fontsize=9)
        fig.colorbar(im, ax=a, shrink=0.7, label=label, ticks=ticks)

    show(ax[0, 0], grid(p.R), "Sight range R (m): a team sees min(R) of both ends", "m", cmap="viridis", vmin=0)
    show(ax[0, 1], grid(p.pod), "POD per pass inside R", "POD", cmap="viridis", vmin=0, vmax=1)
    cap = f"at most {p.search_kmh:g} km/h off them" if p.search_kmh else "no cap"
    show(ax[0, 2], grid(p.speed_in() * 3.6), f"Fastest step in (km/h): trails hasty, {cap}", "km/h", cmap="viridis")
    det = grid(p.prob * p.pod)
    lo, hi = np.nanpercentile(det[det > 0], [1, 99.9])
    kind = np.array(p.kind)[np.unique(p.task)]  # one node per task (the other direction of a sweep: a later node)
    zone, point = kind == "Z", np.char.startswith(kind, "P:")
    nodes = (f"{zone.sum()} zones, {(kind == 'L').sum()} trail stretches, {(kind == 'L:line').sum()} streams and lines, {point.sum()} points"
             if p.area is not None else f"{len(kind) - p.n_ends} hubs") + f" (of {p.n_cand})"
    show(ax[1, 0], det, f"Detectable prior (prior x POD)\n{nodes}", "per cell", cmap=SUNSET, norm=LogNorm(lo, hi))
    team = plt.get_cmap("tab10")
    if p.area is not None:  # tasks
        from matplotlib.collections import LineCollection
        from skimage.segmentation import find_boundaries
        lab = np.zeros(H * W, int)
        for i in np.flatnonzero(zone):
            lab[p.area[i]] = i
        lab = lab.reshape(H, W)
        edge = np.zeros((H, W, 4))
        edge[find_boundaries(lab, mode="inner") & (lab > 0)] = (0, 0, 0, 0.55)
        if plan is not None:
            for k, seq in enumerate(p.feasible(plan)):
                done = np.isin(lab, [i for i in p.task[seq] if zone[i]])
                edge[done] = np.where(edge[done][:, 3:] > 0, (*team(k % 10)[:3], 1), (*team(k % 10)[:3], 0.45))  # its border: solid
        ax[1, 0].imshow(edge, origin="lower", interpolation="nearest", zorder=6)
        for what, col in (("L", "k"), ("L:line", "blue")):
            walks = [np.divmod(np.r_[p.hubs[i], p.serv[i][0]], W)[::-1] for i in np.flatnonzero(kind == what)]
            if walks:
                ax[1, 0].add_collection(LineCollection([np.column_stack(w) for w in walks], colors=col, linewidths=0.5, zorder=6))
                x, y = np.concatenate([np.array(w)[:, [0, -1]] for w in walks], axis=1)
                ax[1, 0].scatter(x, y, s=2.5, c=col, linewidths=0, zorder=6)
        r, c = np.divmod(np.concatenate([np.zeros(0, int)] + [p.area[i] for i in np.flatnonzero(point)]), W)  # huts, wells, caves, lookouts: white triangles
        ax[1, 0].scatter(c, r, s=22, marker="^", c="w", edgecolors="k", linewidths=0.6, zorder=8)
    else:
        r, c = np.divmod(p.hubs[p.n_ends:], W)
        ax[1, 0].scatter(c, r, s=4 + 40 * p.prize[p.n_ends:] / p.prize.max(), facecolors="none", edgecolors="k",
                         linewidths=0.6, zorder=6)
    ub = p.bound()
    if plan is not None:
        from matplotlib.patheffects import withStroke
        routes = p.expand(plan)
        for k, (cells, _) in enumerate(p.ground(routes)):
            r, c = np.divmod(cells, W)
            ax[1, 0].plot(c, r, color=team(k % 10), lw=0.9, zorder=7,
                          path_effects=[withStroke(linewidth=1.5, foreground="white")])
        ax[1, 0].set_title(f"Detectable prior and the {plan_name} plan: disc {p.score(routes)['disc'] / ub['disc']:.0%} "
                           f"of the bound\n{nodes}", fontsize=9)
    trip = p.trip[:H * W].reshape(H, W) / 3600
    show(ax[1, 1], np.where(circle & np.isfinite(trip), trip, np.nan), f"Walk out and back (h); line: the {budget:g} h budget",
         "h", cmap=plt.get_cmap("viridis_r").with_extremes(bad="0.8"), vmin=0, vmax=budget)  # grey: beyond the budget
    ax[1, 1].contour(np.nan_to_num(trip, posinf=2 * budget), levels=[budget], colors="k", linewidths=0.8, origin="lower")
    passes = grid(ub["passes"])
    show(ax[1, 2], np.where(passes > 0, passes, np.nan),
         f"Upper bound's effort (passes per cell): POS {ub['pos'] / p.prob.sum():.0%}, disc {ub['disc'] / p.prob.sum():.1%}",
         "passes", ticks=range(1, p.teams + 1), cmap=ListedColormap(SUNSET(np.linspace(0.2, 0.9, p.teams))),
         norm=BoundaryNorm(np.arange(0.5, p.teams + 1), p.teams))
