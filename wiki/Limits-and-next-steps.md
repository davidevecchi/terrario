# Limits and next steps

- **A static person.** The prior does not move. The predator–prey model in the strict sense (a mobile person) needs a
  prior that diffuses with time. The SAREnv paper names it as future work. Then the gain of a sighting depends on its
  time: `prob[t_index, cell]` in `Problem.sightings`. The agent model (a map at hour h) is the first step.
  Koester finds no clear link between the time missing and the distance (pp. 50–51).
- **No direction of travel.** Koester's dispersion angle (p. 80; hiker median 23°) narrows the prior around the
  line to an intended destination. It needs that destination, thus the prior does not use it.
- **Sight range and POD** (`SIGHT`, refer to [Search problem](Search-problem.md#sight-range-and-pod)):
  - The AMDR values come from six US forest sites. Open ground (meadow, rock, scree) has no measurement: its R of
    82 m is a lower bound. Dwarf pine (mugo) and windthrow are denser than any measured site.
  - Only the vegetation at the two ends limits the view: no relief (a gully, a ridge hides a person), and no long
    view along a trail (trails keep the R of their cover). The upgrade is one ray per offset: R = the min of R over
    the cells on the ray, with the open R on trail cells, and the DEM in the same pass (`sightings`). It costs up to
    ~8 cells per sighting in the hot loop.
  - Daylight only. Use `sight=` for the night (Koester 2020: W × 0.34).
  - **Built-up land has no source.** `built` takes the densest measured site (29 m, POD 0.55), because buildings
    block the view. Roads in a town still get the trail POD and hasty speed. A town is searched by other means.
  - A hasty team on a trail walks faster with the same R and POD. No source gives a factor for the speed.
- **The gap to the upper bound.** All planners reach about half of `Problem.bound()`. Neither local search nor
  prize-aware legs nor the sight-disk prize change that on dataset 21 (refer to [Results](Results.md)). Thus a large
  part of the gap is probably in the bound: it ignores the walk out to rich ground and back to the base. A tighter
  bound (an LP relaxation of the hub problem, or the walk out and back charged to each cell) would tell how much.
- **Hubs are points.** A team passes a hub; it does not sweep a segment. Dense hubs (150 m) make the routes zigzag
  through rich areas, which is close. A real segment search pattern is a next step.
- **No partial task.** With a short budget, a task that does not fit is left out, also if a part of it fits
  (refer to [Search problem](Search-problem.md#search-tasks-nodestasks)).
- **Memory.** The hub trees need more than 1 GB on a 10 m grid (refer to [Search problem](Search-problem.md#memory)).
- **Wetlands** are passable (factor 0.3), and their category is Koester's "water".
- **Not calibrated.** The walk factors are start values from the literature. The agent parameters were tuned at one
  point (Povo), and Koester's tables do not tell the mix of strategies (refer to
  [Results](Results.md#scenarios-from-plausible-behaviours---fit)).
- **Free parameters of the prior.** `EPS` and `HUB_POD` (`prior.py`) have no source. How much a plan loses when they and the find model are wrong: refer to
  [Results](Results.md#competitive-coevolution-prototype). The
  feature PDENs outside the foot group (climber, dementia, despondent, children) come from their Koester shares over the hikers' US area, and
  their relief factor is the hikers' (Jacobs has no others). Jacobs' PDENs are for a 40 m band; ours is 15 m, so the
  feature factors are probably low (his 20 m values: trails 8, roads 4.5).
- **Blanks in small tables.** In a table of fewer than 14 finds, a blank feature gets the PDEN of the other ground
  (climber: roads, structures). No source gives a better value.
- **Structures.** Their US area is taken as the roads'. No source gives it.
- **The ROW needs investigation.** The code raises it after a search, but it has no scenarios (Koester p. 313: for example
  10 % "the person is not here at all").
- **`--cross` is biased.** It scores a prior after the hub search against a baseline with no hub search. Run it with
  `--hub-pod 0` for a fair comparison.
- **No sweep line.** A zone is an area search by one small team. CNSAS's "battuta" (10–12 people, 5–7 ha in 3–5 h, it must
  find the person) is not modelled.
- **Terrain tables.** Outside temperate mountains only the distances change; the find shares and the status stay
  temperate. Koester has no table for some categories there: the code stops with an error.
- **US data.** Koester's statistics come from the US (ISRID). The Alps can differ. What Italy publishes, and the clue
  rates of 434 cases: [Italian SAR cases](Italian-SAR-cases.md).
- **The map** does not load the routes and does not do the shift-change workflow yet.
