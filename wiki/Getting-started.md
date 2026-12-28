# Getting started

From zero to your first search plan. If a word is new, look in the [Glossary](Glossary.md).

## 1. Install

Follow the [setup in the root README](../README.md#setup): one virtual environment, `pip install -r requirements.txt`.
To install only sar-foot: `pip install -e engine/py -r SAREnv/requirements.txt -e SAREnv -e sar-foot`.

## 2. Check that it works

No data and no network:

```bash
cd sar-foot
python -m sarfoot.run --algos greedy,cc     # a small synthetic area
```

You get one row per planner. Open `out/compare.pdf` to see the routes.

## 3. Plan a real search

Four teams, four hours, around Povo:

```bash
python -m sarfoot.run --point 11.150,46.065 --victim hiker --teams 4 --hours 4 --algos cc --evals 3000
```

The first run in a new area downloads the map data, so it can take some minutes. The next runs use the cache.

| File in `out/` | What it is |
|---|---|
| `compare.pdf` | the routes on the probability map |
| `routes.geojson` | one line per team, for QGIS or another map |
| `runs.csv` | the scores |

## 4. Look at the inputs

```bash
python -m sarfoot.poa --point 11.150,46.065                 # where is the person? out/poa.pdf
python scripts/maps.py --dataset ../SAREnv/sarenv_dataset/21   # the map book, seven A3 sheets: out/maps.pdf
```

`maps.py` needs about 3 GB of free memory.

## Where the data come from

- **SAREnv datasets**: `SAREnv/sarenv_dataset/<n>/` (`features.geojson`, `heatmap.npy`). The datasets that we use
  (the Alpine benchmarks 16, 20, 21, 23 and our `povo` and `chegul`) are listed in
  [SAREnv/README.md](../SAREnv/README.md#datasets-that-we-use). `chegul` is the default of `sarfoot.poa`.
  - A SAREnv bin is a little more than 30 m: the master box over the master shape (Chegul: 11 600 m / 386 = 30.052 m).
    SAREnv's loader crops with 30 m, but `from_sarenv` places the bins at their true size. With 30 m the map moved up
    to 20 m, and the heatmap over its log-normal pdf was wrong by up to 11 % near the IPP.
- **A point without a dataset**: `--point lon,lat` (`sarfoot.run`, `sarfoot.poa`, `sarfoot.agents`). The code builds the prior from OSM and ESA WorldCover.
- **OSM**: a local Geofabrik extract is faster and stable: `python -m mapengine.osm download <region>`.
- **Elevation**: Mapterhorn through the engine (z13–14), downloaded on demand into `~/.cache/mapengine`.

## Next

- [Commands](Commands.md): every command and option.
- [Planners](Planners.md): what CC does, and the methods that we compared it with.
- [Development](Development.md): the code layout and the tests.
