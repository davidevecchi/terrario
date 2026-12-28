# Search problem and metrics

![The zones, lines and points around Povo, coloured by priority, with a table of the first tasks](img/tasks.png)

*The search tasks around Povo (sheet 6 of the [map book](Commands.md#scriptsmapspy-the-map-book)). Dark red: search here first.*

Code: `sarfoot/problem.py`. One simulator scores every planner. So the comparison is fair.

## Why a foot search is different

| | UAV (SAREnv) | Foot team (sar-foot) |
|---|---|---|
| Speed | constant, ~10 m/s | Tobler's hiking function × a factor for the trail grade or the cover; a team takes at most 0.68 × Tobler on a trail (a hasty search) and 0.40 × off it (2 km/h on flat ground, Koester's search rate) |
| Obstacles | none | cliffs and slopes above 40° (a climber: neither), water |
| Time | the path length | walking time; trails are fast |
| Seen area | a camera disk (altitude, FOV) | one searcher: a sight range of 30 m in a wood to 82 m or more in the open, POD 0.55–0.8 per pass (Koester's detection experiments) |

So the budget is always too small. Four teams that search 4 hours at 2 km/h see a band 60 m wide in a wood and
164 m wide in the open: about 2–5 km². The "medium" mountainous area is 30 km².

The search is then a **team orienteering problem** (TOP):

- each team collects prizes (probability) along a route;
- the time is limited;
- a place that one team already searched is worth less to the others.

SAREnv plans for drones ([summary](../sar-foot/docs/README.md)). It also discounts late finds. We can do it too (`--late 0.05`), but by default an early and a late find count the same: [why](Results.md#final-experiments).

Coverage patterns (spiral, lawnmower) do not apply, because they spend the time evenly over the area.

## The problem

1. **Nodes**: the search tasks by default (refer to [Search tasks](#search-tasks-nodestasks)). With `nodes="hubs"` (the
   benchmark), the **hubs**: the local maxima of the detectable prior (prior × POD) summed over 150 m. A team must be able to walk to
   a hub and back to its base in the budget. The best 300 are kept (the points come on top). They are the "segments" of a SAR plan.
2. **Fastest paths**: Dijkstra from every hub on the walking-time graph (`scipy.sparse.csgraph`), only through the
   nodes in the reach, and only as far as the time left when a team can first leave the hub. A longer leg is over the budget.
3. **A plan**: one hub sequence per team. `expand()` walks the feasible hubs on the fastest paths, then walks back to
   the base. `feasible()` drops a node that the team cannot reach, or cannot come back from, in the budget (with the checks on the way, refer to 5),
   and a task that another team (or the same one) already has: a task has one owner.
   Each team has a **level** (`Problem.at_level`): free, or only on the trails. A team at the second level does only trail walks and
   places on a trail, and it takes the fastest walk on the trails between them. The default is free.
4. **Speeds**: one walk model for the lost person, the teams and the map overlays. A team has a pace: 0.68 × Tobler's speed on a trail (a hasty
   search) and 0.40 × off it (refer to [The speed of a team](#the-speed-of-a-team)). If the ground is slower than the pace (a hard trail, scrub), the
   factor of the ground counts instead ([Terrain and walk model](Terrain-and-walk-model.md)).
5. **Sightings**: a team acts as one searcher. From cell s it sees cell c when the distance is at most
   min(R_s, R_c). So the vegetation at either end blocks the view. It finds a person in c with POD_c per pass:
   the POD of c's cover, and at least 0.83 on a trail or road.
   When R < cell / 2, the POD is multiplied by 2R / cell, the share of the cell's width that the team sees.
   **Checks**: a team that does a point task stays 5 minutes on the cell of the place (a hut, a malga, a well, a cave, a lookout:
   `terrain.points`) and looks inside. This is one more sighting of that cell with POD 1 (TAS marks a checked point as searched). A
   person inside a hut, shelter, well or cave is found only by a check: a team that walks past finds nobody on that cell. At a lookout the sight model counts too. The 5 minutes (`CHECK_S`) are our assumption: we found no source. `bound()` uses POD 1 on these cells too.
   **A team checks every place that is less than 30 m from its track** (`PASS_M`), at any point of its route, also in a sweep or on the way home. It leaves the track, checks
   and comes back, and the budget includes this time. Each place is checked once, by the first team in the plan that passes. A team that must stay on the trails
   leaves them only for this. The rule is our decision. It lowers the find by 4–9 % (`cc`, 4 teams, 4 h, one seed, 100–150 evaluations, SAREnv's heatmap as the prior):
   4.9 → 4.6 % on Povo (`small`) and 4.9 → 4.7 % on dataset 21 (`medium`), free teams, for 11–16 checks. To repeat it: set `sarfoot.problem.PASS_M = 0` for the run without the rule.
   Each route counts the first sighting of a cell once. Sightings by other teams multiply the misses: the gain of a
   sighting is p · POD · Π(1 − POD of the earlier sightings of the cell) (Bayesian search, Stone 1975).

```python
Problem(terrain, teams=4, hours=4.0, hubs=300, starts=None, base=None, profile="hiker",
        sight=None, plan=True, nodes="tasks", late=1.0)
```

- `starts`: one (row, col) per team. Default: the trail or road cell (of a grade that the profile can walk) with the least walk from the IPP, for all (a team comes by road or trail). If a team cannot walk
  from any to the IPP and back in the shift, the IPP.
- `late`: the worth of a find at the end of the budget, relative to a find now. Default: 1 (refer to [Metrics](#metrics)).
- `base`: one (row, col) per team, where the team must be at the end of the budget. Default: its start. At a shift
  change, `starts` are the teams' positions and `base` is the base.
- `profile`: the rescuers' walk profile.
- `sight`: rows that replace rows of `SIGHT`, for example `{"wood": (30, 0.55)}` for a low-visibility subject. `"way"` is the POD floor on the trails.
- `plan=False`: stop before the hub trees (GBs on a 10 m grid). The maps, the hubs and `bound()` stay.
- `nodes="tasks"` (default): plan over search tasks (next section). `nodes="hubs"`: plan over hubs, the benchmark. `hubs` caps their number, by value. Every
  point task in the reach stays, on top of this number.

## The speed of a team

Hashimoto et al. (2026) measured search teams with GPS: 61 tracks of 13 incidents in Virginia. Their fit is v = a · e^(−b·|slope|). Tobler's formula
has the same form, and nearly the same slope term. So a search team is a slower Tobler walker:

| | Flat speed a | Slope term b | Share of Tobler |
|---|---|---|---|
| Tobler | 6 km/h (1.67 m/s) | 3.5 | 1 |
| Hasty search, along a trail or road | 4.1 km/h (1.11 m/s up, 1.17 m/s down) | 2.9–3.2 | **0.68** |
| Sweep of an area | 3.4 km/h (0.93 m/s up, 0.97 m/s down) | 3.5–3.6 | 0.57 |

- **On a trail** a team walks at 0.68 × Tobler (`HASTY`). On a hard trail (grade 3 and up) the ground is slower than that, and its factor counts instead.
- **Off the trails** a team searches at 0.40 × Tobler (`SEARCH`): 2 km/h on flat ground (Koester's worked example), and slower on a slope. The
  slope term is Tobler's, because the fit gives nearly the same one for both tactics. The sweep's 0.57 is faster: we do not use it.
- **The pauses are not in the fit.** The median speeds with the pauses and the slopes are 1.9 km/h (hasty) and 1.4 km/h (sweep). So our times are still optimistic.

## Search tasks (`nodes="tasks"`)

In Italy, a search is not a free route. The coordination centre cuts the area into numbered tasks and gives one
task to each team for each 2–5 h cycle (the national CNSAS 2010 guidelines and VVF TAS procedure 2021). TAS has three kinds: zones
(Z), paths (L) and points (P). `Problem._tasks` makes all three from the prior and the map:

1. **Terrain pieces**: a watershed of the terrain's curvature (the absolute Laplacian of the DEM, at a 50 m scale) from
   the smoothest cell of each block of about 32 ha (Koester p. 311: a searchable segment has 32–65 ha and takes 2–6 h).
   The curvature is high on ridges and in gullies, so the edges settle there. CNSAS Annex C cuts zones along ridges,
   gullies, streams and trails. On an even slope no such line exists, and the edge there is only a limit of size.
   The edges of the **land cover** (wood, scrub, open ground: the classes of the sight range R, smoothed at 50 m to remove small
   patches) are the highest ridges of this map, so a cut settles on them first. They are preferred borders, not fixed
   ones: a merge can cross them. CNSAS does not name the cover edge, but its list is open ("ecc.") and asks for borders that a team can identify.
2. **The trails, streams and power lines cut each piece again** (`terrain.cuts`: OSM `waterway` stream, river,
   canal, ditch, drain and `power=line`, not in a tunnel or culvert). Each piece off these lines is a zone (Z).
3. **Z**: a sweep in lanes 2R apart (R: the zone's median), along the grid direction (rows, columns or one of the two
   diagonals) nearest to the zone's mean contour (our choice, not a CNSAS rule), with every other lane
   backwards. The team enters at the first lane cell and leaves at the last. It walks the steps of the walk graph, so up is slower
   than down, and it takes the fastest walk from each lane to the next (`Problem._route`). It also sees the ground on these walks. The
   other direction is the same walk with its own times. The zones follow the CNSAS
   rules (2010, p. 17 and Annex C):
   - **One cycle** (2–5 h): a zone takes at most 2 h, the low end. A longer one is cut at the ridge, gully or slope change
     between its two ends, in its first direction (a watershed of the curvature from the smoothest cell near each end). Short neighbours merge
     up to 2 h: the shortest zone first, with a neighbour of the same cover if possible, then the longest shared border.
   - **Borders that a team can see** (roads, trails, gullies, ridges, streams, power lines, elevations, slope changes): a merge
     never crosses a trail, stream or power line. So a small zone between trails stays small.
   - **Each point reachable from each other**: a zone is one connected piece. It contains no impassable ground, as the engine's
     Impassable overlay shows it (`walk.impassable`: water, cliffs and, off the trails, slopes above 40° for a hiker).

   After the merges, a zone with every cell within R of a walked line is no zone: its cells go to the nearest L tasks, which see it
   and have its value. A thin strip beside a line can join a zone first. A pocket between impassable ground that the watershed cannot reach is a
   piece of its own. So each free cell in the reach is in exactly one Z or L task, before the best 300 are kept.
   This is an **area search** by one small team, with a POD below 1 (CNSAS: "ricerca veloce di area"). Koester's
   segment gives 5–32 ha per hour; the zones of dataset 21 longer than 30 min get 10–21 (10–90 %, median 17; median of all zones 14 ha, because
   the trails cut the segments again). It is not CNSAS's sweep line ("battuta"):
   10–12 people in line, 5–7 ha in 3–5 h, and it must find the person. The planner does not model that one.
4. **L**: a walk along a trail (`"L"`), or along a stream or power line (`"L:line"`), from one end to the other: CNSAS's
   path search (3–4 people on a set route). The centre lines (`skimage` `skeletonize`) are cut at their junctions. Each piece
   gives its longest path, and the rest of the piece (a branch, half of a loop) gives walks of its own. A
   stub that a team sees whole from the other walks (each cell within R) is no task, as for Z; its value goes to the nearest walk.
   A walk **shorter than 10 minutes** (`small_s`: our choice, no source) goes on into the next one: the straightest walk of its kind that starts at one of its ends, if
   both together take at most 2 h. The walks that meet at a junction share its middle cell. A walk uses only the cells of its trail or line, each next to the one before and joined by a step of the walk graph;
   where there is no step, it is cut. A stream goes on over the trail cells of a crossing (3 at most). A short side path in the middle of another trail has no end to join, and stays. A walk longer than 2 h
   is cut, as a sweep. Each step has the time of the walk graph, so up is slower than down.
5. **P**: each OSM place to check (`terrain.points`, below) in the reach, moved to the nearest passable cell within
   2 cells. Places of one kind within 30 m of each other are one task: the team walks from each to the next, 5 minutes for each. CNSAS checks each one, so every point stays in the plan's candidates. The team checks
   it with POD 1 (refer to Checks above).
6. **Value** (the prize of η): for Z, what its sweep finds inside it (prior × POD of the cells that it sees; a cell outside the zone is
   for another task); for L, the detectable prior within R of the piece; for P,
   what its own walk and checks find (each cell once).

The OSM tags of the points (`sarfoot/terrain.py`, `POINTS`):

| Kind | Tags | Source |
|---|---|---|
| `hut` | `tourism` alpine_hut, wilderness_hut or chalet; `place` farm or isolated_dwelling; `amenity=shelter` (not a bus stop); `building` hut, cabin, bungalow or farm; a building, a `place` or a restaurant with a name that starts with Malga, Malghe, Casera, Baita, Bivacco, Rifugio, Capanna, Ricovero, Cason, Maso, Tabià or Cortijo, or ends with Alm, Hütte or Schwaige | CNSAS: "malga, casera, ricovero" |
| `shelter` | `building` ruins, barn, shed, stable, cowshed, livestock, farm_auxiliary, outbuilding, boathouse, bunker, chapel or church; a building with `ruins`, `abandoned` or `disused`; `historic` ruins, castle, fort or church; `military=bunker`; `man_made` watermill or windmill; `amenity` place_of_worship or hunting_stand; `leisure=bird_hide` | CNSAS: "ricovero, etc." (our list: where a person can take cover) |
| `well` | `man_made=water_well` | TAS: "pozzi" |
| `cave` | `natural` cave_entrance or sinkhole; `man_made` adit or mineshaft; `historic` mine, mine_shaft or mine_adit | CNSAS: underground zones |
| `lookout` | `tourism` viewpoint, attraction or picnic_site; `natural=peak`; `waterway=waterfall`; `historic=archaeological_site`; an observation tower | Koester's hasty search: attractions |

**The budget**: a task stays only if one team can walk to it, do it and come back in the budget, in one direction at
least. The cap (`hubs`) comes after this test. There is no partial task: with a short budget (the last hour of a shift), a long
stretch or zone is left out, also if a team could do a part of it.

The `tourism`, `amenity`, `place`, `historic`, `military` and `leisure` keys come from two more OSM fetches (the walk layers do not fetch them). If
one fails, the plan has no points from its keys and a warning is logged. Dataset 21 (Val Gardena) has 142 point tasks, beside its best 300 zones and
walks (80 zones, 220 trails, streams and power lines; 20 m cells).

**Not in the list**: a plain `building=yes`. Val Gardena has 668 of them, and most are houses in a village. A check of the isolated ones (no building within 100 m: 156 more points) did not raise the find: 0.399, against 0.403 without them (`climb` with the fill, 600 evaluations, two seeds; before the present walk model). The CNSAS guidelines name only "malga, casera, ricovero, etc.", not all
buildings. 
**Two directions**: a task with a service walk (Z, L) is two nodes, one per end (`Problem.task`,
`Problem.twin`). The planner picks the end where the team starts.

Each node has an entry, an exit and a service walk between them. `T[i, j]` is the walk from the exit of i to the
entry of j, plus the service of j. The fitness counts the real sightings of the walk
and of the sweeps.

Not yet: the sweep has no turns and no overlap, so its time is a lower bound.

## Sight range and POD

`SIGHT` in `problem.py` gives R (m) and the POD per pass for each cover class. The values are for one searcher in
daylight and a lying or sitting adult in dark clothes: the medium-visibility "blue" adult manikin of the detection
experiments.

- R is the average maximum detection range (AMDR): the mean, over 8 directions, of the distance at which a searcher
  first sees the object and loses it again.
- The effective sweep width is W = Cf × AMDR. Koester et al. (2014, as quoted by McClanahan 2021) give Cf = 1.8 for
  high-visibility objects, 1.6 for medium and 1.1 for low. Inside R the POD is W / 2R. So POD = 0.8 for a
  medium-visibility adult.
- The data favour lateral range curves with thin tails and a convex shape. In simulation the curve is close to a
  definite range among thin trees, and close to a triangle among thick trees (Twardy et al. 2012). A flat POD inside
  R is the simplest curve with a thin tail, and it keeps W.

| Cover | R (m) | POD | Source (AMDR of the blue adult manikin, Koester et al. 2004, Tables 11-1 to 11-3) |
|---|---|---|---|
| `wood` | 30 | 0.8 | Forest in spring and summer: 25, 27, 32 and 34 m at four sites (median 30) |
| `open_wood` | 82 | 0.8 | Broadleaf forest without leaves (Shenandoah, winter): 82 m |
| `scrub` | 29 | 0.55 | The densest site (Gifford Pinchot: tall ground cover, dense trees): 29 m, W / AMDR = 1.1 |
| `built` | 29 | 0.55 | No measurement. Buildings block the view: as `scrub`, the densest measured site, not as open ground |
| `meadow`, `scree`, `rock`, `wetland`, `water` | 82 | 0.8 | No measurement in open ground: the largest measured AMDR, a lower bound |
| `default` (no cover data) | 82 | 0.8 | As `open_wood` (the walk model gives both the same factor) |
| a trail or road cell (`terrain.trail > 0`, any walkable way) | the cover's | at least 0.83 (`SIGHT["way"]`) | Koester (2020): clues **on** the trail in daylight, found 100 % (high visibility) and 83 % (low). An adult is larger than a clue. |

Trails and roads keep the R of their cover. The view along a trail is longer, but only along its axis: a disk, the
same in all directions, would also see a switchback behind the wood. This needs the ray model (refer to
[Limits](Limits-and-next-steps.md)).

Corrections that you can apply with `sight=`:

| Condition | Factor on W | Source |
|---|---|---|
| Low-visibility subject (camouflage, partly covered) | Cf 1.1 in place of 1.6: POD 0.55 | Koester et al. (2014) |

Scale R or the POD to get the factor on W = 2R · POD. Refer to [Limits](Limits-and-next-steps.md) for what the table
does not cover.

## Metrics

SAREnv's Eqs. 4–8, in walking time instead of drone distance:

| Metric | Definition |
|---|---|
| `pos` | The probability of success: the sum of the gains of all sightings. With POD = 1, this is SAREnv's L. |
| `disc` | The same, each gain × λ^t (t in hours, λ = late^(1/hours)). This is the **fitness** of all planners. With `late` = 1 (the default) it is `pos`; `late` = 0.05 is SAREnv's discount. |
| `found` | The expected share of sampled lost persons found: 90 % from the prior, 10 % uniform (SAREnv's `percent_random_samples`, a test against a wrong model). |
| `t_find` | The mean time to the first sighting of the persons seen. |
| `km` | The distance that all teams walk. |

## The upper bound

`Problem.bound()` gives the best `pos` and `disc` that any plan could get: search theory's optimal allocation (Koopman;
Stone 1975). `sarfoot.run` prints it and gives each planner's `disc` as a share of it.

1. It drops the path: no transit, no overlap of one route with itself, no return to base.
2. One pass over cell c costs t_c = 1 / (κ(R_c) · v_c) seconds:
   - κ(R) is the largest number of new cells that one metre of a step reveals, counted on the grid for each of the 16
     steps;
   - v_c is the fastest step into any cell within R_c of c and in the reach (`Problem.speed_in`).
3. Pass k of cell c gains p_c · POD_c · (1 − POD_c)^k, for k < teams (a route sees a cell once).
4. The passes are sorted by gain per second. They fill teams × budget seconds, the teams in parallel. The cells near a
   start are free: the teams see them at time 0.
5. `disc` discounts each pass at the time when it starts. The gain that any plan collects by time t is at most the
   gain of the best passes that fit in teams × t seconds. So the sorted order also bounds `disc`.

The bound is exact where R is the same everywhere (the synthetic scenario: the test checks it). At an edge between
covers a team can see a wider disk at once (out of a wood into a meadow). The bound does not count this effect.

`bound()["passes"]` is the bound's effort per cell: the bottom right panel of `poa.pdf`.

## The posterior

`Problem.posterior(routes)`: each cell keeps p · Π(1 − p of each sighting). `Problem.searched(routes)` gives the terrain
for the next shift: the posterior with sum 1, and the higher ROW (`Terrain.row`). Use it to plan the next shift (refer to
[Field operations](Field-operations.md)).

## Memory

The hub trees use hubs × nodes in the reach × 8 bytes. A task counts twice, once per direction. On a large grid, 4 processes
make them, in shared memory (`scipy`'s Dijkstra holds the GIL, so threads do not help). Chegul ("medium" at 10 m, 300
tasks): 1.2 GB, 13 s.

Next: [Planners](Planners.md).
