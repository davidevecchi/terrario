# How Spotlines finds highline anchors and lines

This page explains the `/anchors` search in plain words. It has two parts:

1. How the search selects **anchors**: points that can hold one end of a highline.
2. How the search makes **pairs** of anchors and filters them into **lines**.

The code is in `backend/anchors.py` (`analyse()`, then `find_pairs()` and
`thin_pairs()`). The full specification, with all the measurements and open
items, is in [anchor-finding.md](anchor-finding.md).

## The three main inputs

The user sets these values in the "Anchors" panel.

| Name | Meaning | Default |
|---|---|---|
| `D` (Drop) | The minimum height of the line above the ground below it | 15 m |
| `W` (Within) | The horizontal distance from the anchor at which the drop must exist | 10 m |

In short: from an anchor, the ground must fall at least `D` metres in the
first `W` metres. With the defaults, that is a 15 m drop within 10 m: a cliff
or a very steep slope.

The **rig point** is the point where the line attaches. It is the ground
height plus the rig height `h_A`:

- Every anchor type: `h_A` = max(1.5 m, CHM / 4). The CHM (canopy height model) is
  DSM − DTM at the anchor. Where there is no DSM, the CHM is 0, thus `h_A` = 1.5 m.

## Where the data comes from

- **Ground heights:** the PAT LiDAR terrain model (Trentino), on a 1 m grid.
  Outside Trentino, the search uses a coarser model (Mapterhorn). Results there
  are only hints (`dem_lowres = true`, lower score).
- **Objects:** OpenStreetMap (trees, cliffs, guard rails, climbing spots,
  roads, wires, buildings, protected areas).
- **Land use:** the osmlanduse raster (forest, bare ground, urban, fields).

The terrain model is the bare ground: trees and buildings are not in it. Thus
the height tests see only the ground. Trees, buildings and roads are found from
OpenStreetMap and from the land use raster.

## Part 1: How anchors are selected

Each point goes through a series of tests. A point that fails one test is
removed. The cheap tests come first, so the slow tests run on fewer points.

```mermaid
flowchart TD
    C["1. Candidates<br/>(rock, forest, OSM objects)"] --> P["2. Quick height check"]
    P --> R["3. Look in 32 directions"]
    R --> B["4. Obstacles near the anchor"]
    B --> S["5. Open sector"]
    S --> T["6. Place to stand"]
    T --> N["7. One anchor per 5 × 5 m"]
    N --> H["8. Hazards and score"]
    H --> A(("Anchor"))
```

### Step 1: Find candidates

A candidate is a point where something can hold the line. There are seven
types:

| Type | How the search finds it | Rig height | Confidence |
|---|---|---|---|
| Climbing route top | OSM `climbing=route_top`, or a bolted crag | max(1.5 m, CHM/4) | 1.0 |
| Tree | OSM `natural=tree`; trees thinner than 60 cm (circumference) or lower than 8 m are not used. Also OSM tree rows, a point every 3 m | max(1.5 m, CHM/4) | 0.8 |
| Cliff | OSM `natural=cliff`, a point every 3 m along the line | max(1.5 m, CHM/4) | 0.6 |
| Guard rail | OSM `barrier=guard_rail`, a point every 3 m | max(1.5 m, CHM/4) | 0.6 |
| Rock surface | A grid point with a rock signal of 0.5 or more | max(1.5 m, CHM/4) | 0.4 |
| Rock wall | A rock surface point with no flat ground near it (see step 6) | max(1.5 m, CHM/4) | 0.4 |
| Forest | A grid point in a forest that is not rock | max(1.5 m, CHM/4) | 0.3 |

The grid points (rock and forest) are on a 2 m lattice.

The **rock signal** is a value from 0 to 1. It adds these clues:

- OpenStreetMap shows rock, a cliff or a climbing area near the point.
- The land use raster shows bare ground.
- More than half of the area around the point is steeper than 50°.
- The point is higher than 2150 m (above the trees).

Loose ground (scree, sand, earth banks) sets the rock signal to 0.

### Step 2: Quick height check

The search finds the lowest ground within `W` of the point. If the rig point
is not at least `D/2` above that lowest ground, no direction can pass. The
search removes the point.

The search also removes points near a gap in the terrain data, and points
outside the search area.

### Step 3: Look in 32 directions

This is the main test. From the rig point, the search looks in 32 directions
(one each 11.25°). A direction passes when both conditions are true:

- **Drop:** at the distance `W`, the ground is at least `D` below the rig
  point.
- **Clean:** between the anchor and `W`, the ground never rises above the rig
  point (a 0.1 m tolerance covers the LiDAR noise).

```
   rig point
   A●- - - - - - - - - - - -+     the ground must stay below this level ("clean")
    |\                      :
    | \                     :
    |  \                    :  drop >= D
    |   \___                :
    |       \_______________:____
    |<--------- W --------->|
```

The "clean" condition makes sure that the anchor is at the edge. A point 5 m
back from a cliff edge fails, because the ground between it and the edge is
higher than its rig point.

The test is done for each direction separately, not for the full circle. A
cliff edge almost always has higher ground behind it, and that is correct.

### Step 4: Obstacles near the anchor

For each direction that passed step 3, the first `W` metres must also be free
of obstacles. The search uses the same rules as the park-line search
(`/spots`):

- A narrow strip (±0.25 m) along the line must not touch a blocking object or
  another tree trunk.
- A wider corridor (± half the "Corridor" filter) must not touch a blocking
  object.
- The corridor must not cross blocking land use: urban, industrial, quarry,
  fields or orchards.

There are two exceptions:

- Rock never blocks. Rock below a highline is normal.
- The anchor's own object never blocks it: its own tree trunk or its own guard
  rail.

If the anchor itself stands on blocking land use, the search removes it.

### Step 5: Open sector

The directions that are still open make the **open sector** of the anchor. The
search keeps the largest continuous group of open directions. If no direction
is open, the point is not an anchor.

The pair step uses the sector: a line can only go in a direction inside it.

### Step 6: Place to stand

The rigger must stand somewhere. For cliffs and climbing route tops, there must
be ground less steep than 40° within 3 m of the anchor.

Trees, forest, guard rails and rock do not need this test. A rock point with
no walkable ground near it becomes a **rock wall** anchor: bolts in the face,
with rope access.

### Step 7: One anchor per 5 × 5 m

Many candidates are close together, for example a point every 2 m along a
cliff edge. The search divides the area into 5 × 5 m squares and keeps only the
best point in each square.

### Step 8: Hazards and score

Hazards do not remove an anchor. Each hazard adds a warning and multiplies the
score by 0.7. The "Hide warned" option hides the anchors with warnings.

| Warning | Meaning |
|---|---|
| `wire_in_sector` | A power line or a lift is in the open sector, within `W` |
| `structure_near` | A mast, tower, pylon or cross is within 5 m |
| `road_at_anchor` | A road or railway is within 5 m (always on guard rails) |
| `road_below` | A road or railway is in the open sector, within `W` |
| `building_below` | A building or a built-up area is in the open sector |
| `false_rim` | The anchor is on a quarry or a retaining wall |
| `ground_hazard` | A landslide is mapped within 5 m |
| `protected_area` | The anchor is in a protected area or nature reserve |
| `climbing_restriction` | A climbing restriction is within 50 m |

The score is a value from 0 to 1:

| Part | Weight | High when |
|---|---|---|
| Drop | 0.25 | The drop is much more than `D` (full at `2D`) |
| Anchor confidence | 0.25 | The type is reliable (see the table in step 1) |
| Open sector | 0.15 | The sector is wide (full at 180°) |
| Rock | 0.15 | The rock signal is strong (only for rock types; other types get full points) |
| Access | 0.10 | A path is near (full within 50 m, zero at 500 m; less on alpine paths) |
| Data quality | 0.10 | The ground is from LiDAR (1.0), not from the coarse model (0.3) |

### The heatmap

The search also makes a heatmap. Each grid point gets a value from 0 to 1 that
shows how near it comes to being an anchor:

- **Green (1):** every rule passes.
- **Yellow:** a near miss, for example a 12 m drop when `D` is 15 m.
- **Red:** far from an anchor.

The heatmap helps you to see good areas that are just below your limits.

## Part 2: How pairs are filtered into lines

A line connects two anchors, A and B. The ground checks use the straight line
between the two rig points. The sag only sets how much room the line needs
below it (2 × a fixed 2 m leash + the sag on the backup, from the Sag % and the
Backup in the Rig section; see
[anchor-finding.md](anchor-finding.md)).

The search starts with all pairs of anchors and removes pairs in four steps.
Again, the cheap tests come first.

### Step 1: Length

The distance between A and B must be in the range of the length slider (in
the Filters panel).

### Step 2: Facing and angle

- **Facing:** the direction from A to B must be in A's open sector. The
  direction from B to A must be in B's open sector. Thus each anchor looks out
  over its drop towards the other anchor.
- **Angle:** the angle of the line (from the height difference of the two rig
  points) must be between the Min slope and the Max slope of the Filters panel.

### Step 3: Height above the ground in the middle

Each anchor already checked its first `W` metres (Part 1, step 3). The search
now checks the part between them, the **inner part**: from `W` to `L − W`
(`L` is the length of the line).

On the full inner part, the line must stay at least `D` above the ground.

```
   A●━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━●B     straight line, no sag
    |\        :              :        /|
    | \       : >= D         : >= D  / |
    |  \      :              :      /  |
    |   \_____:______________:_____/   |
    |<-- W -->|<-- inner  -->|<-- W -->|
```

The search does this in two passes, for speed:

1. **Quick pass:** 8 points evenly spaced on the inner part. If one of them is
   too low, the pair fails.
2. **Full pass:** one point every 1 m on the pairs that are left.

If the line is shorter than `2W`, it has no inner part. Then the two anchor
tests decide alone. If the terrain data has a gap under the line, the pair
fails.

### Step 4: One line per anchor

With anchors every 5 m on both sides of a gap, many almost equal lines cross
the same gap. The search keeps at most one line for each anchor:

1. Sort the lines from best to worst: first by the sum of the two anchor
   scores, then by the larger clearance on the inner part.
2. Take the lines in this order. Skip a line if one of its anchors already has
   a line.

### What each line keeps

| Property | Meaning |
|---|---|
| `length_m` | The horizontal distance between the anchors |
| `angle_deg` | The angle of the straight line |
| `min_clearance_m` | The smallest height above the ground on the inner part (empty if the line has no inner part) |
| `score` | The mean of the two anchor scores |
| `type_a`, `type_b` | The two anchor types |
| `h_a`, `h_b` | The two rig heights |
| `warnings` | The warnings of both anchors together |

### Example numbers

A search on 1 km² at Ponte Alto, with lines from 20 m to 80 m and any angle:

| After step | Pairs left |
|---|---|
| Length | 143,493 |
| Facing and angle | 10,753 |
| Quick pass (8 points) | 6,359 |
| Full pass (every 1 m) | 6,293 |

The pair step takes less than 0.5 s. Step 4 then reduces the lines to one per
anchor.

## Limits you must know

- **Trees and buildings are not in the height tests.** The terrain model is
  bare ground. A forest below the line does not make the clearance smaller.
  OpenStreetMap obstacles are checked only on the first `W` metres of each
  anchor.
- **No sag.** A real highline sags under a walker. The line can be higher than
  `D` as a straight line, but lower when somebody walks on it. Click a line to
  open the full analysis (profile and catenary) in the detail panel.
- **Forest anchors are guesses.** The search does not know where each tree
  is. Every forest point at an edge passes. Most results are forest anchors
  for this reason.
- **Overhangs and vertical walls** are smoothed in the terrain model. The
  search can miss these anchors, but it does not invent them.
- **Outside Trentino**, the coarse terrain model gives only hints.

Always check an anchor and a line on site before you rig.

## Debugging

Each search prints a line `ANCHOR STAGES` in the server log. It shows how many
anchors of each type are left after each step (`candidates`, `prefilter`,
`ray`, `park_line`, `standing`, `thinned`) and how many pairs are left after
each pair step. Use it to find which rule removes a type of anchor.
