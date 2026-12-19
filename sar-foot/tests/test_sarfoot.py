"""python -m tests.test_sarfoot (or pytest): the simulator's sums and every planner's routes."""
import numpy as np

from sarfoot import ALGOS, Problem, synthetic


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
    p = Problem(t, teams=3, hours=1.5, sweep_m=60, pod=0.8, hubs=80)
    W = t.prob.shape[1]
    fit = {}
    for name, algo in ALGOS.items():
        seqs = algo(p, rng=np.random.default_rng(0), evals=200)
        routes = p.expand(seqs)
        for cells, times in p.ground(routes):
            r, c = np.divmod(cells, W)
            assert np.all(np.maximum(abs(np.diff(r)), abs(np.diff(c))) <= 2), name  # 16-neighbour steps
            assert t.passable.ravel()[cells].all(), name
            assert np.all(np.diff(times) > 0) and times[-1] <= p.budget, name
        fit[name] = p.fitness(seqs)
    for name in ("aco", "pso", "gwo", "ga"):  # seeded with greedy: never worse
        assert fit[name] >= fit["greedy"] - 1e-12, (name, fit)
    assert fit["aco"] > fit["random"], fit

    # pod = 1, one team: POS is the prior summed over the distinct cells it saw
    p1 = Problem(t, teams=1, hours=1.0, sweep_m=30, pod=1.0, hubs=40)
    routes = p1.expand(ALGOS["greedy"](p1))
    assert np.isclose(p1.score(routes)["pos"], t.prob.ravel()[np.unique(routes[0][0])].sum())
    # the posterior keeps what was not found
    assert np.isclose(p1.posterior(routes).sum(), t.prob.sum() - p1.score(routes)["pos"])
    print("ok", {k: round(v, 4) for k, v in fit.items()})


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
    The average subject is a blend of the five distributions (p. 315): its median lies between theirs."""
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
    med = [prior.quantiles(v)[1] for v in ("hiker", "gatherer", "hunter", "climber", "dementia")]
    assert min(med) < prior.quantiles("average")[1] < max(med)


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
    assert p[ix["field"]] == p[ix["woodland"]] == p[ix["structure"]] < 1
    a = s / p  # the implied US area share of each category
    feat = [ix[c] for c in prior.JACOBS]
    assert a[feat].sum() < 1 and np.isclose(a.sum(), 1)
    d, sd = prior.pden("dementia"), prior.shares("dementia")
    assert np.allclose(d[feat], sd[feat] / a[feat]) and np.isclose((sd / d).sum(), 1)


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
    poa.plot(t, t.prob, maps, parts, out / "poa.png")
    poa.plot_easiest(t, out / "easiest.png")
    assert (out / "poa.png").stat().st_size > 0 and (out / "easiest.png").stat().st_size > 0


if __name__ == "__main__":
    test_report_and_plots()
    test_steep_ground_soft()
    test_agents()
    test_all()
    test_bridge_and_tunnel()
    test_rake()
    test_radial()
    test_hub()
    test_equal_area()
    test_pden()
    test_relief()
    test_water_shore()
