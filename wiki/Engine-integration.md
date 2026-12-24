# Engine integration

sar-foot shares code with the terrario map engine (`engine/py/mapengine`). Thus the map shows the same model that the
planners use.

| Shared part | Module | sar-foot uses it for | The map uses it for |
|---|---|---|---|
| Walking model | `mapengine/walk.py` | `Terrain.graph`: the walking-time graph | every walking overlay (Easiest step, Walking speed, Impassable, Walking time), and `easiest.pdf` |
| Walk layers | `mapengine/sar.py` `ground()` | `terrain._build`: elevation, cover, trails, levels, cliffs (then flipped to row 0 south) | the same layers for every server overlay |
| OSM ways and cover | `mapengine/ways.py`, `osm.py` | the `trail`, `cover` and `levels` layers | the same layers on the server |
| Koester's categories | `mapengine/sar.py` | the category per cell of the prior (`sarfoot.prior`) | the "SAREnv" overlay (`/sarenv/{z}/{x}/{y}.png`) |
| Elevation | `mapengine/dem.py` | `elev` (`base_mosaic`, Mapterhorn) | 3D terrain, slope, walking overlays |
| Walk tables | `mapengine/data/walk_tables.json` | the speed factors | the same factors |

All the walking overlays use this model on the server (Walking speed and Impassable on the Trentino LiDAR DTM at
z14–15 when it is ticked in Settings): Walking speed (`/walkspeed`, `walk.speed_at`), Impassable
(`/impassable`, `walk.impassable`), Walking time (`/walktime`, `sar.walk_time`) and Easiest step. The page has no
copy of the model: `engine/js/walk.js` holds only the settings and draws the time bands.

## Rules

- A change to `walk.py`, `ways.py` or `sar.py` changes both the planners and the map. Run both test suites:
  `pytest engine/py/tests` and `python -m tests.test_sarfoot`.
- When the colours or the categories of the SAREnv overlay change, bump `?v=` in `engine/js/catalog.js`: browsers keep
  a tile for a day.
- `sar.CATEGORIES` follows SAREnv's `FEATURE_PROBABILITIES` order: sar-foot indexes its find tables with it.

## Routes on the map

`python -m sarfoot.run` writes `out/routes.geojson`: one WGS84 line per team, with `algo`, `team` and `minutes`. The
engine page does not load it yet.
