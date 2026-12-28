# Foot search vs. UAV search

## What SAREnv gives

- A probability-of-area (POA) map on a 30 m grid. It multiplies Koester's find-location shares (linear 25 %, field
  14 %, road 13 %, structure 13 %, drainage 12 %, water 8 %, woods 7 %, ...) by a log-normal distance-from-IPP model,
  then normalises.
- Four environment sizes per terrain class. For "mountainous temperate" (the Alps), the radii are 1.1, 3.1, 5.8 and
  18.3 km (the quartiles and the 95th percentile of the find distance).
- Metrics: the likelihood L(π) = ∫ P(x) over the seen area (Eq. 4), the time-discounted score I(π) = ∫ λ^t(x) P(x)
  (Eq. 5, with λ = 0.05^(1/t_end), Eq. 6), and the share of sampled persons found (Eq. 7–8).
- UAV baselines: spiral, concentric circles, pizza zigzag, greedy and random walk.

The paper finds this: when the budget is too small to cover the area, greedy is as good as the exhaustive patterns. On
the time-discounted score, greedy and random are better or equal. The paper names terrain elevation and
time-dependent probability as future work. It does not discuss ground teams, obstacles, or bio-inspired methods.

## Why a foot search is different

| | UAV (SAREnv) | Foot team (sar-foot) |
|---|---|---|
| Speed | constant, ~10 m/s | Tobler's hiking function × a factor for the trail grade or the cover; a team takes at most 0.68 × Tobler on a trail (a hasty search) and 0.40 × off it (2 km/h on flat ground, Koester's search rate) |
| Obstacles | none | cliffs and slopes above 40° (a climber: neither), water |
| Time | the path length | walking time; trails are fast |
| Seen area | a camera disk (altitude, FOV) | one searcher: a sight range of 30 m in a wood to 82 m or more in the open, POD 0.55–0.8 per pass (Koester's detection experiments) |

So the budget is always too small. Four teams that search 4 hours at 2 km/h see a band 60 m wide in a wood and
164 m wide in the open: about 2–5 km². The "medium" mountainous area is 30 km².

The search is then a **team orienteering problem** (TOP):

- each team collects prizes (probability) along a route;
- the time is limited;
- a place that one team already searched is worth less to the others.

SAREnv also discounts late finds. We can do it too (`--late 0.05`), but by default an early and a late find count the same: [why](Results.md#final-experiments).

Coverage patterns (spiral, lawnmower) do not apply, because they spend the time evenly over the area.

Next: [Terrain and walk model](Terrain-and-walk-model.md).
