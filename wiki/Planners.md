# Planners

Code: `sarfoot/algos/`. Every planner is a function `f(problem, rng, evals, **params) -> hub sequences` (one per
team). `ALGOS` in `sarfoot/algos/__init__.py` lists them.

## Recommendation

**Use Ant Colony Optimisation (MAX-MIN Ant System) to plan, and plan again at each shift.**

1. ACO solves routing on a graph, and a mountain is a graph: trails, passes, valleys, cliffs. Ants build routes one
   leg at a time. Thus each route is feasible by construction (reachable, in budget). ACO is a known good method for
   the TOP (Ke, Archetti & Feng 2008).
2. The heuristic η (prize per hour, discounted at arrival) carries the domain knowledge. The pheromone τ learns which
   legs good plans share. The teams share one "taken" set, thus the colony splits the area between the teams without
   a separate assignment step.
3. On the fitness (the discounted score) it is close to GA and PSO: within 0.1 points on dataset 21, 0.2 points
   below GA on dataset 20 (refer to [Results](Results.md)). On the older model it was first on 3 of 4 scenarios. GA
   and PSO are 3–4× faster.
4. It plans again fast. After a shift, compute the posterior (`Problem.posterior`), set the starts to the teams'
   positions, and run it again on the remaining hours.

## The planners

| Algorithm | Metaphor | Encoding | Use it for | Weak point |
|---|---|---|---|---|
| **ACO** (MMAS) | ants, pheromone trails | hub sequences, built leg by leg | **the main planner** | many parameters (α, β, ρ) |
| **GA** (real-coded) | evolution | k waypoints per team | a second planner; good on POS | slow to converge on long routes |
| **PSO** | bird flocks | k waypoints per team | to refine a plan, few waypoints ("search around these spots") | the snap to hubs makes the landscape flat in places |
| **GWO** | wolves hunt prey (predator–prey) | k waypoints per team | the same as PSO; few parameters | converges early; no better than PSO here |
| **Lévy foraging** | animal foraging | a rule, no optimiser | the field fallback: no laptop, no link | no plan; teams can cross |
| greedy | — | a rule | the baseline (SAREnv's greedy on walking time) | myopic |
| random | — | a rule | the floor | — |

Parameters and defaults:

| Function | Signature |
|---|---|
| `aco` | `aco(p, rng, evals=1500, ants=20, alpha=1.0, beta=2.0, rho=0.1)` |
| `ga` | `ga(p, rng, evals=1500, pop=30, elite=2, sigma=0.05, seed_plan="greedy")` |
| `pso` | `pso(p, rng, evals=1500, pop=30, w=0.729, c1=1.49445, c2=1.49445, seed_plan="greedy")` |
| `gwo` | `gwo(p, rng, evals=1500, pop=30, seed_plan="greedy")` |
| `levy` | `levy(p, rng, evals=None, mu=2.0)` |
| `greedy`, `random` | `greedy(p, rng=None, evals=None)`, `random(p, rng, evals=None)` |

The swarm methods (PSO, GWO, GA) start with the greedy plan as one member (`seed_plan="greedy"`). Thus they never
return a plan worse than greedy. Give them another plan to refine it (`seed_plan=aco_plan`), or `None` to start from
scratch.

## Two shared tools

They make each planner short:

- `Problem.construct(choose)`: the teams take turns. Each turn, `choose(k, cur, cand, t)` picks the next hub from the
  free hubs that team k can still reach. Greedy, Lévy and each ACO ant are one `choose` rule each.
- `Problem.decode(x)`: a vector in [0, 1]^(teams·k·2) gives k waypoints per team, each snapped to the nearest hub.
  PSO, GWO and GA search this space. `Problem.encode(seqs)` is the inverse.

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
