"""The engine's server: a static app folder plus what only Python can make.

    python -m mapengine.serve [folder] [--port 8080]

Serves `folder` (default: the current one) as python's http.server does, and:
  /dem/{z}/{x}/{y}.webp[?surface=dsm]  terrain-RGB tiles of the Trentino LiDAR
      (dem.bake_tile), z >= 14; 404 where there is none, so the page falls back to
      Mapterhorn. Always at once, from the sheets on disk: from z16 a tile whose sheets
      are not all there starts their download in the background (dem.prefetch_bbox) and
      comes back with `X-Pending: <sheets>` and no-store (a 404 too, while it has none
      yet). The page asks for such a tile again every 10 s while it is in view
      (engine/js/dem.js's PENDING_S), and so keeps it wanted: a download pauses WANT_S
      after the last request for its tile. A tile (any zoom) whose sheets are not all on
      disk can still change: the browser keeps it PARTIAL_S. A complete one: a day.
  /cache/usage  the shared cache's disk use and downloads (cache.usage), for the Settings.
  /osm/climbing?south=&west=&north=&east=  OSM climbing elements, as Overpass JSON (climbing.routes),
      for the "Climbing routes" overlay; at most MAX_SPAN degrees a side.
  /sarenv/{z}/{x}/{y}.png  Koester's find-location categories (SAREnv's 10 feature types), one colour per category
      (sar.tile: OSM, then ESA WorldCover for the gaps), for the "SAREnv" overlay; z 13-16.
  /walktime?lon=&lat=[&to=1&limit=40&victim=hiker]  walking time (s) from the pin (to: to the pin) on the z12
      grid of the page's "Walking time" overlay, up to 2 h (sar.walk_time: the walk model); int32 [W, px0, py0, 0]
      then W x W uint16 seconds (65535: farther).
  /easiest/{z}/{x}/{y}.geojson[?victim=hiker]  the easy directions per block (sar.easiest_tile: walk.step_fans), as
      fan polygons, "v" the walking speed (km/h), with the victim's walk profile (walk.VICTIMS), for the "Easiest
      step" overlay, which draws them; z >= 14.
  /grain/{z}/{x}/{y}.webp[?victim=hiker]  the grain of the terrain for walking (sar.grain_tile: a line integral
      convolution along walk.step_axis), the "Easiest step" overlay's texture at z12-14; z 12-13 only.
  /walkspeed/{z}/{x}/{y}.webp[?d=up&limit=40&victim=hiker&lidar=1]  the walking speed heading d (up, down, N .. NW) on
      the walk model, red where blocked (sar.speed_tile), for the "Walking speed" overlay; z 12-13, and with lidar
      z 14-15 on the Trentino LiDAR DTM (its sheets download as for /dem; max-age 10 s while some are missing).
  /impassable/{z}/{x}/{y}.png[?limit=40&victim=hiker&lidar=1]  the cells a walker cannot cross (sar.impassable_tile:
      walk.impassable), for the "Impassable" overlay; zooms and lidar as /walkspeed.
Every minute it trims the cache to its budget (cache.trim), for every app that shares it.
A page gets both with initMap's `server` (this server's URL; any origin may ask:
CORS is open, so a static app on another port uses it). No wire despike here:
the wires belong to spotlines (dem.DSM_WIRES), so this DSM is the raw one.
"""
import argparse
import gzip
import json
import math
import re
import threading
import time
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from rasterio.warp import transform_bounds

from . import cache, climbing, dem, sar, walk

MINZOOM = 14      # below: too many files per tile; the page's Mapterhorn covers it
DOWNLOAD_Z = 16   # from this zoom a tile downloads its missing sheets (z16: ~600 m, mostly 2 x 2)
WANT_S = 120      # the page asks again every 10 s while the tile is in view (engine/js/dem.js)
PARTIAL_S = 300  # browser cache of a tile with sheets still missing: shared by the 3D and the overlays, not a day
MAX_SPAN = 0.3   # degrees: the page asks from z13, snapped out to 0.025 degree cells
TILE = re.compile(r"/dem/(\d+)/(\d+)/(\d+)\.webp$")
GZIP = {"application/json", "application/geo+json", "application/octet-stream"}  # text and the walk times
SAR_TILE = re.compile(r"/(sarenv|easiest|grain|walkspeed|impassable)/(\d+)/(\d+)/(\d+)\.(png|geojson|webp)$")
# kind -> (extension, content type, zooms, tile(z, x, y, victim, bearing, limit)); sarenv z13 (512 px): ~3 km of OSM
# a tile, the page overzooms from z16; easiest from z14: 32 blocks a tile side, ~50 m a block; the walk rasters
# z12-13 (sar.TILE_ZOOMS): ~1-5 s a tile, ~0.5 s for a new setting on a tile already made
# lidar (d: None, or the sheets still missing): only walkspeed and impassable take it, at sar.LIDAR_ZOOMS.
SAR_KINDS = {"sarenv": ("png", "image/png", range(13, 17), lambda z, x, y, v, b, l, d: sar.tile(z, x, y)),
             "easiest": ("geojson", "application/geo+json", range(14, 23), lambda z, x, y, v, b, l, d: sar.easiest_tile(z, x, y, v)),
             "grain": ("webp", "image/webp", sar.TILE_ZOOMS, lambda z, x, y, v, b, l, d: sar.grain_tile(z, x, y, v)),
             "walkspeed": ("webp", "image/webp", sar.TILE_ZOOMS, sar.speed_tile),
             "impassable": ("png", "image/png", sar.TILE_ZOOMS, lambda z, x, y, v, b, l, d: sar.impassable_tile(z, x, y, v, l, d))}
LIDAR_KINDS = {"walkspeed", "impassable"}


_jobs = {}  # (z, x, y, surface) -> time of the last request for the tile, while its download runs
_jobs_lock = threading.Lock()


def _download(key, bbox):
    gone = lambda: time.monotonic() - _jobs[key] > WANT_S
    try:
        dem.prefetch_bbox(*bbox, key[3], gone)
    finally:
        with _jobs_lock:
            del _jobs[key]


def want(key, bbox):
    """Start (or keep wanted) the background download of a tile's sheets."""
    with _jobs_lock:
        start = key not in _jobs
        _jobs[key] = time.monotonic()
    if start:
        threading.Thread(target=_download, args=(key, bbox), daemon=True).start()


@lru_cache(maxsize=512)
def baked(z, x, y, surface, missing=0):
    """The tile's WebP bytes from the cached files; LookupError where there is no LiDAR
    (not cached: a later try may download it). missing: the tile's sheets not on disk
    (dem.missing_sheets), part of the key, so a sheet that arrives, from any process,
    makes the tile again (and nothing else does: a key on every download's end made
    every tile again many times a minute).
    ponytail: a 1 m PAT cell that fills a sheet the server lacks does not change the
    key; the tile keeps the older fill until the cache drops it (512 tiles)."""
    data = dem.bake_tile(z, x, y, surface)
    if data is None:
        raise LookupError
    return data


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive: a map view asks for dozens of tiles

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/cache/usage":
            return self._send(json.dumps(cache.usage()).encode(), "application/json", "no-store")
        if url.path == "/osm/climbing":
            return self._climbing(parse_qs(url.query))
        if url.path == "/walktime":
            return self._walktime(parse_qs(url.query))
        if m := SAR_TILE.match(url.path):
            return self._sarenv(m[1], m[5], *map(int, m.groups()[1:4]), parse_qs(url.query))
        m = TILE.match(url.path)
        if not m:
            return super().do_GET()
        z, x, y = map(int, m.groups())
        surface = parse_qs(url.query).get("surface", ["dtm"])[0]
        if z < MINZOOM or surface not in dem.SURFACES:
            return self.send_error(404)
        w, s, e, n = transform_bounds("EPSG:3857", "EPSG:4326", *dem.tile_bounds(z, x, y))
        missing = dem.missing_sheets(s, w, n, e, surface)
        # Pending: missing sheets that this request downloads (over interactive_max: none).
        pending = missing if z >= DOWNLOAD_Z and missing <= dem.DOWNLOADS[surface][0]["interactive_max"] else 0
        if pending:
            want((z, x, y, surface), (s, w, n, e))
        try:
            data = baked(z, x, y, surface, missing)
        except LookupError:
            return self._send(b"", None, "no-store", 404, pending)
        cache_control = "no-store" if pending else f"public, max-age={PARTIAL_S if missing else 86400}"
        self._send(data, "image/webp", cache_control, pending=pending)

    def _climbing(self, q):
        try:
            s, w, n, e = (float(q[k][0]) for k in ("south", "west", "north", "east"))
        except (KeyError, ValueError):
            return self.send_error(400, "south, west, north, east required")
        if not (0 < n - s <= MAX_SPAN and 0 < e - w <= MAX_SPAN):
            return self.send_error(400, f"bbox sides must be 0-{MAX_SPAN} degrees")
        try:
            data = climbing.routes(s, w, n, e)
        except RuntimeError as err:  # every Overpass mirror failed
            return self.send_error(502, str(err))
        self._send(json.dumps(data).encode(), "application/json", "public, max-age=3600")

    def _walktime(self, q):
        try:
            lon, lat = float(q["lon"][0]), float(q["lat"][0])
            to, limit, victim = q.get("to", ["0"])[0] == "1", float(q.get("limit", ["40"])[0]), q.get("victim", ["hiker"])[0]
        except (KeyError, ValueError):
            return self.send_error(400, "lon, lat required; to 0 or 1, limit in degrees")
        if not (-180 <= lon < 180 and abs(lat) < 85 and 10 <= limit <= 80 and victim in walk.VICTIMS):
            return self.send_error(400, "lon, lat out of range, limit 10-80 degrees, or an unknown victim")
        n = 2 ** sar.WALK_Z * sar.WALK_PX  # the z12 pixel of the pin
        px, py = int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        try:
            data = sar.walk_time(px, py, to, limit, victim)
        except RuntimeError as err:  # no local extract, and every Overpass mirror failed
            return self.send_error(502, str(err))
        self._send(data, "application/octet-stream", "public, max-age=86400")

    def _sarenv(self, kind, ext, z, x, y, q):
        want_ext, ctype, zooms, make = SAR_KINDS[kind]
        lidar = kind in LIDAR_KINDS and q.get("lidar", ["0"])[0] == "1"
        if ext != want_ext or not (z in zooms or lidar and z in sar.LIDAR_ZOOMS):
            return self.send_error(404)
        victim, bearing = q.get("victim", ["hiker"])[0], q.get("d", ["up"])[0]
        try:
            limit = float(q.get("limit", ["40"])[0])
        except ValueError:
            limit = -1
        if victim not in walk.VICTIMS or bearing not in sar.BEARINGS or not 10 <= limit <= 80:
            return self.send_error(400, f"victim: one of {', '.join(walk.VICTIMS)}; d: one of {', '.join(sar.BEARINGS)}; "
                                        "limit: 10-80 degrees")
        missing = None  # the LiDAR from z14: its sheets download as the DEM tiles' do (want), the tile waits
        if lidar and z in sar.LIDAR_ZOOMS:
            w, s, e, n = transform_bounds("EPSG:3857", "EPSG:4326", *dem.tile_bounds(z, x, y))
            missing = dem.missing_sheets(s, w, n, e)
            if 0 < missing <= dem.DOWNLOADS["dtm"][0]["interactive_max"]:
                want((z, x, y, "dtm"), (s, w, n, e))
        try:
            data = make(z, x, y, victim, bearing, limit, missing)
        except RuntimeError as err:  # no local extract, and every Overpass mirror failed
            return self.send_error(502, str(err))
        # A tile over sheets still missing: the page asks again when its max-age ends (MapLibre refreshes expired
        # tiles), as for the DEM tiles (engine/js/dem.js PENDING_S), and gets the sheets that arrived.
        self._send(data, ctype, "public, max-age=10" if missing else "public, max-age=86400")

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page closed the request while the tile was made (it left the view): normal

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")  # pages on other ports (spotlines, sterrario)
        self.send_header("Access-Control-Expose-Headers", "X-Pending")
        super().end_headers()

    def _send(self, body, ctype, cache_control, status=200, pending=0):
        self.send_response(status)
        if ctype:
            self.send_header("Content-Type", ctype)
        if ctype in GZIP and len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(body, 5)  # the Easiest step fans: ~4 x smaller; the browser inflates them itself
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        if pending:
            self.send_header("X-Pending", str(pending))
        self.end_headers()
        self.wfile.write(body)


def trim_forever(every_s=60):
    while True:
        if freed := cache.trim():
            print(f"cache trimmed: {freed / 1e6:.0f} MB freed (budget {cache.BUDGET / 1e9:.0f} GB)", flush=True)
        time.sleep(every_s)


def server(folder=".", port=8080, host=""):
    return ThreadingHTTPServer((host, port), partial(Handler, directory=folder))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", nargs="?", default=".")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    httpd = server(args.folder, args.port)
    threading.Thread(target=trim_forever, daemon=True).start()
    print(f"Serving {args.folder} with terrain tiles on http://localhost:{args.port}/", flush=True)
    httpd.serve_forever()
