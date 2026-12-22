# sar-foot: bio-inspired planners for foot search teams

sar-foot plans the routes of foot search teams in wilderness search and rescue (SAR). It uses the lost-person prior of
[SAREnv](../SAREnv) (Grøntved et al. 2025) and Koester's *Lost Person Behavior* (2008). It adds the terrain that a
walker feels, and it compares six planners (and NSGA-II and GP prototypes) on one shared simulator and against an upper bound. The target area is Trentino-Alto Adige.

**The full documentation is in the [wiki](../wiki/Home.md).**

## Quick start

Install from the repo root: `pip install -r requirements.txt` ([setup](../README.md#setup)). Then, from `sar-foot/`:

```bash
python -m sarfoot.run                     # offline synthetic scenario
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4   # Alto Adige
python -m sarfoot.run --point 11.150,46.065 --victim gatherer --nodes tasks   # any point, no dataset
python -m sarfoot.poa --point 11.150,46.065 --cell 10                                              # Koester prior, no dataset
python -m sarfoot.poa --cell 10                                                                    # prior vs. SAREnv, Chegul dataset
python -m sarfoot.agents --point 11.150,46.065 --victim hiker                                      # lost-person agents
python -m tests.test_sarfoot              # the self-check (or pytest)
```

`sarfoot.run` prints one row per planner. It writes `out/compare.png` and `out/routes.geojson` (WGS84 lines with
`algo`, `team` and `minutes`, for a map). All options: [Getting started](../wiki/Getting-started.md).

## In short

- A foot team is slow, and cliffs and water stop it. Thus the budget never covers the area, and the search is a
  **team orienteering problem**: collect the most probability in the time, early finds count more.
  [Foot search vs. UAV search](../wiki/Foot-search-vs-UAV.md)
- The terrain is a directed walking-time graph: Tobler × trail grade or cover, slope limits, bridges and tunnels. The
  model is in the engine (`mapengine.walk`), shared with the map. [Terrain and walk model](../wiki/Terrain-and-walk-model.md)
- The prior is Koester's distance rings on the **walking-time** isochrones, times Jacobs' find density per category
  and relief, per subject category (`--victim`). [Lost-person prior](../wiki/Lost-person-prior.md)
- A team is one searcher. It sees a cell within the sight range of the cover at both ends, and finds a person there
  with the POD of the cover (Koester's detection experiments). It searches at 2 km/h off the trails, walks at
  Tobler's speed on them (hasty), and is back at its base in the budget. [Search problem](../wiki/Search-problem.md)
- **Plan with a metaheuristic (CC or the memetic GA), and plan again at each shift.**
  [Planners](../wiki/Planners.md), [Results](../wiki/Results.md)

On SAREnv's Alpine scenarios, the metaheuristics beat greedy by 9–19 % on the discounted score. No plan reaches more
than 56 % of the upper bound (`Problem.bound()`), and local search does not close the gap.

## More

| Topic | Page |
|---|---|
| Install, data, every command and option | [Getting started](../wiki/Getting-started.md) |
| Code layout, tests, conventions, how to add a planner | [Development](../wiki/Development.md), [Planners](../wiki/Planners.md) |
| What the model does not do yet | [Limits and next steps](../wiki/Limits-and-next-steps.md) |
| The papers in `docs/` and what we use from them | [docs/README.md](docs/README.md) |
