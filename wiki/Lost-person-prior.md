# Lost-person prior

![The prior around Povo: dark red near the last known point and along the trails, with lines of equal walking time](img/prior.png)

*Where is the hiker? The prior around Povo, sheet 5 of the [map book](Commands.md#scriptsmapspy-the-map-book). Lines: the walking time from the last known point.*

**In short**: Koester says how far from the last known point people are found, Jacobs says near what. We put the distances on the walking time, not on a straight line.
The rest of this page has the details and the sources.

Code: `sarfoot/prior.py`, `sarfoot/poa.py`, `sarfoot/agents.py`. The categories on a raster: `mapengine/sar.py`
(shared with the engine's "SAREnv" overlay).

## Koester's tables

The parameters come from Koester (2008), *Lost Person Behavior* (not in git: refer to [References](References.md)), temperate domain, mountains where
the book splits them. `--victim` selects the category:

| `--victim` | distance km (25/50/75/95 %) | find shares from | elevation up/down/same | mobility h (50 %) | uninjured / injured / dead |
|---|---|---|---|---|---|
| `hiker` (p. 184) | 1.1 / 3.1 / 5.8 / 18.3 | 312 cases | 32 / 52 / 16 % | 3 | 78 / 16 / 6 % (p. 185) |
| `gatherer` (p. 180): mushrooms, berries | 1.5 / 3.2 / 6.4 / 12.9 | 10 cases | none | none | 89 / 7 / 3 % |
| `hunter` (p. 194) | 1.0 / 2.1 / 4.8 / 17.2 | 52 cases | 32 / 46 / 22 % | 4 | 86 / 9 / 4 % (p. 195) |
| `climber` (p. 157): mountaineers | 0.1 / 1.0 / 3.0 / 10.5 | 11 cases | 20 / 30 / 50 % | 5.5 | 75 / 15 / 10 % (p. 158) |
| `dementia` (p. 164) | 0.3 / 0.8 / 1.9 / 8.3 | 207 cases | 19 / 42 / 39 % | 0.25 | 73 / 17 / 8 % (p. 165) |
| `despondent` (p. 173) | 0.3 / 1.1 / 3.2 / 21.6 | 337 cases | 31 / 36 / 33 % | 2 | 50 / 15 / 36 % (p. 174) |
| `child1-3` (p. 130) | 0.2 / 0.3 / 0.6 / 4.5 | 197 cases, ages 1–12 | 33 / 36 / 31 % | 1 | 87 / 6 / 6 % |
| `child4-6` (p. 135) | 0.2 / 0.8 / 1.5 / 3.7 | as `child1-3` | as `child1-3` | 1 | 90 / 4 / 4 % |
| `child7-9` (p. 140) | 0.8 / 1.6 / 3.2 / 11.3 | as `child1-3` | as `child1-3` | 1 | 91 / 4 / 4 % |
| `child10-12` (p. 145) | 0.8 / 1.6 / 3.2 / 9.0 | as `child1-3` | as `child1-3` | 3 | 93 / 4 / 2 % |
| `youth` (p. 151): 13–15 | 0.8 / 2.1 / 4.8 / 21.4 | 59 cases | 37 / 43 / 20 % | 3.5 | 92 / 6 / 2 % |

- **Which category**: Koester's order is the mental state, then the age (15 or younger), then the activity. So a
  child on a hike is a child, and a hunter who is possibly suicidal is not only a hunter.
- **Blend**: when two categories fit, give weights: `--victim hunter:0.5,despondent:0.5` (his example, p. 315). The prior
  is the weighted sum of the maps of the categories, each with its own share of finds in the circle. There is no "average"
  or "other" category: Koester (p. 316) rejects it. Use the best match.

- SAREnv's tables are the hiker's.
- Other terrains (`prior.KM`, same pages, km at 25/50/75/95 %). `--env`, `--climate`, or the dataset, selects the table:

  | | flat temperate | mountain dry | flat dry |
  |---|---|---|---|
  | `hiker` | 0.6 / 1.8 / 3.2 / 9.9 | 1.6 / 3.2 / 6.5 / 19.3 | 1.3 / 2.1 / 6.6 / 13.1 |
  | `hunter` | 0.6 / 1.6 / 3.1 / 13.7 | 2.1 / 4.8 / 8.1 / 22.2 | 1.6 / 3.1 / 6.4 / 11.3 |
  | `dementia` | 0.3 / 1.0 / 2.4 / 12.8 | 1.0 / 1.9 / 3.1 / 6.1 | 0.5 / 1.6 / 3.6 / 11.8 |
  | `gatherer` (dry: not split) | none | 1.6 / 2.6 / 5.8 / 11.1 | 1.6 / 2.6 / 5.8 / 11.1 |
  | `climber` | none | none (median only, n 7) | none |
  | `despondent` | 0.3 / 0.8 / 2.3 / 17.3 | 0.8 / 1.6 / 3.4 / 18.0 | 0.5 / 1.9 / 3.7 / 20.7 |
  | `child1-3` (dry: not split) | 0.2 / 0.3 / 1.0 / 3.2 | 0.6 / 1.3 / 3.9 / 9.0 | 0.6 / 1.3 / 3.9 / 9.0 |
  | `child4-6` (dry: not split) | 0.2 / 0.6 / 1.5 / 6.6 | 0.6 / 1.9 / 3.2 / 8.2 | 0.6 / 1.9 / 3.2 / 8.2 |
  | `child7-9` | 0.2 / 0.8 / 2.0 / 8.0 | 0.4 / 1.2 / 3.2 / 7.2 | none |
  | `child10-12` | 0.4 / 1.6 / 4.8 / 10.0 | 0.8 / 2.0 / 7.2 / 16.1 | none |
  | `youth` | 0.6 / 1.3 / 3.2 / 10.0 | 2.4 / 3.2 / 4.8 / 11.9 | none |

  Where Koester has no table, the code stops with an error.
  Only the distances (and the agents' mobility) change with the terrain. The find shares and the status stay temperate.
- The find shares are Koester's printed ones, not shrunk or averaged. For a blank,
  refer to step 3.
- The status is his "wilderness" survivability; "no trace" is left out.
- `--size` gives the circle: the category's 25/50/75/95 % distance (`--point`; a `--dataset` keeps its own circle).
- The circle holds only Koester's share at its radius (`medium`: 50 %). Koester (pp. 77, 313): do not use the median
  as the boundary; the rest is the "rest of the world" (ROW). The prior sums to 1 in the circle, so every POS is a
  share of the circle. `Terrain.row` holds the ROW. A search that finds nobody lowers the mass inside, so the
  ROW goes up: row / (row + (1 − row) × the share kept) (`prior.rest_of_world`, p. 313): `Problem.searched`
  does this. The real chance to find the person is POS × (1 − ROW); `sarfoot.run` and `sarfoot.poa` print the ROW.

### The CNSAS radii

The CNSAS 2010 guidelines (Annex B) print find radii too. Medians in km, beside Koester's (temperate mountains):

| CNSAS category | CNSAS | Koester 2008 |
|---|---|---|
| Children 1–6 | 0.95 | 0.3 (`child1-3`), 0.8 (`child4-6`) |
| Children 7–12 | 2.10 | 1.6 (`child7-9`, `child10-12`) |
| Adolescents 13–15 | 1.80 | 2.1 (`youth`) |
| Hikers | 2.33 | 3.1 |
| Hunters | 2.40 | 2.1 |
| Depressed persons | 1.03 | 1.1 (`despondent`) |
| Alzheimer | 0.80 | 0.8 (`dementia`) |

CNSAS takes them from Hill (1997) and, for Alzheimer, Koester (2000). So they are **not** Italian data, and they do not
validate the prior for the Alps. The code does not use them.

### Marginals, not a map

Koester gives marginals of the find locations:

- the straight distance from the IPP;
- the find-location category;
- the elevation change from the IPP.

They are shares of finds, not values per cell. Jacobs (2015) gives the missing part: the find density per area (PDEN).
The prior uses Koester's distance and his find shares, and Jacobs' PDENs. His track offsets are not used: Jacobs
found the same density 100–400 m and more than 400 m from a road, trail or stream.

## The raked prior (`--model raked`, the default)

1. **One category per cell** ([map](img/features.png)), by Koester's definitions (*Lost Person Behavior*, p. 85). The cover class (SAREnv
   features, OSM, WorldCover) gives the category first:
   - woods, field (meadow, crops, vineyards, grassland), rock (rock, scree, ice), water (water, wetland);
   - shrubland (heath, scrub) is **brush**. Koester: "scrub is a term used for brush and associated with dry domain
     areas". So brush and scrub are one class, and brush gets both shares (hiker: 2 % + 3 %);
   - built-up land use is **road**. Koester: "pavement is classified under roads".

   Then:
   - the shore of lakes and rivers ("water": a person is found in or at it, and nobody walks on the water);
   - OSM features, each with the **same 15 m buffer** (Euclidean: the cells whose centre is within 15 m): linear
     features (Koester: trails, railways, pipelines, power lines), streams ("drainage"), canals and ditches ("water",
     as in Koester), roads, structures (buildings and man-made objects: Koester's "buildings, outbuildings, immediate
     yards"). Tunnels and unbuilt rails are not on the ground.
   - A cell near several features takes the **nearest** one. A tie goes to the earlier one in that list: a trail that
     crosses a stream stays a trail.
   - One width for all, because the category weight is the find share over the area share. With trails one cell wide
     and roads 15 m wide, the weight of a line category depended on how we drew it, not on Koester.
   - Our choices, not Koester's: forest tracks are linear (he does not class tracks), and fences and walls are not
     linear (he lists "other similar linear features"; SAREnv counts them).
   - Koester's drainage includes "areas where water would flow during heavy rains". So convergent ground is
     drainage too, painted under the OSM features (`mapengine.sar.convergence`, `sar.rank`). It is Jacobs' definition
     of his drainages, the one behind their PDEN (step 3): the terrain convergence index ranks in the top 5 % of its
     2 km circle. The index is, per cell, the mean over the cells within 20 m (his 5 × 5 grid of 10 m cells) of the
     dot product of their unit normal and the direction to the cell: the slope's sine where the slope faces the
     cell; 1 is a pit, −1 a summit. It is rounded to 0.001 (about 0.06° of slope, below the DEM's accuracy): flat
     ground and planes tie, rank 0.5, and are not drainage. Lakes and rivers stay water. At Chegul drainage goes
     from 1.7 % to 4.7 % of the area. The engine's "SAREnv" overlay uses the same function.
   - The DEM for the two ranks (this one and the relief factor, step 3) is read 2 km past the grid
     (`sar.terrain_ranks`, on cells of at least 10 m): every cell ranks against its whole circle.
2. **Base weight: Koester's ring mass** (`prior.ring_mass`) on the **equal-area walking distance** r.
   - r of a cell is the radius of a disk with the area of all the cells that are reached sooner (`prior.equal_area_km`).
     The bridge and tunnel nodes add area, so the last ranks would pass the circle's radius. They stay on the radius: a rank past
     Koester's last quantile would fall in a bin of its own, and a few hundred cells would get 300 × the mass.
     So Koester's rings lie on the walking-time isochrones and keep his areas, as in the travel-time cost surface
     models (IGT4SAR, the TTCSM). The walking time has the slope, the cover and the trails (`mapengine.walk`).
   - The walking distance itself (walking time × the flat speed) is always longer than the straight distance. With
     Koester's straight-distance table on it, too much mass was near the IPP.
   - A cell gets Koester's share of finds between its r and the r of the cell before it: cdf(r) − cdf(r′). The cdf goes
     through his 25/50/75/95 % (`prior.cdf`: a quadratic spline in the area that keeps its shape, Schumaker 1983). So his rings hold his shares.
   - The density per area is highest at the IPP and falls off. Koester (pp. 64–67, 303): "donut holes do not exist",
     and the density at the IPP "went off the chart". His distance has no simple equation, so the model uses his
     quartiles, not a log-normal.
   - Between his points the shape is a choice. The density per km² is linear in u = d² in two parts per interval: it holds his
     share, has no step at a quartile, and never rises outward, on every table (`test_density`). In one table (youth, mountains,
     dry) his own shares rise per km²: there the 25 % point is left out. A straight cdf from (0, 0) to his 25 % distance would give 1/d per km², a spike
     that puts 23 % of the circle within 0.5 km; this curve puts 16 % there (hiker).
   - SAREnv puts the log-normal f(d) on each cell. A ring at d holds about 2πd cells, so its mass follows d·f(d):
     a hole at the IPP, and the mass too far out. At Chegul (medium) SAREnv's median find distance is 2.0 km.
     Koester's in the circle is 1.1 km.
   - Three ways to make his rings flatter were tried and dropped. A blend with an even spread has no source, and the
     `--eps` share (step 6) already spreads mass evenly. A mix with SAREnv's placement makes a dip at the IPP (SAREnv's
     part is 0 there). His density to a power γ < 1 has no source and no plain meaning. Hashimoto et al. (2022) fit an agent
     model to 65 ISRID hikers and leave out the finds within 1 km of the IPP; they give no reason.

     | Hiker, medium circle | median | within 1.1 km | per km²: IPP / 0.6 km / 3 km |
     |---|---|---|---|
     | **Koester** | 1.10 km | 50 % | 0.23 / 0.17 / 0.011 |
     | SAREnv (log-normal f(d) on each cell) | 1.93 km | 18 % | 0 / 0.052 / 0.023 |

     Chegul (`python -m sarfoot.poa`): the prior's equal-area median is 1.19 km. Against SAREnv's heatmap the total variation is 0.458.
   - A cell with no edge for a walker (steep ground, cliffs, water) takes the walking time of its nearest reachable
     cell: a searcher cannot go there, but a subject falls or drowns there. The category is the soft factor.
3. **Category factor** (`prior.pden`). Koester's shares are shares of finds. They depend on how much of each
   category was around his (mostly US) IPPs, and his book does not give that area. Jacobs (2015) measured it: his
   PDEN is the share of finds over the share of area, in a 2 km circle around each ISRID find.
   - The features get Jacobs' PDEN (his Table 1, `prior.JACOBS`), uninjured and injured (he counts the dead as
     injured):

     | category | Jacobs' feature | uninjured | injured |
     |---|---|---|---|
     | linear | trails | 5 | 7 |
     | road | roads | 3 | 1.5 |
     | water | lake shores (his large streams: 2 and 3.5; our water is mostly lake and river shores) | 2 | 2 |
     | drainage | drainages: convergence rank > 0.95 (step 1); his small "capillary" streams had no effect for uninjured subjects | 1.5 | 3 |

   - The status of a lost subject is not known. So the two columns are mixed by Koester's status shares of the
     victim (`prior.mixed`): the hiker is 22 % injured or dead, so a trail gets 0.78 × 5 + 0.22 × 7 = 5.44.
   - Koester's share s and the PDEN give the US area of each feature: a = s / PDEN. For the hiker the four features
     need 20 % of the area. Jacobs had 35 % within 100 m of a road, trail or stream: the same order.
   - **Structures** have no number in Jacobs, but they are Koester's first find location for dementia, despondent persons and
     children. Their US area is taken as the roads' (so the hiker's PDEN is the roads', 2.67). Our maps support this: the
     structure area is 0.73–1.03 of the road area (datasets 20, 21, `chegul`, `povo`, 10 m cells). It is a choice, not a source.
     How much it matters (total variation of the prior; hiker, dementia, despondent, `child4-6` on the four maps): with half
     or twice the area, 0.02–0.15; with no PDEN for structures (as woodland), 0.05–0.36. Povo, a town, changes the most.
   - All other categories (field, brush, woodland, rock) get one PDEN: the rest of Koester's shares over the rest of the
     area. It is one value because Jacobs found no effect of land cover.
   - Jacobs' data are hikers, hunters and gatherers (`prior.FOOT`); he found no difference between them. The other
     victims get their own feature PDEN: their Koester share over the hiker's US area (the US terrain is the same, the
     behaviour is theirs).
   - A feature that Koester leaves blank gets 0. But in a table of fewer than 14 finds (his minimum for full statistics,
     p. 77) a blank says nothing: the feature gets the rest's PDEN (climber, 11 finds: roads and structures).

     | victim | injured or dead | trail | road | structure | drainage | water | rest |
     |---|---|---|---|---|---|---|---|
     | hiker | 22 % | 5.44 | 2.67 | 2.67 | 1.83 | 2 | 0.39 |
     | hunter | 13 % | 5.26 | 2.80 | 2.67 | 1.70 | 2 | 0.24 |
     | gatherer | 10 % | 5.20 | 2.85 | 2.67 | 1.65 | 2 | 0.28 |
     | climber | 25 % | 4.00 | 0.53 | 0.53 | 1.40 | 6.89 | 0.53 |
     | dementia | 26 % | 1.98 | 3.73 | 4.15 | 1.39 | 1.77 | 0.49 |
     | despondent | 50 % | 1.31 | 2.46 | 5.34 | 1.22 | 3.75 | 0.45 |
     | children 1–12 | 6–12 % | 3.08 | 3.11 | 6.02 | 1.39 | 2.52 | 0.31 |
     | youth | 8 % | 2.86 | 4.36 | 5.19 | 1.23 | 2.02 | 0.33 |

   - Jacobs calls his Table 1 "a rough guide only, and not \[...\] the basis for detailed calculations".
   - So the factors give back Koester's shares on his terrain, and no free power is needed.
   - Result: a trail gets 14× woodland. Chegul (hiker): linear 69.2 % of the prior on 23.3 % of the area, drainage
     4.9 % on 4.7 %. Dementia (`--victim dementia`): linear 50.4 %, woodland 35.9 %.
   - Before, the factor was Koester's share over this map's area share to the power 0.5. That power had no source,
     and drainage got 1.8× a trail.
   - **Relief factor** (`prior.relief`, `--relief`, on by default; `--no-relief` removes it). Jacobs (2015)
     compared 622 ISRID finds (hikers, hunters, gatherers, runners) with random points in a 2 km circle around each find. Off the tracks, the
     elevation rank had the strongest effect. Convergence is the drainage category (steps 1 and 3). Divergence
     (uninjured ×1.8) and steep slopes (rescues only, ×1.7–2.3) had smaller effects; the prior does not use them:
     - A low point (rank < 0.2: lower than 80 % of the circle) gets his PDEN 1.9 (uninjured) or 3.5 (injured), mixed by
       the status as in 3: ×2.25 for the hiker. A high point (rank > 0.9) gets 1.6 or 2.1: ×1.71 for the hiker. The
       effect holds on and off the trails. These are the values of his text; his Table 1 is not the same (low 2 and 5, high
       1.5 and 2).
     - A low drainage or shore gets the **larger** of its PDEN and the low-point PDEN, not the product (`prior.factor`): low
       points overlap the streams, and Jacobs could not separate the two effects (4.4.3, 4.5.2). Hiker: 2.25, not 4.12.
     - Land cover and canopy had no effect. The density is the same 100–400 m and more than 400 m from a road, trail
       or stream. So a decay with the track offset has no support.
     - The rank (`mapengine.sar.rank`, shared with the drainages) is the share of sample points in the 2 km circle that are lower (ties count half, flat ground 0.5).
       The samples are on a grid of radius / 16 steps (about 800). Bridges and tunnels get ×1.
     - The DEM is read 2 km past the grid (step 1), so a cell near the edge ranks against its whole circle. Before,
       it ranked against the part inside the grid: at Chegul 5.4 % of the circle had another class, and the low
       points were 6.2 % of the circle instead of 2.8 %.
4. **Raking** (`prior.rake`, `prior.distance_bins`). The factors move mass inside a ring. So each distance bin is
   scaled back to Koester's share: 8 bins on r between two of his quantiles, their shares from the same cdf (no step
   at a quartile). His rings stay exact after the factors.
   - Not the category: raked, it gives his totals, and a rare class saturates (the factor in 3 does this job).
   - Not the elevation (up, down, or "same": 10 ft or less): its thin "same" band put a ridge of mass on the contour
     at the IPP's height. Koester's sizes of the elevation change cover all finds, the circle only the near half.
     With them, from the Chegul peak the road share piled up on the few roads at middle height.
   - Not the track offset: Jacobs found no decay past about 100 m (see 3). Koester's US offsets (median 100 m for the
     hiker) do not fit the Alps, where most cells are within 50 m of a trail, road or stream.
   - Povo (`python -m sarfoot.poa --point 11.150,46.065`, then with `--no-relief`), share of the prior per
     category. The old factor (step 3) gave linear 39.9 % and structure 20.0 %:

     | category | Koester | default | `--no-relief` | area |
     |---|---|---|---|---|
     | linear | 24.8 % | 52.3 % | 52.1 % | 26.9 % |
     | field | 13.9 % | 2.6 % | 2.7 % | 9.4 % |
     | structure | 12.9 % | 19.8 % | 19.8 % | 17.0 % |
     | road | 12.9 % | 18.8 % | 18.9 % | 16.6 % |
     | drainage | 11.9 % | 2.7 % | 2.7 % | 3.6 % |
     | water | 7.9 % | 0.3 % | 0.3 % | 1.0 % |
     | brush | 5.0 % | 0.0 % | 0.0 % | 0.2 % |
     | woodland | 6.9 % | 3.4 % | 3.5 % | 25.2 % |
     | rock | 4.0 % | 0.0 % | 0.0 % | 0.1 % |

5. **No search before the plan.** The planners do the hasty search themselves, along the trails from the IPP.
     If a team already searched the hub, use `Problem.searched` for the next plan.
6. **Mixture.** A share `--eps` (0.05) is spread evenly over the reachable cells. So no reachable cell is ever 0.

- **Levels**: a bridge or tunnel cell is a road cell with its own walking time, through the portals.
  The map shows the sum of the levels in a cell (a probability of area is a mass, and the map sums to 1).

## No change with time

The prior says where people are found. It does not change with the time since the person got lost: Koester
(pp. 50–51) finds "no obvious relationship" between the time missing and the distance. `sarfoot.poa --elapsed H` draws how far a
walker can be H hours after the person was last seen (a red line: the H hour isochrone). It is for the containment (p. 78,
the theoretical zone). It does not change the prior; the report prints the share of the prior past the line. His mobility is biased short:
most people are found early (p. 80). The agent model gives a map at hour h.

## The agent model (`--model agents`, `sarfoot.agents`)

A Monte Carlo of Koester's way-finding strategies (ch. 5) on the walking graph. Koester's distance, elevation and
find-location tables are not inputs: `report` compares them with the result, and `tune` fits the parameters.

Each agent:

1. draws its time in motion from Koester's mobility quartiles (a quarter of the hikers stay put);
2. draws one strategy from the category's mix:
   - **random**: the path of least resistance, with some persistence;
   - **route**: follows trails (up to the profile's `max_grade`: 4 for a hiker, as in the walk model), does not reverse, goes random where there is no trail;
   - **direction**: a fixed bearing, cross-country;
3. walks the profile's graph at `pace` × the walking speed until its time is up.

Hashimoto et al. (2022) fit the same strategies (plus staying put, view enhancing and backtracking) to 65 ISRID
hikers: random 5.5 %, route 37.7 %, direction 55.9 %, the rest under 1 %. The mix tuned at Povo below is random 50 %,
route 23 %, direction 27 %: our agents walk on the walking graph with a time budget, theirs on a grid for 100 h with the
closest point to the find; the two mixes are not directly comparable.

The map is where the agents stop (or are at hour h). The parameters (one table with the engine: `victims` in `engine/py/mapengine/data/walk_tables.json`; `agents.PARAMS` reads it) were tuned at Povo
(IPP 11.150, 46.065, 30 m cells, 90 evaluations of 3000 agents). The climber keeps the start values: Koester's table
has 11 finds.

```bash
python -m sarfoot.agents --point 11.150,46.065 --victim hiker [--tune 90]
python -m sarfoot.poa --point 11.150,46.065 --model agents
```

## A population of different people (`sarfoot.population`)

A prototype. `sarfoot.poa` and the planners do not use it.

The agents above share one parameter set. Here, each person has own **genes**: the weights of one rule for each step
(`speed`, `persist`, `bearing`, `trail`, `uphill`), the `pace`, `pull` and `before`. The random, route, direction and view-enhancing
strategies are points of this rule. The founders start in the shares of Hashimoto et al. (2022): random 5.5 %, route 37.7 %,
direction 55.9 %, view enhancing 0.6 %. These are chances per time step in that paper, so they are only a start.

**Before getting lost.** The IPP is where the person was last known, not where the person got lost or hurt. So each person first
hikes `before` hours along the trails from the IPP. Only then the time moving starts: Koester's 0 hours is a stop at that place, not at the
IPP. No source gives the length of the hike. The founders have 0–2 h, and the evolution fits it to the distances.

**Stop model.** Each person draws the time moving from Koester's mobility quartiles. An hour on a cell uses
PDEN^`pull` hours of this time (`prior.pden`). So people stop more at trails, huts and water. `pull` = 0 has no effect of the place. The cost is scaled in each run, so
that the total time moving stays Koester's.

**Evolution.** Each generation, every person lives on each training area. A person's fitness is the share of the **target**
where the person stopped, divided by the population's share there, for the distance, the elevation and the category. The
target is the usual Koester prior of the area (`population.target`). So rare outcomes reproduce. The
next generation comes from fitness-proportionate selection and Gaussian mutation. The time moving is not a gene.

## Clues (`sarfoot.clues`)

Which walks explain all the clues together? A person is all the chance of one walk: the strategy and the genes of the
[population](#a-population-of-different-people-sarfootpopulation) (its founders), the time moving, the bearing and the random number of each step.

**Likelihood.** Each clue has a kernel k from 0 to 1: a Gaussian around the point (`sigma`), or a sector with soft edges. A clue with a time uses the
place of the person at that hour. A clue without a time uses the best k of the walk. The likelihood is (1 − f) k + f, where f is
the chance that the clue is false. So one false clue does not remove the true hypothesis. The values of `sigma` and f (`clues.KINDS`) are **assumptions**: no source gives them.

**Koester correction.** The walks stop too often on slow ground: a steep ridge at Chegul got 8.2 % of them, Koester's prior gives it 1.1 %. So each walk also has the weight
Koester's prior / share of the walks, at its stop (Jeffrey's rule). With no clue, the map is then nearly Koester's, and so is the chance outside the circle.
The paths do not change, only how much each walk counts. `--no-koester` gives the plain walks.

**Reweighting (the default).** Draw 20,000 persons, and give each one the product of its likelihoods and the correction as its weight. The map is the weighted stops. This is a
particle filter.

**Evolution (`--evolve`).** With several precise clues, almost no random walk explains all of them. Then the walks evolve:

1. Selection goes in steps from no clue to all the clues. Each step keeps half of the walks effective.
2. The walks that stop within 500 m are a niche, at most 6. A niche gets places with the root of its weight, so a small hypothesis stays.
3. A mutation changes the genes a little, or the person leaves the path at a random step and walks on from there.
4. A Metropolis test accepts each mutation, and the walks keep the weights that the selection changed. So the result is the posterior, not only a set of good walks (a
   sequential Monte Carlo sampler, Del Moral et al. 2006).

The evolution of the genes alone did not help: the collapse is in the steps of the walk. The tests are in
[Results](Results-archive.md#clues-reweighting-against-evolution).

## Outputs of `sarfoot.poa`

- `--point 11.150,46.065` needs no SAREnv dataset (`from_point`, about 20 s). The baseline is the same
  prior on the straight distance.
- `--dataset ...` uses a SAREnv dataset: its heatmap is the baseline.
- It writes `poa.pdf`:
  - row 1: the category, the elevation and the slope;
  - row 2, with `--dataset` only: SAREnv's own feature map, its log-normal and its heatmap. Light grey: no data, and
    in the feature map also within 100 m of the IPP, where the log-normal goes to 0. These cells are left out of the
    sum.
  - row 3 (row 2 without `--dataset`): the category factor (`prior.pden`, before the raking: no distance or time), Koester's ring mass and the
    prior;
  - the last two rows (the model only, none for SAREnv): the search steps on the model's prior (`Problem`).
    First row: the sight range R and the POD per pass from the cover, and the fastest step into each cell (hasty on the
    trails, at most `search_kmh` off them). Second row: the detectable prior (prior × POD) with the search tasks (zones
    outlined, trail stretches as black lines, streams and power lines as blue lines, points as triangles; the title gives
    their numbers and, in brackets, the number of tasks before the cap) and the CC plan (one colour per team, `--teams`, `--evals`;
    a zone that a team sweeps has its colour), the walk out to each cell and back (the budget as a line), and
    the upper bound's effort (passes per cell).
    Refer to [Search problem](Search-problem.md).
  - The colour bars of rows 2 and 3 give "times more likely than average": the density over its mean in the circle (1 = average).
  - Each panel has a log scale from its 1st to its 99th percentile, with 1 in the middle of the colours. Ticks: 1 and
    3 a side, evenly in the log, the last on the end, 2 significant digits. Arrows: values beyond the scale.
  - The distance panel (the model's row, middle) has the walking-time isochrones (5 min thin, 15 min wider, 30 min wider again)
    and, in grey, the cells that a searcher cannot walk. Every panel is clipped to the circle and has Koester's distances
    as dashed rings; the first column labels them in km.
- It writes `easiest.pdf`: the easy directions to walk (the "Easiest step" model of the engine).
- It prints the mass per category, the ROW, the distance quantiles (straight and
  equal-area) and the elevation change (Koester, baseline, model).
- `--cross` also plans on each prior and scores each plan on both.

Next: [Search problem and metrics](Search-problem.md).
