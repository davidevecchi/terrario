# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Spotlines** is a geospatial web application that identifies clear line-of-sight corridors between anchor points (trees, poles, etc.) for mounting purposes. It combines OpenStreetMap data, terrain analysis (DEM), and landuse classification to find viable placement locations.

**Tech Stack:**
- **Backend:** FastAPI + Uvicorn (async Python)
- **Frontend:** Vanilla JS + MapLibre GL (via the shared map engine: `frontend/engine` symlinks `../../engine`, served as static files like sterrario)
- **Geospatial:** Shapely (geometry), Pillow (landuse raster), Overpass API (OSM data)
- **Map engine:** OSM extracts and DEM come from the monorepo's shared `mapengine` package (`../../engine/py`), cache in `MAPENGINE_CACHE_DIR` (default `~/.cache/mapengine`)
- **Elevation:** PAT LiDAR 0.5 m / 1 m (cached) → Mapterhorn tiles → Open-Meteo fallback

## Architecture & Key Data Flows

### 1. Request Flow (`/spots` endpoint)

The main analysis happens in a streaming response pipeline:

```
GET /spots (bbox + filters) 
  ↓
[Fetch OSM + DEM + Landuse in parallel]
  ↓ parse_osm() → anchors, elements
  ↓ build_all_indices() → STRtree spatial index
  ↓ get_distance_candidates() → pairs within range
  ↓ fetch_elevations() → sample terrain
  ↓ check_los() → line-of-sight + lateral buffer verification
  ↓ get_corridor_features() → extract OSM/landuse blocking features
  ↓ Serialize to GeoJSON + stream progress
```

### 2. Core Modules

**`overpass.py`**
- `fetch_osm()`: `mapengine.osm.fetch_bbox` -- local Geofabrik extract when every region the bbox touches is downloaded (picked automatically), else Overpass cached as 0.025° tiles on disk (30 days); merged result for the last 4 bboxes in memory (`lru_cache`: callers must not change it)
- Parses response into anchors (nodes with `anchor: true` flag) and generic elements
- Anchors: OSM nodes whose key/value is in `feature_map._ANCHOR_PAIRS` (trees, masts, flagpoles, street lamps, pylons)

**`osm_local.py`**
- Setup CLI: `python -m backend.osm_local [--refresh] [region-id | lat,lon]` (default `nord-est`) downloads the region, filters it to `feature_map` keys and indexes long spans
- The extraction itself lives in `mapengine.osm` (`osmium extract -s smart` from lazily cut 0.5° cells → OPL → Overpass-shaped JSON; each osmium call peaks ~3.5 GB RAM, serialized)
- `add_long_spans()`: long aerialway/power spans added by geometry (osmium selects ways by nodes, Overpass by geometry), one index per region

**`geometry.py`**
- `build_all_indices()`: Single-pass classification of all OSM elements → `OsmRecord` dataclass
- Classification flags: `is_los_blocker`, `is_water`, geometry type (node/way/relation)
- `check_los()`: Two-zone verification:
  1. LOS rectangle (full line ± 0.5 m endpoints, ± 0.25 m lateral)
  2. Lateral buffer ring (80% of line, 0.25 m → `clearance_m`)
- `get_corridor_features()`: intersects each feature with the corridor polygon and projects the result onto the A→B baseline → segments (t_start/t_end), merged per feature
- Width inference: `infer_width()` uses OSM tags (lanes, highway type, etc.) to estimate physical extent

**`analysis.py`**
- `_candidates_numpy()`: near pairs from an STRtree `dwithin` query, then a vectorised haversine
- `get_distance_candidates()`: all anchor pairs within [min_m, max_m]
- `apply_los_buffer()`: Parallel LOS check (up to 4 threads)
- `compute_corridor_features()`: Parallel feature extraction (thread-safe STRtree in Shapely 2.x)

**`landuse.py`**
- Queries osmlanduse.org WMS; keeps the last 16 images in memory (`lru_cache`, keyed by the bbox to 3 decimals; a failed fetch is not cached)
- `labels()`: nearest palette index per pixel (numpy), -1 where transparent; `fetch_labels()` gives it for a bbox. `/spots` and `/spot/pair` work on this array, not on the image
- `type_at()`: landuse label of the pixel under a point
- `sample_landuse_along_line()`: 51 samples along centerline; merges consecutive runs
- `check_landuse_blocker()`: blocking landuse in any pixel whose centre is in the corridor rectangle (numpy, on the corridor's pixel box)
- **Allowed landuse types:** arable, forest, park, meadow, scrub, water, bare, wetland, coastal_wetland

**`elevation.py`** (+ `mapengine.dem`)
- Samples 10 interpolated points per pair with `mapengine.dem.sample_points`: cached PAT LiDAR (0.5 m sheets, then 1 m cells), else Mapterhorn tiles (Trentino 5 m, TINITALY 10 m, AT 1 m, 30 m global), else Open-Meteo. `dem_lowres` marks a line where any of its samples is not from PAT LiDAR (the detail panel warns)
- `/spots` prefetches the bbox's PAT files first (`mapengine.dem.prefetch_bbox`, capped at 40 sheets / 150 cells per request -- the sheet server gives ~1 min per 8 MB sheet)
- Calculates `slope_deg` and `slope_pct` from elevation difference
- `/dem/{z}/{x}/{y}.webp`: terrain-RGB tiles baked on demand from the cached PAT files (z ≥ 14, 404 elsewhere)

**`catenary.py`**
- Elastic catenary of the webbing under a walker (port of `frontend/js/catenary.js`, same model, vectorised with numpy): `solve_unloaded()` → natural length at the pre-tension, `solve_loaded()` → walker drop and anchor tensions at walker position t
- `rig()`: rig heights per line. The anchor on lower ground goes to `max_rig_m`; the other comes down towards a level line only while the walker keeps `min_clearance_m` above the ground (51-point ground profile; each point is the highest ground sampled every 0.5 m within half a spacing, so narrow rocks count). Returns clearance (static walker) and peak anchor load (walker bouncing); `/spots` drops lines that fail either limit (`max_load_kn`)
- Line params (`LineParams` in `main.py`, SI): `ea_n`, `w_npm` (main + backup weight: the backup hangs on the main), `pretension_n`, `walker_n`, `dyn_factor` (walker's force × this for the peak anchor load, default 2), `max_rig_m`, `min_clearance_m`, `max_load_kn`; the frontend sends them from the Line section (`catenary-ui.js` → `lineQuery()`)
- Feature properties: `rig_a_m`, `rig_b_m`, `clearance_m`, `anchor_load_n`, `rig_ok`

**`feature_map.py`**
- Loads `feature_map.csv`; the anchor flag comes from `_ANCHOR_PAIRS`
- Provides `DATA` dict (classification flags, color), `KEYS` (OSM keys queried). Each corridor feature carries its `color` (from `DATA` or `osmlanduse.json`) for the UI
- `props(key, value)`: Lookup returns `{los: bool, water: bool, anchor: bool}` flags

### 3. Frontend (`index.html`)

- **Map:** the engine's MapLibre map (`js/map.js`: `initMap`, spotlines' own sources/layers above `setMapLayerFloor`). Basemaps, overlays (slope, elevation, contours, hillshade, land use -- registered by spotlines), 3D terrain and zoom/compass/geolocate come from the engine's layer switcher (bottom right)
- **Lines** (`js/lines.js`): search results + custom lines in one registry; drawn features carry only a `ref` into it (MapLibre returns flat properties)
- **3D lines** (`js/lines-3d.js`): with 3D terrain on, the draped line layers are hidden and the same features are drawn by the engine's custom WebGL layer (`engine/js/lines3d.js`): straight from anchor to anchor, the selected one as its loaded catenary (`catenary-ui.js` → `setSag3d`) with the walker and a drop line to the ground, plus a faint ghost where the terrain hides a line. Hover/click then use `pickLine3d` / `pickSelected3d` instead of `lines-hit`. The "Aerial hazards" overlay's lines go the same way, in navy and without ghosts: each OSM vertex 20 m above the ground, each cable span sagging as a catenary of parameter c = 1500 m (sag ≈ L²/8c, less to stay ≥ 10 m above the ground), pipes straight with a T there in view from zoom 14 (20 m high, 8 m crossarm; the pylon dots on the ground are hidden then), tunnels excluded
- **3D button** (engine, `terrainModes` in `js/map.js`): cycles 2D → 3D DSM (default; tree tops and roofs) → 3D DTM → 2D, independent of the anchors; only the mesh switches (engine `setTerrainServer`, `dem-alt://`), slope/contours/shadows/reach keep the DTM
- **Reach hue** (`js/reach.js`): `reach://` raster tiles around one anchor, tinting where the other end fits the length range and Max slope; shown on A/B marker click, while dragging a marker, and after the first click of Draw line
- **Header logo = line length range + line simulator** (`js/len-logo.js`, range model in `js/length.js`, check: `node tests/length.test.mjs`): title: "Spot" = anchor at 0 m, "Lines" = maximum; the main line between them with the walker (the pin) standing at the minimum (fraction min% / max% of the line; drag it = the minimum). The pin balances: an inverted pendulum with delayed corrections, pushed by the tip's acceleration, the webbing tilt and mouse moves near it. Slider under it: the same from the side (the walker at the minimum as a person standing on the line, a coral dash; posts on grass for park lines, for highlines the ground rises to the anchors as rough cliffs: rounded shoulders (rim, face, bench, face; Chaikin-rounded) reaching the gorge floor (plain rough ground from W on, its depth from the Anchors section's Drop on a log scale: 15 m 11 units, 50 m 23 units below the rim) the Anchors section's "Within" (W) from each anchor (mirrored at the far one), with a vertical mode-colour fade over the left zone; the Filters' Max slope lowers the far anchor and its ground at half the angle, drawn (≤ 9 units); the earth is filled under the ground line in both; irregular grass tufts for park lines; the values at what they measure: the maximum beside its anchor (above it when there is no room), the minimum just over the walker). The line's form is the loaded elastic catenary from `catenary.js` (`_solveLoaded`: the line's and the walker's weight, the Line section's values, cached), drawn with one vertical scale per line, set so the walker at mid-span drops a constant sag (title: the logo's, ×1.4 for highlines; slider: `SIM_SAG`, ×2.8 for highlines): walking to an anchor, the walker's drop shrinks by the real ratios (check: `node tests/len-shape.test.mjs`). The walker's bounce fades to 0 at each anchor. Slider line dashed up to the walker; anchors at one height in both modes (park: lower ground, taller posts). Piecewise scale 0–4000 m, values from 10 m up to the tab's limit (`lengthRange.setMax`: Park line 400 m; the title and the slider span 0 m .. that limit, so Park line uses the full width), snapping to its steps; drag the pin, "Lines", the slider (nearest anchor) or the values, or arrow keys on them. Opens from the `logo.svg` layout on load (the title animates; the slider does not: no fade, no tab morph, no bounce). Highline soil brown (`--soil`). Title words and section titles in the mode colour, lines in the other. Listeners: `lengthRange.on('update' | 'set')` ('set' once per change, for refetches)
- **Park line / Highline** (`setTab` in `js/controls.js`, the tabs): each tab keeps its own length, corridor and backup (defaults on the first visit); `--mode` colour (teal / pink) for the tabs, the length slider and the selected line's map outline; the header's slider shows posts on grass (park) or cliff edges over a gorge (high); Highline tab first and the default (its defaults applied on load). Highline search sends the Anchors section's Drop as `min_height_m` (server highline mode)
- **Left panel:** Filters (slope, water, clearance) + detail inspector + distance legend
- **Event stream:** Server sends `{status, pct, result}` JSON events; client updates map in real-time

## Running & Testing

### Setup
```bash
# Install dependencies
pip install -r requirements.txt

# Local OSM (needs `osmium-tool`; ~630 MB download, ~15 s filter). Rerun with --refresh to update.
python -m backend.osm_local            # or: python -m backend.osm_local 46.07,11.12

# Optional: MapTiler key for the engine's keyed layers (contours, MapTiler styles)
echo "MAPTILER_API_KEY=..." > frontend/.env   # served next to index.html, like sterrario

# Run server
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### Tests
```bash
# Run all tests
pytest tests/test_analysis.py -v

# Run single test
pytest tests/test_analysis.py::test_haversine_same_point -v

# Run with output on failure
pytest tests/test_analysis.py -vv -s
```

### Map Endpoints
- `/dem/{z}/{x}/{y}.webp`: terrain-RGB tiles from the cached PAT LiDAR (z ≥ 14, 404 elsewhere); `?surface=dsm` bakes the PAT DSM sheets first (from z15 it downloads the missing ones, ≤ 9 per tile): the 3D button's DSM mode
- `/rig`: rig heights, clearance and anchor load of one line for new Line inputs (the detail panel re-rigs the open line live; a search re-filters all)
- `/infra`: aerial hazards as GeoJSON for the "Aerial hazards" overlay (`backend/infra.py`: wires, lifts, tall structures, heliports, paragliding sites; bbox ≤ 0.25° per side). Own small OSM key set (`infra.KEYS`, ~5k elements a viewport, ~1 s a pan) + `add_long_spans`; results kept in memory per snapped bbox
- `/climbing`: climbing sites (`sport=climbing`, `climbing=crag|boulder|route...`; gyms excluded), cliffs and bare rock as GeoJSON for the "Climbing & rock" overlay (`backend/climbing.py`; multipolygons assembled, clipped to the bbox; same limit and extra-key pattern as `/infra`, keys `sport`, `climbing`). Both overlays go through `registerViewOverlay` in `js/map.js` (fetch per viewport from zoom 13, refetch on move, hover tooltip)
- `/anchors/heat/{z}/{x}/{y}.png`, `/anchors/view`: highline anchor finder (`backend/anchors.py`, spec in `docs/anchor-finding.md`). Per 500 m UTM tile (EPSG:25832, 1 m grid: PAT LiDAR, Mapterhorn elsewhere) `prepare()` runs the costly ray march once, measured from the ground (`drop0`, `excess0`, park-line blocker rasters) against the top surface `S` chosen in the UI (`surface=dsm` default: PAT DSM first return via `mapengine.dem.pat05_dsm_*`, the ground within 3 m of a tree/forest anchor; `dtm`: bare ground), cached in memory (48) and on disk (`MAPENGINE_CACHE_DIR/anchors/tiles-{fingerprint}/`, gzip pickle, ~3.5 MB; the folder name hashes the `prepare()`-path code, constants and data files, so changes start a new cache by themselves; stale folders deleted after 7 days) per (tile, W, corridor, surface); OSM and the landuse image fetched once per 2 km block (landuse PNG on disk); `evaluate()` applies D (≥ 5 m) and the sling max (≤ 5 m) by arithmetic → 0–1 heat per cell + anchor points where all rules pass, hazards as warnings, score. Heat tiles: missing UTM tiles prepared from zoom 14 (≤ 25 per map tile), cached-only below. View (≤ 6 km, prepares ≤ 36 missing tiles nearest the centre): anchors (UI from zoom 15) + `find_pairs` lines (UI from zoom 16, `lines=true` on the same request) (straight chord ≥ D above `S` on [W, L − W], facing sectors, length/angle range), thinned to one line per anchor. Reach filter: anchors within "From path" m of the nearest `highway=*` and "Height diff" m of its height (UI inputs, default 100 m / ±20 m, distance ≤ 1000 m; measured in `prepare`, applied live in `evaluate` to anchors and heat). A DSM tile whose DSM sheets are not on disk is served as the DTM tile while a background worker downloads them (nearest the view first); `/anchors/view` returns `dsm_pending` and the UI reloads every 15 s until it is 0. The view's line step reads `S` from per-tile surfaces cached in memory (64). Tile marches run in a process pool (`PROCS`, forkserver; 3.8× over one at a time); block features/blockers are kept on disk in the tile folder (`blocks/`). `/anchors/warm`: queues the uncached tiles within 1 km of the view for 2 background workers (frontend calls it after each move from zoom 14). Heat tiles use `evaluate(heat_only=True)` (arithmetic only, no anchor loop); the landuse palette match is memoised per block image. The UI applies D, sling max, reach and the slope range while typing (400 ms pause); W, corridor and surface (a new march) only on `change`. Frontend: Anchors panel ("Show") + `js/anchors.js` (heat raster tiles, points/lines per view), lines in 3D via `js/lines-3d.js`
- `/anchors/data`, `/anchors/prefetch` (POST with a JSON `{"area": [[lon, lat], ...]}` ring, ≤ 100 km²; prefetch: GET progress, DELETE stop): download an area in advance (`backend/prefetch.py`): the OSM region extract if not local, the PAT DTM (and DSM) sheets under the area + W + 5 m, then the prepared tiles for the current W / corridor / surface; one job at a time, in a background thread. Starting a job adds the area to the **chosen areas** (`backend/areas.py`, `MAPENGINE_CACHE_DIR/anchors/areas.json`; `GET`/`DELETE /anchors/areas`)
- **Outside the chosen areas the app stays light:** `anchors.get_tile` returns cached tiles only (no preparation, so no sheet downloads and no DSM worker), the warm-up skips those tiles, `/anchors/view` says `outside`, and `/dem` serves no tile above z17 (`LIGHT_MAX_Z`; Mapterhorn takes over) and downloads no DSM sheets. `/spots` (the park-line search, started by the user) still prefetches its bbox. With no area chosen yet, nothing new is computed
- Frontend: the "Download data…" dialog (`#dataDialog`, `js/anchors.js`), not modal (the map stays live): the area as the View, a Pin + radius (250 m–5 km, click or drag the pin; the view fits the circle on release) or a freehand Draw (drag on the map; map panning off meanwhile, Esc stops); the chosen areas as dashed outlines while Show is on. It opens by itself once per page load when the shown view is not inside the chosen areas (unless turned off, `localStorage`)
- `/profile`: ground heights every 0.5 m (≤ 801 points) along one line; the detail chart fetches it on open (lines carry only 10 samples)
- `/engine/...`, `/.env`: static, from `frontend/` (engine via symlink, `follow_symlink=True`)

## Important Conventions & Patterns

### Coordinate Order
- **Input/OSM API:** lat, lon
- **Shapely geometries:** lon, lat (GIS order)
- **Haversine distance:** lat/lon separate
- Always double-check when mixing sources.

### Feature Classification
1. **Anchors** (kind: "node"): Extracted at parse time; stored as `Anchor` dataclass
2. **Elements** (kind: "way"/"relation"): Classified in `build_all_indices()` → `OsmRecord`
3. **Classification is exclusive:**
   - If `anchor` flag set → skip general classification
   - Else check `los` and `water` flags (can be true independently)
   - Elements whose keys are not in the feature map are ignored (not blockers, not shown)

### Width Inference
Precedence (stop at first match):
1. Direct `width` tag
2. `lanes` + shoulder buffer
3. Highway/railway/power type lookup table
4. Default 0.2 m

### Asyncio Pattern in FastAPI
- Heavy I/O (OSM fetch, DEM read) runs in `loop.run_in_executor()`
- Parallel futures for simultaneous OSM/DEM/raster fetches
- Progress streamed as `text/event-stream` JSON events

### Caching
- **OSM:** local extract (refresh manually) or Overpass tiles on disk, 30 days; merged result for the last 4 bboxes in memory (disk caches under `MAPENGINE_CACHE_DIR/osm/`)
- **Landuse raster:** last 16 bboxes in memory
- **DEM:** PAT files and Mapterhorn tiles indefinitely under `MAPENGINE_CACHE_DIR/dem/`; baked `/dem` tiles 512 in memory
- **Anchors:** prepared 500 m tiles and 2 km landuse blocks indefinitely under `MAPENGINE_CACHE_DIR/anchors/` (versioned folder for tiles)
- All caches are thread-safe (locks or `lru_cache`)

### Geometry Buffers & Tolerances
- Anchor trunk buffer: from `circumference` tag or 0.5 m default
- LOS rect: full line − 0.5 m endpoints, ± 0.25 m lateral
- Lateral buffer: 0.25 m → `clearance_m` (parameter, default 1.0 m)
- Degree-to-meter conversion: `111_111 m/degree` (isotropic for small distances)

### Error Handling
- Fetch timeouts: 90 s for Overpass, 15 s for landuse WMS
- HTTP 400: Bbox exceeds 0.1° per side (same limit in the UI)
- HTTP 502: Data service unavailable (Overpass, WMS)
- Streaming: Errors sent as `{error: str}` in event stream

## Feature Map & OSM Keys

`feature_map.csv` comes from the OSM Features Checklist (`tests/osm-features-checklist.html`). It defines:
- Which OSM tag keys are queried (for Overpass efficiency)
- Per-tag classification (los/water/anchor flags)
- Display colors

To regenerate or inspect, see `tests/build_osm_checklist.py`.

## Terrain & Landuse Filter Logic

**Anchor filtering** (`filter_anchors_by_terrain`):
- Drops anchors on blocking landuse (urban, industrial, quarry, permanent_crops)
- Stores `terrain` label on anchor for display

**Corridor filtering** (`filter_landuse_blockers`):
- Post-feature-extraction: drops pairs if any corridor feature is both blocker=True AND has segments
- Allows crossing unblocking landuse types

**Overlap:**
- OSM features (geometry-based blocking) checked first
- Landuse (raster-based) checked second
- Both must pass for a pair to survive

## Local Development Notes

- **Caches:** everything under `MAPENGINE_CACHE_DIR` (default `~/.cache/mapengine`); elevation falls back to Mapterhorn tiles, then Open-Meteo
- **Overpass timeout:** High-density queries (urban areas) may timeout; monitor logs
- **Frontend dev:** Open `http://localhost:8000` after starting server; no build step, reload the page
- **Coordinate precision:** GeoJSON uses 5–6 decimal places; rounding applied in serialization

