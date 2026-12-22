# Trentino-Alto Adige

Notes for the target area.

- **Terrain class**: use SAREnv's "mountainous temperate" (Koester's temperate mountain distances).
- **Elevation**: Mapterhorn everywhere (both provinces) at z13–14. The PAT LiDAR (0.5 m) and the Bolzano LiDAR are not
  used: the model needs 10–30 m only. (The engine page uses the PAT LiDAR for its 3D view.)
- **Datasets**: SAREnv's dataset 21 (Val Gardena) is in Alto Adige. For Trentino we made `povo` and `chegul`
  ([SAREnv/README.md](../SAREnv/README.md#datasets-that-we-use)). For another point, use `--point lon,lat`, or make a
  dataset with `scripts/make_dataset.py` and a local Geofabrik extract
  ([how](../SAREnv/README.md#local-osm-extract)): Overpass refuses SAREnv's parallel queries in practice.
- **Lost-person types**: `--victim` (hiker, gatherer, hunter, climber, dementia, despondent, children, youth; refer to
  [Lost-person prior](Lost-person-prior.md)). Koester's and Jacobs' data are from the US. Jacobs' PDENs take out the share of each feature on the US terrain.
- **Season**: in winter, set `max_slope=0.58` (30°) to keep teams out of avalanche terrain, and lower the hours for the
  daylight.
- **Teams**: in Trentino, the Soccorso Alpino e Speleologico Trentino (CNSAS); in Alto Adige, CNSAS and the
  Bergrettungsdienst (BRD). Set `teams` from their real teams. The sight range and the POD come from the cover; dense
  dwarf pine (mugo) and the Vaia windthrow are denser than any measured site, so give them a lower R and POD with
  `sight=` (refer to [Search problem](Search-problem.md#sight-range-and-pod)).

- **Who coordinates**: not in this wiki. We found no official text of the provincial plan for missing persons. The notes in
  [sar-foot/docs](../sar-foot/docs/README.md#67-trentino-command-chain-ai-text-unverified) are unverified AI text: ask the
  provincial authorities before you use them.

## Test points

| Name | lon, lat | Use |
|---|---|---|
| Povo (University of Trento) | 11.150, 46.065 | The default test point. The agent parameters were tuned here. |
| Chegul peak (`chegul`) | 11.1861, 46.0501 | The default dataset of `sarfoot.poa` |
| Val Gardena (SAREnv 21) | 11.63, 46.53 | The Alto Adige benchmark |
