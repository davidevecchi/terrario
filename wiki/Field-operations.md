# Field operations

How to apply the planners in a search. This is the intended workflow. No map does these steps yet.

## 1. Before the first shift

The IPP (initial planning point) is known. The teams drive to the trailheads.

1. Pick the SAREnv dataset whose terrain matches the area, or generate one with `sarenv.DataGenerator`
   (`scripts/make_dataset.py`). Without a dataset, use `--point lon,lat`.
2. Pick the lost person's category (`--victim`). If it is not known, use `average`.
3. Give each team its start: `Problem(..., starts=[(row, col), ...])` (the trailheads).
4. Run ACO with `evals=3000`.
5. Give each team its route as a GPX or GeoJSON line (`Terrain.to_wgs84`, `out/routes.geojson`).

## 2. During the shift

- The teams follow their routes.
- If a team loses the link, it uses the Lévy rule (`levy`): go to a near, rich segment; sometimes move far.

## 3. At each shift change (receding horizon)

1. Load the GPS tracks of the teams as routes (cell index arrays and times).
2. `prob = problem.posterior(routes)`: the cells that were searched lose (1 − pod) of their probability.
3. Build a new `Terrain` with this `prob`, and a new `Problem` with the teams' positions and the remaining hours.
4. Run ACO again.
5. Optional: refine the result with GA or PSO: `ga(p, rng, seed_plan=aco_plan)`.

## 4. Clues

A found item or a sighting: multiply the prior near the clue, normalise again, and plan again.

## Settings from the teams

Set `teams`, `sweep_m` and `pod` from the real team sizes and the vegetation. A forest needs a narrower sweep and gives
a lower POD. Refer to [Trentino-Alto Adige](Trentino-Alto-Adige.md).
