# sar-foot wiki

sar-foot plans the routes of foot search teams in wilderness search and rescue (SAR). It is the main contribution of
the resq project.

- It starts from the lost-person prior of [SAREnv](https://github.com/namurproject/SAREnv) (Grøntved et al. 2025).
  SAREnv is a benchmark for UAV search.
- It adds the terrain that a walker feels: slope, trails, land cover, cliffs, water, bridges and tunnels.
- It builds its own prior from Koester's *Lost Person Behavior* (2008), on the walking distance and not on the
  straight distance.
- It compares seven planners on one shared simulator: hill climbing, GA, cooperative coevolution, hybrid genetic search, ACO, greedy and random, and it gives an upper bound
  that no plan can beat. Lévy foraging is the field fallback.

The target area is Trentino-Alto Adige.

## The short answer

**Plan over search tasks with hill climbing, and plan again at each shift.** It beats greedy by 8–36 % and is level with
the GA and cooperative coevolution, with less code. No plan reaches more than about 56 % of the upper bound: the next gains are in the problem, not in the optimizer. Refer to
[Planners](Planners.md) and [Results](Results.md).

## Pages

| Page | Contents |
|---|---|
| [Getting started](Getting-started.md) | Install, data, the commands and their outputs |
| [Foot search vs. UAV search](Foot-search-vs-UAV.md) | What SAREnv gives, and why a foot search is a different problem |
| [Terrain and walk model](Terrain-and-walk-model.md) | Elevation, trails, cover, levels, the walking-time graph |
| [Lost-person prior](Lost-person-prior.md) | Koester's tables, ring mass, raking, the agent model |
| [Search problem and metrics](Search-problem.md) | Tasks, hubs, plans, sight range and POD, POS, the fitness, the upper bound |
| [Planners](Planners.md) | The seven planners, the NSGA-II, MAP-Elites, coevolution and GP prototypes and the field rule, when to use each, how to add one |
| [Field operations](Field-operations.md) | How to use the planners before and during a search |
| [Results](Results.md) | The benchmark on SAREnv's Alpine scenarios |
| [Trentino-Alto Adige](Trentino-Alto-Adige.md) | Notes for the target area |
| [Italian SAR cases](Italian-SAR-cases.md) | CNSAS and VVF statistics, 434 coded searches, the clue rates, and where bio-inspired methods fit |
| [Engine integration](Engine-integration.md) | What sar-foot shares with the map engine |
| [Development](Development.md) | Code layout, tests, conventions |
| [Limits and next steps](Limits-and-next-steps.md) | What the model does not do yet |
| [References](References.md) | Papers and books |

## Where the code is

| Path | Contents |
|---|---|
| `sar-foot/sarfoot/` | The `sarfoot` package: terrain, prior, problem, planners, CLIs |
| `engine/py/mapengine/` | The walk model (`walk.py`, `ways.py`) and the SAR categories (`sar.py`), shared with the map |
| `SAREnv/` | Our fork of SAREnv: datasets and Koester's hiker tables |
| `engine/index.html` | The map that shows the overlays (<http://localhost:8080>) |
