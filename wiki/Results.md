# Results

This page has the experiments that count: the ones in the course report. The older ones are in the [Results archive](Results-archive.md).

> **The big tables are from an older version of the model** (Dec 25: 30 m cells, a prior after a first search of the start area, and teams that could cross steep
> ground). The [check](#final-experiments) of Dec 28 is newer, but it has only one seed on two areas, and it is also from before the present [walk model](Search-problem.md#the-speed-of-a-team)
> and the [30 m rule for checks](Search-problem.md#the-problem) (commit 2ff39ef). A full new run comes next.

**In short**

- CC has the best mean of the planners in this test (HGS was not in it: refer to [long runs](Results-archive.md#long-runs)).
- Most of its lead over plain hill climbing comes from the greedy fill, not from the population. Hill climbing with the same fill is level with it.
- No plan reaches more than about two thirds of the upper bound.

**Setup**: 4 teams, 4 hours, each team one searcher with the sight range and the POD of its cover ([Search problem](Search-problem.md#sight-range-and-pod)). In these runs a team searches at 2 km/h off the trails, walks at
Tobler's speed on them, and is back at the base by the end. The prior is [Koester's hiker](Lost-person-prior.md). A score is a share of the upper bound (`Problem.bound()`): no plan can reach 100 %.

## Final experiments

`scripts/final.py` (Dec 24), for the course report ([how to build it](Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report)): 10 areas, 10 seeds, 5000 evaluations, 4 teams, 4 hours, 30 m cells.
The fitness is `pos`, without a discount (`late=1`), and the teams start on the trail nearest to the IPP. The methods were chosen on 21, 20, 16 and 23. Chegul, Povo and
R1–R4 (the first four random points in Trentino-Alto Adige with a trail within 300 m) were not used for it. The experiments before these are in the [Results archive](Results-archive.md).

**One objective**: `pos` as a share of the bound, in % (mean ± sd). The reference is `climb` with `fill=True`: greedy uses the time left after each move, as in the children of the GA and CC.
**+**, **–**: significantly better or worse than this reference (Mann–Whitney, Holm's correction, 0.05); p: over the areas (Wilcoxon, Holm).

| Area | greedy | climb | climb + fill | GA | CC | ACO |
|---|---|---|---|---|---|---|
| 21 Val Gardena | 53.6 | 60.3 ± 0.7 – | **61.7 ± 0.5** | 61.2 ± 0.3 | 61.6 ± 0.6 | 59.9 ± 0.7 – |
| 20 Austria | 56.6 | 61.2 ± 0.8 – | 62.9 ± 0.8 | 62.7 ± 1.1 | **63.5 ± 0.7** | 62.5 ± 0.7 |
| 16 Switzerland | 52.9 | 58.4 ± 0.6 – | 60.6 ± 0.7 | 60.4 ± 0.8 | **61.3 ± 0.5** | 60.1 ± 0.9 |
| 23 Switzerland | 53.6 | 58.1 ± 0.6 – | 59.4 ± 0.9 | 59.0 ± 0.7 | **59.9 ± 0.6** | 58.9 ± 0.6 |
| Chegul | 43.9 | 46.5 ± 0.3 | 47.3 ± 0.7 | 47.8 ± 0.8 | 47.7 ± 0.5 | **47.9 ± 0.4** |
| Povo | 54.6 | 57.4 ± 0.4 – | **58.6 ± 0.6** | 58.2 ± 0.4 | 58.3 ± 0.3 | 56.5 ± 0.3 – |
| R1 | 46.3 | 50.7 ± 1.1 | 52.4 ± 0.7 | 52.1 ± 0.8 | **52.5 ± 0.5** | 51.4 ± 0.8 |
| R2 | 49.2 | 52.6 ± 0.8 | 53.5 ± 0.9 | 53.4 ± 0.9 | **54.3 ± 0.6** | 51.9 ± 0.7 |
| R3 | 44.9 | 49.6 ± 0.9 – | 51.4 ± 0.7 | 51.7 ± 0.7 | **52.2 ± 0.6** | 51.2 ± 0.4 |
| R4 | 49.0 | 55.4 ± 1.9 | 57.3 ± 0.7 | 57.4 ± 0.5 | **57.8 ± 0.6** | 56.0 ± 0.6 – |
| mean | 50.4 | 55.0 | 56.5 | 56.4 | 56.9 | 55.6 |
| mean rank | – | 4.7 | 2.2 | 2.7 | 1.4 | 4.0 |
| p | – | 0.008 | – | 0.275 | 0.059 | 0.059 |

- **The fill gives most of the gain, not the population.** CC is 1.9 points better than the plain `climb`, and the fill alone gives 1.5 of them (p = 0.008). CC keeps a lead of 0.4 points over `climb`
  with the fill: not significant on any area, and p = 0.059 over the areas. The lead is similar on the areas that were not used for the choice (0.4 points, against 0.5). The GA is level with it.
- The first version of these experiments had only the plain `climb` as the baseline. Against it, CC was significantly better on 9 of 10 areas.
- CC finds 7–18 % more than greedy, `climb` with the fill 7–17 %.
- **With SAREnv's discount** CC is level with `climb` with the fill (−0.1 points, p = 0.465). The GA (−0.2, p = 0.018) and ACO (−1.3, p = 0.008) are worse. The fill gives 0.1 points there. After one hour
  a find is worth 47 %, after four hours 5 %. So mostly the first tasks count, and greedy already chooses them well (a probable reason, not tested).

**Check on newer code** (Dec 28, before commit 2ff39ef: 20 m cells, no hub search, no team on ground steeper than 40° off the trails). `python scripts/final.py --areas 21,Povo --seeds 1 --parts pos,check --out out/check`,
one seed only, `pos` in % of the bound:

| Area | greedy | climb | climb + fill | GA | CC | ACO |
|---|---|---|---|---|---|---|
| 21 Val Gardena | 51.2 | 59.7 | 61.1 | 60.7 | 61.9 | 59.8 |
| Povo | 59.2 | 63.0 | 64.9 | 63.0 | 63.1 | 61.6 |

The main points stay: every planner is better than greedy, and CC is level with `climb` with the fill (better on 21, worse at Povo). Povo is 5–6 points higher than in the table above for each planner.
The values of 21 are nearly the same, except greedy (2.4 points lower). One seed on two areas is no test of the small differences. The full tables need a new run of `final.py`.

**Two objectives**: the hypervolume of the fronts of `pos` and the team-hours off the trails, from 0 to those of the greedy plan (1: the bound with no exposure). Weighted climb:
`climb` on `pos` − w × hours, ten weights, the same start plans, the same fill of half of the children and the same evaluations in total. It keeps each plan that it scores.

| Area | careful greedy | weighted climb | NSGA-II, first | + fill of half of the children | + careful plans (now) |
|---|---|---|---|---|---|
| 21 Val Gardena | 0.508 | 0.561 | 0.514 | 0.535 | **0.565** |
| 20 Austria | 0.575 | 0.602 | 0.594 | 0.604 | **0.611** |
| 16 Switzerland | 0.412 | 0.499 | 0.434 | 0.489 | **0.512** |
| 23 Switzerland | 0.452 | 0.527 | 0.479 | 0.514 | **0.533** |
| Chegul | 0.446 | 0.470 | **0.479** | 0.479 | 0.475 |
| Povo | 0.542 | 0.569 | **0.572** | 0.565 | 0.568 |
| R1 | 0.354 | 0.431 | 0.398 | 0.411 | **0.455** |
| R2 | 0.451 | 0.512 | 0.522 | **0.525** | 0.525 |
| R3 | 0.370 | 0.460 | 0.452 | 0.463 | **0.481** |
| R4 | 0.425 | 0.521 | 0.494 | 0.502 | **0.537** |
| mean | 0.453 | 0.515 | 0.494 | 0.509 | 0.526 |

- NSGA-II is better than the weighted climb on 9 of 10 areas (significant on 6; over the areas p = 0.004). The difference is small: 0.011 on average.
- The six areas are not a clean test for NSGA-II: its first version was judged on all ten.
- With a quarter of the hours off the trails of the CC plans, it keeps 93 % of their find (82–98 %); with half of them, 96 % (91–100 %). Its best find is 3 % below CC's.
- The first version was worse than the weighted climb on 7 areas: greedy fills the time left of each child, and it adds zones off the trails.

**Only on the trails**: CC on a `Problem` in which no route leaves the trails. Its find by day, as a share of the find of CC:

| | 21 | 20 | 16 | 23 | Chegul | Povo | R1 | R2 | R3 | R4 | mean |
|---|---|---|---|---|---|---|---|---|---|---|---|
| CC on the trails only | 83 % | 94 % | 74 % | 89 % | 100 % | 98 % | 83 % | 96 % | 84 % | 92 % | 89 % |
| NSGA-II, no hour off the trails | 51 % | 87 % | 45 % | 27 % | 84 % | 94 % | 21 % | 89 % | 59 % | 66 % | 62 % |

- **NSGA-II is weak at zero exposure.** The walks between its tasks are the fastest ones, and they often leave the trails. A next step: let the plan choose between the fastest walk and the walk on the trails.
- In this run, the trail plans were made for the sight of the night and scored by day. The next run plans them by day.

**What a coordinator checks** (CC plans): they see 65 % (45–76 %) of the probability of the best cells that hold half of the map. CNSAS asks that the first cycle covers all primary zones. A team gets 3 to 23 tasks, and 76 % of
the tasks are trail walks.

**Checks**: a sum over the cells by geometry only gives the same `pos` as the simulator on all 10 areas (difference below 1e-9). On 10 small cases (7 hubs, 2 teams, 2 hours, all plans
enumerated), the mean share of the optimum with 1000 evaluations is: greedy 81.2 %, `climb` 97.9 %, GA 99.3 %, CC 99.4 %, ACO 99.9 %.

## Reproduce

```bash
cd sar-foot
python scripts/final.py && python scripts/report.py
```

Options, time and memory: [Commands](Commands.md#scriptsfinalpy-and-scriptsreportpy-the-course-report).

Next: [Limits and next steps](Limits-and-next-steps.md).
