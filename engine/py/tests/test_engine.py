"""Offline checks for mapengine: pytest engine/py/tests"""
from mapengine import osm
from mapengine.dem import PAT_EXTENT, utm32_keys


def test_parse_opl_and_merge():
    opl = ("n1 v1 x11.1 y46.1 Tnatural=tree,name=Big%20%oak\n"
           "n2 v1 x11.2 y46.2 T\n"
           "w10 v1 Thighway=track,surface=gravel Nn1,n2\n"
           "r20 v1 Ttype=multipolygon Mw10@outer\n")
    els = osm.parse_opl(opl)
    assert els[0] == {"type": "node", "id": 1, "lat": 46.1, "lon": 11.1, "tags": {"natural": "tree", "name": "Big oak"}}
    assert "tags" not in els[1]
    assert els[2] == {"type": "way", "id": 10, "nodes": [1, 2], "tags": {"highway": "track", "surface": "gravel"}}
    assert els[3]["members"] == [{"type": "way", "ref": 10, "role": "outer"}]
    # A tagged copy wins over a bare skeleton copy of the same element.
    bare = {"type": "way", "id": 10, "nodes": [1, 2]}
    merged = osm.merge_elements([[bare], els])
    assert len(merged) == 4 and next(e for e in merged if e["id"] == 10)["tags"]["highway"] == "track"


def test_utm32_keys_point():
    # A zero-size bbox (one sampled point) still resolves to its 500 m sheet.
    lon, lat = 10.93557, 45.6749  # centre of sheet 5h650550595 (650500 E, 5059500 N)
    assert utm32_keys((lon, lat, lon, lat), 500, PAT_EXTENT) == [(1301, 10119)]


# ---- Overpass tiles (ported from spotlines' test_osm_tiles) ----

import io
import json
import urllib.parse
from unittest import mock

import pytest

KEYS = ["natural", "highway"]


class _Resp:
    headers = {}

    def __init__(self, payload):
        self.body = io.BytesIO(json.dumps(payload).encode())

    def read(self, n=-1):
        return self.body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_overpass(req, timeout=None):
    # A tile-specific tree plus a way shared by both tiles (tagged in one, skeleton in the other).
    query = urllib.parse.parse_qs(req.data.decode())["data"][0]
    south, west = map(float, query.split("(")[2].split(",")[:2])
    tree = {"type": "node", "id": int(west * 1000), "lat": south + 0.01, "lon": west + 0.01, "tags": {"natural": "tree"}}
    way = {"type": "way", "id": 1, "nodes": []}
    if west < 11.01:
        way["tags"] = {"highway": "track"}
    return _Resp({"elements": [tree, way]})


def test_overpass_tiles_merge_cache_and_failover(tmp_path, monkeypatch):
    monkeypatch.setattr(osm, "RETRY_WAIT_S", 0)
    monkeypatch.setattr(osm, "OVERPASS_DIR", tmp_path)
    bbox = (46.0, 11.02, 46.02, 11.04)  # spans 2 tiles in lon: 11.000-11.025, 11.025-11.050
    with mock.patch.object(osm.urllib.request, "urlopen", side_effect=_fake_overpass) as fetch:
        els = osm.overpass_bbox(*bbox, KEYS)
        assert fetch.call_count == 2
        assert osm.overpass_bbox(*bbox, KEYS) == els  # second time from disk
        assert fetch.call_count == 2
    ways = [e for e in els if e["type"] == "way"]
    assert len(ways) == 1 and ways[0]["tags"] == {"highway": "track"}

    # Partial 200 reply on every mirror: error raised, nothing cached
    bad = lambda req, timeout=None: _Resp({"elements": [], "remark": "runtime error: Query timed out"})
    with mock.patch.object(osm.urllib.request, "urlopen", side_effect=bad):
        with pytest.raises(RuntimeError):
            osm.overpass_bbox(47.0, 11.0, 47.01, 11.01, KEYS)
    assert len(list(tmp_path.rglob("*.json.gz"))) == 2

    # First mirror returns a partial reply, second succeeds: the bad one is demoted to the back
    first = osm.OVERPASS_ENDPOINTS[0]
    with mock.patch.object(osm.urllib.request, "urlopen",
                           side_effect=lambda req, timeout=None: bad(req) if req.full_url == first else _fake_overpass(req)):
        osm.overpass_bbox(48.0, 11.0, 48.01, 11.01, KEYS)
    assert osm.OVERPASS_ENDPOINTS[-1] == first


# ---- local extract through cells (ported from spotlines' test_osm_local; needs osmium) ----

OPL = """\
n1 Tnatural=tree,name=a%20%b%2c%c x11.01 y46.01
n2 T x11.011 y46.011
n3 T x11.012 y46.012
w5 Thighway=track Nn2,n3
r7 Ttype=multipolygon,landuse=forest Mw5@outer
"""


def test_extract_from_cells(tmp_path, monkeypatch):
    region = tmp_path / "region-filtered.osm.opl"
    region.write_text(OPL)
    monkeypatch.setattr(osm, "GEOFABRIK_DIR", tmp_path)
    monkeypatch.setattr(osm, "filtered_path", lambda *a, **k: region)

    els = {(e["type"], e["id"]): e for e in osm.extract("region", KEYS, (46.0, 11.0, 46.025, 11.025))}
    assert els[("node", 1)]["tags"] == {"natural": "tree", "name": "a b,c"}
    assert "tags" not in els[("node", 2)]
    assert els[("way", 5)]["nodes"] == [2, 3]
    assert els[("relation", 7)]["members"] == [{"type": "way", "ref": 5, "role": "outer"}]

    # A bbox crossing the lon 11.0 cell edge goes through `osmium merge`: no duplicates
    cross = osm.extract("region", KEYS, (46.0, 10.98, 46.025, 11.025))
    keys = [(e["type"], e["id"]) for e in cross]
    assert len(keys) == len(set(keys)) and set(els) <= set(keys)
    assert len(list(tmp_path.rglob("*-cells/*.osm.pbf"))) == 2


def test_despike_cuts_wires_only():
    import numpy as np
    from mapengine.dem import despike
    from rasterio.transform import from_origin
    from shapely.geometry import LineString
    tf = from_origin(0, 100, 0.5, 0.5)
    wire = [LineString([(0, 50), (100, 50)])]
    a = np.full((200, 200), 10, np.float32)
    a[100, 20:180] = 25  # a wire's spike along y = 50
    a[10, 10] = 30       # a lone tree far from it
    out = despike(a, tf, wire)
    assert out[100, 20:180].max() == 10 and out[10, 10] == 30
    a[100 - 18, 50] = 25  # 9 m off the line: outside the 8 m band, kept
    assert despike(a, tf, wire)[82, 50] == 25
    a[90:111, 40:61] = 20  # a 10 m crown under the wire: < 50 % of the window, cut to the ground
    assert despike(a, tf, wire)[100, 50] == 10


def test_cache_usage(monkeypatch, tmp_path):
    from mapengine import cache
    monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path)
    for rel, n in [("dem/pat05/1_2.tif", 5000), ("dem/pat05_dsm_clean_1fb22a1c/a.tif", 5000),
                   ("dem/pat05_dsm_clean_efcba027/a.tif", 5000), ("anchors/tiles-x/t.pkl", 9000)]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x" * n)
    u = cache.usage()
    by = {i["id"]: i["bytes"] for i in u["items"]}
    assert {i["id"]: i["files"] for i in u["items"]} == {"dem/pat05": 1, "dem/pat05_dsm_clean": 2, "anchors": 1}
    assert set(by) == {"dem/pat05", "dem/pat05_dsm_clean", "anchors"}  # hash versions summed, app folder whole
    assert by["dem/pat05_dsm_clean"] == 2 * by["dem/pat05"] and u["total"] == sum(by.values())
    assert u["items"][0]["id"] in ("anchors", "dem/pat05_dsm_clean")  # largest first
    assert u["budget"] == cache.BUDGET and u["downloads"] == []


def test_cache_trim(monkeypatch, tmp_path):
    import os
    import time
    from mapengine import cache
    monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path)
    old = time.time() - 3600
    for i, name in enumerate(["a.tif", "b.tif", "c.tif.123.part", "d.tif"]):
        (tmp_path / "dem" / "pat05").mkdir(parents=True, exist_ok=True)
        f = tmp_path / "dem" / "pat05" / name
        f.write_bytes(b"x" * 100_000)
        os.utime(f, (old + i, old + i))  # a oldest, d newest
    (tmp_path / "dem" / "pat05" / "e.tif").write_bytes(b"x" * 100_000)  # just used: kept
    per = cache.usage()["total"] // 5
    assert cache.trim(budget=3 * per) == 2 * per  # a and b go; the .part is in flight
    assert sorted(f.name for f in (tmp_path / "dem" / "pat05").iterdir()) == ["c.tif.123.part", "d.tif", "e.tif"]
    assert cache.trim(budget=0) == per  # d; e is in use


def test_cache_downloads(monkeypatch, tmp_path):
    from mapengine import cache
    monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path)
    with cache.Download(tmp_path / "dem" / "pat05" / "1_2.tif", 1000) as d:
        d.add(400)
        cache._publish(True)
        [row] = cache.downloads()
        assert (row["id"], row["file"], row["done"], row["total"]) == ("dem/pat05", "1_2.tif", 400, 1000) and row["speed"] > 0
        assert cache.usage()["total"] == 0  # the download list is not cache data
    assert cache.downloads() == [] and not list((tmp_path / ".downloads").iterdir())


def test_serve_routes(tmp_path):
    import threading
    import urllib.error
    import urllib.request

    from mapengine import serve
    (tmp_path / "index.html").write_text("hi")
    httpd = serve.server(str(tmp_path), 0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert urllib.request.urlopen(f"{base}/index.html").read() == b"hi"  # the static folder
        assert "total" in json.loads(urllib.request.urlopen(f"{base}/cache/usage").read())
        for path, code in (("/dem/12/2176/1460.webp", 404), ("/dem/16/1/1.webp?surface=xyz", 404),  # zoom; surface
                           ("/grain/14/1/1.webp", 404), ("/easiest/14/1/1.png", 404),  # zoom; extension
                           ("/walktime?lon=11", 400), ("/walktime?lon=11&lat=46&victim=yeti", 400),
                           ("/impassable/14/1/1.png", 404), ("/walkspeed/13/1/1.webp?d=up-ish", 400),
                           ("/walkspeed/13/1/1.webp?limit=5", 400), ("/walkspeed/14/1/1.webp", 404)):
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(base + path)
            assert err.value.code == code, path
    finally:
        httpd.shutdown()


def test_serve_partial_tiles_not_cached(tmp_path, monkeypatch):
    # A tile whose sheets are not all on disk (here at z14, which downloads none) must not
    # stay a day in the browser's cache; from z16 the request downloads them (X-Pending, no-store).
    import threading
    import urllib.request

    from mapengine import dem, serve
    missing, wanted = {"n": 3}, []
    monkeypatch.setattr(dem, "missing_sheets", lambda *a: missing["n"])
    monkeypatch.setattr(dem, "bake_tile", lambda *a: b"webp")
    monkeypatch.setattr(serve, "want", lambda key, bbox: wanted.append(key))
    serve.baked.cache_clear()
    httpd = serve.server(str(tmp_path), 0, "127.0.0.1")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}{path}").headers
    try:
        h = get("/dem/14/8697/5823.webp")
        assert h["Cache-Control"] == f"public, max-age={serve.PARTIAL_S}" and "X-Pending" not in h and not wanted
        h = get("/dem/16/34788/23294.webp")
        assert h["Cache-Control"] == "no-store" and h["X-Pending"] == "3" and wanted == [(16, 34788, 23294, "dtm")]
        missing["n"] = 0
        assert get("/dem/14/8697/5823.webp")["Cache-Control"] == "public, max-age=86400"
    finally:
        httpd.shutdown()
        serve.baked.cache_clear()


def test_sheet_slots_lowest_rank_first(monkeypatch):
    import threading
    import time
    from mapengine import dem
    monkeypatch.setattr(dem, "SHEET_SLOTS", 1)
    order = []

    def download(rank):
        with dem._sheet_slot(rank):
            order.append(rank)

    with dem._sheet_slot(0):  # holds the only slot while the others queue
        threads = [threading.Thread(target=download, args=(r,)) for r in (3, 1, 2)]
        for th in threads:
            th.start()
        while len(dem._slots_queue) < 3:
            time.sleep(0.01)
    for th in threads:
        th.join(5)
    assert order == [1, 2, 3]


def test_fetch_pauses_and_resumes(tmp_path, monkeypatch):
    from mapengine import cache, dem
    monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path)
    body, asked = bytes(range(256)) * 1024, []  # 4 chunks of 64 KB

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(req, timeout=None):
        start = int((req.get_header("Range") or "bytes=0-")[6:-1])
        asked.append(start)
        r = Resp(body[start:])
        r.status, r.headers = (206 if start else 200), {"Content-Length": str(len(body) - start)}
        return r

    dest, paused = tmp_path / "s.tif", tmp_path / "s.paused"
    monkeypatch.setattr(dem.urllib.request, "urlopen", urlopen)
    reads = iter(range(10))
    assert dem._fetch("http://x/s.asc", dest, stop=lambda: next(reads) == 1, paused=paused) is None  # stops after 2 chunks
    assert paused.read_bytes() == body[:2 ** 17]
    assert dem._fetch("http://x/s.asc", dest, paused=paused) == body and asked == [0, 2 ** 17]
    assert not paused.exists()


def test_fallback_only_where_lacking(monkeypatch):
    from mapengine import dem
    got = {}

    def source(name, lack):
        def prefetch(bboxes, max_new=None, gone=None, rank=None):
            got[name] = bboxes
            return lack
        return {"bbox": (10, 45, 12, 47), "prefetch": prefetch}

    far = (13, 45, 13.1, 45.1)  # outside the sources: passed on as it is
    dem._prefetch_chain([(11, 46, 11.1, 46.1), far], [source("a", [(11, 46, 11, 46)]), {"bbox": (0, 0, 1, 1)}, source("b", []), source("c", [])])
    assert got == {"a": [(11, 46, 11.1, 46.1)], "b": [(11, 46, 11, 46)]}  # c: nothing left to fill


def test_sheet_pauses_after_grace(tmp_path, monkeypatch):
    import time
    from mapengine import dem
    monkeypatch.setattr(dem, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(dem, "PAUSE_S", 0.3)
    waited = []

    def download(tx, ty, dest, missing, url_fmt, stop):
        t0 = time.monotonic()
        while not stop():
            time.sleep(0.02)
        waited.append(time.monotonic() - t0)

    monkeypatch.setattr(dem, "_download_sheet", download)
    assert dem.pat05_sheet((1, 1), gone=lambda: True) is None
    assert 0.3 <= waited[0] < 1 and not dem._sheet_wanted


# ---- walking model ----

import numpy as np
from scipy.sparse.csgraph import dijkstra

from mapengine import sar, walk


def _layers(h, w, elev=None, **kw):
    return {"elev": np.zeros((h, w), np.float32) if elev is None else elev.astype(np.float32),
            "passable": np.ones((h, w), bool), "trail": np.ones((h, w), np.uint8), **kw}


def test_walk_flat_isotropic():
    n, cell = 61, 10.0
    d = dijkstra(walk.graph(_layers(n, n), cell), indices=(n // 2) * n + n // 2)
    r, c = np.mgrid[0:n, 0:n]
    dist = np.hypot(r - n // 2, c - n // 2) * cell
    far = (dist > 100) & (dist <= 290)
    ratio = d.reshape(n, n)[far] * walk.Profile.get("hiker").flat_speed / dist[far]
    assert ratio.min() >= 0.999 and ratio.max() < 1.035  # 16 neighbours: at most ~3 % longer than straight


def test_walk_slope_direction_and_limits():
    elev = np.zeros((3, 20), np.float32)
    elev[:] = np.arange(20) * 1.0  # +10 % along the row, cell 10 m
    T = walk.graph(_layers(3, 20, elev), 10.0)
    up, down = T[1 * 20 + 5, 1 * 20 + 6], T[1 * 20 + 6, 1 * 20 + 5]
    assert np.isclose(up, 10 / walk.tobler(0.1), rtol=1e-4) and down < up
    # an 80 degree slope, on any cover: the climber crosses it, the hiker does not; the same for a flat cliff cell
    elev = np.zeros((3, 20), np.float32)
    elev[:] = np.arange(20) * 56.0  # slope 5.6
    lay = _layers(3, 20, elev, trail=np.zeros((3, 20), np.uint8))
    assert walk.graph(lay, 10.0, "hiker")[20 + 5, 20 + 6] == 0
    assert walk.graph(lay, 10.0, "climber")[20 + 5, 20 + 6] > 0
    cliff = np.zeros((3, 20), bool)
    cliff[:, 6] = True
    flat = _layers(3, 20, trail=np.zeros((3, 20), np.uint8), passable=~cliff, cliff=cliff)
    for who, crosses in (("hiker", False), ("climber", True)):
        assert (walk.graph(flat, 10.0, who)[20 + 5, 20 + 6] > 0) == crosses
        assert walk.impassable(flat, 10.0, who)[1, 6] != crosses
    lay["trail"][1] = 2  # a trail has no slope limit (a switchback on a coarse DEM), only Tobler's slow speed
    v = max(walk.tobler(5.6) * 0.85, walk.Profile.get("hiker").v_min)
    assert np.isclose(walk.graph(lay, 10.0, "hiker")[20 + 5, 20 + 6], 10 / v, rtol=1e-4)


def test_walk_trail_and_cover():
    trail = np.zeros((3, 10), np.uint8)
    trail[1, :] = 1
    lay = _layers(3, 10, trail=trail)
    T = walk.graph(lay, 10.0)
    on, off = T[10 + 3, 10 + 4], T[3, 4]
    assert np.isclose(on, 10 / walk.Profile.get("hiker").flat_speed, rtol=1e-4) and off > on * 1.3
    trail[1, :] = 6  # T6: a hiker leaves it, a climber keeps it
    assert np.isclose(walk.graph(lay, 10.0)[10 + 3, 10 + 4], off)
    assert walk.graph(lay, 10.0, "climber")[10 + 3, 10 + 4] > on * 3
    water = np.zeros((3, 10), np.uint8)
    water[:, 5] = walk.COVER.index("water")
    lay = _layers(3, 10, cover=water, trail=np.zeros((3, 10), np.uint8))  # one-cell river: no knight move jumps it
    assert dijkstra(walk.graph(lay, 10.0), indices=0)[9] == np.inf
    water = np.zeros((9, 9), np.uint8)
    water[np.arange(9), 8 - np.arange(9)] = walk.COVER.index("water")  # a diagonal river: its cells touch at the corners
    T = walk.graph(_layers(9, 9, cover=water, trail=np.zeros((9, 9), np.uint8)), 10.0)
    assert dijkstra(T, indices=0)[80] == np.inf and np.isfinite(T[1, 11])  # no diagonal slips through; one beside it stays


# ---- OSM ways and cover as rasters ----

from mapengine import ways


def _els():
    """A 10 x 10 cell grid on lon 11..11.001, lat 46..46.001 (EPSG:4326 as the grid CRS)."""
    pts = {1: (11.00005, 46.00045), 2: (11.00095, 46.00045), 3: (11.00005, 46.00085), 4: (11.00095, 46.00085),
           5: (11.00055, 46.0), 6: (11.00055, 46.001), 7: (11.0, 46.0001), 8: (11.0003, 46.0001),
           9: (11.0003, 46.0003), 10: (11.0, 46.0003)}
    els = [{"type": "node", "id": i, "lon": x, "lat": y} for i, (x, y) in pts.items()]
    els += [{"type": "way", "id": 100, "nodes": [1, 2], "tags": {"highway": "path", "sac_scale": "mountain_hiking"}},
            {"type": "way", "id": 101, "nodes": [3, 4], "tags": {"highway": "path", "tunnel": "yes"}},
            {"type": "way", "id": 102, "nodes": [5, 6], "tags": {"waterway": "river"}},
            {"type": "way", "id": 103, "nodes": [7, 8, 9, 10, 7], "tags": {"landuse": "forest"}}]
    return els


def test_ways_rasters():
    bounds, shape = (11.0, 46.0, 11.001, 46.001), (10, 10)
    els = _els()
    g = ways.trail_grade(els, bounds, "EPSG:4326", shape)
    assert set(np.unique(g[5, 0:10])) == {2} and g[1].max() == 0  # the T2 path; the tunnel is not on the ground
    c = ways.osm_cover(els, bounds, "EPSG:4326", shape)
    assert (c[:, 5] == walk.COVER.index("water")).all()  # the river: a connected line of cells
    assert c[8, 1] == walk.COVER.index("wood") and c[0, 0] == ways.UNSET
    f = ways.fill(c, np.full(shape, walk.COVER.index("rock"), np.uint8))
    assert f[0, 0] == walk.COVER.index("rock") and f[8, 1] == walk.COVER.index("wood")
    assert ways.fill(np.full(shape, ways.UNSET, np.uint8)).max() == 0


def test_walk_levels():
    # a 1 x 15 strip, a 100 m gorge (cells 5..9) and a mountain (not tested at once): bridge and tunnel
    W = 15
    gorge = np.zeros((3, W), np.float32)
    gorge[:, 5:10] = -80.0  # the floor, 80 m down: the walls are 8 slopes, far above the limit
    lay = _layers(3, W, gorge, trail=np.zeros((3, W), np.uint8))
    lay["trail"][1, :5] = 1
    lay["trail"][1, 10:] = 1
    flat = dijkstra(walk.graph(lay, 10.0), indices=1 * W + 0)
    assert flat[1 * W + 14] == np.inf  # no way across at level 0
    lay["levels"] = [{"cells": list(range(1 * W + 4, 1 * W + 11)), "level": 1, "grade": 1}]
    G = walk.graph(lay, 10.0)
    t = dijkstra(G, indices=1 * W + 0)[1 * W + 14]
    assert np.isclose(t, 14 * 10 / walk.Profile.get("hiker").flat_speed, rtol=0.01)  # the deck is flat: the gorge costs nothing
    cell, level = walk.level_nodes(lay)
    assert G.shape[0] == 3 * W + 7 and len(cell) == 7 and (level == 1).all()
    # a hiker cannot use a T5 deck; the node ids stay the same
    lay["levels"][0]["grade"] = 5
    assert walk.graph(lay, 10.0).shape[0] == 3 * W + 7
    assert dijkstra(walk.graph(lay, 10.0), indices=1 * W + 0)[1 * W + 14] == np.inf
    # a tunnel under a mountain: the way is flat between its portals, the mountain does not count
    mount = np.zeros((3, W), np.float32)
    mount[:, 5:10] = 300.0
    lay = _layers(3, W, mount, trail=np.zeros((3, W), np.uint8))
    lay["levels"] = [{"cells": list(range(1 * W + 4, 1 * W + 11)), "level": -1, "grade": 1}]
    lay["trail"][1, :5] = 1
    lay["trail"][1, 10:] = 1
    assert np.isclose(dijkstra(walk.graph(lay, 10.0), indices=1 * W)[1 * W + 14], 14 * 10 / walk.Profile.get("hiker").flat_speed, rtol=0.01)


def test_ways_levels():
    bounds, shape = (11.0, 46.0, 11.001, 46.001), (10, 10)
    els = _els()
    lv, ids = ways.levels(els, bounds, "EPSG:4326", shape)
    assert [x["level"] for x in lv] == [-1] and ids == {101}  # the tunnel, row 1, west to east
    assert len(lv[0]["cells"]) == 10 and set(lv[0]["cells"] // 10) == {1}
    els[-4]["tags"] = {"highway": "path", "bridge": "yes"}  # way 100 becomes a bridge, on the ground until levels()
    lv, ids = ways.levels(els, bounds, "EPSG:4326", shape)
    assert sorted(x["level"] for x in lv) == [-1, 1] and ids == {100, 101}
    assert ways.trail_grade(els, bounds, "EPSG:4326", shape, ids).max() == 0


def test_sarenv_colors_match_page():
    """The SAREnv tiles (mapengine.sar.COLORS) and the page's legend (catalog.js SARENV) use the same colours."""
    import re
    from pathlib import Path
    from mapengine import sar
    js = (Path(__file__).parents[2] / "js" / "catalog.js").read_text()
    block = js[js.index("const SARENV = {"):js.index("};", js.index("const SARENV = {"))]
    assert dict(re.findall(r'(\w+): "(#[0-9a-f]{6})"', block)) == sar.COLORS


def test_easiest_fans():
    """sar.easiest_field: no fan on flat, even ground (every way is alike); one fan down (east) a gentle 5 % slope
    falling east; two near north and south (the traverse) across a steep 40 % one, more likely (p) than the gentle
    one; four alike along a trail crossing; one trail most likely of all; none on a lake."""
    import numpy as np
    from mapengine import sar
    H = W = 32
    cell, one = 7.0, np.ones((H, W), bool)
    plane = lambda s: (-s * cell * np.arange(W))[None, :].repeat(H, 0).astype(np.float32)
    mid = lambda f: [np.degrees(np.angle(np.exp(1j * a).mean())) for a, _, _ in f]  # each fan's mean direction
    pmax = lambda f: max(p.max() for _, _, p in f)
    assert not sar.easiest_field({"elev": plane(0), "passable": one}, cell)
    gentle = sar.easiest_field({"elev": plane(0.05), "passable": one}, cell)[3, 3]
    assert len(gentle) == 1 and abs(mid(gentle)[0]) < 5  # east: x = column
    steep = sar.easiest_field({"elev": plane(0.4), "passable": one}, cell)[3, 3]
    assert len(steep) == 2 and all(70 < abs(m) < 95 for m in mid(steep))  # rows: south +, north -
    assert pmax(steep) > pmax(gentle) > 1.1
    trail = np.zeros((H, W), np.uint8)
    trail[13, :] = trail[:, 13] = 1
    cross = sar.easiest_field({"elev": plane(0), "passable": one, "trail": trail}, cell)[3, 3]
    assert len(cross) == 4 and np.ptp([v.mean() for _, v, _ in cross]) < 1e-6  # the four ways alike
    trail[:, 13] = 0
    single = sar.easiest_field({"elev": plane(0), "passable": one, "trail": trail}, cell)[3, 3]
    assert len(single) == 2 and pmax(single) > pmax(cross) and pmax(single) > pmax(steep)
    lake = one.copy()
    lake[8:24, 8:24] = False
    assert not any(b in sar.easiest_field({"elev": plane(0.05), "passable": lake}, cell) for b in [(3, 3), (4, 4)])


def test_easiest_has_no_seams():
    """A block's fans depend on the ground around it only: the fans of a crop (whole blocks off) are those of the
    whole grid, inside a 1-block margin; and every call gives the same (no random numbers)."""
    import numpy as np
    from mapengine import sar
    H = W = 48
    cell, k, o = 7.0, sar.BLOCK, 2  # o: blocks off
    yy, xx = np.mgrid[:H, :W]
    trail = np.zeros((H, W), np.uint8)
    trail[20, :] = 2
    layers = {"elev": (30 * np.sin(xx / 7) + 20 * np.cos(yy / 5) + 0.3 * xx * yy / 10).astype(np.float32),
              "passable": np.ones((H, W), bool), "trail": trail}
    same = lambda a, b: a.keys() == b.keys() and all(
        len(a[x]) == len(b[x]) and all(np.allclose(p, q) for f, g in zip(a[x], b[x]) for p, q in zip(f, g)) for x in a)
    whole = sar.easiest_field(layers, cell)
    assert whole and same(whole, sar.easiest_field(layers, cell))
    crop = sar.easiest_field({n: a[o * k:, o * k:] for n, a in layers.items()}, cell)
    inner = lambda f, lo, hi: {b: x for b, x in f.items() if lo <= min(b) and max(b) < hi}
    n = H // k
    assert same(inner(whole, o + 1, n - 1), {(i + o, j + o): x for (i, j), x in inner(crop, 1, n - o - 1).items()})


def test_victims_table():
    """One victims table (walk_tables.json): each names a walk profile that exists; the agents' parameters are
    complete where present; the overlay takes any of them."""
    from mapengine import walk
    assert {"hiker", "dementia", "climber"} <= walk.VICTIMS.keys()
    for v in walk.VICTIMS.values():
        assert v["profile"] in walk.TABLES["profiles"]
        if "agents" in v:
            assert v["agents"].keys() == {"mix", "persist", "focus", "uphill", "min_h", "pace"}
            assert abs(sum(v["agents"]["mix"]) - 1) < 1e-6


def test_category_buffers():
    """sar.categories: a road's 15 m buffer is the cells whose centre is within 15 m (7 cells across at 5 m cells);
    a trail has the same buffer; a cell near both a stream and a trail takes the nearest one, a trail cell stays "linear"."""
    import numpy as np
    from mapengine import sar, ways
    cell, n, d = 5.0, 60, 0.0001  # d: degrees a cell (the buffers use `cell` metres)
    bounds, shape = (11.0, 46.0, 11.0 + n * d, 46.0 + n * d), (n, n)
    line = lambda a, b: [(11.0 + a[0] * d, 46.0 + a[1] * d), (11.0 + b[0] * d, 46.0 + b[1] * d)]
    pts = line((0, 30.5), (n, 30.5)) + line((10.5, 0), (10.5, n)) + line((12.5, 0), (12.5, n))  # road, stream, trail
    tags = [{"highway": "residential"}, {"waterway": "stream"}, {"highway": "path"}]
    els = [{"type": "node", "id": i, "lon": lon, "lat": lat} for i, (lon, lat) in enumerate(pts)]
    els += [{"type": "way", "id": 100 + k, "nodes": [2 * k, 2 * k + 1], "tags": t} for k, t in enumerate(tags)]
    cat = sar.categories(np.zeros(shape, np.uint8), els, bounds, "EPSG:4326", shape, cell)
    assert (cat[:, 45] == sar.CATEGORIES.index("road")).sum() == 7
    trail = ways.mask(els, bounds, "EPSG:4326", shape, lambda t: t.get("highway") == "path")
    assert trail.any() and (cat[trail] == sar.CATEGORIES.index("linear")).all()
    assert cat[5, 8] == sar.CATEGORIES.index("drainage") and cat[5, 15] == sar.CATEGORIES.index("linear")


def test_categories_follow_koester():
    """Koester's definitions (p. 85): shrubland is brush (scrub is the dry domain's word), built-up land is road
    (pavement), a building is structure."""
    import numpy as np
    from mapengine import sar, walk
    cover = np.array([[walk.COVER.index("scrub"), walk.COVER.index("built")]], np.uint8)
    assert [sar.CATEGORIES[c] for c in sar.categories(cover, None, None, None, cover.shape, 10.0)[0]] == ["brush", "road"]


def test_easiest_legend_matches_page():
    """The walk tiles' colours (mapengine.sar.SPEED_STOPS) and the page's legend (catalog.js SPEED_LEGEND) agree."""
    import re
    from pathlib import Path
    from mapengine import sar
    js = (Path(__file__).parents[2] / "js" / "catalog.js").read_text()
    js = js[js.index("const SPEED_LEGEND"):]
    stops = re.search(r"stops: (\[\[.*?\]\])\}", js)[1]
    assert [(float(a), b) for a, b in re.findall(r'\[([\d.]+), "(#[0-9a-f]{6})"\]', stops)] == [(float(a), b) for a, b in sar.SPEED_STOPS]


def test_cliff_is_a_barrier_except_on_a_trail():
    """A cliff blocks the cells it touches, unless a trail is there."""
    import numpy as np
    from mapengine import ways
    nodes = [{"type": "node", "id": i, "lon": 11.0 + i * 0.001, "lat": 46.0} for i in range(3)]
    els = nodes + [{"type": "way", "id": 9, "nodes": [0, 1, 2], "tags": {"natural": "cliff"}}]
    bounds, shape = (10.999, 45.999, 11.003, 46.001), (4, 8)
    m = ways.cliffs(els, bounds, "EPSG:4326", shape)
    assert m.any() and not m.all()
    trail = np.zeros(shape, np.uint8)
    trail[:, 3] = 2
    assert not (ways.cliffs(els, bounds, "EPSG:4326", shape, trail)[:, 3]).any()


def test_impassable():
    """impassable(): water, and a slope past the limit off the trails (not on a trail); no fan on blocks of it."""
    import numpy as np
    from mapengine import sar, walk
    H, W, cell = 24, 48, 10.0
    elev = (-0.05 * cell * np.arange(W))[None, :].repeat(H, 0).astype(np.float32)
    elev[:, 30:] += 2.0 * cell * np.arange(W - 30)  # a 200 % wall to the east
    passable = np.ones((H, W), bool)
    passable[:, 8:12] = False  # a river across, one block wide
    trail = np.zeros((H, W), np.uint8)
    trail[5, 30:] = 1
    layers = {"elev": elev, "passable": passable, "trail": trail}
    b = walk.impassable(layers, cell)
    assert b[:, 10].all() and b[12, 35] and not b[5, 35] and not b[12, 5]
    fans = sar.easiest_field(layers, cell)
    assert not any(j == 2 or (j >= 8 and i != 1) for i, j in fans)  # the river's blocks; the wall but the trail's row


def test_walk_time(monkeypatch):
    # On a fake ground (a plane rising 20 % to the east, a wall north of the pin) walk_time answers the page's
    # format: the pin at the window centre, uphill slower than downhill, "to" the reverse trip, a wall not crossed.
    def ground(bounds, crs, shape, cell, first=None):
        H, W = shape
        elev = np.broadcast_to(np.arange(W, dtype=np.float32) * cell * 0.2, shape).copy()
        passable = np.ones(shape, bool)
        passable[H // 2 - 5, :] = False
        return {"elev": elev, "passable": passable, "cover": np.zeros(shape, np.uint8),
                "trail": np.zeros(shape, np.uint8), "levels": []}, [], set()
    monkeypatch.setattr(sar, "ground", ground)
    sar._walk_ground.cache_clear(), sar.walk_time.cache_clear()
    px, py = 2 ** 12 * 256 // 2 + 32, 2 ** 12 * 256 // 2 + 32  # a snapped window's centre: the wall is 5 px north
    out = {}
    for to in (False, True):
        b = sar.walk_time(px, py, to)
        W, px0, py0, _ = np.frombuffer(b[:16], "<i4")
        out[to] = np.frombuffer(b[16:], "<u2").reshape(W, W).astype(float)
        assert (px0, py0) == (px - W // 2, py - W // 2) and out[to][W // 2, W // 2] == 0
    c = W // 2
    t = out[False]
    assert t[c, c + 20] > t[c, c - 20] > 0  # east is uphill
    assert np.isclose(out[True][c, c + 20], t[c, c - 20], rtol=0.05)  # to the pin from the east: downhill
    assert (t[:c - 5] == 65535).all() and (t[c + 1:] < 65535).any()  # the wall stops it; 2 h ends it
    sar._walk_ground.cache_clear(), sar.walk_time.cache_clear()


def test_step_axis_and_lic():
    n, cell = 40, 13.0
    one = np.ones((n, n), bool)
    axis = {}
    for slope in (0.0, 0.4):
        elev = np.broadcast_to(-slope * cell * np.arange(n, dtype=np.float32), (n, n)).copy()
        V, S, _ = sar._speeds({"elev": elev, "passable": one}, cell, "hiker", 1)
        axis[slope] = walk.step_axis(V, S)
    theta, coh, v = axis[0.4]
    assert abs(abs(theta[20, 20]) - np.pi / 2) < 0.05 and coh[20, 20] > 0.9  # the contour (N-S), clearly
    assert axis[0.0][1][20, 20] < 0.05 and axis[0.0][2][20, 20] > 0  # flat: no axis, but walkable
    gy, gx = np.mgrid[:n, :n]
    mean, _ = sar.lic(theta, coh, sar._noise(gx, gy))
    d = mean - mean.mean()
    along, across = (d[1:, :] * d[:-1, :]).mean(), (d[:, 1:] * d[:, :-1]).mean()
    assert along > 3 * abs(across)  # streaks run along the axis
    assert np.array_equal(sar._noise(gx + 5, gy)[:, :-5], sar._noise(gx, gy)[:, 5:])  # global: tiles agree


def test_speed_at():
    # On a plane rising 10 % to the east (x = column): east is Tobler's 10 % uphill, west the downhill, north between
    # its two steps (flat); a heading whose two steps are missing is blocked (0), one missing takes the other.
    n, cell = 9, 10.0
    elev = np.broadcast_to(np.arange(n, dtype=np.float32) * cell * 0.1, (n, n)).copy()
    V, _ = walk.step_speeds(walk.graph(_layers(n, n, elev), cell), (n, n), cell, 1)
    up, down, north = (walk.speed_at(V, a)[4, 4] for a in (0.0, np.pi, -np.pi / 2))
    assert np.isclose(up, walk.tobler(0.1), rtol=1e-3) and down > up and np.isclose(north, walk.tobler(0.0), rtol=1e-3)
    one = V.copy()
    one[..., walk.NEIGHBOURS.index((0, 1))] = 0  # the east step gone: east takes the next open step (the knight's)
    assert np.isclose(walk.speed_at(one, 0.0)[4, 4], V[4, 4, walk.NEIGHBOURS.index((-1, 2))])
    one[...] = 0
    assert walk.speed_at(one, 0.0)[4, 4] == 0


def test_convergent_drainage():
    """Jacobs' convergence index: positive in a valley, negative on a ridge, 0 on a plane; the valley floor of a
    landscape is painted drainage (the top 5 % of its circle), the water stays water."""
    n = 80
    c = np.abs(np.arange(n) - n // 2)[None, :].repeat(n, 0) * 10.0  # a V valley along the middle column, 10 m cells
    t = sar.convergence(c ** 1.5 / 10, 10.0)
    assert t[40, 40] > 0.25 and abs(t[40, 10]) < 0.01  # the floor; the flank far from it is nearly a plane
    assert np.isclose(sar.convergence(-c ** 1.5 / 10, 10.0)[40, 40], -t[40, 40])  # a ridge: the opposite
    assert np.allclose(sar.convergence(np.arange(n)[:, None].repeat(n, 1) * 3.0, 10.0)[5:-5, 5:-5], 0)
    cover = np.zeros((n, n), np.uint8)
    cover[:5] = walk.COVER.index("water")
    cat = sar.categories(cover, None, None, None, (n, n), 10.0, conv_rank=sar.rank(sar.convergence(c ** 1.5 / 10, 10.0), 10.0))
    assert cat[40, 40] == sar.CATEGORIES.index("drainage") and cat[40, 10] != cat[40, 40]
    assert (cat[:5] == sar.CATEGORIES.index("water")).all()


def test_terrain_ranks_whole_circle(monkeypatch):
    """terrain_ranks() reads the DEM past the grid: on a tilted plane every cell, at the edge too, has half of its
    circle lower (rank 0.5) and no convergence; without the margin an edge cell would not."""
    def plane(bounds, crs, shape, cell, lidar=False):  # rises to the east, from the bounds: no network
        return np.linspace(bounds[0], bounds[2], shape[1], dtype=np.float32)[None, :].repeat(shape[0], 0) * 0.3
    monkeypatch.setattr(sar, "dem", plane)
    er, cr = sar.terrain_ranks((0.0, 0.0, 600.0, 400.0), "EPSG:32632", (20, 30), 20.0)
    assert er.shape == cr.shape == (20, 30) and np.allclose(er, 0.5, atol=0.02) and np.allclose(cr, 0.5, atol=0.02)
    assert sar.rank(plane((0.0, 0.0, 600.0, 400.0), None, (20, 30), 20.0), 20.0)[10, 0] < 0.1  # no margin: a false low
