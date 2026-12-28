# Commands

Every command and option. New here? Start with [Getting started](Getting-started.md).

Run all commands from `sar-foot/`.

```bash
python -m sarfoot.run                                                       # synthetic scenario, offline
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --coarse 1 --rescuer climber  # 10 m grid
python -m sarfoot.poa                                                       # prior vs. SAREnv's heatmap (Val Gardena, SAREnv 21)
python -m sarfoot.poa --dataset ../SAREnv/sarenv_dataset/povo               # the same on another dataset
python -m sarfoot.poa --point 11.150,46.065                                 # Koester prior, no dataset (Povo)
python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --teams 5      # GIF: greedy, climb, GA, CC and ACO side by side
python scripts/make_dataset.py povo 11.150 46.065                           # a new SAREnv dataset
python -m tests.test_sarfoot                                                # the self-check (or pytest)
```

## `sarfoot.run`: compare the planners

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | none (synthetic) | A SAREnv dataset folder, or the IPP as `lon,lat` (no dataset) |
| `--prior` | `koester` | `koester`: our [Koester prior](Lost-person-prior.md). `sarenv`: the dataset's own heatmap (needs `--dataset`) |
| `--victim` | `hiker` | Koester's category, as in `sarfoot.poa` |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only (a dataset has its own) |
| `--size` | `medium` | `small`, `medium`, `large`: the circle around the IPP (Koester's 25/50/75 % distance; no `xlarge`: our SAREnv datasets end at `large`) |
| `--coarse` | 2 | Cells of F × 10 m: 2 is 20 m, 1 is the fine grid, 3 (30 m) is a fast trial. The synthetic scenario always has 30 m |
| `--rescuer` | `hiker` | The teams' walk profile: `hiker` or `climber` |
| `--teams`, `--hours` | 4, 4 | Number of teams and the time budget |
| `--nodes` | `tasks` | `tasks`: plan over zones, trail stretches and points (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)). `hubs`: over the peaks of the prior, the benchmark |
| `--late` | 1 | Worth of a find at the end of the shift, relative to a find now: 1, the fitness is `pos`; 0.05, SAREnv's discount |
| `--evals` | 1500 | Fitness evaluations per metaheuristic |
| `--victims` | 500 | Sampled lost persons for the "found" metric |
| `--algos` | all | Comma-separated subset of `random,greedy,aco,ga,cc,climb` |
| `--seed`, `--seeds` | 0, 1 | Random seed, and the number of runs to average |
| `--out` | `sar-foot/out` | Output folder (the same for every command, wherever it runs) |

It prints one row per planner, with its `disc` as a share of the upper bound (column `bound`), and the bound itself
(refer to [Search problem](Search-problem.md#the-upper-bound)). The shares are of the circle; the last line gives the chance that
the person is outside it (ROW). It writes:

- `out/compare.pdf`: the routes of each planner on the prior and the hillshade.
- `out/runs.csv`: one row per planner and seed, for the statistics.
- `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`.

## `scripts/maps.py`: the map book

`python scripts/maps.py [--dataset DATASET] [--victim hiker] [--teams 4] [--hours 4] [--most H]` (default: Val Gardena, SAREnv 21) writes `out/maps.pdf`:
seven A3 sheets at an exact scale (Val Gardena: 1:24 000). The maps show the cells of the model as they are, in the exact colours
of the legend, without a hillshade. The tables count the same cells. Only the partitions and the impassable hatch are drawn with 45° edges in place of
steps, and the hatch has its small gaps closed (a 5 × 5 closing, then a 3 × 3 opening), so it can cover a little passable ground. Each sheet draws only the OSM layers that its theme needs, and
washes out the ground outside the search circle. Every raster has at least 300 dpi.

The map books are not in git (6 MB each): make them when you need them. One book takes 1 to 3 minutes and up to 4 GB of memory, thus make them one at a time. From `sar-foot/`:

```bash
python scripts/maps.py                                             # Val Gardena: out/maps.pdf
for a in chegul povo 16 17 21 25 27 46 47 51 56; do                # one book per area: out/maps/<area>/maps.pdf
  python scripts/maps.py --dataset ../SAREnv/sarenv_dataset/$a --out out/maps/$a
done
```

The seven sheets:

1. **Features**: Koester's find-location category of each cell as the model has it (pale), with the exact OSM lines and buildings on top
   (solid; `mapengine.sar.OVERLAYS`), their length in the circle, the places to check, and the share of the ground and of the finds per category,
   and Koester's distances in km (the rings on the maps have no labels).
2. **Satellite image**: Esri World Imagery (Clarity), with the IPP, Koester's distances and the names (only this sheet
   and sheet 1 have names). The first run downloads the tiles (then: the engine's cache, `imagery/`).
3. **Altitude from the IPP**: the height above or below the IPP, with lines every 10 m and 100 m, one colour per 100 m (200 m if the
   relief is over 1800 m), the POA per class, and the water, the OSM features and the places of sheet 1.
4. **Fastest step**: the walking speed (km/h) into each cell from its best neighbour (the walk model of a hiker: slope, cover, trails). With the
   ground and the POA per speed class. Arrows, every 10 mm: the easy directions (`sar.easiest_field`, as the engine's Easiest step); an
   arrow is longer and darker where the walk that way is faster, and red where only one way is easy. Stripes on a colour: too steep to climb straight, the speed is along the slope. A team is
   slower: at most 0.68 × Tobler on the trails and 0.40 × off them. The sheet does not show that.
5. **POA and walking time**: the prior that the planners use in % per hectare, with the isochrones of the fastest walk
   from the IPP, the POA per time band, and a hatch on the impassable ground.
6. **Search partitions**: the zones, lines and points, coloured by the detectable prior per hour of search, and the first 16 tasks. A point can
   have more than one place of sheet 1 (one kind, within 30 m); a place that no team can reach and leave in time is not a task.
   Ground that only a line sees has the colour of the line. White ground without an outline has no task: no team can search it in time, or its
   value is below the zones and lines that the planner keeps (`hubs`, 300).

7. **Options**: up to four plans of the same shift, from only on the trails to more hours off them, each with its routes, its checks (also those on the way) and its find. Plan 1 is CC
   on the trails only (its hours off the trails are the short walks to the checks beside them), the others are NSGA-II's.

With `--most H`, the NSGA-II plans of sheet 7 keep the [limit of the hours per team](Planners.md#hours-off-the-trails-per-team): `H` for the most exposed team, `H / k` for the k-th. The note on the sheet gives the limits.

The planners run only for sheet 7.

## `scripts/final.py` and `scripts/report.py`: the course report

`python scripts/final.py [--seeds 10] [--evals 5000] [--jobs 16] [--parts pos,late,two,trails,check] [--areas 21,Povo]` runs the
[final experiments](Results.md#final-experiments): 17 areas, the planners with and without the discount, NSGA-II against a
weighted hill climbing, a plan on the trails only, and the checks of the simulator. It writes `out/final/`: `runs.csv`, `curves.csv`, `checks.csv` and `fronts.json`.
The last run (Dec 28) took about 50 minutes with `--jobs 8`, one area at a time (`--areas 21 --out <folder>`), with a peak of 4.6 GB. The areas do not depend on each other: join the rows of the CSV files and the lists in `fronts.json`.
All areas in one run need more memory: we did not measure it.

`python scripts/report.py` then writes the numbers, the tables and the figures into the same folder, with a copy of `report/report.tex`.

- **To edit the text**: change `sar-foot/report/report.tex` (IEEE class). A number in it is `\N{key}`: do not type numbers by hand.
- **To get the PDF**: the script calls `tectonic` or `latexmk`, if you have one of them. If not, upload the folder `out/final/` to Overleaf.
- A red "Draft" line in the title means that the data are older than the model: run `final.py` again.

## `scripts/wiki_images.py`: the images of this wiki

`python scripts/maps.py && python scripts/wiki_images.py` writes all of `wiki/img/`. It needs `pdftoppm` (poppler), and the files of `scripts/final.py` in `out/final/` for the charts of [Results](Results.md).

`python scripts/wiki_images.py speed sight` draws only these charts, without `maps.py`. The names are in `CHARTS` (`scripts/wiki_charts.py`). All the charts take about one minute and 2.2 GB.

## `sarfoot.poa`: the lost-person prior

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | the dataset `21` (Val Gardena) | A SAREnv dataset (its heatmap is the baseline), or the IPP as `lon,lat` (no dataset) |
| `--victim` | `hiker` | Koester's category: `hiker`, `gatherer`, `hunter`, `climber`, `dementia`, `despondent`, `child1-3`, `child4-6`, `child7-9`, `child10-12`, `youth`; or a blend: `hunter:0.5,despondent:0.5` |
| `--elapsed` | none | Hours since the person was last seen: draws the farthest that a walker can be, for the containment |
| `--size` | `medium` | The circle. The grid is always 10 m |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only |
| `--relief` | on | Multiply the category factor by Jacobs' relief factor: low points and high points (the elevation rank in 2 km), his uninjured and injured PDENs mixed by the victim's status (hiker ×2.25 and ×1.71). `--no-relief` removes it; see [Lost-person prior](Lost-person-prior.md) |
| `--eps` | 0.05 | Uniform share (refer to [Lost-person prior](Lost-person-prior.md)) |
| `--rescuer`, `--teams`, `--hours`, `--evals`, `--seed` | as `sarfoot.run` | The search rows of `poa.pdf`, with the CC plan on the search tasks. The plan needs the task trees: a run on Chegul at 10 m takes about 35 s and 3.2 GB |
| `--out` | `sar-foot/out` | Output folder |

- `--point 11.150,46.065` needs no SAREnv dataset (`from_point`, about 20 s). The baseline is the same
  prior on the straight distance.
- `--dataset ...` uses a SAREnv dataset: its heatmap is the baseline.
- It writes `poa.pdf`:
  - row 1: the category, the elevation and the slope;
  - row 2, with `--dataset` only: SAREnv's own feature map, its log-normal and its heatmap. Light grey: no data, and
    in the feature map also within 100 m of the IPP, where the log-normal goes to 0. These cells are left out of the
    sum.
  - row 3 (row 2 without `--dataset`): the category factor (`prior.pden`, before the raking: no distance or time), Koester's ring mass and the
    prior;
  - the last two rows (the model only, none for SAREnv): the search steps on the model's prior (`Problem`).
    First row: the sight range R and the POD per pass from the cover, and the fastest step into each cell (0.68 × Tobler on the
    trails, 0.40 × off them). Second row: the detectable prior (prior × POD) with the search tasks (zones
    outlined, trail stretches as black lines, streams and power lines as blue lines, points as triangles; the title gives
    their numbers and, in brackets, the number of tasks before the cap) and the CC plan (one colour per team, `--teams`, `--evals`;
    a zone that a team sweeps has its colour), the walk out to each cell and back (the budget as a line), and
    the upper bound's effort (passes per cell).
    Refer to [Search problem](Search-problem.md).
  - The colour bars of rows 2 and 3 give "times more likely than average": the density over its mean in the circle (1 = average).
  - Each panel has a log scale from its 1st to its 99th percentile, with 1 in the middle of the colours. Ticks: 1 and
    3 a side, evenly in the log, the last on the end, 2 significant digits. Arrows: values beyond the scale.
  - The distance panel (the model's row, middle) has the walking-time isochrones (5 min thin, 15 min wider, 30 min wider again)
    and, in grey, the cells that a searcher cannot walk. Every panel is clipped to the circle and has Koester's distances
    as dashed rings; the first column labels them in km.
- It prints the mass per category, the ROW, the distance quantiles (straight and
  equal-area) and the elevation change (Koester, baseline, model).

## `sarfoot.video`: the planners side by side

`sarfoot.video [--algos greedy,climb,ga,cc,aco] [--teams 4] [--hours 4] [--evals 5000] [--frames 120] [--fps 12] [--width 1200] [--out out/algos.gif]`:
a `.gif` or `.mp4`, as the name of `--out` says (it needs `ffmpeg`). The terrain and the teams have the options of `sarfoot.run` (`--dataset` or `--point`, `--size`, `--victim`, `--rescuer`; default: Val Gardena). The teams walk, the ground that they see lights up, and bars show the find so far.

Next: [Planners](Planners.md).
