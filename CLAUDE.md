# terrario

Monorepo: the shared map engine (`engine/`: JS, CSS and the `mapengine` Python package) and its apps (`apps/`),
plus the resq SAR research: `sar-foot/` (package `sarfoot`: planners for foot search teams, the main contribution)
and `SAREnv/` (git submodule: davidevecchi/SAREnv, branch `terrario`, a fork of namurproject/SAREnv: datasets and Koester's hiker tables; local changes listed at the top
of its README). Docs: `README.md` (structure, setup, how to run the terrario engine), `engine/README.md`,
`apps/README.md`, `sar-foot/README.md` (short) and `wiki/` (the sar-foot wiki, GitHub-wiki page names).

[docs/MAP.md](docs/MAP.md) shows which code depends on which, what to test after a change, and the owner document of each
topic. Read it first, and update it when a module or a dependency changes.

## Setup and tests

- One venv at the root: `pip install -r requirements.txt` (editable mapengine, sarenv + `SAREnv/requirements.txt`,
  sarfoot). System tools: `osmium` (local OSM), `git-lfs` (SAREnv datasets), `ffmpeg` (`sarfoot.video`), `gs` (small PDFs), `node` (JS tests).
- Tests: `pytest engine/py/tests`; `python -m tests.test_sarfoot` from `sar-foot/`; `node engine/tests/<name>.test.mjs`;
  `pytest` in `apps/spotlines/`.
- sar-foot imports the walk model and the SAR categories from the engine (`mapengine.walk`, `ways`, `sar`): a change
  there changes both the planners and the map overlays, so run both test suites.
- sar-foot grids have row 0 at the south edge (SAREnv); engine rasters follow rasterio (row 0 north).

## Memory (avoid OOM)

Before you start a heavy run (planners, grids, video, datasets, tests in parallel):

- Check the free memory (`free -h`).
- Estimate the peak memory of one process. Multiply it by the number of workers, and keep the total below the free memory.
- If you do not know the peak, run one small case first and measure it (`/usr/bin/time -v`).
- Do not start several heavy runs at the same time, and this includes runs from subagents and background tasks.
- Run the test suites one at a time, without parallel workers.
- Cap the memory of a risky run: `systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0 <command>`.
- In code, do not load or copy a full dataset or raster in each worker when a window or a shared array is sufficient.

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

- Paper summaries go in `sar-foot/docs/README.md`: a row in the table and one numbered section for each document.
- Fonts and icons are always local files. Do not load them from Google Fonts, a CDN or any other web service at runtime.
  Download the `.woff2` files into the repo (the engine: `engine/css/fonts/`; an app: its own `fonts/` folder) and declare them with `@font-face`.
- The engine's icons are Material Symbols Outlined (`engine/css/fonts/`); spotlines also has Material Symbols Rounded (`apps/spotlines/frontend/fonts/`).
- Keep the docs in step with the code: a new CLI option, route, overlay or result goes into the one README or wiki
  page that owns the topic, and the others link to it. Results go with the command that reproduces them. Write the
  docs in ASD-STE100 Simplified Technical English, about 70 % strict.
- sar-foot figures are optimized PDF by default: always write them with `sarfoot.plots.save(fig, out / "name.pdf", dpi)` (Ghostscript makes them
  small, if installed), not with `savefig`, no PNG copy. They go to `sar-foot/out/` (`--out`; not in git).
  Draw maps with `imshow`, which stays an image in the PDF; thousands of vector marks make the file slow. To look at one: `pdftoppm -png -r 80`.
- The images of the wiki are the exception: PNG in `wiki/img/`, only from `scripts/wiki_images.py`.
- Course report: the text is `sar-foot/report/report.tex` (IEEEtran, formal, for the professor); numbers only as `\N{key}` from `scripts/report.py`. The
  wiki is informal, for the project group. Recommend `cc`. Only daylight and normal weather are in scope.
- Do not edit upstream SAREnv code without need; when you do, add the change to the table at the top of `SAREnv/README.md`.
