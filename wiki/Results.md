# Results

Setup: 4 teams, 4 hours, sweep 60 m, POD 0.8, victims drawn from the prior (10 % uniform).

## Synthetic scenario

`python -m sarfoot.run` (one seed, 1500 evaluations): 90 × 90 cells of 30 m, hills, a lake, two trails.

| algo | POS | disc (fitness) | found | t_find | km | s |
|---|---|---|---|---|---|---|
| random | 20.8 % | 7.3 % | 20.7 % | 1.95 h | 29.5 | 0.0 |
| greedy | 22.4 % | 9.8 % | 23.4 % | 1.49 h | 23.5 | 0.0 |
| levy | 21.1 % | 7.5 % | 19.3 % | 1.72 h | 26.6 | 0.0 |
| aco | 27.2 % | 11.3 % | 28.3 % | 1.60 h | 26.5 | 1.8 |
| pso | 28.8 % | 10.7 % | 28.3 % | 1.50 h | 29.7 | 0.6 |
| gwo | 26.3 % | 10.4 % | 25.4 % | 1.58 h | 28.4 | 0.6 |
| **ga** | 31.8 % | **11.6 %** | 30.5 % | 1.75 h | 30.1 | 0.6 |

With 5 seeds (`python -m sarfoot.run --seeds 5`), the disc fitness: GA 11.4 % ± 0.5, ACO 11.3 % ± 0.2, PSO 11.0 % ± 0.2,
GWO 10.0 % ± 0.3, greedy 9.8 %, Lévy 7.9 % ± 0.7, random 6.5 % ± 0.8. GA and ACO are within noise.

## SAREnv Alpine scenarios

Mountainous temperate, "medium" (3.1 km radius), 30 m grid, engine DEM. Dataset 21 is in Alto Adige (Val Gardena,
11.63 E 46.53 N); 20 is in Austria. 5 seeds, 5000 fitness evaluations per metaheuristic. Values are the **disc**
fitness (mean ± sd), as a share of the prior inside the area:

| algo | 21 (Alto Adige) | 20 |
|---|---|---|
| random | 1.44 % ± 0.36 | 1.68 ± 0.29 |
| greedy | 2.40 % | 3.16 |
| levy | 2.37 % ± 0.10 | 2.91 ± 0.12 |
| aco | 2.94 % ± 0.02 | 3.94 ± 0.06 |
| pso | **2.98 % ± 0.03** | 4.03 ± 0.06 |
| gwo | 2.85 % ± 0.07 | 4.01 ± 0.07 |
| ga | 2.93 % ± 0.04 | **4.16 ± 0.12** |

Datasets 16 and 23 (Switzerland) are not in this table. They need OSM from Overpass, which refused the queries on
the last run. A local Geofabrik extract of Switzerland (`python -m mapengine.osm download switzerland`) removes that
need.

The run of Dec 17 (older walk model: no corner rules for diagonal and knight moves, no OSM cliffs, SAREnv bins of
30 m) gave higher values (dataset 21: ACO 4.84 %, greedy 3.92 %) and put ACO first on 3 of 4 scenarios. Do not
compare those values with the table above.

## Findings

- ACO, PSO, GA and GWO are within 0.1 percentage points of each other on dataset 21. On dataset 20, GA is first and
  ACO is last of the four. No metaheuristic is first on both.
- Every metaheuristic beats greedy by 19–32 %. Greedy beats random by 65–90 %. Lévy is about as good as greedy.
- ACO needs 3–4× the time of the others: 7–10 s per run, against 2.2–2.3 s (5000 evaluations, 301 hubs).
- The greedy row has no sd: it is deterministic.
- A hybrid (ACO builds, GA refines) was no better than the best single method on the old model. It is not included.

## Reproduce

```bash
cd sar-foot
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --seeds 5 --evals 5000
```

Four scenarios are a small benchmark. For a claim, run all 15 mountainous temperate SAREnv datasets and report a
confidence interval.

## Videos

- `python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --algos aco,ga,pso,greedy --out out/alto_adige.mp4`:
  the planners side by side. The teams walk, the ground that they see lights up, the score climbs.
- `python scripts/video_example_layout.py ../SAREnv/sarenv_dataset/21 out/example_layout`: SAREnv's own example video
  (`examples/06_...`) with ACO and GA (foot teams) in place of Concentric and Pizza. Greedy and RandomWalk stay
  SAREnv's UAV baselines, with the budget set to the foot teams' total walk.

Both need `ffmpeg`.
