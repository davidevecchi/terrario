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
| `scripts/final.py` | The [final experiments](Results.md#final-experiments): 10 areas, the planners, NSGA-II, the checks |
| `report/report.tex` | The text of the 4-page course report (IEEE class) |
| `scripts/report.py` | Its numbers, tables and figures from the files of `final.py`, and the PDF; `report_data.py`: statistics and figures |
| `scripts/wiki_images.py` | The images of this wiki (`wiki/img/`) |
| `scripts/maps.py` | The map book: seven A3 sheets |
| `tests/test_sarfoot.py` | The self-check |
| `docs/` | The papers and our notes; [docs/README.md](../sar-foot/docs/README.md) summarises each one |
| `out/` | Outputs. Git ignores new files there. |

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
