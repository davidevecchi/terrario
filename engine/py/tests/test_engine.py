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
