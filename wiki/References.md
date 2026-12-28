# References

`sar-foot/papers/` holds the PDFs of Grøntved et al. (2025), Hashimoto et al. (2022 and 2026, open access) and Jacobs (2015).
[papers/README.md](../sar-foot/papers/README.md) summarises each document and says what sar-foot uses from it.
`papers.md` has our reading notes on more papers. Koester's book (2008) and his 2023 slides are copyrighted, so they
are not in git: put your own copies in `sar-foot/papers/` (git ignores `*Koester*.pdf`).

- Grøntved, K. A. R. et al. (2025). SAREnv: An open-source dataset and benchmark tool for informed wilderness search
  and rescue using UAVs. *Drones* 9(9), 628. doi:10.3390/drones9090628
- Hashimoto, A., Heintzman, L., Koester, R., Abaid, N. (2022). An agent-based model reveals lost person behavior based
  on data from wilderness search and rescue. *Scientific Reports* 12, 5873. doi:10.1038/s41598-022-09502-4
- Jacobs, M. (2015). Terrain based probability models for SAR. Mountain Rescue Association.
  https://mra.org/wp-content/uploads/2016/05/TerrainProbabilityModelsReport.pdf
- Koester, R. J. (2008). *Lost Person Behavior*. dbS Productions.
- Del Moral, P., Doucet, A., Jasra, A. (2006). Sequential Monte Carlo samplers. *Journal of the Royal Statistical
  Society B* 68(3), 411–436. doi:10.1111/j.1467-9868.2006.00553.x
- Hashimoto, A., Aung, E., Koester, R., Abaid, N. (2026). Speed, slope, and synchrony: Empirical insights into SAR searcher behavior. *PLOS ONE*.
  doi:10.1371/journal.pone.0339541. (GPS speeds of hasty and sweep teams: Table 1.)
- Tobler, W. (1993). Three presentations on geographical analysis and modeling. NCGIA Technical Report 93-1.
- Stone, L. D. (1975). *Theory of Optimal Search*. Academic Press.
- Berger, J. O. (1985). *Statistical Decision Theory and Bayesian Analysis*, 2nd ed. Springer (ε-contamination
  priors, ch. 4.7).
- Chao, I-M., Golden, B. L., Wasil, E. A. (1996). The team orienteering problem. *EJOR* 88(3).
- Stützle, T., Hoos, H. H. (2000). MAX–MIN Ant System. *Future Generation Computer Systems* 16(8).
- Ke, L., Archetti, C., Feng, Z. (2008). Ants can solve the team orienteering problem. *Computers & Industrial
  Engineering* 54(3).
- Kennedy, J., Eberhart, R. (1995). Particle swarm optimization. *Proc. ICNN*.
- Clerc, M., Kennedy, J. (2002). The particle swarm: explosion, stability, and convergence. *IEEE TEC* 6(1).
- Moscato, P. (1989). On evolution, search, optimization, genetic algorithms and martial arts: towards memetic
  algorithms. Caltech Concurrent Computation Program, Report 826.
- Sörensen, K. (2015). Metaheuristics — the metaphor exposed. *International Transactions in Operational Research*
  22(1).
- Camacho-Villalón, C. L., Dorigo, M., Stützle, T. (2023). Exposing the grey wolf, moth-flame, whale, firefly, bat,
  and antlion algorithms: six misleading optimization techniques inspired by bestial metaphors. *International
  Transactions in Operational Research* 30(6). (Why GWO is not in sar-foot.)
- Vidal, T., Crainic, T. G., Gendreau, M., Lahrichi, N., Rei, W. (2012). A hybrid genetic algorithm for multidepot and
  periodic vehicle routing problems. *Operations Research* 60(3), 611–624.
- Potter, M. A., De Jong, K. A. (1994). A cooperative coevolutionary approach to function optimization. *PPSN III*,
  LNCS 866.
- Deb, K., Pratap, A., Agarwal, S., Meyarivan, T. (2002). A fast and elitist multiobjective genetic algorithm:
  NSGA-II. *IEEE TEC* 6(2). (Constrained domination: Definition 1.)
- TU Delft. Safety standards. In *Risk and reliability* (online textbook). The limit line of societal risk: Eq. 15.
  https://interactivetextbooks.tudelft.nl/risk-reliability/risk-evaluation/safety-standards.html
- Hillis, W. D. (1990). Co-evolving parasites improve simulated evolution as an optimization procedure. *Physica D*
  42(1–3), 228–234.
- Mouret, J.-B., Clune, J. (2015). Illuminating search spaces by mapping elites. arXiv:1504.04909.
- Koza, J. R. (1992). *Genetic Programming*. MIT Press.
- Burke, E. K. et al. (2013). Hyper-heuristics: a survey of the state of the art. *Journal of the Operational Research
  Society* 64(12).
- Law 21 March 2001, no. 74, art. 1 (text in force from 14 October 2020): the CNSAS searches for missing persons in the mountains, and it directs the operation when several
  bodies work together. https://www.normattiva.it/eli/id/2001/03/29/001G0129/CONSOLIDATED/20201014
- CNSAS (2010). Linee guida ricerca e soccorso persone disperse. Insert to *Notizie del CNSAS* n. 1 (47), April 2010.
  https://www.cnsas.it/wp-content/uploads/2017/05/linee-guida-n.-47-pdf.pdf (cycles of 2–5 h; a dog unit searches
  5–7 ha in 2–3 h, a sweep line in 3–5 h; zone size and borders: p. 17; cut lines: Annex C)
- Corpo Nazionale dei Vigili del Fuoco (2021). Procedura operativa TAS: ricerca persona. (Zones, paths and points;
  status to search / in progress / searched.)
- Viswanathan, G. M. et al. (1999). Optimizing the success of random searches. *Nature* 401.

### Detection: sight range, sweep width, POD

- Koopman, B. O. (1980). *Search and Screening: General Principles with Historical Applications*. Pergamon.
- Koester, R. J., Cooper, D. C., Frost, J. R., Robe, R. Q. (2004). *Sweep Width Estimation for Ground Search and
  Rescue*. US Coast Guard report, Task Order DTCG32-03-F000012. AMDR and effective sweep width per site and object:
  Tables 11-1 to 11-3 (`SIGHT` in `problem.py`).
- Koester, R. J., Chiacchia, K. B., Twardy, C. R., Cooper, D. C., Frost, J. R., Robe, R. Q. (2014). Use of the visual
  range of detection to estimate effective sweep width for land search and rescue based on 10 detection experiments
  in North America. *Wilderness & Environmental Medicine* 25(2), 132–142. doi:10.1016/j.wem.2013.09.016. W = Cf ×
  AMDR, Cf 1.8 / 1.6 / 1.1 for high / medium / low visibility (as quoted by McClanahan 2021; we could not read the
  paper itself).
- Koester, R. J. (2020). Land search and rescue probability of detection: new sweep width values, correction factors,
  models, and detection model validation. *Journal of Search & Rescue* 4(1). Night factor 0.34, dim flashlights 0.5.
- McClanahan, S. (2021). Object recognition and detection: potential implications from vision science for wilderness
  searching. *Journal of Search & Rescue* 5(1).
- Twardy, C. R., Chiacchia, K., Koester, R. J., Laskey, K. (2012). Sweep width for land search. Poster, MORSS 80.
  The lateral range curves: thin tails, convex.
