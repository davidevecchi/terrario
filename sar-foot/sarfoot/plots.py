"""The figures of sarfoot.poa: poa.pdf (the prior and its parts) and easiest.pdf (the easy directions). save(): every PDF."""
import os
import shutil
import subprocess
import tempfile

import numpy as np
from mapengine import walk
from matplotlib.colors import LinearSegmentedColormap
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


def zone_shapes(p, zones, up=5):
    """The zones of a Problem (task ids, the first is number 1) for a map: (fine: the zone number, 0: none,
    with up x up pixels per cell and smooth borders; rings: the outlines, (x, y) in cells)."""
    from skimage.measure import find_contours
    H, W = p.shape
    lab = np.zeros(H * W, int)
    for n, i in enumerate(zones, 1):
        lab[p.area[i]] = n
    lab = lab.reshape(H, W)
    one = np.ones((up, up))
    best, fine = np.zeros((H * up, W * up)), np.zeros((H * up, W * up), int)
    for n, sl in enumerate(ndimage.find_objects(lab), 1):  # each pixel goes to the zone with the largest blurred mask: neighbours share one border
        w = tuple(slice(max(q.start - 5, 0), q.stop + 5) for q in sl)
        m = ndimage.gaussian_filter(np.kron(lab[w] == n, one), 1.1 * up)
        w = tuple(slice(q.start * up, q.start * up + k) for q, k in zip(w, m.shape))
        win = m > best[w]
        best[w][win], fine[w][win] = m[win], n
    fine[ndimage.gaussian_filter(np.kron(lab > 0, one), 1.1 * up) < .5] = 0
    holes, _ = ndimage.label(fine == 0)  # a small cliff or a trail stub inside one zone (below 0.5 ha): no outline
    for n, sl in enumerate(ndimage.find_objects(holes), 1):
        w = tuple(slice(max(q.start - 1, 0), q.stop + 1) for q in sl)
        hole = holes[w] == n
        around = np.unique(fine[w][ndimage.binary_dilation(hole) & ~hole])
        if hole.sum() * (p.terrain.cell / up) ** 2 < 5000 and len(around) == 1:
            fine[w][hole] = around[0]
    rings = [(q[:, ::-1] - 1 + .5) / up - .5 for n in range(1, len(zones) + 1) for q in find_contours(np.pad(fine == n, 1).astype(float), .5)]
    return fine, [q for q in rings if len(q) > 6 * up]


def _outline(ax, maps):
    for lev, col in ((1, "white"), (-1, "black")):  # a one-cell way is invisible: outline its dilated cells
        m = ndimage.binary_dilation(~np.isnan(maps[lev]), iterations=2)
        if m.any():
            ax.contour(m, levels=[0.5], colors=col, linewidths=0.9, origin="lower")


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


def plot(terrain, base, mod, parts, path, victim="hiker", sarenv=False, relief=True, elapsed=None, search=None,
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
        LightSource,
        ListedColormap,
        Normalize,
    )
    from matplotlib.patches import Circle, Patch
    from matplotlib.patheffects import withStroke
    cb = prior.composite(mod)
    category, start = terrain.category, terrain.start
    rows = 2 + sarenv + 2 * (search is not None)
    fig, ax = plt.subplots(rows, 3, figsize=(16, 5 * rows), layout="compressed")
    circle = terrain.distance_km() <= terrain.koester["radius_km"]  # every colour scale from the circle only
    colors = [COLORS[c] for c in prior.CATEGORIES]  # the engine's SAREnv overlay has the same
    ax[0, 0].imshow(np.ma.masked_where(~circle, category), origin="lower", interpolation="nearest",
                    cmap=ListedColormap(colors), vmin=-0.5, vmax=len(colors) - 0.5)
    ax[0, 0].set_title("Land cover: Koester category", fontsize=9)
    area = np.bincount(category[(cb > 0) | (base > 0)], minlength=len(colors))
    ax[0, 0].legend(handles=[Patch(color=c, label=n) for c, n, k in zip(colors, prior.CATEGORIES, area) if k],
                    loc="center left", bbox_to_anchor=(-0.25, 0.5), fontsize=8, frameon=False)
    z = terrain.elev
    zlo, zhi = z[circle].min(), z[circle].max()
    ls = LightSource(azdeg=315, altdeg=45)  # hillshade under the gist_earth map
    earth = ListedColormap(plt.get_cmap("gist_earth")(np.linspace(0.15, 1, 256)))  # from its steel blue, without the black and navy start
    im = ax[0, 1].imshow(ls.shade(z, earth, blend_mode="soft", vert_exag=2, dx=terrain.cell,
                                  dy=terrain.cell, vmin=zlo, vmax=zhi), origin="lower")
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
              (1 + sarenv, 2, dens(cb), "Product: prior")]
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
    _outline(own[2], mod)
    if search is not None:
        _search_rows(fig, ax[2 + sarenv:], search, circle, plan, plan_name)
    hs = LightSource(315, 45).hillshade(z, vert_exag=2, dx=terrain.cell, dy=terrain.cell)  # the relief, instead of contour lines
    shade = np.zeros(z.shape + (4,))
    shade[..., 3] = np.clip((1 - hs) * 0.35, 0, 1)  # black, darker on the slopes away from the light
    for x in (ax[0, 0], *ax[1:].flat):
        x.imshow(shade, origin="lower", zorder=2)
    tm = np.where(np.isfinite(parts["t"][:H * W]), parts["t"][:H * W], np.nan).reshape(H, W) / 60  # walking time (min)
    r = terrain.koester["radius_km"] * 1000 / terrain.cell
    own[1].contour(tm, levels=[m for m in range(5, 121, 5) if m % 15], colors="k", linewidths=0.15, origin="lower")  # the walking-time isochrones: 5 min thin,
    top = int(np.nanmax(np.where(circle, tm, np.nan)) // 15 * 15)  # the last full 15 min inside the circle
    cs = own[1].contour(tm, levels=range(15, top + 1, 15), colors="k", origin="lower",  # 15 min wider, 30 min 1 px wider again (at 250 dpi)
                          linewidths=[0.4 + 72 / 250 * (m % 30 == 0) for m in range(15, top + 1, 15)])
    if elapsed:  # the farthest a walker can be (Koester p. 78: the theoretical zone, for the containment)
        for x in own[1:3]:
            x.contour(tm, levels=[elapsed * 60], colors="red", linewidths=1.2, origin="lower", zorder=4)
    rings = [q for q in prior.quantiles(victim, terrain.koester["env"], terrain.koester["climate"])[:3] if q * 1000 / terrain.cell < r]
    # a label on every 15 min line in the circle, at least GAP pt apart (their boxes, ~12 x 7 pt) and from the star, the rings, the edge and the grey ground. First the ray from the
    # IPP whose crossings sit furthest apart: where it first reaches each level; a label that would touch one already
    # placed moves along its own line, to the nearest point that clears them all (else the clearest one)
    per = 2.04 * r / 270  # cells per point: the panel is ~270 pt wide at 16 in (ponytail: fixed; read the axes' size if the layout changes)
    GAP = 4
    bw, bh = (12 + GAP) * per, (7 + GAP) * per

    def clear(p, q):  # >= 1: the two boxes are GAP apart
        return max(abs(p[0] - q[0]) / bw, abs(p[1] - q[1]) / bh)

    walked = parts["walked"]  # (H, W): False on the grey ground

    def free(c):  # >= 1: the box clears the star (~14 pt), the dashed rings, the circle's edge and the grey ground by GAP
        dx, dy = c[0] - start[1], c[1] - start[0]
        rho = np.hypot(dx, dy) + 1e-9
        ext = (abs(dx) * bw + abs(dy) * bh) / 2 / rho  # the box's half extent along the radius
        star = max(abs(dx) / ((6 + 7 + GAP) * per), abs(dy) / ((3.5 + 7 + GAP) * per))
        circles = min(abs(rho - R) / ext for R in [q * 1000 / terrain.cell for q in rings] + [r])
        grey = all(walked[int(np.clip(round(c[1] + v), 0, H - 1)), int(np.clip(round(c[0] + u), 0, W - 1))]
                   for u in (-bw / 2, 0, bw / 2) for v in (-bh / 2, 0, bh / 2))
        return min(star, circles) if grey else 0.0

    pts = {m: np.array([v for sg in segs for v in sg[::3] if np.hypot(v[0] - start[1], v[1] - start[0]) < r * 0.95])
           for m, segs in zip(cs.levels, cs.allsegs)}
    pts = {int(m): v for m, v in pts.items() if len(v)}  # the lines shown in the circle
    s = np.arange(0, r * 0.95, 0.5)  # along a ray, in cells
    ray = None  # (score, {level: point})
    for a in np.radians(np.arange(0, 360, 5)):  # from the north, clockwise
        xs, ys = start[1] + s * np.sin(a), start[0] + s * np.cos(a)
        tr = tm[np.clip(ys.round().astype(int), 0, H - 1), np.clip(xs.round().astype(int), 0, W - 1)]
        at = {m: (xs[np.argmax(tr >= m)], ys[np.argmax(tr >= m)]) for m in pts if (tr >= m).any()}
        p = list(at.values())
        score = (len(at), min([clear(u, v) for u in p for v in p if u is not v] + [free(u) for u in p], default=0))
        ray = max(ray, (score, at), key=lambda b: b[0]) if ray else (score, at)
    placed = []
    for m, cand in pts.items():
        want = np.array(ray[1].get(m, cand[np.argmax(cand[:, 1])]))  # its ray crossing, else its northernmost point
        ok = np.array([min([free(c)] + [clear(c, q) for q in placed]) for c in cand])
        if not (ok >= 1).any():  # no spot: try every point of the line, else the clearest one; a label that would still touch another is left out
            cand = np.array([v for sg in cs.allsegs[list(cs.levels).index(m)] for v in sg if np.hypot(v[0] - start[1], v[1] - start[0]) < r * 0.95])
            ok = np.array([min([free(c)] + [clear(c, q) for q in placed]) for c in cand])
            if ok.max() < 0.75:  # 0.75 = the boxes themselves (no GAP) touch
                continue
        c = cand[np.argmin(np.hypot(*(cand - want).T) + 1e9 * (ok < 1))] if (ok >= 1).any() else cand[np.argmax(ok)]
        placed.append(tuple(c))  # centred on the line, upright (top to the north), a thin halo instead of a gap in the line
        own[1].text(*c, f"{m}'", fontsize=6, ha="center", va="center_baseline", zorder=5,
                      path_effects=[withStroke(linewidth=1.5, foreground=(1, 1, 1, 0.7))])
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


def plot_easiest(terrain, path, victim="hiker", blocks=100):
    """The easy directions over the hillshade, as the engine's "Easiest step" overlay (mapengine.sar.easiest_field:
    per k x k cells, about `blocks` a side, the fans of the directions likelier than average (walk.step_fans' p), longer
    where p is higher, from the slope, the cover and the trails; none on impassable ground or where every direction is
    alike), coloured by the speed
    (mapengine.sar.SPEED_STOPS). Drawn in grid units (row 0 at the bottom: SAREnv's south), so no flip is needed."""
    import matplotlib.pyplot as plt
    from mapengine.sar import SPEED_STOPS, easiest_field, fan_polygons
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import LightSource, LinearSegmentedColormap, Normalize
    H, W = terrain.elev.shape
    k = max(1, max(H, W) // blocks)
    polys = fan_polygons(easiest_field(terrain.layers(), terrain.cell, prior.main_category(victim), k), k)  # cell units
    top = SPEED_STOPS[-1][0]
    cmap = LinearSegmentedColormap.from_list("speed", [(s / top, c) for s, c in SPEED_STOPS])
    fig, ax = plt.subplots(figsize=(10, 10), layout="compressed")
    ax.imshow(LightSource(315, 45).hillshade(terrain.elev, vert_exag=2, dx=terrain.cell, dy=terrain.cell),
              cmap="gray", origin="lower", alpha=0.5)
    pc = PolyCollection([q for _, q, _ in polys], array=np.array([v for _, _, v in polys]), cmap=cmap,
                        norm=Normalize(0, top), edgecolors="k", linewidths=0.2)
    ax.add_collection(pc)
    _ipp(ax, terrain.start)
    fig.colorbar(pc, ax=ax, shrink=0.7, label="speed in the easy directions (km/h)")
    ax.set_title(f"Likely directions ({victim}), per {k} x {k} cells", fontsize=9)
    ax.set_axis_off()
    save(fig, path, 150)
