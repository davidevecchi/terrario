# Search problem and metrics

Code: `sarfoot/problem.py`. One simulator scores every planner. Thus the comparison is fair.

## The problem

1. **Hubs**: the local maxima of the detectable prior (prior × POD) summed over 150 m. A team must be able to walk to
   a hub and back to its base in the budget. The best 300 hubs are kept. They are the "segments" of a SAR plan.
2. **Fastest paths**: Dijkstra from every hub on the walking-time graph (`scipy.sparse.csgraph`).
3. **A plan**: one hub sequence per team. `expand()` walks the feasible hubs on the fastest paths, then walks back to
   the base. `feasible()` drops a hub that the team cannot reach, or cannot come back from, in the budget.
4. **Speeds**: off the trails a team searches at `search_kmh` at most (2 km/h, Koester's worked example). On a trail
   it walks at Tobler's speed: a hasty search. Rough or steep ground is slower than the cap in both cases (Tobler ×
   cover factor, refer to [Terrain and walk model](Terrain-and-walk-model.md)).
5. **Sightings**: a team acts as one searcher. From cell s it sees cell c when the distance is at most
   min(R_s, R_c). Thus the vegetation at either end blocks the view. It finds a person in c with POD_c per pass:
   the POD of c's cover, and at least 0.83 on a trail or road.
   When R < cell / 2, the POD is multiplied by 2R / cell, the share of the cell's width that the team sees.
   **Checks**: a team on the cell of a place to check (a hut, a malga, a well, a cave, a lookout: `terrain.points`)
   also looks inside. This is one more sighting of that cell with POD 1 (TAS marks a checked point as searched). A
   team that only passes near it sees it with the sight model. `bound()` uses POD 1 on these cells too.
   Each route counts the first sighting of a cell once. Sightings by other teams multiply the misses: the gain of a
   sighting is p · POD · Π(1 − POD of the earlier sightings of the cell) (Bayesian search, Stone 1975).

```python
Problem(terrain, teams=4, hours=4.0, hubs=300, hub_m=150.0, starts=None, base=None, victims=None,
        profile="hiker", search_kmh=2.0, sight=None, plan=True, prize_legs=False, disk_prize=False,
        nodes="hubs")
```

- `starts`: one (row, col) per team. Default: the IPP for all.
- `base`: one (row, col) per team, where the team must be at the end of the budget. Default: its start. At a shift
  change, `starts` are the teams' positions and `base` is the base.
- `victims`: flat cell indices, for the "found" metric.
- `profile`: the rescuers' walk profile.
- `search_kmh`: the speed cap off the trails. `None`: no cap.
- `sight`: rows that replace rows of `SIGHT`, for example `{"wood": (30, 0.55)}` for a low-visibility subject, or
  `{"way": 0.43}` for the POD floor on the trails at night.
- `plan=False`: stop before the hub trees (GBs on a 10 m grid). The maps, the hubs and `bound()` stay.
- `prize_legs=True`: a leg takes the path of least time / (1 + rate / price), not of least time. The rate is the gain
  per second of walking into a cell (the bound's gain per second, averaged over the sight disk). The price is the
  bound's gain per second of its last pass: the shadow price of search time. Thus the leg bends through rich ground
  only where that pays, and the scale has no free parameter. The walking time along each tree comes from pointer
  doubling (`_tree_time`).
- `disk_prize=True`: a hub's prize is the detectable prior within its sight range R, not within the `hub_m` square.
  `hub_m` still sets the spacing of the hubs.
- Both are off by default: no gain on dataset 21 (refer to [Results](Results.md#legs-and-hub-prize)).
- `nodes="tasks"`: plan over search tasks, not over hubs (next section). `hubs` caps their number, by value. Every
  point task in the reach stays.

## Search tasks (`nodes="tasks"`)

In Italy, a search is not a free route. The coordination centre cuts the area into numbered tasks and gives one
task to each team for each 2–5 h cycle (the national CNSAS 2010 guidelines and VVF TAS procedure 2021). TAS has three kinds: zones
(Z), paths (L) and points (P). `Problem._tasks` makes all three from the prior and the map:

1. **Catchments**: a watershed of the DEM from the lowest cell of each block of about 32 ha (Koester p. 311:
   a searchable segment has 32–65 ha and takes 2–6 h). Thus the edges follow ridges. CNSAS Annex C cuts zones along ridges, gullies, streams and trails.
2. **The trails, streams and power lines cut each catchment again** (`terrain.cuts`: OSM `waterway` stream, river,
   canal, ditch, drain and `power=line`, not in a tunnel or culvert). Each piece off these lines is a zone (Z). Each
   trail piece, and each stream or power-line piece, is a path stretch (L).
3. **Z**: a sweep in lanes 2R apart (R: the zone's median), at the fastest walk into each cell, with every other lane
   backwards. The team enters at the first lane cell and leaves at the last. A sweep longer than 2 h is cut into
   consecutive zones, so that they fit in a shift. A zone with every cell within R of a
   walked line is left out, because the L tasks see it.
   This is an **area search** by one small team, with a POD below 1 (CNSAS: "ricerca veloce di area"). Koester's
   segment gives 5–32 ha per hour; the zones of dataset 21 get 9–24 (10–90 %, median 16; median zone 5 ha, because
   the trails cut the segments again). It is not CNSAS's sweep line ("battuta"):
   10–12 people in line, 5–7 ha in 3–5 h, and it must find the person. The planner does not model that one.
4. **L** on a trail (`"L"`): one node on the piece, with no service. A chain of L nodes walks the trail: CNSAS's
   path search (3–4 people on a set route). **L** on a stream or power line (`"L:line"`): the fastest path does not
   follow such a line, thus the task is a walk along it. The team enters at one end and walks the piece's longest
   path to the other end, at the fastest walk into each cell. One direction only.
5. **P**: each OSM place to check (`terrain.points`, below) in the reach, moved to the nearest passable cell within
   2 cells, with no service. CNSAS checks each one, so every point stays in the plan's candidates. The team checks
   it with POD 1 (refer to Checks above).
6. **Value** (the prize of η): for Z, its detectable prior; for L, the detectable prior within R of the piece; for P,
   the detectable prior within R of the point, plus the prior on its cell.

The OSM tags of the points (`sarfoot/terrain.py`, `POINTS`):

| Kind | Tags | Source |
|---|---|---|
| `hut` | `tourism` alpine_hut or wilderness_hut; `amenity=shelter` (not a bus stop); `building` hut or cabin; a name that starts with Malga, Casera, Baita, Bivacco, Rifugio, Capanna, Ricovero or Cason, or ends with Alm or Hütte (only where no `highway`, `waterway`, `landuse`, `natural`, `power`, `railway` or `boundary` key says what it is) | CNSAS: "malga, casera, ricovero" |
| `well` | `man_made=water_well` | TAS: "pozzi" |
| `cave` | `natural=cave_entrance`; `man_made` adit or mineshaft | CNSAS: underground zones |
| `lookout` | `tourism=viewpoint`; `natural=peak` | Koester's hasty search: attractions |

The `tourism`, `amenity` and `place` keys come from a second OSM fetch (the walk layers do not fetch them). If it
fails, the plan has no point tasks and a warning is logged. Dataset 21 (Val Gardena) has 84 points: 68 huts,
15 lookouts and 1 well. There, the 300 best tasks are 100 trail stretches and walked lines, 84 points and 116 zones.

Each node has an entry, an exit and a service walk between them. `T[i, j]` is the walk from the exit of i to the
entry of j, plus the service of j. The planners do not change, and the fitness counts the real sightings of the walk
and of the sweeps.

Not yet: a time for a check (no source gives one). Any route over the cell of a point checks it, also a route that
only passes there on a trail: this is optimistic. A walked line has one direction, and a branch of a line is seen but not walked. The sweep has no turns and
no overlap, so its time is a lower bound.

## Sight range and POD

`SIGHT` in `problem.py` gives R (m) and the POD per pass for each cover class. The values are for one searcher in
daylight and a lying or sitting adult in dark clothes: the medium-visibility "blue" adult manikin of the detection
experiments.

- R is the average maximum detection range (AMDR): the mean, over 8 directions, of the distance at which a searcher
  first sees the object and loses it again.
- The effective sweep width is W = Cf × AMDR. Koester et al. (2014, as quoted by McClanahan 2021) give Cf = 1.8 for
  high-visibility objects, 1.6 for medium and 1.1 for low. Inside R the POD is W / 2R. Thus POD = 0.8 for a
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
| Night, flashlight > 200 lux | 0.34 | Koester (2020) |
| Night, flashlight < 200 lux | 0.34 × 0.5 | Koester (2020) |
| Night, on a trail or road | `"way": 0.43` (his low-visibility clue on the trail at night) | Koester (2020) |
| Low-visibility subject (camouflage, partly covered) | Cf 1.1 in place of 1.6: POD 0.55 | Koester et al. (2014) |

Scale R or the POD to get the factor on W = 2R · POD. Refer to [Limits](Limits-and-next-steps.md) for what the table
does not cover.

## Metrics

SAREnv's Eqs. 4–8, in walking time instead of drone distance:

| Metric | Definition |
|---|---|
| `pos` | The probability of success: the sum of the gains of all sightings. With POD = 1, this is SAREnv's L. |
| `disc` | The same, each gain × λ^t (t in hours, λ = 0.05^(1/hours)). This is the **fitness** of all planners. |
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
   gain of the best passes that fit in teams × t seconds. Thus the sorted order also bounds `disc`.

The bound is exact where R is the same everywhere (the synthetic scenario: the test checks it). At an edge between
covers a team can see a wider disk at once (out of a wood into a meadow). The bound does not count this effect.

`bound()["passes"]` is the bound's effort per cell: the bottom right panel of `poa.png`.

## The posterior

`Problem.posterior(routes)`: each cell keeps p · Π(1 − p of each sighting). `Problem.searched(routes)` gives the terrain
for the next shift: the posterior with sum 1, and the higher ROW (`Terrain.row`). Use it to plan the next shift (refer to
[Field operations](Field-operations.md)).

## Memory

The hub trees use hubs × nodes × 8 bytes:

- 300 hubs on the "large" 30 m grid: ~360 MB.
- "medium" at 10 m: ~2.8 GB peak, 110 s for a run with 300 evaluations.

Next: [Planners](Planners.md).
