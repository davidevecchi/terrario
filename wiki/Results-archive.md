# Results archive

Our lab diary: every experiment before the [final ones](Results.md), oldest code last. Read it to know **why** the code is as it is, or to avoid a test that we already did.

- Do not cite these numbers. They come from older code: 30 m cells unless the text says 10 m, SAREnv's time discount (`--late 0.05`), the start at the IPP, and a prior after a
  hub search with POD 0.6. The scripts now have other defaults, so a new run gives other numbers.
- The `bound` column is each planner's `disc` as a share of the upper bound. The datasets use the Koester prior, unless the text names SAREnv's heatmap.

| Question | Short answer |
|---|---|
| [Zones, lines and points, or free routes?](#search-tasks-the-default) | Tasks cost little, and a coordinator can give them out |
| [Do long runs help?](#long-runs) | Hill climbing gets stuck, HGS and CC gain a little |
| [Prize-aware legs?](#legs-and-hub-prize-older-code) | No gain on real terrain: off |
| [GP rules?](#nsga-ii-and-gp-prototypes) | They do not move to another area |
| [MAP-Elites?](#map-elites-prototype) | Worse than NSGA-II, and no help after a clue |
| [Plans against an uncertain prior?](#competitive-coevolution-prototype) | More robust, but expensive if the prior is right |
| [An evolving population of lost persons?](#a-population-of-lost-persons-prototype) | Closer to Koester's tables, not proved on real cases |
| [Clues: evolve or reweight?](#clues-reweighting-against-evolution) | Reweight |
| [Why not other rules in the prior?](#dropped-choices-in-the-prior) | No source, or a worse fit to Koester |

## Search tasks (the default)

5 seeds, 4 teams, 4 hours; synthetic at 1500 evaluations, the datasets at 5000 ("medium", 30 m grid). 20, 21, 16 and 23
are SAREnv's Alpine scenarios: 21 is in Alto Adige (Val Gardena, 11.63 E 46.53 N), 20 in Austria, 16 and 23 in
Switzerland. Values: `disc` as a share of the bound (mean ± sd over the seeds).

| Planner | synthetic | 21 | 20 | 16 | 23 | s per run (21) |
|---|---|---|---|---|---|---|
| random | 35.5 % | 32.0 % | 22.5 % | 27.0 % | 21.7 % | 0 |
| greedy | 46.2 % | 47.4 % | 47.8 % | 36.1 % | 41.6 % | 0 |
| ACO | 51.9 % ± 0.8 | 51.9 % ± 0.6 | 50.2 % ± 0.4 | 48.1 % ± 0.5 | 48.0 % ± 0.7 | 24 |
| GA (memetic) | 52.4 % ± 0.4 | 52.5 % ± 0.5 | 51.4 % ± 0.3 | **49.1 % ± 0.9** | **49.3 % ± 0.4** | 9 |
| CC | **53.2 % ± 0.9** | 52.9 % ± 0.1 | 51.5 % ± 0.4 | 48.9 % ± 1.1 | **49.3 % ± 0.3** | 17 |
| **climb** | 53.1 % ± 0.6 | **53.4 % ± 0.8** | **51.7 % ± 0.6** | 48.5 % ± 1.0 | **49.3 % ± 0.7** | 13 |

- The times are from 13 runs in parallel on one computer: compare them only with each other.
- `climb`, the GA and CC are level: the differences are 0.9 points or less, about one standard deviation. `climb` is the
  default because it is the simplest.
- **Trail walks** (Dec 22): before, all the connected trail of a catchment was one node with no service time, and tasks
  that no team can do in the budget took places under the cap. The same runs with that code and `climb`: 50.5 % (21), 46.1 % (20) and
  47.8 % (16); greedy: 34.2 %, 35.4 % and 35.2 %. Without the impossible tasks only, `climb` had 50.6 %, 46.5 % and 47.3 %: no
  clear change. So the gain is from the trail walks. The sections below that say "before the trail walks" have the old tasks.
- **Zones by the CNSAS rules** (Dec 22, after this table, which was not run again; refer to
  [Search problem](Search-problem.md#search-tasks-nodestasks)): `climb`, 3000 evaluations, 5 seeds, 30 m cells, before and after:
  52.9 % ± 0.6 and 52.8 % ± 0.4 (21), 51.4 % ± 0.6 and 51.5 % ± 0.4 (20), 48.1 % ± 1.1 and 47.4 % ± 0.3 (16),
  41.9 % ± 0.4 and 41.9 % ± 0.3 (Chegul). No clear change: the gain is zones that a coordinator can give out.
- **Land cover edges as preferred borders** (Dec 22, after the zones above): the share of zone cells whose sight range is not the zone's
  median fell from 15.4 % to 13.3 % (21), 24.0 % to 16.9 % (20), 14.8 % to 10.9 % (16) and 10.0 % to 8.7 % (Chegul, 10 m cells). The score
  is the same (20 seeds): 52.4 % and 52.4 % (21), 47.9 % and 47.7 % (16; standard error 0.2).
- **No zone on ground steeper than 40°** (Dec 22, after the cover edges): before, 5–18 % of the zones' area was too steep for a hiker.
  Before and after (10 seeds, standard error 0.1–0.2, Chegul 0.5 before): 52.1 % and 52.2 % (21), 51.4 % and 50.9 % (20), 48.4 % and 46.7 % (16),
  41.6 % and 42.5 % (Chegul). The fall on 16 and 20 is the find on slopes that a hiker team cannot sweep.
- **No stubs, groups of points and shelters** (Dec 22, after the steep ground): before and after (10 seeds, standard error 0.1–0.2, 16: 0.7 after):
  52.4 % and 52.6 % (21), 50.9 % and 50.9 % (20), 47.4 % and 47.2 % (16), 42.7 % and 42.6 % (Chegul). No clear change. To join two walks where
  no third one starts, as well, was worse on 20 (49.1 %): the long walks are hard to fit in a plan.
- The candidates of a move (the 30 nearest tasks) were chosen on 21 and 20. 16 and 23 are the check on unseen areas:
  there `climb` is 0–0.6 points below the best.
- A strict scan of the moves in a fixed order (no random numbers; before the trail walks) was worse: 40–49 % on 21 and 37–44 % on 20, by
  the candidate rule. It uses its evaluations on moves that do not help.
- Before Dec 22, GA and CC evolved map coordinates that snapped to the nearest task, and two teams could get the same
  task. The best of them had 50.3 % (21), 45.8 % (20), 47.5 % (16) and 46.5 % (23). So one owner per task, moves between
  teams and sweeps from both ends changed the score by at most about 1 point. The gain is a plan that a coordinator can
  give out.

## Long runs

Measured before the trail walks (refer to [Search tasks](#search-tasks-the-default)), not run again. 50 000 evaluations on search tasks. Values: `disc` as a share of the bound. 21 and 20: 2 seeds, 16 and 23: 3 seeds. The last
two rows have 20 seeds and 2 groups of 10.

| Planner | 21 | 20 | 16 | 23 |
|---|---|---|---|---|
| **HGS** | **52.6 % ± 0.3** | 47.6 % ± 0.2 | **49.7 % ± 0.1** | **47.8 % ± 0.4** |
| CC | 51.6 % ± 0.0 | **47.8 % ± 0.1** | **49.7 % ± 0.5** | 47.5 % ± 0.6 |
| GA | 52.0 % ± 0.6 | 46.8 % ± 0.6 | – | – |
| climb, one long run | 51.5 % ± 0.1 | 46.1 % ± 0.3 | 48.2 % ± 0.1 | 46.4 % ± 1.2 |
| climb, the best of 10 runs of 5000 | 51.4 % | 46.8 % | 49.5 % | 47.5 % |
| climb, 5000 evaluations | 50.2 % ± 1.0 | 45.9 % ± 0.6 | 48.1 % ± 0.7 | 46.8 % ± 0.6 |

- One long `climb` gets stuck: 10 times more evaluations change the score by −0.4 to +1.3 points. The populations use a long run better.
- HGS is 0.2–1.2 points above the best of 10 climbs, which has the same budget. It is level with CC, except on 21. With 2–3
  seeds, this is a small lead, not a proof.
- At 5000 evaluations HGS is worse than `climb`: 48.1 % on 21 and 44.3 % on 20 (3 seeds).
- `educate=150` was chosen on 21 and 20; 16 and 23 are the check.
- One run took about 2.5 min, with 20 runs in parallel on one computer.

## Hubs (`--nodes hubs`, the benchmark)

Free routes over the peaks of the prior, the same setup:

| Planner | synthetic | 21 | 20 |
|---|---|---|---|
| random | 33.8 % | 32.3 % | 21.0 % |
| greedy | 48.3 % | 43.6 % | 42.5 % |
| ACO | 53.1 % ± 0.6 | 51.6 % ± 0.7 | 47.6 % ± 0.4 |
| GA | 56.0 % ± 0.9 | 51.8 % ± 0.7 | 48.8 % ± 0.4 |
| CC | 55.8 % ± 0.5 | **52.7 % ± 0.4** | 49.1 % ± 0.3 |
| climb | **56.1 % ± 0.8** | 52.0 % ± 0.7 | **49.3 % ± 0.1** |

**Tasks cost little** against these free routes (`climb`): −3.0 points on the synthetic area, +1.4 on 21 and +2.4 on 20. So the
units that a TAS cell can give out have no clear price.

The bound is a POS of 76.2 % and a `disc` of 38.7 % (synthetic), 69.0 % and 40.5 % (21), 61.9 % and 38.6 % (20), 55.5 % and
33.3 % (16), 60.0 % and 37.5 % (23). The circle (`medium`) holds 49 % of the finds after the hub search (ROW 51 %). So the
probability to find the person is about half of these shares.

Before Dec 22 these tables used SAREnv's heatmap. Its mass is far from the IPP (19 % within 1.1 km on dataset 21; the Koester prior
has 45 %), so the planners' `disc` was 4–9 %. Do not compare the two sets.

## Local search (older code)

ACO and GA with and without local search, the same evaluations, 5 seeds. Values: `disc` as a share of the bound.
Measured on SAREnv's heatmap (not run again), before the POD floor on trails (the tables above have it); the comparison is within each row pair.

| | synthetic (1500) | 21 (5000) | s per run (21) |
|---|---|---|---|
| aco, `ls=False` | 54.2 % ± 0.5 | 51.1 % ± 0.6 | 36.5 |
| aco, `ls=True` | 53.6 % ± 0.8 | 50.8 % ± 0.4 | 26.5 |
| ga, `ls=False` | 54.9 % ± 0.7 | 52.0 % ± 0.4 | 17.6 |
| ga, `ls=True` | 55.5 % ± 0.7 | 53.4 % ± 1.8 | 17.0 |

## Legs and hub prize (older code)

`Problem(prize_legs=..., disk_prize=...)` with `aco` and `ga`, 3 seeds, the same evaluations, on SAREnv's heatmap (not run
again). Values: `disc` as a
share of the bound.

| legs | hub prize | synthetic aco | synthetic ga | 21 aco | 21 ga |
|---|---|---|---|---|---|
| fastest | 150 m square (default) | 52.8 % ± 0.3 | 55.0 % ± 0.5 | 51.5 % ± 1.6 | 54.5 % ± 1.0 |
| prize-aware | 150 m square | 55.1 % ± 0.6 | 57.4 % ± 0.1 | 51.3 % ± 0.9 | 54.0 % ± 0.8 |
| fastest | sight disk | 53.1 % ± 0.5 | 56.6 % ± 0.3 | 51.4 % ± 0.7 | 54.1 % ± 1.0 |
| prize-aware | sight disk | 54.9 % ± 0.7 | 57.3 % ± 0.5 | 51.0 % ± 1.0 | 53.7 % ± 0.9 |

Prize-aware legs gain 2.3 points on the synthetic scenario and nothing on dataset 21. So both stay off by default.

## NSGA-II and GP prototypes

NSGA-II has changed since then: refer to [Final experiments](Results.md#final-experiments). Measured before the trail walks (refer to [Search tasks](#search-tasks-the-default)), not run again. NSGA-II and GP (`scripts/bio_protos.py`, training on dataset 21 and testing on 20, 3000 evaluations; one seed):

- **NSGA-II front**: from 45.8 % of the bound with 5.6 off-trail team-hours down to 31.2 % with 2.0 h (30 plans). Greedy
  (34.2 %, 5.7 h) is dominated. `climb` (49.7 %, 6.6 h), CC (49.6 %, 7.0 h) and the GA (48.9 %, 7.3 h) find more, but walk
  more off the trails. A plan with 45.1 % needs only 3.7 h: about 5 points less than `climb` for 44 % less time off the
  trails. This is a good trade at night.
- **GP rule**: ×1.20 of greedy on training but ×0.87 on the test area. On the synthetic areas: ×1.24 and ×0.91. So the
  rule does not move to another area.

## MAP-Elites prototype

Measured before the trail walks (refer to [Search tasks](#search-tasks-the-default)), not run again. `scripts/elites.py`: 5000 evaluations, 5 seeds, boxes of 1 off-trail team-hour × 10 % of the find in the first hour. Values:
the best `disc` as a share of the bound, among the plans with at most this many off-trail team-hours. "–": at least one
seed has no such plan.

| | 21 MAP-Elites | 21 NSGA-II | 20 MAP-Elites | 20 NSGA-II | synthetic MAP-Elites | synthetic NSGA-II |
|---|---|---|---|---|---|---|
| boxes filled | 33–56 | 4–7 | 65–82 | 6–8 | 63–78 | 8–12 |
| ≤ 3 h | – | 45.5 % ± 1.9 | 32.3 % ± 4.5 | 42.8 % ± 0.6 | 32.3 % ± 4.4 | – |
| ≤ 5 h | 43.8 % ± 1.2 | 47.3 % ± 1.5 | 40.8 % ± 0.8 | 43.8 % ± 0.4 | 40.1 % ± 0.4 | – |
| ≤ 8 h | 47.1 % ± 1.0 | 47.5 % ± 1.4 | 41.3 % ± 0.7 | 43.8 % ± 0.4 | 46.6 % ± 1.0 | 46.8 % ± 0.4 |
| any | 47.1 % ± 1.0 | 47.5 % ± 1.4 | 41.3 % ± 0.7 | 43.8 % ± 0.4 | 52.4 % ± 0.7 | 52.8 % ± 0.9 |

- MAP-Elites fills 7–10 times as many boxes, but on 21 and 20 its low-risk plans are worse than NSGA-II's. Only on the
  synthetic area does it reach low-risk plans that NSGA-II misses.
- `climb` stays above both without a cap: 50.5 % (21), 46.1 % (20), 54.5 % (synthetic).
- The boxes and the operators were chosen on 21 and 20 (3 seeds). Boxes of half the size on each side were worse on 20.

**After a clue** (20 clues, drawn from the prior; the prior × a Gaussian of 500 m, plus a floor of 0.1: assumptions), climb
from the archive's best plan minus climb from another start, in points of the bound (mean ± standard error). The
evaluations include the scoring of the archive:

| evaluations | against | 21 | 20 | synthetic |
|---|---|---|---|---|
| 300 | the old `climb` plan | −0.7 ± 0.4 | −1.9 ± 0.5 | −0.3 ± 0.4 |
| 300 | greedy | −0.5 ± 0.6 | −1.0 ± 0.4 | −1.2 ± 0.5 |
| 3000 | the old `climb` plan | 0.0 ± 0.3 | −0.1 ± 0.2 | −0.7 ± 0.5 |
| 3000 | greedy | −0.5 ± 0.4 | −0.3 ± 0.4 | −0.3 ± 0.4 |

So an archive does not help to plan again: use `climb` from greedy.

## Competitive coevolution prototype

`scripts/robust.py`: 5000 evaluations, 5 seeds. The **scenarios** are 32 priors: 8 find models × an even share of 0 or 0.2 × a
hub POD of 0 or 0.9 (the script now has 16: the code no longer assumes a search of the hub before the plan). The find models are Koester's maps for the hiker, hunter, gatherer and despondent, the hiker's with
straight rings, and the hiker's agents with one strategy only (random, route or direction). The two ranges have no source.

The **regret** is the share of the `disc` that a plan loses against the best plan known for that prior. Worst regret over the 32
scenarios (mean ± sd over the seeds):

| Planner | 21 | 20 | 16 | 23 |
|---|---|---|---|---|
| `climb` on the usual prior | 28.2 % ± 4.7 | 65.9 % ± 1.2 | 27.4 % ± 5.2 | 28.1 % ± 2.3 |
| `climb` on the mean of the scenarios | 18.3 % ± 2.7 | 39.4 % ± 8.2 | 24.1 % ± 4.5 | 22.3 % ± 1.2 |
| `climb` on the worst regret | 16.5 % ± 1.3 | 33.7 % ± 5.7 | 17.9 % ± 0.4 | 17.3 % ± 1.0 |
| GA on the worst regret | 17.5 % ± 0.8 | 29.5 % ± 4.2 | 18.1 % ± 1.6 | 15.9 % ± 2.0 |
| `coev`, frozen parasites | 16.6 % ± 0.5 | 35.1 % ± 2.4 | 18.5 % ± 2.6 | 20.0 % ± 1.6 |
| **`coev`** | **14.5 % ± 0.6** | **27.0 % ± 2.4** | **16.6 % ± 2.3** | **14.5 % ± 2.3** |

The price: the regret on the usual prior, and the worst regret on three categories that no planner saw (dementia, climber,
child 10–12):

| Planner | 21 usual / unseen | 20 | 16 | 23 |
|---|---|---|---|---|
| `climb` on the usual prior | 2.0 / 5.0 % | 2.4 / 6.6 % | 3.2 / 7.7 % | 1.5 / 5.8 % |
| `climb` on the mean of the scenarios | 9.4 / 8.1 % | 10.9 / 9.6 % | 12.7 / 10.1 % | 5.2 / 4.7 % |
| `coev` | 9.0 / 8.3 % | 23.6 / 23.6 % | 13.6 / 12.8 % | 9.4 / 8.9 % |

- `coev` has the lowest worst regret on all four areas. It is 11–39 points below `climb` on the usual prior.
- The parasites matter: with frozen parasites the worst regret is 1.8–8.0 points higher.
- The lead over the two direct methods (the worst regret as the fitness) is small: 1.3–6.7 points, often less than two
  standard errors on one area. The sign is the same on all four areas.
- The plan is robust only to the doubt in the scenarios. On the unseen categories it is worse than the plan for the usual prior.
- The worst scenarios are mostly the agents with one strategy, with a hub POD of 0.9. If these are not plausible, the
  gain is not real. So `climb` on the usual prior stays the default.
- `eta=10` was chosen on 21 (3 seeds; 3 was level, 30 worse). 20, 16 and 23 are the check.

Why a finite set is enough: `disc` is linear in the prior, and the best `disc` is convex in it. So over all mixtures of the
scenarios, the largest relative regret is at one of the scenarios.

### Scenarios from plausible behaviours (`--fit`)

The 32 scenarios above have ranges without a source. `--fit` replaces them: `agents.plausible` searches the agents' parameters
with MAP-Elites over the mix of strategies. It keeps the best behaviour of each box, if it explains Koester's tables at least as well
as the shipped parameters. For each area, the fit uses the other three (600 evaluations). The scenarios are the usual prior and these 14–15
behaviours, all with the usual even share and hub POD.

**The tables do not tell the strategy.** On each fit, the plausible mixes go from 93–95 % route to 61–90 % direction, and
most have up to 53–82 % random. So the tuned mix is one of many.

Worst regret over the scenarios (5000 evaluations, 5 seeds, mean ± sd), and the price of `coev`:

| Planner | 21 | 20 | 16 | 23 |
|---|---|---|---|---|
| `climb` on the usual prior | 51.6 % ± 1.7 | 38.9 % ± 1.5 | 35.7 % ± 4.7 | 22.6 % ± 1.4 |
| `climb` on the mean of the scenarios | 24.9 % ± 1.1 | 30.0 % ± 2.6 | 32.0 % ± 4.9 | 11.0 % ± 1.1 |
| `climb` on the worst regret | 24.9 % ± 1.3 | 18.7 % ± 1.6 | 21.4 % ± 1.5 | 9.7 % ± 1.3 |
| GA on the worst regret | 23.9 % ± 1.8 | 18.8 % ± 2.8 | 20.1 % ± 3.6 | 11.5 % ± 1.4 |
| `coev`, frozen parasites | 24.4 % ± 1.3 | 23.1 % ± 2.6 | **18.7 % ± 3.0** | 10.8 % ± 1.1 |
| `coev` | **19.8 % ± 1.8** | **17.3 % ± 1.7** | 20.2 % ± 2.6 | **9.4 % ± 0.9** |
| usual prior / unseen: `climb` on the usual prior | 1.2 / 6.1 % | 0.7 / 4.0 % | 0.7 / 6.1 % | 1.9 / 5.8 % |
| usual prior / unseen: `coev` | 19.8 / 20.0 % | 16.9 / 19.1 % | 18.0 / 16.1 % | 8.9 / 13.8 % |

- A plan for the usual prior loses 23–52 % in the worst plausible case. A robust plan loses 9–20 %.
- The robust fitness gives most of this gain. `coev` is clearly better than `climb` on the worst regret only on 21 (5.1 ± 1.1 points); on
  the other areas the lead is 0.3–1.5 points, within the noise.
- The price is high: 9–20 % less `disc` if the usual prior is right, and more loss than `climb` on the unseen categories.
- "Plausible" is a low bar. The losses are 0.57–0.80, mostly from the find location. A part of this comes from the
  measure: `agents.loss` gets maps smoothed over 90 m, which move people off the narrow trails. So this shows how much depends on the behaviour, not that the usual prior is wrong. `climb` on it stays the default.

## A population of lost persons (prototype)

`scripts/people.py`: 3000 people, 40 generations, 3 seeds. The population evolves on three areas, and the table scores it on the
fourth (the model (removed: [Reproduce](#reproduce))). **Gap**: the sum of the total variation
distances to the usual prior's shares per distance, elevation and category (0 is the best).

| Model | 21 | 20 | 16 | 23 | mean gap | Koester's raw tables | map | within 300 m of the IPP | time |
|---|---|---|---|---|---|---|---|---|---|
| one parameter set (`PARAMS`) | 0.704 | 0.817 | 0.798 | 0.749 | 0.767 | 0.69 | 0.48 | 40 % | 0.97 |
| founders, no evolution | **0.416** | 0.464 | 0.382 | 0.450 | 0.428 | 0.68 | 0.36 | 4 % | 0.88 |
| **evolved** | 0.432 | **0.282** | **0.202** | **0.289** | **0.301** | **0.64** | **0.33** | 7 % | 0.80 |
| evolved, no `pull` | 0.486 | 0.330 | 0.323 | 0.336 | 0.369 | 0.65 | 0.36 | 7 % | 0.97 |
| evolved, no `before` | 0.421 | 0.510 | 0.469 | 0.480 | 0.470 | 0.70 | 0.45 | 36 % | 0.55 |

The sd over the seeds of a gap is at most 0.043. Raw tables: `agents.loss` on the exact cells. Map: the total variation distance to the usual prior,
both smoothed. Time: the hours moved once lost / the hours drawn from Koester, for the people in the circle. The prior has 5–7 %
within 300 m of the IPP.

- **The hike before getting lost (`before`) matters most.** Without it, 36 % of the people stop within 300 m of the IPP.
- **Evolution helps on three of the four areas.** On 21 it is a little worse than the founders. On Koester's raw tables it gains little (0.64 against 0.68).
- **`pull` helps** (0.30 against 0.37), but this is partly circular: it uses the PDENs that also make the usual prior.
- **Crossover did not help** (0.315 against 0.317 in an earlier run of 3 seeds). So it is not in the code.
- The usual prior is the target, so this cannot show that the population is better than the prior. That needs real finds, or simulated searches with
  clues against `Problem.searched`.

## Clues: reweighting against evolution

`scripts/clues.py`: simulate a person, hide the place, give the clues (the model (removed: [Reproduce](#reproduce))). 4000 walks, real areas. The persons
follow Koester's prior. **Same cost**: reweighting with as many walks as the evolution simulated. **Uncorrected**: reweighting
without the Koester correction. The table gives the mean probability on the true place (3 × 3 cells), all cases.

| Area, clues | cases | no clue | uncorrected | reweighting | evolution | same cost | reweighting / uncorrected |
|---|---|---|---|---|---|---|---|
| Chegul, Italian rates | 100 | 0.07 % | 0.10 % | 0.12 % | 0.12 % | 0.11 % | × 1.22 (1.15–1.29) |
| 21, Italian rates | 100 | 0.07 % | 0.07 % | 0.11 % | 0.13 % | 0.12 % | × 1.28 (1.18–1.38) |
| Chegul, 3 app fixes | 40 | 0.08 % | 0.14 % | 0.21 % | 0.20 % | 0.26 % | × 1.25 (1.11–1.42) |
| 21, 3 app fixes | 40 | 0.05 % | 0.08 % | 0.11 % | 0.12 % | 0.10 % | × 1.19 (1.08–1.31) |

The last column is the geometric mean over the cases, ± 1 standard error.

- **The clues help, but not much.** With Italian rates, the median area before the true place goes from 450 to 377 ha (Chegul) and from 591 to 306 ha (21).
- **The Koester correction helps if the persons follow Koester.** Without clues, the total variation distance to his prior falls from 0.31 to 0.14 (Chegul) and from
  0.36 to 0.12 (21). If the persons follow the plain walks (`--truth walks`, Chegul), the correction costs: × 0.86 (0.82–0.90). So this test cannot say that it is better for real persons.
- **The evolution does not locate the person better.** Against the same cost, in the cases where the weights collapse: +0.02 % ± 0.01 and +0.01 % ± 0.01 (Italian
  rates, Chegul and 21), −0.05 % ± 0.03 and +0.01 % ± 0.02 (3 fixes), mean ± standard error. So reweighting is the default. An earlier version on the synthetic area, before the
  correction, gave the same answer with 3 and 4 fixes.
- The evolution finds more walks that explain 3 fixes at Chegul (median 69 against 3), but not on 21 (2 against 1). The walks after the last clue are random: this is probably why the map gains nothing.
- Limits: simulated persons, two areas. The area searched before the true place replaces the time to the find: no plan was made.

## Only on the trails, by night (Dec 25)

**Only on the trails, and the night** (CNSAS 2010, p. 17): CC on a `Problem` in which no route leaves the trails, with the sight of the night (W × 0.34, POD 0.43 on a trail: Koester 2020; the script no longer has this part). Share of the find of CC by day:

| | 21 | 20 | 16 | 23 | Chegul | Povo | R1 | R2 | R3 | R4 | mean |
|---|---|---|---|---|---|---|---|---|---|---|---|
| by night | 50 % | 63 % | 51 % | 60 % | 60 % | 64 % | 49 % | 62 % | 51 % | 58 % | 57 % |
| the same routes by day | 83 % | 94 % | 74 % | 89 % | 100 % | 98 % | 83 % | 96 % | 84 % | 92 % | 89 % |
| NSGA-II by day, no hour off the trails | 51 % | 87 % | 45 % | 27 % | 84 % | 94 % | 21 % | 89 % | 59 % | 66 % | 62 % |

- **The dark costs much more than the limit to the trails.** The ground must be searched again by day.
- **NSGA-II is weak at zero exposure.** The walks between its tasks are the fastest ones, and they often leave the trails. A next step: let the plan choose between the fastest walk and the walk on the trails.
- The model does not know which trails are marked, and the teams walk as fast as by day.

## Dropped choices in the prior

These notes are about the present code, not old experiments. The rules: [Lost-person prior](Lost-person-prior.md).

**The ring mass.**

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

**The category factor.**

- Before, the factor was Koester's share over this map's area share to the power 0.5. That power had no source,
  and drainage got 1.8× a trail.

**The relief rank.**

- The DEM is read 2 km past the grid (step 1), so a cell near the edge ranks against its whole circle. Before,
  it ranked against the part inside the grid: at Chegul 5.4 % of the circle had another class, and the low
  points were 6.2 % of the circle instead of 2.8 %.

### Povo: shares per category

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

### CNSAS radii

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

## The 30 m rule and plain buildings

Tests of two rules in [Search problem](Search-problem.md#the-problem).

**30 m rule for checks.** It lowers the find by 4–9 % (`cc`, 4 teams, 4 h, one seed, 100–150 evaluations, SAREnv's heatmap as the prior):
4.9 → 4.6 % on Povo (`small`) and 4.9 → 4.7 % on dataset 21 (`medium`), free teams, for 11–16 checks. To repeat it: set `sarfoot.problem.PASS_M = 0` for the run without the rule.

**Plain buildings.** Val Gardena has 668 of them, and most are houses in a village. A check of the isolated ones (no building within 100 m: 156 more points) did not raise the find: 0.399, against 0.403 without them (`climb` with the fill, 600 evaluations, two seeds; before the present walk model). The CNSAS guidelines name only "malga, casera, ricovero, etc.", not all
buildings.

## Findings

- **No plan reaches more than about 56 % of the bound** with SAREnv's discount, and 64 % without it. Local search (±1.4 points), prize-aware legs and the sight-disk
  prize did not change this on dataset 21. So the gap is not in the optimizer, and probably largely in the bound:
  it ignores the walk out and back. Refer to [Limits](Limits-and-next-steps.md).
- With SAREnv's discount, hill climbing, CC and the memetic GA are level on all scenarios, on tasks and on hubs. Without it, CC has the best mean, but hill
  climbing with the greedy fill is level with it (refer to [Final experiments](Results.md#final-experiments)). With the discount, ACO is close on hubs and
  1.0–1.5 points behind on tasks.
- On tasks, these three beat greedy by 8–36 % on `disc`; on hubs, by 15–21 %.
- Lévy (the field rule, no longer in `ALGOS`) was level with greedy on the older runs.
- With local search, ACO is 27 % faster at the same quality: a local-search evaluation is cheaper than an ant.
- The greedy row has no sd: it is deterministic.
- The POD floor on trails (0.83) changed the scores by at most 2 points of the bound (older runs).
- The values are not comparable with the runs before Dec 19 (a 60 m team sweep with POD 0.8 everywhere, no return to
  base, a speed cap on the trails too, GWO in the set).

## Reproduce

The prototypes (agents, population, clues, MAP-Elites, `coev`, GP, HGS, Lévy, `prize_legs`, `disk_prize`) are not in the code any more. For the lines with
`hgs` or one of `scripts/bio_protos.py`, `elites.py`, `robust.py`, `people.py` and `clues.py`, use the last commit that has them: `git worktree add ../terrario-old 74893a3`.
The page of the model of that time is there too (`wiki/Lost-person-prior.md`).

```bash
cd sar-foot
python -m sarfoot.run --seeds 5 --late 0.05                                  # synthetic, tasks (the older tables: --late 0.05)
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --seeds 5 --evals 5000
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/20 --seeds 5 --evals 5000     # also 16 and 23
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21 --seeds 2 --evals 50000 --algos hgs,cc,ga,climb   # long runs
python -m sarfoot.run --seeds 5 --nodes hubs                                 # hubs; add the dataset and --evals as above
python scripts/bio_protos.py --train ../SAREnv/sarenv_dataset/21 --test ../SAREnv/sarenv_dataset/20 --evals 3000
python scripts/bio_protos.py                                                    # NSGA-II and GP, synthetic
python scripts/elites.py --dataset ../SAREnv/sarenv_dataset/21                  # MAP-Elites; also 20, and no dataset
python scripts/robust.py --dataset ../SAREnv/sarenv_dataset/21                  # coevolution; also 20, 16 and 23
python scripts/robust.py --dataset ../SAREnv/sarenv_dataset/21 --fit ../SAREnv/sarenv_dataset/{20,16,23}   # plausible behaviours
python scripts/people.py --datasets ../SAREnv/sarenv_dataset/{21,20,16,23} --n 3000 --gens 40 --jobs 8             # population, about 6 GB
python scripts/clues.py --dataset ../SAREnv/sarenv_dataset/chegul --n 4000 --jobs 8         # clues, about 4 GB; also 21, --cases 40 --precise 3, --truth walks
```

The local-search table: the option `ls` is no longer in the code (`ls=True` is now the only version); take commit f8b620e. Call `aco` and `ga` with `ls=False` and `ls=True` on the same `Problem`, and divide
`p.fitness(plan)` by `p.bound()["disc"]`.

Five scenarios are a small benchmark. For a claim, run all 15 mountainous temperate SAREnv datasets and report a
confidence interval.
