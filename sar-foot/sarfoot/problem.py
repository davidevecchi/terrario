"""The search problem every algorithm solves, and the one simulator that scores them all.

A foot search is a team orienteering problem with time-discounted prizes on a walking-time graph:
- hubs: the peaks of the detectable prior (prior x POD, summed over ~150 m) that a team can reach and come back from;
- a team walks start -> hub -> hub ... -> base on the fastest paths, and it is back at its base by the end of the budget;
- off the trails it searches at search_kmh; on a trail it walks at Tobler's speed (a hasty search);
- a team acts as one searcher: from cell s it sees cell c within min(R_s, R_c) (SIGHT: the vegetation at either end
  blocks the view), and it finds a person there with POD_c (the vegetation that hides the person; on a trail or road
  at least SIGHT["way"]).

Metrics (SAREnv, Grontved et al. 2025, Eqs. 4-8, in walking time instead of drone distance):
- pos:  probability of success, sum over the sightings of p * POD * prod(1 - POD of the earlier sightings of the cell)
        (POD = 1: SAREnv's likelihood L);
- disc: the same, each find discounted by lam^t, t in hours, lam = 0.05^(1/hours) (Eq. 6): the fitness;
- found: the expected share of sampled lost persons found, and their mean time to the first sighting.
bound() gives the upper bound on pos and disc that no plan can beat (search theory's optimal allocation).
"""
from dataclasses import replace

import numpy as np
from mapengine import walk
from scipy import ndimage, sparse
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .prior import rest_of_world

# Sight range R (m) and POD per pass inside R, per cover class (mapengine.walk.COVER): one searcher in daylight, a
# lying or sitting adult in dark clothes (the medium-visibility "blue" adult manikin). R is the average maximum
# detection range (AMDR); POD = W / 2R, with W = Cf x AMDR (Koester et al. 2014: Cf 1.6 for medium visibility, 1.1
# for low). AMDR: Koester, Cooper, Frost & Robe 2004 (USCG), Tables 11-1 to 11-3, blue adult manikin.
SIGHT = {
    "wood": (30, 0.8),       # forest in spring and summer: AMDR 25, 27, 32, 34 m at four sites (median 30)
    "open_wood": (82, 0.8),  # broadleaf forest without leaves (Shenandoah, winter): AMDR 82 m
    "scrub": (29, 0.55),     # the densest site (Gifford Pinchot: tall ground cover, dense trees): AMDR 29 m, W/AMDR 1.1
    "built": (29, 0.55),     # no measurement; buildings block the view: as the densest site, not as open ground
    # Open ground has no measurement. The largest measured AMDR is a lower bound for R there.
    "meadow": (82, 0.8), "scree": (82, 0.8), "rock": (82, 0.8), "wetland": (82, 0.8),
    "water": (82, 0.8),
    "default": (82, 0.8),    # no cover data: as open_wood (the walk model gives both the same factor)
    # A person on a trail or road (any walkable way: terrain.trail > 0) is not hidden by the cover: the POD there is
    # at least this. Koester 2020: clues on the trail, daylight, found 100 % (high visibility) and 83 % (low); an
    # adult is larger than a clue. R stays the cover's: a long view along the trail needs a ray, not a disk.
    "way": 0.83,
}


class Problem:
    def __init__(self, terrain, teams=4, hours=4.0, hubs=300, hub_m=150.0, starts=None, base=None, victims=None,
                 profile="hiker", search_kmh=2.0, sight=None, plan=True, prize_legs=False, disk_prize=False,
                 nodes="hubs"):
        """terrain: a Terrain. starts: one (row, col) per team, default the IPP for all. base: one (row, col) per team,
        where the team must be back by the end of the budget; default its start (at a shift change: the base, while
        starts are where the teams are now). victims: flat cell indices.
        profile: the rescuers' walk profile (mapengine.walk: "hiker" or "climber").
        search_kmh: the speed cap off the trails, where a team searches (Koester's worked example: 2 km/h). On a trail
        the team walks at Tobler's speed (a hasty search). None: no cap.
        sight: {cover class: (R m, POD)} to change rows of SIGHT (e.g. night: Koester 2020 gives W x 0.34), and
        "way": the POD floor on trails and roads (night: 0.43, his low-visibility clue on the trail).
        plan: False stops before the hub trees (GBs on a 10 m grid): the maps, the hubs and bound() only, for figures.
        prize_legs: a leg between two hubs takes the path of least time / (1 + rate / price), not of least time: rate is
        the gain per second of walking into a cell, price the bound's gain per second of the last pass (the shadow
        price of search time). A leg then bends through rich ground when that pays. Off by default: no gain on
        dataset 21 (wiki Results).
        disk_prize: a hub's prize is the detectable prior within its sight range R (what the team sees there);
        False: within the hub_m square. hub_m sets the spacing of the hubs in both cases.
        nodes: "hubs" (peaks of the prior) or "tasks" (zones, trail stretches and points, as CNSAS and the TAS cell cut
        an area: _tasks); hubs caps their number, by value (every point in the reach stays). A node has an entry, an exit and a service walk between them."""
        self.terrain, self.teams, self.budget, self.search_kmh = terrain, teams, hours * 3600.0, search_kmh
        self.lam = 0.05 ** (1 / hours)
        H, W = self.shape = terrain.prob.shape
        self.prob = terrain.prob.ravel()
        self.victims = np.asarray([] if victims is None else victims, int)

        sight = {**SIGHT, **(sight or {})}
        R, P = np.array([sight[c] for c in walk.COVER], float).T
        cover = np.zeros(H * W, int) if terrain.cover is None else terrain.cover.ravel()
        self.R, self.pod = R[cover], P[cover]  # per ground cell
        self.pod = np.where(terrain.trail.ravel() > 0, np.maximum(self.pod, sight["way"]), self.pod)
        rr = int(self.R.max() / terrain.cell)
        dr, dc = np.mgrid[-rr:rr + 1, -rr:rr + 1]
        d = np.hypot(dr, dc) * terrain.cell
        disk = d <= self.R.max()
        self.off = dr[disk], dc[disk], d[disk]

        prof = walk.Profile.get(profile)
        self.passable = walk.passable(terrain.layers(), prof)  # climbers cross the cliffs
        G = terrain.graph(prof).tocoo()  # the ground cells, then the nodes of bridges and tunnels
        extra_cell, extra_level = terrain.level_nodes()
        self.node_cell = np.concatenate([np.arange(H * W), extra_cell]).astype(np.int64)
        self.node_level = np.concatenate([np.zeros(H * W, np.int8), extra_level])
        if search_kmh:  # off the trails a team searches: at most search_kmh
            a, b, tr = self.node_cell[G.row], self.node_cell[G.col], terrain.trail.ravel()
            trail = (tr[a] > 0) & (tr[b] > 0) & (np.maximum(tr[a], tr[b]) <= prof.max_grade)
            off = (G.row < H * W) & (G.col < H * W) & ~trail  # bridges and tunnels are ways: no cap
            G.data[off] = np.maximum(G.data[off], self._run(G.row, G.col)[off] / (search_kmh / 3.6))
        self.G = G = G.tocsr()

        # The places to check (terrain.points), each moved to the nearest passable cell within 2 cells. A team on that
        # cell checks it (looks inside): POD 1 (TAS: a checked point is "searched"). From elsewhere: the sight model.
        self.points, seen = [], set()
        if terrain.points:
            gap, (ir, ic) = ndimage.distance_transform_edt(~self.passable, return_indices=True)
            for cell, what in terrain.points:
                r, c = divmod(cell, W)
                cell = int(ir[r, c] * W + ic[r, c])
                if gap[r, c] <= 2 and cell not in seen:
                    seen.add(cell)
                    self.points.append((cell, what))
        self.inspect = np.zeros(H * W, bool)
        self.inspect[[c for c, _ in self.points]] = True

        starts = [tuple(terrain.start)] * teams if starts is None else [tuple(x) for x in starts]
        base = starts if base is None else [tuple(x) for x in base]
        ends = sorted({r * W + c for r, c in starts + base})
        d_out = dijkstra(G, indices=sorted({r * W + c for r, c in starts}), limit=self.budget).min(0)
        d_back = dijkstra(G.T.tocsr(), indices=sorted({r * W + c for r, c in base}), limit=self.budget).min(0)
        self.trip = d_out + d_back  # per node: the walk out to it and back (s)
        self.reach = self.trip <= self.budget

        # Hubs: local maxima (over hub_m) of the detectable prior that a team sees there, reachable, best first; the
        # starts and bases first
        s = max(3, round(hub_m / terrain.cell) | 1)
        det = (self.prob * self.pod).reshape(H, W)
        none = (np.zeros(0, int), np.zeros(0))
        self.area = None  # tasks: the cells of each task (a zone's, a trail piece's, a point's), for figures
        if nodes == "tasks":
            node, exit_, serv, val, area, kind = self._tasks(det)
        else:
            if disk_prize:
                prize = self._per_R(lambda fp: ndimage.convolve(det, fp.astype(float), mode="constant")).reshape(H, W)
            else:
                prize = ndimage.uniform_filter(det, s) * s * s
            peak = (prize == ndimage.maximum_filter(prize, s)) & self.reach[:H * W].reshape(H, W) & (prize > 0)
            peak.flat[ends] = False
            r, c = np.nonzero(peak)
            node = exit_ = r * W + c
            serv, val, kind = [none] * len(node), prize[r, c], ["hub"] * len(node)
        is_p = np.array([k.startswith("P:") for k in kind], bool)  # points stay: CNSAS checks each of them
        order = np.argsort(-val, kind="stable")
        best = np.r_[np.flatnonzero(is_p), order[~is_p[order]][:max(0, hubs - is_p.sum())]].astype(int)
        self.hubs = np.concatenate([ends, node[best]]).astype(int)  # entries
        self.exit = np.concatenate([ends, exit_[best]]).astype(int)
        self.serv = [none] * len(ends) + [serv[i] for i in best]  # the service walk after the entry: (cells, s)
        self.serv_t = np.array([t[-1] if len(t) else 0.0 for _, t in self.serv])
        self.start_hub = [ends.index(r * W + c) for r, c in starts]
        self.base_hub = [ends.index(r * W + c) for r, c in base]
        self.n_ends = len(ends)
        self.prize = np.concatenate([np.zeros(len(ends)), val[best]])
        self.kind = ["end"] * len(ends) + [kind[i] for i in best]  # "Z", "L", "P:<POINTS kind>" or "hub"
        if nodes == "tasks":
            self.area = [np.zeros(0, int)] * len(ends) + [area[i] for i in best]
        if not plan:
            return
        M = len(self.hubs)

        # Each hub's tree of legs, and the walking time along it
        # ponytail: M x N float32 + int32 (300 hubs on a 'large' 390 x 390 grid: ~360 MB); trees on demand if it hurts
        cost = G
        if prize_legs:
            t = self._pass_time()
            gain = np.divide(self.prob * self.pod, np.where(t > 0, t, t[t > 0].min()))  # per second; 0 where t = inf
            rate = self._per_R(lambda fp: ndimage.convolve(gain.reshape(H, W), fp / fp.sum(), mode="constant"))
            cost = G.copy()
            cost.data = G.data / (1 + rate[self.node_cell[cost.indices]] / self.bound(t)["price"])
        self.dist = np.empty((M, G.shape[0]), np.float32)
        self.pred = np.empty((M, G.shape[0]), np.int32)
        for i in range(0, M, 32):
            d, p = dijkstra(cost, indices=self.exit[i:i + 32], return_predecessors=True, limit=self.budget)
            self.dist[i:i + 32] = self._tree_time(p, self.exit[i:i + 32]) if prize_legs else d
            self.pred[i:i + 32] = p
        self.T = self.dist[:, self.hubs].astype(float) + self.serv_t  # walk to the entry, then the service
        np.fill_diagonal(self.T, np.inf)
        self.back = self.T[:, self.base_hub]  # (M, teams): the walk from each hub back to team k's base
        self.back[self.base_hub, np.arange(teams)] = 0
        self._paths = {}

        # Waypoints per team for the continuous encodings (PSO, GA): enough hops to spend the budget
        hop = np.median(self.T.min(1)[np.isfinite(self.T.min(1))])
        self.k = int(min(40, np.ceil(self.budget / hop) + 1))
        self.dim = teams * self.k * 2
        self.hub_xy = np.column_stack(np.divmod(self.hubs, W)) / np.array([H, W])
        self._tree = cKDTree(self.hub_xy)

    def _tasks(self, det, zone_ha=32.0, sweep_s=7200.0):
        """Search tasks as CNSAS and the TAS cell cut an area (CNSAS 2010 guidelines; VVF TAS procedure 2021):
        - catchments of about zone_ha: Koester's searchable segment (p. 311: 32-65 ha, 2-6 h, thus 5-32 ha/h; the low
          end, so that one fits in a shift). One small team, an area search with a POD below 1: CNSAS's "ricerca veloce
          di area". Not its "battuta" (10-12 people in line, 5-7 ha in 3-5 h, must find the person). A watershed of the DEM
          from the lowest cell of each block, so the edges follow ridges (CNSAS Annex C: ridges, gullies, streams and
          trails are the cut lines);
        - the trails, and the streams and power lines (terrain.cuts), cut each catchment again. Z: each piece off
          them; L: each trail piece, and each stream or power-line piece;
        - Z: a sweep in lanes 2R apart (R: the zone's median), at the fastest walk into each cell (speed_in). It enters
          at the first lane cell and leaves at the last. A sweep longer than sweep_s (Koester's 2 h) is cut into
          consecutive zones, so that they fit in a shift. A zone with every cell within R of a trail is left out: the
          L tasks see it;
        - L on a trail: one node on the piece, no service. A chain of L nodes walks the trail: CNSAS's path search;
        - L on a stream or power line ("L:line"): a walk along the piece, from one end to the other (its longest
          path), at the fastest walk into each cell. The fastest path does not follow such a line, so it is a service;
        - P: each place to check (self.points: huts, malghe, wells, caves, lookouts) in the reach; no service.
        Value: Z, its detectable prior; L, the detectable prior within R of the piece (nearest walked cell); P, the
        detectable prior within R of the point, plus the prior on its cell (the check).
        Returns node (entries), exits (flat cells), serv [(cells, s)], value, the cells of each task, and its kind."""
        from skimage.segmentation import watershed
        H, W = self.shape
        a = self.terrain.cell
        ok = self.reach[:H * W].reshape(H, W) & self.passable
        trail = (self.terrain.trail > 0) & ok
        lines = ok & ~trail & (self.terrain.cuts if self.terrain.cuts is not None else False)
        walked = trail | lines
        s = max(1, round(np.sqrt(zone_ha * 1e4) / a))
        e = np.pad(np.where(ok, self.terrain.elev, np.inf), ((0, -H % s), (0, -W % s)), constant_values=np.inf)
        nb = e.shape[1] // s
        blk = e.reshape(-1, s, nb, s).transpose(0, 2, 1, 3).reshape(-1, s * s)
        has = np.isfinite(blk.min(1))
        lo = blk[has].argmin(1)
        bi, bj = np.divmod(np.flatnonzero(has), nb)
        markers = np.zeros((H, W), int)
        markers[bi * s + lo // s, bj * s + lo % s] = np.arange(1, has.sum() + 1)
        region = watershed(self.terrain.elev, markers, mask=ok).astype(np.int64)

        def pieces(m, structure=None):  # 1..n: the connected pieces of m inside each catchment
            comp = ndimage.label(m, structure)[0]
            out = np.zeros((H, W), int)
            out[m] = np.unique(region[m] * (comp.max() + 1) + comp[m], return_inverse=True)[1] + 1
            return out

        def groups(lab):  # per label 1..n: its flat cells, row-major
            idx = np.flatnonzero(lab)
            idx = idx[np.argsort(lab.flat[idx], kind="stable")]
            return np.split(idx, np.cumsum(np.bincount(lab.flat[idx])[1:])[:-1])

        R, d2 = self.R.reshape(H, W), det.ravel()
        v_in = self.speed_in()

        def walk_time(cells):  # s from the first cell, at the fastest walk into each cell
            r, c = np.divmod(cells, W)
            return np.cumsum(np.r_[0, np.hypot(np.diff(r), np.diff(c)) * a / np.maximum(v_in[cells[1:]], 1e-3)])

        def along(g):  # the cells of a line piece from one end to the other: its longest shortest path (8-neighbours)
            if len(g) == 1:
                return g
            rc = np.column_stack(np.divmod(g, W))
            i, j = cKDTree(rc).query_pairs(1.5, output_type="ndarray").T
            A = sparse.coo_matrix((np.hypot(*(rc[i] - rc[j]).T), (i, j)), shape=(len(g), len(g)))
            end = int(np.argmax(dijkstra(A, directed=False, indices=0)))
            dist, pred = dijkstra(A, directed=False, indices=end, return_predecessors=True)
            k, path = int(np.argmax(dist)), []
            while k >= 0:
                path.append(k)
                k = pred[k]
            return g[path]

        node, exit_, serv, val, area, kind = [], [], [], [], [], []
        if walked.any():
            d, (ir, ic) = ndimage.distance_transform_edt(~walked, return_indices=True)
            d *= a
            lab = pieces(trail, np.ones((3, 3)))
            n_trail = lab.max()
            lab[lines] = (pieces(lines, np.ones((3, 3))) + n_trail)[lines]
            near = ok & (d <= R)
            v = np.bincount(lab[ir, ic][near], det[near], minlength=lab.max() + 1)[1:]
            for i, (g, vi) in enumerate(zip(groups(lab), v)):
                if i < n_trail:
                    cells, s = g[len(g) // 2:len(g) // 2 + 1], np.zeros(0)
                    serv.append((np.zeros(0, int), s))
                    kind.append("L")
                else:
                    cells = along(g)
                    serv.append((cells[1:], walk_time(cells)[1:]))
                    kind.append("L:line")
                node.append(cells[0])
                exit_.append(cells[-1])
                val.append(vi)
                area.append(g)
        else:
            d = np.full((H, W), np.inf)
        for g in groups(pieces(ok & ~walked)):
            r, c = np.divmod(g, W)
            if (d.flat[g] <= R.flat[g]).all():
                continue
            gr, gc = r, c
            step = max(1, round(2 * np.median(R.flat[g]) / a))
            lane = (r - r.min()) % step == step // 2
            if not lane.any():
                lane = r == r[len(r) // 2]
            r, c = r[lane], c[lane]
            o = np.lexsort((np.where((r // step) % 2, -c, c), r))  # boustrophedon: every other lane backwards
            r, c = r[o], c[o]
            cells = r * W + c
            t = walk_time(cells)
            n = max(1, int(np.ceil(t[-1] / sweep_s)))
            part = np.minimum((t / max(t[-1], 1e-9) * n).astype(int), n - 1)
            of = part[cKDTree(np.column_stack([r, c])).query(np.column_stack([gr, gc]))[1]]  # each cell: its lane's part
            for k in np.unique(part):
                cs, ts = cells[part == k], t[part == k]
                node.append(cs[0])
                exit_.append(cs[-1])
                serv.append((cs[1:], ts[1:] - ts[0]))
                area.append(g[of == k])
                val.append(d2[area[-1]].sum())
                kind.append("Z")
        for cell, what in self.points:
            r, c = divmod(cell, W)
            if ok[r, c]:
                n = int(R[r, c] / a)
                r0, c0 = max(r - n, 0), max(c - n, 0)
                dr, dc = np.mgrid[r0:min(r + n + 1, H), c0:min(c + n + 1, W)]
                disk = np.hypot(dr - r, dc - c) * a <= R[r, c]
                node.append(r * W + c)
                exit_.append(r * W + c)
                serv.append((np.zeros(0, int), np.zeros(0)))
                val.append(det[dr[disk], dc[disk]].sum() + self.prob[cell])
                area.append(np.array([r * W + c]))
                kind.append("P:" + what)
        return np.array(node, int), np.array(exit_, int), serv, np.array(val, float), area, kind

    def _tree_time(self, pred, roots):
        """The walking time (s) from each root along its own tree (dijkstra's predecessors; inf: not reached).
        Pointer doubling: each pass adds the time of the next stretch toward the root, twice as long each time."""
        B = len(roots)
        acc = np.zeros(pred.shape)
        r, v = np.nonzero(pred >= 0)
        acc[r, v] = np.asarray(self.G[pred[r, v], v]).ravel()  # the step into each node
        p, rows = pred.astype(np.int64), np.arange(B)[:, None]
        while (p >= 0).any():
            ok = p >= 0
            q = np.where(ok, p, 0)
            acc, p = acc + np.where(ok, acc[rows, q], 0), np.where(ok, p[rows, q], -1)
        acc[pred < 0] = np.inf
        acc[np.arange(B), roots] = 0
        return acc

    def _disk(self, R):
        """The cells within R (m) of the centre, as a boolean footprint."""
        n = int(R / self.terrain.cell)
        dr, dc = np.mgrid[-n:n + 1, -n:n + 1]
        return np.hypot(dr, dc) * self.terrain.cell <= R

    def _per_R(self, f):
        """f(footprint) -> (H, W) map, for each sight range; each cell takes the map of its own R (flat)."""
        out = np.zeros(self.prob.size)
        for R in np.unique(self.R):
            m = self.R == R
            out[m] = f(self._disk(R)).ravel()[m]
        return out

    def _run(self, a, b):
        """The horizontal length (m) of the steps between nodes a and b."""
        W = self.shape[1]
        ra, ca = np.divmod(self.node_cell[a], W)
        rb, cb = np.divmod(self.node_cell[b], W)
        return self.terrain.cell * np.hypot(ra - rb, ca - cb)

    # ---- routes ----

    def path(self, i, j):
        """Cells after the exit of node i up to the entry of node j, then j's service walk, and their times from the
        exit of i (cached)."""
        if (i, j) not in self._paths:
            cells, c, p, stop = [], self.hubs[j], self.pred[i], self.exit[i]
            while c != stop:
                cells.append(c)
                c = p[c]
            cells = np.array(cells[::-1], int)
            sc, st = self.serv[j]
            self._paths[i, j] = (np.concatenate([cells, sc]),
                                 np.concatenate([self.dist[i, cells], self.dist[i, self.hubs[j]] + st]).astype(float))
        return self._paths[i, j]

    def feasible(self, seqs):
        """The hubs that each team really visits: a hub that is unreachable, repeated or too far to come back from in
        the budget is skipped, and the team goes on with the next one."""
        out = []
        for k, seq in enumerate(seqs):
            h, t, keep = self.start_hub[k], 0.0, []
            for j in seq:
                if j == h or t + self.T[h, j] + self.back[j, k] > self.budget:
                    continue
                keep.append(int(j))
                t += self.T[h, j]
                h = j
            out.append(keep)
        return out

    def expand(self, seqs):
        """Hub sequences (one per team) to walked routes: [(cells, times s)], the feasible hubs in order, then back to
        the base."""
        routes = []
        for k, seq in enumerate(self.feasible(seqs)):
            h, t = self.start_hub[k], 0.0
            cells, times = [np.array([self.hubs[h]])], [np.zeros(1)]
            for j in seq + [self.base_hub[k]]:
                if j == h:
                    continue
                c, dt = self.path(h, j)
                cells.append(c)
                times.append(t + dt)
                t += self.T[h, j]
                h = j
            routes.append((np.concatenate(cells), np.concatenate(times)))
        return routes

    def construct(self, choose):
        """Build one hub sequence per team, the teams taking turns (shared 'taken' set: no hub twice).
        choose(k, cur, cand, t) -> one hub of cand (indices of the free hubs team k can still reach and come back from)."""
        taken = np.zeros(len(self.hubs), bool)
        taken[:self.n_ends] = True
        cur, t = list(self.start_hub), np.zeros(self.teams)
        seqs, active = [[] for _ in range(self.teams)], [True] * self.teams
        while any(active):
            for k in range(self.teams):
                if not active[k]:
                    continue
                cand = np.flatnonzero(~taken & (t[k] + self.T[cur[k]] + self.back[:, k] <= self.budget))
                if cand.size == 0:
                    active[k] = False
                    continue
                j = choose(k, cur[k], cand, t[k])
                seqs[k].append(j)
                taken[j] = True
                t[k] += self.T[cur[k], j]
                cur[k] = j
        return seqs

    def eta(self, cur, cand, t):
        """The constructive heuristic: the hub's prize, discounted at arrival, per hour walked."""
        arrive = t + self.T[cur, cand]
        return self.prize[cand] * self.lam ** (arrive / 3600) / (np.maximum(self.T[cur, cand], 1.0) / 3600)  # 0 s: a task on the spot

    # ---- continuous encoding: teams x k waypoints in [0, 1]^2, each snapped to the nearest hub ----

    def decode(self, x):
        _, j = self._tree.query(np.asarray(x).reshape(-1, 2))
        return j.reshape(self.teams, self.k).tolist()

    def encode(self, seqs):
        """The inverse of decode, for seeding a swarm with a constructed solution (padded with its last hub)."""
        out = []
        for k, seq in enumerate(seqs):
            seq = (list(seq) or [self.start_hub[k]])[:self.k]
            seq += [seq[-1]] * (self.k - len(seq))
            out.append(self.hub_xy[seq])
        return np.concatenate(out).ravel()

    # ---- scoring ----

    def sightings(self, routes):
        """Every first sighting of a cell by a route: (cell, time s, p), sorted by cell then time. A team on cell s sees
        cell c within min(R_s, R_c) and finds a person there with p = POD_c x min(1, 2 R / cell): when R < cell / 2,
        it sees only that share of the cell's width. A team on the cell of a place to check (self.points) also checks
        it: a second sighting of that cell with p = 1."""
        H, W = self.shape
        ids, ts, ps = [], [], []
        for cells, times in routes:
            see = self.node_level[cells] >= 0  # nobody sees the ground from a tunnel
            src, times = self.node_cell[cells][see], times[see]
            r, c = np.divmod(src, W)
            rr, cc = r[:, None] + self.off[0], c[:, None] + self.off[1]
            ok = (rr >= 0) & (rr < H) & (cc >= 0) & (cc < W)
            tgt = np.where(ok, rr * W + cc, 0)
            reach = np.minimum(self.R[src][:, None], self.R[tgt])
            ok &= self.off[2] <= reach
            u, first = np.unique(tgt[ok], return_index=True)  # row-major: in walking order, thus the first sighting
            ids.append(u)
            ts.append(np.broadcast_to(times[:, None], ok.shape)[ok][first])
            ps.append((self.pod[tgt] * np.minimum(1, 2 * reach / self.terrain.cell))[ok][first])
            on = self.inspect[src]  # a check of a place the team stands on: one more sighting, POD 1
            if on.any():
                u, first = np.unique(src[on], return_index=True)
                ids.append(u)
                ts.append(times[on][first])
                ps.append(np.ones(len(u)))
        ids, ts, ps = np.concatenate(ids), np.concatenate(ts), np.concatenate(ps)
        order = np.lexsort((ts, ids))
        return ids[order], ts[order], ps[order]

    def gain(self, ids, p):
        """The expected find of each sighting (sorted as sightings() gives them): p, times the chance that the earlier
        sightings of the same cell missed."""
        q = np.log1p(-np.minimum(p, 1 - 1e-12))
        before = np.cumsum(q) - q
        first = np.r_[True, ids[1:] != ids[:-1]]
        before -= before[np.maximum.accumulate(np.where(first, np.arange(len(ids)), 0))]
        return self.prob[ids] * p * np.exp(before)

    def miss(self, ids, p):
        """Per cell: the chance that every sighting missed a person there."""
        return np.exp(np.bincount(ids, np.log1p(-np.minimum(p, 1 - 1e-12)), minlength=self.prob.size))

    def fitness(self, seqs):
        ids, ts, p = self.sightings(self.expand(seqs))
        return float((self.gain(ids, p) * self.lam ** (ts / 3600)).sum())

    def score(self, routes):
        ids, ts, p = self.sightings(routes)
        gain = self.gain(ids, p)
        out = {"pos": gain.sum(), "disc": (gain * self.lam ** (ts / 3600)).sum(),
               "km": sum(np.hypot(*np.diff(np.divmod(self.node_cell[c], self.shape[1]), axis=1)).sum() for c, _ in routes)
               * self.terrain.cell / 1000}
        if self.victims.size:
            lo, hi = np.searchsorted(ids, self.victims), np.searchsorted(ids, self.victims, "right")
            seen = hi > lo
            out["found"] = 1 - self.miss(ids, p)[self.victims].mean()
            out["t_find_h"] = ts[lo[seen]].mean() / 3600 if seen.any() else float("nan")
        return out

    def ground(self, routes):
        """Routes on the ground grid (a bridge or tunnel node becomes its cell), for plots and GeoJSON."""
        return [(self.node_cell[c], t) for c, t in routes]

    def posterior(self, routes):
        """The prior after the search: p x prod(1 - p of each sighting), not renormalised (searched(): the next terrain)."""
        ids, _, p = self.sightings(routes)
        return (self.prob * self.miss(ids, p)).reshape(self.shape)

    def searched(self, routes):
        """The terrain for the next shift: its prob is the posterior, sum 1, and its ROW went up (Koester p. 313). Plan on it
        with Problem(..., starts=where the teams are now, base=the base)."""
        post = self.posterior(routes)
        kept = post.sum() / self.prob.sum()
        return replace(self.terrain, prob=post / post.sum(), row=rest_of_world(self.terrain.row, kept))

    # ---- the upper bound ----

    def bound(self, t=None):
        """Upper bounds on pos and disc: search theory's optimal allocation (Koopman; Stone 1975). It drops the path:
        no transit, no overlap, no return. Each pass over a cell costs the shortest time in which any route can see it,
        1 / (kappa(R) v): kappa(R) is the most new cells that one metre of a step reveals, v the fastest step into a
        cell within R (and in the reach). The best gain per second comes first, teams x budget seconds in all.
        The cells near a start are free (seen at time 0). Exact where R is the same everywhere; at an edge between
        covers (out of a wood into a meadow) a route sees a wider disk at once, which the bound does not count."""
        H, W = self.shape
        t = self._pass_time() if t is None else t
        pod = np.where(self.inspect, 1.0, self.pod)  # a check finds the person
        g = (self.prob * pod * (1 - pod) ** np.arange(self.teams)[:, None]).ravel()  # pass k of each cell
        c = np.broadcast_to(t, (self.teams, t.size)).ravel()
        keep = np.flatnonzero((g > 0) & np.isfinite(c))
        with np.errstate(divide="ignore"):
            o = keep[np.argsort(-(g[keep] / c[keep]), kind="stable")]
        g, c = g[o], c[o]
        t0 = (np.cumsum(c) - c) / self.teams  # the teams search in parallel
        use = t0 < self.budget  # the last pass counts whole: still a bound
        return {"pos": g[use].sum(), "disc": (g[use] * self.lam ** (t0[use] / 3600)).sum(),
                "passes": np.bincount(o[use] % (H * W), minlength=H * W),  # the bound's effort: passes per cell
                "price": g[use][-1] / c[use][-1]}  # the gain per second of the last pass: the shadow price of time

    def _pass_time(self):
        """Per cell: the shortest time (s) in which a route can see it once, 1 / (kappa(R) v) (bound()); 0 near a
        start (seen at time 0), inf out of the reach."""
        H, W = self.shape
        a = self.terrain.cell
        start = np.zeros((H, W), bool)
        start.flat[self.hubs[self.start_hub]] = True
        v_in = self.speed_in().reshape(H, W)

        def f(fp):
            n = fp.shape[0] // 2
            disk = {(r, c) for r, c in np.argwhere(fp) - n}
            kappa = max(sum((r + mr, c + mc) not in disk for r, c in disk) / (a * np.hypot(mr, mc))
                        for mr, mc in walk.NEIGHBOURS)
            with np.errstate(divide="ignore"):
                t = 1 / (kappa * ndimage.maximum_filter(v_in, footprint=fp, mode="constant"))
            return np.where(ndimage.binary_dilation(start, fp), 0, t)

        return self._per_R(f)

    def speed_in(self):
        """Per cell: the fastest step into it (m/s) from the nodes in the reach (0: none)."""
        G = self.G.tocoo()
        ok = self.reach[G.col]
        v = np.zeros(self.prob.size)
        np.maximum.at(v, self.node_cell[G.col[ok]], self._run(G.row[ok], G.col[ok]) / G.data[ok])
        return v
