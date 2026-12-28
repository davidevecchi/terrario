# sar-foot wiki

A hiker is lost in the mountains. You have four teams on foot and four hours. **Where does each team go, and in which order?**

sar-foot answers this question. It takes the last known point of the person, and it gives each team a route.

![Left: the search area cut into zones, lines and points. Centre and right: two plans for four teams, with a time line for each team](img/plan.png)

*Val Gardena, four teams, four hours. (a) The ground, cut into tasks. (b) The plan of CC, our planner. (c) A safer plan that stays near the trails. The bars show what each team does and when.
Map data © OpenStreetMap contributors.*

## How it works, in one minute

```mermaid
flowchart LR
    A["Last known point<br/>and type of person"] --> B["<b>Prior</b><br/>where is the person?"]
    M["Map: trails, slope,<br/>cover, water"] --> B
    M --> C["<b>Walk model</b><br/>how fast is a team?"]
    B --> D["<b>Tasks</b><br/>zones, lines, points"]
    C --> D
    D --> E["<b>Planner</b> (CC)<br/>who goes where, in which order"]
    E --> F["One route<br/>per team"]
    F -. "nobody found:<br/>update and plan again" .-> B
```

1. **[Prior](Lost-person-prior.md)**: a map of the chance that the person is in each cell. It comes from statistics of real searches (Koester 2008).
2. **[Walk model](Terrain-and-walk-model.md)**: the walking time between neighbour cells: slope, trails, forest, cliffs, rivers, bridges.
3. **[Tasks](Search-problem.md)**: the area, cut into pieces that a coordinator can give to a team, as the Italian mountain rescue does.
4. **[Planner](Planners.md)**: an evolutionary algorithm that gives the tasks to the teams.

## Which planner?

**Use CC** (cooperative coevolution): one population per team, and a greedy rule that fills the time left. Why, and how it compares with the others: [Planners](Planners.md) and [Results](Results.md).

## Where to go next

| You want to… | Read |
|---|---|
| run it now | [Getting started](Getting-started.md) |
| understand a word (IPP, POD, ROW…) | [Glossary](Glossary.md) |
| understand the whole model | the five pages of "How it works", in the order of the sidebar: [start here](Foot-search-vs-UAV.md) |
| change the code or add a planner | [Development](Development.md), then [Planners](Planners.md#add-a-planner) |
| edit the course report | [Commands: the course report](Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report) |
| find an idea for the next experiment | [Limits and next steps](Limits-and-next-steps.md), [Italian SAR cases](Italian-SAR-cases.md#where-bio-inspired-methods-fit) |
| check that we did not try it already | [Results archive](Results-archive.md) |

All the other pages: [Commands](Commands.md), [Field operations](Field-operations.md), [Engine integration](Engine-integration.md), [Trentino-Alto Adige](Trentino-Alto-Adige.md), [References](References.md).

## Where the code is

| Path | Contents |
|---|---|
| `sar-foot/sarfoot/` | the `sarfoot` package: terrain, prior, tasks, planners, commands |
| `sar-foot/scripts/`, `sar-foot/report/` | the experiments and maps, and the course report |
| `engine/py/mapengine/` | the walk model and the land categories, shared with the web map |
| `SAREnv/` | our fork of [SAREnv](https://github.com/namurproject/SAREnv) (Grøntved et al. 2025), a benchmark for drone search: datasets and Koester's hiker tables |

> **A research prototype.** It plans for daylight and normal weather, and nobody has tested it in a real search. A plan is a proposal to the coordinator, not an order.
