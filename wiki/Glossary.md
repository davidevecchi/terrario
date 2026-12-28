# Glossary

The words that you meet in the code and in this wiki, in plain English.

## Search and rescue

| Word | Meaning |
|---|---|
| **SAR** | Search and rescue |
| **IPP** | Initial planning point: where the person was last known to be. The centre of our maps |
| **Prior**, **POA** | Probability of area: the chance that the person is in a cell, before the search. All the cells of the circle sum to 1 |
| **POD** | Probability of detection: the chance that a team sees the person, *if* the person is there |
| **POS** | Probability of success: POA × POD, summed over the ground that the teams see. The score of a plan (`pos`) |
| **Find** | On most wiki pages: the POS of a plan |
| **ROW** | Rest of the world: the chance that the person is outside our circle |
| **Koester's distances** | The circles that hold 25, 50, 75 and 95 % of the finds for a type of person. `--size medium` is the 50 % circle |
| **ISRID** | The international database of search incidents behind Koester's statistics |
| **PDEN** | Probability density (Jacobs 2015): how much more likely a find is near a feature, such as a trail, than on average ground |
| **AMDR** | Average maximum detection range: how far away a searcher can see a person. We call it R |
| **Hasty search** | A fast walk along the trails, to look at the likely places first |
| **Containment** | People who watch the roads and trails by which the person can leave the area |
| **CNSAS**, **VVF** | The Italian mountain rescue, and the Italian fire service |
| **TAS** | The mapping and planning cell of the VVF. It numbers the tasks Z1, L4, P3… |

## Our model

| Word | Meaning |
|---|---|
| **Z, L, P** | The three kinds of task: a zone to sweep, a line to walk (trail, stream, power line), a point to check (hut, cave…) |
| **Hub** | A node of the older benchmark: a peak of the prior. The planners now use tasks |
| **Plan** | One list of tasks per team, in order |
| **Upper bound** | A score that no plan can beat. It ignores the walks between the places, so 100 % is impossible |
| **`disc`** | The POS with a time discount: an early find counts more. By default there is no discount, and `disc` = `pos` |
| **Exposure** | The hours that the teams spend off the trails. Our simple measure of risk |
| **Tobler** | A formula for the walking speed on a slope |
| **Pace** | The largest share of Tobler's speed that a walker takes: a search team has 0.68 on a trail and 0.40 off it |
| **Check** | A team stays 5 minutes at a place (a hut, a cave…) and looks inside |

## Algorithms

| Word | Meaning |
|---|---|
| **TOP** | Team orienteering problem: several teams collect as much value as possible in a limited time. Our problem is one |
| **Greedy** | Always take the task with the most value per hour. The baseline |
| **Fill** | Greedy uses the time that is left in a plan. A part of CC and the GA |
| **HC**, `climb` | Hill climbing: change one thing, keep it if the plan is better |
| **GA** | Genetic algorithm: cross and mutate whole plans. "Memetic": with a local search |
| **CC** | Cooperative coevolution: one population per team, and the teams evolve together. **Our choice** |
| **ACO** | Ant colony optimization: ants build plans and mark the good steps |
| **HGS** | Hybrid genetic search, from vehicle routing. Only in the [Results archive](Results-archive.md) |
| **NSGA-II** | A GA for two objectives. It gives a set of trade-offs, not one plan |
| **Evaluation** | One simulation of a plan. We compare all planners with the same number of evaluations |
