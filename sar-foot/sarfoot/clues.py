"""Clues as an inverse problem: which walks explain all the clues together? (wiki: Italian SAR cases, proposal 1)

A person is all the chance of one walk: a latent vector z (decode: the strategy, the genes of agents.GENES, the time
moving, the bearing) and the noise of each step. A clue gives each walk a likelihood.
- Koester correction: the walks stop too often on slow ground. Thus each walk also has the weight Koester's prior / share of
  the walks, at its stop: with no clue, the map is Koester's (correction).
- Default: draw persons from the prior and weight each walk by the product of its likelihoods (a particle filter).
- Option, for when the weights collapse (fewer than ESS_MIN effective walks): evolve the walks (_evolve). It finds more
  walks that explain all the clues, but the map was not better in the test (wiki: Results). Selection goes in steps from
  no clue to all the clues; niches (walks that stop in the same place) keep the small hypotheses; a mutation changes the
  genes a little, or lets the person leave its path at a random step. A Metropolis test accepts it, and the selection
  keeps the weights: thus the result is the posterior, not only good walks (a sequential Monte Carlo sampler, Del Moral
  et al. 2006).

python -m sarfoot.clues --point 11.150,46.065 --clue message,11.158,46.071,h=2 --clue object,11.161,46.074
"""
import argparse
from pathlib import Path

import numpy as np
from scipy.special import logsumexp, ndtr

from . import agents, population, prior

# Per kind of clue: (sigma m, chance that it is false). No source gives them: assumptions. The sector kinds also take
# bearing= (deg from north), width= (half angle, deg) and range= (m) from their point
KINDS = {"app": (30, .02), "message": (200, .05), "imsi": (150, .1), "camera": (30, .05), "book": (50, .05),
         "witness": (200, .3), "object": (50, .15), "cell": (500, .1), "voice": (100, .3), "dog": (50, .3)}
SECTOR = {"cell": (60, 3000), "voice": (20, 500), "dog": (30, 500)}  # default (width deg, range m)
EDGE_DEG = 10.0  # the soft edge of a sector
ESS_MIN = 200  # fewer effective walks than this: the weights collapsed
NICHE_M, NICHES = 500.0, 6  # walks that stop within NICHE_M are one niche
DIM = 1 + len(agents.GENES) + 2  # z: strategy, genes, time moving, bearing
STEPS = 512  # steps of a walk whose noise is inherited; the later ones are drawn again in each mutation
MOVES = 4  # mutations after each selection


def clue(kind, at, hours=None, **kw):
    """A clue. at: (row, col). hours: after the person left the IPP (None: at some time of the walk)."""
    sigma, false = KINDS[kind]
    width, reach = SECTOR.get(kind, (None, None))
    return {"kind": kind, "at": at, "hours": hours, "sigma": sigma, "false": false,
            **({"bearing": 0.0, "width": width, "range": reach} if width else {}), **kw}


def log_kernel(c, cells, W, cell_m):
    """<= 0 per flat cell: how well a person there explains the clue (log)."""
    r, col = np.divmod(cells, W)
    dy, dx = (r - c["at"][0]) * cell_m, (col - c["at"][1]) * cell_m  # row 0 south: +row is north
    d = np.hypot(dx, dy)
    if "bearing" not in c:
        return -d ** 2 / (2 * c["sigma"] ** 2)
    off = np.abs((np.degrees(np.arctan2(dx, dy)) - c["bearing"] + 180) % 360 - 180)
    off = np.where(d > 0, np.maximum(off - c["width"], 0), 0)
    return -(off / EDGE_DEG) ** 2 / 2 - (np.maximum(d - c["range"], 0) / c["sigma"]) ** 2 / 2


class _Track:
    """agents._run's track: per clue and walk, the best log kernel so far (no hours) or the cell at its hour. No path is kept."""

    def __init__(self, terrain, clues, n):
        self.cell = np.r_[np.arange(terrain.prob.size), terrain.level_nodes()[0]]  # node -> cell, as agents._net
        self.W, self.m, self.clues = terrain.prob.shape[1], terrain.cell, clues
        start = terrain.start[0] * self.W + terrain.start[1]
        self.state = [np.full(n, log_kernel(c, start, self.W, self.m)) if c["hours"] is None else np.full(n, start)
                      for c in clues]

    def append(self, step):
        idx, node, t = step
        cells = self.cell[node]
        for c, s in zip(self.clues, self.state):
            if c["hours"] is None:
                s[idx] = np.maximum(s[idx], log_kernel(c, cells, self.W, self.m))
            else:
                m = t <= c["hours"] * 3600
                s[idx[m]] = cells[m]

    def logs(self):
        """(clues, n) log kernels."""
        return [s if c["hours"] is None else log_kernel(c, s, self.W, self.m) for c, s in zip(self.clues, self.state)]


def loglike(clues, logk, beta=1.0):
    """The log product over the clues of (1 - false) * kernel^beta + false: a false clue says nothing. beta < 1 makes
    each clue wider (sigma / sqrt(beta)); 0: no clue."""
    f = np.array([c["false"] for c in clues])[:, None]
    with np.errstate(divide="ignore"):  # false = 1
        return np.logaddexp(np.log(f), np.log1p(-f) + beta * logk).sum(0)


def decode(z, victim="hiker"):
    """z (n, DIM) -> (rows of GENES, life for agents._run). z ~ N(0, 1) gives population.founders, the time moving from
    Koester's quartiles and a uniform bearing."""
    x, share = population.strategies(victim)
    u = ndtr(z)
    g = x[np.minimum(np.searchsorted(np.cumsum(share), u[:, 0]), len(share) - 1)] \
        + 0.1 * (population.G_HI - population.G_LO) * z[:, 1:-2]
    before = list(agents.GENES).index("before")
    g[:, before] = 2 * u[:, 1 + before]
    return np.clip(g, population.G_LO, population.G_HI), {"u": u[:, -2], "bearing": 2 * np.pi * u[:, -1]}


def walks(terrain, clues, z, seed, victim="hiker", **life):
    """(stop cell, left the circle, (clues, n) log kernels, agents._run's life) of the walk of each z."""
    genes, own = decode(z, victim)
    life = {**own, **life}
    track = _Track(terrain, clues, len(z))
    (pos,), cell, gone, _ = agents._run(terrain, victim, len(z), (None,), terrain.koester["climate"], seed, genes,
                                        track=track, life=life)
    return cell[pos], gone, np.array(track.logs()).reshape(len(clues), len(z)), life


def normalise(logw):
    """(weights, sum 1; effective sample size)."""
    w = np.exp(logw - logsumexp(logw))
    return w, 1 / (w ** 2).sum()


def niches(cells, w, W, cell_m):
    """A niche id per walk: the heaviest walk leads a niche, the next heaviest one farther than NICHE_M leads the next,
    at most NICHES; each walk joins the nearest leader."""
    rc = np.column_stack(np.divmod(cells, W)) * cell_m
    lead = []
    for i in np.argsort(-w):
        if all(np.hypot(*(rc[i] - rc[j])) > NICHE_M for j in lead):
            lead.append(i)
            if len(lead) == NICHES:
                break
    return np.argmin([np.hypot(*(rc - rc[j]).T) for j in lead], axis=0)


_KOESTER = {}


def _koester(terrain, victim, sigma_m):
    """(Koester's prior before any search, smoothed as the walks; the chance outside the circle)."""
    key = id(terrain), victim, sigma_m
    if key not in _KOESTER:
        m = terrain.prob if terrain.category is None else population.target(terrain, victim)  # synthetic(): its own prior
        k = terrain.koester
        _KOESTER.clear()  # one terrain at a time
        _KOESTER[key] = (agents.spread(terrain, np.arange(m.size), sigma_m, m.ravel()),
                         1 - float(prior.cdf(k["radius_km"], victim, k["env"], k["climate"])), terrain)  # the terrain stays alive: its id is unique
    return _KOESTER[key][:2]


def correction(terrain, cells, gone, victim="hiker", sigma_m=90.0):
    """A function (cells, gone) -> log weight, from the stops of walks without clues: with these weights, the stops follow
    Koester's prior, and the share that leaves the circle is his. Only how much a walk counts changes, not its path."""
    target, past = _koester(terrain, victim, sigma_m)
    out = gone.mean()
    if out == 1:
        raise ValueError("all the walks leave the circle: take a larger area")
    one = terrain.cell ** 2 / (2 * np.pi * sigma_m ** 2) / (~gone).sum()  # the peak of a single walk: no share is below it
    ratio = np.log(np.maximum(target, 1e-12) / np.maximum(agents.spread(terrain, cells[~gone], sigma_m), one)).ravel()
    inside = np.log((1 - past) / (1 - out)) if out > 0 else 0.0  # no walk left (an area without a circle): no share outside
    inside -= np.log(np.exp(ratio[cells[~gone]]).mean())
    outside = np.log(max(past, 1e-12) / out) if out > 0 else -np.inf
    return lambda c, g: np.where(g, outside, inside + ratio[c])


def _evolve(terrain, clues, n, ratio, rng, victim, fix):
    """n walks and their weights, from the posterior. Each generation raises beta (loglike) as far as half of the walks
    stays effective, selects, and mutates MOVES times. ratio: agents._run's. fix: correction().
    Returns (cells, gone, log kernels, w, walk ids, the number of simulated walks)."""
    def walk(z, noise):
        return walks(terrain, clues, z, int(rng.integers(2 ** 31)), victim, noise=noise, ratio=ratio)[:3]

    z, noise = rng.standard_normal((n, DIM)), rng.random((n, STEPS), np.float32)
    cells, gone, logk = walk(z, noise)
    ids, w, beta, gens = np.arange(n), normalise(fix(cells, gone))[0], 0.0, 0
    while beta < 1:
        gens += 1
        logw = np.log(np.maximum(w, 1e-300)) - loglike(clues, logk, beta)

        def after(b):
            return normalise(logw + loglike(clues, logk, b))

        goal = after(beta)[1] / 2
        if after(1.0)[1] >= goal:
            beta = 1.0
        else:
            lo, hi = np.log(max(beta, 1e-9)), 0.0
            for _ in range(30):  # in log beta: the first steps are very small
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if after(np.exp(mid))[1] >= goal else (lo, mid)
            beta = max(np.exp(lo), beta * 1.01)
        w, _ = after(beta)
        # selection: a niche gets places with the root of its weight (fitness sharing); the walks carry the rest as weight
        mass = np.bincount(label := niches(cells, w, terrain.prob.shape[1], terrain.cell), w)[label]
        r = w / np.sqrt(np.maximum(mass, 1e-300))
        r /= r.sum()
        i = np.minimum(np.searchsorted(np.cumsum(r), (rng.random() + np.arange(n)) / n), n - 1)  # systematic
        w = w[i] / r[i]
        w /= w.sum()
        z, noise, cells, gone, logk, ids = z[i], noise[i], cells[i], gone[i], logk[:, i], ids[i]
        for k in range(MOVES):  # each keeps the prior of the walk: the Metropolis test needs only the rest
            z2, noise2 = z, noise.copy()
            if k % 2:
                s = 10 ** rng.uniform(-2, 0, (n, 1))
                z2 = np.sqrt(1 - s ** 2) * z + s * rng.standard_normal(z.shape)
            else:  # leave the path at a random step
                new = np.arange(STEPS) >= (STEPS ** rng.random(n)).astype(int)[:, None] - 1
                noise2[new] = rng.random(int(new.sum()), np.float32)
            c2, g2, k2 = walk(z2, noise2)
            ok = np.log(rng.random(n)) < loglike(clues, k2, beta) + fix(c2, g2) \
                - loglike(clues, logk, beta) - fix(cells, gone)
            z, noise = np.where(ok[:, None], z2, z), np.where(ok[:, None], noise2, noise)
            cells, gone, logk = np.where(ok, c2, cells), np.where(ok, g2, gone), np.where(ok, k2, logk)
            ids = np.where(ok, ids.max() + 1 + np.arange(n), ids)
    return cells, gone, logk, w, ids, n * (1 + gens * MOVES)


def posterior(terrain, clues, n=20000, victim="hiker", evolve=False, seed=0, sigma_m=90.0, koester=True):
    """Where the person is, given the clues. evolve: after the reweighting, evolve n / 4 walks
    (_evolve). koester: the correction(). Returns {"map": (H, W), sum 1, the person in the circle; "row": the chance outside it;
    "ess": the effective walks (copies count once); "support": those that explain all the clues; "evolved"; "walks":
    the simulated walks; "cells", "gone", "w": the weighted stops}."""
    rng = np.random.default_rng(seed)
    cells, gone, logk, life = walks(terrain, clues, rng.standard_normal((n, DIM)), int(rng.integers(2 ** 31)), victim)
    fix = correction(terrain, cells, gone, victim, sigma_m) if koester else lambda c, g: np.zeros(len(c))
    w, ess = normalise(loglike(clues, logk) + fix(cells, gone))
    _, support = normalise(logk.sum(0) + fix(cells, gone))
    total = n
    evolved = bool(clues) and evolve
    if evolved:
        ratio = life["sums"][0] / life["sums"][1] if life["sums"][1] > 0 else 1.0
        cells, gone, logk, w, ids, more = _evolve(terrain, clues, max(n // 4, 100), ratio, rng, victim, fix)
        total += more
        same = np.unique(ids, return_inverse=True)[1]
        true = w * np.exp(logk.sum(0) - loglike(clues, logk))  # the part in which no clue is false
        ess, support = (x.sum() ** 2 / max((np.bincount(same, x) ** 2).sum(), 1e-300) for x in (w, true))
    if w[~gone].sum() == 0:
        raise ValueError("all the walks that explain the clues leave the circle: take a larger area")
    return {"map": agents.spread(terrain, cells[~gone], sigma_m, w[~gone]), "row": float(w[gone].sum()),
            "ess": float(ess), "support": float(support), "evolved": evolved, "walks": total, "cells": cells, "gone": gone, "w": w}


def hypotheses(res, cell_m):
    """[((row, col), probability within NICHE_M of it)]: the highest peak of the map, then the highest one farther than
    NICHE_M from it, and so on, at most NICHES. A cell counts for the first peak only."""
    left = res["map"] * (1 - res["row"])
    rr, cc = np.indices(left.shape)
    out = []
    while len(out) < NICHES and left.max() > 0:
        r, c = map(int, np.unravel_index(left.argmax(), left.shape))
        near = np.hypot(rr - r, cc - c) * cell_m <= NICHE_M
        out.append(((r, c), float(left[near].sum())))
        left = np.where(near, 0, left)
    return out


def parse(text, terrain):
    """kind,lon,lat[,h=..][,sigma=..][,false=..][,bearing=..][,width=..][,range=..]"""
    from pyproj import Transformer
    try:
        kind, lon, lat, *rest = text.split(",")
        lon, lat, kw = float(lon), float(lat), {k: float(v) for k, v in (x.split("=") for x in rest)}
    except ValueError:
        raise SystemExit(f"--clue {text}: write it as kind,lon,lat[,option=number]") from None
    if kind not in KINDS:
        raise SystemExit(f"--clue {text}: the kind is one of {', '.join(KINDS)}")
    bad = kw.keys() - {"h", "sigma", "false", *(("bearing", "width", "range") if kind in SECTOR else ())}
    if bad or (kind in SECTOR and kind != "cell" and "bearing" not in kw):
        raise SystemExit(f"--clue {text}: " + (f"unknown {', '.join(bad)}" if bad else "needs bearing="))
    if not 0 < kw.get("false", .5) <= 1:
        raise SystemExit(f"--clue {text}: false must be in (0, 1]")
    if not all(kw.get(k, 1) > 0 for k in ("sigma", "width", "range")) or kw.get("h", 0) < 0:
        raise SystemExit(f"--clue {text}: sigma, width and range must be above 0, h not below 0")
    x, y = Transformer.from_crs("EPSG:4326", terrain.crs, always_xy=True).transform(lon, lat)
    at = (int((y - terrain.bounds[1]) // terrain.cell), int((x - terrain.bounds[0]) // terrain.cell))
    if kind == "cell" and "bearing" not in kw:
        kw["width"] = 180.0  # no azimuth: the whole circle
    if kind not in SECTOR and not (0 <= at[0] < terrain.prob.shape[0] and 0 <= at[1] < terrain.prob.shape[1]):  # a mast can be outside
        raise SystemExit(f"--clue {text}: the place is outside the area: check lon,lat, or take a larger --size")
    return clue(kind, at, kw.pop("h", None), **kw)


def plot(terrain, clues, res, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource

    from .cmap import SUNSET
    from .plots import save

    fig, ax = plt.subplots(figsize=(8, 8))
    ax.imshow(LightSource(315, 45).hillshade(terrain.elev, dx=terrain.cell, dy=-terrain.cell), cmap="gray", origin="lower", alpha=0.6)
    m = res["map"]
    ax.imshow(np.ma.masked_less(m, m.max() / 100), cmap=SUNSET, origin="lower", alpha=0.7)
    ax.contour(terrain.trail > 0, levels=[0.5], colors="white", linewidths=0.4, origin="lower")
    ax.plot(terrain.start[1], terrain.start[0], "c*", ms=12)
    for c in clues:
        ax.plot(c["at"][1], c["at"][0], "ko", mfc="none", ms=9)
        ax.annotate(c["kind"] + ("" if c["hours"] is None else f" {c['hours']:g} h"), c["at"][::-1], fontsize=8)
    ax.set_title(f"after {len(clues)} clues: {res['row']:.0%} outside the circle, {res['ess']:.0f} effective walks"
                 + (" (evolved)" if res["evolved"] else ""), fontsize=10)
    ax.set_axis_off()
    save(fig, path, 130)


def main():
    from .terrain import SIZES, from_point, from_sarenv
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--dataset", help="a SAREnv dataset folder")
    where.add_argument("--point", help="lon,lat of the IPP (or of the car)")
    ap.add_argument("--clue", action="append", required=True,
                    help=f"kind,lon,lat[,h=hours since the IPP][,sigma=m][,false=0..1][,bearing=deg,width=deg,range=m]; kind: {', '.join(KINDS)}")
    ap.add_argument("--victim", default="hiker", choices=list(agents.PARAMS))
    ap.add_argument("--size", default="medium", choices=SIZES)
    ap.add_argument("--n", type=int, default=20000, help="walks")
    ap.add_argument("--evolve", action="store_true", help="evolve the walks: more of them explain all the clues (about 5 x the time)")
    ap.add_argument("--no-koester", action="store_true", help="the plain walks, without the correction to Koester's prior")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"), help="output folder (default: sar-foot/out)")
    a = ap.parse_args()
    t = from_sarenv(a.dataset, a.size, a.victim) if a.dataset else \
        from_point(*map(float, a.point.split(",")), size=a.size, victim=a.victim)
    clues = [parse(x, t) for x in a.clue]
    res = posterior(t, clues, a.n, a.victim, a.evolve, seed=a.seed, koester=not a.no_koester)
    print(f"effective walks {res['ess']:.0f} ({res['walks']} simulated), {res['support']:.0f} explain all the clues" + ("  (evolved)" if res["evolved"] else "")
          + f"   outside the circle {res['row']:.0%}")
    if min(res["ess"], res["support"]) < ESS_MIN:
        print("few walks: the clues can conflict; try a larger --n or --evolve, or a larger sigma or false")
    for cell, p in hypotheses(res, t.cell):
        lon, lat = t.to_wgs84(*cell)
        print(f"  hypothesis {p:5.1%} within {NICHE_M:g} m of {float(lon):.5f},{float(lat):.5f}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plot(t, clues, res, out / "clues.pdf")
    np.save(out / "clues.npy", res["map"])
    print(f"wrote {out}/clues.pdf, clues.npy")


if __name__ == "__main__":
    main()
