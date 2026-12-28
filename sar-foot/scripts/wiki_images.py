"""The images of the wiki (wiki/img/).

    python scripts/maps.py && python scripts/wiki_images.py      # all
    python scripts/wiki_images.py speed sight                    # only these charts (wiki_charts.CHARTS)

The charts: wiki_charts.py. areas, progress and off-trails need the files of scripts/final.py in out/final. plan.png: the tasks, a CC plan and an NSGA-II plan in the default area (Val Gardena), as Fig. 1 of the report. The others: sheets of OUT/maps.pdf.
"""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from report_data import fig_map
from wiki_charts import CHARTS, draw

from sarfoot import ALGOS, Problem, from_sarenv
from sarfoot.algos.nsga2 import nsga2
from sarfoot.cli import DEFAULT

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT.parent / "wiki" / "img"
SHEETS = {1: "features", 2: "satellite", 4: "walking-speed", 5: "prior", 6: "tasks", 7: "planners"}  # sheet of maps.pdf: image


def png(pdf, page, name, width):
    subprocess.run(["pdftoppm", "-png", "-r", "250", "-f", str(page), "-l", str(page), "-singlefile", pdf, IMG / name], check=True)
    small(name, width)


def small(name, width=None):
    im = Image.open(IMG / f"{name}.png").convert("RGB")
    if width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.quantize(256, kmeans=3, dither=0).save(IMG / f"{name}.png", optimize=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "out"), help="the folder of maps.pdf")
    ap.add_argument("charts", nargs="*", help=f"only these: {', '.join(CHARTS)} (default: every image)")
    a = ap.parse_args()
    if bad := set(a.charts) - set(CHARTS):
        ap.error(f"no chart {', '.join(sorted(bad))}")
    if {"areas", "progress", "off-trails"} & set(a.charts or CHARTS) and not (ROOT / "out/final/runs.csv").exists():
        ap.error("the charts areas, progress and off-trails need out/final: run scripts/final.py first, or name the other charts")
    out = Path(a.out)
    IMG.mkdir(exist_ok=True)
    for name in a.charts or CHARTS:
        draw(name, IMG / f"{name}.png")
        small(name)
    if a.charts:
        raise SystemExit
    for page, name in SHEETS.items():
        png(out / "maps.pdf", page, name, 1400)
    t = from_sarenv(DEFAULT, "medium", victim="hiker")
    p, rng = Problem(t, 4, 4.0), np.random.default_rng(0)
    near, *_, level = max((x for x in nsga2(p, rng, evals=3000) if x[2] <= 1), key=lambda x: x[1])  # the plans of one Problem only: they are task numbers
    fig_map(p, [("(b) A plan of CC", p, ALGOS["cc"](p, rng, evals=3000)), ("(c) NSGA-II: at most 1 h off the trails", p.at_level(level), near)], out / "plan.pdf")
    png(out / "plan.pdf", 1, "plan", 1600)
