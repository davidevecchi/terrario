# terrario

terrario is a monorepo for outdoor maps. It holds a shared map engine, two web apps that use it, and the
search-and-rescue (SAR) research of the **resq** project.

The main contribution of resq is **sar-foot**: it plans the routes of foot teams that search for a lost person in the mountains.

![The search tasks, and two plans for four teams, in Val Gardena](wiki/img/plan.png)

| You are here for… | Go to |
|---|---|
| the search-and-rescue project | the [wiki](wiki/Home.md), then [Getting started](wiki/Getting-started.md) |
| the map engine | [Run the terrario engine](#run-the-terrario-engine), [engine/README.md](engine/README.md) |
| the web apps | [apps/README.md](apps/README.md) |
| the code: what depends on what | [docs/MAP.md](docs/MAP.md) |

## Repository structure

```
terrario/
├── engine/            shared map engine (MapLibre GL JS)
│   ├── js/            map, layer catalog, DEM, sun shadows, walking overlays
│   ├── css/           styles and local fonts (Material Symbols, Space Grotesk)
│   ├── py/mapengine/  Python package: DEM, OSM, walking model, SAR categories, engine server
│   ├── tests/         JS tests (node)
│   └── index.html     the terrario engine page: the engine's map only
├── apps/
│   ├── spotlines/     slackline and highline spots (FastAPI backend + frontend)
│   └── sterrario/     GPX trip viewer (static site)
├── sar-foot/          planners for foot search teams (Python package sarfoot)
├── SAREnv/            submodule: our fork of SAREnv (branch terrario), datasets and Koester's tables
├── wiki/              the sar-foot wiki
├── requirements.txt   the Python stack of resq in one install
└── CLAUDE.md          notes for Claude Code (and for people)
```

How the parts connect:

```mermaid
flowchart LR
    SAREnv["SAREnv<br/>(datasets, Koester tables)"] --> sarfoot["sar-foot<br/>(prior, planners)"]
    mapengine["engine/py/mapengine<br/>(DEM, OSM, walk model, SAR categories)"] --> sarfoot
    mapengine --> server["engine server :8080"]
    server --> page["engine/index.html :8080"]
    server --> spotlines["apps/spotlines :8081"]
    server --> sterrario["apps/sterrario :8082"]
    enginejs["engine/js, engine/css"] --> page
    enginejs --> spotlines
    enginejs --> sterrario
```

Each app has a symlink `engine -> ../../engine`. Thus an app loads the engine's JS and CSS as its own static files.

## Requirements

| Tool | Version | For |
|---|---|---|
| Python | 3.11 to 3.14 (we use 3.14). Not 3.15 yet: scikit-image (for sarenv) has no wheel for it, and pip then needs a C++ compiler. | the engine server, mapengine, sarenv, sarfoot |
| A modern browser | WebGL2 | the apps (MapLibre, sun shadows) |
| `osmium-tool` | 1.15 or later | local Geofabrik extracts (mapengine, SAREnv). Without it, the code uses Overpass. |
| `git-lfs` | any | the SAREnv datasets (`SAREnv/sarenv_dataset/*/features.geojson`); install it before the clone |
| `ffmpeg` | any | `python -m sarfoot.video` only |
| Node.js | 20 or later | the engine JS tests only |
| `tectonic` or `latexmk` | any | the PDF of the course report only (or use Overleaf) |

On Fedora: `sudo dnf install osmium-tool git-lfs ffmpeg nodejs`. On Debian/Ubuntu: `sudo apt install osmium-tool
git-lfs ffmpeg nodejs`.

Disk: the SAREnv datasets that sar-foot uses take about 250 MB (all 60: 2.7 GB). The shared cache (`~/.cache/mapengine`) keeps at most 8 GB.

## Setup

```bash
git lfs install                          # once, before the clone: the SAREnv datasets are LFS files (~250 MB)
git clone --recurse-submodules https://github.com/davidevecchi/terrario.git
cd terrario
python3.14 -m venv venv                  # any Python 3.11–3.14; check with: python3 --version
source venv/bin/activate
pip install -r requirements.txt          # mapengine, sarenv, sarfoot, pytest (all editable)
```

The clone gets only the SAREnv datasets that sar-foot uses. For another dataset, a clone made before git-lfs was
installed, or an empty `SAREnv/`, refer to [SAREnv/README.md](SAREnv/README.md#download-and-install).

The apps need only `mapengine` (`pip install -e engine/py`). Spotlines has its own requirements: refer to
[apps/spotlines/README.md](apps/spotlines/README.md).

## Run the terrario engine

The engine server also serves the engine's own page (`engine/index.html`). Thus one command is enough:

```bash
cd engine
python -m mapengine.serve --port 8080
```

Open <http://localhost:8080>. The page is the engine's map with all its basemaps and overlays, the 3D terrain (DSM,
DTM) and the overlays that need the server. For SAR, the useful overlays are:

| Overlay | Shows |
|---|---|
| SAREnv | Koester's find-location category of each cell (the same logic as the sar-foot prior) |
| Easiest step | The easy directions to walk: a streak texture from z12, fans per block from z15, coloured by speed |
| Walking speed | Walking speed uphill, downhill or to a compass point; red where the way is blocked |
| Impassable | Cliffs, open water and, off the trails, ground too steep to climb straight |
| Walking time | Walking time from a pin (or to it), in 15 min bands, up to 2 h |

The engine server calculates all the walking overlays with the one walk model (`mapengine/walk.py`): slope, cover,
trails, bridges, cliffs and water.

The page finds the engine server at its own host name, port 8080 (`ENGINE_SERVER` in `engine/js/map.js`). From
another device on the LAN, open `http://<your-ip>:8080`. The IDE run configuration `engine` does the same step.

## Ports

| Service | Port | Command (working directory) |
|---|---|---|
| engine server and page | 8080 | `python -m mapengine.serve --port 8080` (`engine/`) |
| spotlines | 8081 | `uvicorn backend.main:app --reload --host 0.0.0.0 --port 8081` (`apps/spotlines/`) |
| sterrario | 8082 | `python -m http.server 8082` (`apps/sterrario/`) |

All apps need the engine server.

## Run sar-foot

```bash
cd sar-foot
python -m sarfoot.run                                            # synthetic scenario, no data needed
python -m sarfoot.run --dataset ../SAREnv/sarenv_dataset/21      # Val Gardena (Alto Adige)
python -m sarfoot.poa --point 11.150,46.065                      # Koester prior around Povo, no dataset
```

Refer to [sar-foot/README.md](sar-foot/README.md) and the [wiki](wiki/Home.md).

## Tests

```bash
pytest engine/py/tests                       # mapengine (offline)
python -m tests.test_sarfoot                 # sarfoot (from sar-foot/), or: cd sar-foot && pytest
for f in engine/tests/*.test.mjs; do node "$f"; done   # engine JS
cd apps/spotlines && pytest                  # spotlines
```

## Data and cache

All apps and tools share one cache, `~/.cache/mapengine` (at most 8 GB). The data sources (LiDAR, Mapterhorn, OSM,
WorldCover) are in [engine/README.md](engine/README.md#data-and-cache). The SAREnv datasets are in
[SAREnv/README.md](SAREnv/README.md#datasets-that-we-use).

## The SAREnv submodule

`SAREnv/` is a git submodule: [davidevecchi/SAREnv](https://github.com/davidevecchi/SAREnv), branch `terrario`. In a
clone without `--recurse-submodules`, run `git submodule update --init`.

To change SAREnv:

1. Commit and push in `SAREnv/` (branch `terrario`).
2. In the root, commit the new submodule commit: `git add SAREnv && git commit`.

To take upstream changes: `cd SAREnv && git fetch upstream && git merge upstream/main` (`upstream` is
namurproject/SAREnv; add it with `git remote add upstream https://github.com/namurproject/SAREnv.git`).

## Contributing

- Do not commit caches, virtual environments or outputs. `.gitignore` lists them.
- Keep the docs in step with the code. Each topic has one page; the other pages link to it.
- Write the docs in short, simple sentences (ASD-STE100 Simplified Technical English, about 70 % strict).
- The code rules for Claude Code and for people are in [CLAUDE.md](CLAUDE.md).
