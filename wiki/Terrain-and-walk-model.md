# Terrain and walk model

![The features of Val Gardena: meadows, woods, water, trails, streams, roads and buildings, with the huts, shelters and lookouts](img/features.png)

*What is on the ground? Koester's classes, with the places to check (sheet 1 of the [map book](Commands.md#scriptsmapspy-the-map-book)).*

![The same area from above: green meadows, dark woods on the steep slopes, a few roads](img/satellite.png)

*The same ground on the satellite image (sheet 2). Image: Esri, Vantor, Earthstar Geographics, IGN, and the GIS User Community.*

![The walking speed in Val Gardena: fast on the meadows and on the trails, slow in steep forest](img/walking-speed.png)

*How fast can a hiker walk into each cell? Val Gardena, sheet 4 of the [map book](Commands.md#scriptsmapspy-the-map-book).
The arrows show the easy directions: longer and darker is faster, red is the only easy way.*

The walk model is general, so it is in the engine: `engine/py/mapengine/walk.py` and `ways.py`. One function,
`mapengine.sar.ground()`, makes the walk layers for the engine's tiles and for sar-foot. `sarfoot/terrain.py` calls it on
the grid of a SAREnv dataset or of a point, and flips the rows.

## Layers (`sarfoot.terrain.Terrain`)

Row 0 is the south edge, as in SAREnv (heatmap row i is at miny + i × cell).

| Layer | Contents |
|---|---|
| `prob` | `from_sarenv`: SAREnv's heatmap with `--prior sarenv` (each bin is split evenly on the 10 m grid: the mass stays), else the Koester prior (`sarfoot.prior`). `from_point`: the Koester prior. |
| `elev` | The engine's base DEM (Mapterhorn, then Copernicus GLO-30; z14 for cells of 15 m or less, ~6.5 m at 46° N, else z13), averaged onto the grid. No local LiDAR. 0 where there is no DEM. |
| `trail` | The grade (1 easy .. 6 hard) of the OSM way on the cell, from `sac_scale`, `tracktype`, `surface`, `trail_visibility`, `smoothness`. The worst tag counts. Where ways cross, the easiest wins. |
| `cover` | A class per cell: meadow, wood, scrub, scree, rock, wetland, built, water. The first value wins: SAREnv features, then OSM `landuse`/`natural`, then ESA WorldCover (10 m). Multipolygon relations are not read. |
| `levels` | Bridges (+1) and tunnels, adits, mines (−1). Each cell is an extra graph node. |
| `passable` | False on SAREnv "water", where the DEM is missing, and on OSM cliffs (but not on a trail). On the planners' 20 m grid (`coarsen`), a cell with some water stays open if a passable trail or a short bridge is in it. On its water, only the steps along the trail are possible, and only where the trail is continuous on the 10 m grid (`apart`): two paths on the two banks of a river do not touch. |
| `category` | Koester's find-location category per cell (`mapengine.sar.categories`): refer to [Lost-person prior](Lost-person-prior.md). |
| `points` | OSM places to check: `[(flat cell, kind)]`, kind hut, shelter, well, cave or lookout. The P tasks: refer to [Search problem](Search-problem.md#search-tasks-nodestasks). |
| `cuts` | OSM streams and power lines: extra cut lines of the zones (CNSAS Annex C). |
| `rank` | The elevation rank of each cell in its 2 km circle (`mapengine.sar.terrain_ranks`), for the relief factor. |

OSM comes from a local Geofabrik extract if the region is downloaded, else from Overpass
(`python -m mapengine.osm download <region>` gets the extract).

### Levels

- A way joins the ground at its two end cells.
- Its height is a straight line between them. So a deck ignores the gorge and a tunnel ignores the mountain.
- A way shorter than 2 cells stays on the ground.
- Stacked levels are not modelled.

## The walking-time graph (`Terrain.graph(profile)`)

- Edges go to the 16 neighbours: the 8 neighbours and the knight moves. The direction error is ~3 %, not 8 %.
- A knight move needs its two side cells free, so it cannot jump a river one cell wide. A diagonal needs one of
  its two side cells free, so it cannot slip between two blocked cells that touch at a corner.
- The graph is directed: up differs from down.
- Speed on an edge: **v = Tobler(s) × min(ground factor, pace) × profile scale**. Tobler: 6·e^(−3.5·|s + 0.05|) km/h.
- On a trail (grade within the profile's limit): the factor is 1.0 … 0.2 by grade.
- Off the trails: the cover factor (meadow 0.85 … scrub 0.3; water: no edge).
- Off the trails, there is no edge above the slope limit (hiker 40°), and no edge on an OSM cliff. The climber
  has no slope limit and crosses cliffs.
- This limit is on the slope **along the step**: a walker can cross a steep side at a level height. That is for the lost person and
  the map overlays. A **team** is stricter (`Problem`): off the trails it never steps on ground steeper than the limit, in any direction. So
  the routes agree with the Impassable overlay.
- A trail has no slope limit. On a 10–30 m DEM, a switchback climbs the fall line (Povo: 0.2–0.3 % of the trail
  edges), and Tobler already makes it slow.
- The factors are start values from the literature, not calibrated: `engine/py/mapengine/data/walk_tables.json`.

![Left: the walking speed against the slope, the highest on a small descent. Right: the speed on flat ground, from an easy trail to scrub, for a person and for a search team](img/speed.png)

*A slope of 35 % (19°) costs more than half of the speed. A team is slower than the lost person where the walk is easy, because it looks around
([the speed of a team](Search-problem.md#the-speed-of-a-team)). On hard ground the two are the same: there, the ground is the limit.*

## Profiles

| Profile | Trail grades | Steep ground |
|---|---|---|
| `hiker` | 1–4 | up to 40°, no cliffs |
| `climber` | 1–6 | no limit, cliffs are open |

The profiles and the victim → profile table (`victims`) are in `engine/py/mapengine/data/walk_tables.json`.

- These are the only differences: the speed on the same ground is the same. The limits are a choice, not from a source.
  The model has no ropes: check a climber's route before you use it.
- The rescuers' profile: `--rescuer hiker` or `--rescuer climber`. All the teams of a run share it.
- The lost person (`--victim`, a Koester category) walks with the profile of the category: the climber with
  `climber`, the others with `hiker`.
- The pace (`Profile.pace` on a trail, `pace_off` off it) is the share of Tobler's speed that a walker takes at most. A person has 1: no limit. A
  search team has 0.68 on a trail and 0.40 off it ([The speed of a team](Search-problem.md#the-speed-of-a-team)). The cover factors replace
  Tobler's own off-path factor (3/5): do not apply both.

## What the model ignores

- Snow, darkness, `access=no`.
- One-time penalties: streams, fences, level changes.
- Fatigue.
- The walk is the fastest path. This is a bias toward short paths: Koester's lost people take bad decisions and leave
  the route.
- A 10–30 m DEM smooths the slope. So a cliff smaller than one cell stays passable.

Next: [Lost-person prior](Lost-person-prior.md).
