"""Koester-style tables from the coded Italian search cases (data/italian_cases.csv; the codes: wiki/Italian-SAR-cases.md).

    python scripts/cases.py        # markdown tables on stdout
"""
import csv
from collections import Counter
from math import sqrt
from pathlib import Path
from statistics import quantiles

BANDS = (("< 3 h", 0, 3), ("3–12 h", 3, 12), ("12–24 h", 12, 24), ("24–72 h", 24, 72), ("≥ 72 h", 72, 1e9))
PLACE = set("ciam")  # phone codes that give a place; r: rings only, x: IMSI flown without a hit, 0: off, lost, none


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    m, h = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (m - h) / d, (m + h) / d


def has(codes, wanted):
    return bool(set(codes.split("+")) & set(wanted))


CLUES = {
    "vehicle found": lambda r: r["car"] == "1",
    "phone gives a place (any)": lambda r: has(r["phone"], PLACE),
    "– operator cell": lambda r: has(r["phone"], "c"),
    "– IMSI catcher hit": lambda r: has(r["phone"], "i"),
    "– app, account, coordinates": lambda r: has(r["phone"], "a"),
    "– message or call": lambda r: has(r["phone"], "m"),
    "object or trace": lambda r: r["object"] == "1",
    "witness": lambda r: has(r["witness"], "w"),
    "voice, whistle, light, bark": lambda r: has(r["witness"], "h"),
    "camera": lambda r: has(r["witness"], "k"),
    "dog indication": lambda r: r["dog"] == "+",
}
TYPES = [k for k in CLUES if not k.startswith("–")]


def n_clues(r):
    return sum(CLUES[k](r) for k in TYPES)


def share(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} | {k / n:.0%} | {lo:.0%}–{hi:.0%}"


def table(title, head, rows):
    print(f"\n### {title}\n\n| {' | '.join(head)} |\n|{'---|' * len(head)}")
    for r in rows:
        print("|", " | ".join(map(str, r)), "|")


def report(rows):
    real = [r for r in rows if r["status"] != "F"]
    found = [r for r in real if r["status"] != "N"]
    n = len(real)
    print(f"{len(rows)} cases, {n} without the false alarms, {len(found)} found")
    cats = Counter(r["category"] for r in real)
    hik = [r for r in found if r["category"] == "hiker"]
    st = lambda rs: [f"{sum(r['status'] == s for r in rs)} ({sum(r['status'] == s for r in rs) / len(rs):.0%})" if rs else "–" for s in "WID"]
    table("Status by category", ["category", "cases", "share", "found", "uninjured", "injured", "dead"],
          [(c, k, f"{k / n:.0%}", len(f := [r for r in found if r["category"] == c]), *st(f)) for c, k in cats.most_common()]
          + [("all", n, "100%", len(found), *st(found))])
    timed = [r for r in found if r["hours"]]
    table("Hours from the call to the find", ["group", "n", "25 %", "50 %", "75 %"],
          [(g, len(h), *(f"{q:.1f}" for q in quantiles(h, n=4, method="inclusive")))
           for g, s in (("all", "WID"), ("alive", "WI"), ("dead", "D")) for h in [[float(r["hours"]) for r in timed if r["status"] in s]]])
    for col, what in (("drop_m", "Metres of the fall, or below the path"), ("km", "Kilometres from the last known point")):
        if len(h := [float(r[col]) for r in found if r[col]]) > 3:
            print(f"\n{what}: n {len(h)}, quartiles {' / '.join(f'{x:g}' for x in quantiles(h, n=4, method='inclusive'))}")
    table("Status by time", ["hours", "n", "uninjured", "injured", "dead"],
          [(b, len(f := [r for r in timed if lo <= float(r["hours"]) < hi]), *st(f)) for b, lo, hi in BANDS])
    fnd = Counter(r["finder"] for r in found if r["finder"])
    table("Finder", ["finder", "n", "share", "95 % interval"], [(k, *share(v, fnd.total()).split(" | ")) for k, v in fnd.most_common()])
    table("Clues", ["clue", "n", "share", "95 % interval"], [(k, *share(sum(map(f, real)), n).split(" | ")) for k, f in CLUES.items()])
    c = Counter(min(n_clues(r), 3) for r in real)
    split = {k: [r for r in real if r["status"] in s] for k, s in (("alive", "WI"), ("dead", "D"))}
    split["hiker"], split["elderly"] = hik, [r for r in real if r["category"] == "elderly"]
    table("Clues by group", ["clue", *(f"{g} (n {len(rs)})" for g, rs in split.items())],
          [(k, *(f"{sum(map(CLUES[k], rs)) / max(len(rs), 1):.0%}" for rs in split.values())) for k in TYPES])
    table("Clue types per case", ["types", "cases", "share"], [(("0", "1", "2", "3 or more")[k], c[k], f"{c[k] / n:.0%}") for k in range(4)])
    led = Counter(r["led"] for r in found if r["led"])
    table("What led to the place", ["lead", "n", "share", "95 % interval"], [(k, *share(v, led.total()).split(" | ")) for k, v in led.most_common()])
    fall = [r for r in found if r["fall"] == "1"]
    dead = [r for r in found if r["status"] == "D"]
    print(f"\nFalls: {len(fall)}/{len(found)} of the found, {sum(r['fall'] == '1' for r in dead)}/{len(dead)} of the dead, "
          f"{sum(r['fall'] == '1' for r in hik)}/{len(hik)} of the hikers.")
    print(f"Phone off, lost or none: {sum(has(r['phone'], '0') for r in real)}/{n}; rings only: {sum(has(r['phone'], 'r') for r in real)}/{n}; "
          f"IMSI without a hit: {sum(has(r['phone'], 'x') for r in real)}/{n}.")


if __name__ == "__main__":
    lo, hi = wilson(5, 10)
    assert abs(lo - 0.2366) < 1e-3 and abs(hi - 0.7634) < 1e-3
    data = list(csv.DictReader((Path(__file__).parents[1] / "data/italian_cases.csv").open()))
    assert len({(r["region"], r["id"]) for r in data}) == len(data)
    assert {r["status"] for r in data} <= set("WIDNF") and {r["car"] for r in data} | {r["object"] for r in data} <= {"0", "1"}
    assert all(set(r["phone"].split("+")) <= PLACE | {"r", "x", "0", ""} for r in data)
    report(data)
    table("Cases by region", ["region", "cases"], Counter(r["region"] for r in data).most_common())
