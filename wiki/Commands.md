# Commands

Every command and option. New here? Start with [Getting started](Getting-started.md).

Run all commands from `sar-foot/`.

```bash
python -m sarfoot.run                                                       # synthetic scenario, offline
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --coarse 1 --rescuer climber  # 10 m grid
python -m sarfoot.poa                                                       # prior vs. SAREnv's heatmap (Chegul)
python -m sarfoot.poa --dataset ../SAREnv/sarenv_dataset/povo               # the same on another dataset
python -m sarfoot.poa --point 11.150,46.065                                 # Koester prior, no dataset (Povo)
python -m sarfoot.agents --point 11.150,46.065 --victim hiker               # lost-person agents (Monte Carlo)
python -m sarfoot.clues --point 11.150,46.065 --clue message,11.158,46.071,h=2 --clue object,11.161,46.074   # the map after the clues
python -m sarfoot.video --dataset ../SAREnv/sarenv_dataset/21 --teams 5      # GIF: greedy, climb, GA, CC and ACO side by side
python scripts/make_dataset.py povo 11.150 46.065                           # a new SAREnv dataset
python scripts/video_example_layout.py ../SAREnv/sarenv_dataset/21 out/example_layout     # SAREnv's video, foot teams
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
| `--search-kmh` | 2 | Search speed off the trails; on a trail a team walks at Tobler's speed (hasty). Sight range and POD: per cover, refer to [Search problem](Search-problem.md#sight-range-and-pod) |
| `--nodes` | `tasks` | `tasks`: plan over zones, trail stretches and points (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)). `hubs`: over the peaks of the prior, the benchmark |
| `--late` | 1 | Worth of a find at the end of the shift, relative to a find now: 1, the fitness is `pos`; 0.05, SAREnv's discount |
| `--evals` | 1500 | Fitness evaluations per metaheuristic |
| `--victims` | 500 | Sampled lost persons for the "found" metric |
| `--algos` | all | Comma-separated subset of `random,greedy,aco,ga,cc,hgs,climb` |
| `--seed`, `--seeds` | 0, 1 | Random seed, and the number of runs to average |
| `--out` | `sar-foot/out` | Output folder (the same for every command, wherever it runs) |

It prints one row per planner, with its `disc` as a share of the upper bound (column `bound`), and the bound itself
(refer to [Search problem](Search-problem.md#the-upper-bound)). The shares are of the circle; the last line gives the chance that
the person is outside it (ROW). It writes:

- `out/compare.pdf`: the routes of each planner on the prior and the hillshade.
- `out/runs.csv`: one row per planner and seed, for the statistics.
- `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`.

## `scripts/maps.py`: the map book

`python scripts/maps.py [--dataset DATASET] [--victim hiker] [--teams 4] [--hours 4]` (default: Chegul) writes `out/maps.pdf`:
seven A3 sheets at an exact scale (Chegul: 1:24 000). The maps show the cells of the model as they are, in the exact colours
of the legend, without a hillshade. The tables count the same cells. Only the partitions and the impassable hatch are drawn with 45° edges in place of
steps, and the hatch has its small gaps closed (a 5 × 5 closing, then a 3 × 3 opening), so it can cover a little passable ground. Each sheet draws only the OSM layers that its theme needs, and
washes out the ground outside the search circle. Every raster has at least 300 dpi.

1. **Features**: Koester's find-location category of each cell as the model has it (pale), with the exact OSM lines and buildings on top
   (solid; `mapengine.sar.OVERLAYS`), their length in the circle, the places to check, and the share of the ground and of the finds per category,
   and Koester's distances in km (the rings on the maps have no labels).
2. **Satellite image**: Esri World Imagery (Clarity), with the IPP, Koester's distances and the names (only this sheet
   and sheet 1 have names). The first run downloads the tiles (then: the engine's cache, `imagery/`).
3. **Altitude from the IPP**: the height above or below the IPP, with lines every 10 m and 100 m, one colour per 100 m (200 m if the
   relief is over 1800 m), the POA per class, and the OSM features and places of sheet 1.
4. **Fastest step**: the walking speed (km/h) into each cell from its best neighbour (the walk model of a hiker: slope, cover, trails). With the
   ground and the POA per speed class. Stripes on a colour: too steep to climb straight, the speed is along the slope. The planners also limit
   a team to `search_kmh` (2 km/h) off the trails; the sheet does not.
5. **POA and walking time**: the prior that the planners use in % per hectare, with the isochrones of the fastest walk
   from the IPP, the POA per time band, and a hatch on the impassable ground.
6. **Search partitions**: the zones, lines and points, coloured by the detectable prior per hour of search, and the first 16 tasks. A point can
   have more than one place of sheet 1 (one kind, within 30 m); a place that no team can reach and leave in time is not a task.
   Ground that only a line sees has the colour of the line. White ground without an outline has no task: no team can search it in time, or its
   value is below the tasks that the planner keeps (`hubs`, 300).

7. **Options**: up to four plans of the same shift, from no hour off the trails to more, each with its routes and its find. Plan 1 is CC
   on the trails only, the others are NSGA-II's.

The planners run only for sheet 7.

## `scripts/partition.py`: the map of the search tasks

`python scripts/partition.py [--dataset DATASET] [--victim hiker] [--teams 4] [--hours 4]` (default: Chegul) draws the
zones, lines and points, numbered by priority (1: the most probable), with Koester's distances from the IPP. The colour
is the detectable prior per hour of search. It writes `out/partition.pdf` (vector lines). No planner runs.

## `scripts/final.py` and `scripts/report.py`: the course report

`python scripts/final.py [--seeds 10] [--evals 5000] [--jobs 16] [--parts pos,late,two,trails,check] [--areas 21,Povo]` runs the
[final experiments](Results.md#final-experiments): ten areas, the planners with and without the discount, NSGA-II against a
weighted hill climbing, a plan on the trails only, and the checks of the simulator. It writes `out/final/`: `runs.csv`, `curves.csv`, `checks.csv` and `fronts.json`.
On 30 m cells it took 23 minutes with `--jobs 20`, and less than 11 GB. On the 20 m cells of today it needs more of both: watch the memory, and use fewer jobs.

`python scripts/report.py` then writes the numbers, the tables and the figures into the same folder, with a copy of `report/report.tex`.

- **To edit the text**: change `sar-foot/report/report.tex` (IEEE class). A number in it is `\N{key}`: do not type numbers by hand.
- **To get the PDF**: the script calls `tectonic` or `latexmk`, if you have one of them. If not, upload the folder `out/final/` to Overleaf.
- A red "Draft" line in the title means that the data are older than the model: run `final.py` again.

## `scripts/wiki_images.py`: the images of this wiki

`python scripts/maps.py --dataset ../SAREnv/sarenv_dataset/povo && python scripts/wiki_images.py` writes `wiki/img/`. It needs `pdftoppm` (poppler).

## `scripts/bio_protos.py`: NSGA-II and GP

`python scripts/bio_protos.py [--train DATASET] [--test DATASET] [--evals 1500]` (no dataset: synthetic seeds 0 and
1). On search tasks, it prints the NSGA-II front (disc against the team-hours off the trails) with greedy, GA, CC and `climb` as
points, and writes `out/pareto.pdf`. Then it evolves a GP dispatch rule on the training area and prints its fitness
against greedy on both areas.

## `scripts/elites.py`: MAP-Elites

`python scripts/elites.py [--dataset DATASET] [--evals 5000] [--seeds 5] [--clues 20] [--replan 300 3000] [--jobs N]` (no
dataset: synthetic). It compares the MAP-Elites archive with the NSGA-II front, and three ways to plan again after a
clue. It writes `out/elites.pdf`: the best plan of each box. `--jobs` is the number of processes (default: half of the
cores).

## `scripts/robust.py`: plans against uncertain priors

`python scripts/robust.py --dataset DATASET [--fit DATASET ...] [--evals 5000] [--seeds 5] [--eta 10] [--jobs N]` (a dataset is necessary). It
builds 16 plausible priors, makes one reference plan for each, and prints the regret of coevolution and its controls.
One run takes about 2–3 minutes with 9 processes. `--fit`: the scenarios are the agent behaviours that explain Koester's tables on
these other areas ([Results](Results-archive.md#scenarios-from-plausible-behaviours---fit)).

## `scripts/people.py`: a population of lost persons

`python scripts/people.py --datasets DATASET [DATASET ...] [--seeds 3] [--n 3000] [--gens 30] [--no-ablation] [--jobs N] [--out out]`. It
evolves the people on all areas but one and scores them on that one. With one dataset, it evolves and scores on the same area: this
gap is not a test. It writes `out/people.pdf`. Per area: the ground, the usual prior on
the exact cells and smoothed, the POA of the evolved population, and its difference from the smoothed prior.
`--no-ablation` runs only the evolved population, for the figure. Each process uses about 0.7 GB: set `--jobs` to fit the free memory.

## `scripts/clues.py`: the test of the clues

`python scripts/clues.py [--dataset DIR | --point lon,lat] [--cases 100] [--precise 0] [--truth koester] [--n 20000] [--jobs N]` (no area: synthetic). It simulates persons with
clues at the Italian rates, or with `--precise` app fixes each. It prints how well each method finds the true place
([Results](Results-archive.md#clues-reweighting-against-evolution)).

## `sarfoot.clues`: the map after the clues

`python -m sarfoot.clues (--point lon,lat | --dataset DIR) --clue CLUE [--clue CLUE ...] [--victim hiker] [--size medium] [--n 20000] [--evolve]`.
It writes `out/clues.pdf` and `out/clues.npy` (the map, row 0 south, sum 1). It prints the hypotheses: the peaks of the map,
with the probability within 500 m of each.

- A clue is `kind,lon,lat` plus options. The kinds: `app`, `message`, `imsi`, `camera`, `book`, `witness`, `object`, `cell`, `voice`, `dog`.
- `h=`: the hours after the person left the IPP. Without it, the person was there at some time of the walk.
- `sigma=`: the error in m. `false=`: the chance that the clue is false, more than 0 and at most 1.
- `cell`, `voice` and `dog` are sectors from their point: `bearing=` (degrees from north), `width=` (half angle) and `range=` (m).
  `voice` and `dog` must have a bearing. A `cell` without one is a circle. Only these three can be outside the area.
- A vehicle is not a clue here: use its place as `--point`. The map does not know the earlier searches: refer to
  [Field operations](Field-operations.md#4-clues).
- `--no-koester`: without the correction to Koester's prior. This and `--evolve`: refer to [Lost-person prior](Lost-person-prior.md#clues-sarfootclues).

## `sarfoot.poa`: the lost-person prior

| Option | Default | Meaning |
|---|---|---|
| `--dataset` or `--point` | the `chegul` dataset | A SAREnv dataset (its heatmap is the baseline), or the IPP as `lon,lat` (no dataset) |
| `--victim` | `hiker` | Koester's category: `hiker`, `gatherer`, `hunter`, `climber`, `dementia`, `despondent`, `child1-3`, `child4-6`, `child7-9`, `child10-12`, `youth`; or a blend: `hunter:0.5,despondent:0.5` |
| `--elapsed` | none | Hours since the person was last seen: draws the farthest that a walker can be, for the containment |
| `--size` | `medium` | The circle. The grid is always 10 m |
| `--env`, `--climate` | `mountainous`, `temperate` | With `--point` only |
| `--relief` | on | Multiply the category factor by Jacobs' relief factor: low points and high points (the elevation rank in 2 km), his uninjured and injured PDENs mixed by the victim's status (hiker ×2.25 and ×1.71). `--no-relief` removes it; see [Lost-person prior](Lost-person-prior.md) |
| `--eps` | 0.05 | Uniform share (refer to [Lost-person prior](Lost-person-prior.md)) |
| `--model` | `raked` | `raked` (Koester's distance, Jacobs' PDENs) or `agents` (Monte Carlo strategies) |
| `--pace` | fitted | `agents` only: the share of the walking speed (default: fitted to Koester's median distance) |
| `--rescuer`, `--teams`, `--hours`, `--evals`, `--seed` | as `sarfoot.run` | The search rows of `poa.pdf`, with the CC plan on the search tasks, and `--cross` (on hubs: less memory). The plan needs the task trees: a run on Chegul at 10 m takes about 35 s and 3.2 GB |
| `--out` | `sar-foot/out` | Output folder |
| `--cross` | off | Also plan on each prior and score each plan on both (slow) |

It writes `poa.pdf` and `easiest.pdf`, and prints the mass per category, the ROW (the finds outside the circle), the
distance quantiles and the elevation change (Koester, baseline, model). The panels of `poa.pdf` are described in
[Lost-person prior](Lost-person-prior.md#outputs-of-sarfootpoa).

## `sarfoot.agents`, `sarfoot.video`

- `sarfoot.agents --point lon,lat [--victim hiker] [--size large] [--n 20000] [--tune EVALS]`: refer to
  [Lost-person prior](Lost-person-prior.md#the-agent-model---model-agents-sarfootagents).
- `sarfoot.video --dataset DIR [--algos greedy,climb,ga,cc,aco] [--teams 4] [--hours 4] [--evals 5000] [--frames 120] [--fps 12] [--width 1200] [--out out/algos.gif]`:
  a `.gif` or `.mp4`, as the name of `--out` says (it needs `ffmpeg`). The teams walk, the ground that they see lights up, and bars show the find so far.

Next: [Planners](Planners.md).
