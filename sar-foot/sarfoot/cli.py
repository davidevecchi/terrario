"""The options that sarfoot.run, poa and video share, and the terrain that they choose."""
import argparse
from pathlib import Path

from . import from_point, from_sarenv, prior
from .terrain import DATASETS, SIZES

DEFAULT = DATASETS / "21"  # Val Gardena: the default dataset of every command and of the wiki pictures
OUT = Path(__file__).resolve().parents[1] / "out"


def common():
    """The shared options: ArgumentParser(parents=[common()])."""
    ap = argparse.ArgumentParser(add_help=False)
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--dataset", help="a SAREnv dataset folder (features.geojson + heatmap.npy)")
    where.add_argument("--point", help="lon,lat of the IPP, without a dataset")
    ap.add_argument("--size", default="medium", choices=SIZES)
    ap.add_argument("--env", default="mountainous", choices=["mountainous", "flat"], help="with --point")
    ap.add_argument("--climate", default="temperate", choices=["temperate", "dry"], help="with --point")
    ap.add_argument("--victim", default="hiker", type=prior.victim_arg, help="Koester's category, or a blend: hunter:0.5,despondent:0.5")
    ap.add_argument("--rescuer", default="hiker", choices=["hiker", "climber"], help="the teams' walk profile")
    ap.add_argument("--teams", type=int, default=4)
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--evals", type=int, default=1500, help="fitness evaluations per metaheuristic")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(OUT), help="output folder (default: sar-foot/out)")
    return ap


def load(a, victim, f):
    """The terrain of the options a: --point, or --dataset (default: Chegul). victim, f: as from_sarenv."""
    if a.point:
        return from_point(*map(float, a.point.split(",")), a.size, a.env, a.climate, a.victim, f)
    return from_sarenv(a.dataset or DEFAULT, a.size, victim, f)
