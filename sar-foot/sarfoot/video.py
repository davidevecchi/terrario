"""A GIF or MP4 of the planners side by side: teams walk, the ground they have seen lights up, the bars of the find grow.

    python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --teams 5 --out out/algos.gif      # or .mp4
"""
import argparse
import multiprocessing as mp
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FFMpegWriter
from matplotlib.colors import LightSource, LinearSegmentedColormap, PowerNorm
from matplotlib.patheffects import withStroke

from . import ALGOS, Problem, from_sarenv

NAMES = {"greedy": "Greedy", "climb": "Climb: hill climbing", "ga": "GA: genetic algorithm", "cc": "CC: cooperative coevolution", "aco": "ACO: ant colony",
         "hgs": "HGS: hybrid genetic search", "random": "Random"}  # in the bars: the part before the colon
TEAM = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263")  # and a number: the colours alone are too near
BACK, INK, SOFT = "#191919", "#efefef", "#9c9c9c"
PRIOR = LinearSegmentedColormap.from_list("prior", ["#191919", "#4a3f7a", "#8573d6"])
# one palette for the whole GIF, and no dither noise on the still background
GIF = "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"


def _plan(job):
    p, name, seed, evals = job
    return ALGOS[name](p, rng=np.random.default_rng(seed), evals=evals)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--size", default="medium")
    ap.add_argument("--algos", default="greedy,climb,ga,cc,aco")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--width", type=int, default=1200, help="pixels")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "out" / "algos.gif"), help="a .gif or .mp4 file")
    a = ap.parse_args()
    names = a.algos.split(",")

    terrain = from_sarenv(a.dataset, a.size, victim="hiker")
    p = Problem(terrain, a.teams, a.hours)
    H, W = p.shape
    prior = terrain.prob.sum()
    with mp.get_context("fork").Pool(min(len(names), 5)) as pool:
        plans = pool.map(_plan, [(p, n, a.seed, a.evals) for n in names], chunksize=1)
    runs = {}
    for name, plan in zip(names, plans):
        routes = p.expand(plan)
        ids, ts, pd = p.sightings(routes)
        order = np.argsort(ts)
        runs[name] = {"routes": p.ground(routes), "ids": ids[order], "ts": ts[order], "cum": np.cumsum(p.gain(ids, pd)[order]) / prior}
        print(f"{name}: POS {runs[name]['cum'][-1]:.1%}")

    r, c = np.divmod(np.concatenate([cells for x in runs.values() for cells, _ in x["routes"]]), W)
    x0, x1, y0, y1 = c.min() - 8, c.max() + 8, r.min() - 8, r.max() + 8  # the same window for all
    cols = int(np.ceil(np.sqrt(len(runs) + 1)))
    rows = -(-(len(runs) + 1) // cols)
    w = 12 / cols
    fig, axs = plt.subplots(rows, cols, figsize=(12, rows * (w * (y1 - y0) / (x1 - x0) + .36)), facecolor=BACK, squeeze=False)
    shade = LightSource(315, 45).hillshade(terrain.elev, dx=terrain.cell, dy=-terrain.cell)
    sr, sc = divmod(int(p.hubs[p.start_hub[0]]), W)
    art = {}
    for ax, name in zip(axs.flat, runs):
        ax.imshow(shade, cmap="gray", origin="lower", vmin=-.2, vmax=2.6)
        ax.imshow(terrain.prob, cmap=PRIOR, origin="lower", alpha=.7, norm=PowerNorm(.6, 0, np.quantile(terrain.prob[terrain.prob > 0], .985)))
        ax.imshow(np.ma.masked_equal(terrain.trail > 0, 0), cmap="gray", vmin=0, vmax=2.6, origin="lower", alpha=.6, interpolation="nearest")
        seen = ax.imshow(np.zeros((H, W, 4)), origin="lower")
        lines = [ax.plot([], [], color=TEAM[k % 8], lw=1.7, path_effects=[withStroke(linewidth=3, foreground=BACK)])[0] for k in range(a.teams)]
        ax.plot(sc, sr, "o", ms=8, color=BACK, mec="white", mew=1.8, zorder=4)
        dots = [ax.text(sc, sr, str(k + 1), color="white", fontsize=8, weight="bold", ha="center", va="center", zorder=5, clip_on=True,
                        bbox={"boxstyle": "circle,pad=.22", "fc": TEAM[k % 8], "ec": "white", "lw": .8}) for k in range(a.teams)]
        ax.set(xlim=(x0, x1), ylim=(y0, y1))
        ax.set_title(NAMES.get(name, name), color=INK, fontsize=13, loc="left", pad=5)
        ax.set_axis_off()
        art[name] = seen, lines, dots, ax.set_title("", color=INK, fontsize=13, loc="right", pad=5)
    for ax in axs.flat[len(runs):]:
        ax.set_axis_off()
    fig.subplots_adjust(left=.008, right=.992, top=1 - .3 / fig.get_figheight(), bottom=.01, wspace=.03, hspace=.36 / (fig.get_figheight() / rows - .36))

    box = axs.flat[len(runs)].get_position()
    bar = fig.add_axes([box.x0 + .2 * box.width, box.y0 + .16 * box.height, .66 * box.width, .56 * box.height], facecolor=BACK)
    y = np.arange(len(runs))[::-1]
    bars = bar.barh(y, 0, height=.62, color=SOFT)
    bar.set(xlim=(0, max(x["cum"][-1] for x in runs.values())), xticks=[], ylim=(-.6, len(runs) - .4))
    bar.set_yticks(y, [NAMES.get(n, n).split(":")[0] for n in runs], color=INK, fontsize=11.5)
    bar.tick_params(length=0)
    bar.spines[:].set_visible(False)
    values = [bar.text(0, q, "", color=INK, fontsize=11.5, va="center") for q in y]
    clock = fig.text(box.x0 + .04 * box.width, box.y1 - .1 * box.height, "", color=INK, fontsize=19, va="center")
    fig.text(box.x0 + .04 * box.width, box.y1 - .205 * box.height, "Chance to find the person, if in this area", color=SOFT, fontsize=11, va="center")
    fig.text(box.x0 + .04 * box.width, box.y0 + .07 * box.height, f"SAREnv {Path(a.dataset).name}. {a.teams} teams, circle: start and base.\nLight: ground already seen. Violet: probability.",
             color=SOFT, fontsize=9.5, va="center", linespacing=1.4)

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    dpi = a.width / 12
    fig.set_figheight(2 * round(fig.get_figheight() * dpi / 2) / dpi)  # H.264 needs even sides
    gif = a.out.endswith(".gif")
    writer = FFMpegWriter(fps=a.fps, codec="gif" if gif else "libx264", extra_args=["-filter_complex", GIF] if gif else ["-pix_fmt", "yuv420p"])
    with writer.saving(fig, a.out, dpi):
        for f in range(a.frames + 1 + 2 * a.fps):  # the last frame stays for 2 s
            t = p.budget * min(f, a.frames) / a.frames
            for i, (name, run) in enumerate(runs.items()):
                seen, lines, dots, title = art[name]
                k = np.searchsorted(run["ts"], t, "right")
                img = np.zeros((H, W, 4))
                img.reshape(-1, 4)[run["ids"][:k]] = (1, 1, 1, .3)
                seen.set_data(img)
                for team, (cells, times) in enumerate(run["routes"]):
                    m = max(np.searchsorted(times, t, "right"), 1)
                    rr, cc = np.divmod(cells[:m], W)
                    lines[team].set_data(cc, rr)
                    dots[team].set_position((cc[-1], rr[-1]))
                found = run["cum"][k - 1] if k else 0
                title.set_text(f"{found:.0%}")
                bars[i].set_width(found)
                values[i].set_position((found + .006, y[i]))
                values[i].set_text(f"{found:.1%}")
            clock.set_text(f"{int(t // 3600)} h {int(t % 3600 // 60):02d} min")
            writer.grab_frame()
    print(f"wrote {a.out}, {Path(a.out).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
