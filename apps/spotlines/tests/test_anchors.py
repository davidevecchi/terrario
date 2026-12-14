"""backend/anchors.py on a synthetic 30 m cliff (no network)."""
import sys, os, math
import pytest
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
    found = analyse(grid, INNER, z, lidar, [CLIFF], lu)
    assert found
    assert {a["anchor_type"] for a in found} <= {"cliff", "rock_surface"}
    for a in found:
        assert RIM - 8 < a["x"] < RIM, a           # on the plateau near the rim (the rock signal: 5 m round the OSM cliff)
        lo, hi = a["sector_deg"]
        assert lo < 90 < hi, a                     # facing east
        assert a["takeoff_m"] <= 10               # the allowed take-off: Unwalkable ends 10 m (FAIL_M)
        assert "osm_cliff_direction_differs" not in a["info"]


def test_takeoff_allows_an_anchor_set_back_from_the_rim():
    """A tree 12 m back from the rim takes off at 15 m (the level line is 1.5 m over the plateau up to
    the rim; bins end at 2, 5, 10, 15, 20, 25...): out with Unwalkable ends 10 m, in with 15 m, whatever the
    length range. One 20 m back takes off at 20 m: out with 15 m, in with 20 m."""
    grid, z, lidar, lu = _terrain()
    tree = lambda back: ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - back, YTOP - 60), "node/1")
    from backend.anchors import ISA_DEFAULT
    east = lambda back, lengths, fail_m: [
        a for a in analyse(grid, INNER, z, lidar, [tree(back)], lu, isa={**ISA_DEFAULT, "fail_m": fail_m}, lengths=lengths)
        if a["anchor_type"] == "tree" and a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    lengths = (100, 300)  # allow = min(Unwalkable ends, 0.5 L) with L = Unwalkable ends kept in the range
    assert east(12, lengths, 10) == []
    assert east(12, lengths, 15)[0]["takeoff_m"] == 15
    assert east(20, lengths, 15) == []
    assert east(20, lengths, 20)[0]["takeoff_m"] == 20
    assert east(12, (15, 50), 15) == []  # L = 15 m: 0.5 L = 7.5 m


def test_takeoff_bound_stays_finite_where_the_line_has_not_taken_off_yet():
    """A tree 20 m back from the rim, 15-50 m lines (x_end 16.2 m, `L` 32.5): eastward the line is still over the
    plateau at x_end, so no take-off (inf); find_pairs' lower bound is the last failing bin's start (15 m)."""
    from backend.anchors import ISA_DEFAULT, fall_rules, prepare, takeoff
    grid, z, lidar, lu = _terrain()
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - 20, YTOP - 60), "node/1")
    k_ = prepare(grid, INNER, z, lidar, [tree], lu, reach=None)
    i = next(n for n, c in enumerate(k_.cand) if c[2] == "tree")
    fall = fall_rules({**ISA_DEFAULT, "fail_m": 10}, (32.5, 32.5))
    assert np.isinf(takeoff(k_, fall)[i, 8]) and takeoff(k_, fall, bound=True)[i, 8] == 15  # direction 8 of 32: east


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
    assert any(a["anchor_type"] == "tree" and a["h_a"] == 1.5 for a in found)


def test_heat_shows_near_misses():
    from backend.anchors import ISA_DEFAULT
    """The rim passes (heat 1); cells set back past the allowed take-off glow less
    (under twice it); the valley floor has no take-off. A need above the 30 m cliff
    (16 m leash: 32 m + sag) leaves no anchor and no heat."""
    grid, z, lidar, lu = _terrain()
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - 12, YTOP - 60), "node/1")  # takes off at 15 m: 2 - 15 / 10
    found, heat = _analyse(grid, INNER, z, lidar, [CLIFF, tree], lu, isa={**ISA_DEFAULT, "fail_m": 10}, lengths=(100, 300))
    assert found and heat.max() == 1
    assert heat[60, int(RIM - 12 - X0)] == pytest.approx(2 - 15 / 10, abs=0.01)
    assert heat[:, int(RIM - X0) + 5:].max() == 0
    found, heat = _analyse(grid, INNER, z, lidar, [CLIFF], lu, isa={"leash_m": 16, "sag_pct": 3})
    assert found == [] and heat.max() == 0


def test_colorize():
    from backend.anchors import colorize
    rgba = colorize(np.array([[0.0, 0.5, 1.0]], np.float32))
    assert rgba[0, 0, 3] == 0 and tuple(rgba[0, 1, :3]) == (250, 204, 21) and tuple(rgba[0, 2, :3]) == (22, 163, 74)


def test_sector_wraps_around_north():
    ok = np.zeros(32, bool)
    ok[[30, 31, 0, 1]] = True
    assert _sector(ok) == (30, 4)
    assert _sector(np.ones(32, bool)) == (0, 32)


def test_park_line_blockers_count_only_where_the_fall_test_fails():
    """A fence in the valley 3 m out, 30 m below the rim: the line passes high over
    it (the fall test passes there), so anchors still face east. A fence on the
    plateau 2.5 m back from the rim, under the low line, blocks the cells behind it."""
    grid, z, lidar, lu = _terrain()
    east = lambda found: [a for a in found if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    valley = (LineString([(RIM + 3, YTOP - 110), (RIM + 3, YTOP - 10)]).buffer(0.1), True, True, "way/9")
    rim = (LineString([(RIM - 2.5, YTOP - 110), (RIM - 2.5, YTOP - 10)]).buffer(0.1), True, True, "way/9")
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[]))
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[valley]))
    passing = lambda legacy: (st := {}, analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=legacy, stats=st))[0]["takeoff"]
    assert sum(passing([rim]).values()) < sum(passing([]).values())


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


def test_osm_lines_give_a_candidate_per_2_m_block():
    """A 100 m OSM cliff gives one candidate per 2 m lattice block it crosses (50),
    as the rock cells. 60 m of guard rail: one point per 2 m block (2 x the corridor
    half-width), all on the rail."""
    from backend.anchors import prepare
    grid, z, lidar, lu = _terrain()
    assert prepare(grid, INNER, z, lidar, [CLIFF], lu, reach=None).stats["candidates"]["cliff"] == 50
    rail = ({"guard_rail"}, {"barrier": "guard_rail"},
            LineString([(RIM - 1, YTOP - 30), (RIM - 1, YTOP - 90)]), "way/5")
    found = [a for a in analyse(grid, INNER, z, lidar, [rail], lu) if a["anchor_type"] == "guard_rail"]
    assert len(found) >= 28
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


def _pairs(z_floor=100.0, east=130.0, angles=(0, 90), isa=None):
    """The gorge's lines; isa None: the UI's default fall rules (with no fall test a line along a plateau passes)."""
    from backend.anchors import ISA_DEFAULT, find_pairs
    isa = ISA_DEFAULT if isa is None else isa
    grid, z, lidar, lu, cliffs = _gorge(z_floor, east)
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu)
    return found, find_pairs(grid, z, found, (25, 60), angles, isa=isa)


def test_pairs_cross_the_gorge():
    found, pairs = _pairs()
    assert pairs
    for i, j, length, angle, clear, *_ in pairs:
        west, east = sorted([found[i]["x"], found[j]["x"]])
        assert west < RIM and east > RIM + 25  # one on each rim
        assert 25 <= length <= 60 and clear > 0


def test_a_ridge_in_the_gorge_stops_the_lines():
    """Floor at 120 m: the line (130 m) is only 10 m above it. A max drop of 15 m
    stops every line; one of 5 m does not."""
    assert _pairs(z_floor=120.0, isa={"leash_m": 1.5, "max_drop_m": 5})[1]
    assert _pairs(z_floor=120.0, isa={"leash_m": 1.5, "max_drop_m": 15})[1] == []


def test_pair_angle_filter():
    """East rim 10 m higher: the lines (25-60 m) rise 9.5-22°."""
    assert _pairs(east=140.0)[1]
    assert _pairs(east=140.0, angles=(0, 9))[1] == []
    assert all(p[3] >= 15 for p in _pairs(east=140.0, angles=(15, 90))[1])


def test_isa_test_needs_room_for_the_sag_and_the_leash():
    """The gorge's lines (25-60 m) are about 30 m above the floor. A 3 kN rig sags
    1-3 m: 2 leash + sag < 30, the lines over the gorge stay (only lines that
    start right at a rim's edge go). A very stretchy, loose rig sags 7 m at 25 m
    and 18 m at 60 m: the long lines go. A 16 m leash (32 m) leaves no line."""
    from backend.anchors import find_pairs, isa_sag
    grid, z, lidar, lu, cliffs = _gorge()
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu)
    rig = lambda h0, ea=150_000, leash=1.2: dict(pretension_n=h0, w_npm=1.4, ea_n=ea, walker_n=80 * 9.81, leash_m=leash)
    base = find_pairs(grid, z, found, (25, 60))
    ends = lambda ps: [p[:2] for p in ps]  # the margin differs: the ISA asks more than 0
    strict = find_pairs(grid, z, found, (25, 60), isa=rig(3000))
    assert strict and set(ends(strict)) <= set(ends(base))  # the ISA only removes lines
    loose = find_pairs(grid, z, found, (25, 60), isa=rig(100, ea=5000))
    assert loose and set(ends(loose)) < set(ends(strict)) and max(p[2] for p in loose) < max(p[2] for p in strict)
    assert find_pairs(grid, z, found, (25, 60), isa=rig(3000, leash=16)) == []
    # A given max drop replaces the formula: 2.4 m (2 leash: nowhere more than 2 leash + sag(x)) keeps more than
    # the loose rig, 40 m (> the ~30 m room) none
    assert set(ends(loose)) < set(ends(find_pairs(grid, z, found, (25, 60), isa={**rig(100, ea=5000), "max_drop_m": 2.4})))
    assert find_pairs(grid, z, found, (25, 60), isa={**rig(3000), "max_drop_m": 40}) == []
    assert 0.5 < isa_sag(np.array([40.0]), np.array([0.0]), rig(3000))[0] < 3  # level 40 m line, 80 kg at mid


def test_mid_wall_rock_is_a_rock_wall_anchor():
    """A 60 m wall at 76° (4 m out per 15 m down): points in the face, with no
    walkable ground within 3 m, are rock_wall anchors facing out; the top is a point."""
    grid = Grid(X0, YTOP, N, N)
    xs = X0 + np.arange(N) + 0.5
    face = np.clip((xs - RIM) / 16, 0, 1)  # 0 at the top edge, 1 at the foot, 16 m out
    z = np.tile(160.0 - 60.0 * face, (N, 1)).astype(np.float32)
    rock = ({"rock"}, {"natural": "bare_rock"}, Polygon([(RIM - 5, YTOP - 120), (RIM + 20, YTOP - 120),
                                                         (RIM + 20, YTOP), (RIM - 5, YTOP)]), "way/7")
    found = analyse(grid, INNER, z, np.ones((N, N), bool), [rock], np.full((N, N), -1, np.int16))
    walls = [a for a in found if a["anchor_type"] == "rock_wall"]
    assert walls and all(RIM < a["x"] < RIM + 16 for a in walls)  # in the face
    assert all(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in walls)
    assert any(a["x"] < RIM + 1 and a["z"] == 160.0 for a in found)  # and the top


def test_prepared_tile_survives_the_disk_cache():
    """What _prepare_tile writes (gzip pickle) evaluates exactly as the original."""
    import gzip, io, pickle
    from backend.anchors import evaluate, prepare
    grid, z, lidar, lu = _terrain()
    k = prepare(grid, INNER, z, lidar, [CLIFF], lu)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=1) as f:
        pickle.dump(k, f, protocol=5)
    k2 = pickle.load(gzip.GzipFile(fileobj=io.BytesIO(buf.getvalue())))
    for ang in (45, 60):
        a1, h1 = evaluate(k, ang)
        a2, h2 = evaluate(k2, ang)
        assert a1 == a2 and np.array_equal(h1, h2)


def test_warm_order_nearest_first():
    from backend.anchors import warm_order
    keys = warm_order(1001, 1001, 1499, 1499, margin=490)  # one tile, one ring around it
    assert keys[0] == (2, 2) and len(keys) == 9 and set(keys) == {(x, y) for x in (1, 2, 3) for y in (1, 2, 3)}



def test_reach_filter_distance_and_height_to_a_path():
    """Rim anchors at 130 m. A path on the plateau: kept. No path: out. A path
    1.2 km away (past the grid, height unknown): out. A path in a valley 110 m
    lower, next to the cliff: out (only the height decides there). The same valley
    path plus a farther path behind the anchor, on the plateau: kept (any path in
    reach counts, not only the nearest)."""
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
    behind = ({"access"}, {"highway": "path"}, LineString([(RIM - 40, YTOP - 110), (RIM - 40, YTOP - 10)]), "way/23")
    assert found([in_valley, behind], z2)



def test_eval_cache_follows_the_tile_not_the_object(monkeypatch):
    """A core freed from _tiles gives its id to the next one: the eval caches must
    not hand the old tile's anchors to the new tile."""
    import gc
    from backend import anchors as A
    monkeypatch.setattr(A, "_evals", A.OrderedDict())
    monkeypatch.setattr(A, "_tile_eval", lambda k_, *a, **k: (k_.stats["tile"], None))
    ids, got = set(), []
    for t in range(50):
        k_ = A.Core(); k_.stats = {"tile": t}
        ids.add(id(k_))
        got.append(A.tile_result(A.tile_key(t, 0, 1, "dtm"), k_, 45)[0])
        del k_; gc.collect()
    assert len(ids) < 50 and got == list(range(50))  # ids were reused, the results were not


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


def test_edge_reads_the_ground_and_the_trees_still_block():
    """The edge test reads the ground (DTM): 25 m trees at the cliff's foot (tops at
    125 m, below the 130 m rim) do not hide the 30 m edge: anchors face east. Trees
    of 35 m (tops at 135 m, above the rig point) block the way: the clean test reads
    the DSM, so no anchor faces east."""
    grid, z, lidar, lu = _terrain()
    east = lambda found: [a for a in found if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    canopy = lambda h: np.where(np.arange(N)[None, :] > int(RIM - X0), z + h, z).astype(np.float32)
    assert east(analyse(grid, INNER, z, lidar, [CLIFF], lu, S=canopy(25)))
    assert not east(analyse(grid, INNER, z, lidar, [CLIFF], lu, S=canopy(35)))

def test_dsm_own_crown_does_not_block_a_tree_anchor():
    """A tree at the rim with its 20 m crown in S (radius 2.5 m) rigs at a
    a quarter of its height (5 m, from the DSM; at least 1.5 m) and still faces east. Its own crown counts out
    to max(3 m, 20 m / 4) = 5 m. A crown 5.5-8.5 m out, on a tree in the valley whose
    top rises above the rig point (100 + 45 > 130 + 5), blocks it; one whose top
    stays below (100 + 20) does not."""
    grid, z, lidar, lu = _terrain()
    tx, ty = RIM - 2, YTOP - 60
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(tx, ty), "node/3")
    xs, ys = grid.xy(*np.indices(grid.shape))
    own = np.hypot(xs - tx, ys - ty) <= 2.5
    S = np.where(own, z + 20, z).astype(np.float32)
    trees = lambda S: [a for a in analyse(grid, INNER, z, lidar, [tree], lu, S=S) if a["anchor_type"] == "tree"]
    east = lambda found: any(a["sector_width_deg"] >= 360 or a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in found)
    assert east(trees(S)) and trees(S)[0]["h_a"] == 5.0
    other = np.hypot(xs - (tx + 7), ys - ty) <= 1.5
    S_low = np.where(own, z + 20, np.where(other, z + 20, z)).astype(np.float32)
    S_high = np.where(own, z + 20, np.where(other, z + 45, z)).astype(np.float32)
    assert east(trees(S_low))
    assert not east(trees(S_high))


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
    assert A.get_tile(1, 2, 1, surface="dsm") == A.tile_key(1, 2, 1, "dtm")
    assert queued == [A.tile_key(1, 2, 1, "dsm")]
    monkeypatch.setattr(A, "_dsm_ready", lambda tx, ty, pad=0: True)
    assert A.get_tile(1, 2, 1, surface="dsm") == A.tile_key(1, 2, 1, "dsm")


def test_outside_the_chosen_areas_nothing_is_prepared(monkeypatch, tmp_path):
    """Outside the searched areas (each Highline Search adds one): cached tiles only. Inside: prepared.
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
    assert A.get_tile(*inside, 1, surface="dtm") is None      # no area yet
    areas.add(ring, 1.0)
    assert A.get_tile(*inside, 1, surface="dtm") == A.tile_key(*inside, 1, "dtm")
    assert A.get_tile(*outside, 1, surface="dtm") is None
    monkeypatch.setattr(areas, "_areas", None)                    # read back from disk
    assert areas.covers_box(inside[0] * 500, inside[1] * 500, inside[0] * 500 + 500, inside[1] * 500 + 500)
    bow = [(lon, lat), (lon + .01, lat + .01), (lon + .01, lat), (lon, lat + .01)]
    sq = areas.to_utm([(lon, lat), (lon + .01, lat), (lon + .01, lat + .01), (lon, lat + .01)])
    assert abs(areas.to_utm(bow).area / sq.area - 0.5) < 0.02


def test_coverage_cell_state(monkeypatch, tmp_path):
    """The Server data overlay: ready / data / fetch / coarse per 500 m tile."""
    from collections import OrderedDict
    from backend import anchors as A, prefetch
    monkeypatch.setattr(prefetch.dem, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(A, "_tiles", OrderedDict())
    monkeypatch.setattr(A, "_tile_path", lambda key: tmp_path / "absent")
    for d in ("pat05", "pat05_dsm"):
        (tmp_path / d).mkdir()
    x0, y0, *_ = prefetch.dem.PAT_EXTENT
    t = (int(x0 // 500) + 10, int(y0 // 500) + 10)
    f = lambda sub, ext: (tmp_path / sub / f"{t[0]}_{t[1]}{ext}").touch()
    state = lambda surface="dsm": prefetch.cell_state(*t, 1, surface)
    assert prefetch.cell_state(t[0] - 1000, t[1], 1, "dsm") == "coarse"   # outside the PAT extent
    assert state() == "fetch"
    f("pat05", ".tif")
    assert state("dtm") == "data" and state("dsm") == "fetch"                 # the DSM sheet still missing
    f("pat05_dsm", ".missing")
    assert state("dsm") == "data"                                              # no DSM there: the DTM serves
    A._tiles[A.tile_key(*t, 1, "dsm")] = object()
    assert state("dsm") == "ready" and state("dtm") == "data"                  # per surface
    (tmp_path / "pat05" / f"{t[0]}_{t[1]}.tif").unlink()
    f("pat05", ".missing")
    assert state("dtm") == "coarse"                                            # the PAT server lacks the sheet


def test_heat_only_inside_the_searched_area(monkeypatch):
    """The heat tile reads only the 500 m tiles in the area and is transparent outside it."""
    import io
    from PIL import Image
    from backend import anchors as A
    from mapengine import dem
    asked = []
    monkeypatch.setattr(A, "tile", lambda tx, ty, *a: asked.append((tx, ty)) or ((tx, ty), (tx, ty)))
    monkeypatch.setattr(A, "tile_heat", lambda key, k_, *a: np.ones((A.TILE_M // 2, A.TILE_M // 2), np.float16))
    z, x, y = 15, 17394, 11709  # Trento; its west half is the area
    w, s, e, n = A.transform_bounds("EPSG:3857", "EPSG:4326", *dem.tile_bounds(z, x, y))
    area = (w, s, (w + e) / 2, n)
    alpha = np.asarray(Image.open(io.BytesIO(A.heat_tile(z, x, y, 45, 8, 1, area=area))))[..., 3]
    assert alpha[:, :120].all() and not alpha[:, 136:].any()
    assert set(asked) == set(A.in_area(asked, area)) and len(asked) < len(A.tiles_for(
        *A.transform_bounds("EPSG:3857", A.UTM, *dem.tile_bounds(z, x, y))))
    assert A.heat_tile(z, x, y, 45, 8, 1, area=(0, 0, 0.001, 0.001)) is None  # far away: nothing read


def test_heat_and_tiles_follow_a_round_area(monkeypatch):
    """A pin + radius area (a ring polygon): its corner tiles are not read, and the
    heat is cut to the circle (the map tile's corners stay transparent)."""
    import io, math
    from PIL import Image
    from shapely.geometry import Polygon
    from backend import anchors as A
    from mapengine import dem
    monkeypatch.setattr(A, "tile", lambda tx, ty, *a: ((tx, ty), (tx, ty)))
    monkeypatch.setattr(A, "tile_heat", lambda key, k_, *a: np.ones((A.TILE_M // 2, A.TILE_M // 2), np.float16))
    z, x, y = 14, 8697, 5854  # Trento
    w, s, e, n = A.transform_bounds("EPSG:3857", "EPSG:4326", *dem.tile_bounds(z, x, y))
    cx, cy, rx, ry = (w + e) / 2, (s + n) / 2, (e - w) / 2, (n - s) / 2
    circle = Polygon([(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in [i * math.pi / 24 for i in range(48)]])
    keys = A.tiles_for(*A.transform_bounds("EPSG:3857", A.UTM, *dem.tile_bounds(z, x, y)))
    inside = A.in_area(keys, circle)
    assert len(inside) < len(keys) and set(inside) <= set(A.in_area(keys, (w, s, e, n)))
    alpha = np.asarray(Image.open(io.BytesIO(A.heat_tile(z, x, y, 45, 8, 1, area=circle))))[..., 3]
    assert alpha[128, 128] and not alpha[2, 2] and not alpha[253, 253]


def test_view_returns_the_anchors_and_the_lines(monkeypatch):
    """Two rim anchors 30 m apart over flat ground 100 m lower: one line, and both
    anchors as points with their properties (the map's tooltip)."""
    from backend import anchors as A
    x0, y0 = 664_100.0, 5_103_100.0  # Trento, inside one 500 m tile
    a = lambda x, brg: {"x": x, "y": y0, "anchor_type": "cliff", "z": 100.0, "h_a": 0.0, "sector_deg": [brg - 45, brg + 45],
                        "sector_width_deg": 90.0, "max_drop_m": 100.0, "score": 0.8, "score_terms": {}, "warnings": [],
                        "info": [], "dem_lowres": False, "osm_refs": []}
    found = [a(x0, 90.0), a(x0 + 30, 270.0)]
    monkeypatch.setattr(A, "tile", lambda tx, ty, *r: ((tx, ty), object()))
    monkeypatch.setattr(A, "tile_result", lambda key, k_, *r, **kw: (found if key == (1328, 10206) else [], None))
    monkeypatch.setattr(A, "_tile_surface", lambda *r: np.zeros((A.TILE_M, A.TILE_M), np.float32))
    w, s, e, n = A.transform_bounds(A.UTM, "EPSG:4326", x0 - 50, y0 - 50, x0 + 80, y0 + 50)
    pts, lns, hulls, pending = A.view(s, w, n, e, lengths=(20, 50), surface="dtm")
    assert pending == 0 and len(lns["features"]) == 1 and len(pts["features"]) == 2
    assert pts["features"][0]["properties"]["anchor_type"] == "cliff" and "x" not in pts["features"][0]["properties"]
    assert hulls["features"] == []  # one anchor at each end: no hull


def test_cluster_lines_merge_clusters_when_any_two_anchors_are_close():
    from backend.anchors import cluster_lines
    a = lambda x, y=0.0, z=0.0: {"x": x, "y": y, "z": z, "h_a": 0.0}
    # A: x = 0, 15, 30 (chained, 15 m apart, 30 m across); B: x = 100, 115 at y = 50; C: x = 100 but 12 m higher
    found = [a(0), a(15), a(30), a(100, 50), a(115, 50), a(100, 50, 12), a(0, 0, 30), a(30, 0, 9)]
    ln = lambda i, j, h=5.0: (i, j, 100.0, 0.0, 1.0, 1.0, 0.0, 0.0, h)
    keep, inner, lab, ckey = cluster_lines(found, [ln(0, 3), ln(1, 4, 9.0), ln(2, 3), ln(1, 5), ln(0, 6), ln(0, 2)])  # anchor 7 has no line; 0-2 is inside A
    assert lab[0] == lab[1] == lab[2] and lab[7] == -1 and lab[3] == lab[4] and len({lab[0], lab[3], lab[5], lab[6]}) == 4
    assert len(keep) == 4 and sorted(len(ps) for _, ps in keep) == [1, 1, 1, 3] and ckey[lab[0]] == "0.0,0.0"  # A-B (3 lines), A-C, A-D (30 m higher, apart), A-A
    assert next(p for p, ps in keep if len(ps) == 3)[:2] == (1, 4)  # the highest over the surface
    assert [p[:2] for p in inner] == [(0, 2)]  # inside A: shown as A-A's line


def test_cluster_lines_chain_on_the_chain_lines_only():
    from backend.anchors import cluster_lines
    a = lambda x, y=0.0: {"x": x, "y": y, "z": 0.0, "h_a": 0.0}
    # 0 and 2 are 30 m apart, both with a line to 4; 1 between them ends only a short line (1-3)
    found = [a(0), a(15), a(30), a(15, 12), a(15, 120)]
    ln = lambda i, j, L, h=5.0: (i, j, L, 0.0, 1.0, 1.0, 0.0, 0.0, h)
    long, short = [ln(0, 4, 120.0), ln(2, 4, 121.0, 6.0)], [ln(1, 3, 12.0)]
    assert len(cluster_lines(found, long)[0]) == 2  # min 100: 0 and 2 apart, two lines
    keep, _, lab, _ = cluster_lines(found, long, long + short)  # the chain from 10 m: 1 links 0 and 2
    assert lab[0] == lab[1] == lab[2] and len(keep) == 1 and keep[0][0][:2] == (2, 4)
    assert len(cluster_lines(found, long + short, long + short)[0]) == 2  # min 10: the same clusters, one more line


def test_gauss_keeps_the_heat_values():
    """The normalised Gaussian of the heat tiles: a lone passing pixel stays 1 (green)
    where it is, and the blur keeps the total."""
    from backend.anchors import _gauss
    a = np.zeros((41, 41), np.float32)
    a[20, 20] = 1.0
    g = _gauss(a, 2.0)
    assert abs(g.sum() - 1) < 1e-6 and g[20, 20] == g.max()
    has = (a > 0).astype(np.float32)
    assert abs(_gauss(a, 2.0)[20, 20] / _gauss(has, 2.0)[20, 20] - 1) < 1e-6


def test_anchors_sit_on_the_highest_ground():
    """A plateau with a 5 cm sawtooth (odd columns higher; within the clean
    tolerance): each lattice anchor moves to the higher cell of its 2 x 2 block (an
    odd column; the lattice is even), and each cliff anchor is the highest cell
    within +-1 m of its OSM point."""
    grid, _, lidar, lu = _terrain()
    xs, cols = X0 + np.arange(N) + 0.5, np.arange(N)
    z = np.tile(np.where(xs < RIM, 130.0 - 0.05 * (cols % 2 == 0), 100.0), (N, 1)).astype(np.float32)
    found = analyse(grid, INNER, z, lidar, [CLIFF], lu)
    col = lambda a: int(a["x"] - X0)
    rock = [a for a in found if a["anchor_type"] == "rock_surface"]
    assert rock and all(col(a) % 2 == 1 for a in rock)
    cliff = [a for a in found if a["anchor_type"] == "cliff"]
    assert cliff and all(a["z"] == round(float(z[0, col(a) - 1:col(a) + 2].max()), 1) for a in cliff)


def test_fall_zone_keeps_lines_off_a_ridge_beside_them():
    """A 3 m wide ridge along the gorge floor (E-W, 125 m: 5 m below the 1.5 m rig points). With
    a 10 m max drop the lines straight over it fail, and so do the lines that pass
    within ~7 m of it: the fall zone, a half-disc of 10 m below the line, hits it.
    Lines 10 m or more away stay."""
    from backend.anchors import find_pairs
    grid, z, lidar, lu, cliffs = _gorge()
    y0 = YTOP - 60
    _, ys = grid.xy(np.arange(N), np.zeros(N, int))
    xs, _ = grid.xy(np.zeros(N, int), np.arange(N))
    ridge = (np.abs(ys - y0) <= 1.5)[:, None] & ((xs > RIM + 3) & (xs < RIM + 22))[None, :]
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu)
    isa = {"leash_m": 1.5, "max_drop_m": 10.0, "fail_m": 10}
    z2 = np.where(ridge, 125.0, z).astype(np.float32)
    pairs = find_pairs(grid, z2, found, (25, 60), isa=isa)
    def gap(p):  # the least distance from the ridge's axis over the inner part
        a, b = found[p[0]], found[p[1]]
        ts = np.linspace(p[6], p[2] - p[7], 21) / p[2]
        return np.abs(a["y"] + (b["y"] - a["y"]) * ts - y0).min()
    assert pairs and min(gap(p) for p in pairs) > 6
    assert any(gap(p) < 6 for p in find_pairs(grid, z, found, (25, 60), isa=isa))  # without the ridge: there are such lines


def test_points_go_to_the_highest_ground():
    """A ridge 2.5 m behind the rim (column 57) and the OSM cliff points (column 59)
    in one 5 m block. The cliff's confidence scores 0.036 more (0.3 x (0.6 - 0.4) x
    rock signal 0.6); the top term gives 0.3 per metre below the block's top. A 0.3 m
    ridge wins (0.09); a 0.05 m one does not (0.015): the cliff point stays."""
    grid, z0, lidar, lu = _terrain()
    def cols(dz):
        z = z0.copy()
        z[:, 57] = 130 + dz
        found = analyse(grid, INNER, z, lidar, [CLIFF], lu, clearance=2.5)  # 5 m blocks
        mid = [a for a in found if YTOP - 90 < a["y"] < YTOP - 30]  # away from the area's edges
        return {(int(a["x"] - X0), a["anchor_type"]) for a in mid if 55 <= int(a["x"] - X0) <= 59}
    assert cols(0.3) == {(57, "rock_surface")}
    assert (59, "cliff") in cols(0.05) and (57, "rock_surface") not in cols(0.05)

def test_points_on_a_slope_and_along_a_rim():
    """A slope that passes everywhere (45 deg): its top row is a point (the highest
    first). A rim that falls 0.3 m per m along its length keeps points all along it."""
    grid, _, lidar, lu = _terrain()
    xs = X0 + np.arange(N) + 0.5
    ys = YTOP - np.arange(N)[:, None] - 0.5
    rock = ({"rock"}, {"natural": "bare_rock"}, Polygon([(X0, YTOP - N), (X0 + N, YTOP - N), (X0 + N, YTOP), (X0, YTOP)]), "way/8")
    slope = np.tile(np.clip(160 - (xs - RIM), 100, 160), (N, 1)).astype(np.float32)  # 45 deg down east of RIM
    found = analyse(grid, INNER, slope, lidar, [rock], lu, clearance=1.5)
    assert sum(1 for a in found if a["z"] >= 159.5 and YTOP - 90 < a["y"] < YTOP - 30) >= 10  # the top row
    rim = (np.where(xs < RIM, 130.0, 100.0)[None, :] + 0.3 * (ys - YTOP + 60)).astype(np.float32)
    found = analyse(grid, INNER, rim, lidar, [rock], lu, clearance=1.5)
    on_rim = [a for a in found if RIM - 3 < a["x"] < RIM and YTOP - 90 < a["y"] < YTOP - 30]
    assert len(on_rim) >= 10  # 60 m of rim, one per ~3-4 m


def test_forest_from_the_dsm_canopy():
    """No OSM forest: 20 m trees in the DSM along the rim (a 10 m band) are forest
    candidates, and the rim faces east. The same height under an OSM building
    (+ 2 m) is a roof, not a tree: no forest. Where the DSM has no data (NaN), the
    OSM forest is used."""
    grid, z, lidar, lu = _terrain()
    band = (np.arange(N)[None, :] >= int(RIM - X0) - 10) & (np.arange(N)[None, :] < int(RIM - X0))
    S = np.where(band, z + 20, z).astype(np.float32)
    forest = lambda feats, S: [a for a in analyse(grid, INNER, z, lidar, feats, lu, S=S) if a["anchor_type"] == "forest"]
    assert any(a["sector_deg"][0] < 90 < a["sector_deg"][1] for a in forest([], S))
    house = ({"building"}, {"building": "yes"}, Polygon([(RIM - 10, YTOP - 120), (RIM, YTOP - 120), (RIM, YTOP), (RIM - 10, YTOP)]), "way/30")
    assert forest([house], S) == []
    wood = ({"forest"}, {"natural": "wood"}, Polygon([(RIM - 10, YTOP - 120), (RIM, YTOP - 120), (RIM, YTOP), (RIM - 10, YTOP)]), "way/31")
    assert forest([wood], np.full_like(S, np.nan)) and forest([wood], z.astype(np.float32)) == []  # no DSM: OSM; bare DSM: none


def test_tree_rigs_at_a_quarter_of_its_dsm_height_at_least_1_5_m():
    """Flat ground, one 40 m tree in the DSM (no OSM): it rigs at max(1.5, 40 / 4) = 10 m,
    so 10 m above the ground at 8 m out passes the 45 deg edge (8 m): an anchor for
    a line from tree to tree. The same tree from OSM with no DSM rigs at 1.5 m
    (RIG_BASE): no edge on flat ground."""
    grid, _, lidar, lu = _terrain()
    z = np.full((N, N), 100.0, np.float32)
    xs, ys = grid.xy(*np.indices(grid.shape))
    tx, ty = X0 + 60, YTOP - 60
    S = np.where(np.hypot(xs - tx, ys - ty) <= 3, 140.0, z).astype(np.float32)
    found = analyse(grid, INNER, z, lidar, [], lu, S=S)
    assert found and all(a["h_a"] == 10.0 for a in found)
    osm = ({"tree"}, {"natural": "tree", "height": "30"}, Point(tx, ty), "node/40")
    assert analyse(grid, INNER, z, lidar, [osm], lu) == []


def test_own_crown_grows_with_the_tree():
    """A 40 m tree in the DSM (rig at 40 / 4 = 10 m) with a 6 m wide crown: beyond 3 m but
    within 40 / 4 = 10 m its own crown (140 m, above the 110 m rig point) does not
    block; flat ground, so only its own crown could block any direction."""
    grid, _, lidar, lu = _terrain()
    z = np.full((N, N), 100.0, np.float32)
    xs, ys = grid.xy(*np.indices(grid.shape))
    tx, ty = X0 + 60, YTOP - 60
    S = np.where(np.hypot(xs - tx, ys - ty) <= 6, 140.0, z).astype(np.float32)
    top = [a for a in analyse(grid, INNER, z, lidar, [], lu, S=S) if a["h_a"] == 10.0]
    # the canopy makes forest anchors all over the crown: the one at the trunk (one out at 5 m sees the far
    # side of the crown 11 m away, past its 10 m: blocked there, rightly)
    assert top and min(top, key=lambda a: math.hypot(a["x"] - tx, a["y"] - ty))["sector_width_deg"] >= 360


def test_aerial_ways_block_the_corridor():
    """A power line in the valley 1 m out from the rim, 30 m below it: a ground
    blocker that deep would not count, but a wire hangs in the air: no anchor faces
    east across it any more (every edge test eastward crosses it; directions close
    to N or S still pass beside it)."""
    grid, z, lidar, lu = _terrain()
    line = ({"wire"}, {"power": "line"}, LineString([(RIM + 1, YTOP - 110), (RIM + 1, YTOP - 10)]), "way/50")
    east = lambda feats: [a for a in analyse(grid, INNER, z, lidar, [CLIFF] + feats, lu)
                          if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    assert east([]) and not east([line])
    from backend.anchors import roles
    assert "wire" in roles({"communication": "line"}) and "wire" in roles({"man_made": "goods_conveyor"})


def test_an_aerial_way_behind_the_anchor_does_not_block():
    """A power line on the plateau, parallel to the rim and 5 m back from it: behind
    the rim anchors (they face east, away from it), so they keep their eastward
    directions. A wire over the rim itself: no anchor under it."""
    from shapely.geometry import Point as P
    grid, z, lidar, lu = _terrain()
    east = lambda found: [a for a in found if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    wire = LineString([(RIM - 5, YTOP - 120), (RIM - 5, YTOP - 50)])
    found = analyse(grid, INNER, z, lidar, [CLIFF, ({"wire"}, {"power": "line"}, wire, "way/51")], lu)
    assert any(wire.distance(P(a["x"], a["y"])) < 8 for a in east(found))
    over = LineString([(RIM - 0.5, YTOP - 120), (RIM - 0.5, YTOP - 50)])
    found = analyse(grid, INNER, z, lidar, [CLIFF, ({"wire"}, {"power": "line"}, over, "way/52")], lu)
    assert found and all(over.distance(P(a["x"], a["y"])) > 1 for a in found)


def test_cluster_line_is_the_highest_over_the_surface():
    from backend.anchors import cluster_lines
    a = lambda x: {"x": x, "y": 0.0, "z": 0.0, "h_a": 0.0}
    found = [a(0), a(10), a(100), a(110)]
    ln = lambda i, j, L, h: (i, j, L, 0.0, 1.0, 1.0, 0.0, 0.0, h)
    # the shortest line is not the highest: the highest wins, whatever its length
    keep = cluster_lines(found, [ln(1, 2, 90.0, 4.0), ln(0, 3, 110.0, 12.0), ln(0, 2, 100.0, 8.0)])[0]
    assert len(keep) == 1 and keep[0][0][:2] == (0, 3)


def test_line_height_follows_the_gorge_floor():
    deep, shallow = (dict(((p[0], p[1]), p[8]) for p in _pairs(z_floor=f)[1]) for f in (100.0, 110.0))
    both = deep.keys() & shallow.keys()
    assert both and all(deep[k] > shallow[k] > 0 for k in both)  # the same chord, the floor 10 m higher: lower


def test_line_height_is_a_quantile_of_the_whole_line(monkeypatch):
    """h_q (p[8]) lies between the line's least height (H_PCT 0: at the rims) and its greatest (H_PCT 1)."""
    from backend import anchors
    got = {}
    for q in (0.0, anchors.H_PCT, 1.0):
        monkeypatch.setattr(anchors, "H_PCT", q)
        got[q] = {(p[0], p[1]): p[8] for p in _pairs()[1]}
    lo, mid, hi = got.values()
    assert mid and all(lo[k] < mid[k] <= hi[k] for k in mid)
    assert all(lo[k] < 3 for k in lo)  # the least height: at an end, the rig point just over the rim


def test_an_anchor_without_a_line_does_not_link_clusters():
    from backend.anchors import cluster_lines
    a = lambda x: {"x": x, "y": 0.0, "z": 0.0, "h_a": 0.0}
    # 0 and 1 are 30 m apart; 2 stands between them (15 m from each) but ends no line
    found = [a(0), a(30), a(15), a(200), a(230)]
    ln = lambda i, j: (i, j, 100.0, 0.0, 1.0, 1.0, 0.0, 0.0, 5.0)
    keep, inner, lab, _ = cluster_lines(found, [ln(0, 3), ln(1, 4)])
    assert lab[0] != lab[1] and lab[2] == -1 and len(keep) == 2


def test_cluster_outline_follows_the_chain_and_is_not_convex():
    from backend.anchors import cluster_outline
    # an L of anchors 15 m apart (linked at 20 m): the outline is one piece, much smaller than the convex hull
    P = np.array([[0, 0, 0], [15, 0, 0], [30, 0, 0], [30, 15, 0], [30, 30, 0]], float)
    o = cluster_outline(P)
    assert o.geom_type == "Polygon" and o.area < 0.6 * o.convex_hull.area
    assert all(o.contains(__import__("shapely").geometry.Point(*p[:2])) for p in P)


def test_cluster_outline_is_smooth_and_keeps_every_anchor():
    from backend.anchors import cluster_outline
    from shapely.geometry import Point
    rng = np.random.default_rng(1)
    n = 30; x = np.arange(n) * 6.0   # a noisy chain with a branch
    P = np.stack([x + rng.normal(0, 2, n), 25 * np.sin(x / 50) + rng.normal(0, 3, n), np.zeros(n)], 1)
    P = np.vstack([P, P[10:14] + [0, 12, 0]])
    o = cluster_outline(P)
    assert o.geom_type == "Polygon" and all(o.contains(Point(*p[:2])) for p in P)
    assert o.length < 1.05 * o.buffer(8, 16).buffer(-8, 16).length  # almost no wiggle left (it was 1.2 before)


def test_isa_sag_pct_is_the_sag_without_a_solve():
    """"Sag %" mode: the walker's mid-span sag is pct × L, whatever the rig; the ISA test follows it."""
    from backend.anchors import fail_sag, find_pairs, isa_sag
    grid, z, lidar, lu, cliffs = _gorge()
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu)
    isa = dict(pretension_n=3000, w_npm=1.4, ea_n=150_000, walker_n=80 * 9.81, leash_m=1.2)
    assert isa_sag(np.array([40.0, 100.0]), np.array([0.0, 5.0]), {**isa, "sag_pct": 5}) == pytest.approx([2.0, 5.0])  # at mid-span
    assert fail_sag(np.array([40.0, 100.0]), np.array([0.0, 5.0]), {**isa, "sag_pct": 5, "fail_m": 10}) == pytest.approx([2.0 * .75, 5.0 * .36])  # walker at fail_m (10 m): 4t(1-t)
    small = find_pairs(grid, z, found, (25, 60), isa={**isa, "sag_pct": 3})
    huge = find_pairs(grid, z, found, (25, 60), isa={**isa, "sag_pct": 30})  # 8-18 m sag: 2 (leash + sag) eats the room
    assert small and len(huge) < len(small)


def test_lines_report_the_isas_own_test():
    """The gorge's lines (25-32 m over it) are ~30 m up. At 50 % sag (S 12-16 m) they pass 2 leash + S, and the
    ISA's own 2 (1.5 m + S) passes only the shorter ones: reported per line (p[9]), never a filter; None without isa."""
    from backend.anchors import find_pairs
    grid, z, lidar, lu, cliffs = _gorge()
    found, _ = _analyse(grid, INNER, z, lidar, cliffs, lu)
    isa = dict(ea_n=150_000, w_npm=1.4, walker_n=80 * 9.81, leash_m=1.2, fail_m=20)
    pairs = find_pairs(grid, z, found, (25, 60), isa={**isa, "sag_pct": 50})
    ok = [p[9] for p in pairs]
    assert pairs and True in ok and False in ok
    assert max(p[2] for p in pairs if p[9]) < max(p[2] for p in pairs if not p[9])
    assert all(p[9] is None for p in find_pairs(grid, z, found, (25, 60)))
    assert all(p[9] is None for p in find_pairs(grid, z, found, (25, 60), isa={**isa, "sag_pct": 50, "max_drop_m": 5}))


def test_isa_sag_with_a_backup_is_the_backups_loaded_sag():
    """With a backup, S is the walker's sag on it: its length is the main's under the walker's bounce + 1 %
    (more than the main's sag, less than the V of 5 % more); more bounce, a longer backup, more sag; a tilted
    line's sag scales with 1 / cos(tilt)."""
    from backend.anchors import isa_sag
    from backend.catenary import solve_loaded
    isa = dict(ea_n=150_000, w_npm=1.0, walker_n=70 * 9.81, sag_pct=5, backup=True)
    L = np.array([100.0, 300.0])
    main, b2, b3 = isa_sag(L, 0 * L, {**isa, "backup": False}), isa_sag(L, 0 * L, isa), isa_sag(L, 0 * L, {**isa, "dyn_factor": 3})
    assert np.all(main < b2) and np.all(b2 < b3) and np.all(b2 < 0.5 * np.sqrt((1.05 * L) ** 2 - L ** 2))
    tilt = isa_sag(np.array([100.0]), np.array([100 * math.tan(math.radians(10))]), isa)[0]
    assert tilt == pytest.approx(isa_sag(np.array([101.5]), np.array([0.0]), isa)[0] / math.cos(math.radians(10)), rel=0.02)
    # the stretched length: the natural length + the stretch; a stiffer line stretches less
    arc = lambda ea: solve_loaded(100.0, 0.0, 100.0, 1.0, ea, 700.0, 3000.0, 0.5, arc=True)[3]
    assert 100 < arc(1e9) < arc(150_000)


def test_isa_verdict_reports_a_line_whatever_it_says(monkeypatch):
    """/isa: the same rule along one line, kept even when it fails (the selected line, a line by hand)."""
    from backend import main
    from backend.main import EndsParams, LineParams, _isa_verdict
    ground = [0.0] * 3 + [-30.0] * 195 + [0.0] * 3  # a 100 m line over a gorge
    monkeypatch.setattr(main, "profile", lambda *a, **k: ground)
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: np.full(len(la), np.nan))
    e = EndsParams(lat_a=46.0, lon_a=11.0, lat_b=46.0, lon_b=11.0 + 100 / (111_320 * math.cos(math.radians(46))))
    line = LineParams(sag_pct=3)
    v = _isa_verdict(line, e, 1.5, None, fail_m=10)
    assert v["isa_ok"] and v["isa_free_m"] > 25
    assert v["isa_need_m"] == pytest.approx(2 * 1.5 + 1.2 * 3 * 0.36, abs=0.1)  # 2 leash + 1.2 x the sag with the walker at fail_m (10 m of 100: 4 x .1 x .9)
    assert v["isa_std_ok"] and v["isa_std_need_m"] == pytest.approx(2 * (1.5 + 3 * 0.36), abs=0.1)  # the ISA's 2 (1.5 m + sag)
    assert not _isa_verdict(line, e, 1.5, 60)["isa_ok"]  # a 60 m max drop does not fit 30 m


def test_isa_verdict_sees_the_tree_tops(monkeypatch):
    """/isa reads the DSM where its sheets are cached: a canopy under the line counts, as in the finder."""
    from backend import main
    from backend.main import EndsParams, LineParams, _isa_verdict
    monkeypatch.setattr(main, "profile", lambda *a, **k: [0.0] * 201)  # a flat 100 m line
    e = EndsParams(lat_a=46.0, lon_a=11.0, lat_b=46.0, lon_b=11.0 + 100 / (111_320 * math.cos(math.radians(46))))
    line = LineParams(sag_pct=3)  # line 12 m up, sag 3 m: needs 2 × 1.5 + 3 = 6 m free
    isa = lambda *a, **k: _isa_verdict(line, e, 1.5, None, *a, **{"top_a": 12.0, "top_b": 12.0, "fail_m": 10, **k})
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: np.full(len(la), np.nan))
    v = isa()
    assert v["isa_ok"] and v["isa_surface"] == "ground"
    assert _isa_verdict(line, e, 1.5, None)["isa_free_m"] == 1.5  # a hand line, no DSM: each end 1.5 m up
    ends = np.zeros(201)
    ends[[0, -1]] = 20  # 20 m trees at both ends: 20 / 4 = 5 m up
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: ends[[0, -1]] if len(la) == 2 else ends)
    assert _isa_verdict(line, e, 1.5, None)["isa_free_m"] == 5.0
    canopy = np.zeros(201)
    canopy[80:120] = 10  # 10 m trees mid-span: 2 m free under the chord
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: canopy)
    v = isa()
    assert not v["isa_ok"] and v["isa_surface"] == "dsm" and v["isa_free_m"] < 5
    near = np.zeros(201)
    near[:12] = 13  # trees through the line in its first 6 m: within the anchor's own crown (12 m up = 1.5 m + CHM / 4:
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: near)  # CHM 42 m, crown max(3 m, CHM / 4) = 10.5 m)
    assert isa()["isa_ok"]
    assert not isa(top_a=4.0)["isa_ok"]  # end A 4 m up (CHM 10 m): crown 3 m, the same trees out to 6 m touch
    near[:25] = 13  # out to 12 m: the line touches them past its own crown
    assert not isa()["isa_ok"]
    low = np.zeros(201)
    low[20:36] = 10  # 2 m free at 10-18 m: under the 6 m needed, but a fail zone at the end within 20 m
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: low)
    v = isa(fail_m=20)
    assert v["isa_ok"] and 17 < v["isa_fail_m"][0] < 20 and v["isa_fail_m"][1] == 0
    assert not isa()["isa_ok"]  # 10 m allowed (the default): too short
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: canopy)
    v = isa(top_a=40.0, top_b=40.0)  # anchors up in the trees: 30 m free
    assert v["isa_ok"] and v["isa_free_m"] > 25


def test_view_thins_to_non_overlapping_ellipsoids():
    from backend.anchors import THIN_H, THIN_V, best_per_block, thin_ellipsoid
    # A steep face: one column of rig points every 1 m of height, + one flat neighbour 4 m away at the top.
    ids = list(range(12))
    xs, ys = [0.0] * 11 + [4.0], [0.0] * 12
    rig = {i: 100.0 + i for i in range(11)} | {11: 110.0}
    score = {i: 0.5 for i in ids} | {10: 0.6}  # the top of the face beats its flat neighbour
    assert best_per_block(ids, xs, ys, rig, score, 5.0) == [10]  # the plan blocks: the top wins, one per block
    keep = thin_ellipsoid(ids, xs, ys, rig, score)
    assert 10 in keep and 11 not in keep  # 4 m beside the top, same height: inside its 6 m ellipsoid
    z = sorted(rig[i] for i in keep)
    assert len(keep) >= 3 and all(b - a >= THIN_V for a, b in zip(z, z[1:]))  # one every THIN_V m down the face
    P = np.array([(xs[i], ys[i], rig[i]) for i in keep])
    d = (np.hypot(*(P[:, None, :2] - P[None, :, :2]).transpose(2, 0, 1)) / THIN_H) ** 2 + ((P[:, None, 2] - P[None, :, 2]) / THIN_V) ** 2
    assert (d[~np.eye(len(keep), dtype=bool)] >= 1 - 1e-9).all()  # no two kept centres inside one ellipsoid


def test_landuse_behind_the_anchor_does_not_block():
    """Urban land on the plateau, ending 0.5 m behind the rim anchor (x = 59.5 m, the cliff point:
    rock rigs at the DSM, so only the rim faces east; corridor 2 m: its band reaches past the anchor):
    the anchor still faces east."""
    from backend.landuse import _LABELS
    grid, z, lidar, lu = _terrain()
    lu[:, :59] = _LABELS.index("urban")
    east = [a for a in analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[], clearance=2.0)
            if a["sector_deg"][0] < 90 < a["sector_deg"][1]]
    assert any(a["x"] - X0 == 59.5 for a in east)


def test_rock_rigs_1_5_m_over_the_dsm():
    """Rock types rig 1.5 m over the DSM (no DSM here: 1.5 m over the ground), not 1/4 CHM."""
    grid, z, lidar, lu = _terrain()
    rock = [a for a in analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[]) if a["anchor_type"] in ("cliff", "rock_surface", "rock_wall")]
    assert rock and all(a["h_a"] == 1.5 for a in rock)


def test_block_top_only_off_blocking_landuse():
    """Even columns 5 cm higher (the 2 x 2 block's top), column 56 urban: the block
    56-57 takes column 57 (allowed, the urban cell behind it) instead of being dropped."""
    from backend.landuse import _LABELS
    grid, _, lidar, lu = _terrain()
    xs, cols = X0 + np.arange(N) + 0.5, np.arange(N)
    z = np.tile(np.where(xs < RIM, 130.0 - 0.05 * (cols % 2 == 1), 100.0), (N, 1)).astype(np.float32)
    lu[:, 56] = _LABELS.index("urban")
    found = analyse(grid, INNER, z, lidar, [CLIFF], lu, legacy=[])
    assert any(int(a["x"] - X0) == 57 and a["anchor_type"] == "rock_surface" for a in found)


def test_backup_sag_counts_only_between_the_fail_zones(monkeypatch):
    """The anchor test always uses the main's sag; a line's fall test uses the backup's only between its two
    fail zones (the ends: the main's)."""
    from backend import main
    from backend.anchors import fall_rules
    from backend.main import EndsParams, LineParams, _isa_verdict
    isa = dict(ea_n=150_000, w_npm=1.0, walker_n=70 * 9.81, sag_pct=4, leash_m=1.5, fail_m=10)
    assert fall_rules({**isa, "backup": True}, (100, 400)) == fall_rules(isa, (100, 400))
    monkeypatch.setattr(main, "profile", lambda *a, **k: [0.0] * 201)  # a flat 100 m line
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: np.full(len(la), np.nan))
    e = EndsParams(lat_a=46.0, lon_a=11.0, lat_b=46.0, lon_b=11.0 + 100 / (111_320 * math.cos(math.radians(46))))
    line = LineParams(sag_pct=4, backup=True, dyn_factor=2.0, w_npm=1.0, walker_n=70 * 9.81)
    v = _isa_verdict(line, e, 1.5, None, fail_m=10)
    main_need = 2 * 1.5 + 1.2 * 0.04 * 100 * 4 * 0.1 * 0.9  # the main's sag, the walker at 10 m of 100
    assert v["isa_need_m"] > main_need + 0.1  # the centre's need is the backup's, larger


def test_the_anchor_line_may_rise_by_the_tilt_maximum():
    """The anchor's line rises with the Line tilt maximum (best case: the pair step checks the real chord): a tree
    12 m back from the rim (rig 1.5 m) takes off eastward at 15 m level, at 10 m with a 20° rise, at 5 m with 45°."""
    from backend.anchors import ISA_DEFAULT, fall_rules, prepare, takeoff
    grid, z, lidar, lu = _terrain()
    tree = ({"tree"}, {"natural": "tree", "height": "20"}, Point(RIM - 12, YTOP - 60), "node/1")
    k_ = prepare(grid, INNER, z, lidar, [tree], lu, reach=None)
    i = next(n for n, c in enumerate(k_.cand) if c[2] == "tree")
    east = lambda slope: takeoff(k_, fall_rules({**ISA_DEFAULT, "fail_m": 10, "max_slope": slope}, (100, 400)))[i, 8]  # direction 8 of 32: east
    assert (east(0), east(20), east(45)) == (15, 10, 5)


def test_unwalkable_ends_are_shared_by_the_two_ends(monkeypatch):
    """Unwalkable ends (Unwalkable ends): the two fail zones of a line together may not pass it. A 100 m line 12 m up with
    10 m trees over its first and last ~7 m: 14 m in all, out with 10 m, in with 20 m."""
    from backend import main
    from backend.main import EndsParams, LineParams, _isa_verdict
    monkeypatch.setattr(main, "profile", lambda *a, **k: [0.0] * 201)
    surf = np.zeros(201)
    surf[:14] = 10
    surf[-14:] = 10
    monkeypatch.setattr(main.anchors, "dsm_along", lambda la, lo: surf)
    e = EndsParams(lat_a=46.0, lon_a=11.0, lat_b=46.0, lon_b=11.0 + 100 / (111_320 * math.cos(math.radians(46))))
    isa = lambda fail_m: _isa_verdict(LineParams(sag_pct=3), e, 1.5, None, top_a=12.0, top_b=12.0, fail_m=fail_m)
    v = isa(20)
    assert v["isa_ok"] and all(5 < z < 9 for z in v["isa_fail_m"])
    assert not isa(10)["isa_ok"]


def test_pair_takes_the_rig_combo_inside_the_angle_range():
    """Two trees (rig 5 m, low 1.5 m), B 10 m higher, 40 m apart: top/top rises 14°. With the tilt capped at 10° only
    A top / B low (9.2°) fits; with no cap the tops win."""
    from backend.anchors import find_pairs
    grid = Grid(X0, YTOP, N, N)
    xs = np.arange(N) + 0.5
    z = np.tile(100.0 + np.clip((xs - 20) / 4, 0, 10), (N, 1)).astype(np.float32)  # 100 m at x = 20, 110 m at x = 60
    tree = lambda x, zz: {"x": X0 + x, "y": YTOP - 50, "z": zz, "h_a": 5.0, "h_lo": 1.5, "anchor_type": "tree"}
    found = [tree(20, 100.0), tree(60, 110.0)]
    ((_, _, _, _, _, _, _, _, _, _, ha, hb),) = find_pairs(grid, z, found, (25, 60), (0, 10))
    assert (ha, hb) == (5.0, 1.5)
    ((*_, ha, hb),) = find_pairs(grid, z, found, (25, 60))
    assert (ha, hb) == (5.0, 5.0)
