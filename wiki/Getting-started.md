# Getting started

## Install

Follow the [setup in the root README](../README.md#setup): one virtual environment, `pip install -r requirements.txt`.
To install only sar-foot: `pip install -e engine/py -r SAREnv/requirements.txt -e SAREnv -e sar-foot`.

## Data

- **SAREnv datasets**: `SAREnv/sarenv_dataset/<n>/` (`features.geojson`, `heatmap.npy`). The datasets that we use
  (the Alpine benchmarks 16, 20, 21, 23 and our `povo` and `chegul`) are listed in
  [SAREnv/README.md](../SAREnv/README.md#datasets-that-we-use). `chegul` is the default of `sarfoot.poa`.
  - A SAREnv bin is a little more than 30 m: the master box over the master shape (Chegul: 11 600 m / 386 = 30.052 m).
    SAREnv's loader crops with 30 m, but `from_sarenv` places the bins at their true size. With 30 m the map moved up
    to 20 m, and the heatmap over its log-normal pdf was wrong by up to 11 % near the IPP.
- **A point without a dataset**: `--point lon,lat` (`sarfoot.run`, `sarfoot.poa`, `sarfoot.agents`). The code builds the prior from OSM and ESA WorldCover.
- **OSM**: a local Geofabrik extract is faster and stable: `python -m mapengine.osm download <region>`.
- **Elevation**: Mapterhorn through the engine (z13–14), downloaded on demand into `~/.cache/mapengine`.

The first run in a new area downloads OSM, WorldCover and DEM tiles. It can take some minutes. The next runs use the
cache.

## Commands

Run all commands from `sar-foot/`.

```bash
python -m sarfoot.run                                                       # synthetic scenario, offline
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --cell 10 --rescuer climber   # 10 m grid
python -m sarfoot.poa --cell 10                                             # prior vs. SAREnv's heatmap (Chegul)
python -m sarfoot.poa --dataset ../SAREnv/sarenv_dataset/povo --cell 10     # the same on another dataset
python -m sarfoot.poa --point 11.150,46.065 --cell 10                       # Koester prior, no dataset (Povo)
python -m sarfoot.agents --point 11.150,46.065 --victim hiker               # lost-person agents (Monte Carlo)
python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --algos aco,ga,pso,greedy   # MP4
python scripts/make_dataset.py povo 11.150 46.065                           # a new SAREnv dataset
python scripts/video_example_layout.py ../SAREnv/sarenv_dataset/21 out/example_layout     # SAREnv's video, foot teams
python -m tests.test_sarfoot                                                # the self-check (or pytest)
```

### `sarfoot.run`: compare the planners

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | none (synthetic) | A SAREnv dataset folder, or the IPP as `lon,lat` (no dataset) |
| `--prior` | `koester` | `koester`: our [Koester prior](Lost-person-prior.md). `sarenv`: the dataset's own heatmap (needs `--dataset`) |
| `--victim` | `hiker` | Koester's category, as in `sarfoot.poa` |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only (a dataset has its own) |
| `--size` | `medium` | `small`, `medium`, `large`: the circle around the IPP (Koester's 25/50/75 % distance; no `xlarge`: our SAREnv datasets end at `large`) |
| `--cell` | 30 m | Grid cell in m (10 for the fine grid) |
| `--rescuer` | `hiker` | The teams' walk profile: `hiker` or `climber` |
| `--teams`, `--hours` | 4, 4 | Number of teams and the time budget |
| `--search-kmh` | 2 | Search speed off the trails; on a trail a team walks at Tobler's speed (hasty). Sight range and POD: per cover, refer to [Search problem](Search-problem.md#sight-range-and-pod) |
| `--nodes` | `hubs` | `tasks`: plan over zones, trail stretches and points (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)) |
| `--evals` | 1500 | Fitness evaluations per metaheuristic |
| `--victims` | 500 | Sampled lost persons for the "found" metric |
| `--algos` | all | Comma-separated subset of `random,greedy,aco,pso,ga,cc` |
| `--seed`, `--seeds` | 0, 1 | Random seed, and the number of runs to average |
| `--out` | `sar-foot/out` | Output folder (the same for every command, wherever it runs) |

It prints one row per planner, with its `disc` as a share of the upper bound (column `bound`), and the bound itself
(refer to [Search problem](Search-problem.md#the-upper-bound)). The shares are of the circle; the last line gives the chance that
the person is outside it (ROW). It writes:

- `out/compare.png`: the routes of each planner on the prior and the hillshade.
- `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`.

### `scripts/bio_protos.py`: NSGA-II and GP

`python scripts/bio_protos.py [--train DATASET] [--test DATASET] [--evals 1500]` (no dataset: synthetic seeds 0 and
1). On search tasks, it prints the NSGA-II front (disc against the team-hours off the trails) with greedy, GA and CC as
points, and writes `out/pareto.png`. Then it evolves a GP dispatch rule on the training area and prints its fitness
against greedy on both areas.

### `sarfoot.poa`: the lost-person prior

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | the `chegul` dataset | A SAREnv dataset (its heatmap is the baseline), or the IPP as `lon,lat` (no dataset) |
| `--victim` | `hiker` | Koester's category: `hiker`, `gatherer`, `hunter`, `climber`, `dementia`, `despondent`, `child1-3`, `child4-6`, `child7-9`, `child10-12`, `youth`; or a blend: `hunter:0.5,despondent:0.5` |
| `--elapsed` | none | Hours since the person was last seen: draws the farthest that a walker can be, for the containment |
| `--size`, `--cell` | `medium`, 10 m | The circle and the grid |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only |
| `--relief` | on | Multiply the category factor by Jacobs' relief factor: low points and high points (the elevation rank in 2 km), his uninjured and injured PDENs mixed by the victim's status (hiker ×2.25 and ×1.71). `--no-relief` removes it; see [Lost-person prior](Lost-person-prior.md) |
| `--eps` | 0.05 | Uniform share (refer to [Lost-person prior](Lost-person-prior.md)) |
| `--hub-pod` | 0.6 | POD at the IPP of the reflex hub search before the planners (the 25 % ring, at most 0.3 km, soft); 0: none |
| `--model` | `raked` | `raked` (Koester's distance, Jacobs' PDENs) or `agents` (Monte Carlo strategies) |
| `--pace` | fitted | `agents` only: the share of the walking speed (default: fitted to Koester's median distance) |
| `--rescuer`, `--teams`, `--hours`, `--evals`, `--seed` | as `sarfoot.run` | The search rows of `poa.png`, with the CC plan on the search tasks, and `--cross`. The plan needs the task trees: at 10 m about 1.5 min and 4 GB (`--point 11.150,46.065 --teams 6`) |
| `--out` | `sar-foot/out` | Output folder |
| `--cross` | off | Also plan on each prior and score each plan on both (slow) |

It writes `poa.png` and `easiest.png`, and prints the mass per category, the ROW (the finds outside the circle), the
distance quantiles and the elevation change (Koester, baseline, model). The panels of `poa.png` are described in
[Lost-person prior](Lost-person-prior.md#outputs-of-sarfootpoa).

### `sarfoot.agents`, `sarfoot.video`

- `sarfoot.agents --point lon,lat [--victim hiker] [--cell 30] [--size large] [--n 20000] [--tune EVALS]`: refer to
  [Lost-person prior](Lost-person-prior.md#the-agent-model---model-agents-sarfootagents).
- `sarfoot.video --dataset DIR [--algos aco,ga,pso,greedy] [--frames 240] [--fps 24] [--out out/alto_adige.mp4]`:
  refer to [Results](Results.md#videos).

## Next

- [Planners](Planners.md): which planner to use.
- [Development](Development.md): the code layout and how to add a planner.
