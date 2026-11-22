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

import json
import urllib.parse
from unittest import mock

import pytest

KEYS = ["natural", "highway"]


class _Resp:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode()

    def read(self):
        return self.body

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
