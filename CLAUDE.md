# terrario

Monorepo: the shared map engine (`engine/`: JS, CSS and the `mapengine` Python package) and its apps (`apps/`).

## Engine server

`python -m mapengine.serve [folder] [--port 8080]` (`engine/py/mapengine/serve.py`, stdlib only) serves
`/dem/{z}/{x}/{y}.webp[?surface=dsm]` (the Trentino LiDAR DTM / DSM, z ≥ 14), `/cache/usage` and the folder's static
files, with open CORS. A page uses it with `initMap(..., {server: <its URL>})`: the 3D button gets off → DSM → DTM, and
Settings shows the cache size. All three apps pass `server: ENGINE_SERVER` (`engine/js/map.js`: the page's host,
port 8080), so the engine server must run beside them. Its DSM is the raw one: the wire despike stays in spotlines,
for the analysis and the Surface height overlay.

## Ports (IDE run configurations in `.idea/runConfigurations/`)

| Run config | Port | Command (working directory) |
|---|---|---|
| engine | 8080 | `python -m mapengine.serve --port 8080` (`engine/`) |
| spotlines | 8081 | `uvicorn backend.main:app --reload --host 0.0.0.0 --port 8081` (`apps/spotlines/`): needs the engine server |
| sterrario | 8082 | `python -m http.server 8082` (`apps/sterrario/`): needs the engine server |
| resq | 8083 | `python -m http.server 8083` (`apps/resq/`): needs the engine server |

## Rules

- Fonts and icons are always local files. Do not load them from Google Fonts, a CDN or any other web service at runtime.
  Download the `.woff2` files into the repo (the engine: `engine/css/fonts/`; an app: its own `fonts/` folder) and declare them with `@font-face`.
- The engine's icons are Material Symbols Outlined (`engine/css/fonts/`); spotlines also has Material Symbols Rounded (`apps/spotlines/frontend/fonts/`).
