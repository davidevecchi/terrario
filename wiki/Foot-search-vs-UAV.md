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
| Speed | constant, ~10 m/s | Tobler's hiking function × a factor for the trail grade or the cover, capped at 2 km/h (`search_kmh`, Koester's search rate) |
| Obstacles | none | cliffs (slope > 40°; a climber: 65° on rock), water |
| Time | the path length | walking time; trails are fast |
| Seen area | a camera disk (altitude, FOV) | a sweep of ~60 m (4 searchers 15 m apart), POD < 1 per pass |

Thus the budget is always too small. Four teams that walk 4 hours see about 2–3 km². The "medium" mountainous area is
30 km².

The search is then a **team orienteering problem** (TOP):

- each team collects prizes (probability) along a route;
- the time is limited;
- early finds count more.

Coverage patterns (spiral, lawnmower) do not apply, because they spend the time evenly over the area.

Next: [Terrain and walk model](Terrain-and-walk-model.md).
