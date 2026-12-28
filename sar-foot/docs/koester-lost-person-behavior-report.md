# Report: Koester, *Lost Person Behavior* (2008)

Source: `2008-Koester_Lost-Person-Behavior.pdf` (420 PDF pages; book page = PDF page − 20).
Seven readers each read one part of the text. The OCR dropped most table numbers, so the numbers come from page images.
Four reviewers then checked every number and claim against the page images (book pp. xiii–370) and added the missing values. Page numbers in brackets are book pages.
The alphabetical index, the contributor list and the end notes (book pp. 371–400) were not read.

The summary of the book is in `README.md`, section 1. This report gives the content in detail and then lists what sar-foot can use.

Units: distances are miles (km), measured in a straight line from the IPP (initial planning point).
Quartiles 25/50/75/95 % are the distances inside which that share of the subjects was found.
`n` is the sample size. Koester reports a statistic when `n` is 14 or more. Some tables still print values for smaller `n`
(motorcycle distance, n 13; despondent dispersion, n 6). Treat any value with `n` below 14 as an indication only.

## 1. Purpose and data

- The book answers "where to look", not "how to look". The aim is to send the right resource to the right place early.
- P(find) is about POA × POD (probability of area × probability of detection). If no team goes to the right area, P(find) is near zero.
- ISRID (International Search and Rescue Incident Database): 50 692 incidents, 40 sources, 7 countries (US 91 %, NZ 5 %, Canada 2 %, UK 1.4 %).
  Only 16 863 search incidents feed the statistics. There are 41 subject categories.
- Selection bias: ISRID holds cases that went to an organized SAR team, thus the hard cases. A database of parent reports would show far shorter distances.
- Fill rates are low (base: 30 708 unique cases, p. 27): distance from the IPP 24 %, elevation change 9 %, mobility time 6 %, dispersion angle 2 % (n 725), track offset 1 %.
- The tables give results for three groups: temperate, dry and urban (p. 76). Temperate and dry split again into mountain and flat (non-mountain, flat and hilly).
  In the temperate domain subjects go farther in mountains. In the dry domain there is no mountain/flat difference for all categories together (p. 77).
  Use the dry results for the polar domain and the temperate results for the tropical domain (p. 91). Water is a population-density class and a set of categories, not a table split.
- Terrain mix of the incidents: wilderness 68 %, rural 14 %, urban 9 %, suburban 2 %.
- Category choice order: (1) mental status, (2) age if 15 or younger, (3) activity. "Elderly" is not a category.
- Hikers and hunters are 39 % of the lost subjects. 67 % of the incidents are solo and 19 % are pairs.

## 2. What the statistics do not give (ch. 3, pp. 31–38)

- No weight for local history. Find locations repeat in one area: map them and add them to the preplan.
- No weight for decision points (trail junctions, social trails, game paths, drainage heads). Cornell and Heth: on a return route the errors are most likely in the middle of the route.
- No terrain analysis. In the worked example (p. 34) the planner expects most subjects to leave the trail and go downhill, some to follow a ridge and then a drainage,
  and some to contour until they reach a drainage. (Overall, ISRID has only 45 % downhill: see section 5.)
  A GIS map shows the area reachable in 2 h, the possible destinations within 4 h and the least-resistance lines (p. 35). This is close to a walk-time model.
- Maps do not show impassable vegetation. Subjects often make two or more bad decisions in a row.
- The most dangerous planner generalizes from one or two cases.

## 3. Overall findings (ch. 4, pp. 39–51)

| Topic | Finding |
|---|---|
| Search time | Median 3 h 10 min. 81 % end inside 12 h. 93 % end inside one day. Mean 16 h (long tail). About 20 % go beyond one operational period and need formal search theory; 8 % go beyond one day (p. 48). (The ch. 10 case study says about 5 %, p. 323.) |
| Mobility | Mobile and responsive 78 %; immobile and unresponsive 12 %; immobile and responsive 8 %; mobile and unresponsive 2 %. |
| Time against distance | No clear link between the time missing and the distance from the IPP (4 229 searches). |
| Groups | Groups are 34 % of searches. Well / injured / dead on arrival / no trace (p. 44): solo male (n 5 935) 76/9/12/3 %; adult plus child (n 508) 94/4/1/1 %. Solo subjects have the highest fatality and the most "no trace" outcomes. Adult–child groups travel shorter distances. |
| No trace | 88 % of the Alzheimer "no trace" cases later became fatalities. Count "no trace" with dead on arrival (p. 44). |
| Distance by scenario | Overdue subjects go farthest; despondent subjects the least (p. 47). |
| Scenarios | 11 scenarios (avalanche, criminal, despondent, evading, investigative, lost, medical, near-drowning, overdue, stranded, trauma). |
| Scenario lock | A planner who keeps only one scenario stops too early. Plan for two or three scenarios. |

## 4. The lost person strategies (ch. 5, pp. 53–59; Hill)

| Strategy | Content |
|---|---|
| Random traveling | Confused, no purpose, follows the path of least resistance. For most people only the first reaction; some lone school-age children continue (p. 53). |
| Route traveling | Follows a trail or drainage and hopes for a familiar place. Typical for children up to 12. Rarely effective. |
| Direction traveling | Goes cross-country on one heading and ignores trails and roads. Ends in the thickest woods. |
| Route sampling | Uses a trail junction as a base, tries each trail and returns. Older children. |
| Direction sampling | Uses a landmark as a base, goes out in several directions and returns. Often loses the base. |
| View enhancing | Climbs a hill, ridge or tree. Now also uphill for a phone signal. |
| Backtracking | Reverses the own track. Effective but rare. |
| Staying put | Recommended but rare. Hill: 2 of 800+ cases. ISRID: 28 %, mostly New Zealand data. |
| Doing nothing | Sits down passively. Often dementia. Not the same as staying put. |

In the dry domain, cross-country travel toward a landmark is much more common (p. 53). In ISRID the most common recorded strategies are "stayed put",
"travel aid" and "wandered" (p. 58).

The book also lists folk wisdom (for example "all streams lead to civilization"). Hashimoto et al. (2022) simulate six strategies:
random, route and direction traveling, staying put, view enhancing and backtracking. They leave out route sampling, direction sampling, folk wisdom and doing nothing.

## 5. Myths (ch. 6, pp. 61–73)

- **Handedness** does not predict the direction of the find. At an equal choice, 69 % of right-handed Americans turn right. Blindfolded walkers veer right in 55 % of cases (pp. 62–63).
- **Circling** is real only when cues are missing (night, fog, heavy precipitation). The time to complete a circle is 0.5 to 6 h.
- **Donut hole:** the distance from the IPP does not follow a bell curve. The density of finds is highest near the IPP.
  Example with Syrotuck's data for a hunter in flat terrain (p. 66): the 50 % between 0.9 and 2.2 mi lies in a ring of 12.7 sq mi,
  but the 50 % inside the 1.6 mi median lies in a circle of 8.0 sq mi. Search outward from the IPP.
  Pden stays high along trails and linear features far from the IPP; elsewhere it drops fast with distance (pp. 66–67).
  Do not use the median or the 75 % distance as the search limit.
- **Downhill:** not all subjects go down. ISRID (2 065 searches): up 34 %, same level 21 %, down 45 % (p. 68). Reasons for uphill: a cell-phone signal, a trail that only goes up.
  Dry-domain climbers go up in 67 % (p. 68); hikers go up in 48 % dry against 32 % temperate (p. 79).
- **Night travel** (Mitchell's data; ISRID does not record it), % that moved at night, California / dry / temperate (p. 70):
  hiker 29/40/32, hunter 43/47/82 (temperate n 35), skier 33/42/–.
- **Investigation does not always beat statistics.** Half of the subjects lie inside the median. Informants are often wrong, mostly about what the subject can do (p. 72).
- A mental-retardation subject is not just a lost child: such a subject gets confused at decision points and enters thick brush.

## 6. How to read the ISRID tables (ch. 7, pp. 75–90)

| Table | Rule of use |
|---|---|
| Distance from the IPP | A search that stops at the 50 % distance fails in about half of the cases. 75 % is the practical limit for a sector or area search (not for corridor, hasty or aerial tasks). 95 % is the containment zone, but also the least stable value (dementia, flat temperate: 95 % at 7.9 mi, maximum case 40 mi). Use a theoretical zone (speed × time) as a second limit. Distances are from the single IPP; a revised PLS or LKP would probably give shorter ones. Precision 0.1 mi or 0.1 km (pp. 76–78). |
| Children's home range | Cornell and Heth: how far urban children (not lost) walk alone, km at 25/50/75/90 % (p. 78). Age 3–4: 0.3/0.4/0.6/0.7; 5–6: 0.4/0.6/0.8/1.4; 7–8: 0.5/0.6/1.1/1.3; 9–10: 0.8/1.4/1.8/2.1; 11–12: 1.2/1.5/2.6/3.0. Urban dispersion medians for the same ages: 75/68/69/108/99° (p. 82). |
| Elevation change | Find elevation minus IPP elevation. Within 10 ft counts as the same level. Larger in the dry domain. |
| Mobility hours | Dry-domain subjects stay mobile about twice as long. Biased: dead and impaired subjects cannot be measured. |
| Dispersion angle | Angle off the line to the intended destination. All categories: temperate 2/30/76/140°, dry 20/48/95/171°. Open terrain gives larger angles. All dry data come from Alberta (Canadian Rockies), temperate data mostly from New York (p. 81). |
| Find location | Structure, road, linear feature (trail, power line, railroad; not road, not drainage), drainage, water, brush, scrub, woods, field, rock. |
| Track offset | Shortest distance to the nearest linear feature, for subjects not found on one. Only 351 data points, temperate and dry combined (p. 88). Dementia 4/15/71/307 m. The ch. 7 text says despondent 95 % within 500 m, but the despondent table (p. 174) gives 30/50/100/275 m (n 18). |
| Survivability | Do not use it as the main reason to stop a search. 99 % of the live finds come within about 50 h, but many survive longer. |

## 7. Statistics by subject category (ch. 8, pp. 91–293)

Distance from the IPP, miles, 25 / 50 / 75 / 95 %. Mountain = mountainous terrain. Flat = non-mountainous (flat and hilly; some tables say "Non-Mtn").
`–` means no data.

| Category | Terrain (n) | 25 % | 50 % | 75 % | 95 % |
|---|---|---|---|---|---|
| Hiker | temperate mountain (568) | 0.7 | 1.9 | 3.6 | 11.3 |
| | temperate flat (274) | 0.4 | 1.1 | 2.0 | 6.1 |
| | dry mountain (221) | 1.0 | 2.0 | 4.0 | 11.9 |
| | dry flat (58) | 0.8 | 1.3 | 4.1 | 8.1 |
| | urban (8) | – | 1.6 | – | – |
| Hunter | temperate mountain (355) | 0.6 | 1.3 | 3.0 | 10.7 |
| | temperate flat (465) | 0.4 | 1.0 | 1.9 | 8.5 |
| | dry mountain (138) | 1.3 | 3.0 | 5.0 | 13.8 |
| | dry flat (40) | 1.0 | 1.9 | 4.0 | 7.0 |
| Gatherer | temperate mountain (94) | 0.9 | 2.0 | 4.0 | 8.0 |
| | dry (14) | 1.0 | 1.6 | 3.6 | 6.9 |
| Horseback rider | all (17) | 0.2 | 2.0 | 5.0 | 12.2 |
| Child 1–3 | temperate mountain (58) | 0.1 | 0.2 | 0.4 | 2.8 |
| | temperate flat (61) | 0.1 | 0.2 | 0.6 | 2.0 |
| | dry (13) | 0.4 | 0.8 | 2.4 | 5.6 |
| | urban (17) | 0.1 | 0.3 | 0.5 | 0.7 |
| Child 4–6 | temperate mountain (38) | 0.1 | 0.5 | 0.9 | 2.3 |
| | temperate flat (90) | 0.1 | 0.4 | 0.9 | 4.1 |
| | dry (19) | 0.4 | 1.2 | 2.0 | 5.1 |
| | urban (25) | 0.06 | 0.3 | 0.6 | 2.1 |
| Child 7–9 | temperate mountain (38) | 0.5 | 1.0 | 2.0 | 7.0 |
| | temperate flat (79) | 0.1 | 0.5 | 1.3 | 5.0 |
| | dry mountain (18) | 0.3 | 0.8 | 2.0 | 4.5 |
| | urban (22) | 0.1 | 0.3 | 0.9 | 3.2 |
| Child 10–12 | temperate mountain (72) | 0.5 | 1.0 | 2.0 | 5.6 |
| | temperate flat (57) | 0.3 | 1.0 | 3.0 | 6.2 |
| | dry mountain (22) | 0.5 | 1.3 | 4.5 | 10.0 |
| | urban (18) | 0.2 | 0.9 | 1.8 | 3.6 |
| Youth 13–15 | temperate mountain (74) | 0.5 | 1.3 | 3.0 | 13.3 |
| | temperate flat (80) | 0.4 | 0.8 | 2.0 | 6.2 |
| | dry mountain (19) | 1.5 | 2.0 | 3.0 | 7.4 |
| Dementia | temperate mountain (95) | 0.2 | 0.5 | 1.2 | 5.1 |
| | temperate flat (175) | 0.2 | 0.6 | 1.5 | 7.9 |
| | dry mountain (14) | 0.6 | 1.2 | 1.9 | 3.8 |
| | dry flat (15) | 0.3 | 1.0 | 2.2 | 7.3 |
| | urban (336) | 0.2 | 0.7 | 2.0 | 7.8 |
| Despondent | temperate mountain (103) | 0.2 | 0.7 | 2.0 | 13.3 |
| | temperate flat (193) | 0.2 | 0.5 | 1.4 | 10.7 |
| | dry mountain (20) | 0.5 | 1.0 | 2.1 | 11.1 |
| | dry flat (14) | 0.3 | 1.2 | 2.3 | 12.8 |
| | urban (96) | 0.06 | 0.3 | 0.9 | 8.1 |
| Mental illness | temperate mountain (23) | 0.4 | 1.4 | 5.1 | 9.0 |
| | temperate flat (23) | 0.5 | 0.6 | 1.4 | 5.0 |
| | urban (38) | 0.2 | 0.4 | 0.9 | 7.7 |
| Mental retardation | temperate mountain (31) | 0.4 | 1.0 | 2.0 | 7.0 |
| | temperate flat (36) | 0.2 | 0.6 | 1.3 | 7.3 |
| | dry (21) | 0.7 | 2.5 | 5.4 | 38.9 |
| | urban (44) | 0.2 | 0.5 | 2.3 | 6.14 |
| Substance abuse | temperate (15) | 0.3 | 0.7 | 2.6 | 6.0 |
| | urban (6) | – | 1.2 | – | – |
| Worker | temperate mountain (29) | 0.6 | 1.2 | 2.0 | 7.3 |
| | temperate flat (11) | – | 0.4 | – | – |
| Autistic | temperate (20) | 0.4 | 1.0 | 2.3 | 9.5 |
| Mountain biker | temperate mountain (25) | 1.9 | 2.5 | 7.0 | 15.5 |
| | dry mountain (32) | 1.7 | 4.0 | 8.2 | 18.1 |
| Camper | temperate mountain (17) | 0.1 | 1.4 | 1.9 | 24.7 |
| | temperate flat (18) | 0.1 | 0.7 | 2.0 | 8.0 |
| | dry mountain (26) | 0.4 | 1.0 | 2.6 | 20.3 |
| Angler | temperate mountain (25) | 0.2 | 0.9 | 3.4 | 6.1 |
| | temperate flat (62) | 0.5 | 1.0 | 2.4 | 9.2 |
| | dry (15) | 2.0 | 6.0 | 6.5 | 8.0 |
| Climber | temperate (25) | 0.1 | 1.0 | 2.0 | 9.2 |
| | mountaineer (17) | 0.1 | 0.6 | 1.9 | 6.5 |
| | day climber (8) | 0.0 | 0.2 | 0.5 | 1.1 |
| Caver | all (7) | – | < 0.1 | – | – |
| Aircraft | from the last radar plot, "correlated" set (73) | 0.4 | 0.9 | 3.7 | 10.4 |
| Skier, Nordic | temperate mountain (29) | 1.0 | 2.2 | 4.0 | 12.2 |
| | dry mountain (41) | 1.2 | 2.7 | 4.0 | 12.1 |
| Skier, alpine | temperate mountain (16) | 0.7 | 1.7 | 3.0 | 9.4 |
| | dry mountain (8) | – | 3.0 | – | – |
| Snowboarder | mountain (31) | 1.0 | 2.0 | 3.8 | 9.5 |
| Snowshoer | all (7) | – | 1.0 | – | 3.0 (max) |
| Snowmobiler | temperate mountain (26) | 2.0 | 4.0 | 6.9 | 10.0 |
| | temperate flat (14) | 0.8 | 2.9 | 25.5 | 59.7 |
| | dry mountain (22) | 1.0 | 3.0 | 8.7 | 18.9 |
| Runner | temperate (14) | 0.9 | 1.6 | 2.1 | 3.6 |
| Extreme sports | all (8) | 0.3 | 1.6 | 3.5 | 8.3 |
| Motorcycle | (13) | 4.0 | 7.2 | 10.8 | 15.0 |
| ATV | temperate mountain (19) | 1.0 | 2.0 | 3.5 | 5.0 |
| Vehicle | all (84) | 1.2 | 3.1 | 7.8 | 38.8 |
| 4WD | all (19) | 0.0 | 3.3 | 6.4 | 11.6 |
| Abandoned vehicle (subject on foot) | all (11) | 0.4 | 1.3 | 2.8 | 5.6 |
| Powered boat | all (45) | 0.1 | 0.9 | 3.1 | 6.6 |
| Non-powered watercraft | all (34) | 0.2 | 1.2 | 4.6 | 9.7 |

Other values:

| Category | Find location | Other facts |
|---|---|---|
| Hiker | linear 25–31 %, road 13–17 %, drainage 12–18 % | Lost 68 %. 56 % of lost cases are errors at a decision point. Elevation: 52 % down, 32 % up (dry 48 % up). Dispersion median 23° (dry 47°). Mobility median 3 h (dry 8 h). Track offset 50/100/238/424 m (n 40). Alive: 97 % of those found within 24 h, 49 % of those found after 96 h. |
| Hunter | road 33 % (dry 52 %), water 20 % (dry 8 %); n 52 / 75 | Lost 70 %. Night travel 40–80 %. A third self-rescue. Elevation 46 % down, 32 % up, 22 % same. Dispersion median 45°. Mobility median 4 h, 95 % 26 h (dry 12 h, 46 h). Track offset 50/100/200/380 m (n 17). |
| Gatherer | road 30 %, linear 30 %, drainage 20 % (n 10) | Mushroom pickers 70 %. Eyes on the ground, they leave trails. Lost 81 %. 83 % alone. |
| Camper | road 36 %, linear 27 % (n 11) | Car campers only; backpackers are hikers. Lost 59 %. Heavy 95 % tail. |
| Angler | water 38 %, linear 19 % (n 16) | Mobility median 2 h. Dispersion median 50°. |
| Child 1–12 | structure 29 % (urban 56 %), road 15 %, linear 14 %, woods 13 % | Elevation: 36 % down, 33 % up, 31 % same (dry 51/29/20). Dispersion median 23° (ages 1–6), 40° (7–12); 95 % about 137–146°. Mobility median 1 h (1–9), 3 h (10–12). Alive: 95–98 % of those found within 24 h. Ask for the farthest distance the child walked alone. |
| Youth 13–15 | structure 25 %, road 21 %, woods 19 % | Hiker distances apply when the youth hikes. Elevation 43 % down, 37 % up, 20 % same. Mobility median 3.5 h. Dispersion median 6° (n 9). Reflex task: cut for sign at shortcuts and switchbacks. |
| Dementia | structure 20–35 %, road 18–36 %, woods 17 %, field 14 % | Lost 96 %. Travels straight until stuck. 66 % cross or leave a road. Elevation 42 % down, 19 % up, 39 % same. Mobility median 0.25 h (95 % 18 h). Dispersion 11/23/66/70° (n 11). Track offset 4/15/71/307 m. Only 1 % answer a shout. Text: fatal in 25 % if not found in 24 h (the table shows 77 % alive among those found after 24 h). Find the exit door. |
| Despondent | structure 26 %, woods 25 %, water 15 % | Two patterns: just out of sight, or a scenic place. Elevation 36 % down, 31 % up, 33 % same. Mobility median 2 h (95 % 20 h). Dispersion median 0° (n 6). Track offset 30/50/100/275 m (n 18). Alive: 75 % of those found within 24 h, 11 % of those found after 96 h. Passive containment fails. |
| Mental illness | structure 15 % (urban 65 %), road 24 %, linear 24 % | Evading 57 %. Few enter thick brush. Alive: 80 % of those found after 96 h (n 5). Track offset median 23 m. |
| Mental retardation | structure 24 % (urban 57 %), woods 31 % | Lost 93 %, unresponsive. Track offset 11/15/49/230 m. Alive 20 % beyond 72 h (n 5). |
| Autistic | structure 45 % (urban 70 %) | Attracted to water, lights, transport. Track offset median 15 m (n 8). Not responsive to a shout. |
| Mountain biker | linear 36 % | Lost 52 %, overdue 27 %. Dispersion dry median 37°. Find the vehicle first. |
| Climber | rock 27 %, water 27 % | Mountaineers: overdue 39 %, mobility median 5.5 h. Day climbers: lost 49 %, trauma 26 %. Temperate elevation: 50 % same level. Dry dispersion median 28°. Treat the climb site as the immediate area. |
| Snow sports | linear: alpine skier 30 % (n 10), Nordic skier 50 % (n 4, preliminary), snowmobiler 14 % temperate, 17 % dry; snowboarder: no table | Skiers lost 53–90 %. Snowshoers: 75 % go downhill. Avalanche burial of a snowmobiler: 53 % uphill of the sled, 26 % downhill, 14 % underneath. Average distance from the sled: 36 ft uphill, 48 ft downhill. |
| Aircraft | – | Last radar plot within 30 mi in 75 % of cases. Jets: median 1.2 mi. Helicopters: median 21.2 mi. 79 % within 10 nm of the track (NTAM). |
| Water | – | See section 10. |
| Worker | – | Lost 52 %, overdue 28 %. Work-dictated routes. Very large track offsets: 212/1000/2558/7345 m (n 10). Mobility 3/7/10/19 h. |
| Vehicle | road 40 % | Rarely lost (1 %). Search along the road for the place where it left. 4WD: road 64 %. |
| Abandoned vehicle | structure 29 %, road 29 %, linear 14 %, water 14 % | The subject leaves the vehicle on foot. Lost 42 %, fatality 21 %. |
| Motorcycle | road 41 %, linear 35 % | |
| Substance abuse | structure 35 % (urban 63 %) | Lost 76 %. Drawn to water. Fatality 42 % urban, 22 % wilderness. |
| Abduction | – | US study median 1.5 mi, ISRID median 10 mi (n 15). 80 % within 50 yd of a road. Treat the site as a crime scene. |

Every category page ends with the same two lists: *Initial Reflex Tasking* and *Additional Investigative Questions*.
Reflex tasking always has the same parts: investigation (questionnaire), containment, IPP, travel corridors, hub, high-probability places.

## 8. Initial planning: the bicycle wheel (ch. 9, pp. 295–302)

| Part | Content |
|---|---|
| Axle | Mark and keep the IPP. Search the locale at once. Search a structure, then search it again. Sign-cutters, trackers, tracking dogs. |
| Hub | Immediate area. Search thoroughly from the IPP to the 25 % distance when that distance is less than 0.2 mi (0.3 km) (p. 299). The text bases the immediate area on the 25 % or 50 % distance (p. 298). The "300 m search" has no special value. |
| Rim | Containment: the 50 % and 95 % rings from the tables, then reduce by deduction. Road blocks, patrols, camp-ins. |
| Spokes | Travel corridors: trails, roads, drainages, ridges. A typical search has about twelve. Subjects beyond the 75 % ring often use them. |
| Reflectors | Attractions, destinations, high hazards, historic find places. |

A planner needs 10–15 minutes to draw the task map. It gives 10–15 initial tasks, often more than the teams available. Half of the searches end within 3 h.
Send small teams to "bridges" and trail junctions that lead into deep wilderness. The required planning data are listed on p. 297.
Quick consensus: two to four experts, two to five minutes, the incident commander speaks last.

## 9. Formal probability of area (ch. 9, pp. 303–319)

- **Maritime** search uses Monte Carlo drift runs (SAROPS) and a probability grid. Ground search has no such physics: the location depends on behavior.
- **Ground software in 2008:** CASIE, First Response Incident Command, Incident Commander Pro, Probability Mapper (Bayesian network prototype), Find!
  No tool makes an automatic POA map.
- **Rings are a poor shape** (pp. 302–306). Real dementia data put more mass near the IPP than a circular normal, with peaks at rounded distances.
- **Models in ISRID** that a tool can combine into one picture (p. 308): ring distance, dispersion angle, elevation change, track offset, mobility time, find-location terrain.
  The mobility data give "a distance model limited by actual mobility". Find-location terrain can be matched to land-cover data (LANDSAT).
  Track offset is the ground analog of the maritime line datum and is "particularly powerful" for subjects at the 75 % ring and beyond.
- **Model and consensus together** (p. 309): "Only fools would trust a purely computer-derived POA map" on land. The best result uses both, so a tool should accept a consensus layer.
- **Segments.** A grid does not suit ground search. Use planning regions: "typically 6–12" (p. 310) or "five to twelve" (glossary, p. 367).
  Regions follow the scenarios; trails and roads are often regions of their own. Boundaries must be easy to find on the map and in the field.
  Split the regions into searchable segments of 32–65 ha (80–160 acres), 2–6 h of work for one task. Segment POA = region POA × segment area / region area.
  A 5 km radius gives more than 100 segments of 65 ha, thus regions come first.
- **Consensus methods** (pp. 310–312): Mattson, modified Mattson (O'Connor), modified O'Connor, simplified modified Mattson, proportion-based.
  Four elements: diversity, independence (secret ballot), decentralization, aggregation. Family members do not join the meeting.
- **Scenarios and categories** (pp. 313–316): weight the scenarios (Hill, Cooper worksheets: "the ideal procedure"). Blend two categories when both fit (example: 50 % hunter, 50 % despondent).
  There is no "other" category: use the best-match table.
- **Open system.** Some probability lies in the "rest of the world" (ROW). Example: the lost scenario at the 95 % range gives ROW 5 %; add a 10 % investigative scenario and ROW is about 15 %.
  A high ROW calls for more investigation. ROW goes up in proportion after each task. Only investigation or a larger search area lowers it.
  After a cumulative POD of 50 %, read the result as "50 % chance that the team missed the subject in the area".
- **Task ranking.** Pden = POA / area. POS = POA × POD. PSR = POS / searcher hours. Pden is enough when the terrain is similar; use PSR when search rates and sweep widths differ.
  Example: a trail (5 km × 1 m, POA 10 %) has Pden 20 against 0.88 for the 25 % ring. After snow (5 h/km) the ring wins on PSR (0.06 against 0.004). On the trail a helicopter (15 min, POD 10 %, PSR 0.04) beats the ground team.
- **Shift of POA.** After a task: new POA = old POA − POA × POD = POA × (1 − POD). Normalization does not change the proportions (p. 318).
  After normalization (with ROW in the sum) this is the Bayes update for "searched, not found".
  Note: the book gives the trail team POD as 0.99 on p. 317 and as 95 % on p. 318.

Case study (pp. 321–327): a 45-year-old man with a mental illness. Only about 5 % of searches need formal search theory, and this was one.
Evading was likely; 50 % of such finds are within 23 m of a linear feature. Survival for mental illness: 77 % at 48 h, 80 % beyond 96 h.
The road corridor had the highest POA, but a trail had the highest Pden (full table on p. 325). Tasks named the culverts explicitly.
Facing day five, cumulative POS was only 51 %, so the team did not suspend the search. Result: found alive in a culvert under the road (segment B4) after 114 h.
Koester adds (p. 326) that it "would not be unreasonable for 5 % of the book to be wrong".

## 10. Water, and other special categories (pp. 252–293)

- **Still lake, no wind:** 50 % of the bodies lie within 3 m of the IPP. The 95–99 % radius equals the water depth.
  Air-scent dog data (n 16): 50 % at 20 yd, 95 % at 500 yd (pp. 278, 282).
- **Leeway:** for wind below 6 kt, drift speed = coefficient × wind speed (p. 283). Example: 4 kt × 0.028 × 6 h = 0.672 nm.
  For wind of 6 kt or more, drift = slope × wind + intercept (p. 284). Each object type also has a divergence angle (person in the water: 18–30°).
- **River:** the current dominates. Sink rate 1.5 ft/s in salt water, 2–2.5 ft/s in fresh water. Distance while sinking = sink time × current.
  Dog data (n 26): 50 % at 0.8 mi, 95 % at 8.0 mi; mean 1.1 mi, or 0.8 mi without the maximum case. The km column of this table (1.0 / 6.4) does not match the miles (p. 282).
- **Flood** (n 9 in the miles table, 10 in the header): 2/12/17/38 mi, maximum 40 mi (pp. 280, 282).
- **Person in the water:** fatality 25 %. 4 % reach the shore, so search the banks for exit points (pp. 276, 285). Body resurface time depends on water temperature (table p. 278).
- Citizens under-estimate distances on water by at least 25 %.
- **Urban entrapment:** survivors lie in voids set by the collapse type (V-shaped, lean-to, pancake, A-frame, cantilever; p. 265). In half of 26 earthquakes nobody was found alive after 4.2 days.
- **Parachute drift** (BASE): table by height and wind, for example 6 000 ft at 20 kt gives 1.7 mi.
- **Substance abuse:** drawn to water (p. 256). Structures are the top find location. Fatality 42 % urban, 22 % wilderness.

## 11. Appendixes, abbreviations and glossary (pp. 329–370)

- **Missing person questionnaire** (App. A): a full list of input fields (identity, clothing, electronics, route, health, mental state, hobbies, social media). Good base for a data schema.
- **Cell phones** (App. B):
  - Phase I sends the 911 centre only the phone number and the PANI code (the tower, maybe the sector). A sector is typically 120°.
    Some networks also measure timing advance (a 554 m band) and signal strength, but Phase I does not send them (p. 340).
  - Phase II gives a position. FCC accuracy (p. 342): handset 67 % within 50 m and 95 % within 150 m; network 67 % within 100 m and 95 % within 300 m.
  - The GPS fix can be the last stored one and thus old (Mt. Hood 2006).
  - Billing records are permanent. Coverage maps show where the signal can reach and thus narrow the POA.
  - Pings last 24 h. File the exigent-circumstances request early.
- **Abbreviations** (pp. 359–362) and **glossary** (pp. 363–370): exact definitions of IPP (does not move), PLS, LKP, datum, track offset, dispersion angle, directionality, maximum zone, POA, POD, POS, PSR, Pden, ROW, scenario lock.

## 12. Use in sar-foot

| Book content | Use |
|---|---|
| Quartile distances per category and terrain | A distance prior around the IPP. Fit one distribution per category (log-normal, as SAREnv does). Use mountain, flat and dry values separately. |
| Track offset and find location | The share of finds on linear features and the offset decay. This replaces a pure Euclidean term. Compare with Jacobs' PDEN table. |
| Elevation change | A prior for up, same and down. Hikers: 52 % down. The dry domain goes up more. |
| Dispersion angle | A wedge around the intended direction, when the destination is known. Wide for hikers, narrow for despondent and dementia subjects. |
| Mobility hours | A time limit on the reach: the distance model stops when the subject stops. |
| Walk model | Koester has no speed table. Use the 2 h and 4 h reach idea with the engine walk model. |
| Strategies | Six of the strategies are the behaviors of the agent model of Hashimoto et al. |
| Reflex tasking | A rule-based initial plan: hub at the 25 % distance (when it is short), spokes along trails and drainages, rings at 50 % and 95 %. A good baseline planner. |
| Task ranking | PSR = POA × POD / time. Use it to compare foot teams and helicopters. |
| POA shift | new POA = POA × (1 − POD), normalized with a ROW bucket: the Bayes update. |
| POA map | Combine the ISRID models, then let a consensus layer adjust them (p. 309). |
| Segments | 32–65 ha, 2–6 h per task. This matches a foot team, not a UAV. |

## 13. Limits

- 91 % of the data are from the US; the rest mostly from New Zealand, Canada and the UK. There is no continental European data:
  Swiss data came after the 2007 compile that the statistics use (p. 23). The "mountain" class mixes all mountain ranges: the Alps (Trentino) are not a class of their own.
  The dry-domain values come from few cases.
- Many cells have `n` below 30. Climber, horse rider, runner, caver and snowshoer have very small samples. Gatherer has a good distance sample (n 94) but a small find-location sample (n 10).
- Distances are straight lines from the IPP. Users round them: the dementia data show peaks at round distances (p. 302).
- The model for the interaction of terrain and distance is missing. Jacobs (2015) starts to fill the gap.
- The book contradicts itself in a few places: despondent track offset (500 m in ch. 7, 275 m in the table), the share of searches that need formal theory (20 % on p. 48, 5 % on p. 323),
  the number of planning regions (6–12 or 5–12), the trail team POD (0.99 or 95 %),
  the dry-domain climbers (p. 68: 67 % go up; the table on p. 157: 22 % up, 66 % down, 11 % same).
- Checked again on the page images (Dec 28, 2026): the distances, elevation, mobility, find locations and status of every category in `sarfoot/prior.py`.
  Not checked again: the urban rows of child 4–6, 7–9, 10–12 and youth 13–15 (the code does not use them).
