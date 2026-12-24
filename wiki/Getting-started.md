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
python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --algos climb,ga,aco,greedy   # MP4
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
| `--nodes` | `tasks` | `tasks`: plan over zones, trail stretches and points (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)). `hubs`: over the peaks of the prior, the benchmark |
| `--evals` | 1500 | Fitness evaluations per metaheuristic |
| `--victims` | 500 | Sampled lost persons for the "found" metric |
| `--algos` | all | Comma-separated subset of `random,greedy,aco,ga,cc,hgs,climb` |
| `--seed`, `--seeds` | 0, 1 | Random seed, and the number of runs to average |
| `--out` | `sar-foot/out` | Output folder (the same for every command, wherever it runs) |

It prints one row per planner, with its `disc` as a share of the upper bound (column `bound`), and the bound itself
(refer to [Search problem](Search-problem.md#the-upper-bound)). The shares are of the circle; the last line gives the chance that
the person is outside it (ROW). It writes:

- `out/compare.pdf`: the routes of each planner on the prior and the hillshade.
- `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`.

### `scripts/maps.py`: the map book

`python scripts/maps.py [--dataset DATASET] [--cell 10] [--victim hiker] [--teams 4] [--hours 4]` (default: Chegul) writes `out/maps.pdf`:
seven A3 sheets at an exact scale (Chegul: 1:25 000, sheet 7 1:10 000). The maps show the cells of the model as they are, in the exact colours
of the legend: no smoothing and no hillshade. The tables count the same cells. Each sheet draws only the OSM layers that its theme needs, and
washes out the ground outside the search circle. Every raster has at least 300 dpi.

1. **Satellite image**: Esri World Imagery (Clarity), with the IPP, Koester's distances and the names. The first run downloads the tiles
   (then: the engine's cache, `imagery/`).
2. **Fastest step**: the walking speed (km/h) into each cell from its best neighbour (the walk model of a hiker: slope, cover, trails). With the
   ground and the POA per speed class. Stripes on a colour: too steep to climb straight, the speed is along the slope. The planners also limit
   a team to `search_kmh` (2 km/h) off the trails; the sheet does not.
3. **Features**: Koester's find-location category of each cell as the model has it (pale), with the exact OSM lines and buildings on top
   (solid; `mapengine.sar.OVERLAYS`), their length in the circle, the places to check, and the share of the ground and of the finds per category.
4. **Altitude from the IPP**: the height above or below the IPP, with lines every 10 m and 100 m, one colour per 100 m (200 m if the
   relief is over 1800 m), and the POA per class.
5. **POA and walking time**: the prior that the planners use (after the hub search) in % per hectare, with the isochrones of the fastest walk
   from the IPP, and the POA per time band.
6. **Search partitions**: the zones, lines and points, coloured by the detectable prior per hour of search, and the first 16 tasks. A point can
   have more than one place of sheet 3 (one kind, within 30 m); a place that no team can reach and leave in time is not a task.
7. **Partitions, the core**: the window with the most POA, with the numbers of sheet 6 and its first 28 tasks.

No planner runs. Chegul takes about 30 s and 3.5 GB.

### `scripts/partition.py`: the map of the search tasks

`python scripts/partition.py [--dataset DATASET] [--cell 10] [--victim hiker] [--teams 4] [--hours 4]` (default: Chegul) draws the
zones, lines and points, numbered by priority (1: the most probable), with Koester's distances from the IPP. The colour
is the detectable prior per hour of search. It writes `out/partition.pdf` (vector lines). No planner runs.

### `scripts/bio_protos.py`: NSGA-II and GP

`python scripts/bio_protos.py [--train DATASET] [--test DATASET] [--evals 1500]` (no dataset: synthetic seeds 0 and
1). On search tasks, it prints the NSGA-II front (disc against the team-hours off the trails) with greedy, GA, CC and `climb` as
points, and writes `out/pareto.pdf`. Then it evolves a GP dispatch rule on the training area and prints its fitness
against greedy on both areas.

### `scripts/elites.py`: MAP-Elites

`python scripts/elites.py [--dataset DATASET] [--evals 5000] [--seeds 5] [--clues 20] [--replan 300 3000] [--jobs N]` (no
dataset: synthetic). It compares the MAP-Elites archive with the NSGA-II front, and three ways to plan again after a
clue. It writes `out/elites.pdf`: the best plan of each box. `--jobs` is the number of processes (default: half of the
cores).

### `scripts/robust.py`: plans against uncertain priors

`python scripts/robust.py --dataset DATASET [--fit DATASET ...] [--evals 5000] [--seeds 5] [--eta 10] [--jobs N]` (a dataset is necessary). It
builds 32 plausible priors, makes one reference plan for each, and prints the regret of coevolution and its controls.
One run takes about 2–3 minutes with 9 processes. `--fit`: the scenarios are the agent behaviours that explain Koester's tables on
these other areas ([Results](Results.md#scenarios-from-plausible-behaviours---fit)).

### `scripts/people.py`: a population of lost persons

`python scripts/people.py --datasets DATASET [DATASET ...] [--seeds 3] [--n 3000] [--gens 30] [--no-ablation] [--jobs N] [--out out]`. It
evolves the people on all areas but one and scores them on that one. With one dataset, it evolves and scores on the same area: this
gap is not a test. It writes `out/people.pdf`. Per area: the ground, the usual prior on
the exact cells and smoothed, the POA of the evolved population, and its difference from the smoothed prior.
`--no-ablation` runs only the evolved population, for the figure. Each process uses about 0.7 GB: set `--jobs` to fit the free memory.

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
| `--rescuer`, `--teams`, `--hours`, `--evals`, `--seed` | as `sarfoot.run` | The search rows of `poa.pdf`, with the hill climbing plan on the search tasks, and `--cross` (on hubs: less memory). The plan needs the task trees: a run on Chegul at 10 m takes about 35 s and 3.2 GB |
| `--out` | `sar-foot/out` | Output folder |
| `--cross` | off | Also plan on each prior and score each plan on both (slow) |

It writes `poa.pdf` and `easiest.pdf`, and prints the mass per category, the ROW (the finds outside the circle), the
distance quantiles and the elevation change (Koester, baseline, model). The panels of `poa.pdf` are described in
[Lost-person prior](Lost-person-prior.md#outputs-of-sarfootpoa).

### `sarfoot.agents`, `sarfoot.video`

- `sarfoot.agents --point lon,lat [--victim hiker] [--cell 30] [--size large] [--n 20000] [--tune EVALS]`: refer to
  [Lost-person prior](Lost-person-prior.md#the-agent-model---model-agents-sarfootagents).
- `sarfoot.video --dataset DIR [--algos climb,ga,aco,greedy] [--frames 240] [--fps 24] [--out out/alto_adige.mp4]`:
  refer to [Results](Results.md#videos).

## Next

- [Planners](Planners.md): which planner to use.
- [Development](Development.md): the code layout and how to add a planner.
