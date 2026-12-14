# Highline anchor finder (v1)

This document specifies how Spotlines finds points that can hold a highline
anchor. It covers only the anchors. Pair search is the next step and uses the
output of this one.

## 1. Decisions

| Topic | Decision |
|---|---|
| Coverage | PAT LiDAR area (Trentino) is the target. Outside it, show results from the coarse DEM as **hints**: `dem_lowres = true`, low score |
| Surface | **DSM only, for now**: the top surface `S` that the take-off test and the lines read is the PAT DSM (first return: tree tops, roofs). The 3D button's DSM/DTM only switches the 3D map. The rig points stay on the DTM ground + `h_A` (max(1.5 m, CHM / 4)). The OSM top-surface estimate (section 5) stays off |
| Output view | **Heatmap**: a continuous score per cell shows near misses; anchor points only where every rule passes |
| Compute | Backend, **per 500 m UTM tile, cached, driven by the map view** (section 10). No area to draw, no area cap. Fetched PAT sheets stay cached (`mapengine.dem`, as now) |
| Anchor types | Trees, forest areas, rock surface (bolts), cliffs, climbing route tops, guard rails. No separate rock-block type |
| Hazards | **Warn**: keep the anchor, add a warning, lower the score. A UI toggle hides warned anchors |
| Output | Heat map tiles from zoom 10 (computed from 14), lines of the searched area, whatever the zoom. `/spots` keeps its own anchors |
| Defaults | rig height of every anchor: max(1.5 m, a quarter of the CHM) (`RIG_BASE`, `RIG_CHM`, no UI field); the fall test: 2 × leash (1.5 m) + 1.2 × the walker's sag, or the Max drop; Unwalkable ends 30 m of the line both ends together, at most 50 % of it (`FAIL_M`, `FAIL_CAP`); corridor ±1.5 m (user can change them) |
| Take-off | **No edge test.** An anchor needs a direction where a level line from its rig point passes the fall test soon enough: from a take-off distance `t` ≤ Unwalkable ends (at most 50 % of the anchor length L) on, out to half that length (5–30 m). A line may fail the fall test only at its ends, on Unwalkable ends of its length in all |
| Rig height | **Rock types (climbing route top, cliff, rock surface, rock wall): at the DSM**, `h_A` = CHM (bare rock: 0 m). **The others: `h_A` = max(1.5 m, CHM / 4)** (max(`RIG_BASE`, `RIG_CHM` × CHM), CHM = DSM − DTM at the anchor's cell; 0 where there is no DSM). Guard rails rig at 1.5 m. A 30 m tree rigs at 9 m, so lone trees and forest edges can hold lines from tree to tree. The Sling max field and parameter were removed |
| Wires | v1 keeps `infra.py` as it is. 3D wire curves come later |
| Not anchors | Street lamps and flagpoles (they still block as trunks in the park-line test); masts and lift pylons (hazards) |

### Overview: from a point to an anchor

A point `p` becomes an anchor only if it passes every step, in this order
(`analyse()` in `backend/anchors.py`). Defaults: `h_A` = the DSM for rock, else max(1.5 m, CHM / 4), leash 1.5 m,
Unwalkable ends 30 m, corridor half-width `c` = 1.5 m. The sections below give the details.

```mermaid
flowchart TD
    A["Inputs on a 1 m UTM grid:<br/>z = DTM (PAT LiDAR, else Mapterhorn = hint)<br/>S = top surface = PAT DSM (tree tops, roofs)<br/>OSM features, landuse raster, legacy blockers"]

    A --> B1["Cells on a 2 m lattice"]
    A --> B2["OSM points"]

    B1 --> T2["rock_surface: rock signal ≥ 0.5"]
    B1 --> T3["forest: DSM canopy, else OSM or landuse forest, not rock"]
    B2 --> T4["tree, tree row"]
    B2 --> T5["cliff (each 2 m block it crosses), climbing route top,<br/>guard rail (each 2 m block)<br/>rock: h_A = CHM (the DSM), else max(1.5 m, CHM/4)"]

    T2 & T3 & T4 & T5 --> P{"Prefilter<br/>inside the area, no DEM gap within 30 m,<br/>z + h_A − 0.3 m − min S in square 32 m ≥ 0 ?"}
    P -- no --> X(("dropped"))
    P -- yes --> R["Ray march, 32 directions θ, to 30 m (prepare, cached):<br/>sprof = highest rise of S above z(p) per distance bin (2, 5, 10, 15, 20, 25, 30 m)<br/>bprof = highest park-line blocker per bin<br/>touch = where the level line at h_A comes within 0.3 m of S"]
    R --> F["Fall rules (evaluate, live): need(x) = 2 leash + 1.2 sag(x), or the Max drop<br/>L = L = max(min, min(max, Unwalkable ends)) of the range, allow = Unwalkable ends, x_end = L/2 in 5…30 m"]
    F --> TO["Take-off t per θ: the first bin from which every bin to x_end has h_A − sprof ≥ need<br/>(inf if touch comes before x_end, or if the fall test fails over a blocker before x_end)"]
    TO --> HT["HEAT of the cell = best θ of clip(2 − t/allow, 0, 1) × standing_t<br/>standing_t: 1 below 40° → 0 at 50°"]

    HT --> K["A direction passes: t ≤ allow<br/>(park-line blockers: strip ±0.25 m from 0.5 m, corridor ±c from c, landuse ±c;<br/>rock and geological tags and the own feature never block)"]
    K --> D{"At least one direction left?"}
    D -- no --> X
    D -- yes --> SEC["Open sector = largest run of passing directions"]

    SEC --> ST{"Standing: walkable ground (slope < 40°) within 3 m?<br/>(trees, forest, guard rails, rock skip it;<br/>rock with no walkable ground → rock_wall)"}
    ST -- no --> X
    ST -- yes --> TH{"Kept by the 10 × 10 × 5 m ellipsoid thinning?<br/>(greedy by score before warnings + 0.3 × height against the local top)"}
    TH -- no --> X
    TH -- yes --> H["Hazards → warnings, each × 0.7:<br/>wire in sector, structure ≤ 5 m, road at anchor / below,<br/>building below, false rim, ground hazard,<br/>protected area, climbing restriction"]

    H --> SC["Score = (0.4 takeoff + 0.3 anchor confidence + 0.3 sector)<br/>× 0.7 per warning; takeoff = 1 − t_best/allow<br/>confidence = type × rock signal × data quality"]
    SC --> OK(("ANCHOR"))
```

1. **Candidates.** A candidate comes from a cell or from OSM, and has a type.
   The rig height: rock types (`_ROCK_TYPES`) at the DSM, `h_A` = CHM; the others
   `h_A` = max(1.5 m, CHM / 4) (CHM = DSM − DTM at the candidate's cell, 0 where there is no DSM;
   the prefilter uses the higher of the two).
2. **Prefilter (fast, safe).** Some surface cell within the march (30 m) must lie
   at least 0.3 m below the rig point. If not, the level line touches the
   surface in every direction, so the point is dropped before the costly tests.
3. **Ray march (cached).** In each of 32 directions out to 30 m, the march keeps
   per distance bin the highest surface and the highest park-line blocker above
   the anchor's ground, and where the level line at the rig height touches the
   surface (comes within 0.3 m, `CLEAR_MIN`; not tested within the anchor's own
   crown, `CROWN_R` = 3 m).
4. **Take-off and heat (the core, live).** The fall rules come from the line
   rules: the need is 2 × leash + the walker's sag, or the Max drop, for a level
   line of the anchor length `L`. The take-off distance `t` of a direction is where
   the level line starts to pass the fall test for good, out to `L/2` (5–30 m).
   A direction passes when `t` ≤ `allow` = min(Unwalkable ends, 0.45 `L`). A soft ramp turns `t` into a
   heat value from 0 to 1 per cell; 1 means the cell passes every rule.
   A park-line blocker counts where the fall test fails over it. Rock tags and
   the anchor's own feature never block.
5. **Open sector.** At least one direction must remain. The largest run of
   passing directions is the open sector (score, hazards). The pair step uses
   the take-off of each direction (`t_dirs`).
6. **Standing test.** The rigger needs walkable ground within 3 m.
7. **Hazards, score, thinning.** Hazards add warnings and lower the score.
   Thinning: no two kept rig points within one 10 × 10 × 5 m ellipsoid, greedy by the score + 0.3 × its height against the local top.
   The lines are clustered (section 9).

| Anchor type | Source | `h_A` | Confidence | Standing test |
|---|---|---|---|---|
| Climbing route top | OSM | DSM (CHM) | 1.0 | yes |
| Tree | OSM | max(1.5 m, CHM/4) | 0.8 | no |
| Cliff | OSM, each 2 m block it crosses | DSM (CHM) | 0.6 (× 0.5 if the OSM drop side differs from the DEM sector) | yes |
| Guard rail | OSM, each 2 m block it crosses | max(1.5 m, CHM/4) | 0.6 | no |
| Rock surface | DEM + rock signal, walkable ground within 3 m | DSM (CHM) | 0.4 | no |
| Rock wall | DEM + rock signal, no walkable ground within 3 m: bolts in the face, rope access | DSM (CHM) | 0.4 | no |
| Forest | DSM canopy (CHM ≥ 5 m, not built); OSM forest where there is no DSM | max(1.5 m, CHM/4) | 0.3 | no |

## 2. The anchor test

### Inputs

| Symbol | Meaning | Default |
|---|---|---|
| `h_A` | Rig height: rock types at the DSM (CHM); the others max(`RIG_BASE`, `RIG_CHM` × CHM) (CHM = DSM − DTM at the anchor, 0 where there is no DSM). No UI field | rock: CHM; else max(1.5 m, CHM/4) |
| leash | Leash length (`main.LEASH_M`, `leash_m`; no UI field) | 2 m |
| Max drop | Safety limits' Max drop (`max_drop_m`): a fixed need in place of 2 × leash + 1.2 × sag | empty |
| sag | The walker's mid-span sag on a line of length `L` (`isa_sag`: Sag % × `L`, or the backup's loaded sag; section 9) | from the Rig section |
| `L` | The L = max(min, min(max, Unwalkable ends)) of the range | Highline 100–400 m: 250 m |
| Unwalkable ends | `fail_m` (`FAIL_M`): the length of a line, at its ends, where the fall test may fail (both ends together), at most `FAIL_CAP` = 50 % of the line (`fail_allow`) | 20 m |

### Conditions

A point `p` is an anchor when:

1. An anchor type is present (section 4). The rig height is
   `h_A(p)` = max(1.5 m, CHM(p) / 4).
2. At least one direction `θ` passes the **take-off test** below. `S` is the
   top surface (section 5), the DSM.

The anchor's line is **level** at the rig height: the mean of the signed tilt
range, because an anchor is as often the upper end as the lower end. The fall
rules (`fall_rules()` → `Fall(need0, smid, L, allow, x_end)`) come from the line
rules, for a line of the anchor length `L`:

```
need(x)  = need0 + smid · 4 (x/L)(1 − x/L)      need0 = 2 · leash + 1.2 · sag (SAG_K), smid = 0
                                                or need0 = Max drop, smid = 0
x_end    = clip(max(L/2, 2 fail_m), 5 m, 30 m)                (X_END_MIN, MARCH_M)
allow    = Unwalkable ends                            (the anchor stage: exactly fail_m, whatever L; find_pairs caps it: fail_allow = min(Unwalkable ends, 0.5 L))

tilt: the anchor's line is not level but rises away from the anchor at the Line tilt maximum
(`Fall.tilt` = tan(`max_slope`), sent with the heat and view requests): the free height at distance x
is h_A + x·tilt − S. The best case; `find_pairs` checks the real chord. Each bin counts the line at its start.

which sag: the anchor test always uses the MAIN's sag (no backup). A line's fall test (find_pairs, /isa)
uses the main's sag in its two fail zones (t < allow, t > L − allow) and, between them, the larger of
the main's and the backup's loaded sag (`isa_sag` with `backup`; the UI sends it with Backup weight > 0).

free(s)  = z(p) + h_A(p) − S(p + s·u_θ)         the level line's height over the surface
touch(θ) = the first s with free(s) < 0.3 m     (s beyond the own crown), or the wire corridor, or the grid's edge
t(θ)     = the smallest t with free(s) ≥ need(s) for all t ≤ s ≤ x_end
           (inf if touch(θ) < x_end, or if the fall test fails over a park-line blocker before x_end)
pass(θ)  ⇔ t(θ) ≤ allow
```

`t` is the **take-off distance**: from there on, the line has room for a fall
under it. A line's passing part always holds its midpoint (`allow` ≤ 50 % of L),
so an anchor needs to pass only out to half the anchor length L. The march tests
distance bins, not single metres (section 10): `t` is the start of a bin, a
bin passes when its highest surface is `need` (at the bin's far end) below
the line, and every bin that starts before `x_end` is tested.

Examples (leash 1.5 m, Unwalkable ends 30 m; the anchor stage uses the anchor length L and `allow` = Unwalkable ends):

- Lines of 100–400 m, Unwalkable ends 30 m: `L` = 100 m, `allow` = min(30, 50) = 30 m, `x_end` = 30 m (the march's end).
  The line must pass in the bin 25–30 m, thus the take-off is at 25 m at the latest.
- Lines of 15–50 m: `L` = 30 m, `allow` = min(30, 15) = 15 m, `x_end` = 30 m.
- Unwalkable ends 10 m, 100–400 m: `allow` = 10 m, `x_end` = 20 m: pass from 10 m out, in every bin up to the bin 15–20 m.
- `find_pairs` caps the fail zones of a real line, together, at min(Unwalkable ends, 0.5 L): a 15 m line may fail 7.5 m in all.

The line must stay at least 0.3 m (`CLEAR_MIN`) above the surface the whole way
out to `x_end`: a touch ends the direction. A crown or roof higher than the rig
point thus blocks.

The directions that pass form the **open sector** of the anchor. The take-off
distance of each direction (`t_dirs`) goes to the pair step.

**The anchor is not an obstacle to itself.** Within its own crown the surface
is not tested: `CROWN_R` = 3 m for every anchor, `max(CROWN_R, CHM / 4)` for a
tree or forest anchor. A bolt (`h_A` = 1.5 m on bare rock) thus needs a surface
at least 0.3 m below its rig point from 3 m out.

### Surface: DSM or DTM

`S` is **always the DSM** for now (`AnchorParams.surface`); the 3D button's DSM/DTM only switches the 3D map. The code still takes both:

- **DSM** (`dsm_surface()`): the PAT first-return surface on the 1 m grid (2 × 2
  maximum of the 0.5 m sheets), never below the DTM, the DTM where a sheet is
  missing. Trees and roofs are obstacles: the take-off is measured over the
  tree tops.
- **DTM**: bare ground, as before.

Only the take-off test and the line step read `S`; the rig point, the
slopes, the rock signal, the reach height and the ground under park-line
blockers read the DTM. The surface is part of the tile key (a new march).

**The anchor is not an obstacle to itself:** within a radius of the anchor, the
surface is not tested (`sprof` holds no value there, and there is no touch). The radius is `CROWN_R` = 3 m for every
anchor; for a tree or forest anchor, `max(CROWN_R, CHM / 4)`
(a 30 m tree: 7.5 m). The rig point at max(1.5 m, a quarter of the tree's height sits inside its crown,
so a fixed 3 m let a big tree block itself. A neighbour's crown beyond that
counts, if its top is above the rig point.

Effect (Ponte Alto tile, measured with the earlier fixed-drop rule, D 15 m, sling 2 m): forest anchors 664 (DTM) → 67
(DSM), green heat cells 1446 → 129. Under the DSM, a forest cell faces open space
only at canopy gaps and edges. The DSM cannot see the space under crowns, so it
is conservative for lines rigged below them; `dsm_last` (last return) may be a
middle ground (open item).

### Heat

Each candidate cell also gets a heat value from 0 to 1: how near it comes to
an anchor. For each direction:

```
dir     = clip(2 − t / allow, 0, 1)     1 up to allow, 0 at twice it (t = inf: 0)
heat    = max over the directions of dir × standing_t
standing_t = 1 below 40° (walkable ground within 3 m), falling to 0 at 50°
             (trees, forest, guard rails and rock: always 1)
```

Heat 1 means every rule passes (with walkable ground below 40°), and only
those cells become anchor points. The map shows the rest from red (far)
through yellow to green, so near misses are visible: an anchor that takes off
a little too late. A direction that touches the surface or meets a blocker
before `x_end` gives no heat. The heat depends on the fall rules, so the heat
tiles take them too (section 10).

The take-off test is valid only for each direction. Do not apply it to the full circle: a
rim almost always has higher ground behind it, so a full-circle test deletes
good anchors.

### Park-line blockers on the take-off

A direction also passes only if the legacy park-line rules (`geometry.check_los`,
`feature_map.csv`, landuse raster) let it through, as if the stretch out to
`x_end` were a park line in 2D:

| Zone | Extent along the direction | Width | Blocked by |
|---|---|---|---|
| Line strip | 0.5 m to `x_end` | ±0.25 m | `los=False` tags, other anchors' trunks |
| Corridor | corridor half-width `c` to `x_end` | ±`c` | tags with `buffer=False` too |
| Landuse | the class itself from 0.5 m, its band from r√2 (r = `c` rounded up, at least 1 m: a square window), to `x_end` | ±r | raster `urban`, `industrial`, `quarry`, `arable`, `permanent_crops` |
| Aerial ways | 0.5 m to `x_end` | ±11 m (`WIRE_HALF_M`: the aerial corridor, 22 m wide) | the overlay's aerial ways (`roles` "wire": `power=line\|minor_line\|cable`, `aerialway=*`, `telecom=line`, `communication=line`, `trolley_wire=yes`, overhead pipes and goods conveyors). A wire hangs in the air, so it **blocks at any depth** below the rig point: the march stops there (`touch`). The wire itself (+0.5 m) from 0.5 m, its band from 11 m. Not yet checked along a line (`find_pairs`) |

**Nothing behind the anchor blocks:** each band (corridor, landuse, aerial
corridor) is tested only from its own half-width on, so a blocker behind the
anchor (with respect to the direction) is never in it. The blocker itself is
tested from 0.5 m. Limit: a band blocker beside the first half-width ahead
counts only if the ray crosses it.

**No anchor under a wire:** a cell within 0.5 m of an aerial way (its whole
line, not only its nodes) is out: no heat, no
anchor. An anchor near a wire keeps the directions that go away from it; the
rule above blocks the directions that enter the 11 m corridor before `x_end`.

`c` is the Where card's "Corridor" / 2, as in `/spots`.

**A blocker counts only where the fall test fails over it:** where the ground
under it is less than `need(x)` below the rig point. Deeper, the line passes
high over it (a road 30 m below a rim does not block; a path at the rim does).
The cached march stores, per direction and distance bin, the highest blocker as
its ground height above `z(p)` (`bprof`); `takeoff()` then blocks the direction
when `h_A − bprof < need` in a bin that starts before `x_end`, so the fall
rules stay live. A blocker does not end a direction's march.

Exceptions:

- **Rock is not a blocker here:** `natural=bare_rock|rock|stone|arete|scree|earth_bank|blockfield`
  and all `geological=*`. Rock under a highline is normal.
- **The anchor's own feature never blocks it:** its own trunk (OSM tree) or its
  own way (guard rail, tree row).

As in the legacy finder, an anchor that stands on a blocking landuse class is
dropped. The drop comes before the march: in a 2 × 2 m lattice block, only the
cells off blocking landuse compete for the highest one, and a candidate on
blocking landuse is out with the prefilter. Ponte Alto, 1 km²: 388 → 365 anchors, +1 s.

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
| Climbing route top | OSM `climbing=route_top`; `climbing=crag` with `climbing:bolted=yes` | DSM (CHM) | Highest: bolts likely |
| Tree | OSM `natural=tree` (node), `natural=tree_row`. Reject `circumference` < 60 cm or `height` < 8 m when tagged | max(1.5 m, CHM/4) (no DSM: 1.5 m; the `height` tag is not used) | High |
| Forest area | Where the DSM exists: the **canopy**, cells where CHM = DSM − DTM ≥ 5 m (`CANOPY_M`), outside OSM buildings, built-up landuse, structures and bridges + 2 m (they have a height too). A lone tree is canopy too, so it is a candidate without OSM. Where there is no DSM sheet: OSM `natural=wood` / `landuse=forest` or the landuse raster "forest". Not rock. The take-off test (DSM) then keeps the trees at the vegetation edge that face open space | max(1.5 m, CHM/4) | Low |
| Cliff | OSM `natural=cliff` way, a point in each 2 m lattice block it crosses (`_per_block()`). **The drop is on the right of the way direction**: this gives an independent check of the DEM sector | DSM (CHM) | Medium |
| Rock surface (bolts) | Rock signal ≥ 0.5 (no slope limit at the point: a 5 × 5 m smoothed slope kept the anchors 2–3 m back from a vertical lip). Rock wins over the forest estimate on the same cell | DSM (CHM) | Low–medium |
| Rock wall (bolts, rope access) | A rock-surface cell with no walkable ground within 3 m: a point in the face. Rock walls are good anchors in the middle too, not only at the top, so rock skips the standing test; the rigger works from a rope. Arco, 1 km²: 657 wall anchors, 31 wall-to-wall lines | DSM (CHM) | Low–medium |
| Guard rail | OSM `barrier=guard_rail` way, a point in each 2 m lattice block it crosses (OSM has no post positions; posts are 1–4 m apart, so one is within ~1.5 m). Take the drop side from the DEM test, not from the tag direction | max(1.5 m, CHM/4) | Medium. Always warns "road at anchor" |

**Rock signal** (0 to 1). Each term alone is weak; combine them:

- OSM `natural=cliff`, `natural=bare_rock`, `climbing=*`
- Landuse raster class "bare"
- Slope > 50° over more than about 85 m² (half of a 13 × 13 m window)

(An altitude term, above 2150 m, was removed: the height above sea level says
nothing about the rock at one point.)

Measured on 8 cached LiDAR areas (Lagorai, Marmolada, Sella, Fassa, Arco,
Valle dei Laghi), with OSM rock, grass and forest as labels:

- **Altitude (removed term, kept as a measurement):** the forest reaches 2140–2180 m (99th percentile) in all four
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

(Historic, from the old edge test, when bolts rigged at 0 m: the clean test then
needed every sample within `W` = 8 m to be at or below the anchor's own ground,
so LiDAR noise and rough rock could block a direction. Going from 1 m to 0 m
lost 3 of 18 rock anchors at Arco and 2 of 5 at Ponte Alto, 1 km² each. Rock
rigs at the DSM again now, without the edge test: a rock anchor away from the drop touches its own
ground past the 3 m crown, so the rock anchors sit at the rim or in the face.)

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
| Wire or lift in the open sector | `power=line|minor_line|cable`, `aerialway=*` | Within 30 m (`MARCH_M`) in the sector, 2D for v1 |
| Mast, tower, cross, bridge as anchor | `man_made=mast|tower|cross|bridge`, `power=tower|pole` | Never an anchor type; warn if within 5 m |
| Road or railway at the anchor or below the sector | `highway=*`, `railway=*` | Within 30 m in the sector, or within 5 m of the anchor |
| Building below | `building=*`, `landuse=residential|industrial|commercial` | Within 30 m in the sector |
| False rim | `landuse=quarry`, `barrier=retaining_wall` | At the anchor |
| Ground hazard | `hazard=landslide`, `geological=landslide` (most `hazard=*` values are road signs: select them) | At the anchor |
| Protected area or climbing restriction | `boundary=protected_area`, `leisure=nature_reserve`, `boundary=national_park`, `climbing:restriction=yes|partly` (+ `:time_description`) | At the anchor. Show the tag text |
| Water below | `waterway=*`, `natural=water` | Information only |

## 7. Pipeline

1. **Grid.** Warp the DEM sources onto a 1 m grid in EPSG:25832 (the PAT grid),
   padded by `MARCH_PAD` = ceil(30 + 5) = 35 m. Build it from the 0.5 m sheets with a 2 × 2
   **maximum**: higher ground is the safe side. Fill the cells
   that are not LiDAR from a Mapterhorn mosaic (zoom 15), and mark them.
   A candidate with a DEM gap within 30 m is dropped.
2. **Prefilter.** Keep `p` only if `z(p) + h_A(p) − 0.3 m − min S(q) ≥ 0`, the
   minimum over a square of half-side 34 m (`MARCH_M` + 2: it holds every cell
   that the bilinear samples of the march read). Some cell within reach of the
   march must lie that low. This is safe: if it fails, the level line touches
   the surface in every direction, so no direction can pass and the cell can
   give no heat. Use a separable min filter (`sliding_window_view`). The square
   holds the disc, so its minimum is lower or equal and the test stays safe.
3. **Top surface `S`** (section 5): the DSM.
4. **Anchor types and `h_A`** for the survivors (section 4), on a 2 m lattice
   of cells. **Each lattice cell goes to the highest DTM cell of its 2 × 2 m
   block** (`highest()`), and is classified and prefiltered there: the rig point
   sits on the rim top, not down the face. Add the points of OSM trees, and the
   points of OSM cliffs, tree rows and guard rails: one in each 2 m lattice
   block the line crosses (its first point there, sampled every 0.5 m),
   as the rock and forest cells. OSM cliff points
   and climbing route tops go to the highest cell within ±1 m (OSM lines are
   often drawn a metre or two off the rim); trees and guard rails stay where
   they are. These points must also pass the prefilter.
5. **Ray march.** `N_DIRS` = 32 directions out to `MARCH_M` = 30 m: 0.5 m steps
   to 16 m (thin blockers), 1 m after. The surface `S` (bilinear) at 1 m steps,
   the park-line blockers at every step. Per direction and distance bin
   (`BINS`: far ends 2, 5, 10, 15, 20, 25, 30 m; `BIN0`: the bin starts) the
   march keeps `sprof`, the highest rise of `S` above `z(p)` (not within the own
   crown), and `bprof`, the highest blocker's ground above `z(p)`. A direction
   stops where the level line at the rig height comes within 0.3 m of `S`,
   enters an aerial corridor or leaves the grid (`touch`); the bins from there
   on are +inf. A blocker does not stop it. The candidates are vectors, so each
   step is one numpy lookup for all of them.
   The blockers are rasters (one bit raster, read by flat index): the line
   strip blockers buffered by 0.25 m, the corridor blockers buffered by `c`,
   and the landuse mask. Features an anchor can own (its trunk, its guard rail)
   are in separate id rasters, so it can skip its own. The corridor is a disc
   of radius `c` around each sample from `c` on (close to the legacy
   rectangle).
   After the march, a candidate is kept only if some direction is free
   (`touch`) out to `X_END_MIN` = 5 m and its standing term is above 0.
   Then (`evaluate()`) the take-off per direction, the heat (section 2) per
   cell, the open sector (the largest circular run of passing directions) and
   the best take-off per anchor.
6. **Standing test.** Walkable ground (smoothed slope < 40°) within 3 m of the
   anchor, where the rigger stands. Not the slope at the point: at a rim the
   5 × 5 m window holds the face, and that rule removed almost every rock
   anchor (Arco: cliff points 66 → 1). Trees, forest, guard rails and rock
   skip the test: rock with no walkable ground is a `rock_wall` anchor
   (bolts in the face, rope access).
7. **Points: ellipsoid thinning.** Three steps: heat (every candidate) →
   points (this step) → lines (section 9, only between the points).
   Each kept rig point (ground + `h_A`) owns an ellipsoid of `THIN_H` × `THIN_H` ×
   `THIN_V` = 10 × 10 × 5 m (diameters), and no two of them overlap: two kept centres
   satisfy (d / 10)² + (dz / 5)² ≥ 1 (`thin_ellipsoid()`, a cKDTree with the height
   scaled × 2). Greedy, best first, by the **pick score** = the score before the
   warnings (section 8: take-off, confidence, sector span) + 0.3 × `top` (`TOP_W`),
   `top` = 1 at the highest rig point inside the point's own exclusion ellipsoid,
   falling to 0 at 1 m below it (`TOP_M`). Height wins over the score's noise between
   neighbour cells (about 0.01–0.03); a much better take-off or span still beats a few
   centimetres. A steep face keeps a point every 5 m of height (a rock face holds
   100 m of height in a few metres of plan); flat ground about one per 140 m² (random
   packing of 10 m discs). Every kept point is a line end. Per tile (cached, the same
   points in every view): two points on the two sides of a tile edge can both stay.
   Once, before the hazards: their queries cost the most. The shown score is the
   anchor score (`top` is only relative to the neighbours). `analyse()` keeps one
   point per plan block of 2 × the corridor half-width instead (`best_per_block()`).
   Before (5 × 5 m blocks + 5 m height bands as line ends): one 800 × 900 m view on a
   rock face (100–400 m, ≤ 5°) 9,848 → 15,198 line ends, the view 16 s → 27 s; the
   face's block at 45.8594, 10.9818 ends 1 → 40 lines.
   One real 0.02° cell (50–310 m, ≤ 5°, ISA): 5 m blocks 5,954 points, 63 lines;
   4 m 7,781 / 57; 2.5 m 15,022 / 265. Tried before: the greedy highest within
   3 m 6,465 / 48, the best score within 3 m 5,785 / 46, the front edge only 814 / 2.

   The blocks divide the 500 m tiles, so a tile edge is a block edge. The map draws the kept anchors as points (from zoom 13). The radius is applied in `evaluate()`, so it needs no new march.
8. **Hazards** (section 6), access and the final **score** (section 8), for the
   kept points only: these queries cost the most.

### Traps

- **Coarse DEM:** a coarse cell is wider than the first bins of the march.
  Outside LiDAR, results are hints.
- **Overhangs and vertical walls:** the DEM smooths them, so the take-off comes
  too late. The test misses some anchors but does not invent them.
- **Removed objects:** the DTM removes bridges, buildings and dams, so a road on
  a bridge looks like a rim. `S` (bridge deck) and the hazard warnings cover it.

## 8. Score

| Term | Weight |
|---|---|
| Take-off `1 − t_best / allow` (`t_best`: the best direction's take-off distance), limited to 0–1 | 0.4 |
| Anchor confidence: the type (section 4) × the rock signal (rock types) × 0.3 on the coarse DEM × 0.5 if the OSM cliff faces elsewhere | 0.3 |
| Open sector width / 180°, at most 1 | 0.3 |

There is no access term: the reach filter (section 10) already keeps only the
anchors near a path. The rock signal and the data quality are part of the
confidence: they say how much to trust the point.

Each warning multiplies the score by 0.7. Show the terms next to the score.

The height is not a score term: it enters the pick within each block (step 7).

## 9. Lines between anchors (pair step)

`find_pairs()` in `backend/anchors.py`. The line is the straight chord between
the two rig points (the sag enters only through the fall test, rule 5) `a = z_A + h_A` and `b = z_B + h_B`. A pair
A → B with length `L` passes when:

1. `L_min ≤ L ≤ L_max` (the length slider);
2. the line's angle `atan(|b − a| / L)` is in the Filters' Min slope … Max slope;
3. **the take-offs fit**: `t_A(toward B) + t_B(toward A) ≤ min(fail_m, 0.5 L)`, from
   a lower bound of each anchor's take-off per direction (`t_dirs`,
   `takeoff(bound=True)`): the start of the last failing bin, also where the
   line has not taken off by `x_end` (a real line can take off past `MARCH_M`);
   inf only for a touch or a blocker. Each end takes the least of the nearest
   ray and its two neighbours: a line runs up to half a ray step off its
   nearest ray (3 m at 30 m). This is still approximate (the anchor stage's
   shortest length and level line). On 16 real tiles it drops 2.6 % of the
   30–100 m lines and 7.6 % of the 100–400 m lines (the take-off itself, not
   a bound, dropped 18 % and 50 %), and makes `find_pairs` 5–8× faster
   (100–400 m: 8.5 s against 64 s). It replaces the old sector test;
4. the chord stays at least 0.3 m (`CLEAR_MIN`) above the surface everywhere
   outside each anchor's own crown (`_crown`: `max(3 m, h_A − 1.5 m)` for a tree
   or forest, else 3 m). A touch rejects the line:

```
chord(t) − surface(t) ≥ 0.3 m   for crown_A < t < L − crown_B,   chord(t) = a + (b − a) · t / L
```

5. the **fall test** along the whole chord (1 m samples), which may fail **only
   at the ends**. It gives room for a leash fall into
   the backup, `H > 2 L_leash + S`, with a fixed 1.5 m leash (`main.LEASH_M`, no
   UI field). The sag counts once: this is looser than the ISA's
   `H > 2 (L_leash + S)` (ISA, ["Midlines – low highlines"](https://slacklineinternational.org/wp-content/uploads/2015/11/Midlines-low_highlines_ISA_2015.11.05_en_v5.pdf), 2015), which doubles a
   backup's large sag. `GET /isa` also reports the ISA's own test with a 1.5 m
   leash (`isa_std_need_m`, `isa_std_ok`); the detail panel warns "Not ISA" when
   a line fails it. The finder's lines carry the same test as `isa_std_ok`
   (straight under the line, the same fail zones rule, not a filter); the map
   tooltip warns "Not ISA" too.
   `S` is the walker's sag below the chord, from the Rig values (`catenary.py`,
   the same model as the UI; `isa_sag()`), scaled from mid-span as a point load
   on a taut line:

```
free(t) = chord(t) − surface(t)
need(t) = 2 · leash + 1.2 · sag_mid · 4 t (L − t) / L²      (or the Max drop)
fail(t) ⇔ free(t) < need(t)   (or the cylinder of step 6 is not clear)
s_A = the end of the last fail before L/2,  s_B = L − the first fail after L/2
pass ⇔ s_A + s_B ≤ min(fail_m, 0.5 L)
```

   `fail_m` is the Where card's Unwalkable ends (m, default `FAIL_M` = 30 m, both ends together,
   capped at `FAIL_CAP` = 50 % of `L` (`fail_allow`). Since the cap is < 50 %, the passing part
   always holds the midpoint, so the fail zones `s_A` and `s_B` are at the
   ends only. Inside them only step 4 applies (the chord above the surface).

   `S` is the backup's sag while it holds the walker (the ISA's "sag in the
   backup whilst loaded"): the main failed, the walker hangs on the backup.
   The UI sends the Sag % (the walker's mid-span sag on the main as a % of the
   span, Rig section). With no
   backup (Backup weight 0), `S = sag % × L`, no solve. With a backup, the UI
   also sends `backup`, the elongation table, the weight per metre (main +
   backup), the walker and the bounce factor (`dyn_factor`, 2), and
   `backup_sag()` solves `S`:
   - the main's pre-tension for the Sag %, then its natural length `L0`;
   - the backup's natural length: the main's stretched length under the
     walker's bounce (walker × 2 at mid-span, `solve_loaded(arc=True)`) +
     1 % of `L0` (`BACKUP_SLACK`). Thus the backup takes no load while walking.
     It is about 3.3–3.7 % longer than `L0` for 50–400 m at 5 % sag (Static);
   - the backup as one line: that natural length, the main + backup weight
     spread over it, the main's stiffness (with its elongation table), the
     walker at mid-span (`catenary.solve_loaded`);
   - solved level, once per 1 m of chord, then divided by cos(tilt) (about 1 %
     off at 15°); where the solver fails, the V of the backup's length;
   - never less than the main's sag. Without `sag_pct` the Rig values (the webbing's stiffness, weight per
   metre with the backup, pre-tension, walker) give `S` by the catenary. `GET /isa`
   runs the same test on one line, the selected or a line by hand, over the DSM,
   and reports it even when it fails (`main._isa_verdict`): the same fail zones
   rule with `fail_m` (m, default 10), the touch test outside each end's
   own crown (`max(3 m, rig − 1.5 m)` = `max(3 m, CHM / 4)`, as `_crown`), no
   sideways cylinder. It returns `isa_need_m`,
   `isa_free_m` (the least free height on the passing part), `isa_ok`,
   `isa_surface` (`dsm`, or `ground` where no DSM sheet is cached) and
   `isa_fail_m` ([at A, at B]); without a Max drop also `isa_std_need_m` and
   `isa_std_ok`. A finder line's ends are at its anchors' rig points
   (`top_a_m`, `top_b_m`); a hand line's ends at the ground + the rig height.

   **Max drop** (Safety limits, `max_drop_m`): the walker's max drop below the
   line. Empty (the default, placeholder `2L+S`): the formula above. A number
   replaces the formula with that fixed height: `chord(t) − S(t) ≥ max drop`.

6. as part of the fall test, **no ground in the corridor**: no DEM point (`S`)
   inside the cylinder of radius `need(t)` around the line (the value of step 5:
   `2 leash + 1.2 sag(t)`, `2L + S` at mid-span, or the Max drop). At a sideways
   offset `y`, the surface must stay below the chord by `need · √(1 − (y/need)²)`:
   straight down that is step 5; at the cylinder's side (`y = need`) the surface
   must only stay below the line. Sampled every 1 m along the line at `y` = 0,
   ±¼, ±½, ±¾ and ±1 × need. Thus a wall or ridge beside the line also stops it.
   A sample where the cylinder is not clear fails as in step 5: it may lie
   only in the fail zones at the ends.

```
chord(t) − S(t + y·n) ≥ need(t) · √(1 − (y / need(t))²)   for |y| ≤ need(t),   n ⟂ the line
```

The view gives each line's fail zones as `s_a_m` and `s_b_m`; the map tooltip
shows them. The anchor test and the line test use the same fall rule: the
anchor stage is a fast, approximate version of it (shortest length, level line,
distance bins), and the pair prefilter (rule 3) joins the two take-offs.

**Funnel**, cheapest first; every step is numpy over arrays of pairs:

| Step | Ponte Alto 1 km², 20–80 m, any angle |
|---|---|
| All pairs `i < j` in the length range (chunked distance matrix) | 143,493 |
| Take-offs fit (rule 3; then: facing sectors) and angle in range | 10,753 |
| `COARSE_N` = 8 stations evenly on [`a`, L − `a`], `a` = min(`fail_m`, 0.5 L), (a safe reject) | 6,359 |
| Every 1 m on the whole line (final: the fail zones, the touches) | 6,293 |

(Historic counts, measured with the old sector test and inner part, before the
corridor check and the edge angle.) Both steps run the **same check** (`room()`
in `find_pairs`): the line's height above the surface and the corridor (centre
and 8 points across, step 6), with the full `need(t)`, and the touch test. No
fail zone reaches the 8 stations, so any fail or touch there rejects the line:
a safe reject that drops most failing lines before the 1 m step. The 1 m step runs
in chunks of lines (`FINE_CHUNK` = 400,000 samples) to bound the memory. The
bilinear sampler reads the 4 cells through one flat index (same values as 2D
indexing, ~30 % faster); `prepare()`'s march uses it too. Synthetic gorge, 508
anchors, 50–300 m, with the ISA test (historic, old rule): 52,276 facing pairs → 22,538 after the 8
stations → 21,684 lines in ~1.9 s (6.2 s when the 8 stations tested only the
centre against the least need).

The whole pair step (Ponte Alto, old rule, before the corridor check) took under 0.5 s. Each line keeps its length, angle, the
minimum clearance outside the own crowns, the fail zones `s_A`, `s_B`, the
75 % height `h_q`, `isa_std_ok`, the two anchor types, the joined warnings,
and a score (the mean of the two anchor scores).

**Clusters instead of thinning** (`cluster_lines`, `CLUSTER_H` = 20 m, `CLUSTER_V` = 10 m, semi-axes of an ellipsoid). The anchors that end a line are
clustered by single linkage on their rig points (an anchor with no line links nothing): if any two anchors of two clusters lie
within one ellipsoid of semi-axes 20 m (plan) and 10 m (height), (d / 20)² + (dz / 10)² ≤ 1, the clusters merge (chains link, so a row of
anchors along an edge is one cluster). Each anchor is in one cluster, but the hulls are drawn in the plan: a cluster over
another one more than 10 m lower (a rim over a face) can overlap it on the map. Of all the lines between two clusters, one is shown: the line with
the highest 75th percentile of its height over the surface `S`, 1 m samples on the whole line (`h_q` of
`find_pairs`, `H_PCT` = 0.75, nearest rank: the low ends over the rims and the ledges count less than in a mean). Thus the shown line has the most room under most of it, whatever its length.
The line is a real line between two real anchors that passed every test; the score has no effect. The lines inside one cluster
are one more group: its clearest line shows too (a chain can join both ends of a long line).

The chains use the anchors of the lines from `CHAIN_MIN_M` = 10 m up (the start of the Highline scale), not only those
in the length range: `view` runs `find_pairs` from min(min length, 10 m) and keeps the lines in the range for the map. Thus the
min length does not change the clusters: a lower min only adds lines to a pair of clusters, or a clearer line of the same pair
takes the place of the shown one. (With the range's own anchors, a lower min added anchors that filled the gaps of a chain; two
clusters merged and their lines hid each other: 3 of 58 lines at min 100 m went hidden at min 50 m.) Measured on 2.5 × 2 km
(max 400 m): 55 lines shown at min 100 m, 78 at 50 m, 82 at 25 m, no line hidden with no line within 20 m of its ends; the view
took 4.8 s instead of 4.0 s (the work of a min of 10 m). The max length still changes the clusters.

The map draws the outline of each cluster at the end of a line (`cluster_outline`): a disc of `HULL_PAD_M` = 3 m round each anchor and a ribbon of that half-width along the minimum spanning tree of the cluster's links, so it follows the chains and is not convex, then smoothed (a closing of `HULL_SMOOTH_M` = 8 m, an opening of 0.8 × `HULL_PAD_M`, so no bumps or spikes); none for
a single anchor (`hulls` in the `/anchors/view` result, layers `anchor-hulls` and `anchor-hulls-outline`). The view returns the shown line
of each pair of clusters, with `n_lines` (the lines between them) and `ca`, `cb` (its clusters' keys, the hulls' `id`). A click on a line
opens it and highlights its two hulls; a click on a hull lights the lines of that cluster and dims the others (`DIM_ALPHA`); the same
hull again or a click on nothing clears it. The tooltip says "best of n between these clusters". The lines are drawn as webbing: a flat band with square ends, a white edge and a dashed white stitch (2D; in 3D a flat ribbon, horizontal across the line, 1.2 m wide and 1.8 m with its edge, times the line's width factor, never under 2.8 px wide; hidden where the terrain covers it, no ghost; no stitch). A shown line is thicker with n: width × min(4, 1 + 0.6 ln n), in 2D and 3D; expanded, all lines are plain. The anchors stay as points. A cluster cut by the view's margin
(at most 300 m) may pick another line in the next view, and the UI shows both.

## 10. Tiles, API and UI

### Cached march, live rules

`prepare()` does the costly part once: candidates, rock signal, standing slope,
blockers, and the ray march **measured from each candidate's own ground**:

```
hc(p)          = max(1.5, CHM / 4)                       per candidate
sprof(p, θ, k) = highest rise of S above z(p) in bin k (not within the own crown)     float16
bprof(p, θ, k) = highest park-line blocker in bin k, its ground above z(p)              float16
touch(p, θ)    = where the level line at hc first comes within CLEAR_MIN of S, enters
                 an aerial corridor or leaves the grid (0 under a wire); the
                 bins from there on are +inf
```

The bins: `BINS` = far ends 2, 5, 10, 15, 20, 25, 30 m; `BIN0` = their starts.
`prepare()` takes no rule parameter but the corridor and the reach (the scan
settings). `evaluate(k_, fall)` then applies any fall rules with arithmetic
only (`takeoff(k_, fall)`):

```
need(k)  = fall.need0 + fall.smid · 4 x (1 − x),   x = min(BINS[k] / fall.L, 1)
ok(k)    = hc − sprof(k) ≥ need(k)   or   BIN0[k] ≥ fall.x_end
t        = BIN0 of the first bin from which every bin passes ok
t        = inf   if touch < fall.x_end,  or hc − bprof(k) < need(k) for a bin with BIN0[k] < fall.x_end
pass     ⇔ t ≤ fall.allow
```

The prefilter and the prunes are safe for any fall rules: the prefilter (section
7, step 2) needs some surface cell within 34 m at least `CLEAR_MIN` below the
rig point, and after the march a candidate is kept only if some direction is
free (`touch`) out to `X_END_MIN` = 5 m (the shortest `x_end`; 0 under a
wire), and its standing term can be above 0. The others can never
give heat or an anchor, so they are dropped before the reach query (the most
costly step left). `analyse()` = `evaluate(prepare(), fall_rules(isa, lengths))`.

Measured on two real tiles (Trentino, DSM, corridor ±1.5 m): prepare 8–10 s per
tile; ~21k candidates kept of ~42–51k; the profile arrays ~23 MB per tile in
memory (about 1.5 × the old edge-test arrays), 1.5–2.6 MB per tile on disk;
evaluate 0.2–0.5 s, heat only ~7 ms per tile (~0.1 s before `takeoff()` computed only the live directions). Anchors: lines of 15–50 m →
648 and 925 anchors (median take-off 4 m and 0 m); lines of 100–400 m → 1503
and 1408 (median take-off 12 m).

Only the corridor and the reach change the march itself, so only they (and the
surface) are part of the tile key. Any fall rules use the same prepared tile.

### Tiles and caches

- **Tile:** 500 m × 500 m in EPSG:25832, aligned with the PAT 0.5 m sheets,
  padded by `MARCH_PAD` = 35 m. `get_tile()` returns it from memory, else from disk,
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
- **Disk cache of prepared tiles:** one gzip pickle per `tile_key(tx, ty,
  clearance, surface, reach)` in `MAPENGINE_CACHE_DIR/anchors/tiles-{fingerprint}/`
  (file `{tx}_{ty}_c{clearance}_{surface}_r{m}_{dz}.pkl.gz`), 1.5–2.6 MB each.
  `fingerprint()` hashes the source of every function on the `prepare()` path
  (and of the geometry, overpass, climbing, infra, landuse and feature_map
  modules), the analysis constants and the data files (`feature_map.csv`,
  `osmlanduse.json`). Any change to them starts a new folder by itself; folders
  of other fingerprints untouched for 7 days are deleted on start. Not covered:
  mapengine (DEM and OSM readers). Tests check that a tile read back evaluates
  exactly as the original, and that a changed constant changes the fingerprint.
- **Memory:** 48 prepared tiles (~23 MB of profile arrays each), 96 `evaluate()`
  results per (tile, `Fall`) (the heat tiles' heat-only results are keyed the same way),
  64 line-step surfaces (`_tile_surface()`: `S` per 500 m tile, 1 MB each; the
  view's line step pastes them into one grid, so a pan reads no DEM again).
- **DSM not on disk yet:** a request for a DSM tile whose DSM sheets are missing
  gets the DTM tile at once. One background worker (`_dsm_worker()`) downloads the
  sheets, the tile nearest the last view first, then prepares the DSM tile. The
  view answer carries `dsm_pending` (tiles shown as DTM); while it is above 0, the
  UI reloads the heat tiles and the view every 15 s. Measured: 5 s for the DTM
  answer (with the block fetch), 105 s for the DSM tile (3 sheets to download).

### Reach filter

An anchor must have **a `highway=*` (road, track, path) at most "From path" m
away whose nearest point is at most "Height diff" m above or below** the
anchor. Every way in that distance counts, not only the nearest: a road at the
foot of the cliff must not hide a path behind the anchor. UI inputs in the Where card's Advanced part, next to the
Corridor, default **500 m and ±50 m** (`REACH_DEFAULT`); the distance is at most
1000 m (`REACH_M`), because OSM is fetched only that far around each block.

- **Applied in `prepare()`** (`near_path()`), right after the viability filter:
  every way within "From path" (spatial index) and the height of its nearest
  point (DEM, deduplicated on a 2 m grid); the candidates with no way that
  passes both limits are dropped,
  so they are in neither the anchors nor the heat. The reach is thus a scan
  setting like the corridor and the surface: it is part of the tile key
  (`tile_key()`, the file name `…_r500_50.pkl.gz`), and a change prepares the
  tiles again. `evaluate()` has no reach code.
- To find paths up to 1 km away, OSM is fetched 1 km around each block.
- Ponte Alto / Arco (paths everywhere, median distance 22–59 m): 1–4 % of the
  anchors removed. The filter matters in remote mountain terrain.

### Warm-up

`GET /anchors/warm?bbox&clearance_m&reach_m&reach_dz` (the scan settings only)
prepares the tiles around a view. The UI no longer calls it: the Search job
prepares the area. The server queues the
uncached tiles within 1 km around the view, nearest to the centre first (at most
40), and 2 background workers prepare them (2 of the 4 preparation slots; the
DSM worker takes a third, so the user's own requests always have one). Each new
view replaces the queue. Measured with one worker: 40 tiles queued, the first in
~10 s (block fetch), then ~1 per second.

### Rule changes

The fall rules are arithmetic on the cached march (the reach is a scan setting,
above): the length range, Unwalkable ends, Max drop, Sag % and the backup rig
(`isaQuery()`). A change gives new heat tiles and reloads the view. The heat
tiles use `evaluate(heat_only=True)`: the take-off and the heat raster,
without the anchors' loop (sector, score, hazards), ~7 ms per 500 m tile:
`takeoff()` computes only the directions free out to `x_end` (2–5 % of them)
and the blockers only where a direction holds one. A z15 heat tile: ~200 ms
with its tiles read from disk, ~60 ms after a rule change, ~18 ms cached. The UI applies the line tilt while typing (after a
400 ms pause, valid values only), the fall rules on `change` (the length range
on its 'set'); the corridor and the reach start a new march of every tile.

### Searched areas, the search job and the server time

The anchor finder works in full only inside the **searched areas**
(`backend/areas.py`, kept in `MAPENGINE_CACHE_DIR/anchors/areas.json`; each
Highline Search adds its area). Outside them the app stays light: `get_tile`
gives cached tiles only (nothing is prepared, so nothing is downloaded and the
DSM worker gets no work) and the warm-up skips those tiles. The 3D terrain
tiles come from the engine server (port 8080), which does not know the areas.
With no area searched, nothing new is computed.

A Highline Search shows the tiles the server has at once and starts one
background job (`backend/prefetch.py`, `POST /anchors/prefetch` with a lon/lat
ring; `GET` gives the progress, `DELETE` stops it; a new job stops the running
one after its tiles in progress): the OSM region extract (`osm_local.setup`) if
not local, then tile by tile, nearest the area's centre first, the tile's PAT
DTM (and DSM) sheets (+ `MARCH_PAD` = 35 m; 8 tiles at a time) and the prepared tile. The
UI redraws the heat, the view and the coverage at most every 10 s while the
job runs. At most 100 km² per job. A sheet that two callers want at the same
time is downloaded once (`mapengine.dem.pat05_sheet`: a lock per sheet, and a
`.part` file per process and thread).

**Server time.** `POST /anchors/data` (the same ring) gives what the area
misses and the time for it: OSM region (3 min), DTM and DSM sheets (4 per
min), tiles to prepare (`TILE_S` = 1.4 s each: 16 tiles in 22 s with 6 processes), as `parts` in minutes. The area bar shows
the total next to the size (Park line: the DTM sheets only, as `/spots` fetches
those), and the breakdown in its drop-down; during a search, the time left and
the tiles ready. **Server data overlay:**
`GET /anchors/coverage/{z}/{x}/{y}.png?clearance_m&reach_m&reach_dz` (from zoom 11)
colours each 500 m tile by `prefetch.cell_state`: ready (prepared for this
corridor, reach and surface), data on the server (sheets on disk), to fetch, or coarse
DEM (outside the PAT extent, or a sheet the PAT server lacks). File checks
only, ~0.1 s a tile.

### Endpoints

Parameters: `AnchorParams` = the scan settings `clearance_m` (default 1.5),
`reach_m`, `reach_dz`, `area`; `FallParams` = the fall rules `leash_m`
(default 2), `max_drop_m`, `fail_m` (m, default 10), `min_m`, `max_m`; and
the Line parameters of `/rig` (`sag_pct`, `backup`…) for the sag. The surface
is always the DSM.

- `GET /anchors/heat/{z}/{x}/{y}.png?{AnchorParams}&{FallParams}&{Line}`: one map tile
  (EPSG:3857, 256 px) of the heat, from the 2 m heat of the UTM tiles it
  touches (reprojected with the maximum), then smoothed: a normalised Gaussian
  (`HEAT_SIGMA_M` = 3 m on the ground, at least 1 px) of the heat over the
  pixels that have one, so the values stay (a lone passing cell stays green),
  and an alpha that fades with the share of such pixels nearby. The tile is
  rendered with a 16 px border (`HEAT_PAD`, from cached UTM tiles only), so the
  blur has no seams. The client resamples the tiles linearly. From zoom 14 it prepares the missing
  tiles (if it needs at most 25); below zoom 14 it uses cached tiles only, so a
  zoomed-out map shows what has been computed and never starts a big job.
- `GET /anchors/view?south&west&north&east&{AnchorParams}&{FallParams}&{Line}&min_slope&max_slope&lines`:
  the anchors in the view and the lines among the anchors of the view plus a
  margin of the longest length (≤ 300 m), with at least one end in the view,
  one per pair of anchor clusters, plus `hulls` (`lines=false` skips the line step).
  View ≤ 12 km per side; it prepares at most the 36 missing tiles nearest its centre.
- **Log:** `ANCHORS view N anchors, M lines in T s` per view request.

### Timings (Ponte Alto, cached LiDAR, headless browser)

Historic: measured with the old edge test and the earlier fixed drop D. The
take-off march is slower: 8–10 s to prepare a tile, 0.2–0.5 s to evaluate it
(section 10, "Cached march, live rules").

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

- **Panel:** the Line section has the Length slider and the Line tilt dial
  (no Edge drop dial). The Where card's Advanced part has the Corridor,
  **Unwalkable ends** (`#failM`, default 30 m), From path and Height diff. The
  Safety limits' Max drop and the Rig section's Sag % and backup give the need.
  `ruleParams()` in `anchors.js` sends the fall rules (the length range,
  `fail_m`, `max_drop_m`, `isaQuery()`) with every anchors request. A change
  to Max drop, Sag %, Unwalkable ends, the length range or the backup rig gives new
  heat tiles and reloads the view. The display chips: Anchors, Heatmap, Lines
  and Hide warned.
- **Map** (`frontend/js/anchors.js`): the heatmap as a raster tile source from
  zoom 10 (red 0, yellow 0.5, green 1). From zoom 13, the view's anchor points:
  circles coloured by score (red 0.15, yellow 0.35, green 0.6: the score's range on a real area), outlined by kind
  (green trees, brown rock, grey guard rails). Tooltip: kind, score, take-off
  (`take-off X m`), rig height, sector, score terms, warnings, OSM refs. The
  lines on top, with a tooltip: length, angle, minimum clearance, the fail
  zones at A and B, the two anchor types, warnings, "Not ISA" when
  `isa_std_ok` is false; lines of the whole searched area (0.02° cells), whatever the zoom.
- **3D** (terrain on, `frontend/js/lines-3d.js`): the lines span in the air from
  rig point to rig point (ground as drawn + `h_A`), with ghosts behind the
  terrain. Hover and click work on the lines in the air.
- **3D terrain: a 3-way button,** independent of the anchors. The map's 3D button
  cycles 2D → **3D DSM** (default: LiDAR tree tops and roofs as relief) → 3D
  DTM (bare ground) → 2D, and its label names the mode ("3D relief · DSM").
  The engine server's `/dem/{z}/{x}/{y}.webp?surface=dsm` (port 8080) bakes the
  raw DSM sheets first, then the DTM; from zoom 15 it downloads the missing sheets
  itself (at most 9 DSM sheets per tile).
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
    "z": 512.3, "h_a": 1.5,
    "sector_deg": [95.0, 160.0], "sector_width_deg": 65.0, "takeoff_m": 12.0,
    "score": 0.414,
    "score_terms": {"takeoff": 0.76, "anchor": 0.6, "sector": 0.36},
    "warnings": ["protected_area"],
    "info": [],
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
- A second raster with the limiting factor of each cell (touch, late take-off,
  blocker, standing) would explain the colours.
- Ledges on a face pass the standing test. Reaching them is a question for a
  person; the reach filter only measures the distance and height to a path.
- Lines ignore the sag (decision). The sag funnel (lower bound 0, upper bound
  `M(t)/H₀`, exact solve last) is the upgrade if needed.
- The legacy `/spots` detail panel (profile, catenary, rig) could open a line.
