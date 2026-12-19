# sar-foot wiki

sar-foot plans the routes of foot search teams in wilderness search and rescue (SAR). It is the main contribution of
the resq project.

- It starts from the lost-person prior of [SAREnv](https://github.com/namurproject/SAREnv) (Grøntved et al. 2025).
  SAREnv is a benchmark for UAV search.
- It adds the terrain that a walker feels: slope, trails, land cover, cliffs, water, bridges and tunnels.
- It builds its own prior from Koester's *Lost Person Behavior* (2008), on the walking distance and not on the
  straight distance.
- It compares seven planners on one shared simulator: ACO, GA, PSO, GWO, Lévy foraging, greedy and random.

The target area is Trentino-Alto Adige.

## The short answer

**Plan with a metaheuristic, and plan again at each shift.** ACO, GA and PSO beat greedy by 19–32 % on the Alpine
scenarios. On the current model no single one is first everywhere (ACO was first on the older model). Refer to
[Planners](Planners.md) and [Results](Results.md).

## Pages

| Page | Contents |
|---|---|
| [Getting started](Getting-started.md) | Install, data, the commands and their outputs |
| [Foot search vs. UAV search](Foot-search-vs-UAV.md) | What SAREnv gives, and why a foot search is a different problem |
| [Terrain and walk model](Terrain-and-walk-model.md) | Elevation, trails, cover, levels, the walking-time graph |
| [Lost-person prior](Lost-person-prior.md) | Koester's tables, ring mass, raking, the agent model |
| [Search problem and metrics](Search-problem.md) | Hubs, plans, sightings, POS, the fitness |
| [Planners](Planners.md) | The seven planners, when to use each, how to add one |
| [Field operations](Field-operations.md) | How to use the planners before and during a search |
| [Results](Results.md) | The benchmark on SAREnv's Alpine scenarios |
| [Trentino-Alto Adige](Trentino-Alto-Adige.md) | Notes for the target area |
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
