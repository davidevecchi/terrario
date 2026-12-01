<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="frontend/logo-dark.svg"><img src="frontend/logo.svg" alt="SpotLines" width="400"></picture></p>

Spotlines finds places to rig slacklines and highlines. It reads
OpenStreetMap, LiDAR terrain and land use data, and shows possible lines on an
interactive map.

Spotlines has two search modes:

| Mode | Endpoint | Finds |
|---|---|---|
| **Park lines** | `/spots` | Pairs of OSM anchors (trees, poles, masts) with a clear corridor between them |
| **Highline anchors** | `/anchors/*` | Anchors from which a line takes off with room for a fall under it, and lines between them |

Spotlines gives hints, not approvals. Always check an anchor and a line on
site before you rig.

## Features

- **Park-line search:** OSM anchors, line-of-sight and lateral clearance
  checks, slope and length filters, water and land use rules. The results
  stream to the map while the server calculates them.
- **Highline anchor finder:** a 0–1 heatmap, anchor points with hazard
  warnings and a score, and lines between anchors. Refer to
  [docs/README.md](docs/README.md) for how it works.
- **Line physics:** an elastic catenary model gives the rig heights, the
  clearance under a walker and the peak anchor load of each line. You set the
  sag as a % of the span and the webbing from its datasheet (elongation at a
  load); the app solves the pre-tension, the anchor loads, the cut length and
  the stretch. On Highline, a selected line also shows the ISA free-height
  check over the tree tops.
- **Custom lines:** draw a line between two points. Each end snaps to an
  anchor within 3 m.
- **Map overlays:** slope, elevation, contours, hillshade, land use, aerial
  hazards (wires, lifts, pylons) and climbing sites.
- **3D view:** terrain as DSM (tree tops and roofs) or DTM (bare ground), with
  lines drawn as 3D catenaries.
- **Offline data:** the "Download data…" dialog downloads the OSM, LiDAR and
  prepared anchor tiles for an area before you go out.

## Data sources

| Data | Source |
|---|---|
| Objects (trees, cliffs, roads, wires…) | Local Geofabrik extract, else the Overpass API |
| Ground height | PAT LiDAR (Trentino, 0.5 m / 1 m) → Mapterhorn tiles → Open-Meteo |
| Land use | osmlanduse.org WMS raster |

Outside Trentino, the terrain is coarser. Lines there get `dem_lowres = true`
and the detail panel shows a warning.

## Requirements

- Python 3.11 or later
- `osmium-tool`, for the local OSM extract (`dnf install osmium-tool` or
  `apt install osmium-tool`)

## Setup

Do these steps in `apps/spotlines`.

1. Install the Python packages. This also installs the shared `mapengine`
   package from `../../engine/py`:

   ```bash
   pip install -r requirements.txt
   ```

2. Download the local OSM region (about 630 MB). The default region is
   `nord-est`. Areas outside the region use Overpass:

   ```bash
   python -m backend.osm_local              # or: python -m backend.osm_local 46.07,11.12
   ```

   To update the extract later, add `--refresh`.

## Run

```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>. There is no build step: after a frontend change,
reload the page.

- **Park lines:** pan to an area (at most 0.1° per side), set the filters, then
  click **Search**.
- **Highline anchors:** open the **Anchors** panel and click **Show**. The
  heatmap shows from zoom 14, the anchors from zoom 15 and the lines from
  zoom 16.
- **Line details:** click a line to open its ground profile, catenary and
  anchor loads.

## Caches

All downloaded and computed data goes to one cache, which the other apps in
this monorepo also use:

- `~/.cache/mapengine/`, or the folder in `MAPENGINE_CACHE_DIR`
- `osm/`: OSM extracts and Overpass tiles (Overpass tiles expire after 30 days)
- `dem/`: PAT LiDAR sheets and Mapterhorn tiles
- `anchors/`: prepared 500 m anchor tiles. A code change starts a new tile
  folder automatically. The server deletes old folders after 7 days.

The first search in a new area can be slow, because the server downloads the
LiDAR sheets (about 1 minute per 8 MB sheet).

## API

| Endpoint | Description |
|---|---|
| `GET /spots` | Park-line search. Streams GeoJSON pairs as SSE events |
| `GET /spot/pair` | One custom line between two points. Streams one GeoJSON feature as SSE events |
| `GET /profile` | Ground heights every 0.5 m along one line |
| `GET /rig` | Rig heights, clearance and anchor load of one line |
| `GET /anchors/view` | Highline anchors (and lines, with `lines=true`) in the view |
| `GET /anchors/heat/{z}/{x}/{y}.png` | Anchor heatmap tiles |
| `GET /anchors/warm` | Prepares the anchor tiles near the view in the background |
| `GET /anchors/data` | Shows which data is missing for an area |
| `POST`/`GET`/`DELETE /anchors/prefetch` | Starts, reads or stops an area download |
| `GET /infra` | Aerial hazards (wires, lifts, tall structures) as GeoJSON |
| `GET /climbing` | Climbing sites, cliffs and bare rock as GeoJSON |
| `GET /dem/{z}/{x}/{y}.webp` | Terrain-RGB tiles from the PAT LiDAR (z ≥ 14; `?surface=dsm` for the DSM) |

Main query parameters of `/spots`:

| Parameter | Default | Description |
|---|---|---|
| `south`, `west`, `north`, `east` | — | Bounding box in degrees, at most 0.1° per side |
| `min_m`, `max_m` | 15, 50 | Length range of a line (m) |
| `min_slope`, `max_slope` | 0, 5 | Angle range of a line (°) |
| `clearance_m` | 1 | Lateral clearance on each side of the line (m) |
| `water` | `any` | Rule for lines over water |
| `min_height_m` | 0 | Minimum height above the ground. A value > 0 is highline mode |

Main query parameters of `/anchors/*`:

| Parameter | Default | Description |
|---|---|---|
| `clearance_m` | 1.5 | Corridor half-width of the take-off march (m). A change prepares the tiles again |
| `reach_m`, `reach_dz` | 500, 50 | Maximum distance and height difference to the nearest path (m). A change prepares the tiles again |
| `area` | — | The searched area: a box `west,south,east,north` or a ring `lon,lat;lon,lat;...` |
| `min_m`, `max_m` | 15, 50 | Length range of a line (m). The anchors use its mean |
| `leash_m` | 2 | Leash length: the fall test needs 2 × leash + sag free under the line (m) |
| `max_drop_m` | — | A fixed free height under the line in place of 2 × leash + sag (m) |
| `fail_pct` | 30 | Share of a line, at its ends only (both ends together), where the fall test can fail (%, 0–45) |
| `min_slope`, `max_slope` | 0, 90 | Angle range of a line (°, `/anchors/view` only) |

The surface is always the DSM (tree tops, roofs). `/anchors/heat` and
`/anchors/view` also take the line parameters of `/rig` (`sag_pct`, `backup`…)
for the sag.

## Tests

```bash
pytest tests -q
```

## More documentation

- [docs/README.md](docs/README.md): how the anchor finder works, in plain words
- [docs/anchor-finding.md](docs/anchor-finding.md): the full anchor-finder specification
- [CLAUDE.md](CLAUDE.md): architecture, modules and conventions
