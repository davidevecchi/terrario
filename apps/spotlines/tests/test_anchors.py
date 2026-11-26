"""backend/anchors.py on a synthetic 30 m cliff (no network)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from backend.anchors import Grid, _sector
from backend.anchors import analyse as _analyse_raw


def _analyse(*a, reach=None, **k):
    """analyse without the reach limit by default: the synthetic terrains have no paths."""
    return _analyse_raw(*a, reach=reach, **k)


def analyse(*a, **k):
    """The anchors only (analyse returns (anchors, heat))."""
    return _analyse(*a, **k)[0]

X0, YTOP, N = 665_000.0, 5_103_120.0, 120
INNER = (X0 + 20, YTOP - 100, X0 + 100, YTOP - 20)
RIM = X0 + 60  # plateau (130 m) west of it, valley (100 m) east


def _terrain():
    grid = Grid(X0, YTOP, N, N)
    xs = X0 + np.arange(N) + 0.5
    z = np.tile(np.where(xs < RIM, 130.0, 100.0), (N, 1)).astype(np.float32)
    return grid, z, np.ones((N, N), bool), np.full((N, N), -1, np.int16)


CLIFF = ({"cliff", "rock"}, {"natural": "cliff"},
         LineString([(RIM - 0.5, YTOP - 110), (RIM - 0.5, YTOP - 10)]), "way/1")  # heading north: drop on the right (east)


def test_cliff_rim_anchors_face_the_drop():
    grid, z, lidar, lu = _terrain()
    found = analyse(grid, INNER, z, lidar, [CLIFF], lu, h_max=1.5, d=15, w=10)
    assert found
    assert {a["anchor_type"] for a in found} <= {"cliff", "rock_surface"}
    for a in found:
        assert RIM - 10 < a["x"] < RIM, a          # on the plateau, near the rim
        lo, hi = a["sector_deg"]
        assert lo < 90 < hi, a                     # facing east
        assert a["max_drop_m"] >= 15
        assert "osm_cliff_direction_differs" not in a["info"]


def test_flat_ground_has_no_anchors():
    grid, _, lidar, lu = _terrain()
    z = np.full((N, N), 100.0, np.float32)
    assert analyse(grid, INNER, z, lidar, [CLIFF], lu) == []


def test_forest_adds_no_height_while_the_estimate_is_off():
    """S is the DTM: forest below the cliff does not raise it, the rim still faces east."""
    grid, z, lidar, lu = _terrain()
    forest = ({"forest"}, {"landuse": "forest"},
              Polygon([(RIM, YTOP - 120), (X0 + 120, YTOP - 120), (X0 + 120, YTOP), (RIM, YTOP)]), "way/2")
    found = analyse(grid, INNER, z, lidar, [CLIFF, forest], lu)
    assert any(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in found)


def test_tree_anchor_at_the_rim():
    grid, z, lidar, lu = _terrain()
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - 2, YTOP - 60), "node/3")
    found = analyse(grid, INNER, z, lidar, [tree], lu)
    assert any(a["anchor_type"] == "tree" and a["h_a"] == 2.0 for a in found)


def test_heat_shows_near_misses():
    """D = 35 m on a 30 m cliff: no anchor, but the rim glows (drop 30 of 35)."""
    grid, z, lidar, lu = _terrain()
    found, heat = _analyse(grid, INNER, z, lidar, [CLIFF], lu, h_max=2, d=35, w=10)
    assert found == []
    assert 0.5 < heat.max() < 1
    found, heat = _analyse(grid, INNER, z, lidar, [CLIFF], lu, h_max=2, d=15, w=10)
    assert found and heat.max() == 1
    assert heat[:, int(RIM - X0) + 5:].max() == 0  # the valley floor has no drop


def test_cached_march_gives_the_same_result_for_any_d_and_sling_max():
    """One prepare() for D >= 5 m and sling max <= 5 m, evaluated for several D and
    sling max, equals a march prepared for exactly those values."""
    from backend.anchors import evaluate, prepare
    grid, z, lidar, lu = _terrain()
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - 2, YTOP - 60), "node/3")
    feats = [CLIFF, tree]
    cached = prepare(grid, INNER, z, lidar, feats, lu, w=10)
    for d, h in ((15, 2), (25, 0), (8, 5), (31, 1)):
        exact = prepare(grid, INNER, z, lidar, feats, lu, w=10, h_cap=h, d_min=d)
        a1, h1 = evaluate(cached, d, h, reach=None)
        a2, h2 = evaluate(exact, d, h, reach=None)
        assert a1 == a2 and np.array_equal(h1, h2), (d, h)


def test_colorize():
    from backend.anchors import colorize
    rgba = colorize(np.array([[0.0, 0.5, 1.0]], np.float32))
    assert rgba[0, 0, 3] == 0 and tuple(rgba[0, 1, :3]) == (250, 204, 21) and tuple(rgba[0, 2, :3]) == (22, 163, 74)


def test_sector_wraps_around_north():
    ok = np.zeros(32, bool)
    ok[[30, 31, 0, 1]] = True
    assert _sector(ok) == (30, 4)
    assert _sector(np.ones(32, bool)) == (0, 32)


def test_park_line_blockers_count_only_within_d_below_the_rig_point():
    """A fence in the valley 3 m out, 30 m below the rim: deeper than D = 15 m, the
    line passes high over it, so anchors still face east. A fence on the plateau
    2.5 m back from the rim (no depth): no anchor behind it faces east."""
    grid, z, lidar, lu = _terrain()
    east = lambda found: [a for a in found if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    valley = (LineString([(RIM + 3, YTOP - 110), (RIM + 3, YTOP - 10)]).buffer(0.1), True, True, "way/9")
    rim = (LineString([(RIM - 2.5, YTOP - 110), (RIM - 2.5, YTOP - 10)]).buffer(0.1), True, True, "way/9")
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[]))
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[valley], d=15))
    assert not east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[valley], d=31, h_max=2) or [])
    assert any(a["x"] < RIM - 2.5 for a in east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[])))
    assert all(a["x"] > RIM - 2.5 for a in east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[rim])))


def test_park_line_stub_skips_the_anchors_own_trunk():
    grid, z, lidar, lu = _terrain()
    at = Point(RIM - 2, YTOP - 60)
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, at, "node/3")
    own = [(at.buffer(0.6), True, True, "node/3")]
    other = [(at.buffer(0.6), True, True, "node/8")]
    trees = lambda legacy: [a for a in analyse(grid, INNER, z, lidar, [tree], lu, legacy=legacy)
                            if a["anchor_type"] == "tree"]
    assert trees(own)
    assert not trees(other)


def test_legacy_blockers_leave_out_rock_tags():
    from backend.anchors import legacy_blockers
    nodes = [{"type": "node", "id": i, "lat": 46.07 + dy, "lon": 11.15 + dx}
             for i, (dx, dy) in enumerate([(0, 0), (0.001, 0), (0.001, 0.001), (0, 0.001)], 1)]
    ring = [1, 2, 3, 4, 1]
    els = nodes + [
        {"type": "way", "id": 10, "nodes": ring, "tags": {"natural": "bare_rock"}},
        {"type": "way", "id": 11, "nodes": [1, 2], "tags": {"barrier": "fence"}},
        {"type": "way", "id": 12, "nodes": ring, "tags": {"geological": "outcrop"}},
    ]
    assert [k for *_, k in legacy_blockers(els, 46.07)] == ["way/11"]


def test_poles_are_not_anchors():
    from backend.anchors import TYPES, roles
    for tags in ({"highway": "street_lamp"}, {"man_made": "flagpole"}, {"man_made": "mast"}, {"aerialway": "pylon"}):
        assert not roles(tags) & set(TYPES), tags
    assert "structure" in roles({"man_made": "mast"})


def test_guard_rail_anchors_every_3_m():
    grid, z, lidar, lu = _terrain()
    rail = ({"guard_rail"}, {"barrier": "guard_rail"},
            LineString([(RIM - 1, YTOP - 30), (RIM - 1, YTOP - 90)]), "way/5")
    found = [a for a in analyse(grid, INNER, z, lidar, [rail], lu) if a["anchor_type"] == "guard_rail"]
    assert len(found) >= 10  # 60 m of rail; thinning keeps one per 5 m cell
    assert all(abs(a["x"] - (RIM - 1)) < 1e-6 and "road_at_anchor" in a["warnings"] for a in found)


def _gorge(floor=100.0, east=130.0):
    """Plateau (130 m) west of RIM, gorge floor from RIM to RIM + 25 m, plateau east."""
    grid = Grid(X0, YTOP, N, N)
    xs = X0 + np.arange(N) + 0.5
    row = np.where(xs < RIM, 130.0, np.where(xs < RIM + 25, floor, east))
    z = np.tile(row, (N, 1)).astype(np.float32)
    cliffs = [CLIFF, ({"cliff", "rock"}, {"natural": "cliff"},  # heading south: drop on the right (west)
                      LineString([(RIM + 25.5, YTOP - 10), (RIM + 25.5, YTOP - 110)]), "way/2")]
    return grid, z, np.ones((N, N), bool), np.full((N, N), -1, np.int16), cliffs


def _pairs(z_floor=100.0, east=130.0, angles=(0, 90)):
    from backend.anchors import find_pairs
    grid, z, lidar, lu, cliffs = _gorge(z_floor, east)
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu, h_max=2, d=15, w=10)
    return found, find_pairs(grid, z, found, 15, 10, (25, 60), angles)


def test_pairs_cross_the_gorge():
    found, pairs = _pairs()
    assert pairs
    for i, j, length, angle, clear in pairs:
        west, east = sorted([found[i]["x"], found[j]["x"]])
        assert west < RIM and east > RIM + 25  # one on each rim
        assert 25 <= length <= 60 and clear >= 15


def test_a_ridge_in_the_gorge_stops_the_lines():
    """Floor at 120 m: the line (130 m) is only 10 m above it, D = 15 m."""
    _, pairs = _pairs(z_floor=120.0)
    assert pairs == []


def test_pair_angle_filter():
    """East rim 10 m higher: the lines (25-60 m) rise 9.5-22°."""
    assert _pairs(east=140.0)[1]
    assert _pairs(east=140.0, angles=(0, 9))[1] == []
    assert all(g >= 15 for *_, g, _ in _pairs(east=140.0, angles=(15, 90))[1])


def test_mid_wall_rock_is_a_rock_wall_anchor():
    """A 60 m wall at 76° (4 m out per 15 m down): points in the face, with no
    walkable ground within 3 m, are rock_wall anchors facing out."""
    grid = Grid(X0, YTOP, N, N)
    xs = X0 + np.arange(N) + 0.5
    face = np.clip((xs - RIM) / 16, 0, 1)  # 0 at the top edge, 1 at the foot, 16 m out
    z = np.tile(160.0 - 60.0 * face, (N, 1)).astype(np.float32)
    rock = ({"rock"}, {"natural": "bare_rock"}, Polygon([(RIM - 5, YTOP - 120), (RIM + 20, YTOP - 120),
                                                         (RIM + 20, YTOP), (RIM - 5, YTOP)]), "way/7")
    found = analyse(grid, INNER, z, np.ones((N, N), bool), [rock], np.full((N, N), -1, np.int16), d=15, w=10)
    walls = [a for a in found if a["anchor_type"] == "rock_wall"]
    assert walls and all(RIM < a["x"] < RIM + 16 for a in walls)  # in the face, not on top
    assert all(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in walls)


def test_thin_pairs_one_line_per_anchor():
    from backend.anchors import thin_pairs
    found = [{"score": s} for s in (0.9, 0.8, 0.5, 0.4)]
    pairs = [(0, 1, 30, 0, 20), (0, 2, 30, 0, 20), (1, 3, 30, 0, 20), (2, 3, 30, 0, 25), (2, 3, 30, 0, 18)]
    kept = thin_pairs(pairs, found)
    assert kept == [(0, 1, 30, 0, 20), (2, 3, 30, 0, 25)]  # best first; the better clearance breaks the tie
    ends = [i for p in kept for i in p[:2]]
    assert len(ends) == len(set(ends))
    # on the gorge: every anchor in at most one line
    from backend.anchors import find_pairs
    grid, z, lidar, lu, cliffs = _gorge()
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu, h_max=2, d=15, w=10)
    kept = thin_pairs(find_pairs(grid, z, found, 15, 10, (25, 60)), found)
    ends = [i for p in kept for i in p[:2]]
    assert kept and len(ends) == len(set(ends))


def test_prepared_tile_survives_the_disk_cache():
    """What _prepare_tile writes (gzip pickle) evaluates exactly as the original."""
    import gzip, io, pickle
    from backend.anchors import evaluate, prepare
    grid, z, lidar, lu = _terrain()
    k = prepare(grid, INNER, z, lidar, [CLIFF], lu, w=10)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=1) as f:
        pickle.dump(k, f, protocol=5)
    k2 = pickle.load(gzip.GzipFile(fileobj=io.BytesIO(buf.getvalue())))
    for d, h in ((15, 2), (25, 0)):
        a1, h1 = evaluate(k, d, h, reach=None)
        a2, h2 = evaluate(k2, d, h, reach=None)
        assert a1 == a2 and np.array_equal(h1, h2)


def test_warm_order_nearest_first():
    from backend.anchors import warm_order
    keys = warm_order(1001, 1001, 1499, 1499, margin=490)  # one tile, one ring around it
    assert keys[0] == (2, 2) and len(keys) == 9 and set(keys) == {(x, y) for x in (1, 2, 3) for y in (1, 2, 3)}



def test_reach_filter_distance_and_height_to_the_nearest_path():
    """Rim anchors at 130 m. A path on the plateau: kept. No path: out. A path
    1.2 km away (past the grid, height unknown): out. A path in a valley 110 m
    lower, next to the cliff: out (only the height decides there)."""
    grid, z, lidar, lu = _terrain()
    on_plateau = ({"access"}, {"highway": "path"}, LineString([(RIM - 8, YTOP - 110), (RIM - 8, YTOP - 10)]), "way/20")
    far = ({"access"}, {"highway": "path"}, LineString([(RIM - 1200, YTOP - 110), (RIM - 1200, YTOP - 10)]), "way/21")
    found = lambda feats, z=z: _analyse_raw(grid, INNER, z, lidar, [CLIFF] + feats, lu)[0]
    assert found([on_plateau])
    assert found([]) == []
    assert found([far]) == []
    z2 = z.copy()
    z2[:, int(RIM - X0):] = 20.0   # a 110 m cliff, the path at its foot
    in_valley = ({"access"}, {"highway": "path"}, LineString([(RIM + 20, YTOP - 110), (RIM + 20, YTOP - 10)]), "way/22")
    assert found([in_valley], z2) == []
    assert found([on_plateau], z2)



def test_thin_keeps_the_best_within_the_radius():
    from backend.anchors import thin
    xs = np.array([0.0, 1.5, 3.0, 10.0]); ys = np.zeros(4)
    assert thin(xs, ys, [1, 0, 2, 3], 2.0) == [1, 3]       # 1 suppresses 0 and 2 (both 1.5 m away)
    assert thin(xs, ys, [0, 1, 2, 3], 2.0) == [0, 2, 3]    # 0 then 2 (3 m from 0), 1 is 1.5 m from 0
    assert thin(xs, ys, [3, 2, 1, 0], 0) == [3, 2, 1, 0]


def test_fingerprint_follows_the_analysis():
    import backend.anchors as A
    fp = A.fingerprint()
    assert fp == A.fingerprint() and len(fp) == 10
    old = A.STEEP_DEG
    try:
        A.STEEP_DEG = old + 1
        assert A.fingerprint() != fp
    finally:
        A.STEEP_DEG = old
    assert A.fingerprint() == fp


def test_dsm_canopy_below_the_cliff_reduces_the_drop():
    """S = DSM: 25 m trees on the valley floor; the surface at W is the tree tops,
    so straight out the drop is 5 m < D: no anchor faces east. With S = DTM it does."""
    grid, z, lidar, lu = _terrain()
    S = z.copy()
    S[:, int(RIM - X0) + 3:] += 25.0
    east = lambda found: [a for a in found if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu))
    assert not east(analyse(grid, INNER, z, lidar, [CLIFF], lu, S=S))


def test_dsm_own_crown_does_not_block_a_tree_anchor():
    """A tree at the rim with its 20 m crown in S (radius 2.5 m) still faces east.
    A crown 3-6 m out (beyond CROWN_R), on a tree in the valley whose top rises
    above the rig point (100 + 40 > 130 + 2), blocks it; one whose top stays
    below (100 + 20) does not."""
    grid, z, lidar, lu = _terrain()
    tx, ty = RIM - 2, YTOP - 60
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(tx, ty), "node/3")
    xs, ys = grid.xy(*np.indices(grid.shape))
    own = np.hypot(xs - tx, ys - ty) <= 2.5
    S = np.where(own, z + 20, z).astype(np.float32)
    trees = lambda S: [a for a in analyse(grid, INNER, z, lidar, [tree], lu, S=S) if a["anchor_type"] == "tree"]
    assert any(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in trees(S))
    other = np.hypot(xs - (tx + 4.5), ys - ty) <= 1.5
    S_low = np.where(own, z + 20, np.where(other, z + 20, z)).astype(np.float32)
    S_high = np.where(own, z + 20, np.where(other, z + 40, z)).astype(np.float32)
    assert any(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in trees(S_low))
    assert not any(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in trees(S_high))


def test_dsm_tile_is_dtm_until_its_sheets_are_in(monkeypatch, tmp_path):
    """A DSM tile with DSM sheets still to download: the DTM tile now, the DSM
    tile queued for the background worker; the DSM tile once the sheets are in."""
    from collections import OrderedDict
    from backend import anchors as A
    monkeypatch.setattr(A, "_tiles", OrderedDict())
    monkeypatch.setattr(A, "_tile_path", lambda key: tmp_path / "absent")
    monkeypatch.setattr(A, "_prepare_tile", lambda key: key)
    queued = []
    monkeypatch.setattr(A, "_dsm_later", queued.append)
    monkeypatch.setattr(A.areas, "covers_box", lambda *b: True)
    monkeypatch.setattr(A, "_dsm_ready", lambda tx, ty, pad=0: False)
    assert A.get_tile(1, 2, 10, 1, surface="dsm") == (1, 2, 10.0, 1.0, "dtm")
    assert queued == [(1, 2, 10.0, 1.0, "dsm")]
    monkeypatch.setattr(A, "_dsm_ready", lambda tx, ty, pad=0: True)
    assert A.get_tile(1, 2, 10, 1, surface="dsm") == (1, 2, 10.0, 1.0, "dsm")


def test_outside_the_chosen_areas_nothing_is_prepared(monkeypatch, tmp_path):
    """Outside the areas of "Download data…": cached tiles only. Inside: prepared.
    A self-crossing freehand ring keeps both lobes."""
    import math
    from collections import OrderedDict
    from backend import anchors as A, areas
    monkeypatch.setattr(areas, "PATH", tmp_path / "areas.json")
    monkeypatch.setattr(areas, "_areas", None)
    monkeypatch.setattr(A, "_tiles", OrderedDict())
    monkeypatch.setattr(A, "_tile_path", lambda key: tmp_path / "absent")
    monkeypatch.setattr(A, "_prepare_tile", lambda key: key)
    lon, lat = 11.15, 46.07
    ring = [(lon + 0.01 * math.cos(a), lat + 0.007 * math.sin(a)) for a in [i * math.pi / 16 for i in range(33)]]
    g = areas.to_utm(ring)
    x, y = g.centroid.x, g.centroid.y
    inside, outside = (int(x // 500), int(y // 500)), (int(x // 500) + 20, int(y // 500))
    assert A.get_tile(*inside, 10, 1, surface="dtm") is None      # no area yet
    areas.add(ring, 1.0)
    assert A.get_tile(*inside, 10, 1, surface="dtm") == (*inside, 10.0, 1.0, "dtm")
    assert A.get_tile(*outside, 10, 1, surface="dtm") is None
    monkeypatch.setattr(areas, "_areas", None)                    # read back from disk
    assert areas.covers_box(inside[0] * 500, inside[1] * 500, inside[0] * 500 + 500, inside[1] * 500 + 500)
    bow = [(lon, lat), (lon + .01, lat + .01), (lon + .01, lat), (lon, lat + .01)]
    sq = areas.to_utm([(lon, lat), (lon + .01, lat), (lon + .01, lat + .01), (lon, lat + .01)])
    assert abs(areas.to_utm(bow).area / sq.area - 0.5) < 0.02
