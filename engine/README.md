# engine

The shared map engine of terrario. It has two parts:

- **The browser part** (`js/`, `css/`): a MapLibre GL JS map with a basemap and overlay catalog, a layer switcher,
  3D terrain, sun shadows and walking overlays.
- **The Python part** (`py/mapengine/`): DEM tiles, OSM data, the walking model, Koester's find-location categories
  and the engine server.

Every app in `apps/` uses the engine through a symlink (`apps/<app>/engine -> ../../engine`).

## Layout

| Path | Contents |
|---|---|
| `index.html` | The terrario engine page: only the engine's map (`js/page.js`). The engine server serves it at <http://localhost:8080>. |
| `js/map.js` | `initMap(container, opts)`: the map, the layer stack, the switcher, the terrain. `ENGINE_SERVER`. |
| `js/page.js` | `mapPage({name, storagePrefix, ...})`: a full-page map with a printed-map margin. `index.html` uses it. |
| `js/catalog.js` | Every basemap and overlay: name, icon, description, tiles, attribution. |
| `js/dem.js` | Composite DEM: 3D terrain, elevation, slope, contours (`dem://`, `slope://`, ...). |
| `js/sun.js` | Sun shadows for one instant, on the GPU (WebGL2). |
| `js/walk.js` | The settings of the walking overlays (heading, slope limit, pin), and the walking time bands. The server calculates all of them. |
| `js/climbing.js` | The "Climbing routes" overlay (engine server, static set or Overpass). |
| `js/lines3d.js` | Straight 3D lines in the air (not draped on the terrain). |
| `js/downloads.js` | The list of downloads in progress (bar, %, size, speed, time left, stalls), for Settings and the apps' panels. |
| `js/i18n.js`, `js/icons.js` | UI strings (it, en) and the Material Symbols codepoints. |
| `js/vendor/` | MapLibre GL JS (local copy). |
| `css/` | `base.css`, `engine.css` and the local fonts (`css/fonts/`). |
| `res/` | Images, and the flags of the catalog regions (only the regions in use). |
| `py/mapengine/` | The Python package (below). |
| `tests/` | JS tests: `node engine/tests/<name>.test.mjs`. |

## The Python package `mapengine`

Install it in edit mode: `pip install -e engine/py`. It needs Python 3.11 or later, `numpy`, `scipy`, `rasterio`,
`shapely` and `pillow`. The local OSM path also needs the `osmium` command (osmium-tool).

| Module | Contents |
|---|---|
| `serve.py` | The engine server (below). Stdlib only, plus the modules here. |
| `dem.py` | DTM and DSM sources (Trentino LiDAR, Mapterhorn, Copernicus GLO-30), terrain-RGB tiles, point samples. |
| `osm.py` | OSM elements for an area: a local Geofabrik extract, else Overpass. CLI: `python -m mapengine.osm download <region>`. |
| `ways.py` | OSM ways and land cover as rasters: trail grade, cover class, ESA WorldCover, cliffs. |
| `walk.py` | The walking model: the time to walk between neighbour cells (Tobler × ground factor × profile). A profile can have a pace, the largest share of Tobler's speed on and off the trails: the search teams of sar-foot use it. |
| `sar.py` | `ground()`: the walk layers (DEM, OSM, cover, trails, levels, cliffs) on any grid, shared with sar-foot. Koester's find-location categories, the "Easiest step" fans and texture, and the walking time from a pin. |
| `climbing.py` | OSM climbing elements for a bounding box. |
| `cache.py` | The shared cache: disk use, downloads in progress, trim to the budget. |
| `data/walk_tables.json` | The walking-model factors (start values from the literature, not calibrated). |

## The engine server

```bash
cd engine
python -m mapengine.serve [folder] [--port 8080]
```

It serves `folder` (default: the current folder) as static files, and these routes, with open CORS:

| Route | Returns |
|---|---|
| `/dem/{z}/{x}/{y}.webp[?surface=dsm]` | Terrain-RGB tiles of the Trentino LiDAR DTM or DSM, z ≥ 14. 404 where there is no LiDAR: the page then uses Mapterhorn. |
| `/sarenv/{z}/{x}/{y}.png` | Koester's find-location categories, one colour each, z ≥ 13. Convergent ground (Jacobs' convergence index in the top 5 % of its 2 km circle, from the DEM read 2 km past the tile) is drainage too. |
| `/easiest/{z}/{x}/{y}.geojson[?victim=hiker]` | The likely directions per block: fans where p, the speed × the share of cells with the step over its mean around the circle, is at least 1.1. A fan is longer where p is higher. `v` is the speed (km/h), z ≥ 14 (the page shows them from z15). `victim` selects the walk profile (`walk.VICTIMS`). |
| `/grain/{z}/{x}/{y}.webp[?victim=hiker]` | The same model as a texture (a line integral convolution along `walk.step_axis`): streaks along the easy axis, coloured by speed, z 12–13 (the page shows it to z15). |
| `/walkspeed/{z}/{x}/{y}.webp[?d=up&limit=40&victim=hiker&lidar=1]` | The walking speed heading `d` (`up`, `down`, `N` … `NW`), red where blocked, z 12–13. `limit`: the slope limit in degrees. `lidar=1`: also z 14–15, on the Trentino LiDAR DTM (see below). |
| `/impassable/{z}/{x}/{y}.png[?limit=40&victim=hiker&lidar=1]` | The cells a walker cannot cross (`walk.impassable`): cliffs, water and, off the trails, ground steeper than `limit`, z 12–13. `lidar=1`: as `/walkspeed`. |
| `/walktime?lon=&lat=[&to=1&limit=40&victim=hiker]` | The walking time from the pin (`to=1`: to the pin), up to 2 h, on the z12 grid (about 27 m). `limit`: the slope limit in degrees. Binary: Int32 `[W, px0, py0, 0]`, then W × W Uint16 seconds, 65535 = farther. The first pin in an area takes about 20 s, a pin near it about 1 s. |
| `/osm/climbing?south=&west=&north=&east=` | OSM climbing elements, as Overpass JSON. |
| `/cache/usage` | The cache's disk use and the downloads in progress of every process, for Settings → "Cached data" and the apps' download lists (`js/downloads.js`). |

The server compresses its JSON and `/walktime` answers with gzip when the client accepts it.

With `lidar=1`, a Walking speed or Impassable tile at z14–15 uses the Trentino LiDAR DTM (0.5 m, about 1.6 m a
pixel at z15) where its sheets are on disk, and Mapterhorn in the gaps. The tile starts the download of its missing
sheets, as a DEM tile does, and has `max-age=10` until all are on disk: the page then asks for it again. The page
sends `lidar=1` only when Settings has "TN LiDAR (server)" ticked.

From z16, a DEM tile whose LiDAR sheets are not on disk starts their download. The tile comes back with
`X-Pending`, and the page asks again every 10 s. The server's DSM is the raw one: the wire despike is in spotlines.

## Data and cache

- **Cache.** Every app and tool shares one cache: `~/.cache/mapengine`. Set `MAPENGINE_CACHE_DIR` to move it. The
  engine server trims it to 8 GB every minute. Settings → "Cached data" in the pages shows its size. ESA WorldCover
  goes into `worldcover/` in chunks of 0.1° (about 70 KiB each). Thus the first tile in an area takes some seconds
  more, and the next tiles take about 1 s.
- **Elevation.** The Trentino LiDAR DTM and DSM (PAT, 0.5 m) at zoom 14 and more. Mapterhorn and Copernicus GLO-30
  elsewhere.
- **OSM.** A local Geofabrik extract if the region is downloaded (`python -m mapengine.osm download <region>`).
  Else Overpass, cached for 30 days.
- **Land cover.** OSM `landuse`/`natural`, then ESA WorldCover (10 m) for the gaps.

## Use the engine in an app

```html
<link rel="stylesheet" href="engine/js/vendor/maplibre-gl.css">
<link rel="stylesheet" href="engine/css/base.css">
<link rel="stylesheet" href="engine/css/engine.css">
<script type="module">
import { mapPage } from "./engine/js/page.js";
mapPage({ name: "myapp", storagePrefix: "myapp." });
</script>
```

For more control, call `initMap(container, {lang, center, zoom, defaultBasemap, defaultOverlays, storagePrefix,
server: ENGINE_SERVER, ...})` from `js/map.js`. Then add the app's layers and call `setMapLayerFloor(<its bottom
layer id>)`, so that the basemaps and overlays stay below them.

The SAREnv, Easiest step and walking overlays (Walking speed, Impassable, Walking time) show only when the page has a
`server`.

## Add a basemap or an overlay

Add one entry to `BASEMAPS` or `OVERLAYS` in `js/catalog.js`: `icon` (a name from `js/icons.js`), `description`
(`{it, en}`) and `factory` (`(id) => {sources, layers}`). To disable an entry, delete it.

## Tests

```bash
pytest engine/py/tests                        # from the repo root, offline
for f in engine/tests/*.test.mjs; do node "$f"; done
```

## Rules

- Fonts and icons are local files in `css/fonts/`. Do not load them from a web service.
- The icons are Material Symbols Outlined. To add an icon, add its codepoint to `ICO_CODEPOINT` in `js/icons.js`
  (the full table is `css/fonts/material-symbols-outlined.codepoints`).
