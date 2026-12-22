# Planners

Code: `sarfoot/algos/`. Every planner is a function `f(problem, rng, evals, **params) -> hub sequences` (one per
team). `ALGOS` in `sarfoot/algos/__init__.py` lists them.

## Recommendation

**Plan with cooperative coevolution (CC) or the memetic GA, and plan again at each shift.**

1. ACO is the reference: it solves routing on a graph, and a mountain is a graph: trails, passes, valleys, cliffs. Ants build routes one
   leg at a time. Thus each route is feasible by construction (reachable, back at the base in the budget). ACO is a
   known good method for the TOP (Ke, Archetti & Feng 2008).
2. The heuristic η (prize per hour, discounted at arrival) carries the domain knowledge. The pheromone τ learns which
   legs good plans share. The teams share one "taken" set, thus the colony splits the area between the teams without
   a separate assignment step.
3. On the Koester prior, CC and the GA are level. On tasks they are 2–7 points of the bound above ACO. All metaheuristics reach about half of the upper bound (`Problem.bound()`), and local search does
   not close the gap. Thus a better optimizer is not the next step: the gap is in the problem (refer to
   [Results](Results.md) and [Limits](Limits-and-next-steps.md)).
4. It plans again fast. After a shift, compute the posterior (`Problem.posterior`), set the starts to the teams'
   positions and the base to the base, and run it again on the remaining hours.

## The planners

The mechanism decides if a method fits, not the animal or the metaphor.

| Algorithm | Mechanism | Here | Verdict |
|---|---|---|---|
| **ACO** (MMAS, Stützle & Hoos 2000) | Ants build a route one leg at a time. The pheromone stores the legs that good routes use. The pheromone evaporates, so the colony forgets bad choices. | Fits a graph route with a budget: each route is feasible by construction. | Close to the GA on hubs, behind on tasks. |
| **ACO + local search** (`ls=True`, the default) | The best ant of each iteration improves its route with small moves: drop a hub, insert or replace a hub (one of the 8 closest free hubs), reverse a stretch. Then it deposits. | MMAS reaches its best results with a local search. Here: the same quality, 27 % faster on dataset 21. | On. |
| **GA** (Holland) / **memetic** (Moscato 1989; `ls=True`) | Cross two good plans and mutate them. The memetic version gives the best plan of each generation the same local search. | The TOP literature uses memetic algorithms. Here: +1.4 points of the bound on dataset 21, within the noise. | **A main planner.** |
| **PSO** | Particles move in a continuous space, pulled to their own best and to the swarm's best. | Our space is discrete: hub sequences. The snap to the nearest hub makes the landscape flat. | A baseline only. |
| **Lévy foraging** (Viswanathan et al. 1999) | A random walk with rare long jumps: optimal for sparse targets when there is **no** map. | We have a map, so an informed search wins: Lévy ≈ greedy. | The field fallback: no laptop, no link. Not in `ALGOS`: not compared. |
| **Cooperative coevolution** (Potter & De Jong 1994; `cc`) | One population per team, each evolving that team's waypoints with the GA's operators. A member is scored with the best member of every other population. The context plan gets the same local search as the memetic GA. | A search is several teams, each with its own route: the plan splits by team on its own. | **A main planner**: level with the memetic GA (refer to [Results](Results.md)). The planner of `poa.png`. |
| **NSGA-II** (Deb et al. 2002; `sarfoot.algos.nsga2`) | Non-dominated sorting and crowding, (μ + λ). Objectives: `disc`, and the team-hours off the trails (rescuer risk: CNSAS keeps teams on the trails at night). | Coordinators trade the find against risk; one number hides that. | A prototype. Not in `ALGOS`: it returns a front, not one plan. |
| **GP** (Koza 1992; `sarfoot.algos.gp`) | Evolve the dispatch rule of `construct`: a formula in the value, walk, return and time left of each candidate task. A hyper-heuristic (Burke et al. 2013). | The result is a rule that a coordinator can read, but it does not move to another area reliably. | A prototype. Not in `ALGOS`: it trains on some areas and runs on others. |
| greedy | The best discounted prize per hour (SAREnv's greedy on walking time). | Myopic. | The baseline. |
| random | Any reachable free hub. | — | The floor. |

Not in sar-foot: GWO (removed: a PSO variant with a new metaphor, Camacho-Villalón, Dorigo & Stützle 2023), and
firefly, cuckoo, bat, whale and bee colony, for the same reason (Sörensen 2015). Physarum solves shortest paths, which
Dijkstra solves exactly.

Parameters and defaults:

| Function | Signature |
|---|---|
| `aco` | `aco(p, rng, evals=1500, ants=20, alpha=1.0, beta=2.0, rho=0.1, ls=True)` |
| `ga` | `ga(p, rng, evals=1500, pop=30, elite=2, sigma=0.05, seed_plan="greedy", ls=True)` |
| `pso` | `pso(p, rng, evals=1500, pop=30, w=0.729, c1=1.49445, c2=1.49445, seed_plan="greedy")` |
| `cc` | `cc(p, rng, evals=1500, pop=10, sigma=0.05, seed_plan="greedy", ls=True)` |
| `nsga2` (`sarfoot.algos.nsga2`) | `nsga2(p, rng, evals=1500, pop=30, sigma=0.05, seed_plan="greedy") -> [(plan, disc, off-trail h)]` |
| `gp` (`sarfoot.algos.gp`) | `gp(problems, rng, evals=600, pop=30, max_depth=6) -> (tree, fitness / greedy)`; `plan(p, tree)`, `text(tree)` |
| `levy` (`sarfoot.algos.levy`) | `levy(p, rng, evals=None, mu=2.0)` |
| `greedy`, `random` | `greedy(p, rng=None, evals=None)`, `random(p, rng, evals=None)` |

The local search uses evaluations from the same `evals`: as many per iteration as the ants (ACO) or the population
(GA). Thus the comparison stays fair.

The population methods (PSO, GA, CC, NSGA-II) start with the greedy plan as one member (`seed_plan="greedy"`). Thus
PSO, GA and CC never return a plan worse than greedy. GP starts with greedy's rule (v·d / w) and keeps its best tree. Give them another plan to refine it (`seed_plan=aco_plan`), or `None` to start from scratch.

## Shared tools

They make each planner short:

- `Problem.construct(choose)`: the teams take turns. Each turn, `choose(k, cur, cand, t)` picks the next hub from the
  free hubs that team k can still reach and come back from. Greedy, Lévy and each ACO ant are one `choose` rule each.
- `Problem.decode(x)`: a vector in [0, 1]^(teams·k·2) gives k waypoints per team, each snapped to the nearest hub.
  PSO and GA search this space. `Problem.encode(seqs)` is the inverse.
- `Problem.feasible(seqs)`: the hubs that each team really visits.
- `local_search(p, seqs, rng, evals)` (`sarfoot/algos/__init__.py`): the hill climbing of ACO, GA and CC.
- `vary(p, rng, a, b, sigma)` and `tournament(rng, x, f)`: the GA's crossover, mutation and selection, also used by CC,
  NSGA-II and GP.

## Add a planner

1. Write the function in a new file in `sarfoot/algos/`:

   ```python
   def my_planner(p, rng, evals=1500):
       return p.construct(lambda k, cur, cand, t: cand[np.argmax(p.eta(cur, cand, t) * rng.random(cand.size))])
   ```

2. Import it at the end of `sarfoot/algos/__init__.py` and add it to `ALGOS`.
3. Run `python -m tests.test_sarfoot`: it checks the routes of every planner in `ALGOS`.
4. Compare it: `python -m sarfoot.run --algos greedy,aco,my_planner --seeds 5`.

Next: [Field operations](Field-operations.md).
