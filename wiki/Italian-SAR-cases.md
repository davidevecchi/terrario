# Italian SAR cases: statistics, clues, problems, and where bio-inspired methods fit

Koester's statistics come from the US. This page collects what Italy publishes: the official totals of CNSAS and the fire service (VVF), and
**434 real searches** that we coded from press releases and local news, from 2018 to 2026. Then it lists the common problems of
these searches and the bio-inspired methods that can help, beyond the route optimizer.

## Main results

- **The clues find the person almost as often as the area search.** A clue led to the place in 153 of 353 finds (43 %): the phone 22 %, an object or a trace 7 %,
  a voice 6 %, a dog 6 %, a witness 3 %. The search of the area did it in 57 %.
- **The clue rates** (427 cases, lower bounds): a phone that gives a place 32 %, vehicle 23 %, object or trace 11 %, witness 8 %, voice or light 7 %, dog 6 %, camera 1 %.
  At least one type in 60 % of the cases, two or more in 20 %.
- **Most searches are short, but not all.** Half of the persons were found within 6 h of the call, 62 % in less than 12 h, 77 % in less than 24 h. The median is 3.5 h for the living and
  17 h for the dead. Of the 44 persons found after 24 h or more, 10 were alive.
- **Half of the dead fell.** The text tells of a fall for 95 of the 179 dead. The median fall is 90 m. The body is then below the path, not on it.
- **The fire service has about 10,600 search call-outs per year** (2019–2024). A third are in woods or mountains, and October is the peak
  ([open data](#vvf-open-data-the-search-call-outs-by-place)).
- **No public Italian table gives the distance from the IPP.** Koester's distances stay in the prior.
- **For sarfoot**, the largest gap is the use of clues, not the optimizer. The best place for an evolutionary method is the inverse
  problem: find the walks that explain all the clues ([proposal 1](#1-clues-as-an-inverse-problem)).

## Sources and method

### What exists

| Source | What it gives | What it does not give |
|---|---|---|
| CNSAS national reports [1, 2, 3] | missions, status, activity, cause | searches apart from rescues (only 2018), clues, distances |
| CNSAS Veneto and Trentino reports [4, 5, 6] | the number of searches | results per search |
| VVF statistical yearbooks [7, 8, 9] | call-outs with the cause "missing person(s)" | outcome, time, environment |
| VVF open data [15] | each search call-out by month, province and type of place | outcome, time, coordinates |
| CNSAS Friuli-Venezia Giulia [16] | missions, persons and dead per year | the number of searches |
| Commissioner for missing persons [10] | reports, finds, time to the find | wilderness apart from the rest |
| Press releases of CNSAS Veneto [11] and Trentino [12] | the story of each case | a fixed set of fields |
| VVF news [17], CNSAS news and local news sites (table below) | the story of each case, all regions | a full archive, long texts |

The best data exist, but they are not public. The VVF's TAS procedure [13] closes each search with a "STATISTICA SAR" form, and it says that the data also
go to ISRID. The CNSAS guidelines of 2010 have a statistics form too. **To ask CNSAS and the VVF for these records is worth
more than any change to our tables.**

### How we coded the cases

1. We read the archive of CNSAS Veneto from January 2023 to November 2026: 1,946 releases. A text filter gave 284 candidates, and we read the 115 case
   groups that looked like a search.
2. We kept a case when the rescuers did not know the position and started a search. We left out callers with known coordinates,
   persons found before the call-out, avalanches, a river rescue and training.
3. We coded each case by hand in [`sar-foot/data/italian_cases.csv`](../sar-foot/data/italian_cases.csv). The file has no names. The `id` is the number of
   the release: `https://www.cnsas.veneto.it/archivio-comunicati/item/<id>` in Veneto, `https://soccorsoalpinotrentino.it/?p=<id>` in Trentino.
4. Trentino is a small set: its site publishes only some of the searches (October 2022 to October 2026).
5. We also searched the archives of 13 sites and the VVF news for "disperso", "ricerche" and similar words (January 2018 to December 2026). We read the first
   1,100–2,500 characters of each text, and the sentences with clue words in the rest. The rules are the same. Here we also left out probable suicides, finds in towns, and persons found in their own car.
6. The `id` of the cases from step 5 is `<prefix>-<number>`, and the page is `<site>/?p=<number>`. For `vf-<path>` the page is `https://www.vigilfuoco.it/<path>`.

| Prefix | Site | Prefix | Site |
|---|---|---|---|
| `sn` | `https://www.studionord.news` | `bs` | `https://www.blogsicilia.it` |
| `fr` | `https://www.ilfriuli.it` | `mt` | `https://www.montagna.tv` |
| `ao` | `https://aostasera.it` | `mw` | `https://www.meteoweb.eu` |
| `r8` | `https://www.rete8.it` | `ts` | `https://sast.it` (CNSAS Toscana) |
| `vt` | `https://valtellinamobile.it` | `mo` | `https://www.cnsasmolise.it/wp` (CNSAS Molise) |
| `ir` | `https://www.irpinianews.it` | `nc` | `https://news.cnsas.it` (CNSAS) |
| `sp` | `https://www.sardiniapost.it` | | |

| Column | Codes |
|---|---|
| `region` | `V` Veneto, `T` Trentino, `BZ` Alto Adige, `FVG`, `VDA`, `PIE`, `LOM`, `LIG`, `EMR`, `TOS`, `UMB`, `MAR`, `LAZ`, `ABR`, `MOL`, `CAM`, `BAS`, `CAL`, `SIC`, `SAR` |
| `category` | from the text. `elderly`: an old or confused person who left home or company. `unspecified`: the text gives no activity |
| `status` | `W` uninjured, `I` injured or ill, `D` dead, `N` not found in our releases, `F` false alarm |
| `phone` | `c` operator cell, `i` IMSI catcher or Lifeseeker hit, `a` app, account or coordinates, `m` message or call, `r` rings only, `x` IMSI flight without a hit, `0` off, lost or none |
| `witness` | `w` witness, `h` voice, whistle, light or bark, `k` camera |
| `dog` | `+` gave an indication, `-` used without a result |
| `hours` | from the call to the find, often approximate |
| `fall`, `drop_m`, `km` | fall in the text; metres of the fall or below the path; km from the last known point |
| `led` | what led to the place. `area`: the known route, the ground near the car, or a search of the zones |

Reproduce all the tables: `python scripts/cases.py` from `sar-foot/`.

### Limits: read them before you use a number

- **The sample is not random.** The press writes more about long and fatal cases. So the share of the dead (44 %) is **much too high**. Do not put it in the prior.
  Even the best archive is partial: we have 30 Veneto cases for 2025, and CNSAS Veneto counts 71 searches in that year [5].
- **The regions are not equal.** The archives have very different sizes ([cases by region](#cases-by-region)). The number of cases says nothing about the risk in a region.
- **A clue that the text does not name can exist.** So the clue rates are lower bounds. Many news texts are short: 40 % of the cases name no clue. The long releases of CNSAS Veneto name
  more (vehicle 41 %, phone 41 %), so the true rates are probably nearer to those.
- `area` in `led` is also the code when the text says only that the teams found the person. So its share is an upper bound.
- A long case has a long text, so more clues. Do not read "more clues, more deaths" as a cause.
- `led` and `category` are the judgement of one coder. Nobody coded the cases a second time.
- The intervals are Wilson's 95 % intervals. They hold the sampling error only, not the errors above.

## Official totals

| | Value | Source |
|---|---|---|
| CNSAS missions 2025 | 13,037 (2024: 12,063) | [1] |
| Dead / missing and not found, 2025 | 528 / 140 persons (2024: 466 / 118) | [1, 2] |
| Effort 2025 | 204,996 hours: about 15.7 hours and 3.6 rescuers per mission | [1], our division |
| Searches in all CNSAS missions, 2018 | 11 %: about 1,050 of 9,554 | [3] |
| Dog units 2018 | 146 surface, 13 trailing | [3] |
| Helicopter 2018 | 59.2 % of the missions | [3] |
| Veneto 2022 | 85 searches for 92 persons, in 1,183 missions (7.2 %) | [4] |
| Veneto 2025 | 71 searches for 79 persons, in 1,199 missions (5.9 %) | [5] |
| Trentino 2025 | 29 searches by the search technicians (5 longer than a day) and 12 pre-alerts, in 1,553 missions | [6] |
| VVF call-outs for missing persons | 5,871 (2022), 5,770 (2023), 7,379 (2024), 8,043 (2025) | [7, 8, 9] |
| Reports of missing persons, 2025 | 25,358; 15,134 found (59.7 %) | [10] |
| Time to the find, 2025 | same day 14.2 %, 1–3 days 43.1 %, 4–7 days 14.0 %, later 28.7 % | [10] |

- The VVF numbers include towns, rivers and lakes. The Commissioner's numbers are mostly persons who left by choice. Neither describes a
  hiker in the mountains.
- The same search can be in the CNSAS and in the VVF totals. Do not add them.
- In Veneto, "typically" the family gives the alarm towards the evening [5]. So the first shift is often a night shift.

### VVF open data: the search call-outs by place

The VVF publishes its rescues by month, province and type of place [15]. We added up the type "Ricerca persona (SAR)" for 2019–2024: **63,394 call-outs**, about 10,600 per year.

| Place | Share | | Region | Call-outs per year | In woods or mountains |
|---|---|---|---|---|---|
| Woods, tree areas | 24 % | | Lombardia | 1,650 | 41 % |
| Towns, roads, other | 20 % | | Veneto | 1,420 | 26 % |
| Fields, rural areas | 19 % | | Toscana | 1,118 | 42 % |
| Rivers, lakes, coast | 16 % | | Piemonte | 1,009 | 45 % |
| Mountains (rock, gorge, glacier, other) | 11 % | | Emilia-Romagna | 740 | 32 % |
| Not given | 11 % | | Sicilia | 624 | 23 % |

| Other regions: per year, share in woods or mountains | |
|---|---|
| North and centre | Friuli-Venezia Giulia 552, 36 %; Lazio 450, 39 %; Marche 379, 31 %; Liguria 295, 54 %; Umbria 170, 35 % |
| South and islands | Abruzzo 458, 40 %; Sardegna 414, 27 %; Puglia 402, 10 %; Campania 365, 28 %; Calabria 256, 42 %; Basilicata 161, 28 %; Molise 104, 18 % |

- **The season**: 42 % of the call-outs in woods and mountains are in August (12 %), September (14 %) and October (16 %). February has 4 %. This fits the mushroom season.
- **A call-out is not a search.** One search can have many call-outs: Veneto has 1,420 per year here, and CNSAS Veneto counts 71–85 searches. Use the shares, not the totals.
- About 18 % of the rows are exact copies of another row. The rows have no number, so we cannot say if they are errors. We kept them.
- The totals are higher than the yearbook's in the table above, because the yearbook counts by cause and this set by type of rescue. We left out 2025 and 2026: the files look incomplete.
- Valle d'Aosta and Trentino-Alto Adige are not in the data.

## Koester-style tables

434 cases. 7 were false alarms; the tables use the other 427. 403 persons or groups were found.

### Cases by region

| Region | Cases | Region | Cases | Region | Cases | Region | Cases |
|---|---|---|---|---|---|---|---|
| Veneto | 112 | Toscana | 21 | Sardegna | 18 | Lazio | 4 |
| Friuli-Venezia Giulia | 71 | Valle d'Aosta | 20 | Calabria | 17 | Basilicata | 4 |
| Lombardia | 34 | Campania | 20 | Liguria | 11 | Marche | 3 |
| Trentino | 26 | Abruzzo | 19 | Emilia-Romagna | 5 | Alto Adige | 2 |
| Piemonte | 22 | Sicilia | 19 | Molise | 5 | Umbria | 1 |

Puglia has no case.

### Status by category

| Category | Cases | Share | Uninjured | Injured | Dead |
|---|---|---|---|---|---|
| Hiker | 188 | 44 % | 35 % | 14 % | 51 % |
| Gatherer (mushrooms) | 73 | 17 % | 52 % | 14 % | 34 % |
| Elderly | 59 | 14 % | 57 % | 23 % | 21 % |
| Unspecified | 45 | 11 % | 26 % | 16 % | 58 % |
| Climber, canyoner | 19 | 4 % | 5 of 18 | 1 of 18 | 12 of 18 |
| Worker | 10 | 2 % | 2 of 10 | 2 of 10 | 6 of 10 |
| Cyclist | 9 | 2 % | 6 of 9 | 3 of 9 | 0 of 9 |
| Air (paraglider, BASE) | 7 | 2 % | 1 of 7 | 1 of 7 | 5 of 7 |
| Child | 6 | 1 % | 6 of 6 | 0 of 6 | 0 of 6 |
| Hunter | 6 | 1 % | 1 of 4 | 0 of 4 | 3 of 4 |
| Other | 5 | 1 % | 2 of 4 | 0 of 4 | 2 of 4 |
| **All** | **427** | | **41 %** | **15 %** | **44 %** |

Koester's hikers are 78 / 16 / 6 % ([Lost-person prior](Lost-person-prior.md#koesters-tables)). The gap is mostly our sample. What the table does show is the **mix of categories**: hikers, gatherers
and elderly persons are three quarters of the cases. `--victim` has all three (`hiker`, `gatherer`, `dementia` for a confused person).

### Time from the call to the find

![The share of the finds against the time from the call: half of the living within 3.5 hours, half of the dead within 17 hours](img/case-time.png)

*How fast are the persons found? The 194 finds with a known time. Each curve is its own group, so it does not give the chance to survive.*

| Group | n | 25 % | 50 % | 75 % |
|---|---|---|---|---|
| All | 194 | 2.5 h | 6.0 h | 18.8 h |
| Alive | 119 | 2.0 h | 3.5 h | 10.0 h |
| Dead | 75 | 6.5 h | 17.0 h | 44.5 h |

| Hours after the call | n | Uninjured | Injured | Dead |
|---|---|---|---|---|
| less than 3 | 58 | 66 % | 17 % | 17 % |
| 3–12 | 63 | 49 % | 22 % | 29 % |
| 12–24 | 29 | 34 % | 21 % | 45 % |
| 24–72 | 27 | 15 % | 7 % | 78 % |
| 72 and more | 17 | 1 of 17 | 3 of 17 | 13 of 17 |

**This is not a survival curve.** The clock starts at the call, not when the person got lost. Persons can live for days: a hiker was alive after 7 days, near ground that the helicopter
had already flown over (sn-165156). Two hikers were found well after more than three days outside (9492), and an injured man after two nights (9242). Do not use the table to stop a search.

### Where, and who found the person

- **Falls**: 140 of the 403 found, 83 of the 181 hikers, 95 of the 179 dead.
- **Length of the fall, or distance below the path** (n 48): quartiles 48 / 90 / 100 m; the maximum is 300 m.
- **Horizontal distance from the last known point** (n 21): quartiles 0.3 / 1.5 / 3 km; the maximum is 7 km. That is too few to split by category.

| Finder | Share (n 356) | 95 % interval |
|---|---|---|
| Ground team | 60 % | 55–65 % |
| Helicopter crew | 19 % | 15–24 % |
| Family, police patrol, passer-by | 7 % | 5–10 % |
| Dog unit | 5 % | 3–8 % |
| The person came back alone | 5 % | 3–8 % |
| Drone | 3 % | 2–5 % |

## Clues

![Left: how often each clue exists, the phone first with 32 %. Right: what led to the person, the search of the area first with 57 %](img/case-clues.png)

*Which clues exist, and which ones find the person. Black lines: the 95 % intervals. The tables are below.*

### How often

| Clue | Cases of 427 | Share | 95 % interval | Alive (n 224) | Dead (n 179) |
|---|---|---|---|---|---|
| **Phone gives a place** (any way) | 135 | 32 % | 27–36 % | 38 % | 26 % |
| – message or call with a place | 74 | 17 % | 14–21 % | 26 % | 8 % |
| – operator cell | 31 | 7 % | 5–10 % | 5 % | 9 % |
| – app, account, coordinates | 25 | 6 % | 4–9 % | 8 % | 4 % |
| – IMSI catcher or Lifeseeker hit | 24 | 6 % | 4–8 % | 4 % | 8 % |
| **Vehicle found** | 98 | 23 % | 19–27 % | 12 % | 37 % |
| **Object or trace** | 45 | 11 % | 8–14 % | 5 % | 16 % |
| **Witness** | 36 | 8 % | 6–11 % | 7 % | 10 % |
| **Voice, whistle, light, bark** | 28 | 7 % | 5–9 % | 12 % | 1 % |
| **Dog indication** | 27 | 6 % | 4–9 % | 5 % | 7 % |
| **Camera** | 4 | 1 % | 0–2 % | 0 % | 1 % |

- The phone rows overlap, so they do not add up to 32 %. The phone was off, lost or absent in 31 cases, and it only rang in 12. An IMSI flight had no hit in 8.
- "Object or trace" includes poles, rucksacks, clothes, a bicycle, slide marks, snowshoe tracks, and the signature in a summit or hut book.

| Types of clue in one case | 0 | 1 | 2 | 3 or more |
|---|---|---|---|---|
| Share | 40 % | 40 % | 15 % | 5 % |

**The mix depends on the category.** The hikers (n 181): phone 45 %, vehicle 28 %, object 13 %. The elderly (n 59): vehicle 12 %, witness 12 %, phone 8 %, dog 8 %, object 5 %. So a confused person is a search with
dogs, voices and questions to the neighbours, not with a phone.

### What led to the place

| Lead (n 353) | Area search | Phone | Object, trace | Voice | Dog | Witness |
|---|---|---|---|---|---|---|
| Share | 57 % | 22 % | 7 % | 6 % | 6 % | 3 % |

A vehicle is a common clue, but it is not in this table: it gives the start (the IPP), not the place. It turns an unknown IPP into a known one.

### What each clue says to the model

| Clue | Form on the grid | Main error |
|---|---|---|
| Vehicle | the IPP | late: in 9233 and 9283 it was found 11 and 6 days late |
| Operator cell | a sector, wide | the serving cell is not always the nearest one |
| IMSI catcher | a spot, or several | wide or doubtful: 3 spots in 9449, then the drone moved the place by 150 m |
| Coordinates, app | a point with a time | the last fix, not the present place |
| Summit book, hut keeper | a point on the route, sometimes with a time | the person went on from there |
| Object, trace | a point **above** the find in the falls | an object can belong to somebody else |
| Witness | a point with a time | wrong person, wrong hour |
| Voice | a direction and a range | echo; the source is not known (9505) |
| Dog | a direction | old scent |
| Negative search | less probability (`Problem.searched`) | the helicopter does not see through the wood |

## Common problems

| # | Problem | Cases | Consequence for a planner |
|---|---|---|---|
| 1 | **The start is not known**: no destination, the car found late or not in the person's name | 8039, 9022, 9233, 9283, 9446 | there is a phase before the IPP: which car parks to check first |
| 2 | **The phone gives a wide or wrong area**, or no area: off, lost, left in the car, no coverage | 8291, 9242, 9449, 9620 | a soft map, not a circle to trust |
| 3 | **The person is off the planned route**: old path, wrong valley, wrong side | 8539, 9449, 9492, 9505 | several hypotheses at the same time |
| 4 | **The body is below the path**, in a gully or on a ledge | 8061, 8121, 9196, 9576, 9619; fr-34460 | a path cell with POD 0.83 says nothing about the ground 80 m below it |
| 5 | **Fog, night and snow** stop the helicopter and the drones | 8213, 9206, 9256, 9706 | the plan must change when a window opens |
| 6 | **Searched ground must be searched again**, on foot or later | 9188, 9256; T4598, T5879; sn-165156, fr-23839 | a memory of who searched, how, and when |
| 7 | **A confused person does not answer** and hides in brambles or a stream bed near home | 8652, 9360, 9424 | a low POD near the IPP, so repeated passes |
| 8 | **Clues conflict, or come late**: witnesses, objects moved by passers-by | 8860, 9449, 9619 | weights for the clues, not yes or no |
| 9 | **The search stops too early**, or does not know when to stop | 9505 (stopped after some hours without a trace, started again at night) | ROW with scenarios |
| 10 | **False alarms** | 8851, 9274, 9279, 9734 | "the person is not here" is a real hypothesis |
| 11 | **Many agencies** in one search: CNSAS, VVF, SAGF, police, volunteers | most long cases | one map of tasks; a different sensor in each team |

Nearly a quarter of the finds with a known time take 24 h or more. These long cases have most of the problems in the table, and they have most of the clues.

## Where bio-inspired methods fit

The lecture numbers are those of the course (`BioAI/Theory/`). For each proposal we name the simpler method that it must beat. In
sarfoot, all the route optimizers reach only 46–64 % of the bound ([Results](Results.md)). So a better optimizer is not the first need.

| | Proposal | Problems | Method (lecture) | Must beat | Value |
|---|---|---|---|---|---|
| 1 | Clues as an inverse problem | 2, 3, 8 | evolution strategies with niches (03, 12) | reweighting of the agents | **high** |
| 2 | A set of different scenarios | 3, 4, 9, 10 | MAP-Elites, novelty search (12) | Koester's scenarios by hand | **high** |
| 3 | Memory of the searched ground | 6, 11 | stigmergy (07, 09) | the Bayes update | medium |
| 4 | Drones that look for a phone | 2, 5 | PSO, swarm robotics (06, 09) | a Bayes grid with one drone | medium |
| 5 | Dispatch of teams, dogs and flights | 5, 7, 11 | NSGA-II, constrained EA, interactive EA (04, 05, 12) | a fixed priority list | medium |
| 6 | Stress test with bad clues | 8, 9, 10 | competitive co-evolution (10) | random errors | medium |
| 7 | Calibration on Italian cases | US data | CMA-ES, EDA, NSGA-II (03, 04) | `agents.tune` (random search) | later: no data |
| 8 | Readable triage rules | 1, 9, 11 | genetic programming (11) | a decision tree | later: no data |
| 9 | Detection in drone images | 4 | neuro-evolution (08) | a trained detector | low |

### 1. Clues as an inverse problem

**Tested, then removed** ([test](Results-archive.md#clues-reweighting-against-evolution); code: commit `74893a3`, `sarfoot/clues.py`). The evolution did not beat the
reweighting. The text below is the proposal; `agents` is the lost-person model of that commit.

To multiply the prior near a clue ignores the time and the
order of the clues. The right question is: **which walks explain the car, the 15:00 cell and the signature together?**

1. **Start with no evolution.** Run `agents.simulate` and weight each agent by the product of its clue likelihoods. The weighted stops are the
   posterior map. This is a particle filter, it is exact in the limit, and it is the baseline.
2. **Evolve when the weights collapse.** With three or four precise clues, almost no random walk passes through all of them. Then evolve the walks: the genes are the ones in
   `agents.GENES` plus the times and places where the person leaves the path. The fitness is the log likelihood of the clues plus the log prior of the genes.
3. **Keep several species.** Use fitness sharing or speciation, one niche per valley or route. One best walk is a wrong answer here:
   problem 3 is the loss of the second hypothesis.
4. Correct the bias. Evolution does not sample a posterior. Use its result as the proposal of an importance sampler, and weight the walks again.

**Test**: simulate persons, hide the true place, and give the planner clues at the rates of this page (phone 32 %, vehicle 23 %, object 11 % and so on). Measure the
probability on the true cell and the time to the find, with and without step 2.

### 2. A set of different scenarios

A quality-diversity search gives many good explanations that differ, not one. `agents.plausible` (removed, commit `74893a3`) did this for the mix of strategies. Use other boxes: how the person stopped (lost, hurt in
a fall, at a shelter, not in the area) × the valley or the side of the ridge.

- **The fall scenario is missing in the prior.** Problem 4 needs a map of its own: from each path cell with a steep drop, follow the fall line for 50–200 m. The
  data are the DEM and the paths. This needs no evolution, and it is probably the cheapest gain on this page.
- "Not here" as a scenario gives the ROW a meaning. Refer to the ROW item in [Limits](Limits-and-next-steps.md).

### 3. Memory of the searched ground

Ants mark a path, and the mark evaporates. The searched ground can use the same rule: each pass leaves a mark that depends on the sensor (foot, dog, drone, helicopter, night), and the mark
fades when the person can move or when the snow melts. The TAS procedure does this by hand: a task that a helicopter, a drone, a dog or a night team searched stays "to search" for the ground teams [13].

- For the probability, **Bayes is better**: use `Problem.searched` with one POD for each sensor.
- Stigmergy adds the second part: the teams without a radio link choose their next task from the marks that they can read, with no
  central plan. Compare it with the Lévy rule of [Field operations](Field-operations.md#2-during-the-shift).

### 4. Drones that look for a phone

This is a continuous problem with a noisy signal, so it fits PSO much better than routes do. Each drone measures the signal, shares its best place, and moves. The swarm can also hold a relay link in a valley.

- The need is real. An IMSI hit was in 24 of the 427 cases, and the first place was not always exact (9449, 9620).
- With one drone, a Bayes grid over the source position is simpler and better. The swarm needs at least three.
- PSO has no wall model: the relief reflects the signal. The simulator needs line of sight on the DEM. Test this before any flight.
- In Italy, the police forces and the VVF fly these devices. sarfoot can only advise where to fly.

### 5. Dispatch of teams, dogs and flights

The planner gives routes to equal foot teams. A search leader decides something else: which **sensor** goes where, and when. The objectives conflict: the find in the first hours, the risk for the rescuers, the reserve for the next shift.

- NSGA-II (the prototype is in [Planners](Planners.md)) can give the front of these choices. The genes are the pairs task–resource with a start time.
- The constraints are hard: a flight window, the daylight, the hours of a dog. A repair operator or a viability method (05) handles them better than a penalty.
- An interactive EA lets the leader choose between two or three plans. The leader knows things that the model does not.
- After a flight window opens, plan again. The plan must be ready before the window closes.

### 6. Stress test with bad clues

`scripts/robust.py` (removed, commit `74893a3`) evolved plans against priors ([Results](Results-archive.md#competitive-coevolution-prototype)). Give the opponent the clues: it chooses a false witness, a cell on the wrong side, a late car. It must stay plausible, so limit it to the
error types of the table above. The result is a rule for how much to trust a clue, and a test for proposal 1.

### 7–9. Later, or not

- **Calibration.** CMA-ES on `agents.BOX` is easy to write, but its target does not exist: we have 21 horizontal distances. Get the CNSAS or VVF records first. Do not fit the agents to the numbers of this page.
- **Triage rules.** GP gives a rule that a leader can read. 427 biased cases, most with one clue or none, are not enough to learn one.
- **Drone images.** In July 2025, software marked red pixels in the drone images of Monviso, and the team found a climber who was missing since September 2024 [14]. A detector trained on
  images does this. Neuro-evolution has no clear advantage.

### Order of work

1. Tested, then removed: the likelihood of each clue type and the reweighting of the agents (the baseline of proposal 1).
2. The fall scenario from the DEM and the paths.
3. Tested, then removed, on Chegul and 21: the simulated test with the clue rates of this page. Next: more areas, and the time to the find with a plan.
4. Tested, then removed: evolution with niches. The weights collapse with precise clues, but the evolution does not give a better map.
5. In parallel: ask CNSAS and the VVF for the "STATISTICA SAR" records.

## Sources

1. CNSAS, data 2025: <https://news.cnsas.it/disponibili-i-dati-2025-delle-attivita-del-soccorso-alpino-e-speleologico/>
2. Missing and uninjured persons 2025: <https://www.planetmountain.com/it/notizie/alpinismo/dati-2025-soccorso-alpino-8-percento-interventi-rispetto-2024.html>;
   2024: <https://www.trekking.it/news/soccorso-alpino-morti-dispersi/>
3. CNSAS, data 2018: <https://www.cnsas.it/wp-content/uploads/2019/04/Dati-2018-CNSAS.pdf>
4. CNSAS Veneto, activity 2022: <https://www.radioclub103.it/2023/02/22/soccorso-alpino-presentati-i-dati-dellattivita-2022-dati-in-aumento-soprattutto-fra-gli-escursionisti/>
5. CNSAS Veneto, activity 2025: <https://www.cnsas.veneto.it/archivio-comunicati/item/9388>
6. Soccorso Alpino Trentino, activity 2025: <https://soccorsoalpinotrentino.it/2026/04/01/i-dati-sullattivita-operativa-del-2025/>
7. VVF, yearbook 2024 (data 2023): <https://www.vigilfuoco.it/sites/default/files/2024-07/Annuario%20statistico%202024_1.pdf>; data 2022:
   <https://www.lavoripubblici.it/documenti2023/lvpb2/annuario-statistico-vvff-2022.pdf>
8. VVF, yearbook 2025 (data 2024): <https://www.vigilfuoco.it/sites/default/files/2025-10/ANNUARIO.STAT_2025_23092025_def_copertina.pdf>
9. VVF, yearbook 2026 (data 2025): <https://vigilidelfuoco.usb.it/fileadmin/archivio/vigilidelfuoco/comunicazioni_dipartimento/2026/ANNUARIO.STAT_2026.pdf>
10. Commissioner for missing persons, XXXIV report, 2025: <https://commissari.gov.it/media/ekeeaerm/xxxiv-relazione-anno-2025.pdf> (the find times include the first quarter of 2026)
11. CNSAS Veneto, archive of the press releases: <https://www.cnsas.veneto.it/archivio-comunicati>
12. Soccorso Alpino Trentino, news: <https://soccorsoalpinotrentino.it/>
13. VVF, TAS procedure for the search of a person, 2021: <https://www.fpcgil.it/wp-content/uploads/2021/07/23.05.2021-DCE-_-_Procedura_Operativa_TAS_RICERCA_PERSONA.pdf>
14. The Monviso case: <https://explorersweb.com/ai-solves-the-mystery-of-missing-italian-climber/>
15. VVF, open data, rescues ("Interventi effettuati del tipo Soccorsi e salvataggi"): <https://opendata.vigilfuoco.it/dataset/interventi-effettuati-del-tipo-soccorsi-e-salvataggi>
16. CNSAS Friuli-Venezia Giulia, statistics: <https://www.cnsas-fvg.it/statistica>
17. VVF, news: <https://www.vigilfuoco.it/media/notizie>
