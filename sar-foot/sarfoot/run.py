"""Compare the planners on one scenario.

    python -m sarfoot.run                                   # offline synthetic scenario
    python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4

Prints one row per planner; writes OUT/routes.geojson (WGS84 lines, for a map) and OUT/compare.png.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import ALGOS, Problem, from_sarenv, synthetic
from .cmap import SUNSET
from .terrain import SIZES


def victims_from_prior(terrain, n, rng, uniform=0.1):
    """Lost persons drawn from the prior, a share uniform over the cells with any prior (SAREnv's
    percent_random_samples): a test of the planners against a wrong model."""
    p = terrain.prob.ravel()
    k = rng.binomial(n, uniform)
    return np.concatenate([rng.choice(p.size, n - k, p=p / p.sum()), rng.choice(np.flatnonzero(p > 0), k)])


def plot(terrain, results, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource

    n = len(results)
    cols = min(n, 4)
    fig, axs = plt.subplots((n + cols - 1) // cols, cols, figsize=(4 * cols, 4 * ((n + cols - 1) // cols)), squeeze=False)
    shade = LightSource(315, 45).hillshade(terrain.elev, dx=terrain.cell, dy=-terrain.cell)
    W = terrain.prob.shape[1]
    for ax, (name, (routes, m)) in zip(axs.flat, results.items()):
        ax.imshow(shade, cmap="gray", origin="lower", alpha=0.6)
        ax.imshow(np.ma.masked_equal(terrain.prob, 0), cmap=SUNSET, origin="lower", alpha=0.6)
        ax.contour(terrain.trail > 0, levels=[0.5], colors="white", linewidths=0.4, origin="lower")
        for cells, _ in routes:
            r, c = np.divmod(cells, W)
            ax.plot(c, r, lw=1.2)
        ax.plot(terrain.start[1], terrain.start[0], "c*", ms=10)
        prior = terrain.prob.sum()
        ax.set_title(f"{name}: POS {m['pos'] / prior:.1%}, disc {m['disc'] / prior:.2%}", fontsize=9)
        ax.set_axis_off()
    for ax in axs.flat[n:]:
        ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(path, dpi=130)


def geojson(terrain, results):
    feats = []
    W = terrain.prob.shape[1]
    for name, (routes, _) in results.items():
        for k, (cells, times) in enumerate(routes):
            lon, lat = terrain.to_wgs84(*np.divmod(cells, W))
            feats.append({"type": "Feature", "properties": {"algo": name, "team": k, "minutes": round(times[-1] / 60)},
                          "geometry": {"type": "LineString", "coordinates": np.round(np.column_stack([lon, lat]), 6).tolist()}})
    return {"type": "FeatureCollection", "features": feats}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", help="a SAREnv dataset folder (features.geojson + heatmap.npy); none: synthetic")
    ap.add_argument("--size", default="medium", choices=SIZES)
    ap.add_argument("--cell", type=float, help="grid cell in m (default: the dataset's 30 m; 10 for the fine grid)")
    ap.add_argument("--rescuer", default="hiker", choices=["hiker", "climber"], help="the teams' walk profile")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--sweep", type=float, default=60.0, help="m a team sees across its track")
    ap.add_argument("--pod", type=float, default=0.8, help="probability of detection per pass")
    ap.add_argument("--evals", type=int, default=1500, help="fitness evaluations per metaheuristic")
    ap.add_argument("--victims", type=int, default=500)
    ap.add_argument("--algos", default=",".join(ALGOS))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seeds", type=int, default=1, help="runs to average (plots and GeoJSON: the first)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out"), help="output folder (default: sar-foot/out)")
    a = ap.parse_args()

    t0 = time.time()
    terrain = from_sarenv(a.dataset, a.size, cell=a.cell) if a.dataset else synthetic(seed=a.seed)
    p = Problem(terrain, a.teams, a.hours, a.sweep, a.pod, profile=a.rescuer)
    print(f"grid {terrain.prob.shape} x {terrain.cell:.0f} m, prior in grid {terrain.prob.sum():.1%}, "
          f"{len(p.hubs)} hubs, {p.k} waypoints/team, setup {time.time() - t0:.1f} s")
    prior = terrain.prob.sum()  # POS and disc: shares of the prior inside the area, as 'found'
    names = a.algos.split(",")
    rows = {n: [] for n in names}
    results = {}
    for seed in range(a.seed, a.seed + a.seeds):  # each seed: new lost persons, new planner randomness
        p.victims = victims_from_prior(terrain, a.victims, np.random.default_rng(seed))
        for name in names:
            t0 = time.time()
            routes = p.expand(ALGOS[name](p, rng=np.random.default_rng(seed), evals=a.evals))
            m = p.score(routes)
            rows[name].append([m["pos"] / prior, m["disc"] / prior, m["found"], m["t_find_h"], m["km"], time.time() - t0])
            if seed == a.seed:
                results[name] = p.ground(routes), m
    sd = f" (mean, +- 1 sd over {a.seeds} seeds)" if a.seeds > 1 else ""
    print(f"{'algo':8} {'POS':>13} {'disc':>13} {'found':>13} {'t_find':>7} {'km':>6} {'s':>6}{sd}")
    for name, r in rows.items():
        mu, sdv = np.mean(r, 0), np.std(r, 0)
        print(f"{name:8} {mu[0]:6.2%} ±{sdv[0]:5.2%} {mu[1]:6.2%} ±{sdv[1]:5.2%} {mu[2]:6.1%} ±{sdv[2]:5.1%} "
              f"{mu[3]:6.2f}h {mu[4]:6.1f} {mu[5]:6.1f}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plot(terrain, results, out / "compare.png")
    if terrain.crs:
        (out / "routes.geojson").write_text(json.dumps(geojson(terrain, results)))
    print(f"wrote {out}/compare.png, {out}/routes.geojson")


if __name__ == "__main__":
    main()
