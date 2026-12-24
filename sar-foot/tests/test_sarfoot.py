"""python -m tests.test_sarfoot (or pytest): the simulator's sums and every planner's routes."""
import numpy as np

from sarfoot import ALGOS, Problem, synthetic
from sarfoot.algos.levy import levy


def test_agents():
    from sarfoot import agents
    t = synthetic(n=50, seed=1)
    for victim in ("hiker", "hunter", "dementia", "climber"):
        m0, m1, m4 = agents.simulate(t, victim, n=300, pace=0.5, hours=(0.5, 1, 4))
        for m in (m0, m1, m4):
            assert np.isclose(m.sum(), 1) and (m >= 0).all()
    d = t.distance_km()
    assert (m0 * d).sum() <= (m4 * d).sum() + 1e-9  # they spread with time
    try:
        agents.simulate(t, "gatherer", n=10)  # Koester has no mobility table for it: no borrowed one
    except ValueError:
        pass
    else:
        raise AssertionError("gatherer")


def test_all():
    t = synthetic(n=50, seed=1)
    p = Problem(t, teams=3, hours=1.5, hubs=80, nodes="hubs")
    W = t.prob.shape[1]
    ub = p.bound()
    fit = {}
    for name, algo in {**ALGOS, "levy": levy}.items():  # levy: the field rule, not compared, but valid routes
        seqs = algo(p, rng=np.random.default_rng(0), evals=200)
        routes = p.expand(seqs)
        for cells, times in p.ground(routes):
            r, c = np.divmod(cells, W)
            assert np.all(np.maximum(abs(np.diff(r)), abs(np.diff(c))) <= 2), name  # 16-neighbour steps
            assert t.passable.ravel()[cells].all(), name
            assert np.all(np.diff(times) > 0) and times[-1] <= p.budget, name
            assert cells[-1] == cells[0], name  # back at the base (here: the start)
        fit[name] = p.fitness(seqs)
        m = p.score(routes)
        assert m["pos"] <= ub["pos"] and m["disc"] <= ub["disc"], (name, m, ub)  # one cover: the bound is exact
    for name in ("aco", "ga", "cc", "hgs", "climb"):  # seeded with greedy: never worse
        assert fit[name] >= fit["greedy"] - 1e-12, (name, fit)
    assert fit["aco"] > fit["random"], fit

    # POD = 1 and R = cell / 2, one team: it sees its own cells only, and POS is the prior summed over them
    from mapengine import walk
    p1 = Problem(t, teams=1, hours=1.0, hubs=40, nodes="hubs", sight={c: (15.0, 1.0) for c in walk.COVER})
    routes = p1.expand(ALGOS["greedy"](p1))
    assert np.isclose(p1.score(routes)["pos"], t.prob.ravel()[np.unique(routes[0][0])].sum())
    # the posterior keeps what was not found
    assert np.isclose(p1.posterior(routes).sum(), t.prob.sum() - p1.score(routes)["pos"])
    print("ok", {k: round(v, 4) for k, v in fit.items()}, "bound", round(ub["disc"], 4))


def test_base():
    """A team that starts away from its base walks back to it in the budget."""
    t = synthetic(n=50, seed=1)
    p = Problem(t, teams=2, hours=1.5, hubs=40, starts=[(25, 25), (25, 32)], base=[(25, 25), (25, 25)])
    for cells, times in p.ground(p.expand(ALGOS["greedy"](p))):
        assert cells[-1] == 25 * 50 + 25 and times[-1] <= p.budget


def test_sight():
    """A team sees min(R_source, R_target): 82 m across a meadow, 30 m into a wood from anywhere. The POD is the
    target's, at least SIGHT["way"] on a trail. Two sightings of one cell multiply their misses."""
    from mapengine import walk
    t = synthetic(n=50, seed=1)  # trails: row 25 and the diagonal
    t.cover = np.full(t.prob.shape, walk.COVER.index("meadow"), np.uint8)
    t.cover[:, 30:] = walk.COVER.index("wood")
    t.cover[10, 20] = t.cover[25, 20] = walk.COVER.index("scrub")
    p = Problem(t, teams=1, hours=1.0, hubs=20)

    def seen(r, c):
        ids, _, pd = p.sightings([(np.array([r * 50 + c]), np.zeros(1))])
        return {divmod(int(i), 50): x for i, x in zip(ids, pd)}

    m = seen(10, 29)  # meadow, at the wood's edge
    assert m[10, 27] == 0.8 and (10, 26) not in m  # 60 m and 90 m across the meadow (R 82 m)
    assert (10, 30) in m and (10, 31) not in m  # 30 m and 60 m into the wood (R 30 m)
    w = seen(10, 31)  # in the wood
    assert (10, 30) in w and (10, 29) not in w and (10, 32) in w and (10, 33) not in w
    assert seen(10, 20)[10, 20] == 0.55  # scrub hides: its own POD
    assert seen(25, 20)[25, 20] == 0.83 and seen(25, 27)[25, 27] == 0.83  # on a trail: at least the trail's POD
    ids, pd = np.array([7, 7, 9]), np.array([0.5, 0.8, 0.8])
    assert np.allclose(p.gain(ids, pd), p.prob[ids] * [0.5, 0.4, 0.8])
    assert np.isclose(p.miss(ids, pd)[7], 0.1)


def test_prize_legs():
    """Legs that bend through rich ground: each tree's time is the sum of the steps along its own path, the routes
    stay valid and under the bound."""
    t = synthetic(n=50, seed=1)
    p = Problem(t, teams=2, hours=1.0, hubs=30, nodes="hubs", prize_legs=True, disk_prize=True)
    j = int(np.argmax(np.isfinite(p.T[0]) & (p.T[0] > 600)))  # a leg of more than 10 min
    cells, times = p.path(0, j)
    steps = np.r_[p.hubs[0], cells]
    assert np.isclose(np.asarray(p.G[steps[:-1], steps[1:]]).sum(), times[-1], rtol=1e-5)
    routes = p.expand(ALGOS["greedy"](p))
    for cells, times in routes:
        assert np.all(np.diff(times) > 0) and times[-1] <= p.budget and cells[-1] == cells[0]
    assert p.score(routes)["disc"] <= p.bound()["disc"]


def test_tasks_and_bio():
    """Search tasks: zones have a service walk, every route ends at its base within the budget; coevolution never
    falls below its greedy seed; the NSGA-II front is non-dominated; each MAP-Elites plan is in its box; the GP rule is never below greedy on training."""
    from dataclasses import replace
    from sarfoot.algos import neighbour
    from sarfoot.algos.coev import against, coev, values
    from sarfoot.algos.gp import GREEDY, gp, plan
    from sarfoot.algos.mapelites import STEP, features, mapelites, move
    from sarfoot.algos.nsga2 import nsga2
    p = Problem(synthetic(n=50, seed=1), teams=2, hours=1.5, hubs=60, nodes="tasks")
    assert (p.serv_t > 0).any() and (p.serv_t == 0).any()  # zones and trail stretches
    assert np.all(np.isinf(np.diag(p.T)))
    rng = np.random.default_rng(0)
    seqs = ALGOS["cc"](p, rng, evals=200)
    assert p.fitness(seqs) >= p.fitness(ALGOS["greedy"](p)) - 1e-12
    for cells, times in p.expand(seqs):
        assert cells[-1] == cells[0] and times[-1] <= p.budget + 1e-6 and np.all(np.diff(times) >= 0)
    # each task has one owner, and a sweep can go from either end: the same cells, and twin is its own inverse
    done = p.task[sum(seqs, [])]
    assert len(set(done)) == len(done)
    z = max((i for i in range(len(p.hubs)) if p.feasible([[i], []])[0]), key=lambda i: p.serv_t[i])
    y = int(p.twin[z])
    assert p.feasible([[z], [y]]) == [[z], []] and p.twin[y] == z != y and p.hubs[y] == p.exit[z] and p.exit[y] == p.hubs[z]
    assert np.array_equal(np.r_[p.hubs[z], p.serv[z][0]], np.r_[p.hubs[y], p.serv[y][0]][::-1])
    # the moves between teams keep one owner per task: insert is a transfer, replace a swap
    n, h = next((n, x[0][0]) for n in range(30) if (x := neighbour(p, [[], []], 0, "insert", 0, n)))  # the nearest that fits
    assert neighbour(p, [[], [h]], 0, "insert", 0, n) == [[h], []]
    other = next(j for j in range(p.n_ends, len(p.hubs)) if p.task[j] != p.task[h] and p.feasible([[j], []])[0])
    swaps = [neighbour(p, [[other], [h]], 0, "replace", 0, n) for n in range(30)]
    assert p.feasible([[h], [other]]) in swaps
    # HGS: a clone has distance 0 and loses to an equally good plan that is different
    from sarfoot.algos.hgs import biased, legs
    assert legs(p, seqs) == legs(p, seqs[::-1]) != legs(p, [[], []])  # the same base: the teams' order does not count
    b = biased([1.0, 0.9, 0.9, 0.8], np.array([[0, 0, 1, 1], [0, 0, 1, 1], [1, 1, 0, 1], [1, 1, 1, 0]], float), 1, 1)
    assert b[2] < b[1]
    one, two = [ALGOS["climb"](p, evals=400) for _ in range(2)]  # deterministic
    assert one == two and p.fitness(one) >= p.fitness(ALGOS["greedy"](p))
    F = np.array([(-d, h) for _, d, h in nsga2(p, rng, evals=120, pop=12)])
    assert not any((F[i] <= F[j]).all() and (F[i] < F[j]).any() for i in range(len(F)) for j in range(len(F)))
    grid = mapelites(p, rng, evals=120, pop=12)
    assert len(grid) > 1 and max(e[1] for e in grid.values()) >= p.fitness(ALGOS["greedy"](p)) - 1e-12
    for box, (s, *f) in grid.items():  # each plan is in its own box, with its own scores
        assert np.allclose(f, features(p, s)) and box == (int(f[1] / STEP[0]), int(f[2] / STEP[1]))
    q = Problem(replace(p.terrain, prob=p.terrain.prob[::-1] / p.terrain.prob.sum()), teams=2, hours=1.5, hubs=60)
    assert move(p, p, one) == one
    ends = lambda r, plan: [[(r.hubs[i], r.exit[i]) for i in s] for s in plan]
    assert all(set(b) <= set(a) for a, b in zip(ends(p, one), ends(q, move(p, q, one))))
    # coevolution against priors: the disc of each prior from one simulation; no worse than greedy, its first host
    S = np.column_stack([p.prob, q.prob, (p.prob + q.prob) / 2])
    v = values(p, S, one)
    assert np.isclose(v[0], p.fitness(one)) and np.isclose(v[2], v[:2].mean())  # disc is linear in the prior
    ref = np.maximum(v, values(p, S, ALGOS["greedy"](p)))
    robust, y = coev(p, S, ref, rng, evals=120, pop=10)
    worst = against(p, S, ref).fitness
    assert worst(robust) >= worst(ALGOS["greedy"](p)) - 1e-12 and np.isclose(y.sum(), 1)
    assert p.feasible(robust) == robust
    tree, f = gp([p], rng, evals=60, pop=10)
    assert f >= 1 - 1e-9 and p.fitness(plan(p, tree)) >= p.fitness(plan(p, GREEDY)) - 1e-12


def test_stretches():
    """An L task walks its trail stretch step by step, at the graph's times; no trail cell is in two tasks; a team can do
    every task alone in the budget, in one direction at least; the cached sightings are the fresh ones."""
    t = synthetic(n=50, seed=1)  # trails: row 25 and the diagonal, one junction
    t.elev[:] = 500 + 0.1 * np.arange(50) * t.cell  # a slope of 10 %: the two directions differ
    p = Problem(t, teams=2, hours=1.5, hubs=500)
    ways = [i for i in range(p.n_ends, len(p.hubs)) if p.kind[i] == "L"]
    one = [i for i in ways if p.task[i] == i]
    cells = np.concatenate([p.area[i] for i in one])
    assert len(one) >= 3 and len(set(cells)) == len(cells) and t.trail.flat[cells].all()
    for i in ways:
        w = np.r_[p.hubs[i], p.serv[i][0]]
        r, c = np.divmod(w, 50)
        assert t.trail.flat[w].all() and w[-1] == p.exit[i] and (np.maximum(abs(np.diff(r)), abs(np.diff(c))) == 1).all()
        assert np.isclose(np.asarray(p.G[w[:-1], w[1:]]).sum(), p.serv_t[i])
    from dataclasses import replace
    t2 = replace(t, trail=np.zeros_like(t.trail))  # a stub of 2 cells, all within R of the trail: no task, no value lost
    t2.trail[25, 5:45] = 1
    t2.trail[26:28, 20] = 1
    q = Problem(t2, teams=2, hours=3.0, hubs=500, plan=False)
    ways = [i for i in np.unique(q.task) if q.kind[i] == "L"]
    assert all((np.r_[q.hubs[i], q.serv[i][0]] // 50 <= 26).all() for i in ways)
    assert set(np.concatenate([q.area[i] for i in ways])) == set(np.flatnonzero(t2.trail))
    short = Problem(t, teams=1, hours=0.5, hubs=500)
    fits = np.array([bool(short.feasible([[i]])[0]) for i in range(len(short.hubs))])
    assert (fits | fits[short.twin])[short.n_ends:].sum() == len(short.hubs) - short.n_ends
    routes = p.expand(ALGOS["greedy"](p))
    a = p.sightings(routes)
    p._seen.clear()
    assert all(np.array_equal(x, y) for x, y in zip(a, p.sightings(routes)))


def test_points_and_cuts():
    """OSM tags to P kinds; a point becomes a P task, a cut line splits a zone and no zone holds its cells."""
    from sarfoot.terrain import CUTS, POINTS

    def kind(t):
        return next((k for k, f in POINTS.items() if f(t)), None)
    assert kind({"name": "Malga Fratte"}) == "hut" and kind({"name": "Seiser Alm"}) == "hut"
    assert kind({"tourism": "alpine_hut"}) == "hut" and kind({"building": "cabin"}) == "hut"
    assert kind({"highway": "track", "name": "Malga Fratte"}) is None  # a road named after the malga
    assert kind({"amenity": "shelter", "shelter_type": "public_transport"}) is None  # a bus stop
    assert kind({"man_made": "water_well"}) == "well" and kind({"natural": "cave_entrance"}) == "cave"
    assert CUTS({"waterway": "stream"}) and CUTS({"power": "line"}) and not CUTS({"waterway": "stream", "tunnel": "culvert"})
    t = synthetic(n=50, seed=1)
    W = t.prob.shape[1]
    t.points = [(10 * W + 15, "hut")]
    t.cuts = np.zeros_like(t.passable)
    t.cuts[:, 35] = True
    p = Problem(t, teams=2, hours=1.5, hubs=500, nodes="tasks")
    i = p.kind.index("P:hut")
    assert p.hubs[i] == 10 * W + 15 and p.prize[i] > 0
    zones = [a for a, k in zip(p.area, p.kind) if k == "Z"]
    assert not any(np.any(a % W == 35) for a in zones)
    assert not any(np.any(a % W < 35) and np.any(a % W > 35) for a in zones)
    assert kind({"building": "ruins"}) == kind({"amenity": "hunting_stand"}) == "shelter" and kind({"building": "yes"}) is None
    t.points = [(10 * W + 15, "hut"), (10 * W + 16, "hut"), (10 * W + 17, "lookout"), (12 * W + 25, "hut")]  # cells of 30 m
    q = Problem(t, teams=2, hours=1.5, hubs=500, nodes="tasks", plan=False)
    huts = [q.area[i].tolist() for i in np.unique(q.task) if q.kind[i] == "P:hut"]
    assert sorted(huts) == [[10 * W + 15, 10 * W + 16], [12 * W + 25]] and q.kind.count("P:lookout") == 1
    # the line is walked: an L:line task enters at one end of its piece and walks it, one row a step
    j = next(i for i, k in enumerate(p.kind) if k == "L:line" and len(p.area[i]) > 3)
    walk_ = np.r_[p.hubs[j], p.serv[j][0]]
    assert sorted(walk_) == sorted(p.area[j]) and np.all(np.abs(np.diff(walk_ // W)) == 1) and p.serv_t[j] > 0
    # the check of the hut: standing on it adds a sighting with POD 1; passing by does not
    hut = p.hubs[i]
    ids, _, pr = p.sightings([(np.array([hut]), np.zeros(1))])
    assert np.isclose(pr[ids == hut].max(), 1) and (ids == hut).sum() == 2
    ids, _, pr = p.sightings([(np.array([hut + 1]), np.zeros(1))])
    assert pr[ids == hut].max() < 1
    assert p.score(p.expand([[i], []]))["pos"] <= p.bound()["pos"]


def test_hasty():
    """Off the trails a team searches at most at search_kmh; on a trail it walks at Tobler's speed."""
    t = synthetic(n=50, seed=1)
    p = Problem(t, teams=1, hours=1.0, hubs=20, search_kmh=2.0)
    G = p.G.tocoo()
    kmh = p._run(G.row, G.col) / G.data * 3.6
    tr = t.trail.ravel()
    on = (tr[G.row] > 0) & (tr[G.col] > 0)
    assert kmh[~on].max() <= 2.0 + 1e-4 and kmh[on].max() > 4.0


def test_plausible():
    """The archive of behaviours: each explains the tables at least as well as the start, one per box of the mix."""
    from sarfoot import agents
    from sarfoot.algos.coev import scenarios
    start = agents.PARAMS["hiker"]
    v = agents._vec(start)
    assert np.allclose(agents._vec(agents._par(v)), v)
    f = lambda par: abs(par["pace"] - 0.5)  # says nothing about the mix: many boxes
    found = agents.plausible(f, start, np.random.default_rng(0), evals=240)
    assert len(found) > 5 and all(fv <= f(start) and f(par) == fv for par, fv in found)
    assert len({tuple((np.array(par["mix"][1:]) / 0.2).astype(int)) for par, _ in found}) == len(found)
    t = synthetic(n=50, seed=1)
    if t.category is not None:
        S = scenarios(t, ("hiker",), (0.05,), (0.6,), n=300, behaviours=[par for par, _ in found[:3]])
        assert len(S) == 4 and all(np.isclose(q.sum(), 1) for q in S.values())


def test_population():
    """The evolving population: the genes stay in their bounds, a higher pull stops more people on high-PDEN ground, and the
    evolved generation is no further from the target than the founders."""
    from sarfoot import agents, population, prior
    t = synthetic(n=50, seed=1)
    rng = np.random.default_rng(0)
    if t.category is None:
        t.category = rng.integers(len(prior.CATEGORIES), size=t.prob.shape).astype(np.uint8)
    x = population.founders(500, rng)
    assert x.shape == (500, len(agents.GENES)) and (x >= population.G_LO).all() and (x <= population.G_HI).all()
    best, log = population.evolve([t], rng, n=500, gens=6)
    assert (best >= population.G_LO).all() and (best <= population.G_HI).all() and min(log) <= log[0]
    pden = prior.pden("hiker")[t.category.ravel()]

    def mean_pden(pull):
        x[:, list(agents.GENES).index("pull")] = pull
        (pos,), cell, gone, hours = agents._run(t, "hiker", 500, (None,), "temperate", 0, x)
        assert np.isfinite(hours).all()
        return pden[cell[pos[~gone]]].mean()

    assert mean_pden(2.0) > mean_pden(0.0)
    # the time moving starts when the person is lost, not at the IPP: who hikes 1 h first does not stop there
    d = t.distance_km().ravel()
    x[:, list(agents.GENES).index("before")] = 0
    (p0,), cell, _, h0 = agents._run(t, "hiker", 500, (None,), "temperate", 0, x)
    x[:, list(agents.GENES).index("before")] = 1
    (p1,), _, _, h1 = agents._run(t, "hiker", 500, (None,), "temperate", 0, x)
    still = h1[:, 1] <= agents.PARAMS["hiker"]["min_h"] + 1e-9
    assert still.any() and np.median(d[cell[p1[still]]]) > np.median(d[cell[p0[still]]])


def test_bridge_and_tunnel():
    t = synthetic(n=50, seed=1)
    n = t.prob.shape[0]
    t.elev[:] = 500.0
    t.elev[:, 20:23] -= 120.0  # a gorge across the grid: no way over at level 0, 120 m deep
    t.passable[:] = True
    t.trail[:] = 0
    t.trail[25, :20] = t.trail[25, 23:] = 1
    t.levels = [{"cells": np.arange(25 * n + 19, 25 * n + 24), "level": 1, "grade": 1}]
    p = Problem(t, teams=1, hours=2.0, hubs=40, starts=[(25, 5)])
    assert len(p.node_cell) == n * n + 5 and (p.node_level[n * n:] == 1).all()
    far = 25 * n + 40
    from scipy.sparse.csgraph import dijkstra
    G = t.graph()
    assert np.isfinite(dijkstra(G, indices=25 * n + 5)[far])
    t.levels = None
    assert not np.isfinite(dijkstra(t.graph(), indices=25 * n + 5)[far])


def test_bridge_end():
    """An agent with a bearing does not jump for ever between the two nodes (ground, bridge) at a bridge end: here every
    other way out is behind it (it goes east, the ground ends there and the bridge goes back west)."""
    from sarfoot import agents
    t = synthetic(n=50, seed=1)
    n = t.prob.shape[0]
    t.elev[:] = 500.0
    t.passable[:] = False
    t.passable[25, :26] = True
    t.trail[:] = 0
    t.trail[25, :26] = 1
    t.levels = [{"cells": np.arange(25 * n + 20, 25 * n + 26), "level": 1, "grade": 1}]
    t.start = (25, 25)
    par = {**agents.PARAMS["hiker"], "mix": (0, 0, 1)}
    assert np.isclose(agents.simulate(t, "hiker", n=300, par=par)[0].sum(), 1)


def test_rake():
    """Raking puts Koester's share on every distance bin (truncated to the circle), whatever the factor; nothing goes
    outside. Every victim's bins hold shares that sum to 1."""
    from sarfoot import prior
    rng = np.random.default_rng(0)
    n = 40000
    d = 3.1 * np.sqrt(rng.random(n))  # cells spread evenly on the 'medium' disk: Koester's median, 3.1 km
    inside = np.ones(n, bool)
    inside[:500] = False
    p = prior.rake(rng.random(n), inside, *prior.distance_bins(d))
    assert np.isclose(p.sum(), 1) and p[:500].max() == 0
    assert np.isclose(p[d < 1.1].sum(), 0.5, atol=1e-4)  # Koester's 25 % of 50 %: half within 1.1 km
    for v in prior.VICTIMS:
        b, share = prior.distance_bins(d, v)
        assert np.isclose(share.sum(), 1) and (share >= 0).all() and b.max() < len(share), v


def test_radial():
    """Koester's ring mass on an even disk (its equal-area distance is the straight one): exactly his 25 % within 1.1 km
    and 50 % within 3.1 km, and the IPP cell has the most (no donut hole: Lost Person Behavior pp. 64-67). The density
    never rises outward.
    A blend of two categories (p. 315): its median lies between theirs, its cdf is the weighted mean."""
    from sarfoot import prior
    from sarfoot.prior import equal_area_km
    r, c = np.mgrid[-320:321, -320:321]
    d = np.hypot(r, c).ravel() * 10.0  # m, 10 m cells
    inside = d <= 3100
    e = equal_area_km(d, inside, 10.0, 3.1)
    m = prior.ring_mass(e, 10.0, "hiker")
    assert np.isclose(m[inside & (e <= 1.1)].sum(), 0.25, atol=1e-3) and np.isclose(m.sum(), 0.5, atol=1e-4)  # the disk of whole cells
    assert np.isclose(m[np.argmin(d)], m.max()) and m[~inside].max() == 0
    assert (np.diff(m[inside][np.argsort(e[inside])]) <= 1e-12).all()  # no hole, no step up
    assert np.allclose(prior.ppf(prior.cdf(np.array(prior.Q[:-1]) * 3)), np.array(prior.Q[:-1]) * 3, atol=1e-3)
    b = "hunter:0.5,despondent:0.5"
    assert prior.quantiles("despondent")[1] < prior.quantiles(b)[1] < prior.quantiles("hunter")[1]
    assert np.isclose(prior.cdf(2.0, b), (prior.cdf(2.0, "hunter") + prior.cdf(2.0, "despondent")) / 2)


def test_terrain_tables():
    """Each category has its own distances on each terrain; no table is an error, not the hiker's; no donut hole."""
    from sarfoot import prior
    assert prior.quantiles("dementia", "flat") == (0.3, 1.0, 2.4, 12.8) != prior.quantiles("hiker", "flat")
    for victim, env, climate in (("gatherer", "flat", "temperate"), ("climber", "mountainous", "dry")):
        try:
            prior.quantiles(victim, env, climate)
        except ValueError:
            continue
        raise AssertionError(f"{victim}: Koester has no {env} {climate} table")
    for (env, climate), km in prior.KM.items():
        for v in km:
            q = prior.quantiles(v, env, climate)
            assert np.allclose(prior.cdf(np.array(q), v, env, climate), prior.Q, atol=1e-6), (v, env, climate)
            d = np.linspace(1e-3, q[0], 200)
            density = np.diff(prior.cdf(d, v, env, climate)) / np.diff(d ** 2)
            assert (density > 0).all() and density.argmax() == 0, (v, env, climate)


def test_zone_rate():
    """A zone is swept at Koester's rate for a searchable segment (p. 311: 32-65 ha in 2-6 h)."""
    p = Problem(synthetic(), nodes="tasks", plan=False)
    z = [i for i, k in enumerate(p.kind) if k == "Z" and p.serv_t[i] > 1800]
    ha = np.array([p.area[i].size for i in z]) * p.terrain.cell ** 2 / 1e4
    rate = np.median(ha / p.serv_t[z] * 3600)
    assert z and 32 / 6 <= rate <= 65 / 2, rate
    det = (p.prob * p.pod).reshape(p.shape)
    whole, cut = p._tasks(det), p._tasks(det, sweep_s=1800.0)  # a long sweep is cut: no cell or value lost
    assert max(t[-1] for _, t in cut[2] if len(t)) <= 1800 + 60 and len(cut[0]) > len(whole[0])
    assert np.isclose(cut[3].sum(), whole[3].sum()) and sum(map(len, cut[4])) == sum(map(len, whole[4]))
    from scipy.ndimage import label
    assert not any(p.blocked.flat[g].any() for tasks in (whole, cut) for g, k in zip(tasks[4], tasks[5]) if k == "Z")
    for tasks in (whole, cut):  # CNSAS p. 17: each point of a zone reachable from each other
        for g in (g for g, k in zip(tasks[4], tasks[5]) if k == "Z"):
            m = np.zeros(p.shape, bool)
            m.flat[g] = True
            assert label(m)[1] == 1


def test_lanes_follow_contour():
    """On a plane, a zone's lanes are level: rows, columns or diagonals, by the slope's direction."""
    t = synthetic(n=60)
    t.trail[:] = 0
    r, c = np.mgrid[:60, :60]
    for z in (r, c, r + c, r - c):
        t.elev = (5.0 * z).astype(np.float32)
        p = Problem(t, nodes="tasks", plan=False)
        i = max((i for i, k in enumerate(p.kind) if k == "Z"), key=lambda i: len(p.serv[i][0]))
        steps = np.diff(z.flat[np.r_[p.hubs[i], p.serv[i][0]]])
        assert (steps == 0).mean() > 0.7, (steps == 0).mean()


def test_hub():
    """The soft hub search scales the mass by (1 - POD) at the IPP, less outward, with
    the effort (the coverage summed over the area) of the hard disk."""
    from sarfoot import prior, terrain
    t = terrain.synthetic()
    t.category = np.zeros(t.elev.shape, np.uint8)
    p0, p1 = (prior.model(t, hub_pod=pod)[1] for pod in (0, 0.5))
    h, ins = p1["hub"], p0["inside"]
    assert np.allclose(p1["p"], p0["p"] * h / (p0["p"] * h).sum()) and np.isclose(h[ins].min(), 0.5, atol=0.01)
    effort = -np.log(h[ins]).sum() * (t.cell / 1000) ** 2  # km²: coverage over the area
    assert np.isclose(effort, -np.log(0.5) * np.pi * prior.HUB_KM ** 2, rtol=0.05)


def test_pden():
    """Jacobs' PDENs, mixed by the hiker's status (22 % injured or dead), fitted to Koester's hiker shares: the features
    keep the mix, the rest one residual; the US areas they imply (share / PDEN) sum to 1 and give back Koester's shares.
    A victim outside Jacobs' group (dementia) gets his own share over the hiker's US area."""
    from sarfoot import prior
    p, s = prior.pden("hiker"), prior.shares("hiker")
    ix = {c: i for i, c in enumerate(prior.CATEGORIES)}
    assert np.isclose(p[ix["linear"]], 0.78 * 5 + 0.22 * 7)
    assert p[ix["field"]] == p[ix["woodland"]] < 1 < p[ix["structure"]]
    a = s / p  # the implied US area share of each category
    feat = [ix[c] for c in prior.FEATURES]
    assert np.isclose(a[ix["structure"]], a[ix["road"]])  # the same US area
    assert a[feat].sum() < 1 and np.isclose(a.sum(), 1)
    d, sd = prior.pden("dementia"), prior.shares("dementia")
    assert np.allclose(d[feat], sd[feat] / a[feat]) and np.isclose((sd / d).sum(), 1)
    c = prior.pden("climber")  # 11 finds: a blank says nothing, thus the rest's PDEN, not 0
    assert c[ix["road"]] == c[ix["structure"]] == c[ix["field"]] > 0
    for v in prior.VICTIMS:
        assert (prior.pden(v) > 0).all() and sum(prior.VICTIMS[v]["find"].values()) in range(97, 103), v


def test_low_drainage():
    """A low drainage or shore gets the larger of its PDEN and the low-point factor; a low trail gets the product."""
    from sarfoot import prior
    ix = {c: i for i, c in enumerate(prior.CATEGORIES)}
    p, lo = prior.pden("hiker"), prior.mixed(prior.RELIEF[0][1])
    f = prior.factor(np.array([ix["drainage"], ix["drainage"], ix["linear"]]), np.array([0.1, 0.5, 0.1]))
    assert np.allclose(f, [max(p[ix["drainage"]], lo), p[ix["drainage"]], p[ix["linear"]] * lo])


def test_climbers():
    """A ring of cliffs round the IPP: hikers stay inside, climbers cross it (the teams and the lost person)."""
    from sarfoot import prior
    t = synthetic(n=50, seed=1)
    t.elev[:], t.trail[:] = 500, 0
    r, c = np.mgrid[:50, :50]
    ring = np.maximum(abs(r - t.start[0]), abs(c - t.start[1])) == 8
    t.passable, t.cliff = ~ring, ring
    for who, crosses in (("hiker", False), ("climber", True)):
        assert Problem(t, 1, 4.0, profile=who, plan=False).reach.reshape(50, 50)[0, 0] == crosses
        assert prior.walk_time(t, who)[1][0, 0] == crosses


def test_mix():
    """A blend's prior is the sum of the categories' maps, each weighted by its share of finds in the circle; a wrong
    category or weight is an error."""
    from sarfoot import prior, terrain
    t = terrain.synthetic()
    t.category = np.random.default_rng(0).integers(0, 10, t.elev.shape).astype(np.uint8)
    t.koester["radius_km"] = 1.2
    run = lambda v: prior.model(t, v, hub_pod=0)[1]
    a, b, m = run("hunter"), run("child1-3"), run("hunter:3,child1-3:1")
    w = np.array([0.75 * prior.cdf(1.2, "hunter"), 0.25 * prior.cdf(1.2, "child1-3")])
    assert np.allclose(m["p"], (w[0] * a["p"] + w[1] * b["p"]) / w.sum()) and np.isclose(m["row"], 1 - w.sum())
    for bad in ("average", "hunter:0", "hunter:x", "hunter:nan", "hunter,hunter", ""):
        try:
            prior.mix(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_rest_of_world():
    """A search that finds nobody raises the ROW (Koester p. 313) and keeps the odds: 5 % outside, half of the inside
    searched: 0.05 / (0.05 + 0.95 x 0.5). The hub search does the same."""
    from dataclasses import replace

    from sarfoot import prior
    p = Problem(replace(synthetic(n=50, seed=1), row=0.05), teams=2, hours=1.5, hubs=40)
    routes = p.expand(ALGOS["greedy"](p))
    t, pos = p.searched(routes), p.score(routes)["pos"]
    assert np.isclose(t.prob.sum(), 1) and np.isclose(t.row, 0.05 / (0.05 + 0.95 * (1 - pos))) and t.row > 0.05
    assert np.isclose(prior.rest_of_world(0.05, 0.5), 0.05 / 0.525) and prior.rest_of_world(0.0, 0.5) == 0


def test_relief():
    """Jacobs' relief factor, mixed by the status: a valley floor gets the low-point PDEN, a summit the high-point one,
    flat ground and mid-slope x1."""
    from sarfoot import prior
    x = np.linspace(-1, 1, 201)
    elev = 100 * np.cos(np.pi * x)[None, :].repeat(50, 0)  # a ridge at the centre, valleys at the edges
    from mapengine.sar import rank
    f = prior.relief(rank(elev, 10.0, 0.5))
    (_, lo), (_, hi) = prior.RELIEF
    assert f[25, 100] == prior.mixed(hi) and f[25, 0] == prior.mixed(lo) and f[25, 50] == 1
    assert (prior.relief(rank(np.zeros((20, 20)), 10.0)) == 1).all()


def test_equal_area():
    """Koester's rings on the isochrones: with the walking time the straight distance, the equal-area distance is the
    straight one (a disk); a slow half (t x 4) gets the outer rings."""
    from sarfoot.prior import equal_area_km
    r, c = np.mgrid[-100:101, -100:101]
    d = np.hypot(r, c).ravel() * 10.0  # m, 10 m cells
    inside = d <= 1000
    assert np.allclose(equal_area_km(d, inside, 10.0, 1.0)[inside], d[inside] / 1000, atol=0.012)
    t = np.where(c.ravel() < 0, 4 * d, d)
    e = equal_area_km(t, inside, 10.0, 1.0)
    assert e[inside & (c.ravel() >= 0)].max() < e[inside & (c.ravel() < 0)].max() and np.isnan(e[~inside]).all()
    extra = np.r_[inside, np.ones(500, bool)]  # extra nodes (bridges, tunnels) add area: r stays inside the radius
    assert np.nanmax(equal_area_km(np.r_[d, np.full(500, 1e6)], extra, 10.0, 1.0)) < 1.0


def test_water_shore():
    """Koester's water finds are on the shore: the cells next to a lake or river, not the water."""
    from mapengine import walk
    from mapengine.sar import categories

    from sarfoot import prior
    cover = np.zeros((5, 9), np.uint8)
    cover[:, 4] = walk.COVER.index("water")
    cat = categories(cover, None, None, None, cover.shape, 10.0)
    w = prior.CATEGORIES.index("water")
    assert (cat[:, 3] == w).all() and (cat[:, 5] == w).all() and (cat[:, 0] != w).all()


def test_steep_ground_soft():
    """A searcher cannot climb a cliff or swim, but a subject falls or drowns there: steep cells and the lake get prior mass."""
    from sarfoot import prior, terrain
    t = terrain.synthetic()
    t.category = np.zeros(t.elev.shape, np.uint8)
    n = t.elev.shape[0]
    spike = tuple(np.argwhere(t.passable & (t.trail == 0))[-1])  # off the trails (they have no slope limit)
    t.elev = t.elev.copy()
    t.elev[spike] += 500  # a pillar: no edge in or out
    from scipy.sparse.csgraph import dijkstra
    assert not np.isfinite(dijkstra(t.graph(), indices=t.start[0] * n + t.start[1])[spike[0] * n + spike[1]])
    m = prior.model(t)[0][0]
    assert m[spike] > 0 and m[~t.passable].sum() > 0 and np.isclose(np.nansum(m), 1)


def test_report_and_plots(tmp_path=None):
    """The report and the figures run on the synthetic terrain, and the shared tables sum to the map's mass."""
    import tempfile
    from pathlib import Path

    from sarfoot import poa, prior, terrain
    t = terrain.synthetic()
    t.category = np.zeros(t.elev.shape, np.uint8)
    t.koester = {**t.koester, "radius_km": 1.2}  # the synthetic scenario has no circle: the figures need one
    maps, parts = prior.model(t)
    mod = prior.composite(maps)
    assert np.isclose(prior.category_mass(t, mod).sum(), 1) and np.isclose(sum(prior.elevation_split(t, mod)), 1)
    poa.report(t, t.prob, mod, "hiker", parts)
    out = Path(tmp_path or tempfile.mkdtemp())
    from dataclasses import replace
    sp = Problem(replace(t, prob=mod), teams=6, hours=1.0, hubs=40, nodes="tasks")
    poa.plot(t, t.prob, maps, parts, out / "poa.pdf", search=sp, plan=ALGOS["greedy"](sp), plan_name="greedy")
    poa.plot_easiest(t, out / "easiest.pdf")
    assert all((out / f).read_bytes()[:4] == b"%PDF" for f in ("poa.pdf", "easiest.pdf"))


if __name__ == "__main__":
    test_report_and_plots()
    test_steep_ground_soft()
    test_agents()
    test_all()
    test_base()
    test_sight()
    test_hasty()
    test_prize_legs()
    test_tasks_and_bio()
    test_stretches()
    test_points_and_cuts()
    test_bridge_and_tunnel()
    test_bridge_end()
    test_plausible()
    test_population()
    test_rake()
    test_radial()
    test_terrain_tables()
    test_zone_rate()
    test_lanes_follow_contour()
    test_hub()
    test_equal_area()
    test_pden()
    test_low_drainage()
    test_climbers()
    test_mix()
    test_rest_of_world()
    test_relief()
    test_water_shore()
