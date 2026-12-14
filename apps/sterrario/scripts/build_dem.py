#!/usr/bin/env python3
"""Bake high-res terrain tiles along the track corridors into data/.generated/dem/.

Only where no ready-made tile service is as good: the viewer already reads
Mapterhorn (AT/SI/SK 1 m, Alto Adige 2.5 m, TINITALY 10 m) at runtime, but
it has Trentino at 5 m only -- so the engine's DEM sources are the PAT LiDAR
DTM: the 0.5 m open-data sheets (centimetre heights), with the 1 m
ImageServer cells filling their gaps, baked to ~0.8 m (z17). Add a source to
engine/py/mapengine/dem.py's DTM / DSM lists to bake another region the same way.
--surface dsm bakes the PAT DSM (first return: tree tops, roofs; the DTM where a
sheet is missing) into data/.generated/dem_dsm/: the 3D button's DSM mode.

For every web-mercator tile within --buffer meters of a track, warps the best
source covering it into a 256px Mapbox terrain-RGB lossless WebP; see
mapengine.dem.bake_area. Tiles without a single high-res pixel are skipped:
the viewer falls back to its other DEM sources there (see engine/js/dem.js's
demCandidates).

Writes data/.generated/dem/index.json next to the tiles: the tile list, the
sources used and their coverage outlines for the layer menu's DEM sources.
Source files are downloaded once into the shared engine cache
($MAPENGINE_CACHE_DIR, default ~/.cache/mapengine/dem/).

Usage:
    python3 build_dem.py [--buffer 1500] [--maxzoom 17] [--only NAME] [--resume] [path/to/file.gpx ...]
"""
import math
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

from shapely.geometry import LineString
from shapely.ops import unary_union

from mapengine.dem import SURFACES, bake_area, merc

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_DIR / "data" / ".generated" / "dem"


def track_lines(gpx_paths):
    for path in gpx_paths:
        root = ET.parse(path).getroot()
        for seg in root.iter():
            if not seg.tag.endswith("trkseg"):
                continue
            pts = [(float(p.get("lon")), float(p.get("lat"))) for p in seg if p.tag.endswith("trkpt")]
            if len(pts) >= 2:
                yield pts


def corridor(gpx_paths, buffer_m):
    """Union of every track buffered by buffer_m ground meters, in EPSG:3857."""
    parts = []
    for pts in track_lines(gpx_paths):
        lat = sum(p[1] for p in pts) / len(pts)
        # Mercator meters are ground meters / cos(lat).
        line = LineString([merc(*p) for p in pts]).simplify(20)
        parts.append(line.buffer(buffer_m / math.cos(math.radians(lat)), resolution=4))
    return unary_union(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gpx", nargs="*", type=Path)
    ap.add_argument("--buffer", type=float, default=1500, help="corridor half-width, ground meters")
    ap.add_argument("--maxzoom", type=int, default=17)
    ap.add_argument("--surface", choices=SURFACES, default="dtm", help="dtm: bare ground; dsm: tree tops and roofs")
    ap.add_argument("--only", help="build just this source (by name) for a quick test")
    ap.add_argument("--out", type=Path, help="output dir (default: the viewer's data/.generated/dem or dem_dsm)")
    ap.add_argument("--resume", action="store_true", help="keep the maxzoom tiles already baked (after an interrupted run)")
    args = ap.parse_args()

    gpx_paths = args.gpx or sorted(p for p in (PROJECT_DIR / "data").glob("*.gpx") if not p.name.startswith("."))
    sources = [s for s in SURFACES[args.surface] if not args.only or s["name"] == args.only]
    out = args.out or (OUT_DIR if args.surface == "dtm" else OUT_DIR.with_name("dem_dsm"))
    area = corridor(gpx_paths, args.buffer)
    print(f"{len(gpx_paths)} GPX file(s), corridor {area.area / 1e6:.0f} km² (mercator), sources: {', '.join(s['name'] for s in sources)}")
    bake_area(area, out, args.maxzoom, sources, resume=args.resume)


if __name__ == "__main__":
    main()
