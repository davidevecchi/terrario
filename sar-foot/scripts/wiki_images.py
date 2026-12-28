"""The images of the wiki (wiki/img/).

    python scripts/maps.py --dataset ../SAREnv/sarenv_dataset/povo && python scripts/wiki_images.py

plan.png: the tasks, a CC plan and an NSGA-II plan in Val Gardena (dataset 21), as Fig. 1 of the report. The others: sheets of OUT/maps.pdf.
"""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from report_data import fig_map

from sarfoot import ALGOS, Problem, from_sarenv
from sarfoot.algos.nsga2 import nsga2
from sarfoot.terrain import DATASETS

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT.parent / "wiki" / "img"
SHEETS = {1: "features", 4: "walking-speed", 5: "prior", 6: "tasks"}  # sheet of maps.pdf: image


def png(pdf, page, name, width):
    subprocess.run(["pdftoppm", "-png", "-r", "250", "-f", str(page), "-l", str(page), "-singlefile", pdf, IMG / name], check=True)
    im = Image.open(IMG / f"{name}.png").convert("RGB")
    im.resize((width, round(im.height * width / im.width)), Image.LANCZOS).quantize(200).save(IMG / f"{name}.png", optimize=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "out"), help="the folder of maps.pdf")
    out = Path(ap.parse_args().out)
    IMG.mkdir(exist_ok=True)
    for page, name in SHEETS.items():
        png(out / "maps.pdf", page, name, 1400)
    t = from_sarenv(DATASETS / "21", "medium", victim="hiker")
    p, rng = Problem(t, 4, 4.0), np.random.default_rng(0)
    near, *_, level = max((x for x in nsga2(p, rng, evals=3000) if x[2] <= 1), key=lambda x: x[1])  # the plans of one Problem only: they are task numbers
    fig_map(p, [("(b) A plan of CC", p, ALGOS["cc"](p, rng, evals=3000)), ("(c) NSGA-II: at most 1 h off the trails", p.at_level(level), near)], out / "plan.pdf")
    png(out / "plan.pdf", 1, "plan", 1600)
