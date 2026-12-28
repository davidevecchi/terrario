"""A population of different lost persons (a prototype): each has own rules (agents.GENES), and selection and mutation change the
population until it gives together the shares of the usual prior. The walk is agents._run. wiki: Lost-person prior, Results."""
import numpy as np

from . import agents, prior
from .agents import GENES, PARAMS

G_LO, G_HI = np.array([*GENES.values()], float).T


def strategies(victim="hiker"):
    """(rows of GENES, their shares): Hill's strategies as Koester gives them. The shares: Hashimoto et al. 2022, hikers
    (random .055, route .377, direction .559, view enhancing .006; staying put is Koester's mobility of 0 h)."""
    p = PARAMS[victim]
    x = [[2, p["persist"], 0, 0, p["uphill"]], [2, p["persist"], 0, 8, p["uphill"]], [0, 0, p["focus"], 0, p["uphill"]], [2, 0, 0, 0, 4]]
    x = np.array([[*r, p["pace"], 0.5, 0] for r in x], float)
    share = np.array([.055, .377, .559, .006])
    return x, share / share.sum()


def founders(n, rng, victim="hiker"):
    """n people (rows of GENES): strategies() with noise."""
    x, share = strategies(victim)
    x = x[rng.choice(4, n, p=share)] + rng.normal(0, 0.1, (n, len(G_LO))) * (G_HI - G_LO)
    x[:, 7] = rng.uniform(0, 2, n)  # before: no source
    return np.clip(x, G_LO, G_HI)


def target(terrain, victim="hiker"):
    """The usual prior (prior.model): Koester's tables, adapted to the ground of this area."""
    m = prior.composite(prior.model(terrain, victim)[0])
    return m / m.sum()


def _bins(terrain, victim, m, cells, gone):
    """Per table (distance, elevation, category): the bin of each person, the share of the target map m in each bin, and who
    counts. Who left the circle is in one more distance bin, with Koester's share past the radius."""
    k = terrain.koester
    km = prior.quantiles(victim, k["env"], k["climate"])
    past = 1 - np.interp(k["radius_km"], [0, *km], [0, *prior.Q])
    dh = terrain.elev - terrain.elev[terrain.start]
    maps = [prior.distance_bins(terrain.distance_km(), victim, k["env"], k["climate"])[0],  # fine: they see a peak at the IPP
            np.where(dh > prior.SAME_M, 0, np.where(dh < -prior.SAME_M, 1, 2))]
    if terrain.category is not None:
        maps.append(terrain.category.astype(int))
    out = [(x.ravel()[cells], np.bincount(x.ravel(), m.ravel()), ~gone) for x in maps]
    b, share, _ = out[0]
    out[0] = np.where(gone, len(share), b), np.r_[share * (1 - past), past], np.ones(len(gone), bool)
    return out


def fitness(bins):
    """(per person: the target's share of the bin where the person ended / the population's share there, the product over
    the tables; the gap: the total variation distances, summed). It is fitness sharing: an outcome that is too rare reproduces, a crowded
    one dies out."""
    f, gap = np.ones(len(bins[0][0])), 0.0
    for b, share, m in bins:
        now = np.bincount(b[m], minlength=len(share)) / max(m.sum(), 1)
        f[m] *= share[b[m]] / now[b[m]]
        gap += np.abs(now - share).sum() / 2
    return f, gap


def evolve(terrains, rng, victim="hiker", n=3000, gens=30, off=()):
    """A population of n different people (rows of GENES) that together give the shares of target() on these areas: a GA with
    fitness-proportionate selection (fitness(), the geometric mean over the areas) and Gaussian mutation (no
    crossover: it did not help, wiki Results). The time moving and the bearing are no genes: each life draws them, so selection does not change Koester's mobility.
    Returns (the generation with the lowest mean gap, the gap of every generation). off (names of genes held at 0) is for the ablation."""
    hi = np.where(np.isin([*GENES], off), 0, G_HI)
    x, best, log = np.minimum(founders(n, rng, victim), hi), None, []
    maps = [target(t, victim) for t in terrains]
    for i in range(gens):
        f, gaps = np.ones(n), []
        for t, m in zip(terrains, maps):
            (pos,), cell, gone, _ = agents._run(t, victim, n, (None,), t.koester["climate"], int(rng.integers(2 ** 31)), x)
            fit, gap = fitness(_bins(t, victim, m, cell[pos], gone))
            f, gaps = f * fit, [*gaps, gap]
        log.append(float(np.mean(gaps)))
        if log[-1] <= min(log):
            best = x
        f **= 1 / len(terrains)
        x = x[rng.choice(n, n, p=f / f.sum())]
        x = np.clip(x + rng.normal(0, 0.05, x.shape) * (G_HI - G_LO), G_LO, hi)
    return best, log
