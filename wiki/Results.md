# Results

This page has the experiments that count: the ones in the course report. The older ones are in the [Results archive](Results-archive.md).

**In short**

- **CC is the best planner in this test** (13 of 17 areas), and its lead over hill climbing with the same operators is significant.
- **The greedy fill and the population both help.** Of the 3.3 points that CC gains over the plain hill climbing, the fill alone gives 1.4. The other 1.9 come from the population.
- **Where the trails are dense, stay on them**: on 13 of 17 areas, a plan only on the trails keeps 79–100 % of the find.
- No plan reaches more than about two thirds of the upper bound.

**Setup**: 4 teams, 4 hours, each team one searcher with the sight range and the POD of its cover ([Search problem](Search-problem.md#sight-range-and-pod)). A team walks at 0.68 × Tobler's speed on the trails and at 0.40 × off them
([the speed of a team](Search-problem.md#the-speed-of-a-team)), checks each place within 30 m of its track, and is back at the base by the end. The prior is [Koester's hiker](Lost-person-prior.md).
A score is a share of the upper bound (`Problem.bound()`): no plan can reach 100 %.

## Final experiments

`scripts/final.py` (Dec 28, commit 8cc7acd), for the course report ([how to build it](Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report)): 17 areas, 10 seeds, 5000 evaluations, 20 m cells.
The fitness is `pos`, without a discount (`late=1`), and the teams start on the trail nearest to the IPP. The methods were chosen on 21, 20, 16 and 23. The other 13 areas were not used for it: Chegul, Povo,
R1–R4 (the first four random points in Trentino-Alto Adige with a trail within 300 m) and seven SAREnv areas in other mountains.

### One objective: the find

`pos` as a share of the bound, in % (mean ± sd). The reference is `climb` with `fill=True`: greedy uses the time left after each move, as in the children of the GA and CC.
**+**, **–**: significantly better or worse than this reference (Mann–Whitney, Holm's correction, 0.05); p: over the areas (Wilcoxon, Holm).

| Area | greedy | climb | climb + fill | GA | CC | ACO |
|---|---|---|---|---|---|---|
| 21 Val Gardena | 49.7 | 55.7 ± 0.3 | 57.1 ± 1.0 | 56.7 ± 0.6 | **57.3 ± 0.8** | 55.9 ± 0.6 |
| 20 Austria | 59.0 | 63.2 ± 0.5 | 64.1 ± 0.8 | 63.5 ± 0.5 | **64.8 ± 0.9** | 63.3 ± 0.7 |
| 16 Switzerland | 44.1 | 50.3 ± 1.2 | 50.4 ± 1.6 | **54.0 ± 1.5** **+** | 53.7 ± 1.7 | 52.9 ± 0.6 **+** |
| 23 Switzerland | 49.4 | 57.4 ± 1.3 | 58.7 ± 0.7 | **59.4 ± 1.3** | 59.4 ± 1.3 | 58.6 ± 1.0 |
| Chegul | 46.2 | 54.7 ± 1.5 | 56.2 ± 1.4 | 56.9 ± 1.2 | **58.1 ± 0.8** | 57.2 ± 0.6 |
| Povo | 53.3 | 59.3 ± 0.8 | 59.9 ± 1.0 | 60.1 ± 0.5 | **60.9 ± 0.6** | 59.0 ± 0.5 |
| 17 French Alps | 39.6 | 47.9 ± 1.2 | 49.4 ± 0.9 | 50.5 ± 1.0 | **51.0 ± 0.9** | 49.4 ± 0.7 |
| 25 Carpathians | 36.4 | 47.4 ± 1.0 | 47.8 ± 0.6 | 50.5 ± 1.1 **+** | 49.6 ± 1.3 | **51.7 ± 0.3** **+** |
| 27 Scotland | 37.6 | 38.7 ± 0.7 | 39.2 ± 0.7 | 46.8 ± 1.9 **+** | **47.0 ± 1.8** **+** | 44.3 ± 0.8 **+** |
| 46 Sierra Nevada | 28.9 | 35.9 ± 1.4 | 37.7 ± 1.4 | 38.7 ± 0.8 | **39.1 ± 0.6** | 36.6 ± 0.2 |
| 47 Cazorla | 43.4 | 45.3 ± 0.1 **–** | 47.0 ± 0.3 | 47.6 ± 0.6 | **48.4 ± 0.7** **+** | 47.5 ± 0.6 |
| 51 Sardinia | 41.2 | 42.8 ± 0.0 **–** | 48.2 ± 0.9 | 49.7 ± 1.4 | **50.7 ± 1.5** | 49.1 ± 1.2 |
| 56 Aspromonte | 31.7 | 36.7 ± 2.0 | 38.0 ± 1.3 | 40.8 ± 1.3 | **42.6 ± 1.1** **+** | 40.8 ± 0.6 **+** |
| R1 | 50.3 | 55.5 ± 0.8 **–** | 57.7 ± 1.1 | 57.2 ± 0.7 | **58.2 ± 0.9** | 56.7 ± 0.5 |
| R2 | 44.5 | 51.3 ± 1.6 | 52.6 ± 1.0 | 52.2 ± 0.9 | **53.4 ± 0.4** | 51.1 ± 0.9 |
| R3 | 41.0 | 46.5 ± 1.0 | 47.2 ± 0.9 | 48.2 ± 1.1 | **48.6 ± 0.6** | 47.6 ± 0.3 |
| R4 | 50.9 | 55.9 ± 1.1 | 56.6 ± 1.4 | **57.9 ± 1.3** | 57.6 ± 1.0 | 56.2 ± 0.7 |
| mean | 44.0 | 49.7 | 51.1 | 52.4 | 53.0 | 51.6 |
| mean rank | – | 4.9 | 3.2 | 2.2 | 1.3 | 3.4 |
| p | – | < 0.001 | – | 0.004 | < 0.001 | 0.644 |

![The find of greedy, hill climbing with the fill, and CC on the 17 areas. CC is the farthest to the right on each area](img/areas.png)

*The same numbers for three planners. The area changes the score more than the planner does. The lead of CC is small on many areas, and large in Scotland and Aspromonte.*

- **CC is 1.9 points better than `climb` with the fill** (p < 0.001). It has the higher mean on every area, but on a single area the lead is significant only on 3 of 17. The lead is not smaller on the areas that were not used for the choice (2.1 points, against 1.2).
- **The fill is worth 1.4 points** (p < 0.001). Against the plain `climb`, CC is significantly better on 15 of 17 areas.
- The GA is also better than `climb` with the fill (+1.3 points, p = 0.004). ACO is better on 4 areas, but not over all of them (p = 0.644), and it is the slowest: 11 s for each run, CC 7 s.
- CC leads from the start of the run: by 1.1 points after 1000 evaluations, by 1.9 after 5000.

  ![The find against the number of tested plans, for five planners. CC is on top from the start; ACO starts low and passes hill climbing with the fill after about 3000](img/progress.png)

  *The mean of the 17 areas. Hill climbing with the fill stops early. CC still improves a little at 5000. The axis does not start at 0.*

- CC finds 10–36 % more than greedy.
- **With SAREnv's discount** the differences are small. Against `climb` with the fill: CC +0.4 points (p = 0.060), the GA +0.3 (p = 0.132), ACO −0.6 (p = 0.128). Only the plain `climb` is
  significantly worse (−0.4, p = 0.015). After four hours a find is worth 5 % there. So mostly the first tasks count, and greedy already chooses them well (a probable reason, not tested).

**The older version of this page** (10 areas, 30 m cells, the old walk model) said that CC is only level with `climb` with the fill (+0.4 points, p = 0.059). The model and the areas both changed since then, so we cannot say which of the two made the difference.

### Two objectives: the find and the hours off the trails

Left: the hypervolume of the fronts of `pos` and the team-hours off the trails, from 0 to those of the greedy plan (1: the bound with no exposure). Weighted climb: `climb` on `pos` − w × hours, ten weights, the same start plans and the same
evaluations in total. Right: CC with all teams on the trails (`p.at_level(1)`). They leave the trails only for a check within 30 m; the minutes of a check do not count.

| Area | careful greedy | weighted climb | NSGA-II, no levels | NSGA-II | CC: off the trails | CC only on trails: off them | its find, of CC's | NSGA-II, same hours |
|---|---|---|---|---|---|---|---|---|
| 21 Val Gardena | 0.459 | 0.527 | 0.498 | **0.536** | 5.4 h | 0.1 h | 89 % | 85 % |
| 20 Austria | 0.593 | 0.633 | 0.610 | **0.641** | 2.9 h | 0.0 h | 100 % | 99 % |
| 16 Switzerland | 0.414 | 0.466 | 0.484 | **0.494** | 7.2 h | 0.0 h | 79 % | 76 % |
| 23 Switzerland | 0.474 | 0.559 | 0.502 | **0.573** | 4.3 h | 0.1 h | 96 % | 93 % |
| Chegul | 0.474 | 0.548 | 0.517 | **0.559** | 1.5 h | 0.1 h | 95 % | 93 % |
| Povo | 0.514 | 0.580 | 0.581 | **0.595** | 1.2 h | 0.1 h | 98 % | 97 % |
| 17 French Alps | 0.329 | 0.448 | 0.442 | **0.481** | 2.1 h | 0.2 h | 100 % | 98 % |
| 25 Carpathians | 0.283 | 0.338 | 0.247 | **0.342** | 11.3 h | 0.0 h | 50 % | 50 % |
| 27 Scotland | 0.176 | 0.252 | 0.249 | **0.257** | 13.5 h | 0.0 h | 1 % | 1 % |
| 46 Sierra Nevada | 0.267 | 0.359 | 0.349 | **0.377** | 2.9 h | 0.0 h | 95 % | 92 % |
| 47 Cazorla | 0.224 | 0.395 | 0.316 | **0.399** | 6.0 h | 0.0 h | 34 % | 34 % |
| 51 Sardinia | 0.371 | 0.457 | 0.465 | **0.475** | 2.8 h | 0.0 h | 80 % | 80 % |
| 56 Aspromonte | 0.307 | 0.389 | 0.399 | **0.408** | 3.2 h | 0.0 h | 81 % | 81 % |
| R1 | 0.354 | 0.458 | 0.334 | **0.468** | 2.9 h | 0.0 h | 27 % | 27 % |
| R2 | 0.316 | 0.432 | 0.420 | **0.472** | 1.8 h | 0.3 h | 99 % | 96 % |
| R3 | 0.383 | 0.440 | 0.443 | **0.451** | 4.4 h | 0.0 h | 89 % | 88 % |
| R4 | 0.444 | 0.542 | 0.498 | **0.555** | 2.2 h | 0.0 h | 94 % | 92 % |
| mean | 0.375 | 0.460 | 0.433 | 0.476 | 4.4 h | 0.1 h | 77 % | 75 % |

![One small chart per area: the find against the hours off the trails. On most areas the curve is flat near 100 %, in the Carpathians and in Scotland it rises slowly](img/off-trails.png)

*Is it worth it to leave the trails? In the first two rows, almost nothing or little. In Cazorla and R1, one or two hours are sufficient for most of the find. In the Carpathians and in Scotland, each hour off the trails counts.*

- **NSGA-II is better than the weighted climb on 17 of 17 areas**, and significantly on 17 (over the areas p < 0.001). The difference is small: 0.015 on average.
- With a quarter of the hours off the trails of the CC plans, it keeps 88 % of their find (37–99 %); with half of them, 94 %. Its best find is 3 % below CC's.
- Without the level per team, NSGA-II is worse than the weighted climb on 12 areas: greedy fills the time left of each child, and it adds zones off the trails.
- **Only on the trails** is a good plan on 13 areas. On 25, 27, 47 and R1 it keeps only 1–50 %: there, the trails lead to little of the probability.
- Chegul, Povo and R1–R4 are not a clean test for NSGA-II: its first version was judged on them.

### What a coordinator checks

The CC plans see 58 % (33–78 %) of the probability of the best cells that hold half of the map. CNSAS asks that the first cycle covers all primary zones. A team gets 1 to 18 tasks, and 72 % of
the tasks are trail walks.

### Checks of the simulator

A sum over the cells by geometry only gives the same `pos` as the simulator on all 17 areas (difference below 1e-9). On 17 small cases (7 hubs, 2 teams, 2 hours, all plans
enumerated), the mean share of the optimum with 1000 evaluations is: greedy 83.5 %, `climb` 97.8 %, with the fill 98.6 %, GA 99.8 %, CC 98.8 %, ACO 99.7 %.

## Reproduce

```bash
cd sar-foot
python scripts/final.py && python scripts/report.py
```

Options, time and memory: [Commands](Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report).

Next: [Limits and next steps](Limits-and-next-steps.md).
