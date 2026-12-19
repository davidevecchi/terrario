"""The search problem every algorithm solves, and the one simulator that scores them all.

A foot search is a team orienteering problem with time-discounted prizes on a walking-time graph:
- hubs: the peaks of the prior (summed over ~150 m) that a team can reach within the budget;
- a team walks start -> hub -> hub ... on the fastest path (trails, Tobler slope cost) until its time is up;
- it sees every cell within sweep_m / 2 of its track, and finds a person there with probability pod.

Metrics (SAREnv, Grontved et al. 2025, Eqs. 4-8, in walking time instead of drone distance):
- pos:  probability of success, sum over cells of p * (1 - (1 - pod)^k), k = teams that saw the cell
        (pod = 1: SAREnv's likelihood L);
- disc: the same, each find discounted by lam^t, t in hours, lam = 0.05^(1/hours) (Eq. 6): the fitness;
- found: the expected share of sampled lost persons found, and their mean time to the first sighting.
"""
from dataclasses import replace

import numpy as np
from scipy import ndimage
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .terrain import walk


class Problem:
    def __init__(self, terrain, teams=4, hours=4.0, sweep_m=60.0, pod=0.8, hubs=300, hub_m=150.0,
                 starts=None, victims=None, profile="hiker", search_kmh=2.0):
        """terrain: a Terrain. starts: one (row, col) per team, default the IPP for all.
        sweep_m: the width a team sees (4 searchers 15 m apart: 60 m). victims: flat cell indices.
        profile: the rescuers' walk profile (mapengine.walk: "hiker" or "climber").
        search_kmh: the team's speed cap while it searches (Koester's worked example: 2 km/h); None: Tobler's travel speed."""
        self.terrain, self.teams, self.budget, self.pod = terrain, teams, hours * 3600.0, pod
        self.lam = 0.05 ** (1 / hours)
        H, W = self.shape = terrain.prob.shape
        self.prob = terrain.prob.ravel()
        self.victims = np.asarray([] if victims is None else victims, int)
        if search_kmh:
            profile = replace(walk.Profile.get(profile), v_max=search_kmh / 3.6)
        G = terrain.graph(profile)
        n = G.shape[0]  # the ground cells, then the nodes of bridges and tunnels
        extra_cell, extra_level = terrain.level_nodes()
        self.node_cell = np.concatenate([np.arange(H * W), extra_cell]).astype(np.int64)
        self.node_level = np.concatenate([np.zeros(H * W, np.int8), extra_level])

        starts = [terrain.start] * teams if starts is None else starts
        start_cells = sorted({r * W + c for r, c in starts})
        reach = np.isfinite(dijkstra(G, indices=start_cells, limit=self.budget).min(0))[:H * W].reshape(H, W)

        # Hubs: local maxima of the prior summed over hub_m, reachable, best first; the starts come first
        s = max(3, round(hub_m / terrain.cell) | 1)
        prize = ndimage.uniform_filter(terrain.prob, s) * s * s
        peak = (prize == ndimage.maximum_filter(prize, s)) & reach & (prize > 0)
        r, c = np.nonzero(peak)
        best = np.argsort(-prize[r, c])[:hubs]
        self.hubs = np.concatenate([start_cells, r[best] * W + c[best]]).astype(int)
        self.start_hub = [start_cells.index(r * W + c) for r, c in starts]
        self.prize = prize.ravel()[self.hubs]
        self.prize[:len(start_cells)] = 0
        M = len(self.hubs)

        # All-pairs walking time between hubs, and each hub's shortest-path tree
        # ponytail: M x N float32 + int32 (300 hubs on a 'large' 390 x 390 grid: ~360 MB); trees on demand if it hurts
        self.dist = np.empty((M, n), np.float32)
        self.pred = np.empty((M, n), np.int32)
        for i in range(0, M, 64):
            d, p = dijkstra(G, indices=self.hubs[i:i + 64], return_predecessors=True, limit=self.budget)
            self.dist[i:i + 64], self.pred[i:i + 64] = d, p
        self.T = self.dist[:, self.hubs].astype(float)
        np.fill_diagonal(self.T, np.inf)
        self._paths = {}

        # Waypoints per team for the continuous encodings (PSO, GWO, GA): enough hops to spend the budget
        hop = np.median(self.T.min(1)[np.isfinite(self.T.min(1))])
        self.k = int(min(40, np.ceil(self.budget / hop) + 1))
        self.dim = teams * self.k * 2
        self.hub_xy = np.column_stack(np.divmod(self.hubs, W)) / np.array([H, W])
        self._tree = cKDTree(self.hub_xy)

        rr = int(sweep_m / 2 / terrain.cell)
        dr, dc = np.mgrid[-rr:rr + 1, -rr:rr + 1]
        disk = dr ** 2 + dc ** 2 <= max(sweep_m / 2 / terrain.cell, 0.5) ** 2
        self.off = dr[disk], dc[disk]

    # ---- routes ----

    def path(self, i, j):
        """Cells after hub i up to hub j, and their walking times from hub i (cached)."""
        if (i, j) not in self._paths:
            cells, c, p, stop = [], self.hubs[j], self.pred[i], self.hubs[i]
            while c != stop:
                cells.append(c)
                c = p[c]
            cells = np.array(cells[::-1], int)
            self._paths[i, j] = cells, self.dist[i, cells].astype(float)
        return self._paths[i, j]

    def expand(self, seqs):
        """Hub sequences (one per team) to walked routes: [(cells, times s)]. A hub that is unreachable,
        repeated or past the budget is skipped, and the team goes on with the next one."""
        routes = []
        for k, seq in enumerate(seqs):
            h, t = self.start_hub[k], 0.0
            cells, times = [np.array([self.hubs[h]])], [np.zeros(1)]
            for j in seq:
                if j == h or t + self.T[h, j] > self.budget:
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
        choose(k, cur, cand, t) -> one hub of cand (indices of the free hubs team k can still reach)."""
        taken = np.zeros(len(self.hubs), bool)
        taken[self.start_hub] = True
        cur, t = list(self.start_hub), np.zeros(self.teams)
        seqs, active = [[] for _ in range(self.teams)], [True] * self.teams
        while any(active):
            for k in range(self.teams):
                if not active[k]:
                    continue
                cand = np.flatnonzero(~taken & (t[k] + self.T[cur[k]] <= self.budget))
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
        return self.prize[cand] * self.lam ** (arrive / 3600) / (self.T[cur, cand] / 3600)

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
        """Every (cell, time) a team first saw a cell, sorted by cell then time, and the rank j of the
        sighting among the teams that saw the cell (0: the first)."""
        H, W = self.shape
        ids, ts = [], []
        for cells, times in routes:
            see = self.node_level[cells] >= 0  # nobody sees the ground from a tunnel
            cells, times = self.node_cell[cells][see], times[see]
            r, c = np.divmod(cells, W)
            rr, cc = r[:, None] + self.off[0], c[:, None] + self.off[1]
            ok = (rr >= 0) & (rr < H) & (cc >= 0) & (cc < W)
            seen = (rr * W + cc)[ok]  # row-major: in walking order
            u, first = np.unique(seen, return_index=True)
            ids.append(u)
            ts.append(np.broadcast_to(times[:, None], ok.shape)[ok][first])
        ids, ts = np.concatenate(ids), np.concatenate(ts)
        order = np.lexsort((ts, ids))
        ids, ts = ids[order], ts[order]
        new = np.r_[True, ids[1:] != ids[:-1]]
        j = np.arange(len(ids)) - np.maximum.accumulate(np.where(new, np.arange(len(ids)), 0))
        return ids, ts, j

    def fitness(self, seqs):
        ids, ts, j = self.sightings(self.expand(seqs))
        return float((self.prob[ids] * self.pod * (1 - self.pod) ** j * self.lam ** (ts / 3600)).sum())

    def score(self, routes):
        ids, ts, j = self.sightings(routes)
        gain = self.prob[ids] * self.pod * (1 - self.pod) ** j
        out = {"pos": gain.sum(), "disc": (gain * self.lam ** (ts / 3600)).sum(),
               "km": sum(np.hypot(*np.diff(np.divmod(self.node_cell[c], self.shape[1]), axis=1)).sum() for c, _ in routes)
               * self.terrain.cell / 1000}
        if self.victims.size:
            lo, hi = np.searchsorted(ids, self.victims), np.searchsorted(ids, self.victims, "right")
            seen = hi > lo
            out["found"] = (1 - (1 - self.pod) ** (hi - lo)).mean()
            out["t_find_h"] = ts[lo[seen]].mean() / 3600 if seen.any() else float("nan")
        return out

    def ground(self, routes):
        """Routes on the ground grid (a bridge or tunnel node becomes its cell), for plots and GeoJSON."""
        return [(self.node_cell[c], t) for c, t in routes]

    def posterior(self, routes):
        """The prior after the search: p (1 - pod)^k, not renormalised. Re-plan the next shift on it:
        Terrain(prob=posterior, ...) and Problem(..., starts=where the teams are now)."""
        ids, _, _ = self.sightings(routes)
        k = np.bincount(ids, minlength=self.prob.size)
        return (self.prob * (1 - self.pod) ** k).reshape(self.shape)
