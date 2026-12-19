# terrario

Monorepo: the shared map engine (`engine/`: JS, CSS and the `mapengine` Python package) and its apps (`apps/`),
plus the resq SAR research: `sar-foot/` (package `sarfoot`: planners for foot search teams, the main contribution)
and `SAREnv/` (git submodule: davidevecchi/SAREnv, branch `terrario`, a fork of namurproject/SAREnv: datasets and Koester's hiker tables; local changes listed at the top
of its README). Docs: `README.md` (structure, setup, how to run the terrario engine), `engine/README.md`,
`apps/README.md`, `sar-foot/README.md` (short) and `wiki/` (the sar-foot wiki, GitHub-wiki page names).

## Setup and tests

- One venv at the root: `pip install -r requirements.txt` (editable mapengine, sarenv + `SAREnv/requirements.txt`,
  sarfoot). System tools: `osmium` (local OSM), `git-lfs` (SAREnv datasets), `ffmpeg` (`sarfoot.video`), `node` (JS tests).
- Tests: `pytest engine/py/tests`; `python -m tests.test_sarfoot` from `sar-foot/`; `node engine/tests/<name>.test.mjs`;
  `pytest` in `apps/spotlines/`.
- sar-foot imports the walk model and the SAR categories from the engine (`mapengine.walk`, `ways`, `sar`): a change
  there changes both the planners and the map overlays, so run both test suites.
- sar-foot grids have row 0 at the south edge (SAREnv); engine rasters follow rasterio (row 0 north).

## Engine server and ports

`python -m mapengine.serve [folder] [--port 8080]` (`engine/py/mapengine/serve.py`, stdlib only, open CORS) serves the
DEM tiles, the SAREnv and walking overlays, `/cache/usage` and the folder's static files: the full route table is in
`engine/README.md` (keep it there, not here). Invariants:

- Every page (`engine/index.html`, spotlines, sterrario) passes `server: ENGINE_SERVER` (`engine/js/map.js`: the
  page's host, port 8080), so the engine server must run beside them. Without a server: no LiDAR 3D (DSM, DTM), no SAREnv
  and no walking overlays.
- All walking overlays (Easiest step, Walking speed, Impassable, Walking time) use the one walk model
  (`mapengine/walk.py`) on the server; `engine/js/walk.js` has only the settings and draws the time bands.
- The server's DSM is the raw one: the wire despike stays in spotlines, for the analysis and the Surface height overlay.
- Ports (IDE run configurations in `.idea/runConfigurations/`): engine 8080 (from `engine/`, it also serves the
  engine page), spotlines 8081, sterrario 8082. Commands: the Ports table in `README.md`.

## Rules

- Fonts and icons are always local files. Do not load them from Google Fonts, a CDN or any other web service at runtime.
  Download the `.woff2` files into the repo (the engine: `engine/css/fonts/`; an app: its own `fonts/` folder) and declare them with `@font-face`.
- The engine's icons are Material Symbols Outlined (`engine/css/fonts/`); spotlines also has Material Symbols Rounded (`apps/spotlines/frontend/fonts/`).
- Keep the docs in step with the code: a new CLI option, route, overlay or result goes into the one README or wiki
  page that owns the topic, and the others link to it. Results go with the command that reproduces them. Write the
  docs in ASD-STE100 Simplified Technical English, about 70 % strict.
- Do not edit upstream SAREnv code without need; when you do, add the change to the table at the top of `SAREnv/README.md`.
