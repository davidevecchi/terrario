import json

from mapengine.osm import parse_opl

from backend import osm_local

# Bbox is lon 11.0-11.025, lat 46.0-46.025. The power line's pylons sit outside it on both
# sides (one ~3 km span), so only the geometric span index can find it.
OPL = """\
n1 Tnatural=tree x11.01 y46.01
n10 T x10.99 y46.012
n11 T x11.03 y46.012
w6 Tpower=line Nn10,n11
"""


def test_long_spans_are_added_by_geometry(tmp_path, monkeypatch):
    spans = tmp_path / "spans.json"
    spans.write_text(json.dumps(osm_local._long_span_ways(parse_opl(OPL))))
    monkeypatch.setattr(osm_local, "_spans_path", lambda region: spans)
    osm_local._spans.cache_clear()

    elements = [e for e in parse_opl(OPL) if e["id"] == 1]  # what a node-based extract returns
    osm_local.add_long_spans(elements, ["region"], (46.0, 11.0, 46.025, 11.025))
    els = {(e["type"], e["id"]): e for e in elements}
    assert els[("way", 6)]["tags"] == {"power": "line"}
    assert {("node", 10), ("node", 11)} <= els.keys()  # with its pylons

    osm_local.add_long_spans(elements, ["region"], (46.0, 11.0, 46.025, 11.025))
    assert len(elements) == len(els)  # already present: not added twice
    osm_local._spans.cache_clear()
