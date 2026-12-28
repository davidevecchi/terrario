# Planners

![Four plans for the same four teams, from only on the trails to 3.1 hours off them, with the find of each plan](img/planners.png)

*Four options for the same four teams and four hours in Val Gardena (sheet 7 of the [map book](Commands.md#scriptsmapspy-the-map-book)). One colour per team, dashed: off the trails.*

**What it is for**: the coordinator chooses how much risk the teams take.

- **Plan 1** is CC, only on the trails. **Plans 2 to 4** are NSGA-II, with more and more time off them.
- **The curve** is the best find for each amount of time off the trails. In the grey area, a plan finds less than plan 1.
- **Here: stay on the trails.** Plan 1 has 93 % of the find of plan 4 (34.9 % against 37.6 %), with 3 team-hours less off the trails.
- **With few trails it is different**: in the Carpathians (dataset 25), the find goes from 10 % to 20 %, for 11 team-hours off the trails.

It is one run with 1500 evaluations: read the trend, not the decimals. It does not say which planner is the best: see [Results](Results.md).

Code: `sarfoot/algos/`. Every planner is a function `f(problem, rng, evals, **params) -> hub sequences` (one per
team). `ALGOS` in `sarfoot/algos/__init__.py` lists them.

## Recommendation

**Use `cc`: cooperative coevolution, with the greedy fill.** The fill is a part of `cc`, there is nothing to switch on.

```bash
python -m sarfoot.run --point 11.150,46.065 --victim hiker --algos cc --evals 5000
```

1. **Why CC**: it has the best mean in our final experiments ([Results](Results.md)), and it fits the problem: one population per team, and the teams evolve together.
2. **Why the fill**: after each change, greedy uses the time that is left. It gives 1.4 of the 3.3 points that CC gains over the plain hill climbing. Hill climbing with the same fill (`climb`, `fill=True`) is
   1.9 points behind CC, so it is a simple alternative in Python. The command line has only the plain `climb`, which is the baseline.
3. **Plan again at each shift**: compute the posterior (`Problem.searched`), set the starts to the teams' positions, and run `cc` on the hours that are left
   ([Field operations](Field-operations.md)).
4. **The same seed gives the same plan.** Without a fixed seed, two runs can give two different plans of nearly the same value.
5. **A better optimizer is not the next step.** The gap to the upper bound is in the problem and in the bound itself ([Limits](Limits-and-next-steps.md)).

The tasks do not depend on the planner: their borders and numbers stay the same for the coordinator. The planner decides who does each task, in which order, and from which end a
team starts a sweep.

## How CC works

```mermaid
flowchart LR
    G["Greedy plan"] --> C["<b>Best plan so far</b><br/>one route per team"]
    C --> X["<b>One team</b>, with its own<br/>population of 10 routes:<br/>cross two, change one task"]
    X --> F["Put the new route<br/>in the best plan.<br/>Greedy fills the time left"]
    F --> S["Score the<br/><b>whole plan</b>"]
    S -. "better: the new best plan.<br/>Then the next team" .-> C
    S -- "after the last team" --> H["Local search on<br/>the best plan"]
    H -. "next round" .-> C
```

A route has no value alone. It is good only if it fits the routes of the other teams, so CC always scores it inside a full plan. If the new route takes a task of another team, that team loses it.
The loop stops when the evaluations are used.

## Hours off the trails, per team

NSGA-II minimises the **sum** of the hours off the trails. For the sum, 4 hours for one team and 1 hour for each of four teams are the same.
`most` adds a limit per team, with **more hours for fewer teams**: the team with the k-th most hours gets at most `most / k`.

| `most` | 1st team | 2nd | 3rd | 4th |
|---|---|---|---|---|
| 4 h | 4 h | 2 h | 1.3 h | 1 h |
| 2 h | 2 h | 1 h | 0.7 h | 0.5 h |

- **You set one number**: the hours of the most exposed team. The limits of the others follow from it.
- **The limits are for ranks, not for names.** By default the teams have the same start and the same pace: give the route with the most hours to the most expert team.
  With different starts (`starts`), check that this team can start there.
- **Why `most / k`**: it is the limit line of societal risk, C / nᵃ, with a = 1 ([TU Delft](References.md)): the more people, the lower the limit. That line is for
  the probability of a number of fatalities. The use for hours off the trails is our analogy, not a rule of the CNSAS.
- **How**: a plan over the limits loses against a plan with a smaller excess, and against each plan inside them (constrained domination, Deb et al. 2002, Definition 1).
  The front has only plans inside the limits. If there is none, `nsga2` stops with an error.

The best find of the front (`pos`, % of the map's probability), and the hours of the teams, from the most exposed to the least (mean of 3 seeds, 1500 evaluations, 4 teams, 4 hours):

| `most` | 21 Val Gardena: find | hours per team | 25 Carpathians: find | hours per team |
|---|---|---|---|---|
| no limit | 37.5 % | 1.4 / 1.2 / 0.8 / 0.5 | 19.9 % | 3.8 / 3.6 / 2.5 / 0.1 |
| 4 h | 36.9 % | 1.6 / 1.0 / 0.6 / 0.2 | 16.9 % | 3.9 / 1.6 / 1.0 / 0.5 |
| 2 h | 36.8 % | 1.0 / 0.6 / 0.4 / 0.2 | 12.4 % | 1.9 / 0.8 / 0.0 / 0.0 |
| 1 h | 35.2 % | 0.7 / 0.2 / 0.0 / 0.0 | 11.0 % | 0.9 / 0.1 / 0.0 / 0.0 |

In Val Gardena the limits cost little. In the Carpathians, with few trails, each limit costs a large part of the find. To make one value of the table again, from `sar-foot/`:

```python
import numpy as np
from sarfoot import from_sarenv
from sarfoot.algos.nsga2 import nsga2, off_trail_s
from sarfoot.problem import Problem
from sarfoot.terrain import DATASETS

p = Problem(from_sarenv(DATASETS / "21", "medium", victim="hiker"), 4, 4.0)
plan, find, hours, level = nsga2(p, np.random.default_rng(0), most=2)[0]  # seeds 0, 1, 2; the first plan has the best find
q = p.at_level(level)
print(find / p.prob.sum(), np.sort(off_trail_s(q, q.expand(plan)))[::-1] / 3600)
```

`most` is only in Python. The [final experiments](Results.md#final-experiments) and the map book (sheet 7) have no limit per team.

## The planners

The mechanism decides if a method fits, not the animal or the metaphor.

| Algorithm | Mechanism | Here | Verdict |
|---|---|---|---|
| **Hill climbing** (`climb`) | The greedy plan, then one random move per evaluation: drop, insert, replace or reverse. A move that raises the fitness stays. A move can take a task from another team (a transfer) or exchange two tasks (a swap). | The simplest method: 3.3 points behind CC, and 1.9 with `fill=1`. With SAREnv's discount, less than 1 point. | The baseline. |
| **ACO** (MMAS, Stützle & Hoos 2000) | Ants build a route one leg at a time. The pheromone stores the legs that good routes use. The pheromone evaporates, so the colony forgets bad choices. | Fits a graph route with a budget: each route is feasible by construction. | Close to the others on hubs. On tasks: 1.3 points behind CC, level with `climb` with `fill=1`, the slowest. |
| **ACO + local search** | The best ant of each iteration improves its plan with the moves of `climb`. Then it deposits. | MMAS reaches its best results with a local search. Here: the same quality, 27 % faster on dataset 21 (older code). | On. |
| **GA** (Holland) / **memetic** (Moscato 1989) | Cross two good plans and mutate them. The memetic version gives the best plan of each generation the same local search. | The TOP literature uses memetic algorithms. Here: 2.7 points of the bound more than the plain `climb` on 17 areas. | The second best: 1.3 points better than `climb` with `fill=1`, 0.6 behind CC. |
| **Cooperative coevolution** (Potter & De Jong 1994; `cc`) | One population per team, each evolving that team's task sequence with the GA's operators. A member is scored in the best plan so far: it takes its tasks from the other teams there. The context plan gets the same local search as the memetic GA. | A search is several teams, each with its own route: the plan splits by team on its own. | **Our choice**, and the one of `poa.pdf`. The best mean, and significantly better than `climb` with `fill=1`. |
| **NSGA-II** (Deb et al. 2002; `sarfoot.algos.nsga2`) | Non-dominated sorting and crowding, (μ + λ). Objectives: `disc`, and the team-hours off the trails (rescuer risk). Each team has a level: free, or only on the trails. | Coordinators trade the find against risk; one number hides that. The level lets one plan mix both kinds of teams, and `most` [limits the hours per team](#hours-off-the-trails-per-team). | A higher hypervolume than a weighted `climb` on 17 of 17 areas, by 0.015 on average (refer to the course report). Not in `ALGOS`: it returns a front, not one plan. |
| greedy | The best prize per hour, discounted if `late` < 1 (SAREnv's greedy on walking time). | Myopic. | The baseline. |
| random | Any reachable free hub. | — | The floor. |

Tested and removed (the code is in the git history, commit `74893a3`):

- **Hybrid genetic search** (HGS, Vidal et al. 2012): the best or level with the best in [long runs](Results-archive.md#long-runs) (50,000 evaluations), behind `climb` at 5000.
- **MAP-Elites** (Mouret & Clune 2015): worse than NSGA-II for the find against the risk, and [no help after a clue](Results-archive.md#map-elites-prototype).
- **Competitive coevolution** (Hillis 1990), plans against priors: the lowest worst regret, but [9–24 % less find](Results-archive.md#competitive-coevolution-prototype) if the usual prior is right.
- **GP** (Koza 1992), an evolved dispatch rule: it [does not move to another area](Results-archive.md#nsga-ii-and-gp-prototypes) reliably.
- **Lévy foraging** (Viswanathan et al. 1999): level with greedy, because we have a map. It stays the [field rule](Field-operations.md#2-during-the-shift) for a team without a link.

Not in sar-foot: PSO (removed: it moves in a continuous space, and a plan is a list of tasks), GWO (removed: a PSO
variant with a new metaphor, Camacho-Villalón, Dorigo & Stützle 2023), and
firefly, cuckoo, bat, whale and bee colony, for the same reason (Sörensen 2015). Physarum solves shortest paths, which
Dijkstra solves exactly.

Parameters and defaults:

| Function | Signature |
|---|---|
| `climb` | `climb(p, rng=None, evals=1500, fill=False)` (`rng=None`: the fixed seed 0; `fill=True`: greedy uses the time left after each move, as in the GA and CC) |
| `aco` | `aco(p, rng, evals=1500, ants=20, alpha=1.0, beta=2.0, rho=0.1)` |
| `ga` | `ga(p, rng, evals=1500, pop=30, elite=2)` |
| `cc` | `cc(p, rng, evals=1500, pop=10)` |
| `nsga2` (`sarfoot.algos.nsga2`) | `nsga2(p, rng, evals=1500, pop=30, levels=True, most=None) -> [(plan, disc, off-trail h, level)]`. The first population has the greedy plan with 0, 1, … all teams only on the trails. A child gets the level of each team from one parent, and each level flips with the chance 1 / teams. A plan is valid only with its level: `p.at_level(level).expand(plan)`. `levels=False`: all teams are free (the ablation). `most`: the [limit of the hours per team](#hours-off-the-trails-per-team) |
| `greedy`, `random` | `greedy(p, rng=None, evals=None)`, `random(p, rng, evals=None)` |

The local search uses evaluations from the same `evals`: as many per iteration as the ants (ACO) or the population
(GA). So the comparison stays fair.

The population methods (GA, CC, NSGA-II) start with the greedy plan as one member. So
GA and CC never return a plan worse than greedy.

## Shared tools

They make each planner short:

- `Problem.construct(choose)`: the teams take turns. Each turn, `choose(k, cur, cand, t)` picks the next hub from the
  free hubs that team k can still reach and come back from. Greedy and each ACO ant are one `choose` rule each.
  `seqs=`: go on from a plan.
- `Problem.feasible(seqs)`: the tasks that each team really does. A task has one owner: the first team that has it. A place that a team
  checked on its way is done: its task is dropped.
- `Problem.at_level(level)`: the same problem with a level per team (0 free, 1 only on the trails). Every planner works on it, for example `cc(p.at_level(1), rng)` for a
  plan that leaves the trails only to check a place within 30 m.
- `Problem.task`, `Problem.twin`: a sweep is two nodes, one per direction. `task[i]` is the task of node i, and
  `twin[i]` is the same task from the other end.
- `neighbour(p, seqs, k, move, i, j)` (`sarfoot/algos/__init__.py`): the plan after one move. The candidates of a move
  are the 30 nearest tasks (`NEAR`).
- `local_search(p, seqs, rng, evals, fill=False)` (`sarfoot/algos/__init__.py`): the hill climbing of `climb`, ACO, GA and CC. `fill`: after each move,
  greedy uses the time left.
- `splice` (one-point crossover of two routes), `vary` (one random move, then greedy uses the time left) and
  `tournament`: the GA's operators, also used by CC and NSGA-II.

## Add a planner

1. Write the function in a new file in `sarfoot/algos/`:

   ```python
   def my_planner(p, rng, evals=1500):
       return p.construct(lambda k, cur, cand, t: cand[np.argmax(p.eta(k, cur, cand, t) * rng.random(cand.size))])
   ```

2. Import it at the end of `sarfoot/algos/__init__.py` and add it to `ALGOS`.
3. Run `python -m tests.test_sarfoot`: it checks the routes of every planner in `ALGOS`.
4. Compare it: `python -m sarfoot.run --algos greedy,climb,my_planner --seeds 5`.

Next: [Results](Results.md).
