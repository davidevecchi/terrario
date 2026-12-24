# Field operations

How to apply the planners in a search. This is the intended workflow. No map does these steps yet.

## 1. Before the first shift

The IPP (initial planning point) is known. The teams drive to the trailheads.

1. Pick the SAREnv dataset whose terrain matches the area, or generate one with `sarenv.DataGenerator`
   (`scripts/make_dataset.py`). Without a dataset, use `--point lon,lat`
   (`python -m sarfoot.run --point lon,lat --victim ...`).
2. Pick the lost person's category (`--victim`): the mental state first, then the age, then the activity. If two fit, blend
   them (`hunter:0.5,despondent:0.5`).
3. Give each team its start and its base: `Problem(..., starts=[(row, col), ...], base=[(row, col), ...])` (the
   trailheads; the base defaults to the start). Each route ends at its base in the budget.
4. Run `climb` with `evals=3000` on the search tasks (the default). Each team then gets zones and trail stretches, the units that
   the TAS cell gives out (Z and L), not a free route (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)).
5. Give each team its route from `out/routes.geojson` (WGS84 lines). The code does not write GPX: convert the file for a GPS
   device.

**Containment.** Put people on the roads and trails by which the person can leave the area, at the same time as the
search. `python -m sarfoot.poa --elapsed H` draws how far a walker can be after H hours (Koester p. 78). CNSAS (Annex B) gives
containment a high priority for hikers, hunters and children of 7–12, and a low priority for children of 1–6.

## 2. During the shift

- The teams follow their routes.
- If a team loses the link, it uses the Lévy rule (`levy`): go to a near, rich segment; sometimes move far.

## 3. At each shift change (receding horizon)

1. Load the GPS tracks of the teams as routes (cell index arrays and times).
2. `terrain = problem.searched(routes)`: each searched cell keeps p · Π(1 − POD) over its sightings, and the ROW goes
   up. A high ROW calls for more investigation or a larger circle, not for more search in it (Koester p. 313).
3. Build a new `Problem` on this terrain with the teams' positions as `starts`, the base as
   `base`, and the remaining hours.
4. Run `climb` again. Optional: improve another plan: `local_search(p, old_plan, rng, evals)`.

**Task status.** The TAS procedure has three: to search, in progress, searched. The task numbers never start again at a new
shift or day (Z1, Z2, P3, L4). After a negative search by a helicopter, a drone or a dog unit, or at night, the task
stays **to search** for the ground teams. `Problem.searched` lowers the probability there, but it does not hold a status:
keep the status by hand.

## 4. Clues

A found item or a sighting: multiply the prior near the clue, normalise again, and plan again. How often each clue
appears, and a better method: [Italian SAR cases](Italian-SAR-cases.md#clues).

## Settings from the teams

Set `teams` from the real teams. The sight range R and the POD come from the cover (`SIGHT`, refer to
[Search problem](Search-problem.md#sight-range-and-pod)). Change them with `sight=` for the night (W × 0.34; on the
trails `"way": 0.43`) or a subject that is hard to see. The team leaders can measure the AMDR in the field (Koester
et al. 2004) and put it in as R. Refer to [Trentino-Alto Adige](Trentino-Alto-Adige.md).
