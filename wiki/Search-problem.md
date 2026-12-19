# Search problem and metrics

Code: `sarfoot/problem.py`. One simulator scores every planner. Thus the comparison is fair.

## The problem

1. **Hubs**: the local maxima of the prior summed over 150 m, which the teams can reach in the budget. The best 300
   are kept. They are the "segments" of a SAR plan.
2. **Fastest paths**: Dijkstra from every hub on the walking-time graph (`scipy.sparse.csgraph`).
3. **A plan**: one hub sequence per team. `expand()` walks it on the fastest paths until the time is up.
4. **Sightings**: a team sees every cell within `sweep_m / 2` of its track. The j-th team that sees a cell finds a
   person there with probability pod·(1 − pod)^j (Bayesian search, Stone 1975).

```python
Problem(terrain, teams=4, hours=4.0, sweep_m=60.0, pod=0.8, hubs=300, hub_m=150.0,
        starts=None, victims=None, profile="hiker", search_kmh=2.0)
```

- `starts`: one (row, col) per team. Default: the IPP for all.
- `victims`: flat cell indices, for the "found" metric.
- `profile`: the rescuers' walk profile.
- `search_kmh`: the speed cap while a team searches. `None`: Tobler's travel speed.

## Metrics

SAREnv's Eqs. 4–8, in walking time instead of drone distance:

| Metric | Definition |
|---|---|
| `pos` | The probability of success, Σ p·(1 − (1 − pod)^k), k = the teams that saw the cell. With pod = 1, this is SAREnv's L. |
| `disc` | The same, each find × λ^t (t in hours, λ = 0.05^(1/hours)). This is the **fitness** of all planners. |
| `found` | The expected share of sampled lost persons found: 90 % from the prior, 10 % uniform (SAREnv's `percent_random_samples`, a test against a wrong model). |
| `t_find` | The mean time to the first sighting of the persons seen. |
| `km` | The distance that all teams walk. |

## The posterior

`Problem.posterior(routes)`: the cells that were searched lose (1 − pod) of their probability. Use it to plan the
next shift (refer to [Field operations](Field-operations.md)).

## Memory

The hub trees use hubs × nodes × 8 bytes:

- 300 hubs on the "large" 30 m grid: ~360 MB.
- "medium" at 10 m: ~2.8 GB peak, 110 s for a run with 300 evaluations.

Next: [Planners](Planners.md).
