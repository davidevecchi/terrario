"""The images of the wiki (wiki/img/).

    python scripts/maps.py && python scripts/wiki_images.py

plan.png: the tasks, a CC plan and an NSGA-II plan in the default area (Val Gardena), as Fig. 1 of the report. planners.png: greedy's plan against the same CC plan.
The others: sheets of OUT/maps.pdf.
"""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from report_data import fig_map

from sarfoot import ALGOS, Problem, from_sarenv
from sarfoot.algos.nsga2 import nsga2
from sarfoot.cli import DEFAULT

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT.parent / "wiki" / "img"
SHEETS = {1: "features", 2: "satellite", 4: "walking-speed", 5: "prior", 6: "tasks"}  # sheet of maps.pdf: image


def png(pdf, page, name, width):
    subprocess.run(["pdftoppm", "-png", "-r", "250", "-f", str(page), "-l", str(page), "-singlefile", pdf, IMG / name], check=True)
    im = Image.open(IMG / f"{name}.png").convert("RGB")
    im.resize((width, round(im.height * width / im.width)), Image.LANCZOS).quantize(256, kmeans=3, dither=0).save(IMG / f"{name}.png", optimize=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "out"), help="the folder of maps.pdf")
    out = Path(ap.parse_args().out)
    IMG.mkdir(exist_ok=True)
    for page, name in SHEETS.items():
        png(out / "maps.pdf", page, name, 1400)
    t = from_sarenv(DEFAULT, "medium", victim="hiker")
    p, rng = Problem(t, 4, 4.0), np.random.default_rng(0)
    near, *_, level = max((x for x in nsga2(p, rng, evals=3000) if x[2] <= 1), key=lambda x: x[1])  # the plans of one Problem only: they are task numbers
    greedy, cc = ALGOS["greedy"](p), ALGOS["cc"](p, rng, evals=3000)
    title = lambda name, s: f"{name}: find {100 * p.fitness(s):.1f} %"
    for name, plans in (("plan", [("(b) A plan of CC", p, cc), ("(c) NSGA-II: at most 1 h off the trails", p.at_level(level), near)]),
                        ("planners", [(title("(b) Greedy", greedy), p, greedy), (title("(c) CC", cc), p, cc)])):
        fig_map(p, plans, out / f"{name}.pdf")
        png(out / f"{name}.pdf", 1, name, 1600)
