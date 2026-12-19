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
- **A point without a dataset**: `--point lon,lat`. The code builds the prior from OSM and ESA WorldCover.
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
| `--dataset` | none (synthetic) | A SAREnv dataset folder |
| `--size` | `medium` | `small`, `medium`, `large`: the circle around the IPP (Koester's 25/50/75 % distance; no `xlarge`: our SAREnv datasets end at `large`) |
| `--cell` | the dataset's 30 m | Grid cell in m (10 for the fine grid) |
| `--rescuer` | `hiker` | The teams' walk profile: `hiker` or `climber` |
| `--teams`, `--hours` | 4, 4 | Number of teams and the time budget |
| `--sweep`, `--pod` | 60 m, 0.8 | Width that a team sees, probability of detection per pass |
| `--evals` | 1500 | Fitness evaluations per metaheuristic |
| `--victims` | 500 | Sampled lost persons for the "found" metric |
| `--algos` | all | Comma-separated subset of `random,greedy,levy,aco,pso,gwo,ga` |
| `--seed`, `--seeds` | 0, 1 | Random seed, and the number of runs to average |
| `--out` | `sar-foot/out` | Output folder (the same for every command, wherever it runs) |

It prints one row per planner and writes:

- `out/compare.png`: the routes of each planner on the prior and the hillshade.
- `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`.

### `sarfoot.poa`: the lost-person prior

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | the `chegul` dataset | A SAREnv dataset (its heatmap is the baseline), or the IPP as `lon,lat` (no dataset) |
| `--victim` | `hiker` | Koester's category: `hiker`, `gatherer`, `hunter`, `climber`, `dementia`, `average` |
| `--size`, `--cell` | `medium`, 10 m | The circle and the grid |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only |
| `--relief` | on | Multiply the category factor by Jacobs' relief factor: low points and high points (the elevation rank in 2 km), his uninjured and injured PDENs mixed by the victim's status (hiker ×2.25 and ×1.71). `--no-relief` removes it; see [Lost-person prior](Lost-person-prior.md) |
| `--eps` | 0.05 | Uniform share (refer to [Lost-person prior](Lost-person-prior.md)) |
| `--hub-pod` | 0.6 | POD at the IPP of the reflex hub search before the planners (the 25 % ring, at most 0.3 km, soft); 0: none |
| `--model` | `raked` | `raked` (Koester's distance, Jacobs' PDENs) or `agents` (Monte Carlo strategies) |
| `--pace` | fitted | `agents` only: the share of the walking speed (default: fitted to Koester's median distance) |
| `--rescuer`, `--teams`, `--hours`, `--evals`, `--seed` | as `sarfoot.run` | With `--cross` |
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
