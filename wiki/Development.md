# Development

## Code layout

| Path | Contents |
|---|---|
| `sarfoot/terrain.py` | `Terrain` (the layers) and its builders: `from_sarenv`, `from_point`, `synthetic` |
| `sarfoot/prior.py` | Koester's tables (`VICTIMS`, `KM`), Jacobs' PDENs and the prior model (`model`, `ring_mass`, `equal_area_km`, `rake`) |
| `sarfoot/poa.py` | The prior on a terrain against a baseline, and its report. CLI. |
| `sarfoot/plots.py` | The figure of `sarfoot.poa` (`poa.pdf`), and the shared drawing tools: `save` (every PDF, made small), `hillshade`, `outlines` and `zone_polygons` (zones with 45° edges), `SUNSET` (the colour map of every prior) |
| `sarfoot/cli.py` | The options that `run`, `poa` and `video` share, and the terrain that they choose |
| `sarfoot/problem.py` | `SIGHT` (sight range and POD per cover); `Problem`: tasks and hubs, fastest paths, `legs_of` (each leg, with the checks on the way), `feasible`, `expand`, `construct`, metrics, `posterior`, `bound` |
| `sarfoot/algos/` | The planners, `ALGOS`, the moves (`neighbour`) and `local_search` |
| `sarfoot/run.py` | Compare the planners. CLI. |
| `sarfoot/video.py` | GIF or MP4 of the planners side by side. CLI. |
| `scripts/make_dataset.py` | A SAREnv dataset around a point |
| `scripts/cases.py` | The tables of the [Italian SAR cases](Italian-SAR-cases.md), from `data/italian_cases.csv` |
| `scripts/final.py` | The [final experiments](Results.md#final-experiments): 17 areas, the planners, NSGA-II, the checks |
| `report/report.tex` | The text of the 4-page course report (IEEE class) |
| `scripts/report.py` | Its numbers, tables and figures from the files of `final.py`, and the PDF; `report_data.py`: statistics and figures |
| `scripts/wiki_images.py` | The images of this wiki (`wiki/img/`) |
| `scripts/wiki_charts.py` | The charts among them: one function per figure |
| `scripts/maps.py` | The map book: seven A3 sheets |
| `tests/test_sarfoot.py` | The self-check |
| `papers/` | The papers and our notes; [papers/README.md](../sar-foot/papers/README.md) summarises each one |
| `out/` | Outputs. Git ignores new files there. |

## `Problem` arguments

```python
Problem(terrain, teams=4, hours=4.0, hubs=300, starts=None, base=None, profile="hiker",
        sight=None, plan=True, nodes="tasks", late=1.0)
```

- `starts`: one (row, col) per team. Default: the trail or road cell (of a grade that the profile can walk) with the least walk from the IPP, for all (a team comes by road or trail). If a team cannot walk
  from any to the IPP and back in the shift, the IPP.
- `late`: the worth of a find at the end of the budget, relative to a find now. Default: 1 (refer to [Metrics](Search-problem.md#metrics)).
- `base`: one (row, col) per team, where the team must be at the end of the budget. Default: its start. At a shift
  change, `starts` are the teams' positions and `base` is the base.
- `profile`: the rescuers' walk profile.
- `sight`: rows that replace rows of `SIGHT`, for example `{"wood": (30, 0.55)}` for a low-visibility subject. `"way"` is the POD floor on the trails.
- `plan=False`: stop before the hub trees (GBs on a 10 m grid). The maps, the hubs and `bound()` stay.
- `nodes="tasks"` (default): plan over search tasks (next section). `nodes="hubs"`: plan over hubs, the benchmark. `hubs` caps their number, by value. Every
  point task in the reach stays, on top of this number.

## Memory of the hub trees

The hub trees use hubs × nodes in the reach × 8 bytes. A task counts twice, once per direction. On a large grid, 4 processes
make them, in shared memory (`scipy`'s Dijkstra holds the GIL, so threads do not help). Chegul ("medium" at 10 m, 300
tasks): 1.2 GB, 13 s.

## Tests

```bash
cd sar-foot
python -m tests.test_sarfoot        # or: pytest
pytest ../engine/py/tests           # the shared walk model and OSM code
```

The tests use the synthetic scenario. They need no network and no dataset. They check:

- the simulator's sums and the routes of every planner in `ALGOS`, back at the base, below the upper bound;
- the sight rule (min of the two ranges, the target's POD), the gain of repeated sightings, the pace of a team on and off
  the trails and the return to a base away from the start;
- the search tasks: one owner per task, sweeps from both ends, transfers and swaps between teams, and the same plan from
  `climb` twice;
- the check of each place within 30 m of a track, once, also from a trail; the walks along trails and lines, cell by cell and joined at the junctions;
- bridges and tunnels; short bridges, shore trails and river banks on the 20 m grid; steep ground off the trails;
- a start or base that is wrong, too far or in a lake, and the start of a plan on the trails only;
- the raking of the prior to Koester's distance bins;
- the water shore;
- Koester's ring mass on an even disk, the tables of every terrain, and the blend of two categories;
- the ROW after a search, and the low drainages;
- Jacobs' PDENs fitted to Koester's shares, the relief factor;
- the equal-area walking distance, and steep ground that a subject can reach but a searcher cannot walk;
- the `sarfoot.poa` report and the plots.

## Conventions

- Keep the code short. Use numpy, scipy and the engine before you add a dependency.
- Every grid in sar-foot has row 0 at the south edge (as SAREnv). The engine's rasters (`mapengine.ways`) follow
  rasterio: row 0 at the north edge. `terrain.py` flips between them.
- The factors of the ground go in `engine/py/mapengine/data/walk_tables.json`, not in the code. What only a search team has (its pace, the sight range, the
  time of a check) is at the top of `sarfoot/problem.py`, with the source.
- When the colours or the categories of the engine's SAREnv overlay change, bump `?v=` in `engine/js/catalog.js`:
  browsers keep a tile for a day.
- `mapengine.sar.CATEGORIES` follows the order of SAREnv's `FEATURE_PROBABILITIES`: sar-foot indexes its find tables with it.
- Write the docs in simple, short sentences (ASD-STE100, about 70 % strict).
- Results in the README and the wiki must come from a command that is written next to them.
- A new word goes in the [Glossary](Glossary.md), a new option in [Commands](Commands.md).
