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
        for path in ("/dem/12/2176/1460.webp", "/dem/16/1/1.webp?surface=xyz"):  # too low a zoom; bad surface
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(base + path)
            assert err.value.code == 404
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
