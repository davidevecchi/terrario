# Highline anchor finder (v1)

This document specifies how Spotlines finds points that can hold a highline
anchor. It covers only the anchors. Pair search is the next step and uses the
output of this one.

## 1. Decisions

| Topic | Decision |
|---|---|
| Coverage | PAT LiDAR area (Trentino) is the target. Outside it, show results from the coarse DEM as **hints**: `dem_lowres = true`, low score |
| Surface | **Selectable, DSM by default**: the top surface `S` that the clean and drop tests and the lines read is the PAT DSM (first return: tree tops, roofs) or the DTM (bare ground). The OSM top-surface estimate (section 5) stays off |
| Output view | **Heatmap**: a continuous score per cell shows near misses; anchor points only where every rule passes |
| Compute | Backend, **per 500 m UTM tile, cached, driven by the map view** (section 10). No area to draw, no area cap. Fetched PAT sheets stay cached (`mapengine.dem`, as now) |
| Anchor types | Trees, forest areas, rock surface (bolts), cliffs, climbing route tops, guard rails. No separate rock-block type |
| Hazards | **Warn**: keep the anchor, add a warning, lower the score. A UI toggle hides warned anchors |
| Output | Heat map tiles from zoom 12 (computed from 14), anchors of the view from zoom 15, lines from 16. `/spots` keeps its own anchors |
| Defaults | `H_max` (sling max) = 2 m, `D` = 15 m, `W` = 10 m (user can change them) |
| Rig height | **Bolts at 0 m** on rock and guard rails; **slings up to `H_max`** on trees and forest |
| Wires | v1 keeps `infra.py` as it is. 3D wire curves come later |
| Not anchors | Street lamps and flagpoles (they still block as trunks in the park-line test); masts and lift pylons (hazards) |

### Overview: from a point to an anchor

A point `p` becomes an anchor only if it passes every step, in this order
(`analyse()` in `backend/anchors.py`). Defaults: `H_max` = 2 m, `D` = 15 m,
`W` = 10 m, corridor half-width `c` = 1 m. The sections below give the details.

```mermaid
flowchart TD
    A["Inputs on a 1 m UTM grid:<br/>z = DTM (PAT LiDAR, else Mapterhorn = hint)<br/>S = top surface = z for now (no estimate)<br/>OSM features, landuse raster, legacy blockers"]

    A --> B1["Cells on a 2 m lattice"]
    A --> B2["OSM points"]

    B1 --> T2["rock_surface: rock signal ≥ 0.5 → h_A = 0"]
    B1 --> T3["forest: OSM or landuse forest, not rock → h_A = H_max"]
    B2 --> T4["tree, tree row → h_A = min(H_max, height/2)"]
    B2 --> T5["cliff (every 3 m), climbing route top,<br/>guard rail (every 3 m) → h_A = 0"]

    T2 & T3 & T4 & T5 --> P{"Prefilter<br/>inside the area, no DEM gap within W,<br/>z + H_max − min z in square W ≥ D/2 ?"}
    P -- no --> X(("dropped"))
    P -- yes --> R["Ray march, 32 directions θ (only those with drop at W ≥ D/2):<br/>excess = max(S − (z(p) + h_A)) for s = 1 … W m<br/>drop = z(p) + h_A − S(at W)<br/>park-line blockers on the first W m, every 0.5 m"]
    R --> HT["HEAT of the cell = best θ of clean_t × drop_t × not blocked, × standing_t<br/>clean_t: 1 at excess ≤ 0.1 m → 0 at 1 m; drop_t: 0 at D/2 → 1 at D<br/>standing_t: 1 below 40° → 0 at 50°"]

    HT --> K["Park-line test on the first W m of each passing θ:<br/>strip 0.5 m…W, ±0.25 m: line blockers, other trunks<br/>corridor c…W, ±c: corridor blockers<br/>landuse raster 0…W, ±c<br/>(rock and geological tags never block; the own feature never blocks)"]
    K --> L{"Anchor on blocking landuse?"}
    L -- yes --> X
    L -- no --> D{"At least one direction left?"}
    D -- no --> X
    D -- yes --> SEC["Open sector = largest run of passing directions"]

    SEC --> ST{"Standing: walkable ground (slope < 40°) within 3 m?<br/>(trees, forest, guard rails, rock skip it;<br/>rock with no walkable ground → rock_wall)"}
    ST -- no --> X
    ST -- yes --> H["Hazards → warnings, each × 0.7:<br/>wire in sector, structure ≤ 5 m, road at anchor / below,<br/>building below, false rim, ground hazard,<br/>protected area, climbing restriction"]

    H --> SC["Score = 0.25 drop + 0.25 anchor confidence + 0.15 sector<br/>+ 0.15 rock + 0.10 access + 0.10 data quality"]
    SC --> TH{"Best score within 2 × corridor half-width?"}
    TH -- no --> X
    TH -- yes --> OK(("ANCHOR"))
```

1. **Candidates.** A candidate comes from a cell or from OSM, and has a type.
   The type sets the rig height `h_A`: 0 m for bolts (rock, cliff, guard rail),
   up to `H_max` for slings (tree, forest).
2. **Prefilter (fast, safe).** Even the lowest ground within `W` must be at
   least `D` below the highest possible rig point. If not, no direction can
   pass, so the point is dropped before the costly tests.
3. **Ray march and heat (the core).** In each of 32 directions, the march
   measures how far the ground within `W` rises above the rig point (the clean
   margin) and the drop at `W`. Soft ramps turn them into a heat value from 0
   to 1 per cell; 1 means the cell passes every rule. A direction passes when
   the rise is at most 0.1 m and the drop is at least `D`.
4. **Park-line test.** The first `W` m of each passing direction must also pass
   the legacy 2D blocker rules. Rock tags and the anchor's own feature never
   block.
5. **Open sector.** At least one direction must remain. The largest run of
   passing directions is the sector for the pair step.
6. **Standing test.** The rigger needs walkable ground within 3 m.
7. **Hazards, score, thinning.** Hazards add warnings and lower the score.
   An anchor is kept only if no better one lies within 2 × the corridor
   half-width (the corridor width).

| Anchor type | Source | `h_A` | Confidence | Standing test |
|---|---|---|---|---|
| Climbing route top | OSM | 0 | 1.0 | yes |
| Tree | OSM | ≤ `H_max` | 0.8 | no |
| Cliff | OSM, every 3 m | 0 | 0.6 (× 0.5 if the OSM drop side differs from the DEM sector) | yes |
| Guard rail | OSM, every 3 m | 0 | 0.6 | no |
| Rock surface | DEM + rock signal, walkable ground within 3 m | 0 | 0.4 | no |
| Rock wall | DEM + rock signal, no walkable ground within 3 m: bolts in the face, rope access | 0 | 0.4 | no |
| Forest | `S` canopy estimate | `H_max` | 0.3 | no |

## 2. The anchor test

### Inputs

| Symbol | Meaning | Default |
|---|---|---|
| `H_max` | Highest sling on a tree or in a forest ("Sling max"). Rock and guard rails always rig at 0 m (bolts) | 2 m |
| `D` | Minimum drop below the rig point | 15 m |
| `W` | Horizontal distance at which the drop must exist | 10 m |

### Conditions

A point `p` is an anchor when:

1. An anchor type is present (section 4). It gives the rig height
   `h_A(p) ≤ H_max`.
2. At least one direction `θ` passes both tests below. `S` is the top surface
   (section 5). **For now `S = z`, the DTM**: the OSM estimate is off. Both
   tests read the same `S`, with no special cases.

```
clean(p, θ) ⇔ S(p + s·u_θ) ≤ z(p) + h_A(p) + 0.1 m   for all 0 < s ≤ W
drop(p, θ)  ⇔ z(p) + h_A(p) − S(p + W·u_θ) ≥ D
```

The 0.1 m tolerance covers LiDAR noise, which matters for bolts at 0 m.

- `clean`: no ground, tree or building between the anchor and `W` is higher
  than the rig point. Thus the rim is at `p`, not further out.
- `drop`: at `W`, the surface is at least `D` below the rig point. Over a
  forest, the "surface" is the treetops.

The directions that pass form the **open sector** of the anchor. Keep it: the
pair step needs it.

**The anchor is not an obstacle to itself.** With a top surface that holds
trees (the DSM later, or the estimate), a tree anchor's crown covers its own
rig point. Then, inside the crown of a tree anchor (radius 3 m), `S` must be
read without that tree. With `S = z` this does not arise.

### Surface: DSM or DTM

The UI's **Surface** (default **DSM**) chooses `S`:

- **DSM** (`dsm_surface()`): the PAT first-return surface on the 1 m grid (2 × 2
  maximum of the 0.5 m sheets), never below the DTM, the DTM where a sheet is
  missing. Trees and roofs are obstacles and, at `W`, the drop is measured to
  the tree tops.
- **DTM**: bare ground, as before.

Only the clean and drop tests and the line step read `S`; the rig point, the
slopes, the rock signal, the reach height and the ground under park-line
blockers read the DTM. The surface is part of the tile key (a new march).

**The anchor is not an obstacle to itself:** within `CROWN_R` = 3 m of a tree or
forest anchor, the march reads the ground, not the canopy (its own crown). A
neighbour's crown beyond that counts, if its top is above the rig point.

Effect (Ponte Alto tile, D 15 m, sling 2 m): forest anchors 664 (DTM) → 67
(DSM), green heat cells 1446 → 129. Under the DSM, a forest cell faces open space
only at canopy gaps and edges. The DSM cannot see the space under crowns, so it
is conservative for lines rigged below them; `dsm_last` (last return) may be a
middle ground (open item).

### Heat

Each candidate cell also gets a heat value from 0 to 1: how near it comes to
an anchor. For each direction:

```
clean_t = 1 at a rise ≤ 0.1 m above the rig point, falling to 0 at 1 m
drop_t  = 0 at a drop of D/2 at W, rising to 1 at D
dir     = clean_t × drop_t × (0 if a park-line blocker lies on the first W m)
heat    = max over the directions of dir × standing_t
standing_t = 1 below 40° (walkable ground within 3 m), falling to 0 at 50°
             (trees, forest, guard rails and rock: always 1)
```

Heat 1 means every rule passes, and only those cells become anchor points. The
map shows the rest from red (far) through yellow to green, so near misses are
visible: for example a 13 m cliff when `D` = 15 m.

`clean` is valid only for each direction. Do not apply it to the full circle: a
rim almost always has higher ground behind it, so a full-circle test deletes
good anchors.

### Park-line test on the first `W` metres

A direction also passes only if its first `W` m pass the legacy park-line
finder (`geometry.check_los`, `feature_map.csv`, landuse raster), as if that
stretch were a park line in 2D:

| Zone | Extent along the direction | Width | Blocked by |
|---|---|---|---|
| Line strip | 0.5 m to `W` | ±0.25 m | `los=False` tags, other anchors' trunks |
| Corridor | corridor half-width `c` to `W` | ±`c` | tags with `buffer=False` too |
| Landuse | 0 to `W` | ±`c` (at least 0.5 m) | raster `urban`, `industrial`, `quarry`, `arable`, `permanent_crops` |

`c` is the Filters' "Corridor" / 2, as in `/spots`.

**A blocker counts only within `D` below the rig point:** where the ground under
it is less than `D` below `z(p) + h_A`. Deeper, the line passes high over it
(a road 30 m below a rim with `D` = 15 m does not block; a path at the rim
does). The cached march stores, per direction, the highest blocker as its
ground height above `z(p)` (`block0`); `evaluate()` then blocks when
`block0 > h_A − D`, so D and the sling max stay live. A blocker no longer ends
a direction's march. Ponte Alto / Arco: 979 → 985 and 1016 → 1019 anchors
(wider sectors, more lines).

Exceptions:

- **Rock is not a blocker here:** `natural=bare_rock|rock|stone|arete|scree|earth_bank|blockfield`
  and all `geological=*`. Rock under a highline is normal.
- **The anchor's own feature never blocks it:** its own trunk (OSM tree) or its
  own way (guard rail, tree row).

As in the legacy finder, an anchor that stands on a blocking landuse class is
dropped. Ponte Alto, 1 km²: 388 → 365 anchors, +1 s.

## 3. Data

| Source | v1 use | Notes |
|---|---|---|
| PAT LiDAR DTM, 0.5 m sheets and 1 m cells (cached by `mapengine.dem`) | Ground `z`, slope | Bare soil: trees, buildings and bridges removed |
| Copernicus GLO-30 / Mapterhorn | Ground outside PAT | Hints only (`dem_lowres`) |
| OSM (`mapengine.osm`) | Anchor types, obstacles, hazards, access | Tags in sections 4–6 |
| osmlanduse raster (already used) | Forest, bare ground, urban | ~10 m |
| PAT DSM (first return) | **Used** (`mapengine.dem.pat05_dsm_*`, cache `dem/pat05_dsm/`): `https://siatservices.provincia.tn.it/stemdata/2014_lidar_dsmfirst_asc/5h{E}{N}_DSMFirst.asc`, the same 0.5 m sheets and format as the DTM. At Ponte Alto, DSM − DTM: median 1.7 m, 90th percentile 14 m, max 34 m; > 5 m on 40 % of the sheet | The top surface `S` (default) |
| LiDAR point cloud (LAZ) | **Later**: wires (class 14), towers (15), bridge decks (17) | Only if PAT publishes it |
| ESA WorldCover, PAT geology | **Later**: rock or soil signal | Only if v1 gives too many false rock anchors |

OSM has no usable soil-type tag. The rock signal (section 4) replaces it.

## 4. Anchor types

| Type | Detection | `h_A` | Confidence |
|---|---|---|---|
| Climbing route top | OSM `climbing=route_top`; `climbing=crag` with `climbing:bolted=yes` | 0 (bolts) | Highest: bolts likely |
| Tree | OSM `natural=tree` (node), `natural=tree_row`. Reject `circumference` < 60 cm or `height` < 8 m when tagged | `min(H_max, 0.5 · height)` | High |
| Forest area | Cells in OSM `natural=wood` / `landuse=forest` or the landuse raster "forest", not rock. No tree positions in v1, and no canopy height while the estimate is off, so every forest cell at a rim passes | `H_max` | Low. Replace with DSM trees later |
| Cliff | OSM `natural=cliff` way, a point every 3 m. **The drop is on the right of the way direction**: this gives an independent check of the DEM sector | 0 (bolts) | Medium |
| Rock surface (bolts) | Rock signal ≥ 0.5 (no slope limit at the point: a 5 × 5 m smoothed slope kept the anchors 2–3 m back from a vertical lip). Rock wins over the forest estimate on the same cell | 0 (bolts) | Low–medium |
| Rock wall (bolts, rope access) | A rock-surface cell with no walkable ground within 3 m: a point in the face. Rock walls are good anchors in the middle too, not only at the top, so rock skips the standing test; the rigger works from a rope. Arco, 1 km²: 657 wall anchors, 31 wall-to-wall lines | 0 (bolts in the face) | Low–medium |
| Guard rail | OSM `barrier=guard_rail` way, a point every 3 m (OSM has no post positions; posts are 1–4 m apart, so one is within ~1.5 m). Take the drop side from the DEM test, not from the tag direction | 0 (bolts or slings at the post foot) | Medium. Always warns "road at anchor" |

**Rock signal** (0 to 1). Each term alone is weak; combine them:

- OSM `natural=cliff`, `natural=bare_rock`, `climbing=*`
- Landuse raster class "bare"
- Slope > 50° over more than about 85 m² (half of a 13 × 13 m window)
- Altitude above 2150 m

Measured on 8 cached LiDAR areas (Lagorai, Marmolada, Sella, Fassa, Arco,
Valle dei Laghi), with OSM rock, grass and forest as labels:

- **Altitude:** the forest reaches 2140–2180 m (99th percentile) in all four
  Dolomite areas, and between 2000 and 2200 m only 0–14 % of the ground is
  rock. 2000 m was too low. Rock dominates 100–200 m above the local treeline,
  so a local "forest p99 + 150 m" rule could replace the fixed value later.
- **Steep area:** no slope limit separates rock well, because steep alpine grass
  exists. Precision of the term (share of rock where it fires): 0.26–0.45 at
  45°, 0.28–0.55 at 50°, 0.31–0.74 at 60°, with recall falling fast above 50°.
  50° is the compromise. The OSM labels are noisy (forest drawn over rock
  faces), so the true precision is higher.

Loose ground (`natural=scree`, `shingle`, `earth_bank`, `sand`) sets the rock
signal to 0. A tree anchor on loose ground is still possible.

With `h_A = 0`, `clean` needs every sample within `W` to be at or below the
anchor's own ground, so LiDAR noise and rough rock can block a direction. The
cost is small: going from 1 m to 0 m loses 3 of 18 rock anchors at Arco and 2
of 5 at Ponte Alto (1 km² each).

## 5. Obstacle surface `S`

### What the LiDAR products contain

A LiDAR pulse gives several returns. The **first return** hits the top surface
(treetops, roofs, bridge decks); the **DSM** comes from these. The **last
returns** reach the soil through gaps; the **DTM** comes from them, so the DTM
is bare soil. Spotlines uses only the DTM now. The obstacle height is
`nDSM = DSM − DTM`.

DTM limits: interpolated (less exact) in dense forest and over water; dense
bushes and dwarf mountain pine can show as ground (up to 1–2 m too high).
DSM limits: wires are too thin for the raster; the flights are from 2014 and
2018, so trees are taller now and new buildings are missing.

### OSM estimate (off for now)

The estimate below was in v1 and is **switched off**: `S = z`. With bolts at
0 m, a 25 m canopy estimate 1–3 m from a cliff top blocked every direction, and
OSM forest polygons often reach over cliff tops (Arco: 18 % of the cliff points
failed only for that reason). It stays here for when a DSM, or a better
estimate, is available.

`S` is a raster on the same grid as `z`:

```
S = max( z,
         z + tree height          at OSM trees and tree rows (tagged, else 20 m; crown radius 3 m),
         z + 25 m                 in forest areas where the slope is less than 50°,
         z + building height      (height, else building:levels × 3 m + 3 m, else 10 m),
         bridge deck + 4.5 m      (deck: DTM at the bridge ends, interpolated; rail: + 6.5 m),
         z + 4.5 m on roads, z + 6.5 m on railways )
```

The slope limit is part of the estimate: OSM forest polygons are often drawn
over cliffs, and no canopy grows on a wall. It leaves a canopy gap of 2–3 m at
the foot of a vertical step.

Each cell also keeps its **class** (ground, vegetation, building, bridge,
traffic) and its **source** (LiDAR or OSM estimate). Later, the DSM replaces
the OSM terms for vegetation, buildings and bridges, plus a growth margin of
0.3–0.5 m per year since the flight. OSM then adds only traffic clearance and
new buildings.

### Wires (later)

A wire is a 3D curve between two supports: OSM towers and poles at their
`height`, else 10–15 m (`minor_line`), 25–35 m (132 kV), 40–60 m (380 kV);
aerialways between stations and pylons. Sag: a parabola, 3–5 % of the span at
mid-span. Test the closest 3D distance with a margin of 10 m or more. This
replaces the straight 20 m lines in `infra.py`.

## 6. Hazards (warnings)

All hazards keep the anchor, add a warning and lower the score.

| Hazard | OSM tags | Check |
|---|---|---|
| Wire or lift in the open sector | `power=line|minor_line|cable`, `aerialway=*` | Within `W` in the sector, 2D for v1 |
| Mast, tower, cross, bridge as anchor | `man_made=mast|tower|cross|bridge`, `power=tower|pole` | Never an anchor type; warn if within 5 m |
| Road or railway at the anchor or below the sector | `highway=*`, `railway=*` | Within `W` in the sector, or within 5 m of the anchor |
| Building below | `building=*`, `landuse=residential|industrial|commercial` | Within `W` in the sector |
| False rim | `landuse=quarry`, `barrier=retaining_wall` | At the anchor |
| Ground hazard | `hazard=landslide`, `geological=landslide` (most `hazard=*` values are road signs: select them) | At the anchor |
| Protected area or climbing restriction | `boundary=protected_area`, `leisure=nature_reserve`, `boundary=national_park`, `climbing:restriction=yes|partly` (+ `:time_description`) | At the anchor. Show the tag text |
| Water below | `waterway=*`, `natural=water` | Information only |

## 7. Pipeline

1. **Grid.** Warp the DEM sources onto a 1 m grid in EPSG:25832 (the PAT grid),
   padded by `W` + 5 m. Build it from the 0.5 m sheets with a 2 × 2
   **maximum**: higher ground is the safe side for both tests. Fill the cells
   that are not LiDAR from a Mapterhorn mosaic (zoom 15), and mark them.
2. **Prefilter.** Keep `p` only if `z(p) + H_max − min_{|q−p| ≤ W} z(q) ≥ D/2`
   (D/2, not D: the heat needs the near misses).
   This is safe: if it fails, no direction can pass, because `S ≥ z` and
   `h_A ≤ H_max`. Use a separable min filter (`sliding_window_view`) with a
   square of half-side `W`. The square holds the disc, so its minimum is lower
   or equal and the test stays safe. A smaller square (half-side `W/√2`) is
   **not** safe.
3. **Top surface `S`** (section 5): `z` for now.
4. **Anchor types and `h_A`** for the survivors (section 4), on a 2 m lattice
   of cells. Add the points of OSM trees, and the points every 3 m along OSM
   cliffs, tree rows and guard rails. These points must also pass the
   prefilter.
5. **Ray march.** First the drop at `W` in all 32 directions at once; a
   direction with less than `D/2` has heat 0 and is not marched. The others go
   from 0.5 m to `W` in 0.5 m steps: terrain (bilinear) every 1 m for the clean
   margin, and the park-line blockers every 0.5 m. A direction stops when the
   rise reaches 1 m or a blocker is hit. The candidates are vectors, so each
   step is one numpy lookup for all of them.
   The blockers are rasters (one bit raster, read by flat index): the line
   strip blockers buffered by 0.25 m, the corridor blockers buffered by `c`,
   and the landuse mask. Features an anchor can own (its trunk, its guard rail)
   are in separate id rasters, so it can skip its own. The corridor is a disc
   of radius `c` around each sample from `c` to `W` (close to the legacy
   rectangle).
   Then the heat (section 2) per cell, and the open sector (the largest
   circular run of passing directions) and the largest drop per anchor.
6. **Standing test.** Walkable ground (smoothed slope < 40°) within 3 m of the
   anchor, where the rigger stands. Not the slope at the point: at a rim the
   5 × 5 m window holds the face, and that rule removed almost every rock
   anchor (Arco: cliff points 66 → 1). Trees, forest, guard rails and rock
   skip the test: rock with no walkable ground is a `rock_wall` anchor
   (bolts in the face, rope access).
7. **Thinning.** Keep a point only if no better one (by the geometric score
   terms) lies within **2 × the corridor half-width**, the corridor width (2 m
   with the default 2 m corridor): greedy, best first (`thin()`). This is data
   thinning only: the map shows each kept point as its own marker. The radius
   is applied in `evaluate()`, so it needs no new march.
8. **Hazards** (section 6), access and the final **score** (section 8), for the
   kept points only: these queries cost the most.

### Traps

- **Coarse DEM:** `W` must be at least 3 cells. Outside LiDAR, results are hints.
- **Overhangs and vertical walls:** the DTM smooths them, so the drop is too
  small. The test misses some anchors but does not invent them.
- **Removed objects:** the DTM removes bridges, buildings and dams, so a road on
  a bridge looks like a rim. `S` (bridge deck) and the hazard warnings cover it.

## 8. Score

| Term | Weight |
|---|---|
| Drop margin `(drop − D) / D`, limited to 0–1 | 0.25 |
| Anchor confidence (section 4) | 0.25 |
| Open sector width | 0.15 |
| Rock signal (rock types only; else 1) | 0.15 |
| Access: distance to `highway=path|track|footway` (lower for a high `sac_scale`) | 0.10 |
| Data quality: LiDAR = 1, coarse DEM = 0.3 | 0.10 |

Each warning multiplies the score by 0.7. Show the terms next to the score.

## 9. Lines between anchors (pair step)

`find_pairs()` in `backend/anchors.py`. **No sag**: the line is the straight
chord between the two rig points `a = z_A + h_A` and `b = z_B + h_B`. A pair
A → B with length `L` passes when:

1. `L_min ≤ L ≤ L_max` (the length slider);
2. the line's angle `atan(|b − a| / L)` is in the Filters' Min slope … Max slope;
3. each anchor faces the other: the bearing A → B is in A's open sector, and
   B → A in B's;
4. on the **inner part** (from `W` to `L − W`), the chord is at least `D` above
   the surface:

```
chord(t) − S(t) ≥ D   for W ≤ t ≤ L − W,   chord(t) = a + (b − a) · t / L
```

The first and last `W` m are each anchor's own test (clean, drop ≥ `D` at `W`).
If `L ≤ 2W` there is no inner part, and the two anchor tests decide alone.

**Funnel**, cheapest first; every step is numpy over arrays of pairs:

| Step | Ponte Alto 1 km², 20–80 m, any angle |
|---|---|
| All pairs `i < j` in the length range (chunked distance matrix) | 143,493 |
| Facing each other (sector test) and angle in range | 10,753 |
| Inner part at 8 evenly spaced points (a safe reject: real ground points) | 6,359 |
| Inner part every 1 m (final) | 6,293 |

The whole pair step takes under 0.5 s. Each line keeps its length, angle, the
minimum clearance on the inner part, the two anchor types, the joined warnings,
and a score (the mean of the two anchor scores).

**Thinning: at most one line per anchor** (`thin_pairs`). With anchors every
5 m on both rims, many near-equal lines cross the same gap (fans). The lines are
taken best first (mean anchor score, then the larger inner clearance), and a
line is skipped if one of its anchors already has one. This is a greedy
matching: at least half the best total score, usually close to it.

## 10. Tiles, API and UI

### Cached march, live rules

`prepare()` does the costly part once: candidates, rock signal, standing slope,
blockers, and the ray march **measured from each candidate's own ground**:

```
drop0(θ)   = z(p) − S(p + W·u_θ)
excess0(θ) = highest rise of S above z(p) within W
```

`evaluate()` then applies any `D ≥ 5 m` and sling max `≤ 5 m`
(`D_MIN`, `H_LIMIT`) with arithmetic only:

```
h_A = min(sling max, cap of the type)      # cap: 0 for bolts, height/2 for a tree, ∞ for forest
drop = drop0 + h_A,  excess = max(0, excess0 − h_A)
```

To stay valid for every D and sling max in that range, the prefilter uses
`D_MIN / 2` and each candidate's own highest rig height `hc = min(H_LIMIT, cap)`
(0 m for bolts), against the minimum of the top surface `S` (not the DTM) in a
square of half-side `W + 2` m (it holds every cell that the bilinear samples at
`W` read). A direction is marched only if `drop0 + hc ≥ D_MIN / 2`, and the
march stops where no rig height of the candidate can make it clean
(`hc + 1 m`). After the march, a candidate is kept only if some direction has
`drop0 + hc > D_MIN / 2` and `excess0 − hc < 1 m` at once, it is not on
blocking landuse, and its standing term can be above 0. The others can never
give heat or an anchor, so they are dropped before the reach query (the most
costly step left). All of this is exact: on 3 real tiles × 2 surfaces × 18
(D, sling, reach) sets, the anchors and the heat are identical to the march
without these prunes. Candidates on DSM tiles: −22 % (Ponte Alto 12264 → 9516,
a forest tile 62716 → 41863); prepare −7 % overall, −18 % on the forest tile.
A narrower cached range would prune more (the forest tile: 69 % of candidates
viable at D ≥ 5 m / sling ≤ 5 m, 47 % at D ≥ 10 m / sling ≤ 3 m). A test checks that
the cached march gives exactly the same anchors and heat as a march for the
exact values. `analyse()` = `evaluate(prepare())`.

W and the corridor change the march itself, so they are part of the cache key.

### Tiles and caches

- **Tile:** 500 m × 500 m in EPSG:25832, aligned with the PAT 0.5 m sheets,
  padded by `W` + 5 m. `get_tile()` returns it from memory, else from disk,
  else prepares it. A tile being prepared for one request is waited for by the
  others. The march runs in a pool of worker processes (`PROCS` = cores − 2, at
  most 6; forkserver): threads share the GIL (4 threads: 1.8×), processes do
  not (16 tiles: 2.03 → 0.53 s per tile, 3.8×). The parent thread keeps the
  block, the downloads and the landuse labels; the worker reads the DEM, marches
  and writes the disk file. `PROCS + 2` tiles are in work at once. The landuse labels
  (palette match, ~0.35 s) are kept per block image, so only the first tile of
  a block pays for them.
- **Block:** OSM (feature map + extra keys, features, legacy blockers, 1 km
  around the block for the reach filter) and the landuse image (+ 60 m) are
  fetched **once per 2 km block** (4 × 4 tiles),
  with spatial indexes. A tile takes the features within 500 m of it (the
  access score needs the nearest path) and the blockers on its own area.
  Blocks: 6 in memory; the features and blockers also on disk in the tile
  folder (`blocks/`, ~11 MB each, same fingerprint): 4.8 s → 0.3 s after a
  restart (a refreshed OSM extract is not detected: delete the folder); the
  landuse image on disk in `MAPENGINE_CACHE_DIR/anchors/landuse/`.
  `osm_features()` skips untagged elements (most are bare way nodes).
- **Disk cache of prepared tiles:** one gzip pickle per (tile, W, corridor) in
  `MAPENGINE_CACHE_DIR/anchors/tiles-{fingerprint}/`, ~3.5 MB each.
  `fingerprint()` hashes the source of every function on the `prepare()` path
  (and of the geometry, overpass, climbing, infra, landuse and feature_map
  modules), the analysis constants and the data files (`feature_map.csv`,
  `osmlanduse.json`). Any change to them starts a new folder by itself; folders
  of other fingerprints untouched for 7 days are deleted on start. Not covered:
  mapengine (DEM and OSM readers). Tests check that a tile read back evaluates
  exactly as the original, and that a changed constant changes the fingerprint.
- **Memory:** 48 prepared tiles, 96 `evaluate()` results per (tile, D, sling max),
  64 line-step surfaces (`_tile_surface()`: `S` per 500 m tile, 1 MB each; the
  view's line step pastes them into one grid, so a pan reads no DEM again).
- **DSM not on disk yet:** a request for a DSM tile whose DSM sheets are missing
  gets the DTM tile at once. One background worker (`_dsm_worker()`) downloads the
  sheets, the tile nearest the last view first, then prepares the DSM tile. The
  view answer carries `dsm_pending` (tiles shown as DTM); while it is above 0, the
  UI reloads the heat tiles and the view every 15 s. Measured: 5 s for the DTM
  answer (with the block fetch), 105 s for the DSM tile (3 sheets to download).

### Reach filter

An anchor must be **at most "From path" m from the nearest `highway=*`**
(road, track, path) **and at most "Height diff" m above or below** the nearest
point of it. UI inputs, default **100 m and ±20 m** (`REACH_DEFAULT`); the
distance is at most 1000 m (`REACH_M`), because OSM is fetched only that far
around each block. Where:

- **Measured in `prepare()`**, once per candidate: the nearest way (spatial
  index) and the height of its nearest point (DEM, deduplicated on a 2 m grid).
  It does not depend on D or the sling max, so it is part of the cached tile.
  To find paths up to 1 km away, OSM is fetched 1 km around each block.
- **Applied in `evaluate()`**, before the point selection and to the heat:
  cells out of reach get heat 0, so "points only on green" stays true. The
  limits are arithmetic there and could become UI fields at no cost.
- Ponte Alto / Arco (paths everywhere, median distance 22–59 m): 1–4 % of the
  anchors removed. The filter matters in remote mountain terrain.

### Warm-up

While the map shows a view (Show on, zoom ≥ 14), the frontend calls
`GET /anchors/warm?bbox&w&clearance_m` after each move. The server queues the
uncached tiles within 1 km around the view, nearest to the centre first (at most
40), and 2 background workers prepare them (2 of the 4 preparation slots; the
DSM worker takes a third, so the user's own requests always have one). Each new
view replaces the queue. Measured with one worker: 40 tiles queued, the first in
~10 s (block fetch), then ~1 per second.

### Rule changes

D, sling max and reach are arithmetic on the cached march. The heat tiles use
`evaluate(heat_only=True)`: the arithmetic and the heat raster, without the
anchors' loop (sector, score, hazards), ~9 ms per 500 m tile. Measured: 9 heat
tiles at z15 (36 UTM tiles) after a new D, 0.87 s → 0.6 s, one after the other.
The UI applies these rules and the slope range while typing (after a 400 ms
pause, valid values only); W, the corridor and the surface start a new march
of every tile, so they apply only on `change`.

### Chosen areas and data download in advance

The anchor finder works in full only inside the **chosen areas**
(`backend/areas.py`, kept in `MAPENGINE_CACHE_DIR/anchors/areas.json`).
Outside them the app stays light: `get_tile` gives cached tiles only (nothing is
prepared, so nothing is downloaded and the DSM worker gets no work), the
warm-up skips those tiles, and the `/dem` terrain tiles stop at z17 (above, 404:
Mapterhorn takes over) without DSM downloads. With no area chosen, nothing new
is computed.

`backend/prefetch.py`. The UI's "Download data…" dialog (not modal: the map
stays live) chooses an area as the view, a pin + radius (250 m–5 km) or a
freehand outline, and shows what it misses (`POST /anchors/data` with a lon/lat
ring: OSM region, DTM and DSM sheets under the area + W + 5 m, prepared tiles,
a rough size and time). Download starts one background job
(`POST /anchors/prefetch`; `GET` gives the progress, `DELETE` stops it) and adds
the area to the chosen areas: the OSM region extract (`osm_local.setup`) if not
local, the PAT sheets 8 at a time, then the tiles through the process pool. At
most 100 km² per job. A self-crossing outline keeps all its lobes
(`make_valid`). The dialog opens by itself once per page load, the first time
the shown view (zoom ≥ 14) is not inside the chosen areas. A sheet that two callers want at the same time is downloaded
once (`mapengine.dem.pat05_sheet`: a lock per sheet, and a `.part` file per
process and thread).

### Endpoints

- `GET /anchors/heat/{z}/{x}/{y}.png?d&h_max&w&clearance_m`: one map tile
  (EPSG:3857, 256 px) of the heat, from the 2 m heat of the UTM tiles it
  touches (reprojected with the maximum). From zoom 14 it prepares the missing
  tiles (if it needs at most 25); below zoom 14 it uses cached tiles only, so a
  zoomed-out map shows what has been computed and never starts a big job.
- `GET /anchors/view?south&west&north&east&d&h_max&w&clearance_m&min_m&max_m&min_slope&max_slope`:
  the anchors in the view and the lines among the anchors of the view plus a
  margin of the longest length (≤ 300 m), with at least one end in the view,
  thinned to one line per anchor (`lines=false` skips the line step). View ≤ 6
  km per side; it prepares at most the 36 missing tiles nearest its centre.
- **Log:** `ANCHORS view N points, M lines in T s` per view request.

### Timings (Ponte Alto, cached LiDAR, headless browser)

| Step | Time |
|---|---|
| Show on at zoom 15, first visit: 28 heat tiles, ~20 UTM tiles prepared | 59 s |
| Zoom to 16.5: 888 anchors, 83 lines (tiles cached) | 1 s |
| The same view again, or a pan over cached tiles and surfaces | 0.015 s |
| D 15 → 25: 413 anchors, 23 lines, new heat tiles | 0.7 s |
| One UTM tile prepared, first of its 2 km block (block fetch) | ~9 s |
| One UTM tile prepared, block already fetched | 0.6–1.7 s |
| One UTM tile from the disk cache (also after a restart) | 0.01–0.08 s |

### UI

- **Panel:** an "Anchors" section with Sling max (≤ 5 m), Drop (≥ 5 m), Within,
  **Show**, Heatmap, Lines and Hide warned. The lines use the Filters' length
  slider and slope range; the park-line test uses the Filters' Corridor. A
  changed rule reloads the heat tiles and the view.
- **Map** (`frontend/js/anchors.js`): the heatmap as a raster tile source from
  zoom 12 (red 0, yellow 0.5, green 1). From zoom 15, the view's anchor points:
  circles coloured by score (red 0.3, yellow 0.55, green 0.8), outlined by kind
  (green trees, brown rock, grey guard rails). Tooltip: kind, score, drop, rig
  height, sector, score terms, warnings, OSM refs. The lines on top (white
  casing, coloured by score), with a tooltip: length, angle, minimum clearance,
  the two anchor types, warnings; lines from zoom 16 (the same view request,
  with the line step). Below zoom 15 the status line says to zoom in.
- **3D** (terrain on, `frontend/js/lines-3d.js`): the lines span in the air from
  rig point to rig point (ground as drawn + `h_A`), with ghosts behind the
  terrain. Hover and click work on the lines in the air.
- **3D terrain: a 3-way button,** independent of the anchors. The map's 3D button
  cycles 2D → **3D DSM** (default: LiDAR tree tops and roofs as relief) → 3D
  DTM (bare ground) → 2D, and its label names the mode ("3D relief · DSM").
  `/dem/{z}/{x}/{y}.webp?surface=dsm` bakes the DSM sheets first, then the DTM;
  from zoom 15 it downloads the missing DSM sheets itself (at most 9 per tile).
  The DSM mode goes to zoom 19, and tiles finer than the 0.5 m data (z18-19)
  are enlarged with a cubic B-spline: round crowns instead of faceted cones;
  heights moved by 0.18 m median (p90 0.85 m), tree tops ~0.7 m lower. An
  interpolating cubic (exact at the raw points) was measured worse than
  bilinear (sharpest kinks p99 4.07 vs 3.66; B-spline 1.32): the spikes are in
  the data itself. Display only; the analysis reads the raw sheets.
  Engine: `initMap({terrainModes: [{label, tiles}]})` and
  `setTerrainServer(map, tiles)` (protocol `dem-alt://`, source rebuilt with
  `reloadTerrainSource`). Only the 3D mesh switches: slope, contours, shadows
  and the reach hue keep the DTM. 3D anchor-line ends use the backend's ground
  height (`z_a`, `z_b`) + rig height, so an end under a crown shows as a ghost.
  The engine's old bridge-deck mode (`bridges3d.js`) is removed: the DSM holds
  the bridge decks itself.
- **Pitched views:** the anchors and warm-up requests use the map bounds clipped
  to 0.04° around the centre (a tilted view reaches the horizon, past the
  server limits); the heat tiles still cover the far part.
- **Click a line:** it runs the custom-line analysis (`/spot/pair`) on its two
  ends and opens it in the detail panel (profile, catenary, rig). That panel
  still uses the park-line rig model of the Line section (max rig 1.5 m,
  levelling, 0.3 m clearance with sag), so its badge ("Too low") follows those
  rules, not the anchor rules.

```json
{
  "type": "Feature",
  "geometry": {"type": "Point", "coordinates": [11.1505, 46.0745]},
  "properties": {
    "anchor_type": "cliff",
    "z": 512.3, "h_a": 1.0,
    "sector_deg": [95.0, 160.0], "max_drop_m": 48.2,
    "score": 0.78,
    "score_terms": {"drop": 1.0, "anchor": 0.6, "sector": 0.6, "rock": 0.8, "access": 0.5, "data": 1.0},
    "warnings": ["protected_area"],
    "dem_lowres": false,
    "osm_refs": ["way/123456"]
  }
}
```

## 11. Validation

Use known spots, climbing route tops and, if ISA gives access, the SlackMap
highline anchors in one test area. Count the hits (known anchors found within
5 m) and the false positives (high-score points that a person rejects on the
orthophoto or on site). Tune thresholds and weights against these counts.

## 12. Open items

- Tree anchors from the DSM (canopy maxima: real positions and heights) in place of forest cells. The STEM index (`siat.provincia.tn.it/geoserver/wfs`, layers `stem:inqlid2014_*`) also lists `dsm_last`, a building model (`dbm`) and the classified point cloud (`laz`) for every sheet.
- Forest anchors are now most of the results (2 × 2 km: Arco 4330 of 6324,
  Sella 6696 of 8310), because the estimate is off and every forest cell at a
  rim passes. The DSM will replace them with real trees.
- A second raster with the limiting factor of each cell (too low, not clean,
  blocker, standing) would explain the colours.
- Ledges on a face pass the standing test. Reaching them is a question for a
  person; the access score term only measures the distance to a path.
- Thinning is greedy; a maximum-weight matching would be optimal, if the greedy
  choice ever leaves good lines out.
- Lines ignore the sag (decision). The sag funnel (lower bound 0, upper bound
  `M(t)/H₀`, exact solve last) is the upgrade if needed.
- The legacy `/spots` detail panel (profile, catenary, rig) could open a line.
