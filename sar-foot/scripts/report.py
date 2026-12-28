"""The numbers, tables and figures of the course report (report/report.tex), from the files of scripts/final.py, and its PDF.

    python scripts/report.py            # OUT/: numbers.tex, tab_*.tex, the figures, a copy of report.tex, and report.pdf

report.tex has the text: every number in it is \\N{key}, a key of N below. The sentences do not follow the numbers: the asserts check
the main claims, but read the text again after new experiments. The PDF needs tectonic or latexmk; without them, upload OUT to Overleaf.
"""
import argparse
import shutil
import subprocess
from pathlib import Path

import numpy as np
from report_data import (
    ALGO,
    AREAS,
    at_most,
    compare,
    fig_curves,
    fig_fronts,
    fig_map,
    load,
    task_kinds,
)

from sarfoot import Problem, from_sarenv
from sarfoot.algos.nsga2 import off_trail_h
from sarfoot.terrain import DATASETS

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--out", default=str(ROOT / "out" / "final"))
ap.add_argument("--map", default="21", help="the SAREnv dataset of the map figure")
a = ap.parse_args()
D = Path(a.out)
META = ("climb", "climb fill", "ga", "cc", "aco")
REFR = "climb fill"  # the reference of the tests: HC with the same greedy fill as the GA and CC

x, curves, checks, j = load(D)
areas = [k for k in AREAS if k in j["areas"]]
evals, seeds = int(x["pos", areas[0], "climb"]["evals"][0]), len(x["pos", areas[0], "climb"]["value"])
val = {part: {(k, n): x[part, k, n]["value"] for k in areas for n in ("greedy", *META)} for part in ("pos", "late")}
one, late = (compare(val[part], areas, ("climb", "ga", "cc", "aco"), REFR) for part in ("pos", "late"))
two = compare(j["hv"], areas, ("nsga2",), "climb weighted")
old = compare(val["pos"], areas, ("ga", "cc", "aco"), "climb")  # the tests of our first version: HC without the fill
HV = ("greedy levels", "climb weighted", "nsga2 first", "nsga2")
hv = {n: np.array([np.mean(j["hv"][k, n]) for k in areas]) for n in HV}


def field(part, algo, f):
    return np.array([np.mean(x[part, k, algo][f]) for k in areas])


def pc(v, n=1):
    return f"{100 * v:.{n}f}"


def rng(v, n=0):
    return f"{pc(min(v), n)}--{pc(max(v), n)}"


def signed(v):
    return f"${v:+.1f}$"


def wins(res, name, ref):
    """(areas where name is significantly better than ref, areas where it is significantly worse)"""
    d = res["mean"][name] - res["mean"][ref]
    s = np.array([res["per"][k, name] < .05 for k in areas])
    return int((s & (d > 0)).sum()), int((s & (d < 0)).sum())


def keep(algo, q):
    """The POS of a front with at most q x the exposure of CC, as a share of the POS of CC, per area (mean of the seeds)."""
    return np.array([np.mean([at_most(f["front"], q * h) for f in j["fronts"] if (f["area"], f["algo"]) == (k, algo)]) for k, h in zip(areas, cc_h)]) / cc_v


# ---- the numbers ----

m, over = one["mean"], one["over"]
greedy = field("pos", "greedy", "value")
cc_h, cc_v = field("pos", "cc", "off_h"), m["cc"]
lead, fill, plain = 100 * (m["cc"] - m[REFR]), 100 * (m[REFR] - m["climb"]), 100 * (m["cc"] - m["climb"])
tuned = np.array([j["areas"][k]["tuned"] for k in areas])
late_d = {n: 100 * (late["mean"][n] - late["mean"][REFR]).mean() for n in ("ga", "cc", "aco")}
sec = {n: field("pos", n, "s").mean() for n in META}
trails = field("trails", "cc", "pos") / field("pos", "cc", "pos")  # CC with no route off the trails
opt = {n: np.mean([c[n] for c in checks]) for n in ("greedy", *META)}
quarter, better = keep("nsga2", .25), int((hv["nsga2"] > hv["climb weighted"]).sum())
c_mean = {n: np.mean([np.mean(curves["pos", k, n], 0) for k in areas], 0) for n in META}
info = j["areas"][a.map]

# the claims of the text: they must hold
assert wins(one, "climb", REFR)[0] == 0 and over["climb"] < .05 and fill.min() > 0 and wins(old, "cc", "climb")[1] == 0
assert wins(one, "cc", REFR) == (0, 0) and wins(one, "ga", REFR)[1] == 0 and min(over["cc"], over["ga"]) > .05
assert min(late["over"].values()) > .05 and late["friedman"] > .05
assert wins(two, "nsga2", "climb weighted")[1] == 0 and two["over"]["nsga2"] < .05 and abs(100 * (c_mean["cc"] - c_mean[REFR])[4:20]).max() < .25
assert max(abs(c["geometry"] - c["model"]) for c in checks) < 1e-9 and field("trails", "cc", "off_h").max() == 0

N = {
    "areas": len(areas), "unseen": int((~tuned).sum()), "evals": evals, "seeds": seeds, "cell": f"{info['cell']:.0f}",
    "bound": rng([v["bound"] for v in j["areas"].values()]), "friedman": "$< 0.001$" if one["friedman"] < .001 else f"$= {one['friedman']:.3f}$",
    "cc-gain": rng(cc_v / greedy - 1), "cc-first": int(sum(cc_v[i] == max(m[n][i] for n in META) for i in range(len(areas)))),
    "cc-plain": f"{plain.mean():.1f}", "fill-gain": f"{fill.mean():.1f}", "cc-lead": f"{lead.mean():.1f}",
    "lead-new": f"{lead[~tuned].mean():.1f}", "lead-old": f"{lead[tuned].mean():.1f}", "ga-diff": signed(100 * (m["ga"] - m[REFR]).mean()),
    **{f"p-{n}": f"{over[n]:.3f}" for n in ("climb", "ga", "cc")}, "aco-worse": wins(one, "aco", REFR)[1], "aco-better": wins(one, "aco", REFR)[0], "ga-better": wins(one, "ga", REFR)[0], "late-friedman": f"{late['friedman']:.3f}",
    **{f"s-{n}": f"{sec[n]:.0f}" for n in ("cc", "aco")},
    **{f"late-{n}": signed(v) for n, v in late_d.items()}, **{f"late-p-{n}": f"{late['over'][n]:.3f}" for n in late_d},
    **{f"opt-{n.split()[-1]}": pc(v) for n, v in opt.items()},
    "hv-better": better, "hv-sig": wins(two, "nsga2", "climb weighted")[0], "hv-p": f"{two['over']['nsga2']:.3f}",
    "hv-diff": f"{(hv['nsga2'] - hv['climb weighted']).mean():.3f}", "first-worse": int((hv["nsga2 first"] < hv["climb weighted"]).sum()),
    "keep-quarter": pc(quarter.mean(), 0), "keep-quarter-range": rng(quarter), "keep-half": pc(keep("nsga2", .5).mean(), 0), "keep-zero": pc(keep("nsga2", 0).mean(), 0), "zero-first": pc(keep("nsga2 first", 0).mean(), 0),
    "tenth-now": pc(keep("nsga2", .1).mean(), 0), "tenth-first": pc(keep("nsga2 first", .1).mean(), 0), "nsga-below": pc(1 - keep("nsga2", 1e9).mean(), 0),
    "trails": pc(trails.mean(), 0), "trails-range": rng(trails), "old-better": wins(old, "cc", "climb")[0],
    "primary": pc(field("pos", "cc", "primary").mean(), 0), "tasks": f"{min(min(x['pos', k, 'cc']['tasks_min']) for k in areas):.0f}--{max(max(x['pos', k, 'cc']['tasks_max']) for k in areas):.0f}",
    "chance": rng(field("pos", "cc", "pos") * [1 - j["areas"][k]["row"] for k in areas]),
}

# ---- the figures ----

fig_curves(curves, areas, evals, D / "curves.pdf")
plan = next(q["plan"] for q in j["plans"] if (q["area"], q["algo"]) == (a.map, "cc"))
front = next(f["front"] for f in j["fronts"] if (f["area"], f["algo"], f["seed"]) == (a.map, "nsga2", 0))
low = max((f for f in front if f[1] <= 1), key=lambda f: f[0])
full = x["pos", a.map, "cc"]["value"][0], x["pos", a.map, "cc"]["off_h"][0]
N |= {"low-pos": pc(low[0] / full[0], 0), "low-off": pc(low[1] / full[1], 0)}
fig_fronts(j, a.map, areas, dict(zip(areas, trails * cc_v)), {k: (h, v) for k, h, v in zip(areas, cc_h, cc_v)}, (low[1], low[0]), D / "fronts.pdf")

p = Problem(from_sarenv(DATASETS / a.map, "medium", victim="hiker"), 4, 4.0)
fresh = info["cells"] == p.prob.size and np.isclose(p.fitness(plan) / p.bound()["pos"], full[0]) and np.isclose(off_trail_h(p, p.expand(plan)), full[1])
if fresh:
    fig_map(p, [(f"(b) CC: POS {pc(full[0])} %, {full[1]:.1f} h off the trails", p, plan), (f"(c) NSGA-II: POS {pc(low[0])} %, {low[1]:.1f} h off the trails", p.at_level(low[3]), low[2])], D / "map.pdf")
    kinds = [task_kinds(p, [i for q in p.feasible(s) for i in q]) for s in (plan, low[2])]
    N |= {k: ", ".join(f"{n} {t}" for t, n in (("Z", q["Z"]), ("L", q["L"] + q["line"]), ("P", q["P"])) if n) for k, q in zip(("plan-cc", "plan-low"), kinds)}
else:  # the map of the old run stays, and the title says so
    print("WARNING: these files are from an older version of the model. The PDF is a draft: run scripts/final.py again.")
    N |= {"plan-cc": r"\todo{tasks}", "plan-low": r"\todo{tasks}"}
N["draft"] = "" if fresh else r"\\\large\todo{Draft: the numbers and the map are from an older version of the model}"

# ---- the tables ----


def cell(k, n):
    v, means = val["pos"][k, n], [np.mean(val["pos"][k, q]) for q in ("greedy", *META)]
    s = pc(np.mean(v)) + (rf" $\pm$ {pc(np.std(v, ddof=1))}" if n in META else "")
    s = rf"\textbf{{{s}}}" if np.mean(v) == max(means) else s
    return s if n in ("greedy", REFR) or one["per"][k, n] >= .05 else s + ("$^{+}$" if np.mean(v) > np.mean(val["pos"][k, REFR]) else "$^{-}$")


def tabular(cols, *blocks):
    """A LaTeX table: a rule after each block of rows (the head, the areas used for the choice, the unseen ones, the means)."""
    rows = "\n\\midrule\n".join("\n".join(" & ".join(map(str, r)) + r" \\" for r in b) for b in blocks)
    return f"\\begin{{tabular}}{{{cols}}}\n\\toprule\n{rows}\n\\bottomrule\n\\end{{tabular}}\n"


def split(row):
    """The rows of the areas in two blocks: used for the choice, unseen."""
    return [[row(i, k) for i, k in enumerate(areas) if tuned[i] == q] for q in (True, False)]


names = ("greedy", *META)
(D / "tab_pos.tex").write_text(tabular(
    "@{}lcccccc@{}", [["Area", *(ALGO[n] for n in names)]], *split(lambda i, k: [AREAS[k].split()[0], *(cell(k, n) for n in names)]),
    [["Mean", pc(greedy.mean()), *(pc(m[n].mean()) for n in META)], ["Mean rank", "", *(f"{one['rank'][n]:.1f}" for n in META)],
     ["$p$", "", *("" if n == REFR else f"{over[n]:.3f}" for n in META)]]))
(D / "tab_front.tex").write_text(tabular(
    "lcccc", [["", "Greedy", "Weighted", r"\multicolumn{2}{c}{NSGA-II}"], ["Area", "(levels)", "HC", "no levels", "levels"]],
    *split(lambda i, k: [AREAS[k], *(rf"\textbf{{{hv[n][i]:.3f}}}" if hv[n][i] == max(hv[q][i] for q in HV) else f"{hv[n][i]:.3f}" for n in HV)]),
    [["Mean", *(f"{hv[n].mean():.3f}" for n in HV)]]))
(D / "numbers.tex").write_text("".join(rf"\expandafter\def\csname N@{k}\endcsname{{{v}}}" + "\n" for k, v in N.items()))
print(*(f"{k}: {v}" for k, v in N.items()), sep="\n")

# ---- the PDF ----

shutil.copy(ROOT / "report" / "report.tex", D)
tex = next((c for c in (["tectonic"], ["latexmk", "-pdf", "-interaction=nonstopmode"]) if shutil.which(c[0])), None)
if tex:
    subprocess.run([*tex, "report.tex"], cwd=D, check=True)
    print(f"wrote {D}/report.pdf (the course allows 4 pages)")
else:
    print(f"no tectonic or latexmk: upload the folder {D} to Overleaf")
