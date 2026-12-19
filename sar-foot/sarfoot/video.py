"""An MP4 of the planners side by side: teams walk, the ground they have seen lights up, the score climbs.

    python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --algos aco,ga,pso,greedy --out out/alto_adige.mp4
"""
import argparse

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FFMpegWriter
from matplotlib.colors import LightSource

from . import ALGOS, Problem, from_sarenv
from .cmap import SUNSET


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--size", default="medium")
    ap.add_argument("--algos", default="aco,ga,pso,greedy")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--frames", type=int, default=240)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out", default="out/alto_adige.mp4")
    a = ap.parse_args()

    terrain = from_sarenv(a.dataset, a.size)
    p = Problem(terrain, a.teams, a.hours)
    H, W = p.shape
    prior = terrain.prob.sum()
    runs = {}
    for name in a.algos.split(","):
        routes = p.expand(ALGOS[name](p, rng=np.random.default_rng(a.seed), evals=a.evals))
        ids, ts, j = p.sightings(routes)
        order = np.argsort(ts)
        gain = p.prob[ids] * p.pod * (1 - p.pod) ** j
        runs[name] = dict(routes=p.ground(routes), ids=ids[order], ts=ts[order], cum=np.cumsum(gain[order]) / prior,
                          disc=(gain * p.lam ** (ts / 3600)).sum() / prior)
        print(f"{name}: final POS {runs[name]['cum'][-1]:.1%}, disc {runs[name]['disc']:.2%}")

    shade = LightSource(315, 45).hillshade(terrain.elev, dx=terrain.cell, dy=-terrain.cell)
    prob = np.ma.masked_equal(terrain.prob, 0)
    n = len(runs)
    cols = 2
    fig, axs = plt.subplots((n + 1) // 2, cols, figsize=(11, 5.6 * ((n + 1) // 2)), dpi=90, squeeze=False)
    fig.patch.set_facecolor("#111")
    colors = ["#00e5ff", "#ffeb3b", "#76ff03", "#ff4081"]
    art = {}
    for ax, (name, r) in zip(axs.flat, runs.items()):
        ax.imshow(shade, cmap="gray", origin="lower")
        ax.imshow(prob, cmap=SUNSET, origin="lower", alpha=0.45, vmax=np.quantile(terrain.prob[terrain.prob > 0], 0.99))
        seen = ax.imshow(np.zeros((H, W, 4)), origin="lower")
        trails = [ax.plot([], [], color=colors[k % 4], lw=1.2)[0] for k in range(a.teams)]
        dots = [ax.plot([], [], "o", color=colors[k % 4], ms=6, mec="white", mew=1)[0] for k in range(a.teams)]
        ax.plot(terrain.start[1], terrain.start[0], "w*", ms=11)
        ax.set_axis_off()
        title = ax.set_title("", color="white", fontsize=12, loc="left")
        art[name] = (seen, trails, dots, title)
    fig.tight_layout()
    clock = fig.text(0.5, 0.005, "", color="white", ha="center", fontsize=11)

    budget = p.budget
    writer = FFMpegWriter(fps=a.fps, codec="libx264", extra_args=["-pix_fmt", "yuv420p"])
    with writer.saving(fig, a.out, 90):
        for f in range(a.frames + 24):  # 1 s hold on the last frame
            t = budget * min(f, a.frames) / a.frames
            for name, r in runs.items():
                seen, trails, dots, title = art[name]
                k = np.searchsorted(r["ts"], t, "right")
                img = np.zeros((H, W, 4))
                img.reshape(-1, 4)[r["ids"][:k]] = (0.0, 1.0, 0.9, 0.85)
                seen.set_data(img)
                for team, (cells, times) in enumerate(r["routes"]):
                    m = np.searchsorted(times, t, "right")
                    rr, cc = np.divmod(cells[:max(m, 1)], W)
                    trails[team].set_data(cc, rr)
                    dots[team].set_data([cc[-1]], [rr[-1]])
                title.set_text(f"{name.upper()}   found {r['cum'][k - 1] if k else 0:.1%}")
            clock.set_text(f"search time {t / 3600:.1f} h of {a.hours:g} h   |   white star: IPP   |   {a.teams} foot teams")
            writer.grab_frame()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
