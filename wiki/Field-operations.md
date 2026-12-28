# Field operations

How to use the planners in a search. This is the workflow that we have in mind: no map does these steps yet, and nobody has tried it in a real search.

> **Daylight and normal weather only.** Do not use these plans at night or in snow.

## 1. Before the first shift

The IPP (initial planning point) is known. The teams drive to the trailheads.

1. Pick the SAREnv dataset whose terrain matches the area, or generate one with `sarenv.DataGenerator`
   (`scripts/make_dataset.py`). Without a dataset, use `--point lon,lat`
   (`python -m sarfoot.run --point lon,lat --victim ...`).
2. Pick the lost person's category (`--victim`): the mental state first, then the age, then the activity. If two fit, blend
   them (`hunter:0.5,despondent:0.5`).
3. Give each team its start and its base: `Problem(..., starts=[(row, col), ...], base=[(row, col), ...])` (the
   trailheads; the base defaults to the start). Each route ends at its base in the budget.
4. Run `cc` with `evals=5000` on the search tasks (the default). Each team then gets zones and trail stretches, the units that
   the TAS cell gives out (Z and L), not a free route (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)).
5. Give each team its route from `out/routes.geojson` (WGS84 lines). The code does not write GPX: convert the file for a GPS
   device.

**Containment.** Put people on the roads and trails by which the person can leave the area, at the same time as the
search. `python -m sarfoot.poa --elapsed H` draws how far a walker can be after H hours (Koester p. 78). CNSAS (Annex B) gives
containment a high priority for hikers, hunters and children of 7–12, and a low priority for children of 1–6.

For hikers, CNSAS gives containment the **highest** priority (2010, p. 33), and it asks for small, fast teams with dog units. The planner does neither: plan them by hand.

## 2. During the shift

- The teams follow their routes.
- If a team loses the link, it uses the Lévy rule: go to a near, rich segment; sometimes move far.

## 3. At each shift change (receding horizon)

1. Load the GPS tracks of the teams as routes (cell index arrays and times).
2. `terrain = problem.searched(routes)`: each searched cell keeps p · Π(1 − POD) over its sightings, and the ROW goes
   up. A high ROW calls for more investigation or a larger circle, not for more search in it (Koester p. 313).
3. Build a new `Problem` on this terrain with the teams' positions as `starts`, the base as
   `base`, and the remaining hours. If a team cannot walk back to its base in this time, the code stops and names the team:
   give it a nearer base (a road where a car can wait) or more time.
4. Run `cc` again. Optional: improve another plan: `local_search(p, old_plan, rng, evals)`.

**Task status.** The TAS procedure has three: to search, in progress, searched. The task numbers never start again at a new
shift or day (Z1, Z2, P3, L4). After a negative search by a helicopter, a drone or a dog unit, the task
stays **to search** for the ground teams. `Problem.searched` lowers the probability there, but it does not hold a status:
keep the status by hand.

![Three maps: the probability before the search, after the first shift and after the second. The dark trails near the start become pale, and the share outside the circle grows](img/shifts.png)

*Two shifts of four teams in Val Gardena, and nobody is found. Blue: the routes of the last shift (CC). The first shift clears the trails near the start, and the second goes farther out.
The bars are for the full circle; the maps show its middle. After each shift, the person is more probably **outside** the circle: 50 %, then 62 %, then 68 %. In this example all the teams start again from the base.*

## 4. Clues

The code has no clue model. By hand: multiply the prior near the clue and normalise it again. The new map does not know the searches that
you did before. So put them on it again, or the plan sends the teams to ground that they already searched:

1. `t = replace(terrain, prob=map)`: `terrain` is the one before any search. The grid must be the same.
2. `t = Problem(t, ..., plan=False).searched(routes)`, with all the routes until now.
3. `Problem(t, ...)`, and plan again.

How often each clue appears: [Italian SAR cases](Italian-SAR-cases.md#clues).

## Settings from the teams

Set `teams` from the real teams. The sight range R and the POD come from the cover (`SIGHT`, refer to
[Search problem](Search-problem.md#sight-range-and-pod)). Change them with `sight=` for a subject that is hard to see. The team leaders can measure the AMDR in the field (Koester
et al. 2004) and put it in as R. In Trentino, the teams are of the Soccorso Alpino e Speleologico Trentino
(CNSAS); in Alto Adige, of CNSAS and the Bergrettungsdienst (BRD). Dense dwarf pine (mugo) and the Vaia windthrow are
denser than any measured site: give them a lower R and POD with `sight=`.

**Who coordinates** is not in this wiki. We found no official text of the provincial plan for missing persons. The notes in
[sar-foot/papers](../sar-foot/papers/README.md#67-trentino-command-chain-ai-text-unverified) are unverified AI text: ask the
provincial authorities before you use them.
