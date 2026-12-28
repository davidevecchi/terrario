# Planners

Code: `sarfoot/algos/`. Every planner is a function `f(problem, rng, evals, **params) -> hub sequences` (one per
team). `ALGOS` in `sarfoot/algos/__init__.py` lists them.

## Recommendation

**Use `cc`: cooperative coevolution, with the greedy fill.** The fill is a part of `cc`, there is nothing to switch on.

```bash
python -m sarfoot.run --point 11.150,46.065 --victim hiker --algos cc --evals 5000
```

1. **Why CC**: it has the best mean in our final experiments ([Results](Results.md)), and it fits the problem: one population per team, and the teams evolve together.
2. **Why the fill**: after each change, greedy uses the time that is left. Most of the gain comes from it. Hill climbing with the same fill (`climb`, `fill=1`) is level with CC in
   our tests, so it is a good simple alternative in Python. The command line has only the plain `climb`, which is the baseline.
3. **Plan again at each shift**: compute the posterior (`Problem.searched`), set the starts to the teams' positions, and run `cc` on the hours that are left
   ([Field operations](Field-operations.md)).
4. **The same seed gives the same plan.** Without a fixed seed, two runs can give two different plans of nearly the same value.
5. **A better optimizer is not the next step.** The gap to the upper bound is in the problem and in the bound itself ([Limits](Limits-and-next-steps.md)).

The tasks do not depend on the planner: their borders and numbers stay the same for the coordinator. The planner decides who does each task, in which order, and from which end a
team starts a sweep.

## The planners

The mechanism decides if a method fits, not the animal or the metaphor.

| Algorithm | Mechanism | Here | Verdict |
|---|---|---|---|
| **Hill climbing** (`climb`) | The greedy plan, then one random move per evaluation: drop, insert, replace or reverse. A move that raises the fitness stays. A move can take a task from another team (a transfer) or exchange two tasks (a swap). | The simplest method: level with the best with SAREnv's discount. Without it, 1.9 points behind CC, and 0.4 with `fill=1`. | The baseline. |
| **ACO** (MMAS, Stützle & Hoos 2000) | Ants build a route one leg at a time. The pheromone stores the legs that good routes use. The pheromone evaporates, so the colony forgets bad choices. | Fits a graph route with a budget: each route is feasible by construction. | Close to the others on hubs. On tasks: behind CC and `climb` with `fill=1`, the slowest. |
| **ACO + local search** (`ls=True`, the default) | The best ant of each iteration improves its plan with the moves of `climb`. Then it deposits. | MMAS reaches its best results with a local search. Here: the same quality, 27 % faster on dataset 21 (older code). | On. |
| **GA** (Holland) / **memetic** (Moscato 1989; `ls=True`) | Cross two good plans and mutate them. The memetic version gives the best plan of each generation the same local search. | The TOP literature uses memetic algorithms. Here: 1.4 points of the bound more than the plain `climb` on 10 areas. | Level with `climb` with `fill=1`: the gain is from the fill. |
| **Lévy foraging** (Viswanathan et al. 1999) | A random walk with rare long jumps: optimal for sparse targets when there is **no** map. | We have a map, so an informed search wins: Lévy ≈ greedy. | The field fallback: no laptop, no link. Not in `ALGOS`: not compared. |
| **Cooperative coevolution** (Potter & De Jong 1994; `cc`) | One population per team, each evolving that team's task sequence with the GA's operators. A member is scored in the best plan so far: it takes its tasks from the other teams there. The context plan gets the same local search as the memetic GA. | A search is several teams, each with its own route: the plan splits by team on its own. | **Our choice**, and the one of `poa.pdf`. The best mean; `climb` with `fill=1` is close behind. |
| **Hybrid genetic search** (Vidal et al. 2012; `hgs`) | A GA that also rewards plans that differ from the others, and improves every child with the moves of `climb`. | Among the strongest methods for vehicle routing. | **For long runs** (`evals=50000`): the best or level with the best. Not for short runs: at 5000 it is behind `climb`. |
| **NSGA-II** (Deb et al. 2002; `sarfoot.algos.nsga2`) | Non-dominated sorting and crowding, (μ + λ). Objectives: `disc`, and the team-hours off the trails (rescuer risk). | Coordinators trade the find against risk; one number hides that. | A little better than a weighted `climb` (9 of 10 areas). Weak at zero hours off the trails: plan on the trails directly (refer to [Final experiments](Results.md#final-experiments)). Not in `ALGOS`: it returns a front, not one plan. |
| **MAP-Elites** (Mouret & Clune 2015; `sarfoot.algos.mapelites`) | A grid over two features of a plan: the team-hours off the trails and the share of the find in the first hour. Each box keeps its best plan. | A catalogue of plans that differ, for a coordinator to choose from. | A prototype. Not in `ALGOS`. For the find against the risk, NSGA-II is better on the datasets; an archive does not help after a clue (refer to [Results](Results-archive.md#map-elites-prototype)). |
| **Competitive coevolution** (Hillis 1990; `sarfoot.algos.coev`) | Plans (hosts) against priors (parasites). A prior on which the leading plan is bad gets a larger share (replicator dynamics). The best worst case is kept. | The prior is uncertain, and one prior hides that. | A prototype. Not in `ALGOS`: it needs a set of priors. The lowest worst regret on four areas, but 9–24 % less find if the usual prior is right (refer to [Results](Results-archive.md#competitive-coevolution-prototype)). |
| **GP** (Koza 1992; `sarfoot.algos.gp`) | Evolve the dispatch rule of `construct`: a formula in the value, walk, return and time left of each candidate task. A hyper-heuristic (Burke et al. 2013). | The result is a rule that a coordinator can read, but it does not move to another area reliably. | A prototype. Not in `ALGOS`: it trains on some areas and runs on others. |
| greedy | The best prize per hour, discounted if `late` < 1 (SAREnv's greedy on walking time). | Myopic. | The baseline. |
| random | Any reachable free hub. | — | The floor. |

Not in sar-foot: PSO (removed: it moves in a continuous space, and a plan is a list of tasks), GWO (removed: a PSO
variant with a new metaphor, Camacho-Villalón, Dorigo & Stützle 2023), and
firefly, cuckoo, bat, whale and bee colony, for the same reason (Sörensen 2015). Physarum solves shortest paths, which
Dijkstra solves exactly.

Parameters and defaults:

| Function | Signature |
|---|---|
| `climb` | `climb(p, rng=None, evals=1500, fill=0.0)` (`rng=None`: the fixed seed 0; `fill=1`: greedy uses the time left after each move, as in the GA and CC) |
| `aco` | `aco(p, rng, evals=1500, ants=20, alpha=1.0, beta=2.0, rho=0.1, ls=True)` |
| `ga` | `ga(p, rng, evals=1500, pop=30, elite=2, seed_plan="greedy", ls=True)` |
| `cc` | `cc(p, rng, evals=1500, pop=10, seed_plan="greedy", ls=True)` |
| `hgs` | `hgs(p, rng, evals=1500, mu=10, lam=20, elite=4, close=3, educate=150, seed_plan="greedy")` |
| `nsga2` (`sarfoot.algos.nsga2`) | `nsga2(p, rng, evals=1500, pop=30, fill=0.5, caps=6) -> [(plan, disc, off-trail h)]`. `fill`: the share of the children in which greedy uses the time left; `caps`: the start plans of `careful(p, cap_h)`, greedy with at most `cap_h` hours off the trails per team, for budget / 2, / 4, …, and one plan with 0 h: only trails (`careful_plans`) |
| `mapelites` (`sarfoot.algos.mapelites`) | `mapelites(p, rng, evals=1500, pop=30, seed_plan="greedy") -> {box: (plan, disc, off-trail h, first-hour share)}`; `move(p, q, plan)`: the plan on the same area with another prior |
| `coev` (`sarfoot.algos.coev`) | `coev(p, S, ref, rng, evals=1500, pop=30, elite=2, eta=10.0, seed_plan="greedy") -> (plan, shares)`; `scenarios(terrain, victims)`: the priors (`behaviours=`: from `agents.plausible`); `against(p, S, ref)`: the problem with the worst regret as fitness, for `ga` or `local_search` |
| `gp` (`sarfoot.algos.gp`) | `gp(problems, rng, evals=600, pop=30, max_depth=6) -> (tree, fitness / greedy)`; `plan(p, tree)`, `text(tree)` |
| `levy` (`sarfoot.algos.levy`) | `levy(p, rng, evals=None, mu=2.0)` |
| `greedy`, `random` | `greedy(p, rng=None, evals=None)`, `random(p, rng, evals=None)` |

The local search uses evaluations from the same `evals`: as many per iteration as the ants (ACO) or the population
(GA). So the comparison stays fair.

The population methods (GA, CC, HGS, NSGA-II, MAP-Elites, `coev`) start with the greedy plan as one member (`seed_plan="greedy"`). So
GA, CC and HGS never return a plan worse than greedy. GP starts with greedy's rule (v·d / w) and keeps its best tree. Give them another plan to refine it (`seed_plan=aco_plan`), or `None` to start from scratch.

## Shared tools

They make each planner short:

- `Problem.construct(choose)`: the teams take turns. Each turn, `choose(k, cur, cand, t)` picks the next hub from the
  free hubs that team k can still reach and come back from. Greedy, Lévy and each ACO ant are one `choose` rule each.
  `seqs=`: go on from a plan.
- `Problem.feasible(seqs)`: the tasks that each team really does. A task has one owner: the first team that has it.
- `Problem.task`, `Problem.twin`: a sweep is two nodes, one per direction. `task[i]` is the task of node i, and
  `twin[i]` is the same task from the other end.
- `neighbour(p, seqs, k, move, i, j)` (`sarfoot/algos/__init__.py`): the plan after one move. The candidates of a move
  are the 30 nearest tasks (`NEAR`).
- `local_search(p, seqs, rng, evals, fill=0)` (`sarfoot/algos/__init__.py`): the hill climbing of `climb`, ACO, GA and CC. `fill`: the share of the moves
  after which greedy uses the time left.
- `splice` (one-point crossover of two routes), `vary` (one random move, then greedy uses the time left) and
  `tournament`: the GA's operators, also used by CC, NSGA-II, MAP-Elites and `coev` (GP: `tournament` only).

## Add a planner

1. Write the function in a new file in `sarfoot/algos/`:

   ```python
   def my_planner(p, rng, evals=1500):
       return p.construct(lambda k, cur, cand, t: cand[np.argmax(p.eta(cur, cand, t) * rng.random(cand.size))])
   ```

2. Import it at the end of `sarfoot/algos/__init__.py` and add it to `ALGOS`.
3. Run `python -m tests.test_sarfoot`: it checks the routes of every planner in `ALGOS`.
4. Compare it: `python -m sarfoot.run --algos greedy,climb,my_planner --seeds 5`.

Next: [Field operations](Field-operations.md).
