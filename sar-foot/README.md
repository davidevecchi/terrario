# sar-foot: routes for foot search teams

A hiker is lost in the mountains. You have four teams on foot and four hours: who searches where, and in which order? sar-foot makes the plan.

![The search tasks, and two plans for four teams, in Val Gardena](../wiki/img/plan.png)

**Start with the [wiki](../wiki/Home.md)**: how it works, a [glossary](../wiki/Glossary.md), and a short [start](../wiki/Getting-started.md).

## Quick start

Install from the repo root: `pip install -r requirements.txt` ([setup](../README.md#setup)). Then, from `sar-foot/`:

```bash
python -m sarfoot.run                     # offline synthetic scenario
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --size medium --teams 4 --hours 4   # Alto Adige
python -m sarfoot.run --point 11.150,46.065 --victim gatherer   # any point, no dataset
python -m sarfoot.poa --point 11.150,46.065                                                        # Koester prior, no dataset
python -m sarfoot.poa                                                                              # prior vs. SAREnv, Chegul dataset
python -m sarfoot.agents --point 11.150,46.065 --victim hiker                                      # lost-person agents
python -m sarfoot.clues --point 11.150,46.065 --clue message,11.158,46.071,h=2                     # the map after clues
python -m tests.test_sarfoot              # the self-check (or pytest)
```

`sarfoot.run` prints one row per planner. It writes `out/compare.pdf` and `out/routes.geojson` (WGS84 lines with
`algo`, `team` and `minutes`, for a map). All options: [Commands](../wiki/Commands.md).

## In short

- A foot team is slow, and cliffs and water stop it. So the budget never covers the area, and the search is a
  **team orienteering problem**: collect the most probability in the time.
  [Foot search vs. UAV search](../wiki/Foot-search-vs-UAV.md)
- The terrain is a directed walking-time graph: Tobler × trail grade or cover, slope limits, bridges and tunnels. The
  model is in the engine (`mapengine.walk`), shared with the map. [Terrain and walk model](../wiki/Terrain-and-walk-model.md)
- The prior is Koester's distance rings on the **walking-time** isochrones, times Jacobs' find density per category
  and relief, per subject category (`--victim`). [Lost-person prior](../wiki/Lost-person-prior.md)
- A team is one searcher. It sees a cell within the sight range of the cover at both ends, and finds a person there
  with the POD of the cover (Koester's detection experiments). It searches at 2 km/h off the trails, walks at
  Tobler's speed on them (hasty), and is back at its base in the budget. [Search problem](../wiki/Search-problem.md)
- **We recommend `cc`: cooperative coevolution with a greedy fill.** Plan over search tasks (zones, lines, points), and plan again at each shift.
  [Planners](../wiki/Planners.md), [Results](../wiki/Results.md)

The course report: the text is in [report/report.tex](report/report.tex), and [Commands](../wiki/Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report) tells how to build it.

## More

| Topic | Page |
|---|---|
| Install and first plan | [Getting started](../wiki/Getting-started.md) |
| Every command and option | [Commands](../wiki/Commands.md) |
| The words | [Glossary](../wiki/Glossary.md) |
| Code layout, tests, conventions, how to add a planner | [Development](../wiki/Development.md), [Planners](../wiki/Planners.md) |
| What the model does not do yet | [Limits and next steps](../wiki/Limits-and-next-steps.md) |
| The papers in `docs/` and what we use from them | [docs/README.md](docs/README.md) |
