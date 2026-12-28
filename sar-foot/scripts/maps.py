"""The map book of a search: seven A3 sheets at an exact scale. Each has the OSM layers that its theme needs, and pale ground outside the search circle.

    python scripts/maps.py [--dataset DIR] [--victim hiker] [--teams 4] [--hours 4]      # default: Chegul

1 features (Koester's find-location categories, the places to check), 2 the satellite image (Esri Clarity), 3 altitude difference from the IPP,
4 the fastest step into each cell (walking speed), 5 the POA that the planners use (sarfoot.prior) with the walking-time isochrones, 6 the search partitions (zones, lines and points),
7 the options of the coordinator: the routes of up to four plans, the find against the team-hours off the trails. The maps show the cells of the model as they are: the exact legend colours, no
hillshade; the tables count the same cells. Only the partitions and the impassable hatch have 45 degree edges in place of steps (diagonal, tidy). Every raster has at least DPI. Writes OUT/maps.pdf.
"""
import argparse
import copy
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import shapely
from mapengine import cache, dem, osm, sar, walk, ways
from mapengine.sar import (
    COLORS,
    OVERLAYS,
    TRAIL,
    _speed_rgb,
)
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as Outline
from matplotlib.patheffects import withStroke
from rasterio.warp import transform_bounds
from scipy import ndimage

from sarfoot import ALGOS, Problem, from_sarenv, prior
from sarfoot.algos.nsga2 import caps, nsga2, off_trail, off_trail_h
from sarfoot.cli import DEFAULT, OUT
from sarfoot.plots import outlines, patch, save, zone_labels, zone_polygons
from sarfoot.terrain import CUTS, PLAN_F, coarsen

plt.rcParams.update({"font.family": ["Open Sans", "DejaVu Sans"], "font.size": 8, "text.color": "#323232"})
MM = 1 / 25.4
INK, GREY, RED = "#323232", "#6e6e6e", "#c8102e"
COLORS = {**COLORS, "linear": "#d9620c"}  # the map book only: orange reads better than the engine's brown
PLACES = {"hut": ("s", "#ffd400"), "shelter": ("p", "#ffffff"), "lookout": ("^", "#00a5d5"), "cave": ("D", "#e05fbd"), "well": ("o", "#4fc04a")}
SCALES = (5000, 10000, 15000, 20000, 24000, 25000, 30000, 40000, 50000, 75000, 100000, 200000)
MARGIN = 19  # mm: around the map and around the side panel
SIDE = 297 - 2 * MARGIN  # mm: the largest map
DPI = 300  # every raster of every sheet: at least this, in whole pixels per cell (base.up)
BASE = frozenset({"contour", "water", "building", "power", "path", "road", "rail"})  # the layers of topo()
HEAT = ["#fbfaf5", "#fff3c4", "#fee08b", "#fdc15f", "#fb9a3c", "#f26b2a", "#dc3a1e", "#b3121f", "#7a0a22"]  # pale to dark: low values let the map show


def heat(n):
    return [LinearSegmentedColormap.from_list("heat", HEAT)(x) for x in np.linspace(0, 1, n)]


def halo(w=2.0, c="white"):
    return [withStroke(linewidth=w, foreground=c)]


class Base:
    """The data that every sheet shares, in metres on the terrain's grid."""

    def __init__(self, t):
        self.t = t
        x0, y0, x1, y1 = self.b = t.bounds
        self.inside = t.distance_km() <= t.koester["radius_km"]
        side = max(x1 - x0, y1 - y0)
        self.scale = next(s for s in SCALES if side * 1000 / s <= SIDE)
        self.up = int(np.ceil(t.cell * 1000 / self.scale / 25.4 * DPI))  # image pixels per cell
        self.z = t.elev
        self.x = x0 + (np.arange(t.elev.shape[1]) + .5) * t.cell
        self.y = y0 + (np.arange(t.elev.shape[0]) + .5) * t.cell
        els = ways.fetch(t.bounds, t.crs)
        box = shapely.box(*t.bounds)
        self.geoms = [(tags, g.simplify(.5)) for _, tags, g in ways._geoms(els, t.crs) if g.intersects(box)]  # 0.5 m: 0.02 mm on the map
        self.names = self._names(els)

    def _names(self, els):
        """[(rank, x, y, name, kind)]: peaks, places and huts, the most important first."""
        from pyproj import Transformer
        w, s, e, n = transform_bounds(self.t.crs, "EPSG:4326", *self.b)
        try:
            extra = osm.fetch_bbox(s, w, n, e, {"tourism", "place"})["elements"]
        except (OSError, RuntimeError):  # no network: the map has fewer names
            extra = []
        to = Transformer.from_crs("EPSG:4326", self.t.crs, always_xy=True).transform
        rank = {"town": 0, "village": 0, "peak": 1, "hamlet": 2, "alpine_hut": 2, "saddle": 3, "locality": 4}
        out = {}
        for q in [*els, *extra]:
            g = q.get("tags") or {}
            kind = next((g[k] for k in ("natural", "place", "tourism") if g.get(k) in rank), None)
            if q["type"] == "node" and kind and g.get("name"):
                x, y = to(q["lon"], q["lat"])
                ele = f"\n{float(g['ele']):.0f} m" if kind in ("peak", "saddle") and g.get("ele", "").replace(".", "", 1).isdigit() else ""
                out.setdefault(g["name"], (rank[kind], x, y, g["name"] + ele, kind))
        return sorted(out.values())

    def within(self, x, y):
        """In the search circle."""
        ix, iy = self.t.koester["ipp_xy"]
        return np.hypot(x - ix, y - iy) <= self.t.koester["radius_km"] * 1000

    def lines(self, test):
        """The ways that pass test(tags); a closed one (a polygon: a loop trail, a roundabout) as its outline."""
        return [np.array((g if g.geom_type == "LineString" else g.exterior).coords) for tags, g in self.geoms if test(tags)]


def contour(ax, base, z, **kw):
    """ax.contour, cut to the window of the sheet and without the points that move a line by less than 0.03 mm on the map: a small PDF."""
    c, box = ax.contour(base.x, base.y, z, **kw), shapely.box(*base.b)
    paths = []
    for path in c.get_paths():
        g = shapely.MultiLineString([q for q in path.to_polygons(closed_only=False) if len(q) > 1])
        parts = shapely.get_parts(shapely.line_merge(shapely.intersection(g, box)))
        parts = [Outline(q.coords) for q in shapely.simplify(parts, .03e-3 * base.scale) if q.geom_type == "LineString"]
        paths.append(Outline.make_compound_path(*parts) if parts else Outline(np.empty((0, 2))))
    c.set_paths(paths)
    return c


def topo(ax, base, strong, show):
    """The OSM base: the layers in show (BASE)."""
    def draw(xy, c, lw, z, **kw):
        ax.add_collection(LineCollection(xy, colors=c, linewidths=lw, zorder=z, **{"capstyle": "round", "joinstyle": "round", **kw}))

    if "contour" in show:
        top = np.arange(np.floor(base.z.min() / 100) * 100, base.z.max() + 100, 100)
        minor = np.setdiff1d(np.arange(top[0], top[-1], 20), top)
        contour(ax, base, base.z, levels=minor, colors="#8a6d4b", linewidths=.18, alpha=.55, zorder=1)
        if strong:
            contour(ax, base, base.z, levels=top, colors="#8a6d4b", linewidths=.3, alpha=.7, zorder=1)
        else:
            c = contour(ax, base, base.z, levels=top, colors="#8a6d4b", linewidths=.45, alpha=.8, zorder=1)
            for q in ax.clabel(c, fontsize=5, fmt="%d", inline_spacing=2):
                q.set(color="#6b5236", path_effects=halo(1.2), zorder=1.1)
    if "water" in show:
        lakes = [np.array(g.exterior.coords) for tags, g in base.geoms if g.geom_type == "Polygon" and tags.get("natural") == "water"]
        ax.add_collection(PolyCollection(lakes, facecolors="#a9d3f0", edgecolors="#5b9fcf", linewidths=.3, zorder=1.2))
        for kinds, lw in ((("ditch", "drain"), .8), (("stream",), 1.4), (("river", "canal"), 2.6)):  # the water lines of the model (CUTS)
            draw(base.lines(lambda g, kinds=kinds: g.get("waterway") in kinds and CUTS(g)), "#4f9fd6", lw, 1.3)
    if "building" in show:
        homes = [np.array(g.exterior.coords) for tags, g in base.geoms if g.geom_type == "Polygon" and "building" in tags]
        ax.add_collection(PolyCollection(homes, facecolors="#b4b4b4", edgecolors="none", zorder=1.4))
    if "power" in show:
        draw(base.lines(lambda g: g.get("power") == "line"), "#7d7d7d", .4, 1.5, linestyles=[(0, (8, 2, 1, 2))], capstyle="butt")
    open_ = lambda g: g.get("tunnel") != "yes"
    if "path" in show:
        walk_ = base.lines(lambda g: g.get("highway") in TRAIL - {"track"} and open_(g))
        draw(walk_, "white", 1.3, 1.6, alpha=.6)
        draw(walk_, "#77706a", .55, 1.7, linestyles=[(0, (3.5, 1.6))], capstyle="butt")
        track = base.lines(lambda g: g.get("highway") == "track" and open_(g))
        draw(track, "white", 1.6, 1.6, alpha=.6)
        draw(track, "#77706a", .75, 1.7)
    for kinds, lw in ((("service", "unclassified", "residential", "living_street", "pedestrian"), 1.0),
                      (("tertiary", "secondary", "tertiary_link", "secondary_link"), 1.7),
                      (("primary", "trunk", "motorway", "primary_link", "trunk_link", "motorway_link"), 2.4)):
        q = base.lines(lambda g, kinds=kinds: g.get("highway") in kinds and open_(g))
        if "road" in show:
            draw(q, "#a8a8a8", lw + .6, 1.8 + lw / 10)
            draw(q, "white", lw, 1.85 + lw / 10)
    if "rail" in show:
        draw(base.lines(lambda g: g.get("railway") == "rail" and open_(g)), "#444444", 1.1, 2.2)


def rings(t):
    """[(share of the finds in %, km)]: Koester's distances in the search circle."""
    return [(share, q) for q, share in zip(prior.quantiles(victim, t.koester["env"], t.koester["climate"]), (25, 50, 75, 95)) if q <= t.koester["radius_km"] + 1e-6]


def sheet(base, no, title, sub, colour, strong=False, show=BASE, photo=False):
    """A sheet: the frame at an exact scale, the ground (colour: an RGB image), the OSM
    base, a white wash outside the search circle and the side panel. strong: no numbers on the contours (the theme has its own lines);
    show: see topo(); photo: a picture, without the base.
    Returns (fig, map axes, panel axes in mm, the label boxes)."""
    t, (x0, y0, x1, y1) = base.t, base.b
    fig = plt.figure(figsize=(420 * MM, 297 * MM), facecolor="white")
    scale = base.scale
    w, h = (x1 - x0) * 1000 / scale, (y1 - y0) * 1000 / scale
    left, low = MARGIN + (SIDE - w) / 2, (297 - h) / 2
    ax = fig.add_axes([left / 420, low / 297, w / 420, h / 297])
    ax.imshow(colour if photo else (colour * 255).round().astype(np.uint8), extent=(x0, x1, y0, y1), origin="lower", interpolation="none", zorder=0)
    ax.set(xlim=(x0, x1), ylim=(y0, y1))
    ax.autoscale(False)

    if not photo:
        topo(ax, base, strong, show)
    ix, iy = t.koester["ipp_xy"]
    u = np.linspace(0, -2 * np.pi, 361)  # clockwise: a hole in the box
    hole = np.column_stack([ix + t.koester["radius_km"] * 1000 * np.cos(u), iy + t.koester["radius_km"] * 1000 * np.sin(u)])
    box = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    wash = Outline.make_compound_path(Outline(box, closed=True), Outline(hole, closed=True))
    ax.add_patch(PathPatch(wash, fc="white", ec="none", alpha=.78, zorder=4.9))
    taken, mm = [], scale / 1000  # m per mm
    for _, q in rings(t):
        ax.add_patch(plt.Circle((ix, iy), q * 1000, fill=False, ec="white", lw=2.2, alpha=.8, zorder=5))
        ax.add_patch(plt.Circle((ix, iy), q * 1000, fill=False, ec=INK, lw=.9, ls=(0, (7, 3)), zorder=5.1))
    ax.plot(ix, iy, "*", ms=17, color=RED, mec="white", mew=1.1, zorder=12)
    taken += [(ix - 3.6 * mm, iy - 3.6 * mm, ix + 3.6 * mm, iy + 3.6 * mm)]
    unit = 1 if mm >= 20 else .5  # km: the grid and the scale bar
    ax.xaxis.set_major_locator(plt.MultipleLocator(1000 * unit)), ax.yaxis.set_major_locator(plt.MultipleLocator(1000 * unit))
    for a in (ax.xaxis, ax.yaxis):
        a.set_major_formatter(lambda v, _: f"{v / 1000:g}")
    ax.tick_params(labelsize=6, colors=GREY, length=3, width=.5, top=True, right=True, labeltop=False)
    plt.setp(ax.get_yticklabels(), rotation=90, va="center")
    ax.grid(color="#3a5f8a", lw=.25, alpha=.35, zorder=1.05), ax.set_axisbelow(False)
    ax.spines[:].set(color=INK, linewidth=.8)

    wide = (420 - 3 * MARGIN - SIDE) / 112  # mm per x unit: the panel is x 6 to 118, y is in mm
    side_ax = fig.add_axes([(2 * MARGIN + SIDE - 6 * wide) / 420, 0, 124 * wide / 420, 1])
    side_ax.set(xlim=(0, 124), ylim=(0, 297))
    side_ax.set_axis_off()
    side_ax.text(6, 297 - MARGIN, title, fontsize=21, fontweight="bold", va="top", color="#1b1b1b")
    side_ax.text(6, 266, sub, fontsize=9.5, va="top", color=GREY, linespacing=1.45)
    side_ax.plot([6, 118], [250, 250], color=RED, lw=1.6)
    # the scale bar, the north arrow and the sources
    unit = unit if 2e6 * unit / scale <= 90 else unit / 2  # the bar stays clear of the north arrow
    km = 1e6 / scale * unit / wide
    for i in range(4):
        side_ax.add_patch(plt.Rectangle((6 + i * km / 2, 43), km / 2, 1.5, fc=INK if i % 2 == 0 else "white", ec=INK, lw=.6))
    for i in (0, 1, 2):
        side_ax.text(6 + i * km, 46, f"{i * unit:g}" + (" km" if i == 2 else ""), ha="center", fontsize=7)
    side_ax.text(6, 40.5, f"1:{scale:,}".replace(",", " ") + " on A3", fontsize=7.5, va="top", fontweight="bold")
    side_ax.annotate("", (115, 53), (115, 42), arrowprops=dict(arrowstyle="-|>,head_width=.35,head_length=.7", color=INK, lw=1.4))
    side_ax.text(115, 54, "N", ha="center", fontsize=10, fontweight="bold")
    side_ax.text(6, MARGIN, f"Grid: {t.crs}, km. {'' if photo or 'contour' not in show else 'Contours: 20 m. '}Victim: {victim}. Sheet {no} of 7.\nMap data © OpenStreetMap contributors; cover: ESA WorldCover;\n"
                 "elevation: Mapterhorn, Copernicus GLO-30.\nDistances and find shares: Koester (2008), Jacobs (2015).", fontsize=6.3, color=GREY, va="bottom", linespacing=1.5)
    return fig, ax, side_ax, taken


def put(ax, taken, x, y, text, size, tries=((0, 0),), pad=.3, box=None, leader=False, **kw):
    """The text at the first free place near (x, y), offsets and pad in mm; leader: with a line to (x, y). False if there is none."""
    mm = (ax.get_xlim()[1] - ax.get_xlim()[0]) / (ax.get_position().width * 420)
    rows, pad = text.split("\n"), pad * mm
    w, h = max(map(len, rows)) * size * .20 * mm, len(rows) * size * .43 * mm
    for dx, dy in tries:
        q = (x + dx * mm - w / 2 - pad, y + dy * mm - h / 2 - pad, x + dx * mm + w / 2 + pad, y + dy * mm + h / 2 + pad)
        if q[0] > ax.get_xlim()[0] and q[2] < ax.get_xlim()[1] and q[1] > ax.get_ylim()[0] and q[3] < ax.get_ylim()[1] \
                and not any(q[0] < b[2] and b[0] < q[2] and q[1] < b[3] and b[1] < q[3] for b in taken):
            taken.append(q)
            if leader:
                ax.plot([x, x + dx * mm], [y, y + dy * mm], color=INK, lw=.7, zorder=8.5, path_effects=halo(1.8))
            ax.text(x + dx * mm, y + dy * mm, text, fontsize=size, ha="center", va="center", linespacing=1.05,
                    **({"bbox": box} if box else {"path_effects": halo()}), **{"zorder": 10, **kw})
            return True
    return False


def names(base, ax, taken):
    for rank, x, y, text, kind in base.names:
        if base.within(x, y):
            style = {"town": (10, "bold", INK), "village": (9, "bold", INK), "hamlet": (7.5, "normal", INK), "peak": (7, "bold", "#5a3a1a"),
                     "saddle": (6.3, "normal", "#5a3a1a"), "alpine_hut": (7, "normal", INK)}.get(kind, (6.3, "normal", GREY))
            peak = kind == "peak"
            if put(ax, taken, x, y, text, style[0], ((0, 4), (0, -4), (9, 0), (-9, 0)) if peak else ((0, 0), (0, 3), (0, -3)),
                   fontweight=style[1], color=style[2], zorder=9) and peak:
                ax.plot(x, y, "^", ms=4, color="#5a3a1a", mec="white", mew=.5, zorder=9)


def heading(p, y, text):
    p.text(6, y, text, fontsize=9.5, fontweight="bold", va="top", color="#1b1b1b")
    return y - 7


def ramp(p, y, colours, ticks, note=""):
    """A classed legend: a row of boxes with the class limits below. Returns the next y."""
    w = 112 / len(colours)
    for i, c in enumerate(colours):
        p.add_patch(plt.Rectangle((6 + i * w, y - 5), w, 5, fc=c, ec="white", lw=.5))
    for i, s in enumerate(ticks):
        p.text(6 + i * w, y - 6.2, s, fontsize=6.8, ha={0: "left", len(colours): "right"}.get(i, "center"), va="top")
    p.text(6, y - 11.5, note, fontsize=7, va="top", color=GREY, linespacing=1.4)
    return y - 13 - 4 * (note.count("\n") + 1)


def table(p, y, head, rows, xs, size=7.3, step=4.9):
    """xs: (x, alignment) per column."""
    for (x, ha), s in zip(xs, head):
        p.text(x, y, s, fontsize=size, ha=ha, va="top", fontweight="bold")
    p.plot([6, 118], [y - 4.3] * 2, color=INK, lw=.6)
    for i, r in enumerate(rows, 1):
        for (x, ha), s in zip(xs, r):
            p.text(x, y - i * step - .8, s, fontsize=size, ha=ha, va="top")
        p.plot([6, 118], [y - (i + 1) * step + .1] * 2, color="#d9d9d9", lw=.4)
    return y - (len(rows) + 1) * step - 5


def legend(p, y, items, ncol=2, size=7.8):
    q = p.legend(handles=items, loc="upper left", bbox_to_anchor=(6, y), bbox_transform=p.transData, ncol=ncol, frameon=False,
                 fontsize=size, handlelength=2.2, columnspacing=1.6, labelspacing=.75, borderaxespad=0, borderpad=0)
    p.add_artist(q)


FAR = [(r * np.cos(u), r * np.sin(u)) for r in (6, 8, 10, 13, 16) for u in np.linspace(0, 2 * np.pi, 16, endpoint=False)]  # mm


def key(*what):
    """The legend entries of the base map."""
    all_ = {"path": Line2D([], [], color="#77706a", lw=.8, ls=(0, (3.5, 1.6)), label="path"),
            "track": Line2D([], [], color="#77706a", lw=1.1, label="track"),
            "road": Patch(fc="white", ec="#a8a8a8", lw=.8, label="road"),
            "stream": Line2D([], [], color="#4f9fd6", lw=1.4, label="stream"),
            "rail": Line2D([], [], color="#444444", lw=1.8, label="railway"),
            "rings": Line2D([], [], color=INK, lw=.9, ls=(0, (7, 3)), label="Koester's distances"),
            "ipp": Line2D([], [], marker="*", ls="", ms=11, color=RED, mec="white", label="IPP")}
    return [all_[k] for k in what]


def big(a, up):
    return np.kron(a, np.ones((up, up), a.dtype))


def paint(k, colours, up):
    """The class image k (0: none) as RGB, up pixels per cell."""
    return np.array([(1, 1, 1), *map(to_rgb, colours)], np.float32)[big(k, up)]


def stripes(shape, share):
    """Diagonal stripes, 1.1 mm apart on the sheet; share: the dark part of each."""
    r, c = np.indices(shape)
    period = round(1.1 / 25.4 * DPI)
    return (r + c) % period < round(share * period)


CLARITY = "https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"  # as engine/js/catalog.js


def imagery(t, dpi, scale):
    """Esri World Imagery (Clarity) on the terrain's box, row 0 south: (H, W, 3) uint8. The tiles stay in the engine's cache."""
    from concurrent.futures import ThreadPoolExecutor

    from PIL import Image
    from rasterio.transform import from_bounds, from_origin
    from rasterio.warp import Resampling, reproject
    half, (x0, y0, x1, y1) = 20037508.342789244, t.bounds
    w, s, e, n = transform_bounds(t.crs, "EPSG:3857", x0, y0, x1, y1)
    lat = np.radians(transform_bounds(t.crs, "EPSG:4326", x0, y0, x1, y1)[1])
    res = scale * .0254 / dpi  # m per printed dot
    z = min(18, int(np.ceil(np.log2(2 * half * np.cos(lat) / 256 / res))))
    size = 2 * half / 2 ** z
    xs, ys = range(int((w + half) // size), int((e + half) // size) + 1), range(int((half - n) // size), int((half - s) // size) + 1)

    def tile(q):
        x, y = q
        path = cache.CACHE_ROOT / "imagery" / "clarity" / str(z) / str(x) / f"{y}.jpg"
        return np.asarray(Image.open(dem.http_get(CLARITY.format(z=z, x=x, y=y), path, types=("jpeg",)) or path).convert("RGB"))

    where = [(x, y) for y in ys for x in xs]
    with ThreadPoolExecutor(8) as ex:
        tiles = list(ex.map(tile, where))
    big_ = np.concatenate([np.concatenate(tiles[i:i + len(xs)], 1) for i in range(0, len(tiles), len(xs))]).transpose(2, 0, 1)
    W, H = round((x1 - x0) / res), round((y1 - y0) / res)
    out = np.zeros((3, H, W), np.uint8)
    reproject(big_, out, src_transform=from_origin(xs[0] * size - half, half - ys[0] * size, size / 256, size / 256), src_crs="EPSG:3857",
              dst_transform=from_bounds(x0, y0, x1, y1, W, H), dst_crs=t.crs, resampling=Resampling.cubic)
    return out[:, ::-1].transpose(1, 2, 0)


def satellite(base):
    t = base.t
    fig, ax, p, taken = sheet(base, 2, "Satellite image", "Esri World Imagery (Clarity): the ground as it looks from above.", imagery(t, base.up * base.scale * .0254 / t.cell, base.scale), photo=True)
    names(base, ax, taken)
    ix, iy = t.koester["ipp_xy"]
    lon, lat = t.to_wgs84([t.start[0]], [t.start[1]])
    y = heading(p, 244, "The search")
    y = table(p, y, ("IPP", ""), [("latitude, longitude", f"{lat[0]:.5f}, {lon[0]:.5f}"), (f"{t.crs} (m)", f"{ix:.0f} E, {iy:.0f} N"), ("altitude", f"{t.elev[t.start]:.0f} m"),
                                  ("victim", victim), ("circle", f"{t.koester['radius_km']:g} km, {base.inside.sum() * t.cell ** 2 / 1e6:.1f} km²"),
                                  ("finds outside the circle", f"{t.row:.0%}")], ((6, "left"), (118, "right")))
    y = heading(p, y - 2, "The sheets")
    for i, text in enumerate(("Features: Koester's categories, the places to check", "Satellite image", "Altitude from the IPP", "Fastest step: the walking speed into each cell",
                              "POA and walking time", "Search partitions: zones, lines and points"), 1):
        p.text(6, y - 5.2 * (i - 1), str(i), fontsize=8, fontweight="bold", va="top", color=RED)
        p.text(12, y - 5.2 * (i - 1), text, fontsize=8, va="top")
    legend(p, y - 43, key("rings", "ipp"), 2)
    p.text(6, y - 50, "The date of the image is not known: check new roads, cuts and buildings.\nImage: Esri, Vantor, Earthstar Geographics, IGN, and the GIS User Community.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    return fig


ELLIPSE = np.array([[0, 0, 1, 0, 0], [1, 1, 1, 1, 1], [1, 1, 1, 1, 1], [1, 1, 1, 1, 1], [0, 0, 1, 0, 0]], bool)  # as OpenCV's 5 x 5 ellipse


def tidy(mask):
    """A closing (5 x 5 ellipse), then an opening (3 x 3 ellipse): no small gaps and no specks in the impassable ground, for a calmer map."""
    closed = ndimage.binary_closing(np.pad(mask, 4, mode="edge"), ELLIPSE)
    opened = ndimage.binary_opening(closed, ndimage.generate_binary_structure(2, 1))  # a cross: OpenCV's 3 x 3 ellipse
    return opened[4:-4, 4:-4] | mask  # never less than the impassable ground: thin strips stay


def diagonal(a, up):
    """The classes of a, up pixels per cell, with a staircase as a 45 degree edge, as outlines(): a cell loses the
    corner where its two side neighbours and its diagonal neighbour have one other class."""
    o = (np.arange(up) + .5) / up - .5  # from the cell centre
    out, q, (H, W) = big(a, up), np.pad(a, 1, mode="edge"), a.shape
    for sy in (-1, 1):
        for sx in (-1, 1):
            h, v, d = (q[1 + i:H + 1 + i, 1 + j:W + 1 + j] for i, j in ((0, sx), (sy, 0), (sy, sx)))
            corner = (np.sign(o)[:, None] == sy) & (np.sign(o)[None] == sx) & (np.abs(o)[:, None] + np.abs(o)[None] > .5)
            cut = np.kron((h == v) & (h == d) & (h != a), corner)
            out[cut] = big(h, up)[cut]
    return out


def hatch(img, where, share=.25, dark=.45):
    """Impassable ground on an RGB image: a hatch, 1 mm. share, dark: the width and the grey of its stripes."""
    img[where] = .90
    img[where & stripes(where.shape, share)] = dark


ARROW = 10  # mm between the direction arrows of sheet 4


def arrows(ax, base):
    """The easy directions of a person per block (sar.easiest_field): one arrow each from the block's centre, its length
    and its opacity the walking speed that way; where there is only one, a red one. Returns their legend entries."""
    t = base.t
    k = max(1, round(ARROW * base.scale / 1000 / t.cell))
    two, one = [], []
    for (i, j), fans in sar.easiest_field(t.layers(), t.cell, k=k).items():
        r, c = i * k + k // 2, j * k + k // 2
        if base.inside[r, c]:
            for a, v, p in fans:
                q, kmh = np.average(a, weights=p - 1), 3.6 * np.average(v, weights=p - 1)
                (one if len(fans) == 1 else two).append((base.x[c], base.y[r], kmh * np.cos(q), kmh * np.sin(q)))
    size = k * t.cell  # m
    for marks, c in ((two, "#14213d"), (one, RED)):
        if not marks:  # quiver fails on empty arrays
            continue
        x, y, u, v = np.array(marks).T  # 5 km/h: half a block, so neighbours stay apart
        ax.quiver(x, y, u, v, angles="xy", scale_units="xy", scale=5 / (.5 * size), units="width", width=.0018, pivot="tail",
                  alpha=np.clip(np.hypot(u, v) / 5, .25, 1), headwidth=4, headlength=4, headaxislength=3.5, color=c, edgecolor="white", linewidth=.35, zorder=6)
    return [Line2D([], [], marker=mk, ls="", ms=13, color=c, mew=0, label=name)
            for mk, c, name in ((r"$\leftrightarrow$", "#14213d", "the easy ways from here\n(longer, darker: faster)"), (r"$\rightarrow$", RED, "only one easy way"))]


def fastest(base, m):
    """The walking speed of the best step into each cell, on the full grid: the walk model of a person, without a team's pace."""
    t = base.t
    n = m.size
    G = t.graph().tocoo()
    ok = (G.row < n) & (G.col < n)  # the ground: no bridges and tunnels
    v = 3.6 * t.speed_in(G, ok)
    blocked = walk.impassable(t.layers(), t.cell)
    lim = np.array([0, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6])
    colours = list(_speed_rgb((lim[:-1] + lim[1:]) / 2 / 3.6) / 255)  # the engine's speed colours, at the middle of each class
    k = np.where(v > 0, np.clip(np.digitize(v, lim), 1, len(lim) - 1), 0)
    img = paint(k, colours, base.up)
    hatch(img, big(v == 0, base.up), .55, .2)
    steep = big(blocked & (v > 0), base.up)
    img[steep & stripes(steep.shape, .25)] *= .5  # the speed is along the slope
    fig, ax, p, _ = sheet(base, 4, "Fastest step", f"The walking speed into each {t.cell:.0f} m cell, from its best neighbour.\nDark blue is slow. The arrows: the easy directions.",
                              img, strong=True, show={"contour"})
    y = heading(p, 244, "Fastest step into the cell (km/h)")
    y = ramp(p, y, colours, [*(f"{x:g}" for x in lim[:-1]), "more"], "From the slope, the cover and the trails (Tobler), for a hiker. It is the best\ndirection, often downhill: the opposite direction can be slower.")
    y = heading(p, y - 4, "Ground and probability by speed, in the circle")
    ins, rows = base.inside, []
    for q in range(len(lim) - 1, -1, -1):
        s = ins & (k == q)
        on = (s & (t.trail > 0)).sum() / max(s.sum(), 1)
        rows.append(((f"over {lim[q - 1]:g} km/h" if q == len(lim) - 1 else f"{lim[q - 1]:g} to {lim[q]:g} km/h") if q else "no step into it", f"{s.sum() * t.cell ** 2 / 1e6:.1f}", f"{s.sum() / ins.sum():.0%}", f"{on:.0%}", f"{m[s].sum():.1%}"))
    y = table(p, y, ("fastest step", "km²", "ground", "on trails", "POA"), rows, ((6, "left"), (50, "right"), (72, "right"), (96, "right"), (118, "right")))
    off = ins & (v > 0) & (t.trail == 0)
    p.text(6, y + 2, f"Median: {np.median(v[ins & (t.trail > 0)]):.1f} km/h on the trails, {np.median(v[off]):.1f} km/h off them.", fontsize=7.8, va="top", fontweight="bold")
    p.text(6, y - 3, "A team that searches off the trails is slower: the planners use 0.40 x Tobler's speed there.\nA path or a road is one cell wide, mostly a thin pale line.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    y = heading(p, y - 14, "Base map")
    legend(p, y, [*key("rings", "ipp"), Patch(fc=".9", ec=".2", hatch="/////", hatch_linewidth=2.2, lw=0, label="no step into it"),
                  Patch(fc=colours[5], ec="#5a6468", hatch="/////", lw=0, label="too steep to climb straight:\nthe speed along the slope"), *arrows(ax, base)], 2)
    return fig


def overlays(ax, base, taken, z=2):
    """The OSM features of Koester's categories and the places to check. Returns their legend entries."""
    t = base.t
    is_ = dict(OVERLAYS)  # the tests of the model
    ix, iy = t.koester["ipp_xy"]
    circle = shapely.Point(ix, iy).buffer(t.koester["radius_km"] * 1000, 64)
    items = []
    for what, cat, test, lw, ls in (("canal, ditch", "water", lambda g: True, .9, "-"), ("stream", "drainage", lambda g: True, .9, "-"),
                                    ("path", "linear", lambda g: g.get("highway") in TRAIL - {"track"}, .7, (0, (3, 1.2))),
                                    ("track", "linear", lambda g: g.get("highway") == "track", .9, "-"),
                                    ("railway", "linear", lambda g: "highway" not in g and "railway" in g, 1.8, "-"),
                                    ("power line", "linear", lambda g: not g.keys() & {"highway", "railway"} and g.get("power") == "line", .6, (0, (8, 2, 1, 2))),
                                    ("pipeline", "linear", lambda g: not g.keys() & {"highway", "railway", "power"}, .8, (0, (1, 1.5))),
                                    ("road", "road", lambda g: True, 1.1, "-")):
        q = base.lines(lambda g, cat=cat, test=test: is_[cat](g) and test(g))
        km = shapely.length(shapely.intersection([shapely.LineString(x) for x in q], circle)).sum() / 1000 if q else 0
        if km:
            c = "#1f8fcf" if cat == "drainage" else COLORS[cat]  # darker than its cells
            ax.add_collection(LineCollection(q, colors=c, linewidths=lw, linestyles=[ls], capstyle="butt", joinstyle="round", zorder=z))
            items.append(Line2D([], [], color=c, lw=lw * 1.3, ls=ls, label=f"{what}, {km:.1f} km"))
    homes = [g for tags, g in base.geoms if g.geom_type == "Polygon" and is_["structure"](tags)]
    ax.add_collection(PolyCollection([np.array(g.exterior.coords) for g in homes], facecolors=COLORS["structure"], edgecolors="none", zorder=z + .1))
    items.append(Patch(fc=COLORS["structure"], label=f"structure, {shapely.intersects(homes, circle).sum()}"))
    for kind, (mk, c) in PLACES.items():
        r, q = np.divmod([i for i, x in t.points if x == kind] or np.zeros(0, int), t.elev.shape[1])
        ok = base.inside[r, q]
        r, q = r[ok], q[ok]
        ax.scatter(base.x[q], base.y[r], s=26, marker=mk, c=c, edgecolors="k", linewidths=.6, zorder=8)
        d = 1.4 * base.scale / 1000
        taken += [(x - d, y - d, x + d, y + d) for x, y in zip(base.x[q], base.y[r])]
    places = [Line2D([], [], marker=mk, ls="", ms=6, color=c, mec="k", mew=.6, label=f"{k} ({n})") for k, (mk, c) in PLACES.items()
              if (n := sum(x == k and base.inside.flat[i] for i, x in t.points))]
    return items, places


def features(base, m):
    t = base.t
    pale = {c: tuple(.35 * np.array(to_rgb(COLORS[c])) + .65) for c in prior.CATEGORIES}
    fig, ax, p, taken = sheet(base, 1, "Features", "The ground as Koester classes it: where lost persons are found,\nand the places that a team must check.",
                              paint(t.category + 1, list(pale.values()), base.up), show={"contour"})
    items, places = overlays(ax, base, taken)
    names(base, ax, taken)
    y = heading(p, 244, "Find location")
    ground, find = np.bincount(t.category[base.inside], minlength=10) / base.inside.sum(), prior.category_mass(t, m)
    rows = [("", c, f"{ground[i]:.0%}", f"{find[i]:.0%}", f"×{find[i] / ground[i]:.1f}") for i, c in sorted(enumerate(prior.CATEGORIES), key=lambda q: -find[q[0]]) if ground[i] > 0]
    for i, r in enumerate(rows, 1):
        p.add_patch(plt.Rectangle((6, y - i * 4.9 - 3.6), 6, 3, fc=pale[r[1]], ec=GREY, lw=.3))
    y = table(p, y, ("", "category", "ground", "finds (POA)", "density"), rows, ((6, "left"), (15, "left"), (68, "right"), (95, "right"), (118, "right")))
    p.text(6, y + 2, "The pale cells are the model: each cell within 15 m of a feature has its category.\nDrainage is also convergent ground, road is also built-up ground (land cover).\nDensity: the share of the finds over the share of the ground.",
           fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    y = heading(p, y - 14, "Places to check")
    ring = [Line2D([], [], color=INK, lw=.9, ls=(0, (7, 3)), label=f"{share} % of finds: {q:g} km") for share, q in rings(t)]
    legend(p, y, [*places, *ring], 3)
    y = heading(p, y - 16, "The features themselves (OpenStreetMap), in the circle")
    legend(p, y, [*items, *key("ipp")], 3, 7.2)
    return fig


def altitude(base, m):
    t = base.t
    h0 = float(t.elev[t.start])
    dh = base.z - h0
    lo, hi = dh[base.inside].min(), dh[base.inside].max()
    step = 100 if hi - lo <= 1800 else 200  # m: one colour per class
    lim = np.arange(np.floor(lo / step), np.floor(hi / step) + 2).astype(int) * step
    below, above = (lim < 0).sum(), (lim > 0).sum()
    colours = [*plt.get_cmap("BrBG")(np.linspace(.91, .55, below)), *plt.get_cmap("BrBG")(np.linspace(.42, .10, above))]  # reversed: brown is high
    colours = [tuple(.5 * np.array(to_rgb(c)) + .5) for c in colours]  # faint: the features show on it
    blue = tuple(.5 * np.array(to_rgb(COLORS["water"])) + .5)
    img = paint(np.clip(np.digitize(dh, lim), 1, len(colours)), colours, base.up)
    img[big(t.category == prior.CATEGORIES.index("water"), base.up)] = blue  # the water of the model, as on sheet 1
    fig, ax, p, taken = sheet(base, 3, "Altitude from the IPP", f"The height of the ground above or below the IPP ({h0:.0f} m).\nBlue-green is lower, brown is higher.", img, show=())
    d = np.where(base.inside, dh, np.nan)
    tens = np.arange(lim[0], lim[-1] + 1, 10)
    contour(ax, base, d, levels=tens[tens % 100 != 0], colors=INK, linewidths=.15, linestyles="-", alpha=.6, zorder=3)
    c = contour(ax, base, d, levels=[v for v in tens if v % 100 == 0 and v], colors=INK, linewidths=.7, linestyles="-", zorder=3.1)
    for q in ax.clabel(c, fontsize=6, fmt=lambda v: f"{v:+.0f}", inline_spacing=2):
        q.set(fontweight="bold", path_effects=halo(1.6), zorder=6)
    contour(ax, base, d, levels=[0], colors="white", linewidths=2.6, zorder=3.2)
    contour(ax, base, d, levels=[0], colors=RED, linewidths=1.3, zorder=3.3)
    items, places = overlays(ax, base, taken, 3.5)  # above the height lines
    y = heading(p, 244, "Difference from the IPP (m)")
    y = ramp(p, y, colours, [(f"{v:+d}" if v else "0") if len(lim) < 12 or v % (2 * step) == 0 else "" for v in lim], "Red line: the height of the IPP. Thin lines: every 10 m of difference, thick: 100 m.")
    y = heading(p, y - 4, "Where the person can be")
    rows = []
    for a, b in list(zip(lim[:-1], lim[1:]))[::-1]:
        s = base.inside & (dh >= a) & (dh < b)
        rows.append((f"{a:+d} to {b:+d} m".replace("+0 ", "0 "), f"{s.sum() * t.cell ** 2 / 1e6:.1f}", f"{m[s].sum():.1%}"))
    y = table(p, y, ("difference", "km²", "POA"), rows, ((6, "left"), (75, "right"), (118, "right")), step=3.8)
    up, down, same = prior.elevation_split(t, m)
    p.text(6, y + 2, f"In all: {up:.0%} above, {down:.0%} below, {same:.0%} within 3 m of the IPP.", fontsize=7.8, va="top", fontweight="bold")
    y = heading(p, y - 9, "Lines")
    legend(p, y, [Line2D([], [], color=INK, lw=.3, label="10 m"), Line2D([], [], color=INK, lw=1, label="100 m"),
                  Line2D([], [], color=RED, lw=1.5, label="height of the IPP"), *key("rings", "ipp")], 3, 7.2)
    y = heading(p, y - 10, "Places to check")
    legend(p, y, places, 3, 7.2)
    y = heading(p, y - 10, "The features themselves (OpenStreetMap), in the circle")
    legend(p, y, [Patch(fc=blue, label="water, marsh, 15 m around"), *items], 3, 7.2)
    return fig


def poa(base, m, minutes, blocked):
    t = base.t
    dens = 100 * m / (t.cell ** 2 / 1e4)  # % per ha
    v = dens[base.inside]
    lim = np.array([.01, .02, .05, .1, .2, .5, 1, 2, 5])
    lim = lim[(lim > np.quantile(v, .03)) & (lim < np.quantile(v, .998))]
    colours = heat(len(lim) + 1)
    k = np.where(base.inside, np.digitize(dens, lim) + 1, 0)
    img = paint(k, colours, base.up)
    out = diagonal(tidy(blocked), base.up) & big(base.inside, base.up)
    img[out & stripes(out.shape, .3)] *= .55  # as on sheet 6; the POA colour stays
    fig, ax, p, _ = sheet(base, 5, "POA and walking time", "The probability of area that the planners use.\nLines: the fastest walk from the IPP.",
                              img, strong=True, show={"contour", "water"})
    top = float(np.quantile(minutes[base.inside], .999))
    levels = [v for v in (15, 30, 45, 60, 75, 90, 105, 120, 150, 180, 240, 300) if v < top]
    T = np.where(base.inside & np.isfinite(minutes), minutes, np.nan)
    contour(ax, base, T, levels=levels, colors="white", linewidths=2.6, alpha=.85, zorder=4)
    c = contour(ax, base, T, levels=levels, colors="#1d1147", linewidths=[1.5 if v % 60 == 0 else 1.15 if v % 30 == 0 else .8 for v in levels], zorder=4.1)
    for q in ax.clabel(c, fontsize=7, fmt=lambda v: f"{v:.0f} min", inline_spacing=3):
        q.set(fontweight="bold", color="#1d1147", path_effects=halo(2.2), zorder=8)
    y = heading(p, 244, "POA (% per hectare)")
    y = ramp(p, y, colours, ["0", *(f"{v:g}" for v in lim), "more"], "The classes grow by about 2 each. The map sums to 100 % of the finds in the circle.")
    y = heading(p, y - 4, "Probability by walking time")
    rows, a, total = [], 0, 0
    for b in [*levels, np.inf]:
        s = base.inside & (minutes >= a) & (minutes < b)
        if s.any():
            total += m[s].sum()
            rows.append((f"{a} to {b} min" if b < np.inf else f"more than {a} min", f"{s.sum() * t.cell ** 2 / 1e6:.1f}", f"{m[s].sum():.1%}", f"{total:.0%}"))
        a = b
    y = table(p, y, ("fastest walk", "km²", "POA", "sum"), rows, ((6, "left"), (62, "right"), (92, "right"), (118, "right")))
    p.text(6, y + 2, "The walk of a fit hiker, without stops (slope, cover, trails). It is not the\ntime since the person was lost.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    y = heading(p, y - 11, "Base map")
    legend(p, y, [*key("stream", "rings", "ipp"), Line2D([], [], color="#1d1147", lw=1.5, label="isochrone"),
                  Patch(fc=".9", ec=".45", hatch="/////", lw=0, label="impassable")], 3)
    return fig


ON, OFF = "#1559b0", "#e85d10"  # the front chart: the plan only on trails, the plans off them
TEAMS = plt.colormaps["tab10"].colors


def drawing(p, plan):
    """A plan of the Problem p in metres, per team: (walk xy, off: per step, not on a trail; zone polygons; P points [(xy, kind)])."""
    (x0, y0, *_), cell, W, off = p.terrain.bounds, p.terrain.cell, p.shape[1], off_trail(p)
    m_ = lambda q: np.array([x0, y0]) + (np.asarray(q, float) + .5) * cell  # (column, row)
    xy = lambda cells: m_(np.column_stack(np.divmod(cells, W)[::-1]))
    teams = []
    for ids, (c, _) in zip(p.feasible(plan), p.expand(plan)):
        zones = [i for i in ids if p.kind[i] == "Z"]
        teams.append((xy(p.node_cell[c]), off[c[1:]], list(shapely.transform(zone_polygons(p, zones), m_)),
                      [(xy(np.array([g]))[0], what) for g, what in p.points if g in c[1:][c[1:] == c[:-1]]]))  # every check, also those on the way
    return teams


def options(t, teams, hours, evals=1500, most=None):
    """The choices between the find and the exposure of the teams: (tiers [(team-hours off the trails, find, drawing())], the NSGA-II front [(hours, find)]).
    First the plan that CC makes only on the trails (Problem.at_level(1)), then up to 3 NSGA-II plans at even steps of the
    hours, on the part of the front that finds at least 1 point more than it. One seed, on the planners' grid. most: the limit of the
    hours off the trails per team, for the NSGA-II plans (nsga2)."""
    t = coarsen(t, PLAN_F)
    p = Problem(t, teams, hours)
    front = sorted(nsga2(p, np.random.default_rng(0), evals=evals, most=most), key=lambda q: q[2])
    front = [(h, find, drawing(p.at_level(level), s)) for s, find, h, level in front]
    p = p.at_level(1)
    s = ALGOS["cc"](p, np.random.default_rng(0), evals=evals)
    tiers = [(off_trail_h(p, p.expand(s)), p.fitness(s), drawing(p, s))]
    better = [q for q in front if q[1] >= tiers[0][1] + .01]  # less than 1 point is not worth the risk
    for h in np.linspace(better[0][0], better[-1][0], 3) if better else ():
        q = [q for q in better if q[0] <= h + 1e-9][-1]  # more hours, more find: the last is the best
        if q is not tiers[-1]:
            tiers.append(q)
    return tiers, [q[:2] for q in front]


def steps(tiers):
    """Per tier, the gain on the tier before: (points of the find, team-hours off the trails)."""
    return [(0, 0), *((100 * (b[1] - a[1]), b[0] - a[0]) for a, b in zip(tiers, tiers[1:]))]


def plans(base, m, tiers, front, most=None):
    """The sheet of the coordinator's options: the routes of each tier on the same window, the front and the table."""
    side, gap, top = SIDE if len(tiers) == 1 else (SIDE - 5) / 2, 5, 7  # mm: a map (one plan: the full page), between the maps, the title above each
    high = side - top
    every = np.concatenate([w for *_, d in tiers for w, *_ in d])
    lo, hi = every.min(0) - 150, every.max(0) + 150
    q = copy.copy(base)
    q.scale = int(np.ceil((1000 * (hi - lo) / (side, high)).max() / 2500)) * 2500  # finer steps than SCALES: these maps are small
    size, cell, corner = np.array([side, high]) * q.scale / 1000, base.t.cell, np.array(base.b[:2])
    lo = np.clip((lo + hi) / 2 - size / 2, corner, np.maximum(np.array(base.b[2:]) - size, corner))
    q.b = *lo, *(lo + size)
    q.up = int(np.ceil(cell * 1000 / q.scale / 25.4 * DPI))
    q.geoms = [g for g in base.geoms if g[1].intersects(shapely.box(*q.b))]
    c0, r0 = np.maximum(((lo - corner) // cell).astype(int), 0)
    c1, r1 = np.ceil((lo + size - corner) / cell).astype(int)
    ha = 100 * m[r0:r1, c0:c1] / cell ** 2 * 1e4  # % per hectare
    lim = np.array([.01, .02, .05, .1, .2, .5, 1, 2, 5])
    lim = lim[(lim > np.quantile(ha, .1)) & (lim < np.quantile(ha, .99))]
    violet = [LinearSegmentedColormap.from_list("v", ["#ffffff", "#d9d2ec", "#a99bd0"])(x) for x in np.linspace(0, 1, len(lim) + 1)]
    ground = paint(np.digitize(ha, lim) + 1, violet, q.up)
    ground = (ground * 255).round().astype(np.uint8)
    h_, w_ = ha.shape
    where = (corner[0] + c0 * cell, corner[0] + (c0 + w_) * cell, corner[1] + r0 * cell, corner[1] + (r0 + h_) * cell)
    fig, ax, p, _ = sheet(q, 7, "Options", "The same shift with more or less risk to the teams.\nOne colour per team. Dashed: off the trails.",
                          np.ones((1, 1, 3)), show=set())
    ax.remove()
    for i, ((h, find, d), (gain, more)) in enumerate(zip(tiers, steps(tiers))):
        left, low = MARGIN + (i % 2) * (side + gap), 297 - MARGIN - (i // 2 + 1) * side - (i // 2) * gap
        ax = fig.add_axes([left / 420, low / 297, side / 420, high / 297])
        ax.imshow(ground, extent=where, origin="lower", interpolation="none", zorder=0)
        ax.set(xlim=(q.b[0], q.b[2]), ylim=(q.b[1], q.b[3]), xticks=[], yticks=[])
        ax.autoscale(False)
        ax.spines[:].set(color=INK, linewidth=.8)
        topo(ax, q, True, {"contour", "path", "road"})  # no water: its blue is too near to that of the trails
        ax.text(0, 1 + 2 / high, f"{i + 1}  " + ("Only trails" if i == 0 else f"{h:.1f} h off the trails"), transform=ax.transAxes, fontsize=10.5, fontweight="bold", va="bottom")
        ax.text(1, 1 + 2 / high, f"find {find:.1%}" + (f"   (+{gain:.1f} points for {more:.1f} h)" if i else ""), transform=ax.transAxes, fontsize=9, ha="right", va="bottom")
        far, start = [], d[0][0][0]
        for k, (w, off, zones, points) in enumerate(d):
            colour = TEAMS[k % len(TEAMS)]
            if zones:
                ax.add_patch(patch(zones, fc=colour, ec=colour, lw=1.2, zorder=3))
            shifted = w + (k - (len(d) - 1) / 2) * .35 * q.scale / 1000  # 0.35 mm apart: teams on one trail all show
            cut = np.r_[0, np.flatnonzero(np.diff(off)) + 1, len(off)]  # runs of steps on or off the trails
            for a, b in zip(cut[:-1], cut[1:]) if len(off) else ():  # a team with no task stays at the start
                run = shifted[a:b + 1]
                ax.plot(*run.T, color="white", lw=2.6, zorder=4, solid_capstyle="round")
                ax.plot(*run.T, color=colour, lw=1.4, zorder=4.1, ls=(0, (2.2, 1.2)) if off[a] else "-")
            away = np.hypot(*(w - w[0]).T) - sum(400 * cell / (cell + np.hypot(*(w - f).T)) for f in far)  # far from the start and from the other numbers
            far.append(w[np.argmax(away)])
            ax.text(*far[-1], str(k + 1), fontsize=7.5, fontweight="bold", color="white", ha="center", va="center", zorder=10,
                    bbox=dict(boxstyle="circle,pad=.2", fc=colour, ec="white", lw=.7))
            for (x, y), kind in points:
                mk, c = PLACES[kind]
                ax.scatter(x, y, s=24, marker=mk, c=c, edgecolors="k", linewidths=.7, zorder=8)
        ax.plot(*start, "o", ms=6.5, color="white", mec=INK, mew=1.3, zorder=9)
        ax.plot(*base.t.koester["ipp_xy"], "*", ms=12, color=RED, mec="white", mew=.9, zorder=9.5)

    y = heading(p, 244, "The find against the time off the trails")
    c = p.inset_axes([17, y - 45, 100, 44], transform=p.transData)
    hs, fs = np.array(front).T
    safe = 100 * tiers[0][1]
    low = min(100 * fs.min(), safe)
    top_ = max(100 * fs.max(), safe)
    end = max(hs.max(), .1) * 1.06
    c.axhspan(0, safe, color="black", alpha=.05, lw=0)
    c.step(np.r_[hs, end], 100 * np.r_[fs, fs[-1]], where="post", color=OFF, lw=1.6)
    for i, (h, find, _) in enumerate(tiers, 1):
        c.text(h, 100 * find, str(i), fontsize=7.5, fontweight="bold", color="white", ha="center", va="center", zorder=5,
               bbox=dict(boxstyle="circle,pad=.2", fc=ON if i == 1 else OFF, ec=INK, lw=.7))
    c.text(end * .98, safe - .03 * (top_ - low), "finds less than plan 1", fontsize=7, color=GREY, ha="right", va="top")
    c.set(xlim=(0, end), ylim=(low - .05 * (top_ - low), top_ + .12 * (top_ - low)))
    c.set_xlabel("team-hours off the trails", fontsize=7.5, labelpad=2)
    c.set_ylabel("find (%)", fontsize=7.5, labelpad=2)
    c.tick_params(labelsize=7, length=2)
    c.spines[["top", "right"]].set_visible(False)
    rows = [(f"{i}", "only trails" if i == 1 else "NSGA-II", f"{h:.1f} h", f"{find:.1%}", f"+{g:.1f} points for {e:.1f} h" if i > 1 else "")
            for i, ((h, find, _), (g, e)) in enumerate(zip(tiers, steps(tiers)), 1)]
    y = table(p, y - 57, ("plan", "", "off the trails", "find", "step from the plan before"), rows, ((6, "left"), (15, "left"), (56, "right"), (72, "right"), (118, "right")))
    note = "Team-hours of all teams. Find: % of the POA in the circle, one shift. Plan 1: CC.\nThe others: NSGA-II, at even steps of the hours, where it finds at least 1 point more than plan 1."
    if most is not None:
        note += f"\nPer team off the trails: at most {', '.join(f'{h:.1f}' for h in caps(most, len(tiers[0][2])))} h, from the most exposed team."
    if len(tiers) == 1:
        note += "\nHere no plan off the trails finds 1 point more than plan 1."
    p.text(6, y + 3, note, fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    y = heading(p, y - 11 - 3 * max(note.count("\n") - 1, 0), "POA (% per hectare)")
    y = ramp(p, y, violet, ["0", *(f"{v:g}" for v in lim), "more"])
    used = {kind for *_, d in tiers for *_, points in d for _, kind in points}
    legend(p, y - 1, [*(Line2D([], [], color=TEAMS[k % len(TEAMS)], lw=2.8, label=f"team {k + 1}") for k in range(len(tiers[0][2]))),
                      Line2D([], [], color=INK, lw=1.4, label="walk on a trail"), Line2D([], [], color=INK, lw=1.4, ls=(0, (2.2, 1.2)), label="walk off the trails"),
                      Patch(fc=GREY, ec=GREY, label="task Z: zone"),
                      Line2D([], [], marker="o", ls="", ms=6, color="white", mec=INK, mew=1.2, label="start and base"),
                      *(Line2D([], [], marker=PLACES[k][0], ls="", ms=6, color=PLACES[k][1], mec="k", mew=.6, label=f"task P: {k}") for k in PLACES if k in used),
                      *key("path", "road", "ipp")], 3, 7.2)
    return fig


def partitions(base, pr):
    """The sheet of the search tasks."""
    t, (x0, y0, *_), W = base.t, base.b, base.t.elev.shape[1]
    kind = np.array(pr.kind)[np.unique(pr.task)]
    rate = 100 * pr.prize / np.maximum(pr.serv_t / 3600, 1 / 6)  # % of the POA per hour of search (at least 10 min)
    order = lambda ok: (i := np.flatnonzero(ok))[np.argsort(-pr.prize[i])]  # 1: the most probable
    Z, L, P = order(kind == "Z"), order(np.char.startswith(kind, "L")), order(np.char.startswith(kind, "P:"))
    P = P[base.inside.flat[pr.hubs[P]]]  # a place outside the circle has no prior
    lab = zone_labels(pr, Z)
    lim = np.array([.1, .2, .3, .5, .75, 1, 1.5, 2, 3, 5])
    v = np.r_[rate[Z], rate[L]]
    lim = lim[(lim > np.quantile(v, .04)) & (lim < np.quantile(v, .97))]
    colours = heat(len(lim) + 1)
    of_zone = np.r_[0, np.digitize(rate[Z], lim) + 1]  # zone number -> colour class
    way = np.zeros(base.z.size, int)  # the cells of each line task that are in no zone: the colour of the line
    for i in L[::-1]:  # the most probable last
        way[pr.area[i]] = np.digitize(rate[i], lim) + 1
    way = way.reshape(lab.shape)
    blocked = tidy(np.asarray(pr.blocked).reshape(lab.shape).astype(bool))  # hatched outside the zones only
    m_ = lambda q: np.column_stack([x0 + (q[:, 0] + .5) * t.cell, y0 + (q[:, 1] + .5) * t.cell])
    dist, near = ndimage.distance_transform_edt(lab == 0, return_indices=True)
    free = (lab == 0) & ~blocked  # a thin strip of it (a stream, a path; at most 2 cells) is drawn as the zone beside it: no outlines along it
    thin = free & ~ndimage.binary_opening(free, np.ones((3, 3)))
    drawn = np.where(thin & (dist < 1.5), lab[tuple(near)], lab)
    rings = shapely.line_merge(shapely.multilinestrings(np.array([x0, y0]) + t.cell * outlines(drawn)))
    rings = [np.array(g.coords) for g in shapely.get_parts(rings)]  # polylines, for sharp corners
    paths = [m_(np.column_stack(np.divmod(np.r_[pr.hubs[i], pr.serv[i][0]], W)[::-1])) for i in L]
    water = kind[L] == "L:line"
    at = m_(np.column_stack(np.divmod(pr.hubs[P], W)[::-1]).astype(float)) if len(P) else np.zeros((0, 2))
    todo = []  # (priority, its places from the best, places to try, text, size, style, task)
    for n, w in enumerate(ndimage.find_objects(lab), 1):  # a zone: deep inside
        q = ndimage.distance_transform_edt(np.pad(lab[w] == n, 1))[1:-1, 1:-1]
        r, c = np.nonzero(q >= .55 * q.max())
        best = np.argsort(-q[r, c])
        todo.append((rate[Z[n - 1]], m_(np.column_stack([c[best] + w[1].start, r[best] + w[0].start])), ((0, 0),), f"Z{n}", 8 if n <= 30 else 6.5, {}, Z[n - 1]))
    for n, q in enumerate(paths, 1):
        box = dict(boxstyle="round,pad=.15", fc="#0050c8" if water[n - 1] else INK, ec="none")
        todo.append((rate[L[n - 1]], q[np.argsort(abs(np.arange(len(q)) - len(q) / 2))], ((0, 0),), f"L{n}", 5.5, dict(color="white", box=box), L[n - 1]))
    near = ((4, 0), (-4, 0), (0, 3.2), (0, -3.2), (4, 3), (-4, 3), (4, -3), (-4, -3))
    todo += [(rate[i], q[None], near, f"P{n}", 6.5, {}, i) for n, (i, q) in enumerate(zip(P, at), 1)]
    todo.sort(key=lambda q: -q[0])
    size_ = {**{i: f"{(lab == n).sum() * t.cell ** 2 / 1e4:.0f} ha" for n, i in enumerate(Z, 1)},
             **{i: f"{np.hypot(*np.diff(s, axis=0).T).sum() / 1000:.1f} km" for i, s in zip(L, paths)}, **{i: kind[i][2:] for i in P}}
    zone = diagonal(drawn, base.up)
    img = paint(np.where(zone, of_zone[zone], diagonal(way, base.up)), colours, 1)
    hatch(img, diagonal(blocked, base.up) & (zone == 0))
    fig, ax, p, taken = sheet(base, 6, "Search partitions", f"{len(Z)} zones, {len(L)} lines and {len(P)} points, numbered by probability\n(1: the most probable). The colour is the priority.", img, strong=True)
    mm = base.scale / 1000
    ax.add_collection(LineCollection(rings, colors="white", linewidths=2, capstyle="butt", joinstyle="miter", zorder=3))
    ax.add_collection(LineCollection(rings, colors=INK, linewidths=.7, capstyle="projecting", joinstyle="miter", zorder=3.1))
    for ok, edge in ((~water, INK), (water, "#0050c8")):
        q = [s for s, u in zip(paths, ok) if u]
        ax.add_collection(LineCollection(q, colors=edge, linewidths=3.4, capstyle="round", joinstyle="miter", zorder=4))
        ax.add_collection(LineCollection(q, colors=[colours[i] for i in np.digitize(rate[L][ok], lim)], linewidths=2.1, capstyle="round", joinstyle="miter", zorder=4.1))
        if q:
            e = np.concatenate([s[[0, -1]] for s in q])
            ax.scatter(*e.T, s=7, c="white", edgecolors=edge, linewidths=.7, zorder=4.2)
    for what, (mk, c) in PLACES.items():
        q = at[kind[P] == "P:" + what]
        ax.scatter(*q.T, s=30, marker=mk, c=c, edgecolors="k", linewidths=.7, zorder=8)
    taken += [(x - 1.6 * mm, y - 1.6 * mm, x + 1.6 * mm, y + 1.6 * mm) for x, y in at]
    lost = []
    for _, where, tries, text, size, style, i in todo:  # the best task first; no room: a leader line
        if not any(put(ax, taken, *q, text, size, tries, pad=.08, fontweight="bold", **style) for q in where[::max(1, len(where) // 60)]):
            lost.append((where[0], text, size, style))
    missed = [text for q, text, size, style in lost if not put(ax, taken, *q, text, size, FAR, pad=.08, leader=True, fontweight="bold", **style)]
    if missed:
        print("sheet 6: no room for the number of", ", ".join(missed))
    y = heading(p, 244, "Priority: POA found per hour of search (%/h)")
    y = ramp(p, y, colours, ["0", *(f"{v:g}" for v in lim), "more"], "The detectable POA of the task over its search time (one team, one pass).")
    y = heading(p, y - 3, "The first tasks by priority")
    tag = {q[6]: q[3] for q in todo}
    first = list(tag)[:16]
    y = table(p, y, ("task", "size", "minutes", "POA found", "%/h"),
              [(tag[i], size_[i], f"{pr.serv_t[i] / 60:.0f}", f"{100 * pr.prize[i]:.2f}%", f"{rate[i]:.1f}") for i in first],
              ((6, "left"), (38, "right"), (62, "right"), (92, "right"), (118, "right")), step=4.6)
    legend(p, y - 1, [Patch(fc=colours[len(colours) // 2], ec=INK, lw=.9, label="Z: zone"),
                      *(Line2D([], [], color=colours[-2], lw=2.1, path_effects=[withStroke(linewidth=3.6, foreground=c)], label=s) for c, s in ((INK, "L: trail"), ("#0050c8", "L: stream, power line"))),
                      *(Line2D([], [], marker=mk, ls="", ms=6, color=c, mec="k", mew=.6, label=f"P: {k}") for k, (mk, c) in PLACES.items() if (kind[P] == "P:" + k).any()),
                      Patch(fc=".9", ec=".45", hatch="/////", lw=0, label="impassable"), *key("path", "track", "road", "stream", "rail", "rings", "ipp")], 3, 7.2)
    p.text(6, y - 28, "A point can have more than one place of sheet 1 (one kind, within 30 m). A place that no\nteam can reach and leave in the time of the search is not a task.\nWhite ground without an outline has no task: no team can search it in time, or its value is\nbelow the tasks that the planner keeps.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    return fig


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(DEFAULT))
    ap.add_argument("--victim", default="hiker", type=prior.victim_arg)
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--most", type=float, help="sheet 7: the most hours off the trails of the most exposed team; the k-th gets most / k (default: no limit)")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    victim, out = a.victim, Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t = from_sarenv(a.dataset, "medium", victim, f=1)
    m = t.prob
    minutes = prior.walk_time(t, prior.VICTIMS[prior.main_category(victim)]["profile"])[0][:m.size].reshape(m.shape) / 60
    base = Base(t)
    pr = Problem(t, a.teams, a.hours, plan=False)
    pages = [features(base, m), satellite(base), altitude(base, m), fastest(base, m), poa(base, m, minutes, np.asarray(pr.blocked).reshape(m.shape).astype(bool)),
             partitions(base, pr), plans(base, m, *options(t, a.teams, a.hours, most=a.most), a.most)]
    save(pages, out / "maps.pdf", 200)
    print(f"wrote {out}/maps.pdf")
