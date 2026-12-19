"""Feature classification map loaded from feature_map.csv.

Provides DATA (per-value flags and color),
KEYS and props() for per-tag lookups.
Consumed by geometry.py (classification) and overpass.py (query building).

CSV wildcard: a row with value="*" means "all unlisted values for this key".
props() falls back to "*" when an exact value is not present.

Anchor flag: the key/value pairs in _ANCHOR_PAIRS (the CSV has no anchor column).
"""
from __future__ import annotations

import csv
import os

_DIR = os.path.dirname(__file__)

# OSM nodes a line can be rigged on (their map icons: corridor.js anchorIcon)
_ANCHOR_PAIRS = frozenset({
    ("natural", "tree"), ("man_made", "mast"), ("man_made", "flagpole"),
    ("highway", "street_lamp"), ("aerialway", "pylon"),
})

# ── Load feature classification from CSV ─────────────────────────────────────
DATA: dict[str, dict[str, dict]] = {}
with open(os.path.join(_DIR, "feature_map.csv"), newline="", encoding="utf-8-sig") as _f:
    for _row in csv.DictReader(_f):
        _key = _row["key"].strip()
        _val = _row["value"].strip()
        DATA.setdefault(_key, {})[_val] = {
            "los": _row["los"].strip() == "True",
            "buffer": _row["buffer"].strip() == "True",
            "anchor": (_key, _val) in _ANCHOR_PAIRS,
            "water": _row["water"].strip() == "True",
            "color": _row["color"].strip(),
            "description": _row["description"].strip(),
        }
# Ensure every anchor entry exists in DATA even if absent from the CSV
for _ak, _av in _ANCHOR_PAIRS:
    DATA.setdefault(_ak, {}).setdefault(_av, {
        "los": False, "buffer": False, "anchor": True,
        "water": False, "color": "", "description": "",
    })["anchor"] = True

KEYS: frozenset[str] = frozenset(DATA)


def props(key: str, value: str) -> dict:
    """Return classification properties for an OSM key=value pair, or {}.

    Falls back to the "*" wildcard row when the exact value is not listed.
    """
    kd = DATA.get(key, {})
    return kd.get(value) or kd.get("*") or {}

