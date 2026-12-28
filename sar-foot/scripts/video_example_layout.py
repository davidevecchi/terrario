"""SAREnv's example video (examples/06_...) with ACO and GA (foot teams) in place of Concentric and Pizza.

    python scripts/video_example_layout.py ../SAREnv/sarenv_dataset/21 out/example_layout

The layout, the metrics and the three graphs are SAREnv's own: the script's source is copied with the
two panel names changed (its layout is keyed by name), and the foot routes go in as its paths.
Greedy and RandomWalk stay SAREnv's UAV baselines, with the budget set to the foot teams' total walk,
so the distance axes match. They ignore terrain and walking speed: a UAV rule next to two foot plans.
Metrics use SAREnv's camera model (45 deg, 80 m: a 33 m radius), near the foot teams' 30 m sight range in a wood.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parents[1] / "SAREnv" / "examples" / "06_generate_comparative_coverage_video.py"
TEAMS, HOURS, EVALS = 3, 4.0, 3000

# The patched copy is a real file: the metric workers (separate processes) import it by name.
OUT_MOD = HERE.parent / "out" / "_ex06_patched.py"
OUT_MOD.parent.mkdir(exist_ok=True)
OUT_MOD.write_text(EXAMPLE.read_text().replace("Concentric", "ACO").replace("Pizza", "GA"))
sys.path.insert(0, str(OUT_MOD.parent))
sys.path.insert(0, str(HERE.parent))

if __name__ == "__main__":
    import _ex06_patched as ex
    import geopandas as gpd
    from sarenv.analytics import metrics
    from sarenv.analytics.evaluator import ComparativeEvaluator
    from shapely.geometry import LineString, Point

    from sarfoot import ALGOS, Problem, from_sarenv

    data_dir, out_dir = sys.argv[1], Path(sys.argv[2])

    # 1. Foot routes, on the same grid the evaluator loads (a cell centre is x = minx + (c + .5) dx)
    terrain = from_sarenv(data_dir, "medium", f=3)  # SAREnv's 30 m bins
    p = Problem(terrain, TEAMS, HOURS)
    H, W = p.shape
    minx, miny, maxx, maxy = terrain.bounds
    foot = {}
    for name in ("ACO", "GA"):
        routes = p.expand(ALGOS[name.lower()](p, rng=np.random.default_rng(0), evals=EVALS))
        lines = []
        for cells, _ in routes:
            r, c = np.divmod(cells, W)
            lines.append(LineString(np.column_stack([minx + (c + .5) * (maxx - minx) / W, miny + (r + .5) * (maxy - miny) / H])))
        foot[name] = lines
        print(name, "walk", round(sum(l.length for l in lines) / 1000, 1), "km", p.score(routes))
    budget = min(sum(l.length for l in v) for v in foot.values())

    # 2. SAREnv's evaluator, its UAV Greedy and RandomWalk on the same total distance
    evaluator = ComparativeEvaluator(dataset_directory=data_dir, evaluation_sizes=["medium"], num_drones=TEAMS,
                                     num_lost_persons=100, budget=budget)
    evaluator.load_datasets()
    env = evaluator.environments["medium"]
    item, victims = env["item"], env["victims"]
    cfg = evaluator.path_generator_config
    pe = metrics.PathEvaluator(item.heatmap, item.bounds, victims, cfg.fov_degrees, cfg.altitude_meters, evaluator.loader._meter_per_bin)
    centre = gpd.GeoDataFrame(geometry=[Point(item.center_point)], crs="EPSG:4326").to_crs(env["crs"]).geometry.iloc[0]
    data = dict(foot)
    for name in ("Greedy", "RandomWalk"):
        data[name] = evaluator.path_generators[name](centre.x, centre.y, item.radius_km * 1000, item.heatmap, item.bounds)

    # 3. SAREnv's video generator, unchanged
    out_dir.mkdir(parents=True, exist_ok=True)
    gen = ex.ComparativeCoverageVideoGenerator(item, victims, pe, env["crs"], out_dir, interval_distance=250.0)
    gen.set_evaluator_config({"fov_degrees": cfg.fov_degrees, "altitude_meters": cfg.altitude_meters,
                              "meter_per_bin": evaluator.loader._meter_per_bin})
    gen.create_comparative_video(data)
