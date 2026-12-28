# Reference documents: summary

This file summarizes the documents in this folder. Each entry says what the document holds in detail and what sar-foot can use.
The PDF files are the sources. `papers.md` holds the personal reading notes. `papers.pdf` is an export of `papers.md`.
The Koester book has its own report: `koester-lost-person-behavior-report.md`.

| File | Type | Pages | Detail in |
|---|---|---|---|
| `2008-Koester_Lost-Person-Behavior.pdf` | Book | 420 | `koester-lost-person-behavior-report.md` |
| `2023-Koester_LPB-slides.pdf` | Slides | 33 | section 2 |
| `TerrainProbabilityModelsReport.pdf` | Report (Jacobs, 2015) | 31 | section 3 |
| `2022-Hashimoto_agent‑based-LPB.pdf` | Paper (Hashimoto et al., 2022) | 12 | section 4 |
| `2025-Grontved_SAREnv.pdf` | Paper (Grøntved et al., 2025) | 18 | section 5 |
| `papers.md`, `papers.pdf` | Reading notes | 22 (PDF) | section 6 |
| `2026-Hashimoto_searcher-speed.pdf` | Paper (Hashimoto et al., 2026) | 20 | section 8 |
| `../out/report.pdf` (generated) | Our course report (Dec 25, 2026) | 4 | section 7 |

All sources were read in full, except book pages 371–400 (index and end notes).
Values marked `?` are doubtful (OCR or an unreadable chart).

## 1. Koester, *Lost Person Behavior* (2008)

A field guide on where to look for lost people on land, in the air and on water. The data come from ISRID, the International Search
and Rescue Incident Database: 50 692 incidents, of which 16 863 search incidents feed the statistics, in 41 subject categories.
The report has the full content: the strategies, the myths, the ISRID tables, the table of distance quartiles for about 30 categories,
the bicycle wheel plan, the probability of area (POA) methods, the water rules and the appendixes.

Short list of what sar-foot uses:

- Distance quartiles (25/50/75/95 %) per category and terrain, track offset, dispersion angle, elevation change, mobility time and find location.
- The lost person strategies (Hill). The find-location classes (`mapengine/sar.py`).
- The planning rules: hub at the 25 % distance (when it is short), rings at 50 % and 95 %, corridors along trails and drainages, task ranking by PSR = POA × POD / time,
  and the POA shift POA × (1 − POD) with a "rest of the world" share (a Bayes update after normalization).

## 2. Koester, LPB slides (2023)

A 33-slide talk. It reuses slides from 2010 to 2018. Most slides have a title and a picture only. The slides add these points to the book:

- **ISRID size:** about 50 000 incidents (2007, USDA), about 145 000 (2014, DHS), about 300 000 (2023, dbS).
  ISRID now has branches for search, urban, aircraft and water incidents. The temperate and dry domains are each split into mountain and non-mountain.
- **Categories (slide 17):** about 30 top-level categories with case counts. Hiker 3 837, hunter 2 230, climber 1 984, child 1 594, aircraft 1 551,
  dementia 1 051, angler 1 016, ATV 995, despondent 962, water 777, vehicle 757, abduction 735, camper 727, snowmobiler 548, mountain biker 343,
  intellectual disability 263, caver 254, alpine skier 225, gatherer 213, worker 191, mental illness 180, nordic skier 125, autistic 124, horseback 105,
  snowboarder 81, substance intoxication 68, runner 30, snowshoer 22. The planned tree has about 75 categories.
  Many counts are the same as in the 2008 book (hiker, hunter, dementia, despondent, mental illness, gatherer, mountain biker). Others grew
  (climber 336 → 1 984, angler 328 → 1 016, ATV 228 → 995, camper 196 → 727, autistic 62 → 124). Thus the slide mixes old and new counts. They are not ISRID 3 totals.
- **Category priority rule (slide 19):** take the first that applies. (1) External forces: abduction, aircraft, entrapment, water.
  (2) Wheels: ATV, motorcycle, vehicle, mountain bike. (3) Cognitive: autism, dementia, despondent, mental illness, intellectual disability.
  (4) Age, if a child: 1–3, 4–6, 7–9, 10–12, 13–15. (5) Activity.
- **Data need (slide 16):** 75 categories × 15 ecoregion divisions × 2 terrains × 4 population densities × 9 ages × 5 group types × 4 seasons × 3 light conditions
  gives 4.9 million combinations. The aim is 30 cases per cell. This argues for a model and not for raw tables.
- **POA methods (slides 6, 21):** subject matter expert, stochastic, agent-based (SAROPS, LandSAR) and an ensemble.
  Six map models: rings, sectors, terrain, linear features, an agent heat map, land-cover polygons.
- **Probabilistic thinking (slide 22):** an 81-year-old with dementia. The same case gives 9 % within 100 m, 50 % within 15 m of a linear feature, 25 % in the facility and 10 % near the creek.
  So probabilities combine by distance, linear feature and place type. They are not only rings.
- **Bicycle wheel (slide 23), phases of becoming lost (25), stress response (26), strategy groups (27).**
- **Scenario analysis (slide 28), four steps:** gather information with timelines; read the scenario statistics; rank the scenarios; decide how each scenario changes the tasks.
- **Survival (slides 29–31):** slide 29 plots the probability of survival against days for five categories (values read from the chart):
  hunter 0.5 at 6 days, 0.25 at 12 days, 0.05 at 29 days; dementia and child 10–12 0.5 at 3 days, 0.25 at 5 days, 0.05 at 11 days;
  autistic falls fastest (0.05 at 7 days); aircraft starts at 0.5 and reaches 0.05 at 17 days.
  Exponential fit for dementia: y = 1.0042·e^(−0.264x) (x in days, R² 0.9974).
  A table on the same slide gives 25/50/75/88/93/95 % at 0.16, 0.375, 2.46, 7, 14 and 21 days (4, 9, 59, 168, 336, 504 h; n 132).
  The table has no label and does not agree with the dementia curve (50 % at 9 h against about 3 days). Do not use it.
  A Kaplan-Meier curve for all subjects: about 0.8 at 30 h, 0.5 at 110 h, 0.25 at 420 h, 0.2 at 600 h. Ten survival factors (Pajewski et al., 2021):
  age, temperature (mean, high, low), wilderness or urban, category, gender, mental fitness, ecoregion, terrain.
- The slides give no new distance tables.

## 3. Jacobs, *Terrain Based Probability Models for SAR* (2015)

Compares ISRID find locations with terrain data. It ignores the last known point and looks at the find location alone.
It uses 1 455 backcountry incidents in the contiguous US (three quarters Oregon, the rest New York and Arizona).
The foot group (hikers, hunters, gatherers, runners) has 622 incidents. Injured and dead subjects are merged as "injured" (a proxy for mobility).
Urban finds and areas with 25 % or more developed land are dropped.

**Method**

- Sample points are drawn uniformly in a circle around each find. The radius is the median IPP–find distance, 2 km.
- PDEN = (% of finds with the feature) / (% of sample points with the feature). It is a multiplier: PDEN 1 is an average place.
  Data gaps cancel if they do not correlate with the finds.
- Track offset: the shortest distance to a linear feature. Plots: cumulative PDEN (5 m steps to 200 m) and PDEN per band.
- Raster data (elevation, slope, terrain indices) use a percentile basis: each point is ranked inside its own surrounding circle. PDEN is computed per bin of 0.1.
- Significance: binomial test against the sample points. PDEN is shown ± one standard error (half the 95 % margin).
- Terrain indices: TPI (point elevation minus the mean of the grid) and TCI (convergence, −1 divergent to +1 convergent), on a 5 × 5 grid.

**Results (PDEN, uninjured / injured)**

| Feature | Uninjured | Injured | Note |
|---|---|---|---|
| Roads | 4.5 ± 0.4 at 20 m; 3 ± 0.2 within 40 m | 1.5 ± 0.3 within 40 m | Injured are near, not on. |
| Trails | 8 ± 1 at 20 m; 5.5 ± 0.5 within 40 m | 7.5 ± 1 within 40 m | Trail PDEN is above road PDEN. |
| Lakes and coast | 2.2 ± 0.4 within 40 m (all finds) | – | Only 25 incidents. |
| Streams (Strahler ≥ 5) | 2.2 ± 0.3 within 40 m; 1.8 ± 0.2 within 80 m | 3.4 ± 0.4 within 80 m | No spike at narrow offsets. |
| Capillary streams (Strahler < 5) | low | 1.5 | Most are near a stream as well. |
| Stream and trail interface (within 80 m of both) | 7.5 ± 1.4 | 13 ± 3 | Under 1 % of the area, 7 % of the finds. |
| Low points (percentile < 0.2) | 1.9 ± 0.2 | 3.5 ± 0.4 (5.3 ± 1 below 0.1) | Strong with a relief of 1 000 ft or more. |
| High points (percentile > 0.9) | 1.6 ± 0.3 | 2.1 ± 0.6 | The off-trail spike rests on 10 incidents. |
| Convergent terrain (TCI > 0.95) | 1.4 ± 0.3 | 2.9 ± 0.6 | Cannot separate it from low points. |
| Divergent terrain (TCI < 0.05) | 1.8 ± 0.4 | – | |
| Slope above 35° | 2.3 ± 0.4 | – | Off-trail rescues only. |

Other results:

- Feature PDEN rises with the IPP–find distance and with the vertical relief. Roads and trails hold 30 % of the finds within 2 km of the IPP and 53 % beyond 3 km.
- Land cover and tree canopy have no effect. Hikers, hunters and gatherers do not differ. Age and sex show no pattern.
- Elevation change from the IPP has no use beyond the distance models. The median gain or loss is six times larger beyond 2 km.
- Median IPP–find distance: uninjured 2.2 km, injured 1.7 km. The IPP position (on or off a trail) has little effect on it.
- Little value beyond a 100 m offset. The 100–400 m band holds twice the area and twice the finds of the band beyond 400 m, so the PDEN is equal.
  Koester's track-offset percentiles are thus fine for comparing categories but not for sizing a near-feature segment.
- Searches only (no rescues) show lower PDEN. Only 26 of 47 injured search finds lie within 100 m of a manmade feature.

**Conclusions:** 60–80 % of the subjects lie on high points, low points, ridges, drainages or within 100 m of a road, trail or stream. These features cover 45 % of the area.
Major findings: (1) mix high and low POD tactics by status; (2) grid area search comes after all linear features; (3) give streams and drainages the weight of roads and trails
in high-POD search; (4) search roads, trails and streams to a track offset of at most about 100 m; (5) favor long linear features as the distance grows; (6) no magic bullet.
The **spiderweb model** replaces the bicycle wheel:

| Zone (outward) | Responsive subject | Unresponsive subject |
|---|---|---|
| Stringers | Manmade linear features, low terrain | Stream and trail interfaces |
| Outer web | Natural linear features, high terrain | Low terrain |
| Inner web | Areas | Linear features, high terrain |
| Core | – | Areas |

Limits: the sample is mostly Oregon; OSM and FSTopo are incomplete; the study cannot separate "injured in a drainage" from "walked down into it";
ridge and drainage PDEN are probably too low because the terrain indices see only points on the line; many sub-samples are small.
Data: ISRID, OpenStreetMap, USFS FSTopo, the National Elevation Dataset (10 m), the National Hydrography Dataset, NLCD 2011.

Use in sar-foot: the terrain terms of the prior (`wiki/Lost-person-prior.md`). The PDEN table is a multiplier on top of the distance model.

## 4. Hashimoto, Heintzman, Koester, Abaid: agent-based model (2022)

*Scientific Reports* 12, 5873 (DOI 10.1038/s41598-022-09502-4). It is the first time-discrete lost person model that real ISRID incidents validate.
The problem with distance rings is that they assume the subject stopped when the search began. This model lets the subject move.

**Model**

- A 20 km × 20 km map of 3 000 × 3 000 cells (6.67 m). The IPP is at the center. Layers: USGS hydrography and elevation.
- Linear features: trails, roads, railroads, power lines, streams, river banks, shorelines, and crests and drainages found from elevation (a Gaussian-derivative gradient and Canny edges).
  Lake and wide river interiors are impassable. Steep terrain as impassable and land cover are not modeled.
- At each step the agent moves to one of 8 neighbors or stays. A 3 × 3 window turns with the velocity. One step of memory smooths the track:
  x(t+1) = (2 − α)·x(t) + (α − 1)·x(t−1) + α·v(t), with α = 0.55.
- Each step draws a behavior from the lost person type, a probability mass function over [RW, RT, DT, SP, VE, BT]:
  random walking (uniform over 9 cells), route traveling (follow a linear feature, up to 3 cells ahead, else random),
  direction traveling (forward only), staying put, view enhancing (go to the highest neighbor), backtracking (reverse the path).
  An agent that enters an inaccessible cell stays put for that step.
- The 462 types are all the mass functions in steps of 1/6. Each type runs 500 replicates for 100 h at 850 steps per hour (1.575 m/s at most).
- Data: 65 hiker incidents (IPP and find point). Incidents with a find within 1 km of the IPP, outside the map or in an inaccessible area are dropped.

**Fit and results**

- Score: the energy distance between the 500 closest trajectory points and the one find point. The best type per incident has the lowest score.
- The incident weight is w = (d/E)^12 (d = IPP–find distance, E = energy distance). The average profile is the normalized weighted sum.
- **Hiker profile [RW, RT, DT, SP, VE, BT] = [0.055, 0.377, 0.559, 0.003, 0.006, 0].** Direction and route traveling make 94 %.
- Leave-one-out: the average profile is better than 95 % of the 462 types for 58.5 % of the incidents, and better than the median type for 98.5 %.
- Effective speed: for finds closer than 4 km, t = 4.31·d + 13.31 (t in hours, d in km), R² 0.44. That is 0.064 m/s against 1.575 m/s maximum, because the tracks wind.
  Beyond 4 km the time saturates at about 35 h (fatigue or the end of the mobile time).

Limits: few incidents and no real tracks; no time in ISRID; constant speed and one step of memory; no terrain cost; other categories have too few cases.
Context in the paper: 46 609 lost people in US national parks in 2004–2014, at a cost of about 51.4 million dollars.

Use in sar-foot: the behavior mix for a hiker, the idea of a time-evolving probability map, and the energy distance as a fit score.

## 5. Grøntved et al., SAREnv (2025)

*Drones* 9(9), 628 (DOI 10.3390/drones9090628). MIT license. Repository: `namurproject/SAREnv` (here the submodule `SAREnv/`, a fork).
It is a benchmark for UAV search planning in wilderness SAR. Earlier work used its own terrain and parameters for each paper.

**Dataset**

- 60 scenarios: 4 environment types (temperate flat, temperate mountain, dry flat, dry mountain) × 15 regions of interest (RoI), all in Europe.
  RoI kinds: feature-rich, feature-homogeneous (one land cover) and water-dominant. Urban areas are excluded.
- Each scenario holds a GeoJSON of OpenStreetMap features, metadata (type, climate, IPP, cell size, radius) and a 30 m probability map. The largest area is 1 170 km².
- Four nested circular RoIs around the IPP, with radii at the first quartile, the median, the third quartile and the 95th percentile of Koester's hiker distance (km, area km² in brackets):

| | Temperate mountain (n 568) | Temperate flat (274) | Dry mountain (221) | Dry flat (58) |
|---|---|---|---|---|
| Small | 1.1 (3.8) | 0.6 (1.1) | 1.6 (8.0) | 1.3 (5.3) |
| Medium | 3.1 (30.2) | 1.8 (10.2) | 3.2 (32.2) | 2.1 (13.8) |
| Large | 5.8 (105.7) | 3.2 (32.2) | 6.5 (132.7) | 6.6 (136.8) |
| Extra large | 18.3 (1 052) | 9.9 (308) | 19.3 (1 170) | 13.1 (539) |

**Prior probability map**

- Find-location classes from Koester (temperate / dry, %): structure 13/10, road 13/17, linear 25/31, drainage 12/18, water 8/9, brush 2/2, scrub 3/3, woods 7/6, field 14/1, rock 4/2.
- Linear features get a buffer of one cell. Each feature has S(f) = w_type(f) · w_spatial(d), and POA(f) = S(f) / Σ S. The two terms are assumed independent.
- The spatial term is log-normal in the distance from the IPP. Fit error (RMSE over the four environments): log-normal 1.76 km, gamma 2.02 km, normal 6.83 km.
- Overlapping features use the maximum. The cells are not summed.
- Synthetic lost persons: sample a feature type by POA, then a random point in a feature of that type. A user-set share is placed uniformly at random.

**Baseline planners** (no coordination between drones)

- Concentric Circles (exhaustive): concentric paths shared by the drones.
- Pizza Zigzag (exhaustive): wedge slices, one per drone, with a zigzag in each.
- Greedy: the adjacent cell with the highest probability, no revisit, random move if all are visited.
- Random exploration.

**Metrics**

- L = accumulated probability of detection: the prior integrated over the area seen from the path.
- I = time-discounted probability: the same with a weight λ^t(x), λ = 0.05^(1/t_end), so 95 % of the discounted value falls before t_end.
- D = lost person discovery score: the number of synthetic persons that the path discovers.

**Results** (60 scenarios, 5 UAVs, medium RoI, budget 20 km and 60 km per UAV)

| Metric | Budget | Concentric | Greedy | Pizza | Random |
|---|---|---|---|---|---|
| L | 20 km | 0.087 | 0.097 | 0.100 | 0.024 |
| L | 60 km | 0.178 | 0.152 | 0.185 | 0.053 |
| I | both | 0.002 | 0.005 | 0.003 | 0.002 |
| D | 20 km | 36.5 | 32.8 | 34.1 | 6.8 |
| D | 60 km | 79.3 | 58.6 | 79.6 | 18.7 |

Greedy matches the exhaustive planners on a small budget and wins on the time-discounted metric. With a large budget the exhaustive planners win on L and D. Random is the worst.
The values come from figure labels.

Limits: simulation only; independence of feature type and distance may be false; the maximum rule under-values feature-rich zones; no elevation, time decay or demographics in the map; EU focus.
API: `ComparativeEvaluator`, `ComparativeDatasetEvaluator` (with custom path generators) and `DataGenerator.export_dataset(...)`.

Use in sar-foot: the datasets, the prior maps and the metrics L, I and D. The UAV planners ignore walk terrain. The foot planners add the walk model of `mapengine.walk`.

## 6. Reading notes (`papers.md`)

Personal notes in mixed Italian and English (Italian terms in brackets). Some parts are AI-generated text (the notes mark them "INFO BY AI"). Treat these parts (6.2 and 6.7 to 6.9) as unverified.
The links are reference links, defined at the end of the file. The four figures of the ACO paper are in `img/papers-image1.png` to `img/papers-image4.png`.

### 6.1 Ant colony optimization for path planning in SAR (*European Journal of Operational Research*, 2022)

- Aim: maximize the probability of finding a moving object with a Markov motion model, with limited time and a limited number of scans.
- The Optimal Search Path problem (OSP, 1979) is NP-hard. OSPV adds visibility: a searcher can scan regions other than its own. The ant algorithm for it is ASPV.
- OSPV model: N discrete regions; a motion matrix M(s,r); an exponential detection law; a presence model updated after each failed scan.
  A plan is feasible if each position is reachable from the previous one and each scanned region is visible. It is optimal if it maximizes the cumulative probability of success (COS).
- ASPV: a solution is a destination and an effort allocation per time step. One cycle builds one solution per ant and then updates the pheromone.
  Enhancements: intensification (pheromone boosting), diversification, restart. 96 variants (initialization × update × restart × boosting).
  A note says that problem knowledge could initialize the pheromone (visibility of the regions).
- Plan sketch in the notes: a grid of 30–100 m cells with a prior (ISRID/LPB and distance), a walk cost (DEM and land cover) and a detection probability (vegetation).
  Ant heuristic η = probability × detection / cost. Baselines: lawnmower, spiral, greedy. Open question: synthetic data or graphs mined from maps.
- Linked code: `Cheryn/sar_swarm` (PSO and GA), `AhmedHisham1/UAV-Search`, `blakenp/SAR-simulation-with-PSO`. Also a review of ant colony methods (OnePetro, JSR 68/02).

### 6.2 Data sources for Trentino (AI text)

- Official sources, with links in the notes: dati.trentino.it and the Geocatalogo/SIAT of the Province; forest parcels of the forest service (PAT) as open data (INSPIRE record);
  forest management units (FEM GeoPackage, more than 121 000 polygons, `openpub.fmach.it`).
- Other sources that the AI text itself says it did not check: Copernicus tree cover density and forest type (10 m), CORINE land cover, the TINITALY DEM (10 m), OpenStreetMap through Geofabrik or Overpass.
- Task: turn the map into a grid (DEM, land cover, trails).

### 6.3 SAREnv, BYU UAV paper, Hashimoto

- SAREnv: the notes agree with section 5. Added points: the hybrid method (split the area into high-likelihood sub-regions, each a Traveling Salesman Problem), exploratory methods best for the time-discounted metric, and a to-do for WiSARD (thermal and image datasets).
- BYU, *UAV intelligent path planning for wilderness SAR*: a probability map from terrain, profile, weather and expert opinion; an orienteering and coverage problem.
  Parameters: 60 × 60 probability grid, 24 × 24 nodes, 2.0736 km², full coverage in 2 h, 2 s per node step, search radius growing about 3 km/h.
  Methods: complete coverage, local hill climbing, genetic algorithm. The notes stop early: the approach is far from the foot search topic.
- Hashimoto: see section 4.

### 6.4 Bayesian model of lost person behavior from terrain features

- Hexagonal cells. A state is (topography, vegetation, local slope). Slope exists if the elevation difference to a neighbor is above a threshold.
- The transition matrix holds expert priors from GPS track logs. Each cell is a Beta distribution (α, β from a mean and a standard deviation). Each row sums to 1 (normalize if not).
- The state transition is a first-order Markov chain. The three factors are multiplied (independence assumed; the notes flag both assumptions).
- Posterior update with MCMC: Gibbs sampling with Metropolis–Hastings inside. The prior predictive distribution over time is the product of the matrix per interval.
- Evaluation with synthetic data only.

### 6.5 CNSAS guidelines 2010 (*Linee guida: ricerca e soccorso di persone disperse*, n. 47)

- **Roles:** incident manager (responsabile di intervento); search and rescue coordinator (coordinatore delle operazioni); search technician (tecnico di ricerca),
  who runs the CCR (centro coordinazione ricerca, the base camp); team leader (capo squadra); support team (squadra d'appoggio).
- **Phase 1:** first call and checks; the chronological form (modulo cronologico, Annex D) starts at once.
- **Phase 2:** information gathering ("fundamental"). One person handles the family. Interview in a private place. Record every witness. Give team leaders only an extract of the missing person form.
- **Phase 3:** the CCR needs a stable phone link, radio, power, space, a photocopier, a helicopter pad and a refreshment point. Three complexity levels decide who may run it.
- **Phase 4:** the search runs in cycles of 2–5 h (planning plus scouring). Maps at about 1:10 000, one per team with its zone marked.
  Search zones are primary, secondary or excluded by probability, numbered and revisable. Only the CCR knows the phone number of the missing person.
  Search modes:
  - route team search: near the route, vehicles allowed, 3–4 people;
  - dog area search: the handler and one volunteer who knows the place;
  - helicopter: large areas, poor in dense cover;
  - sweep search (battuta): 10–12 people in sight of each other, aligned;
  - sweep from above with a safety rope;
  - night search: stay on paths, never final.
  Team conduct: radio check on leaving, report each change and the position, photograph objects and remove them only on order, return only on order and state the accuracy of the work.
- **Phase 5:** finding. Report to the CCR, preferably not by radio: zone, health code, difficulty. A dead subject is documented and the police are called.
- **Phase 6:** closure and data for statistics.
- **Annex B (pp. 29–34):** typical behavior by age and attitude, to estimate the maximum zone radius. **Annex C (p. 35):** zone limits, usually natural features that are easy to see.

### 6.6 TAS procedure of the Vigili del Fuoco (national, 2021)

The procedure gives no algorithm for zones of higher probability. They come from common sense, experience and the opinion of psychologists and field experts.
This is the gap that the sar-foot priors fill.

### 6.7 Trentino command chain (AI text, unverified)

| Scenario | Technical coordinator | Support |
|---|---|---|
| Mountain, rough or underground (paths, walls, steep woods, gorges) | CNSAS with SAGF | VVF, Civil Protection (Nu.Vol.A.), PAT helicopter unit |
| Built-up or easy extra-urban (towns, valley floor, watercourses) | VVF (Trento permanent and local volunteers) | CNSAS, Civil Protection, police, Red Cross |
| Mixed or wide | Joint (VVF, CNSAS, SAGF) under the Government Commissariat | All provincial components |

The formal responsibility lies with the Prefect (Law 203/2012). The advanced command post (PCA) stands near the last seen point or the car. Its five functions:

- A. command (the VVF operations director and the CNSAS station chief decide together, approve plans and risk areas, manage shifts);
- B. planning and cartography in the TAS room (GIS sectors, GPS devices with the sector borders, tracks downloaded on return to update the cleared-area map);
- C. operations (technical teams on rough sectors, sweep teams on passable woods and meadows, dog units, air support with helicopters and drones);
- D. logistics and telecoms (a dedicated digital radio net with mobile bridges, volunteers for meals, fuel and lights);
- E. family and media (one person, often a police officer, and the press office).

### 6.8 Operational phases (AI text, unverified)

1. **Data and scenario:** classify the subject by LPB category; fix the PLS and the LKP (phone cell, hut passage, car); phone records through the judicial authority; IMSI catcher on helicopters.
2. **Planning and zoning:** TAS cut the area into sectors with clear natural limits and assign a POA per sector from orography, elapsed time and profile.
3. **Hasty search (ricerca speditiva):** light fast teams and scent dogs check paths, viewpoints, huts, critical points; helicopter with thermal camera and RECCO; drones.
4. **Systematic search (battuta a pettine):** volunteers join. Line spacing: a few meters in dense wood, 15–20 m in the open. Surface dogs work into the wind; mantrailing dogs start from a garment at the PLS.
5. **POD and replanning:** each team uploads its GPS track. The team leader declares the POD (for example 80 % in clean wood, 40 % in dense dwarf pine and at night). The next shift recomputes the probabilities (Bayes) and decides on a re-sweep or a wider radius.

References cited there: Koester's *Lost Person Behavior*, Law 203/2012, the Incident Command System.

### 6.9 Case study (AI text, unverified)

A mushroom picker near Passo Vezzena. The model: leaves trails, enters dense wood or gullies, stays near the car (50 % within 1.5–2 km of the PLS). Windthrown trees (Vaia storm) make the foot POD very low at night,
so the command post adds drones. The drones see a thermal trace at 07:00 and the man is found at 07:15.

### 6.10 Open points in the notes

Baselines (lawnmower, spiral, greedy); the heuristic η; synthetic or mined data; WiSARD and the thermal datasets; `inspyred`; the unclear MILP formulation of OSPV;
two empty headings ("Pheromone updates with restarts", the "marine / drones" list).

## 7. Our course report: *Evolving the Routes of Foot Teams that Search for a Lost Hiker* (2026)

The text is `report/report.tex` (IEEE class). `scripts/final.py` makes the data and `scripts/report.py` the numbers, the figures and the PDF ([how](../../wiki/Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report)).
The result tables are in the wiki: [Final experiments](../../wiki/Results.md#final-experiments). This section has only the argument and the main numbers.

**The numbers are older than the code** (Dec 25: 30 m cells). The PDF says "Draft" in its title until `final.py` runs again. Do not cite a number before that.

**Problem.** A team orienteering problem: 4 teams, 4 hours, 300 tasks per area (zones Z, lines L, points P), and each team comes back to its base. Two questions: do population methods beat a greedy planner and
a hill climber with the same evaluations, and does NSGA-II give a useful choice between the find and the exposure of the rescuers?

**Method**

- Find (maximize): F(S) = Σ_c p_c · [1 − (1 − d_c)^(m_c)]. p_c: the prior in cell c; d_c: the POD, 0.55–0.83, and 1 at a checked point; m_c: the number of teams that see c. F is a share of Stone's upper bound, which ignores the walks.
- Exposure (minimize): E(S) = the team-hours off the trails.
- All methods have the same tasks, simulator, greedy start and four moves (drop, insert, replace, reverse). 5000 evaluations, 10 seeds, 10 areas (4 for tuning, 6 unseen).
- Tests: Mann–Whitney for one area, Wilcoxon over the areas, Holm's correction, limit 0.05.

```text
CC:  context = greedy plan;  X[k] = 10 routes of team k
     repeat: for each team k:
                 9 times: route = crossover(two tournament winners of X[k])
                          plan  = fill(move(context with route for k));  fitness(route) = F(plan)
                 context = best plan so far;  X[k] = context's route + the 9 new routes
             context = 10 climbing steps from context
```

**Key numbers**

| Result | Value | Page |
|---|---|---|
| Mean F: greedy, climb, climb + fill, GA, CC, ACO (% of the bound) | 50.4, 55.0, 56.5, 56.4, 56.9, 55.6 | 2 |
| CC against climb + fill | +0.4 points, p = 0.059: not significant | 3 |
| The greedy fill alone, against the plain climb | +1.5 points, p = 0.008 | 3 |
| Hypervolume: NSGA-II, weighted climb | 0.526, 0.515 (better on 9 of 10 areas, p = 0.004) | 3 |
| NSGA-II with a quarter of the exposure of CC | 93 % of the find of CC | 3 |
| CC only on the trails | 89 % of the find of CC | 3 |
| The chance to find the person in one shift (CC) | 9–21 % | 4 |

**Lessons** (p. 4): a fair baseline needs the same operators, not only the same evaluations. The fitness can hide or show the value of a method: with SAREnv's discount, CC has no gain. An operator that helps one objective can block
the other one: the fill adds zones off the trails to the plans of NSGA-II. Unseen areas do not show a weak baseline.

**Limits** (p. 4): the person does not move, the map holds half of the cases, no approach walk, no time for the check of a hut, no turns in a sweep, no containment, dogs or clues, and no data of real searches.
The exposure is not a full risk model. The six unseen areas are not a clean test for NSGA-II (p. 2). The full list: [Limits and next steps](../../wiki/Limits-and-next-steps.md).

**Use for us**

- By day: the plan only on the trails is a good first choice. `cc`, or `climb` with `fill=1`, is better if the ground off the trails is safe.
- Code: `sarfoot/algos/` (`cc`, `climb`, `ga`, `aco`; `nsga2.py` with `careful_plans`), `sarfoot/problem.py` (the simulator and the bound), `TRAILS` in `scripts/final.py`.
- Next steps in the report: a choice between the fastest walk and the trail walk inside NSGA-II (with no exposure it has only 62 % of the find of CC), containment, clues, and a second shift.
- Open in the report: the names of the authors, the related work and the contributions are still red notes.

## 8. Hashimoto, Aung, Koester, Abaid: speed of search teams (2026)

*Speed, slope, and synchrony: Empirical insights into SAR searcher behavior*, PLOS ONE 21(6), e0339541, [doi:10.1371/journal.pone.0339541](https://doi.org/10.1371/journal.pone.0339541) (CC BY).

**Data** (pp. 3–4): GPS tracks of 13 SAR incidents in Virginia, 2020–2023: 61 tracks (20 hasty, 23 sweep, 18 of 6 sweep teams). Hasty: along a road or trail. Sweep: back and forth in an area.
Tracks of vehicles are out.

**Method** (p. 5): the fit v = a · e^(b·x), x the slope of a track segment, for uphill and downhill apart, with a bootstrap over tracks and segments.

| | Uphill a (m/s) | Uphill b | Downhill a (m/s) | Downhill b | Median speed (m/s) |
|---|---|---|---|---|---|
| Hasty | 1.11 [0.92, 1.27] | −3.21 [−4.49, −1.93] | 1.17 [0.93, 1.39] | 2.94 [1.73, 4.16] | 0.53 |
| Sweep | 0.93 [0.80, 1.14] | −3.57 [−5.61, −1.98] | 0.97 [0.84, 1.16] | 3.48 [2.12, 5.28] | 0.39 |

(Table 1, bootstrap means and 95 % intervals, p. 9; the medians, p. 8.)

- The slope has the same effect uphill and downhill, and for both tactics (pp. 8–11). R² is only 0.29–0.35.
- The fit leaves out the segments with zero slope: they are slow, probably pauses (p. 15). The medians include them, and also the slopes.
- Teammates walk 17 m apart (median), and they react to each other in 2 s (p. 12).

**Limits** (p. 16): only Virginia: mixed forest, moderate relief, many trails. The authors warn against a use in high mountains without a new fit.

**Use for us**: Tobler's formula has the same form (6 km/h, 3.5). So a hasty team is 0.68 × Tobler: (1.11 + 1.17) / 2 = 1.14 m/s = 4.1 km/h. This is `HASTY` in `sarfoot/problem.py`
([The speed of a team](../../wiki/Search-problem.md#the-speed-of-a-team)). The sweep is 0.57 × Tobler. We do not use it: off the trails a team has 0.40 × Tobler (`SEARCH`), Koester's 2 km/h on flat ground, with the same slope term.
