"""The map book of a search: seven A3 sheets at an exact scale. Each has the OSM layers that its theme needs, and pale ground outside the search circle.

    python scripts/maps.py [--dataset DIR] [--cell 10] [--victim hiker] [--teams 4] [--hours 4]      # default: Chegul

1 the satellite image (Esri Clarity), 2 the fastest step into each cell (walking speed), 3 features (Koester's find-location categories, the places to check),
4 altitude difference from the IPP, 5 the POA that the planners use (sarfoot.prior) with the walking-time isochrones, 6 the search partitions (zones, lines and points),
7 the partitions of the most probable ground, larger. The maps show the cells of the model as they are: the exact legend colours, no smoothing, no
hillshade; the tables count the same cells. Every raster has at least DPI. Writes OUT/maps.pdf.
"""
import argparse
import copy
import os
import urllib.request
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import shapely
from mapengine import cache, osm, walk, ways
from mapengine.sar import COLORS, OVERLAYS, TRAIL
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as Outline
from matplotlib.patheffects import withStroke
from rasterio.warp import transform_bounds
from scipy import ndimage

from sarfoot import Problem, from_sarenv, prior
from sarfoot.plots import save
from sarfoot.poa import DEFAULT_DATASET

plt.rcParams.update({"font.family": ["Open Sans", "DejaVu Sans"], "font.size": 8, "text.color": "#323232"})
MM = 1 / 25.4
INK, GREY, RED = "#323232", "#6e6e6e", "#c8102e"
PLACES = {"hut": ("s", "#ffd400"), "shelter": ("p", "#ff9a3c"), "lookout": ("^", "#00a5d5"), "cave": ("D", "#e05fbd"), "well": ("o", "#4fc04a")}
SCALES = (5000, 10000, 15000, 20000, 25000, 30000, 40000, 50000, 75000, 100000, 200000)
SIDE = 268  # mm: the largest map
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

    def zoom(self, m):
        """The window with the most of the map m, at least 2 times larger: (a Base, its cells (rows, columns))."""
        q, a = copy.copy(self), self.t.cell
        q.scale = max((s for s in SCALES if s <= self.scale / 2), default=self.scale / 2)
        n = min(int((SIDE - 6) * q.scale / 1000 / a), *m.shape)
        near = ndimage.uniform_filter(m, n, mode="constant")
        r, c = (min(max(i - n // 2, 0), size - n) for i, size in zip(np.unravel_index(near.argmax(), m.shape), m.shape))
        x0, y0 = self.b[:2]
        q.b = x0 + c * a, y0 + r * a, x0 + (c + n) * a, y0 + (r + n) * a
        q.up = int(np.ceil(a * 1000 / q.scale / 25.4 * DPI))
        return q, (slice(r, r + n), slice(c, c + n))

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


def topo(ax, base, strong, show):
    """The OSM base: the layers in show (BASE)."""
    def draw(xy, c, lw, z, **kw):
        ax.add_collection(LineCollection(xy, colors=c, linewidths=lw, zorder=z, **{"capstyle": "round", "joinstyle": "round", **kw}))

    if "contour" in show:
        top = np.arange(np.floor(base.z.min() / 100) * 100, base.z.max() + 100, 100)
        minor = np.setdiff1d(np.arange(top[0], top[-1], 20), top)
        ax.contour(base.x, base.y, base.z, levels=minor, colors="#8a6d4b", linewidths=.18, alpha=.55, zorder=1)
        if strong:
            ax.contour(base.x, base.y, base.z, levels=top, colors="#8a6d4b", linewidths=.3, alpha=.7, zorder=1)
        else:
            c = ax.contour(base.x, base.y, base.z, levels=top, colors="#8a6d4b", linewidths=.45, alpha=.8, zorder=1)
            for q in ax.clabel(c, fontsize=5, fmt="%d", inline_spacing=2):
                q.set(color="#6b5236", path_effects=halo(1.2), zorder=1.1)
    if "water" in show:
        lakes = [np.array(g.exterior.coords) for tags, g in base.geoms if g.geom_type == "Polygon" and tags.get("natural") == "water"]
        ax.add_collection(PolyCollection(lakes, facecolors="#a9d3f0", edgecolors="#5b9fcf", linewidths=.3, zorder=1.2))
        draw(base.lines(lambda g: g.get("waterway") in ("stream", "river", "canal") and g.get("tunnel") not in ("yes", "culvert")), "#4f9fd6", .7, 1.3)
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


def sheet(base, no, title, sub, colour, strong=False, show=BASE, photo=False):
    """A sheet: the frame at an exact scale, the ground (colour: an RGB image), the OSM
    base, a white wash outside the search circle and the side panel. strong: no numbers on the contours (the theme has its own lines);
    show: see topo(); photo: a picture, without the base.
    Returns (fig, map axes, panel axes in mm, the label boxes)."""
    t, (x0, y0, x1, y1) = base.t, base.b
    fig = plt.figure(figsize=(420 * MM, 297 * MM), facecolor="white")
    scale = base.scale
    w, h = (x1 - x0) * 1000 / scale, (y1 - y0) * 1000 / scale
    left, low = 14 + (268 - w) / 2, (297 - h) / 2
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
    for q, share in zip(prior.quantiles(victim, t.koester["env"], t.koester["climate"]), (25, 50, 75, 95)):  # Koester's distances
        if q <= t.koester["radius_km"] + 1e-6:
            ax.add_patch(plt.Circle((ix, iy), q * 1000, fill=False, ec="white", lw=2.2, alpha=.8, zorder=5))
            ax.add_patch(plt.Circle((ix, iy), q * 1000, fill=False, ec=INK, lw=.9, ls=(0, (7, 3)), zorder=5.1))
            ax.text(ix, iy - q * 1000 + .55 * mm, f"{share} %: {q:g} km", ha="center", va="bottom", fontsize=6.5, fontweight="bold", path_effects=halo(), zorder=11, clip_on=True)
            taken.append((ix - 8.4 * mm, iy - q * 1000, ix + 8.4 * mm, iy - q * 1000 + 3.4 * mm))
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

    px = 290
    side_ax = fig.add_axes([px / 420, 0, (420 - px) / 420, 1])
    side_ax.set(xlim=(0, 420 - px), ylim=(0, 297))
    side_ax.set_axis_off()
    side_ax.text(6, 281, title, fontsize=21, fontweight="bold", va="top", color="#1b1b1b")
    side_ax.text(6, 268, sub, fontsize=9.5, va="top", color=GREY, linespacing=1.45)
    side_ax.plot([6, 118], [250, 250], color=RED, lw=1.6)
    # the scale bar, the north arrow and the sources
    km = 1e6 / scale * unit
    for i in range(4):
        side_ax.add_patch(plt.Rectangle((6 + i * km / 2, 34), km / 2, 1.5, fc=INK if i % 2 == 0 else "white", ec=INK, lw=.6))
    for i in (0, 1, 2):
        side_ax.text(6 + i * km, 37, f"{i * unit:g}" + (" km" if i == 2 else ""), ha="center", fontsize=7)
    side_ax.text(6, 30.5, f"1:{scale:,}".replace(",", " ") + " on A3", fontsize=7.5, va="top", fontweight="bold")
    side_ax.annotate("", (112, 45), (112, 33), arrowprops=dict(arrowstyle="-|>,head_width=.35,head_length=.7", color=INK, lw=1.4))
    side_ax.text(112, 46, "N", ha="center", fontsize=10, fontweight="bold")
    side_ax.text(6, 24, f"Grid: {t.crs}, km. {"" if photo or "contour" not in show else "Contours: 20 m. "}Victim: {victim}. Sheet {no} of 7.\nMap data © OpenStreetMap contributors; cover: ESA WorldCover; "
                 "elevation: Mapterhorn, Copernicus GLO-30.\nDistances and find shares: Koester (2008), Jacobs (2015).", fontsize=6.3, color=GREY, va="top", linespacing=1.5)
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


def names(base, ax, taken, top=4):
    for rank, x, y, text, kind in base.names:
        if rank <= top and base.within(x, y):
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
        p.text(6 + i * w, y - 6.2, s, fontsize=6.8, ha="center", va="top")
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
    q = p.legend(handles=items, loc="upper left", bbox_to_anchor=(3.2, y + 1.5), bbox_transform=p.transData, ncol=ncol, frameon=False,
                 fontsize=size, handlelength=2.2, columnspacing=1.6, labelspacing=.75, borderaxespad=0)
    p.add_artist(q)


FAR = [(r * np.cos(u), r * np.sin(u)) for r in (6, 8, 10, 13, 16) for u in np.linspace(0, 2 * np.pi, 16, endpoint=False)]  # mm


def key(*what):
    """The legend entries of the base map."""
    all_ = {"path": Line2D([], [], color="#77706a", lw=.8, ls=(0, (3.5, 1.6)), label="path"),
            "track": Line2D([], [], color="#77706a", lw=1.1, label="track"),
            "road": Patch(fc="white", ec="#a8a8a8", lw=.8, label="road"),
            "stream": Line2D([], [], color="#4f9fd6", lw=1.1, label="stream"),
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
        if not path.exists():
            req = urllib.request.Request(CLARITY.format(z=z, x=x, y=y), headers={"User-Agent": osm.USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        return np.asarray(Image.open(path).convert("RGB"))

    where = [(x, y) for y in ys for x in xs]
    with ThreadPoolExecutor(8) as ex:
        tiles = list(ex.map(tile, where))
    big_ = np.concatenate([np.concatenate(tiles[i:i + len(xs)], 1) for i in range(0, len(tiles), len(xs))]).transpose(2, 0, 1)
    W, H = round((x1 - x0) / res), round((y1 - y0) / res)
    out = np.zeros((3, H, W), np.uint8)
    reproject(big_, out, src_transform=from_origin(xs[0] * size - half, half - ys[0] * size, size / 256, size / 256), src_crs="EPSG:3857",
              dst_transform=from_bounds(x0, y0, x1, y1, W, H), dst_crs=t.crs, resampling=Resampling.cubic)
    return out[:, ::-1].transpose(1, 2, 0)


def satellite(base, m, row):
    t = base.t
    fig, ax, p, taken = sheet(base, 1, "Satellite image", "Esri World Imagery (Clarity): the ground as it looks from above.", imagery(t, base.up * base.scale * .0254 / t.cell, base.scale), photo=True)
    names(base, ax, taken)
    ix, iy = t.koester["ipp_xy"]
    lon, lat = t.to_wgs84([t.start[0]], [t.start[1]])
    y = heading(p, 244, "The search")
    y = table(p, y, ("IPP", ""), [("latitude, longitude", f"{lat[0]:.5f}, {lon[0]:.5f}"), (f"{t.crs} (m)", f"{ix:.0f} E, {iy:.0f} N"), ("altitude", f"{t.elev[t.start]:.0f} m"),
                                  ("victim", victim), ("circle", f"{t.koester['radius_km']:g} km, {base.inside.sum() * t.cell ** 2 / 1e6:.1f} km²"),
                                  ("finds outside the circle", f"{row:.0%}")], ((6, "left"), (118, "right")))
    y = heading(p, y - 2, "The sheets")
    for i, text in enumerate(("Satellite image", "Fastest step: the walking speed into each cell", "Features: Koester's categories, the places to check", "Altitude from the IPP",
                              "POA and walking time", "Search partitions: zones, lines and points", "Search partitions: the most probable ground, larger"), 1):
        p.text(6, y - 5.2 * (i - 1), str(i), fontsize=8, fontweight="bold", va="top", color=RED)
        p.text(12, y - 5.2 * (i - 1), text, fontsize=8, va="top")
    legend(p, y - 43, key("rings", "ipp"), 2)
    p.text(6, y - 50, "The date of the image is not known: check new roads, cuts and buildings.\nImage: Esri, Vantor, Earthstar Geographics, IGN, and the GIS User Community.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    return fig


def hatch(img, where):
    """Impassable ground on an RGB image: a hatch, 1 mm."""
    img[where] = .90
    img[where & stripes(where.shape, .25)] = .45


def fastest(base, m):
    """The walking speed of the best step into each cell, on the full grid: the walk model without the planners' limits (search_kmh, reach)."""
    t = base.t
    n, W = m.size, m.shape[1]
    G = t.graph().tocoo()
    ok = (G.row < n) & (G.col < n)  # the ground: no bridges and tunnels
    i, j = G.row[ok], G.col[ok]
    v = np.zeros(n)
    np.maximum.at(v, j, 3.6 * t.cell * np.hypot(i // W - j // W, i % W - j % W) / G.data[ok])
    v = v.reshape(m.shape)
    blocked = walk.impassable(t.layers(), t.cell)
    lim = np.array([0, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6])
    colours = [plt.get_cmap("RdYlBu")(x) for x in np.linspace(.08, .95, len(lim) - 1)]
    k = np.where(v > 0, np.clip(np.digitize(v, lim), 1, len(lim) - 1), 0)
    img = paint(k, colours, base.up)
    hatch(img, big(v == 0, base.up))
    steep = big(blocked & (v > 0), base.up)
    img[steep & stripes(steep.shape, .25)] *= .5  # the speed is along the slope
    fig, ax, p, taken = sheet(base, 2, "Fastest step", f"The walking speed into each {t.cell:.0f} m cell, from its best neighbour.\nBlue is fast, red is slow.",
                              img, strong=True, show={"contour"})
    names(base, ax, taken, 2)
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
    p.text(6, y - 3, "A team that searches off the trails is slower: the planners use at most 2 km/h there.\nA path or a road is one cell wide, mostly a thin blue line.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
    y = heading(p, y - 14, "Base map")
    legend(p, y, [*key("rings", "ipp"), Patch(fc=".9", ec=".45", hatch="/////", lw=0, label="no step into it"),
                  Patch(fc=colours[5], ec="#5a6468", hatch="/////", lw=0, label="too steep to climb straight: the speed along the slope")], 2)
    return fig


def features(base, m):
    t = base.t
    pale = {c: tuple(.35 * np.array(to_rgb(COLORS[c])) + .65) for c in prior.CATEGORIES}
    fig, ax, p, taken = sheet(base, 3, "Features", "The ground as Koester classes it: where lost persons are found,\nand the places that a team must check.",
                              paint(t.category + 1, list(pale.values()), base.up), show={"contour"})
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
            ax.add_collection(LineCollection(q, colors=c, linewidths=lw, linestyles=[ls], capstyle="butt", joinstyle="round", zorder=2))
            items.append(Line2D([], [], color=c, lw=lw * 1.3, ls=ls, label=f"{what}, {km:.1f} km"))
    homes = [g for tags, g in base.geoms if g.geom_type == "Polygon" and is_["structure"](tags)]
    ax.add_collection(PolyCollection([np.array(g.exterior.coords) for g in homes], facecolors=COLORS["structure"], edgecolors="none", zorder=2.1))
    items.append(Patch(fc=COLORS["structure"], label=f"structure, {shapely.intersects(homes, circle).sum()}"))
    for kind, (mk, c) in PLACES.items():
        r, q = np.divmod([i for i, x in t.points if x == kind] or np.zeros(0, int), t.elev.shape[1])
        ok = base.inside[r, q]
        r, q = r[ok], q[ok]
        ax.scatter(base.x[q], base.y[r], s=26, marker=mk, c=c, edgecolors="k", linewidths=.6, zorder=8)
        d = 1.4 * base.scale / 1000
        taken += [(x - d, y - d, x + d, y + d) for x, y in zip(base.x[q], base.y[r])]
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
    legend(p, y, [Line2D([], [], marker=mk, ls="", ms=6, color=c, mec="k", mew=.6, label=f"{k} ({n})") for k, (mk, c) in PLACES.items()
                  if (n := sum(x == k and base.inside.flat[i] for i, x in t.points))], 3)
    y = heading(p, y - 11, "The features themselves (OpenStreetMap), in the circle")
    legend(p, y, [*items, *key("rings", "ipp")], 3, 7.2)
    return fig


def altitude(base, m):
    t = base.t
    h0 = float(t.elev[t.start])
    dh = base.z - h0
    lo, hi = dh[base.inside].min(), dh[base.inside].max()
    step = 100 if hi - lo <= 1800 else 200  # m: one colour per class
    lim = np.arange(np.floor(lo / step), np.floor(hi / step) + 2).astype(int) * step
    below, above = (lim < 0).sum(), (lim > 0).sum()
    colours = [*plt.get_cmap("YlGnBu")(np.linspace(.85, .10, below)), *plt.get_cmap("YlOrBr")(np.linspace(.16, .80, above))]
    fig, ax, p, taken = sheet(base, 4, "Altitude from the IPP", f"The height of the ground above or below the IPP ({h0:.0f} m).\nBlue is lower, brown is higher.",
                              paint(np.clip(np.digitize(dh, lim), 1, len(colours)), colours, base.up), show=())
    d = np.where(base.inside, dh, np.nan)
    tens = np.arange(lim[0], lim[-1] + 1, 10)
    ax.contour(base.x, base.y, d, levels=tens[tens % 100 != 0], colors=INK, linewidths=.15, linestyles="-", alpha=.6, zorder=3)
    c = ax.contour(base.x, base.y, d, levels=[v for v in tens if v % 100 == 0 and v], colors=INK, linewidths=.7, linestyles="-", zorder=3.1)
    for q in ax.clabel(c, fontsize=6, fmt=lambda v: f"{v:+.0f}", inline_spacing=2):
        q.set(fontweight="bold", path_effects=halo(1.6), zorder=6)
    ax.contour(base.x, base.y, d, levels=[0], colors="white", linewidths=2.6, zorder=3.2)
    ax.contour(base.x, base.y, d, levels=[0], colors=RED, linewidths=1.3, zorder=3.3)
    names(base, ax, taken, 3)
    y = heading(p, 244, "Difference from the IPP (m)")
    y = ramp(p, y, colours, [f"{v:+d}" if v else "0" for v in lim], "Red line: the height of the IPP. Thin lines: every 10 m of difference, thick: 100 m.")
    y = heading(p, y - 4, "Where the person can be")
    rows = []
    for a, b in list(zip(lim[:-1], lim[1:]))[::-1]:
        s = base.inside & (dh >= a) & (dh < b)
        rows.append((f"{a:+d} to {b:+d} m".replace("+0 ", "0 "), f"{s.sum() * t.cell ** 2 / 1e6:.1f}", f"{m[s].sum():.1%}"))
    y = table(p, y, ("difference", "km²", "POA"), rows, ((6, "left"), (75, "right"), (118, "right")))
    up, down, same = prior.elevation_split(t, m)
    p.text(6, y + 2, f"In all: {up:.0%} above, {down:.0%} below, {same:.0%} within 3 m of the IPP.", fontsize=7.8, va="top", fontweight="bold")
    y = heading(p, y - 9, "Lines")
    legend(p, y, [Line2D([], [], color=INK, lw=.3, label="10 m"), Line2D([], [], color=INK, lw=1, label="100 m"),
                  Line2D([], [], color=RED, lw=1.5, label="height of the IPP"), *key("rings", "ipp")], 3)
    return fig


def poa(base, m, minutes):
    t = base.t
    dens = 100 * m / (t.cell ** 2 / 1e4)  # % per ha
    v = dens[base.inside]
    lim = np.array([.01, .02, .05, .1, .2, .5, 1, 2, 5])
    lim = lim[(lim > np.quantile(v, .03)) & (lim < np.quantile(v, .998))]
    colours = heat(len(lim) + 1)
    k = np.where(base.inside, np.digitize(dens, lim) + 1, 0)
    fig, ax, p, taken = sheet(base, 5, "POA and walking time", "The probability of area that the planners use, after the first search\naround the IPP. Lines: the fastest walk from the IPP.",
                              paint(k, colours, base.up), strong=True, show={"contour"})
    top = float(np.quantile(minutes[base.inside], .999))
    levels = [v for v in (15, 30, 45, 60, 75, 90, 105, 120, 150, 180, 240, 300) if v < top]
    T = np.where(base.inside & np.isfinite(minutes), minutes, np.nan)
    ax.contour(base.x, base.y, T, levels=levels, colors="white", linewidths=2.6, alpha=.85, zorder=4)
    c = ax.contour(base.x, base.y, T, levels=levels, colors="#1d1147", linewidths=[1.5 if v % 60 == 0 else .8 for v in levels], zorder=4.1)
    for q in ax.clabel(c, fontsize=7, fmt=lambda v: f"{v:.0f} min", inline_spacing=3):
        q.set(fontweight="bold", color="#1d1147", path_effects=halo(2.2), zorder=8)
    names(base, ax, taken, 2)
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
    legend(p, y, [*key("rings", "ipp"), Line2D([], [], color="#1d1147", lw=1.5, label="isochrone")], 3)
    return fig


def partitions(base, pr, m):
    """Two sheets: the whole circle, and the window with the most POA."""
    t, (x0, y0, *_), W = base.t, base.b, base.t.elev.shape[1]
    kind = np.array(pr.kind)[np.unique(pr.task)]
    rate = 100 * pr.prize / np.maximum(pr.serv_t / 3600, 1 / 6)  # % of the POA per hour of search (at least 10 min)
    order = lambda ok: (i := np.flatnonzero(ok))[np.argsort(-pr.prize[i])]  # 1: the most probable
    Z, L, P = order(kind == "Z"), order(np.char.startswith(kind, "L")), order(np.char.startswith(kind, "P:"))
    P = P[base.inside.flat[pr.hubs[P]]]  # a place outside the circle has no prior
    lab = np.zeros(base.z.size, int)
    for n, i in enumerate(Z, 1):
        lab[pr.area[i]] = n
    lab = lab.reshape(base.z.shape)
    lim = np.array([.1, .2, .3, .5, .75, 1, 1.5, 2, 3, 5])
    v = np.r_[rate[Z], rate[L]]
    lim = lim[(lim > np.quantile(v, .04)) & (lim < np.quantile(v, .97))]
    colours = heat(len(lim) + 1)
    cls = np.r_[0, np.digitize(rate[Z], lim) + 1][lab]
    blocked = np.asarray(pr.blocked).reshape(lab.shape).astype(bool) & (lab == 0)
    m_ = lambda q: np.column_stack([x0 + (q[:, 0] + .5) * t.cell, y0 + (q[:, 1] + .5) * t.cell])
    q = np.pad(lab, 1)  # the outlines: the cell sides between two zones
    (r, c), (r2, c2) = np.nonzero(q[1:] != q[:-1]), np.nonzero(q[:, 1:] != q[:, :-1])
    rings = np.array([x0, y0]) + t.cell * np.concatenate([np.stack([np.column_stack([c - 1, r]), np.column_stack([c, r])], 1),
                                                          np.stack([np.column_stack([c2, r2 - 1]), np.column_stack([c2, r2])], 1)])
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
    core, window = base.zoom(m)
    vx0, vy0, vx1, vy1 = core.b
    figs = []
    for no, view, cls_, out in ((6, base, cls, blocked), (7, core, cls[window], blocked[window])):
        img = paint(cls_, colours, view.up)
        hatch(img, big(out, view.up))
        sub = (f"{len(Z)} zones, {len(L)} lines and {len(P)} points, numbered by probability\n(1: the most probable). The colour is the priority." if no == 6 else
               f"The most probable ground: {m[window].sum():.0%} of the POA in the circle.\nThe numbers and the colours of sheet 6.")
        fig, ax, p, taken = sheet(view, no, "Search partitions" if no == 6 else "Partitions: the core", sub, img, strong=True)
        mm = view.scale / 1000
        ax.add_collection(LineCollection(rings, colors="white", linewidths=2, capstyle="projecting", zorder=3))
        ax.add_collection(LineCollection(rings, colors=INK, linewidths=.7, capstyle="projecting", zorder=3.1))
        for ok, edge in ((~water, INK), (water, "#0050c8")):
            q = [s for s, u in zip(paths, ok) if u]
            ax.add_collection(LineCollection(q, colors=edge, linewidths=3.4, capstyle="round", zorder=4))
            ax.add_collection(LineCollection(q, colors=[colours[i] for i in np.digitize(rate[L][ok], lim)], linewidths=2.1, capstyle="round", zorder=4.1))
            if q:
                e = np.concatenate([s[[0, -1]] for s in q])
                ax.scatter(*e.T, s=7, c="white", edgecolors=edge, linewidths=.7, zorder=4.2)
        for what, (mk, c) in PLACES.items():
            q = at[kind[P] == "P:" + what]
            ax.scatter(*q.T, s=30, marker=mk, c=c, edgecolors="k", linewidths=.7, zorder=8)
        taken += [(x - 1.6 * mm, y - 1.6 * mm, x + 1.6 * mm, y + 1.6 * mm) for x, y in at]
        if no == 6:  # the frame of sheet 7
            ax.add_patch(plt.Rectangle((vx0, vy0), vx1 - vx0, vy1 - vy0, fill=False, ec="white", lw=3, alpha=.8, zorder=6))
            ax.add_patch(plt.Rectangle((vx0, vy0), vx1 - vx0, vy1 - vy0, fill=False, ec=RED, lw=1.3, zorder=6.1))
            put(ax, taken, vx0 + 6 * mm, vy1 + 2 * mm, "sheet 7", 8, color=RED, fontweight="bold")
        lost, shown = [], []
        for _, where, tries, text, size, style, i in todo:  # the best task first; no room: a leader line
            inner = (where[:, 0] > vx0) & (where[:, 0] < vx1) & (where[:, 1] > vy0) & (where[:, 1] < vy1)
            if no == 7:
                where = where[inner]
                if not len(where):
                    continue
                shown.append(i)
            if not any(put(ax, taken, *q, text, size, tries, pad=.08, fontweight="bold", **style) for q in where[::max(1, len(where) // 60)]) \
                    and (no == 7 or not inner[0]):  # on sheet 6, sheet 7 has the numbers of the core that do not fit
                lost.append((where[0], text, size, style))
        missed = [text for q, text, size, style in lost if not put(ax, taken, *q, text, size, FAR, pad=.08, leader=True, fontweight="bold", **style)]
        if missed:
            print(f"sheet {no}: no room for the number of", ", ".join(missed))
        y = heading(p, 244, "Priority: POA found per hour of search (%/h)")
        y = ramp(p, y, colours, ["0", *(f"{v:g}" for v in lim), "more"], "The detectable POA of the task over its search time (one team, one pass).")
        y = heading(p, y - 3, "The first tasks by priority" if no == 6 else "The first tasks on this sheet")
        tag = {q[6]: q[3] for q in todo}
        first = list(tag)[:16] if no == 6 else shown[:28]
        y = table(p, y, ("task", "size", "minutes", "POA found", "%/h"),
                  [(tag[i], size_[i], f"{pr.serv_t[i] / 60:.0f}", f"{100 * pr.prize[i]:.2f}%", f"{rate[i]:.1f}") for i in first],
                  ((6, "left"), (38, "right"), (62, "right"), (92, "right"), (118, "right")), step=4.6 if no == 6 else 4.1)
        legend(p, y - 1, [Patch(fc=colours[len(colours) // 2], ec=INK, lw=.9, label="Z: zone"),
                          *(Line2D([], [], color=colours[-2], lw=2.1, path_effects=[withStroke(linewidth=3.6, foreground=c)], label=s) for c, s in ((INK, "L: trail"), ("#0050c8", "L: stream, power line"))),
                          *(Line2D([], [], marker=mk, ls="", ms=6, color=c, mec="k", mew=.6, label=f"P: {k}") for k, (mk, c) in PLACES.items() if (kind[P] == "P:" + k).any()),
                          Patch(fc=".9", ec=".45", hatch="/////", lw=0, label="impassable"), *key("path", "track", "road", "stream", "rail", "rings", "ipp")], 3, 7.2)
        if no == 6:
            p.text(6, y - 28, "A point can have more than one place of sheet 3 (one kind, within 30 m). A place that no\nteam can reach and leave in the time of the search is not a task.", fontsize=6.8, color=GREY, va="top", linespacing=1.4)
        figs.append(fig)
    return figs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(DEFAULT_DATASET))
    ap.add_argument("--cell", type=float, default=10.0)
    ap.add_argument("--victim", default="hiker", type=prior.victim_arg)
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"))
    a = ap.parse_args()
    victim, out = a.victim, Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t = from_sarenv(a.dataset, "medium", cell=a.cell)
    maps, parts = prior.model(t, victim)  # the production prior: as sarfoot.poa and sarfoot.run
    m = prior.composite(maps)
    m /= m.sum()
    base = Base(t)
    pr = Problem(replace(t, prob=m), a.teams, a.hours, plan=False)
    pages = [satellite(base, m, parts["row"]), fastest(base, m), features(base, m), altitude(base, m), poa(base, m, parts["t"][:m.size].reshape(m.shape) / 60),
             *partitions(base, pr, m)]
    save(pages, out / "maps.pdf", 200)
    print(f"wrote {out}/maps.pdf")
