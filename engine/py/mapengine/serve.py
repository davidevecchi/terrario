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
Every minute it trims the cache to its budget (cache.trim), for every app that shares it.
A page gets both with initMap's `server` (this server's URL; any origin may ask:
CORS is open, so a static app on another port uses it). No wire despike here:
the wires belong to spotlines (dem.DSM_WIRES), so this DSM is the raw one.
"""
import argparse
import json
import re
import threading
import time
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from rasterio.warp import transform_bounds

from . import cache, climbing, dem

MINZOOM = 14      # below: too many files per tile; the page's Mapterhorn covers it
DOWNLOAD_Z = 16   # from this zoom a tile downloads its missing sheets (z16: ~600 m, mostly 2 x 2)
WANT_S = 120      # the page asks again every 10 s while the tile is in view (engine/js/dem.js)
PARTIAL_S = 300  # browser cache of a tile with sheets still missing: shared by the 3D and the overlays, not a day
MAX_SPAN = 0.3   # degrees: the page asks from z13, snapped out to 0.025 degree cells
TILE = re.compile(r"/dem/(\d+)/(\d+)/(\d+)\.webp$")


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

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page closed the request while the tile was made (it left the view): normal

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")  # pages on other ports (resq, sterrario)
        self.send_header("Access-Control-Expose-Headers", "X-Pending")
        super().end_headers()

    def _send(self, body, ctype, cache_control, status=200, pending=0):
        self.send_response(status)
        if ctype:
            self.send_header("Content-Type", ctype)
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
