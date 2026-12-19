# Trip Viewer

A self-contained web page that shows one or more GPX trips on a map: a
tree in the sidebar with each trip (one per GPX file) expandable into its
days/tracks, each day's track in its own color, an elevation profile (either
for a single day or the whole trip's stitched-together profile when you
click a trip's name), points of interest, the option to color tracks — and
the elevation chart — by surface, slope steepness, or road type instead of
by day, and a photo layer: geotagged trip photos shown as clustered pins on
the map (like Immich's map view), which spread apart as you zoom in.

It's a **static site** — just files, no server-side program needs to run. Any
web hosting that can serve plain files (your NAS, a shared host, etc.) works.

## Folder overview

```
apps/sterrario/
  index.html            <- open this (or point your web server at this folder)
  css/, js/             <- the app itself, no need to touch
  engine                <- symlink to the repo's shared map engine (../../engine)
  data/*.gpx             <- drop your GPX file(s) in here
  data/.generated/trips.json.gz   <- the trip data, generated from the GPX file(s)
  data/.generated/photos.json  <- the photo map data, generated from photos/originals/
  scripts/              <- the scripts that (re)generate the data/.generated/*.json files
  photos/originals/     <- drop your trip photos in here
  photos/thumbs/        <- generated automatically, don't touch
  photos/display/       <- generated automatically, don't touch
```

## Viewing it

- **Quickest way to try it locally:** open a terminal in this folder and run:
  ```
  python3 -m http.server 8082
  ```
  then open http://localhost:8082 in a browser. This rebuilds `data/.generated/trips.json.gz`
  from whatever's in `data/*.gpx` once, at startup, then serves the site — so
  restarting the server is how you pick up new/edited GPX files. (Opening
  `index.html` by double-clicking it usually won't work — browsers block
  loading the `data/.generated/trips.json.gz` file that way. A tiny web server, like the one
  above, is required — that's also true once it's on your NAS.)

- **On your NAS/server:** copy the whole `apps/sterrario` folder to wherever it
  serves web files from (e.g. Synology's "web" shared folder if you use Web
  Station, or your usual site folder), then visit its address in a browser.
  No special software is needed beyond a basic static file server. `engine`
  is a symlink, so copy with symlinks followed, e.g.
  `rsync -aL apps/sterrario/ nas:/volume1/web/sterrario/` (or `cp -rL`).

## If the GPX files change (or you add a new trip)

Every `.gpx` file placed in `data/` becomes its own trip in the sidebar tree,
automatically. If you're running the site with `python3 -m http.server`,
just restart it — it regenerates `data/.generated/trips.json.gz` on startup. To regenerate
it without restarting the server (e.g. while it's already running elsewhere),
run:

```
python3 scripts/build_trips.py
```

(Or pass specific file paths to process only those: `python3
scripts/build_trips.py /path/to/a.gpx /path/to/b.gpx`.)

This needs Python 3 (already included on macOS/Linux; on Windows, install it
from python.org) plus the packages in `requirements.txt` (the repo's shared
map engine, used to read local OpenStreetMap data for surface/road-type info),
installed once from this folder (`apps/sterrario`) with:
```
pip install -r requirements.txt
```
plus the `osmium` command-line tool (`dnf install osmium-tool`, `apt install
osmium-tool` or `brew install osmium-tool`). Downloaded OSM regions and DEM
source files are kept in one cache shared with the other apps in this repo:
`~/.cache/mapengine/`, or wherever `MAPENGINE_CACHE_DIR` points.
It overwrites `data/.generated/trips.json.gz`. Refresh the page afterwards.

## High-res terrain (slope / elevation / 3D relief)

3D relief and the Slope and Elevation overlays read one combined elevation
model, using the best source that covers each spot:

1. Tiles baked by `python3 scripts/build_dem.py` along your tracks, into
   `data/.generated/dem/`. Currently this is the Trentino LiDAR DTM at
   0.5 m (centimetre heights), baked to about 0.8 m (zoom 17). The first run
   downloads about 8 MB per 500 m sheet (~57 GB for a 1.5 km corridor around
   today's tracks), kept as ~1 MB GeoTIFFs in `cache/dem/pat05/`. Re-run it
   after adding GPX files; only new sheets are downloaded.

   For a DSM (tree tops and roofs), run
   `python3 scripts/build_dem.py --surface dsm`. It writes
   `data/.generated/dem_dsm/` and downloads the DSM sheets, at the same size
   as the DTM sheets.
2. The engine server (`python -m mapengine.serve`, port 8080; see the repo's
   `CLAUDE.md`). It bakes Trentino LiDAR tiles on demand where step 1 has
   none, and downloads their sheets from zoom 15. With it, the engine's 3D
   button has 3 states: off, DSM, DTM, and Settings shows the cache size.
   Without it, the map uses only the baked tiles and the links below.
3. The links under Map layers > Impostazioni > Sorgenti DEM. This is
   pre-filled with Mapterhorn: Austria, Slovenia and Slovakia at 1 m, South
   Tyrol at 2.5 m, TINITALY at 10 m, and 30 m elsewhere. You can add your
   own XYZ or TileJSON terrain links there and show each one's coverage on
   the map.

## Adding photos

1. Drop your trip photos into `photos/originals/` (subfolders are fine, e.g.
   one per day — the script scans recursively). Photos are normally matched
   to a trip by their capture time, but dropping them straight into a
   subfolder named after that trip's GPX file (e.g.
   `photos/originals/2026.07.18-29_Passi-Lenti/`) also attaches them to that
   trip even if their timestamp falls outside every track's time range.
2. Run:
   ```
   python3 scripts/build_photos.py
   ```
   This needs Python 3 plus the packages in `requirements.txt` (see above) —
   `pip install -r requirements.txt` if you haven't already.
3. Refresh the page. A "Foto" section appears in the sidebar with a count and
   a checkbox to show the photos on the map.

Notes:
- Only photos with GPS location data (most phone photos have this
  automatically) get placed on the map — others are skipped and reported in
  the script's output.
- iPhone photos in HEIC format aren't read directly; convert them to JPEG
  first (e.g. on macOS, select them in Finder and use File > Export, or
  "Convert to JPEG").
- Re-running the script after adding a few more photos is fast — it only
  processes new files, it doesn't regenerate everything.
- Click a photo pin to see it full-size; click a cluster to zoom in and split
  it apart, the same way Immich's map view works.
