# Results

Setup: 4 teams, 4 hours, each team one searcher with the sight range and the POD of its cover (`SIGHT`, refer to
[Search problem](Search-problem.md#sight-range-and-pod)), a search speed of 2 km/h off the trails and Tobler's speed on
them, a POD of at least 0.83 for a person on a trail or road, back at the base (the IPP) by the end. Victims are
drawn from the prior (10 % uniform).

The datasets use the **Koester prior** (hiker, after the hub search: refer to [Lost-person prior](Lost-person-prior.md)), not
SAREnv's heatmap. `--prior sarenv` gives the heatmap. The synthetic scenario keeps its own ring prior.

The `bound` column is each planner's `disc` as a share of the upper bound (`Problem.bound()`): no plan can reach
100 %.

## Synthetic scenario

`python -m sarfoot.run --seeds 5` (1500 evaluations): 90 × 90 cells of 30 m, hills, a lake, two trails, no cover
data (R 82 m everywhere, POD 0.8 and 0.83 on the trails: one R, thus the bound is exact here).

| algo | POS | disc (fitness) | bound | found | t_find | km | s |
|---|---|---|---|---|---|---|---|
| random | 35.5 % ± 2.3 | 13.1 % ± 1.6 | 33.8 % | 36.9 % | 1.65 h | 34.1 | 0.0 |
| greedy | 39.9 % | 18.7 % | 48.3 % | 39.0 % | 1.34 h | 28.5 | 0.0 |
| aco | 44.5 % ± 1.4 | 20.3 % ± 0.2 | 52.5 % | 42.8 % | 1.33 h | 29.3 | 5.0 |
| pso | 45.8 % ± 1.0 | 20.5 % ± 0.2 | 53.0 % | 44.5 % | 1.33 h | 31.8 | 3.7 |
| **ga** | 50.4 % ± 1.2 | **21.6 % ± 0.5** | **55.9 %** | 48.7 % | 1.41 h | 31.3 | 3.4 |
| cc | 49.3 % ± 1.0 | 21.5 % ± 0.2 | 55.7 % | 48.3 % | 1.36 h | 32.8 | 1.8 |
| bound | 76.2 % | 38.7 % | | | | | |

## SAREnv Alpine scenarios

Mountainous temperate, "medium" (3.1 km radius), 30 m grid, engine DEM and cover. Dataset 21 is in Alto Adige (Val
Gardena, 11.63 E 46.53 N); 20 is in Austria. 5 seeds, 5000 fitness evaluations per metaheuristic, on hubs. Values:
the **disc** fitness (mean ± sd) as a share of the prior in the circle, and as a share of the bound:

| algo | 21 (Alto Adige) | bound | 20 | bound |
|---|---|---|---|---|
| random | 13.10 % ± 1.02 | 32.3 % | 8.09 % ± 2.05 | 21.0 % |
| greedy | 17.67 % | 43.6 % | 16.40 % | 42.5 % |
| aco | 20.66 % ± 0.18 | 51.0 % | 18.53 % ± 0.10 | 48.0 % |
| pso | 20.39 % ± 0.33 | 50.3 % | 17.83 % ± 0.09 | 46.2 % |
| **ga** | 20.75 % ± 0.32 | 51.2 % | **18.78 % ± 0.17** | **48.7 %** |
| **cc** | **21.00 % ± 0.31** | **51.8 %** | 18.73 % ± 0.20 | 48.5 % |
| bound | 40.53 % | | 38.59 % | |

The circle (`medium`) holds 49 % of the finds after the hub search (ROW 51 %). Thus the probability to find the person is
about half of these shares.

Before Dec 22 these tables used SAREnv's heatmap. Its mass is far from the IPP (19 % within 1.1 km on dataset 21; the Koester prior
has 45 %), thus the planners' `disc` was 4–9 %. Do not compare the two sets.

Datasets 16 and 23 (Switzerland) are not in this table.

## Local search

ACO and GA with and without local search, the same evaluations, 5 seeds. Values: `disc` as a share of the bound.
Measured on SAREnv's heatmap (not run again), before the POD floor on trails (the tables above have it); the comparison is within each row pair.

| | synthetic (1500) | 21 (5000) | s per run (21) |
|---|---|---|---|
| aco, `ls=False` | 54.2 % ± 0.5 | 51.1 % ± 0.6 | 36.5 |
| aco, `ls=True` | 53.6 % ± 0.8 | 50.8 % ± 0.4 | 26.5 |
| ga, `ls=False` | 54.9 % ± 0.7 | 52.0 % ± 0.4 | 17.6 |
| ga, `ls=True` | 55.5 % ± 0.7 | 53.4 % ± 1.8 | 17.0 |

## Legs and hub prize

`Problem(prize_legs=..., disk_prize=...)` with `aco` and `ga`, 3 seeds, the same evaluations, on SAREnv's heatmap (not run
again). Values: `disc` as a
share of the bound.

| legs | hub prize | synthetic aco | synthetic ga | 21 aco | 21 ga |
|---|---|---|---|---|---|
| fastest | 150 m square (default) | 52.8 % ± 0.3 | 55.0 % ± 0.5 | 51.5 % ± 1.6 | 54.5 % ± 1.0 |
| prize-aware | 150 m square | 55.1 % ± 0.6 | 57.4 % ± 0.1 | 51.3 % ± 0.9 | 54.0 % ± 0.8 |
| fastest | sight disk | 53.1 % ± 0.5 | 56.6 % ± 0.3 | 51.4 % ± 0.7 | 54.1 % ± 1.0 |
| prize-aware | sight disk | 54.9 % ± 0.7 | 57.3 % ± 0.5 | 51.0 % ± 1.0 | 53.7 % ± 0.9 |

Prize-aware legs gain 2.3 points on the synthetic scenario and nothing on dataset 21. Thus both stay off by default.

## Bio-inspired planners on tasks

`--nodes tasks` (zones, trail stretches and points, refer to
[Search problem](Search-problem.md#search-tasks-nodestasks)), 5 seeds; synthetic at 1500 evaluations, datasets at 5000.
Values: `disc` as a share of the bound.

| Planner | synthetic | dataset 21 | dataset 20 |
|---|---|---|---|
| greedy | 37.2 % | 33.7 % | 34.4 % |
| PSO | 49.4 % | 46.4 % ± 1.5 | 41.4 % ± 0.8 |
| ACO | 48.7 % | 43.8 % ± 0.6 | 42.7 % ± 0.4 |
| **GA** (memetic) | 51.5 % | 50.3 % ± 0.7 | 45.6 % ± 0.3 |
| **CC** (cooperative coevolution) | 51.1 % | 49.5 % ± 0.3 | 45.8 % ± 0.4 |
| CC on hubs (`--nodes hubs`) | 55.7 % | 51.8 % | 48.5 % |

- **Tasks cost 2.3–4.6 points** against free routes (CC on hubs). That is the price of units that a TAS cell can give out.
  With zones of 6 ha on SAREnv's heatmap there was no cost on real terrain; both the zone size and the prior changed.
- CC and the GA are level on tasks. Greedy and ACO are weak there, probably because one long zone sweep uses much of the shift.
- On dataset 21, 4 % of the zone value is in zones that no team can reach, sweep and come back from in 4 h.

NSGA-II and GP (`scripts/bio_protos.py`, training on dataset 21 and testing on 20, 3000 evaluations; one seed):

- **NSGA-II front**: from 46.6 % of the bound with 5.3 off-trail team-hours down to 29.7 % with 1.7 h (28 plans).
  Greedy (33.7 %, 5.6 h) is dominated. The GA (50.2 %, 6.5 h) and CC (48.3 %, 5.8 h) find more but walk more off the
  trails. The front does not reach them, because it spends its evaluations along the whole front and has no local search.
- **GP rule**: ×1.17 of greedy on training but ×0.81 on the test area. On the synthetic areas: ×1.22 and ×1.02. In four
  runs with small changes of the zones or the prior, the test value was between ×0.81 and ×1.12. Thus the rule does not
  move to another area reliably.

## Findings

- **No plan reaches more than 56 % of the bound.** Local search (±1.4 points), prize-aware legs and the sight-disk
  prize did not change this on dataset 21. Thus the gap is not in the optimizer, and probably largely in the bound:
  it ignores the walk out and back. Refer to [Limits](Limits-and-next-steps.md).
- CC and the memetic GA are level on all three scenarios (0.2–0.8 points of the bound, about one standard deviation).
  On hubs ACO is close on the datasets (0.2–0.8 points below); on tasks it is 2–7 points below. PSO is last of the four on hubs on the datasets.
- Every metaheuristic beats greedy on `disc`: by 15–19 % on dataset 21 and by 9–15 % on dataset 20.
- Lévy (the field rule, no longer in `ALGOS`) was level with greedy on the older runs.
- With local search, ACO is 27 % faster at the same quality: a local-search evaluation is cheaper than an ant.
- The greedy row has no sd: it is deterministic.
- The POD floor on trails (0.83) changed the scores by at most 2 points of the bound (older runs).
- The values are not comparable with the runs before Dec 19 (a 60 m team sweep with POD 0.8 everywhere, no return to
  base, a speed cap on the trails too, GWO in the set).

## Reproduce

```bash
cd sar-foot
python -m sarfoot.run --seeds 5                                              # synthetic
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --seeds 5 --evals 5000
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/20 --seeds 5 --evals 5000
python -m sarfoot.run --seeds 5 --nodes tasks --algos greedy,aco,pso,ga,cc       # tasks; add the dataset and --evals as above
python scripts/bio_protos.py --train ../SAREnv/sarenv_dataset/21 --test ../SAREnv/sarenv_dataset/20 --evals 3000
python scripts/bio_protos.py                                                    # NSGA-II and GP, synthetic
```

The local-search table: call `aco` and `ga` with `ls=False` and `ls=True` on the same `Problem`, and divide
`p.fitness(plan)` by `p.bound()["disc"]`.

Three scenarios are a small benchmark. For a claim, run all 15 mountainous temperate SAREnv datasets and report a
confidence interval.

## Videos

- `python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --algos aco,ga,pso,greedy --out out/alto_adige.mp4`:
  the planners side by side. The teams walk, the ground that they see lights up, the score climbs.
- `python scripts/video_example_layout.py ../SAREnv/sarenv_dataset/21 out/example_layout`: SAREnv's own example video
  (`examples/06_...`) with ACO and GA (foot teams) in place of Concentric and Pizza. Greedy and RandomWalk stay
  SAREnv's UAV baselines, with the budget set to the foot teams' total walk.

Both need `ffmpeg`.
