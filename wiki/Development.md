# Development

## Code layout

| Path | Contents |
|---|---|
| `sarfoot/terrain.py` | `Terrain` (the layers) and its builders: `from_sarenv`, `from_point`, `synthetic` |
| `sarfoot/prior.py` | Koester's tables (`VICTIMS`, `KM`), Jacobs' PDENs and the prior model (`model`, `ring_mass`, `equal_area_km`, `rake`) |
| `sarfoot/poa.py` | The prior on a terrain against a baseline, and its report. CLI. |
| `sarfoot/plots.py` | The figures of `sarfoot.poa`: `poa.pdf`, `easiest.pdf`; `save` (every PDF, made small), `zone_shapes` (zone outlines for a map) |
| `sarfoot/agents.py` | Lost-person agents (Monte Carlo of Koester's strategies), `tune`, `plausible`. CLI. |
| `sarfoot/population.py` | A population of different lost persons that evolves (`evolve`). A prototype |
| `sarfoot/problem.py` | `SIGHT` (sight range and POD per cover); `Problem`: tasks and hubs, fastest paths, `feasible`, `expand`, `construct`, metrics, `posterior`, `bound` |
| `sarfoot/algos/` | The planners, `ALGOS`, the moves (`neighbour`) and `local_search` |
| `sarfoot/run.py` | Compare the planners. CLI. |
| `sarfoot/video.py` | MP4 of the planners side by side. CLI. |
| `sarfoot/cmap.py` | The colour map of every prior (Paul Tol's "sunset") |
| `scripts/make_dataset.py` | A SAREnv dataset around a point |
| `scripts/cases.py` | The tables of the [Italian SAR cases](Italian-SAR-cases.md), from `data/italian_cases.csv` |
| `scripts/partition.py` | The search tasks (Z, L, P) on a map |
| `scripts/video_example_layout.py` | SAREnv's example video with foot teams |
| `tests/test_sarfoot.py` | The self-check |
| `docs/` | The papers and our notes; [docs/README.md](../sar-foot/docs/README.md) summarises each one |
| `out/`, `cache/` | Outputs and caches. Not in git. |

## Tests

```bash
cd sar-foot
python -m tests.test_sarfoot        # or: pytest
pytest ../engine/py/tests           # the shared walk model and OSM code
```

The tests use the synthetic scenario. They need no network and no dataset. They check:

- the simulator's sums and the routes of every planner in `ALGOS`, back at the base, below the upper bound;
- the sight rule (min of the two ranges, the target's POD), the gain of repeated sightings, the speed cap off the
  trails and the return to a base away from the start;
- the search tasks: one owner per task, sweeps from both ends, transfers and swaps between teams, and the same plan from
  `climb` twice;
- bridges and tunnels, also for the agents, the archive of plausible behaviours and the evolving population;
- the raking of the prior to Koester's distance bins;
- the water shore;
- Koester's ring mass on an even disk, the tables of every terrain, and the blend of two categories;
- the ROW after a search, and the low drainages;
- Jacobs' PDENs fitted to Koester's shares, the relief factor and the hub search;
- the equal-area walking distance, and steep ground that a subject can reach but a searcher cannot walk;
- the agent model;
- the `sarfoot.poa` report and the plots.

## Conventions

- Keep the code short. Use numpy, scipy and the engine before you add a dependency.
- Every grid in sar-foot has row 0 at the south edge (as SAREnv). The engine's rasters (`mapengine.ways`) follow
  rasterio: row 0 at the north edge. `terrain.py` flips between them.
- Model factors go in `engine/py/mapengine/data/walk_tables.json`, not in the code.
- Write the docs in simple, short sentences (ASD-STE100, about 70 % strict).
- Results in the README and the wiki must come from a command that is written next to them.
