"""Simulated test of sarfoot.clues (wiki: Italian SAR cases, proposal 1): draw a person from the walk model, hide where it
stops, give clues from its path at the Italian rates, and see where the true place is in the map.

    python scripts/clues.py [--point 11.150,46.065 | --dataset DIR] [--cases 100] [--precise 0] [--jobs N]

Maps: no clue, reweighting (baseline), evolution (only where the baseline's weights collapse; else the same map), and
reweighting with as many walks as the evolution simulated (same cost). Uncorrected: reweighting without the Koester correction.
Measures: the probability on the true place (3 x 3 cells) and the area searched before it, cells in the order of the map
(a stand-in for the time to the find). The truth comes from the same model as the walks: an upper bound on the gain.
"""
import argparse
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from sarfoot import agents, clues, from_point, from_sarenv, synthetic

# share of the cases with this clue (wiki: Italian SAR cases, How often); the phone split into its kinds. The vehicle
# gives the IPP, which is known here
RATES = {"message": .17, "cell": .07, "app": .06, "imsi": .06, "object": .11, "witness": .08, "voice": .07, "dog": .06,
         "camera": .01}


class _Paths(list):
    """agents._run's track, all of it: few persons only."""

    def of(self, i, cell, start):
        """[(hours, cell)] of person i."""
        return [(0.0, start)] + [(t[idx == i][0] / 3600, int(cell[node[idx == i][0]])) for idx, node, t in self if (idx == i).any()]


def case(t, rng, precise, fix=None, n=64):
    """(where the person stops, its clues). fix (clues.correction): of n walks, one is drawn with its weights, thus the persons
    follow Koester's prior; None: the plain walks. None if it left the circle."""
    genes, life = clues.decode(rng.standard_normal((n, clues.DIM)))
    W = t.prob.shape[1]
    track = _Paths()
    (pos,), cell, gone, _ = agents._run(t, "hiker", n, (None,), t.koester["climate"], int(rng.integers(2 ** 31)),
                                        genes, track=track, life=life)
    who = rng.choice(n, p=clues.normalise(fix(cell[pos], gone))[0]) if fix else 0
    if gone[who]:
        return None
    path = track.of(who, cell, t.start[0] * W + t.start[1])
    kinds = ["app"] * precise if precise else [k for k, p in RATES.items() if rng.random() < p]
    out = []
    for kind in kinds:
        hours, at = path[rng.integers(len(path))]
        sigma, false = clues.KINDS[kind]
        if rng.random() < false:  # a false clue: from another place near the IPP
            at = int(rng.choice(t.prob.size, p=t.prob.ravel() / t.prob.sum()))
        r, c = np.divmod(at, W)
        if kind in clues.SECTOR:  # heard or seen from a point at half the range, at a random side
            reach = clues.SECTOR[kind][1]
            b = rng.uniform(0, 360)
            d = rng.uniform(0, reach) / t.cell
            apex = (r - d * np.cos(np.radians(b)), c - d * np.sin(np.radians(b)))
            out.append(clues.clue(kind, apex, None if kind == "dog" else hours, bearing=b))
        else:
            noise = rng.normal(0, sigma / t.cell, 2)
            out.append(clues.clue(kind, (r + noise[0], c + noise[1]), None if kind == "object" else hours))
    return int(cell[pos[who]]), out


def measure(m, cell):
    W = m.shape[1]
    r, c = divmod(cell, W)
    return m[max(r - 1, 0):r + 2, max(c - 1, 0):c + 2].sum(), (m > m[r, c]).sum()


def run(i):
    """Case i: ([(probability, cells before it) of each map], the baseline's weights collapsed, effective walks that explain
    all the clues: reweighting, evolution, same cost; the walks of the evolution)."""
    t, empty, a, fix = CTX
    rng = np.random.default_rng([a.seed, i])
    while not (got := case(t, rng, a.precise, fix)) or not got[1]:  # it left the circle, or no clue: nothing to compare
        pass
    cell, cl = got
    base = clues.posterior(t, cl, a.n, evolve=False, seed=a.seed + i)
    col = min(base["ess"], base["support"]) < clues.ESS_MIN
    evo = clues.posterior(t, cl, a.n, evolve=True, seed=a.seed + i) if col else base
    same = clues.posterior(t, cl, evo["walks"], evolve=False, seed=a.seed + i) if col else base
    plain = clues.posterior(t, cl, a.n, seed=a.seed + i, koester=False)
    return [measure(m, cell) for m in (empty, base["map"], evo["map"], same["map"], plain["map"])], col, \
        (base["support"], evo["support"], same["support"], evo["walks"])


def _init(t, empty, a, plain):
    global CTX
    CTX = t, empty, a, clues.correction(t, *plain) if a.truth == "koester" else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", help="a SAREnv dataset folder")
    ap.add_argument("--point", help="lon,lat of the IPP (default: the offline synthetic area)")
    ap.add_argument("--cases", type=int, default=100)
    ap.add_argument("--precise", type=int, default=0, help="this many app fixes in each case, instead of the Italian rates")
    ap.add_argument("--truth", default="koester", choices=["koester", "walks"], help="the persons: walks weighted to Koester's prior, or the plain walks")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="processes (about 0.3 GB each)")
    a = ap.parse_args()
    t = from_sarenv(a.dataset, victim="hiker") if a.dataset else from_point(*map(float, a.point.split(","))) if a.point else synthetic(seed=a.seed)
    none = clues.posterior(t, [], a.n, seed=a.seed, koester=False)
    empty = clues.posterior(t, [], a.n, seed=a.seed)["map"]
    k = clues._koester(t, "hiker", 90.0)[0]
    print(f"no clue, total variation to Koester's prior: corrected {abs(empty - k).sum() / 2:.3f}, uncorrected {abs(none['map'] - k).sum() / 2:.3f}")
    with ProcessPoolExecutor(a.jobs, initializer=_init, initargs=(t, empty, a, (none["cells"], none["gone"]))) as ex:
        rows, collapsed, support = map(np.array, zip(*ex.map(run, range(a.cases))))
    ha = t.cell ** 2 / 1e4
    for name, m in (("all cases", np.ones(a.cases, bool)), ("collapsed", collapsed)):
        if not m.any():
            continue
        print(f"{name} (n {m.sum()}), walks that explain all the clues, median: reweighting {np.median(support[m, 0]):.0f}, "
              f"evolution {np.median(support[m, 1]):.0f}, same cost {np.median(support[m, 2]):.0f} ({np.median(support[m, 3]):.0f} walks)")
        print(f"  {'':12} {'probability on the true place':>30} {'log10 of it, mean':>18} {'area before it, median ha':>26}")
        for i, what in enumerate(("no clue", "reweighting", "evolution", "same cost", "uncorrected")):
            p = rows[m, i, 0]
            print(f"  {what:12} {p.mean():30.2%} {np.log10(np.maximum(p, 1e-9)).mean():18.2f} {np.median(rows[m, i, 1]) * ha:26.0f}")
    if collapsed.any():  # paired: the same cases
        for i, what in ((1, "reweighting"), (3, "same cost")):
            d = rows[collapsed, 2, 0] - rows[collapsed, i, 0]
            print(f"evolution - {what}, collapsed cases: {d.mean():+.2%} +- {d.std() / len(d) ** .5:.2%} (standard error)")

    d = np.log10(np.maximum(rows[:, 1, 0], 1e-9) / np.maximum(rows[:, 4, 0], 1e-9))
    print(f"reweighting / uncorrected, all cases: x{10 ** d.mean():.2f} (log10 {d.mean():+.3f} +- {d.std() / len(d) ** .5:.3f})")


if __name__ == "__main__":
    main()
