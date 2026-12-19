# Lost-person prior

Code: `sarfoot/prior.py`, `sarfoot/poa.py`, `sarfoot/agents.py`. The categories on a raster: `mapengine/sar.py`
(shared with the engine's "SAREnv" overlay).

## Koester's tables

The parameters come from Koester (2008), *Lost Person Behavior* (not in git: refer to [References](References.md)), temperate domain, mountains where
the book splits them. `--victim` selects the category:

| `--victim` | distance km (25/50/75/95 %) | find shares from | elevation up/down/same | mobility h (50 %) | uninjured / injured / dead |
|---|---|---|---|---|---|
| `hiker` (p. 184) | 1.1 / 3.1 / 5.8 / 18.3 | 312 cases | 32 / 52 / 16 % | 3 | 78 / 16 / 6 % (p. 185) |
| `gatherer` (p. 180): mushrooms, berries | 1.5 / 3.2 / 6.4 / 12.9 | 10 cases | mean | mean | 89 / 7 / 3 % |
| `hunter` (p. 194) | 1.0 / 2.1 / 4.8 / 17.2 | 52 cases | 32 / 46 / 22 % | 4 | 86 / 9 / 4 % (p. 195) |
| `climber` (p. 157): mountaineers | 0.1 / 1.0 / 3.0 / 10.5 | 11 cases | 20 / 30 / 50 % | 5.5 | 75 / 15 / 10 % (p. 158) |
| `dementia` (p. 164) | 0.3 / 0.8 / 1.9 / 8.3 | 207 cases | 19 / 42 / 39 % | 0.25 | 73 / 17 / 8 % (p. 165) |
| `average`: type not known | 0.6 / 1.8 / 4.6 / 12.0: a blend of the five (the mean of their cdfs, p. 315) | the mean of the five | | | the mean of the five |

- SAREnv's tables are the hiker's.
- "mean": the book has no table for the category. Thus the mean of the categories with a complete table is used.
- The find shares are Koester's printed ones, not shrunk or averaged. A category that he leaves blank gets 0.
- The status is his "wilderness" survivability; "no trace" is left out.
- `--size` gives the circle: the category's 25/50/75/95 % distance (`--point`; a `--dataset` keeps its own circle).
- The circle holds only Koester's share at its radius (`medium`: 50 %). Koester (pp. 77, 313): do not use the median
  as the boundary; the rest is the "rest of the world" (ROW). The prior sums to 1 in the circle, thus every POS is a
  share of the circle. `sarfoot.poa` prints the ROW.

Koester gives marginals of the find locations:

- the straight distance from the IPP;
- the find-location category;
- the elevation change from the IPP.

They are shares of finds, not values per cell. Jacobs (2015) gives the missing part: the find density per area (PDEN).
The prior uses Koester's distance and his find shares, and Jacobs' PDENs. His track offsets are not used: Jacobs
found the same density 100–400 m and more than 400 m from a road, trail or stream.

## The raked prior (`--model raked`, the default)

1. **One category per cell**, by Koester's definitions (*Lost Person Behavior*, p. 85). The cover class (SAREnv
   features, OSM, WorldCover) gives the category first:
   - woods, field (meadow, crops, vineyards, grassland), rock (rock, scree, ice), water (water, wetland);
   - shrubland (heath, scrub) is **brush**. Koester: "scrub is a term used for brush and associated with dry domain
     areas". Thus brush and scrub are one class, and brush gets both shares (hiker: 2 % + 3 %);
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
   - Koester's drainage includes "areas where water would flow during heavy rains". Thus convergent ground is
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
     Thus Koester's rings lie on the walking-time isochrones and keep his areas, as in the travel-time cost surface
     models (IGT4SAR, the TTCSM). The walking time has the slope, the cover and the trails (`mapengine.walk`).
   - The walking distance itself (walking time × the flat speed) is always longer than the straight distance. With
     Koester's straight-distance table on it, too much mass was near the IPP.
   - A cell gets Koester's share of finds between its r and the r of the cell before it: cdf(r) − cdf(r′). The cdf goes
     through his 25/50/75/95 % (monotone cubic, PCHIP: `prior.cdf`). Thus his rings hold his shares.
   - The density per area is highest at the IPP and falls off. Koester (pp. 64–67, 303): "donut holes do not exist",
     and the density at the IPP "went off the chart". His distance has no simple equation, thus the model uses his
     quartiles, not a log-normal.
   - His table has no point inside his 25 % distance q1 (hiker: 1.1 km), thus the shape there is a choice. Inside q1
     the density per km² is a + b·u + c·u², with u = d²: it holds his 25 % and meets his curve at q1 in value and in
     slope, thus the map has no edge at q1. It is highest at the IPP and falls all the way (checked for every
     subject). A straight cdf from (0, 0) to q1 would give 1/d per km², a spike that puts a quarter of the circle
     within 0.5 km; this core puts 19 % there (hiker).
   - SAREnv puts the log-normal f(d) on each cell. A ring at d holds about 2πd cells, thus its mass follows d·f(d):
     a hole at the IPP, and the mass too far out. At Chegul (medium) SAREnv's median find distance is 2.0 km.
     Koester's in the circle is 1.1 km.
   - Three ways to make his rings flatter were tried and dropped. A blend with an even spread has no source, and the
     `--eps` share (step 5) already spreads mass evenly. A mix with SAREnv's placement makes a dip at the IPP (SAREnv's
     part is 0 there). His density to a power γ < 1 has no source and no plain meaning. Hashimoto et al. (2022) fit an agent
     model to 65 ISRID hikers and leave out the finds within 1 km of the IPP; they give no reason.

     | Hiker, medium circle | median | within 1.1 km | per km²: IPP / 0.6 km / 3 km |
     |---|---|---|---|
     | **Koester** | 1.10 km | 50 % | 0.28 / 0.17 / 0.011 |
     | SAREnv (log-normal f(d) on each cell) | 1.93 km | 18 % | 0 / 0.052 / 0.023 |

     Chegul (`python -m sarfoot.poa --cell 10`): the prior's equal-area median is 1.24 km (after the hub search; 1.16 km with `--hub-pod 0`). Against SAREnv's heatmap the total variation is 0.442.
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

   - The status of a lost subject is not known. Thus the two columns are mixed by Koester's status shares of the
     victim (`prior.mixed`): the hiker is 22 % injured or dead, so a trail gets 0.78 × 5 + 0.22 × 7 = 5.44.
   - Koester's share s and the PDEN give the US area of each feature: a = s / PDEN. For the hiker the four features
     need 20 % of the area. Jacobs had 35 % within 100 m of a road, trail or stream: the same order.
   - All other categories (field, brush, woodland, rock, structure) get one PDEN: the rest of Koester's shares over
     the rest of the area. It is one value because Jacobs found no effect of land cover. Structure has no number of
     its own in Jacobs.
   - Jacobs' data are hikers, hunters and gatherers (`prior.FOOT`); he found no difference between them. The other
     victims (climber, dementia, average) get their own feature PDEN: their Koester share over the hiker's US area
     (the US terrain is the same, the behaviour is theirs). A feature where Koester finds nobody gets 0 (climber:
     road).

     | victim | injured or dead | trail | road | drainage | water | rest |
     |---|---|---|---|---|---|---|
     | hiker | 22 % | 5.44 | 2.67 | 1.83 | 2 | 0.53 |
     | hunter | 13 % | 5.26 | 2.80 | 1.70 | 2 | 0.35 |
     | gatherer | 10 % | 5.20 | 2.85 | 1.65 | 2 | 0.28 |
     | climber | 25 % | 4.00 | 0 | 1.40 | 6.89 | 0.57 |
     | dementia | 26 % | 1.98 | 3.73 | 1.39 | 1.77 | 0.71 |
     | average | 19 % | 4.13 | 3.91 | 1.85 | 3.15 | 0.47 |

   - Thus the factors give back Koester's shares on his terrain, and no free power is needed.
   - Result: a trail gets 10× woodland. Chegul (hiker): linear 66.2 % of the prior on 23.2 % of the area, drainage
     4.8 % on 4.7 %. Dementia (`--victim dementia`): linear 41.1 %, woodland 44.0 %.
   - Before, the factor was Koester's share over this map's area share to the power 0.5. That power had no source,
     and drainage got 1.8× a trail.
   - **Relief factor** (`prior.relief`, `--relief`, on by default; `--no-relief` removes it). Jacobs (2015)
     compared 1455 ISRID finds with random points in a 2 km circle around each find. Off the tracks, the
     elevation rank had the strongest effect. Convergence is the drainage category (steps 1 and 3). Divergence
     (uninjured ×1.8) and steep slopes (rescues only, ×1.7–2.3) had smaller effects; the prior does not use them:
     - A low point (rank < 0.2: lower than 80 % of the circle) gets his PDEN 1.9 (uninjured) or 3.5 (injured), mixed by
       the status as in 3: ×2.25 for the hiker. A high point (rank > 0.9) gets 1.6 or 2.1: ×1.71 for the hiker. The
       effect holds on and off the trails.
     - Land cover and canopy had no effect. The density is the same 100–400 m and more than 400 m from a road, trail
       or stream. Thus a decay with the track offset has no support.
     - The rank (`mapengine.sar.rank`, shared with the drainages) is the share of sample points in the 2 km circle that are lower (ties count half, flat ground 0.5).
       The samples are on a grid of radius / 16 steps (about 800). Bridges and tunnels get ×1.
     - The DEM is read 2 km past the grid (step 1), thus a cell near the edge ranks against its whole circle. Before,
       it ranked against the part inside the grid: at Chegul 5.4 % of the circle had another class, and the low
       points were 6.2 % of the circle instead of 2.8 %.
4. **Raking** (`prior.rake`, `prior.distance_bins`). The factors move mass inside a ring. Thus each distance bin is
   scaled back to Koester's share: 8 bins on r between two of his quantiles, their shares from the same cdf (no step
   at a quartile). His rings stay exact after the factors.
   - Not the category: raked, it gives his totals, and a rare class saturates (the factor in 3 does this job).
   - Not the elevation (up, down, or "same": 10 ft or less): its thin "same" band put a ridge of mass on the contour
     at the IPP's height. Koester's sizes of the elevation change cover all finds, the circle only the near half.
     With them, from the Chegul peak the road share piled up on the few roads at middle height.
   - Not the track offset: Jacobs found no decay past about 100 m (see 3). Koester's US offsets (median 100 m for the
     hiker) do not fit the Alps, where most cells are within 50 m of a trail, road or stream.
   - Povo (`python -m sarfoot.poa --point 11.150,46.065 --cell 10`, then with `--no-relief`), share of the prior per
     category. The old factor (step 3) gave linear 39.9 % and structure 20.0 %:

     | category | Koester | default | `--no-relief` | area |
     |---|---|---|---|---|
     | linear | 24.8 % | 60.3 % | 60.3 % | 26.9 % |
     | field | 13.9 % | 3.7 % | 3.8 % | 9.4 % |
     | structure | 12.9 % | 5.5 % | 5.5 % | 17.0 % |
     | road | 12.9 % | 21.8 % | 22.1 % | 16.6 % |
     | drainage | 11.9 % | 3.4 % | 3.2 % | 3.6 % |
     | water | 7.9 % | 0.5 % | 0.4 % | 1.0 % |
     | brush | 5.0 % | 0.1 % | 0.1 % | 0.2 % |
     | woodland | 6.9 % | 4.6 % | 4.7 % | 25.2 % |
     | rock | 4.0 % | 0.0 % | 0.0 % | 0.1 % |

5. **Mixture.** A share `--eps` (0.05) is spread evenly over the reachable cells. Thus no reachable cell is ever 0.
6. **Hub search** (`--hub-pod`, 0.6). The IPP and the hub get the reflex search first (pp. 297–300). The hub is his
   25 % ring, at most 0.3 km (`prior.HUB_KM`; p. 299: "thoroughly search from IPP to 25% when less than 0.2 miles/0.3 km"). The
   prior is after it, renormalised (shifted POA, p. 318): the planners plan the search that comes after the reflex
   tasks. The hub is soft: the search coverage falls off as exp(−(r/R)²), R the hub radius, with the same effort as
   the disk of radius R (the coverage summed over the area); POD = 1 − e^(−coverage) (the exponential detection
   function, Stone 1975). Thus a cell keeps (1 − POD)^exp(−(r/R)²) of its mass: 1 − POD at the IPP, fading out past
   R, with no edge on the map. The renormalised map is Koester's formula POA' = (1 − POD)·POA / (1 − POD·POA).
   - The POD 0.6 is below the planners' own `--pod` (0.8 per pass, `sarfoot.run`: one full pass at the sweep
     spacing): a reflex search is fast, and not every part of the hub gets a full pass. No source gives a hub POD:
     Koester's examples (p. 318) are 10 %, 95 % and 67 %. Use 0.8 for a full pass, 0.3–0.5 for a hasty search of
     the hub's trails only.
   - `--hub-pod 0` gives the prior before any search: highest at the IPP, with no hole.
   - The distance and product panels of `poa.png` both show the map after the hub search.

- **Levels**: a bridge or tunnel cell is a road cell with its own walking time, through the portals.
  The map shows the sum of the levels in a cell (a probability of area is a mass, and the map sums to 1).

## No change with time

The prior says where people are found. It does not change with the time since the person got lost: Koester
(pp. 50–51) finds "no obvious relationship" between the time missing and the distance. His mobility is biased short:
most people are found early (p. 80). The agent model gives a map at hour h.

## The agent model (`--model agents`, `sarfoot.agents`)

A Monte Carlo of Koester's way-finding strategies (ch. 5) on the walking graph. Koester's distance, elevation and
find-location tables are not inputs: `report` compares them with the result, and `tune` fits the parameters.

Each agent:

1. draws its time in motion from Koester's mobility quartiles (a quarter of the hikers stay put);
2. draws one strategy from the category's mix:
   - **random**: the path of least resistance, with some persistence;
   - **route**: follows trails, does not reverse, goes random where there is no trail;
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

## Outputs of `sarfoot.poa`

- `--point 11.150,46.065 --cell 10` needs no SAREnv dataset (`from_point`, about 20 s). The baseline is the same
  prior on the straight distance.
- `--dataset ...` uses a SAREnv dataset: its heatmap is the baseline.
- It writes `poa.png`:
  - row 1: the category, the elevation and the slope;
  - row 2: the category factor (`prior.pden`, before the raking: no distance or time), Koester's ring mass and the
    prior, both after the hub search (`--hub-pod`);
  - row 3, with `--dataset` only: SAREnv's own feature map, its log-normal and its heatmap. Light grey: no data, and
    in the feature map also within 100 m of the IPP, where the log-normal goes to 0. These cells are left out of the
    sum.
  - The colour bars give "times more likely than average": the density over its mean in the circle (1 = average).
  - Each panel has a log scale from its 1st to its 99th percentile, with 1 in the middle of the colours. Ticks: 1 and
    3 a side, evenly in the log, the last on the end, 2 significant digits. Arrows: values beyond the scale.
  - The distance panel (row 2, middle) has the walking-time isochrones (5 min thin, 15 min wider, 30 min wider again)
    and, in grey, the cells that a searcher cannot walk. Every panel is clipped to the circle and has Koester's distances
    as dashed rings; the first column labels them in km.
- It writes `easiest.png`: the easy directions to walk (the "Easiest step" model of the engine).
- It prints the mass per category, the ROW, the distance quantiles (straight and
  equal-area) and the elevation change (Koester, baseline, model).
- `--cross` also plans on each prior and scores each plan on both.

Next: [Search problem and metrics](Search-problem.md).
