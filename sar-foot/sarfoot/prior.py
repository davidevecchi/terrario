"""The lost-person prior: Koester's find statistics (Lost Person Behavior, 2008, from ISRID) on the walking-time graph.

For each subject category (VICTIMS: hiker, gatherer, hunter, climber, dementia, despondent, children, youth) Koester gives where people are found: the
straight distance from the IPP, the find-location category and the elevation change from the IPP. They are shares of
finds, not values per cell. Jacobs (2015, Terrain Based Probability Models for SAR, 1455 ISRID finds) gives the
missing part, the find density per area (PDEN). So:
1. every cell gets one category: the cover class, then the shore of lakes and rivers ("water": found in or at it),
   then OSM structures, roads, canals and ditches (water), streams and linear features (trails, rails, pipelines, power
   lines), each with the same 15 m buffer (mapengine.sar.BUFFER; tunnels and unbuilt rails are not on the ground);
2. the base weight of a node is Koester's mass of its ring (ring_mass()): his distance cdf (cdf(): his quartiles and 95th
   percentile, interpolated) between the node's equal-area walking distance and the one before it (equal_area_km:
   his rings on the walking-time isochrones, with his areas, as the travel-time cost surface of IGT4SAR and the TTCSM).
   The density per area is highest at the IPP and falls off (pp. 64-67, 303: no donut hole); the
   walking time already has the slope, the cover and the trails;
3. times the category factor (pden(): Jacobs' PDEN for trails, roads, water and drainages, one residual PDEN for the
   rest, so that the PDENs give back Koester's find shares) and the relief factor (relief(): Jacobs' low and high
   points, model(relief_on));
4. each distance bin is scaled back to Koester's share (rake(): 8 bins between two of his quantiles, from cdf(), so no
   step at a quartile): the factors move mass inside a ring, not between rings;
5. a share eps is spread evenly over the reachable cells, then the hub (HUB_KM) is searched with a POD (model).
"""
import argparse
from functools import lru_cache

import numpy as np
from mapengine import walk
from mapengine.sar import (
    CATEGORIES,  # the categories on a raster: shared with the engine's overlay
    rank,
)
from sarenv.utils.lost_person_behavior import FEATURE_PROBABILITIES
from scipy import ndimage
from scipy.interpolate import PchipInterpolator
from scipy.sparse.csgraph import dijkstra

assert CATEGORIES == list(FEATURE_PROBABILITIES)  # Koester's find-location categories, in SAREnv's order
Q = (0.25, 0.5, 0.75, 0.95)  # the quantiles Koester reports
SAME_M = 3.048  # 10 ft: Koester: an elevation change of 10 ft or less is "same"
# the hub (immediate area): his 25 % ring, searched thoroughly when it is under 0.3 km (p. 299), else the 300 m search
# (p. 298)
HUB_KM = 0.3
# Jacobs (2015, Terrain Based Probability Models for SAR, Table 1; 1455 ISRID finds of hikers, hunters and gatherers):
# PDEN (find share / area share in a 2 km circle around the finds), (uninjured, injured or dead), of the features by
# our categories (mapengine.sar): linear = trails, road = roads, water = lake shores (his streams of Strahler order
# >= 5: 2 uninjured as lakes, 3.5 injured; our water is mostly lake and river shores: the lakes' value),
# drainage = his drainages (convergence rank > 0.95: mapengine.sar paints them, with the OSM streams). pden() mixes
# the two columns by the victim's status (VICTIMS) and uses them for his group (FOOT); the others get theirs from
# Koester's shares over the US area that his PDENs give the hiker.
JACOBS = dict(linear=(5.0, 7.0), road=(3.0, 1.5), water=(2.0, 2.0), drainage=(1.5, 3.0))
FOOT = ("hiker", "hunter", "gatherer")
EPS = 0.05  # the share of the prior spread evenly over the reachable cells (model())
HUB_POD = 0.6  # the POD at the IPP of the reflex hub search (model(); 0: the prior before any search)
# relief factor (relief()): Jacobs' PDEN by the cell's elevation rank in its 2 km circle (mapengine.sar.rank), on and
# off the trails, (uninjured, injured): low points (rank < 0.2) 1.9, 3.5; high points (rank > 0.9) 1.6, 2.1. Land cover
# and the track offset past ~100 m had no effect (thus no offset marginal)
RELIEF = ((0.2, (1.9, 3.5)), (0.9, (1.6, 2.1)))  # (rank below, PDENs), (rank above, PDENs)

# Koester (2008), temperate domain, mountains where the book splits it; pages in the comments. None: no table.
# km: distance from the IPP (quartiles, 95 %). find: find location (%), from n cases. elev: % uphill, % downhill, % same
# (Koester's sizes of the change are left out: they cover all finds, the circle only the near ones, and fitting both
# piled the road share on the few mid-height roads below a peak). status: % uninjured, injured, dead (wilderness;
# "no trace" left out). mobility: hours moving (quartiles, 95 %; sarfoot.agents). mobility_dry: the dry domain's, where the book has it (hiker, hunter; else the temperate one).
# profile: the walk profile, from the engine's victims table (mapengine.walk.VICTIMS). SAREnv's tables are the hiker's.
# The find and elevation tables of the four child groups are one table (ages 1-12).
_CHILD = dict(n=197, find=dict(structure=29, road=15, linear=14, drainage=9, water=10, brush=1, scrub=2, woodland=13, field=6, rock=1),
              elev=(33, 36, 31))
VICTIMS = {
    "hiker": dict(  # p. 184-185
        km=(1.1, 3.1, 5.8, 18.3), n=312,
        find=dict(structure=13, road=13, linear=25, drainage=12, water=8, brush=2, scrub=3, woodland=7, field=14, rock=4),
        elev=(32, 52, 16), status=(78, 16, 6),
        mobility=(0, 3, 6, 14), mobility_dry=(4, 8, 12, 26)),
    "gatherer": dict(  # p. 180: mushroom and berry pickers; no elevation or mobility table
        km=(1.5, 3.2, 6.4, 12.9), n=10, find=dict(road=30, linear=30, drainage=20, woodland=10, rock=10),
        elev=None, status=(89, 7, 3), mobility=None),
    "hunter": dict(  # p. 194-195
        km=(1.0, 2.1, 4.8, 17.2), n=52,
        find=dict(structure=8, road=33, linear=12, drainage=10, water=20, scrub=2, woodland=12, rock=2),
        elev=(32, 46, 22), status=(86, 9, 4),
        mobility=(0, 4, 8, 26), mobility_dry=(6, 12, 22, 46)),
    "climber": dict(  # p. 157-158; distance, status and mobility: the mountaineers (n 17, 20)
        km=(0.1, 1.0, 3.0, 10.5), n=11, find=dict(linear=18, drainage=9, water=27, woodland=9, field=9, rock=27),
        elev=(20, 30, 50), status=(75, 15, 10),
        mobility=(2, 5.5, 12.25, 57)),
    "dementia": dict(  # p. 164-165
        km=(0.3, 0.8, 1.9, 8.3), n=207,
        find=dict(structure=20, road=18, linear=9, drainage=9, water=7, brush=6, woodland=17, field=14),
        elev=(19, 42, 39), status=(73, 17, 8),
        mobility=(0, 0.25, 3.8, 18)),
    "despondent": dict(  # p. 173-174
        km=(0.3, 1.1, 3.2, 21.6), n=337,
        find=dict(structure=26, road=12, linear=6, drainage=8, water=15, brush=1, woodland=25, field=6, rock=2),
        elev=(31, 36, 33), status=(50, 15, 36), mobility=(0, 2, 5, 20)),
    "child1-3": dict(_CHILD, km=(0.2, 0.3, 0.6, 4.5), status=(87, 6, 6), mobility=(0, 1, 2, 4.3)),  # p. 130-131
    "child4-6": dict(_CHILD, km=(0.2, 0.8, 1.5, 3.7), status=(90, 4, 4), mobility=(0, 1, 2, 4.3)),  # p. 135-136
    "child7-9": dict(_CHILD, km=(0.8, 1.6, 3.2, 11.3), status=(91, 4, 4), mobility=(1, 1, 3, 5.7)),  # p. 140-141
    "child10-12": dict(_CHILD, km=(0.8, 1.6, 3.2, 9.0), status=(93, 4, 2), mobility=(1, 3, 5, 10)),  # p. 145-146
    "youth": dict(  # 13-15, p. 151-152
        km=(0.8, 2.1, 4.8, 21.4), n=59,
        find=dict(structure=25, road=21, linear=13, drainage=8, water=8, scrub=2, woodland=19, field=4),
        elev=(37, 43, 20), status=(92, 6, 2), mobility=(0.1, 3.5, 5, 12)),
}


for _k, _v in VICTIMS.items():
    _v["profile"] = walk.VICTIMS[_k]["profile"]  # one table with the engine (walk_tables.json "victims")

# Koester's distances (km, as VICTIMS "km") on the other terrains, where he prints all four quantiles: his "Flat"
# or "Non-Mtn" column is flat; the dry tables of the gatherer and the children up to 6 have no split ("All"). Same pages as VICTIMS. A missing key: no table.
_DRY = {"gatherer": (1.6, 2.6, 5.8, 11.1), "child1-3": (0.6, 1.3, 3.9, 9.0), "child4-6": (0.6, 1.9, 3.2, 8.2)}
KM = {
    ("flat", "temperate"): {
        "hiker": (0.6, 1.8, 3.2, 9.9), "hunter": (0.6, 1.6, 3.1, 13.7), "dementia": (0.3, 1.0, 2.4, 12.8),
        "despondent": (0.3, 0.8, 2.3, 17.3), "child1-3": (0.2, 0.3, 1.0, 3.2), "child4-6": (0.2, 0.6, 1.5, 6.6),
        "child7-9": (0.2, 0.8, 2.0, 8.0), "child10-12": (0.4, 1.6, 4.8, 10.0), "youth": (0.6, 1.3, 3.2, 10.0)},
    ("mountainous", "dry"): {
        **_DRY, "hiker": (1.6, 3.2, 6.5, 19.3), "hunter": (2.1, 4.8, 8.1, 22.2), "dementia": (1.0, 1.9, 3.1, 6.1),
        "despondent": (0.8, 1.6, 3.4, 18.0), "child7-9": (0.4, 1.2, 3.2, 7.2), "child10-12": (0.8, 2.0, 7.2, 16.1),
        "youth": (2.4, 3.2, 4.8, 11.9)},
    ("flat", "dry"): {
        **_DRY, "hiker": (1.3, 2.1, 6.6, 13.1), "hunter": (1.6, 3.1, 6.4, 11.3), "dementia": (0.5, 1.6, 3.6, 11.8),
        "despondent": (0.5, 1.9, 3.7, 20.7)},
}


@lru_cache
def mix(victim="hiker"):
    """((category, weight), ...) of a victim: a category, or a blend "hunter:0.5,despondent:0.5" of the categories that fit
    the case (Koester p. 315; he rejects a general "other", p. 316). The weights sum to 1."""
    out = {}
    for item in victim.split(","):
        name, _, w = item.strip().partition(":")
        try:
            w = float(w or 1)
        except ValueError:
            w = 0.0
        if name not in VICTIMS or name in out or not 0 < w < np.inf:
            raise ValueError(f"{item!r}: use a category or a blend such as hunter:0.5,despondent:0.5; the categories: {', '.join(VICTIMS)}")
        out[name] = w
    return tuple((v, w / sum(out.values())) for v, w in out.items())


def victim_arg(text):
    """The argparse type of --victim."""
    try:
        mix(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return text


def main_category(victim):
    """The heaviest category of a blend: its walk profile stands for the blend."""
    return max(mix(victim), key=lambda x: x[1])[0]


def _pchip(vals):
    """Koester's cdf through (0, 0) and his 25/50/75/95 % (vals), monotone cubic (PCHIP): the density has no step at a
    quartile. Past vals[-1] it is not defined (NaN): the last 5 % has no shape in his tables."""
    return PchipInterpolator([0, *vals], [0, *Q], extrapolate=False)


def _blend(kms, weights):
    """Quartiles and 95th percentile of a blend of distance distributions (Koester p. 315, "50% Blend"): from the weighted
    mean of their cdfs, not of their quantiles. Past its own 95 % a cdf goes on as the line from its 75 % to its 95 %
    (his tables give no tail), up to 1."""
    x = np.linspace(0, 2 * max(k[-1] for k in kms), 40001)

    def ext(k):
        tail = Q[-1] + (Q[-1] - Q[-2]) / (k[-1] - k[-2]) * (x - k[-1])
        return np.minimum(np.where(x <= k[-1], np.nan_to_num(_pchip(k)(x)), tail), 1)

    m = np.average([ext(k) for k in kms], 0, weights)
    return tuple(float(np.interp(q, m, x)) for q in Q)


@lru_cache
def quantiles(victim="hiker", env="mountainous", climate="temperate"):
    """Koester's distance quartiles and 95th percentile (km) of the victim on this terrain (VICTIMS, KM); of a blend: _blend.
    No table: ValueError, not another category's distances."""
    parts = mix(victim)
    if len(parts) > 1:
        return _blend([quantiles(v, env, climate) for v, _ in parts], [w for _, w in parts])
    v = parts[0][0]
    if (env, climate) == ("mountainous", "temperate"):
        return VICTIMS[v]["km"]
    km = KM[env, climate]
    if v not in km:
        raise ValueError(f"Koester has no distance table for {v} on {env} {climate} terrain; he has: {', '.join(km)}")
    return km[v]


def cdf(d_km, victim="hiker", env="mountainous", climate="temperate"):
    """Koester's share of finds within d_km of the IPP (his straight distance). Past his 95th percentile: 0.95.
    His table has no point inside his 25 % distance q1, thus the shape there is a choice. Inside q1 the density per km²
    is a + b u + c u^2 (u = d^2): it holds his 25 % and meets his curve at q1 in value and slope (no edge on the map).
    It is highest at the IPP (no donut hole, pp. 64-67, 303) but finite: a straight line through (0, 0) would give 1/d
    per km², a spike of most of the mass near the IPP. A blend: the weighted mean of the cdfs (p. 315)."""
    if len(mix(victim)) > 1:
        return sum(w * cdf(d_km, v, env, climate) for v, w in mix(victim))
    km = quantiles(victim, env, climate)
    f, q1 = _pchip(km), km[0]
    U, f1, f2 = q1 ** 2, f.derivative()(q1), f.derivative(2)(q1 + 1e-9)  # his slope and curvature just past q1
    edge, slope = f1 / (2 * np.pi * q1), (f2 * q1 - f1) / (2 * np.pi * U)  # his density per km² at q1 and its d/dd
    a, b, c = np.linalg.solve([[np.pi * U, np.pi * U ** 2 / 2, np.pi * U ** 3 / 3], [1, U, U ** 2], [0, 2 * q1, 4 * q1 * U]],
                              [0.25, edge, slope])
    d = np.clip(d_km, 0, km[-1])
    u = d ** 2
    return np.nan_to_num(np.where(d < q1, np.pi * (a * u + b * u ** 2 / 2 + c * u ** 3 / 3), f(d)))


def ppf(q, victim="hiker", env="mountainous", climate="temperate"):
    """The distance (km) within which Koester finds a share q (at most 0.95): the inverse of cdf()."""
    x = np.linspace(0, quantiles(victim, env, climate)[-1], 20001)
    return np.interp(q, cdf(x, victim, env, climate), x)


def ring_mass(r_km, cell_m, victim="hiker", env="mountainous", climate="temperate"):
    """The mass of each node's ring: cdf(r) - cdf(r'), where r is the node's equal-area distance (equal_area_km) and r'
    the one before it (one cell less of area). The rings keep his areas, thus his shares: per area highest at the IPP,
    falling off, no donut hole (Lost Person Behavior pp. 64-67, 303). 0 where r is NaN."""
    r = np.nan_to_num(r_km)
    inner = np.sqrt(np.maximum(r ** 2 - cell_m ** 2 / np.pi / 1e6, 0))
    return cdf(r, victim, env, climate) - cdf(inner, victim, env, climate)


def shares(victim="hiker"):
    """Koester's printed find-location shares in CATEGORIES order (sum 1). A category he lists with no value is 0.
    Brush holds the scrub share too: one class (p. 85, "scrub is a term used for brush and associated with dry domain
    areas"; mapengine.sar paints shrubland as brush), thus scrub is 0. A blend: the weighted mean."""
    if len(mix(victim)) > 1:
        return sum(w * shares(v) for v, w in mix(victim))
    f = dict(VICTIMS[victim]["find"])
    f["brush"] = f.get("brush", 0) + f.pop("scrub", 0)
    x = np.array([f.get(c, 0) for c in CATEGORIES], float)
    return x / x.sum()


def distance_bins(r_km, victim="hiker", env="mountainous", climate="temperate", n=8):
    """Bin per node (-1 where r_km is NaN) and Koester's share per bin: n bins between two of his quantiles, their shares
    from cdf(), so the density has no step at a quartile. The 5 % past the 95th percentile is one bin. An empty bin
    (finer than the grid) gives its share to the next one."""
    vals = quantiles(victim, env, climate)
    edges = np.r_[np.concatenate([np.linspace(a, b, n, endpoint=False) for a, b in zip([0, *vals[:-1]], vals)]),
                  vals[-1], np.inf]
    share = np.diff(np.r_[cdf(edges[:-1], victim, env, climate), 1.0])
    b = np.where(np.isnan(r_km), -1, np.searchsorted(edges, r_km, "right") - 1)
    full = np.bincount(b[b >= 0], minlength=len(share)) > 0
    g = np.cumsum(np.r_[0, full[:-1]])  # the full bins before each bin: an empty one joins the next full one
    return np.where(b >= 0, g[b], -1), np.bincount(g, share)


def injured(victim="hiker"):
    """Koester's share of the victim's subjects found injured or dead (Jacobs counts the dead as injured)."""
    u, i, f = VICTIMS[victim]["status"]
    return (i + f) / (u + i + f)


def mixed(pair, victim="hiker"):
    """A Jacobs (uninjured, injured) pair mixed by the victim's status: the PDEN of a subject whose status is not known."""
    w = injured(victim)
    return (1 - w) * pair[0] + w * pair[1]


FEATURES = [*JACOBS, "structure"]  # the categories with a PDEN of their own
MIN_N = 14  # Koester prints full statistics from 14 cases on (p. 77): below, a blank in a find table says nothing


def pden(victim):
    """The PDEN per category (CATEGORIES order), made to fit Koester's find shares s. A feature f (JACOBS) gets, for
    Jacobs' group (FOOT), his PDEN mixed by the victim's status; its area share around the US finds is then
    a_f = s_f / PDEN_f (the area Koester's table does not give). Another victim gets s_f / a_f with the hiker's a_f: the
    same US terrain, his own shares. The other categories share the rest: one PDEN, sum(s_rest) / (1 - sum(a_f)), the
    same for each, as Jacobs found no effect of land cover. Thus sum(PDEN x US area) = 1.
    Structures: Jacobs has no number. Their US area is taken as the roads' (on our maps, structure / road area is
    0.73-1.03: chegul, povo, SAREnv 20 and 21). The foot group shares the hiker's PDEN, as for the other features.
    A feature that Koester leaves blank: 0, or the rest's PDEN in a table of fewer than MIN_N finds."""
    # ponytail: structure area = road area; a measured US area if a source gives one
    ix = {c: i for i, c in enumerate(CATEGORIES)}
    s = shares(victim)
    p, a = np.ones(len(CATEGORIES)), np.zeros(len(CATEGORIES))
    hiker = shares("hiker")
    for c in FEATURES:
        i = ix[c]
        ref = "road" if c == "structure" else c
        area = hiker[ix[ref]] / mixed(JACOBS[ref], "hiker")  # around the hikers' finds
        if victim in FOOT:
            p[i] = hiker[i] / area if c == "structure" else mixed(JACOBS[c], victim)
            a[i] = s[i] / p[i]
        elif s[i] > 0 or VICTIMS[victim]["n"] >= MIN_N:
            p[i], a[i] = s[i] / area, area
    feat = np.isin(CATEGORIES, [c for c in FEATURES if victim in FOOT or a[ix[c]] > 0])
    assert a.sum() < 1, f"{victim}: the PDENs need {a.sum():.0%} of the area for Koester's feature shares"
    return np.where(feat, p, s[~feat].sum() / (1 - a.sum()))


def relief(r, victim="hiker"):
    """The relief factor per cell (RELIEF, Jacobs 2015), mixed by the victim's status, from the elevation rank r in the
    cell's 2 km circle (Terrain.rank: mapengine.sar.terrain_ranks)."""
    (lo, f_lo), (hi, f_hi) = RELIEF
    return np.where(r < lo, mixed(f_lo, victim), np.where(r > hi, mixed(f_hi, victim), 1.0))


def factor(cat, rank, victim="hiker"):
    """The category factor times the relief factor, per cell. A low drainage or shore gets the larger of the two, not the
    product: low points overlap the streams and drainages, and Jacobs could not tell the two effects apart (4.4.3, 4.5.2)."""
    p, f = pden(victim)[cat], relief(rank, victim)
    wet = np.isin(cat, [CATEGORIES.index(c) for c in ("drainage", "water")]) & (rank < RELIEF[0][0])
    return np.where(wet, np.maximum(p, f), p * f)


def rest_of_world(row, kept):
    """The share of the finds outside the circle (ROW) after a search that left a share `kept` of the mass inside: a
    search only lowers the mass inside, so the ROW goes up (Koester p. 313; Bayes)."""
    return row / (row + (1 - row) * kept)


def rake(base, inside, b, share):
    """Scale base (a weight >= 0 per node) so that each bin b holds its share; p sums to 1 and is zero outside.
    A bin with no mass inside (past the circle) is dropped and the others renormalised (SAREnv's circles end at a
    Koester quantile, so a truncated bin is exact)."""
    p = np.where(inside, base, 0.0)
    m = inside & (b >= 0)
    s = np.bincount(b[m], p[m], len(share))
    p[m] *= np.divide(share, s, out=np.zeros_like(s), where=s > 0)[b[m]]
    return p / p.sum()


def elevation_split(terrain, m):
    """The mass of the map m in the cells above, below and within SAME_M of the IPP's height: [up, down, same]."""
    dh = terrain.elev - terrain.elev[terrain.start]
    return [m[dh > SAME_M].sum(), m[dh < -SAME_M].sum(), m[abs(dh) <= SAME_M].sum()]


def category_mass(terrain, m):
    """The mass of the map m in each Koester category (CATEGORIES order)."""
    return np.bincount(terrain.category.ravel(), m.ravel(), len(CATEGORIES))


def walk_time(terrain, profile="hiker"):
    """(t, g): the fastest walking time (s) from the IPP to each graph node (Dijkstra on the engine's walk model: slope, cover,
    trails). One function for the model and the plots.
    Steep ground, cliffs and water stop a searcher, but a subject falls or drowns there: a cell with no edge takes the
    time of the nearest cell that has one (g: False on those cells). Its category is the soft factor (Koester)."""
    H, W = terrain.prob.shape
    t = dijkstra(terrain.graph(profile), indices=terrain.start[0] * W + terrain.start[1])
    g = np.isfinite(t[:H * W]).reshape(H, W)
    near = ndimage.distance_transform_edt(~g, return_distances=False, return_indices=True)
    near = np.ravel_multi_index(near, (H, W)).ravel()
    soft = ~g.ravel() & g.any()
    t[:H * W][soft] = t[near[soft]]
    return t, g


def equal_area_km(t, inside, cell, rmax):
    """Koester's rings on the walking-time isochrones, as the travel-time cost surface models of the SAR literature
    (IGT4SAR, the TTCSM): per node, the radius (km) of the disk with the area of the inside nodes reached sooner (t).
    The rings keep his areas, thus his shares (ring_mass); their shape follows the walking time (slope, cover,
    trails). The walking distance itself is always longer than the straight one: his straight-distance cdf on it
    puts the mass too near the IPP. NaN: not inside.
    rmax: the circle's radius (km). The bridge and tunnel nodes add area, so the last ranks pass it; a rank past the last
    Koester quantile would fall in a bin of its own (a few cells, 300x the mass), thus it stays on the edge."""
    out = np.full(len(t), np.nan)
    i = np.flatnonzero(inside)
    o = i[np.argsort(t[i], kind="stable")]
    out[o] = np.minimum(np.sqrt(np.arange(1, len(o) + 1) * cell ** 2 / np.pi) / 1000, rmax * (1 - 1e-9))
    return out


def model(terrain, victim="hiker", walk_dist=True, eps=EPS, hub_pod=HUB_POD, relief_on=True):
    """(maps, parts): Koester's prior on the terrain.
    maps: {level: (H, W)} for levels -1 (tunnels), 0 (ground), +1 (bridges), NaN where the level has no cell; all of
    them sum to 1. A bridge or tunnel cell is a road cell with its own walking time, through the portals.
    parts, per graph node: t (walking time, s), r (equal-area distance, km; NaN outside), inside, radial (Koester's
    ring mass, ring_mass), factor (pden(), with relief_on factor(): no distance), raked (before eps and the hub),
    hub (1 - hub_pod in the hub, else 1), p (the prior); and row: the share of the finds outside the circle (ROW).
    victim: a category or a blend (mix()): the weighted sum of the categories' maps, each with its own share of finds in the
    circle; t, r and walked are the heaviest category's.
    walk_dist: his rings on the walking-time isochrones (else on the straight distance: the baseline).
    hub_pod: the hub (his 25 % ring, at most HUB_KM: R) is searched first (reflex tasking, pp. 297-300), soft:
    POD hub_pod at the IPP, the same effort as the disk of radius R, spread as exp(-(r/R)^2);
    the prior is after it: p (1 - hub_pod) there, renormalised (shifted POA, p. 318). 0: the prior before any search.
    relief_on: with the relief factor (relief(): Jacobs' low and high points; bridges and tunnels: 1).
    The prior is where people are found; it does not change with time (Koester pp. 50-51: the time missing does not
    predict the distance)."""
    k = terrain.koester
    H, W = terrain.prob.shape
    env = (k["env"], k["climate"])
    extra_cell, extra_level = terrain.level_nodes()
    node_cell = np.concatenate([np.arange(H * W), extra_cell])
    node_level = np.concatenate([np.zeros(H * W, np.int8), extra_level])
    d = terrain.distance_km().ravel()[node_cell]
    cat = np.concatenate([terrain.category.ravel(), np.full(len(extra_cell), CATEGORIES.index("road"))])
    elev_rank = np.full(len(node_cell), 0.5)  # no relief on bridges and tunnels
    if relief_on:
        elev_rank[:H * W] = (rank(terrain.elev, terrain.cell) if terrain.rank is None else terrain.rank).ravel()
    walks = {}  # per walk profile: the same Dijkstra for the categories that share it

    def one(v):
        prof = VICTIMS[v]["profile"]
        if prof not in walks:
            walks[prof] = walk_time(terrain, prof)
        t, walked = walks[prof]
        inside = (d <= k["radius_km"]) & np.isfinite(t)  # t: inf where nobody can walk
        r = equal_area_km(t if walk_dist else d, inside, terrain.cell, k["radius_km"])  # his rings: on the isochrones, or straight
        radial = ring_mass(r, terrain.cell, v, *env)
        f = factor(cat, elev_rank, v)  # no distance, no time: rake() puts Koester's rings back
        raked = rake(radial * f, inside, *distance_bins(r, v, *env))
        return dict(t=t, r=r, inside=inside, radial=radial, factor=f, raked=raked, walked=walked,
                    p=(1 - eps) * raked + eps * inside / inside.sum())

    weights = {v: w * float(cdf(k["radius_km"], v, *env)) for v, w in mix(victim)}  # the share of all finds in the circle
    held = sum(weights.values())
    each = {v: one(v) for v in weights}
    parts = dict(each[main_category(victim)])
    for key in ("factor", "raked", "p"):
        parts[key] = sum(w / held * each[v][key] for v, w in weights.items())
    parts["radial"] = sum(w * each[v]["radial"] for v, w in mix(victim))
    parts["inside"] = np.any([x["inside"] for x in each.values()], 0)
    # what the hub search left: a soft hub, coverage c0 exp(-(r/R)^2) with the effort of the hard disk (c0 pi R^2),
    # POD 1 - exp(-c) (exponential detection), thus (1 - hub_pod) at the IPP, fading out past R
    R = min(quantiles(victim, *env)[0], HUB_KM)
    hub = np.where(parts["inside"], (1 - hub_pod) ** np.exp(-(np.nan_to_num(parts["r"], nan=np.inf) / R) ** 2), 1.0)
    p = parts["p"] * hub
    parts.update(hub=hub, p=p / p.sum(), row=rest_of_world(1 - held, p.sum()))
    p = parts["p"]

    maps = {}
    for lev in (-1, 0, 1):
        a = np.full(H * W, np.nan)
        sel = node_level == lev
        np.fmax.at(a, node_cell[sel], p[sel])
        maps[lev] = a.reshape(H, W)
    return maps, parts


def composite(maps):
    """The probability of a map cell: the sum of its levels (ground, bridge, tunnel; 0 where a level has no cell).
    A probability of area is a mass, thus it adds over the levels and the map sums to 1."""
    return sum(np.nan_to_num(maps[j], nan=0) for j in (-1, 0, 1))
