# Limits and next steps

- **A static person.** The prior does not move. The predator–prey model in the strict sense (a mobile person) needs a
  prior that diffuses with time. The SAREnv paper names it as future work. Then the gain of a sighting depends on its
  time: `prob[t_index, cell]` in `Problem.sightings`. The agent model (a map at hour h) is the first step.
  Koester finds no clear link between the time missing and the distance (pp. 50–51).
- **No direction of travel.** Koester's dispersion angle (p. 80; hiker median 23°) narrows the prior around the
  line to an intended destination. It needs that destination, thus the prior does not use it.
- **One sweep width.** The sweep and the POD do not change with the vegetation. A sweep per cell from SAREnv's woodland
  and scrub features is the next step.
- **Hubs are points.** A team passes a hub; it does not sweep a segment. Dense hubs (150 m) make the routes zigzag
  through rich areas, which is close. A real segment search pattern is a next step.
- **No return.** Teams do not need to come back to a base in the budget.
- **Memory.** The hub trees need up to ~2.8 GB on a 10 m grid (refer to [Search problem](Search-problem.md#memory)).
- **Wetlands** are passable (factor 0.3), and their category is Koester's "water".
- **Not calibrated.** The walk factors are start values from the literature. The agent parameters were tuned at one
  point (Povo).
- **Free parameters of the prior.** `EPS` and `HUB_POD` (`prior.py`) have no source and no sensitivity study. The
  feature PDENs of climbers and persons with dementia come from their Koester shares over the hikers' US area, and
  their relief factor is the hikers' (Jacobs has no others). Jacobs' PDENs are for a 40 m band; ours is 15 m, so the
  feature factors are probably low (his 20 m values: trails 8, roads 4.5).
- **Blanks in small tables.** A category that Koester leaves blank gets PDEN 0. With few cases this is weak: the
  climber (11 finds, none on a road) gets 0 on roads, thus only the `--eps` share, although climbers walk the access
  roads. No source gives a better value.
- **`--cross` is biased.** It scores a prior after the hub search against a baseline with no hub search. Run it with
  `--hub-pod 0` for a fair comparison.
- **US data.** Koester's statistics come from the US (ISRID). The Alps can differ.
- **The map** does not load the routes and does not do the shift-change workflow yet.
