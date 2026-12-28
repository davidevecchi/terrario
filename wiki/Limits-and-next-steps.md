# Limits and next steps

- **A static person.** The prior does not move. The predator–prey model in the strict sense (a mobile person) needs a
  prior that diffuses with time. The SAREnv paper names it as future work. Then the gain of a sighting depends on its
  time: `prob[t_index, cell]` in `Problem.sightings`.
  Koester finds no clear link between the time missing and the distance (pp. 50–51).
- **No direction of travel.** Koester's dispersion angle (p. 80; hiker median 23°) narrows the prior around the
  line to an intended destination. It needs that destination, so the prior does not use it.
- **Sight range and POD** (`SIGHT`, refer to [Search problem](Search-problem.md#sight-range-and-pod)):
  - The AMDR values come from six US forest sites. Open ground (meadow, rock, scree) has no measurement: its R of
    82 m is a lower bound. Dwarf pine (mugo) and windthrow are denser than any measured site.
  - Only the vegetation at the two ends limits the view: no relief (a gully, a ridge hides a person), and no long
    view along a trail (trails keep the R of their cover). The upgrade is one ray per offset: R = the min of R over
    the cells on the ray, with the open R on trail cells, and the DEM in the same pass (`sightings`). It costs up to
    ~8 cells per sighting in the hot loop.
  - Daylight and normal weather only.
  - **Built-up land has no source.** `built` takes the densest measured site (29 m, POD 0.55), because buildings
    block the view. Roads in a town still get the trail POD and hasty speed. A town is searched by other means.
  - **Water has the POD of open ground (0.8).** It is for a person on the shore. A team on foot does not see a submerged person, so after a
    search the probability on a lake or a river is too low: search it by other means.
  - Each pass is independent of the ones before. A person whom one team missed, because a gully hides them, is probably missed again. So
    after several passes the POD is too high.
  - A hasty team on a trail walks faster with the same R and POD. No source gives a factor of the POD for the speed.
- **The speeds have no pauses.** They come from the GPS fit of 61 tracks in Virginia ([The speed of a team](Search-problem.md#the-speed-of-a-team)). The Alps can differ.
- **A check takes 5 minutes** for each place, a hut or a peak. This is our assumption. Ask the CNSAS for a better value.
- **A person on the cell of a hut counts as inside.** Who walks past finds nobody on that cell (20 m), also not a person beside the hut.
- **The 30 m rule costs a part of the find**: refer to [Search problem](Search-problem.md#the-problem).
- **Buildings without a type** (`building=yes`) are no points: a team sees them only when it walks past ([why](Search-problem.md#search-tasks-nodestasks)). A person inside is missed. For dementia this counts more: 20–35 % of the finds are at structures.
- **The gap to the upper bound.** The planners reach 44–64 % of `Problem.bound()`. Neither local search nor
  prize-aware legs nor the sight-disk prize change that on dataset 21 (refer to [Results](Results.md)). So a large
  part of the gap is probably in the bound: it ignores the walk out to rich ground and back to the base. A tighter
  bound (an LP relaxation of the hub problem, or the walk out and back charged to each cell) would tell how much.
- **Hubs are points.** A team passes a hub; it does not sweep a segment. Dense hubs (150 m) make the routes zigzag
  through rich areas, which is close. A real segment search pattern is a next step.
- **No partial task.** With a short budget, a task that does not fit is left out, also if a part of it fits
  (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)).
- **Steep ground.** Off the trails, no team goes on ground steeper than 40° (no study gives one value for this limit). With this rule the find of `climb` changed by −0.7 (21), +1.2 (20),
  −1.3 (Chegul) and −0.3 points (Povo; one run each), and 1–7 % of the prior dropped out of reach: search that ground with climbers or a drone. A 20 m cell can hide a short steep part.
- **Memory.** The hub trees need more than 1 GB on a 10 m grid (refer to [Development](Development.md#memory-of-the-hub-trees)).
- **Wetlands** are passable (factor 0.3), and their category is Koester's "water".
- **Not calibrated.** The walk factors are start values from the literature.
- **Free parameters of the prior.** `EPS` (`prior.py`) has no source. How much a plan loses when `EPS` and the find model are wrong: refer to
  [Results](Results-archive.md#competitive-coevolution-prototype). The
  feature PDENs outside the foot group (climber, dementia, despondent, children) come from their Koester shares over the hikers' US area, and
  their relief factor is the hikers' (Jacobs has no others). Jacobs' PDENs are for a 40 m band; ours is 15 m, so the
  feature factors are probably low (his 20 m values: trails 8, roads 4.5).
- **Blanks in small tables.** In a table of fewer than 14 finds, a blank feature gets the PDEN of the other ground
  (climber: roads, structures). No source gives a better value.
- **Structures.** Their US area is taken as the roads'. No source gives it.
- **The ROW needs investigation.** The code raises it after a search, but it has no scenarios (Koester p. 313: for example
  10 % "the person is not here at all").
- **No sweep line.** A zone is an area search by one small team. CNSAS's "battuta" (10–12 people, 5–7 ha in 3–5 h, it must
  find the person) is not modelled.
- **The CNSAS guidelines (2010) that the planner does not follow:**
  - Containment has the highest priority for hikers (p. 33). All teams of a plan search.
  - The first cycle covers all primary zones (p. 16). `pos` counts only the total find. `scripts/final.py` measures the share that a plan sees (`primary`).
  - A team gets one zone, and it reports before the next one (pp. 17–18). A plan gives each team a list of tasks.
  - Small, fast teams with dog units come first for hikers, and a team that walks through a zone disturbs the scent for a later dog (p. 17). There are no dogs.
- **No approach walk.** The teams start on the trail nearest to the IPP at time 0. The walk from the road is not in the budget (set `starts` and `base` to correct it).
- **The exposure has two classes only.** A trail of any grade counts as zero, also a hard one, and a meadow counts as a steep wood.
- **The limits of the hours per team have no field source.** `most / k` is an analogy ([Planners](Planners.md#hours-off-the-trails-per-team)). Ask the CNSAS how it divides
  this work. A limit for one named team is not possible yet.
- **Terrain tables.** Outside temperate mountains only the distances change; the find shares and the status stay
  temperate. Koester has no table for some categories there: the code stops with an error.
- **US data.** Koester's statistics come from the US (ISRID). The Alps can differ. What Italy publishes, and the clue
  rates of 434 cases: [Italian SAR cases](Italian-SAR-cases.md).
- **The map** does not load the routes and does not do the shift-change workflow yet.
