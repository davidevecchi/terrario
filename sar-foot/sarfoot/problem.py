"""The search problem every algorithm solves, and the one simulator that scores them all.

A foot search is a team orienteering problem on a walking-time graph (with late < 1: time-discounted prizes):
- hubs: the peaks of the detectable prior (prior x POD, summed over ~150 m) that a team can reach and come back from;
- a team walks start -> hub -> hub ... -> base on the fastest paths, and it is back at its base by the end of the budget;
- it walks at HASTY x Tobler's speed on a trail (a hasty search) and at SEARCH x Tobler's off it, or slower if the ground is (mapengine.walk);
- each team has a level (at_level()): free, or only on the trails (its walks and its tasks);
- a team acts as one searcher: from cell s it sees cell c within min(R_s, R_c) (SIGHT: the vegetation at either end
  blocks the view), and it finds a person there with POD_c (the vegetation that hides the person; on a trail or road
  at least SIGHT["way"]);
- a check of a place (terrain.points) takes CHECK_S: the team stays on its cell and looks inside, POD 1. Who only walks past does
  not find a person in a hut, shelter, well or cave (HIDDEN). A team checks every place nearer than PASS_M to its track, once.

Metrics (SAREnv, Grontved et al. 2025, Eqs. 4-8, in walking time instead of drone distance):
- pos:  probability of success, sum over the sightings of p * POD * prod(1 - POD of the earlier sightings of the cell)
        (POD = 1: SAREnv's likelihood L);
- disc: the same, each find discounted by lam^t, t in hours, lam = late^(1/hours): the fitness. late = 1 (the default): disc is
  pos; late = 0.05: SAREnv's discount (Eq. 6);
- found: the expected share of sampled lost persons found, and their mean time to the first sighting.
bound() gives the upper bound on pos and disc that no plan can beat (search theory's optimal allocation).
"""
import copy
import logging
import mmap
import multiprocessing as mp
import os
from collections import Counter
from dataclasses import replace

import numpy as np
from mapengine import walk
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

from .prior import rest_of_world

log = logging.getLogger(__name__)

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

# A hasty search team against Tobler's walker: GPS tracks of SAR teams (Hashimoto et al. 2026, PLOS ONE,
# doi:10.1371/journal.pone.0339541, Table 1) fit v = a exp(-b |slope|) with b = 2.9 to 3.2 and a = 1.11 (up), 1.17 m/s
# (down), mean 1.14 = 4.1 km/h. Tobler has the same form, b = 3.5 and 6 km/h: 4.1 / 6. On a hard trail the ground is the limit,
# if it is slower (grade 3 and up). Their sweep teams (0.95 m/s, 0.57 x Tobler) are faster than SEARCH, which gives
# Koester's rate for a zone. The fit has no pauses.
HASTY = 0.68
SEARCH = 0.40  # x Tobler, off the trails: 2 km/h on flat ground (Koester's worked example); the slope term as on the trails (Hashimoto)
HIDDEN = {"hut", "shelter", "well", "cave"}  # a person inside: only a check finds them
PASS_M = 30.0  # a team checks each place that is nearer than this to its track
CHECK_S = 300.0  # s, to check one place: our assumption, no source gives a time

HUB_M = 150.0  # m: the square of a hub: its prize, and the spacing of the hubs


class Problem:
    def __init__(self, terrain, teams=4, hours=4.0, hubs=300, starts=None, base=None, profile="hiker",
                 sight=None, plan=True, nodes="tasks", late=1.0):
        """terrain: a Terrain. starts: one (row, col) per team, default the trail cell with the least walk from the IPP, for
        all (a team comes by road or trail; none that a team can walk to the IPP and back from in the budget: the IPP). base: one (row, col) per team,
        where the team must be back by the end of the budget; default its start (at a shift change: the base, while
        starts are where the teams are now).
        profile: the rescuers' walk profile (mapengine.walk: "hiker" or "climber").
        A team walks at HASTY x Tobler's speed on a trail, at SEARCH x Tobler's speed off it, or at the speed of the ground if that is slower.
        sight: {cover class: (R m, POD)} to change rows of SIGHT (e.g. night: Koester 2020 gives W x 0.34), and
        "way": the POD floor on trails and roads (night: 0.43, his low-visibility clue on the trail).
        plan: False stops before the hub trees (GBs on a 10 m grid): the maps, the hubs and bound() only, for figures.
        nodes: "tasks" (zones, trail stretches and points, as CNSAS and the TAS cell cut an area: _tasks) or "hubs" (peaks
        of the prior: the benchmark); hubs caps their number, by value (the points do not count: every one in the reach stays). A node has an
        entry, an exit and a service walk between them. A task with a service walk is two nodes, one per direction: task[i]
        is the task of node i, twin[i] the node of the same task in the other direction (itself: no service walk).
        late: the worth of a find at the end of the budget, of a find now. 1: the fitness is the chance to find the person
        in the shift (pos). 0.05: SAREnv's discount, about 80 % of the score is from the first hour of four."""
        if teams < 1 or not hours > 0:
            raise ValueError(f"{teams} teams, {hours} hours: at least one team and some time")
        self.terrain, self.teams, self.budget = terrain, teams, hours * 3600.0
        self.lam = late ** (1 / hours)  # per hour
        self._paths, self._seen, self._pass = {}, {}, {}
        self.level = [0] * teams  # per team: 0 free, 1 only on the trails (at_level())
        H, W = self.shape = terrain.prob.shape
        self.prob = terrain.prob.ravel()
        self.victims = np.zeros(0, int)  # flat cell indices of sampled lost persons, for "found" (score()): set by sarfoot.run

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
        self.blocked = walk.impassable(terrain.layers(), terrain.cell, prof)  # also too steep off the trails: no zone there
        no_go = self.blocked & ~(self.passable & (terrain.trail > 0))  # no team steps there: water, cliffs, off the trails too steep ground
        G = terrain.graph(replace(prof, pace=HASTY, pace_off=SEARCH)).tocoo()  # the ground cells, then the nodes of bridges and tunnels
        extra_cell, extra_level = terrain.level_nodes()
        self.node_cell = np.concatenate([np.arange(H * W), extra_cell]).astype(np.int64)
        self.node_level = np.concatenate([np.zeros(H * W, np.int8), extra_level])
        # The graph limits the slope along a step only, so a walker can cross a steep side level. A team does not
        keep = (G.col >= H * W) | (G.row >= H * W) | ~no_go.ravel()[self.node_cell[G.col]]
        G = sparse.coo_matrix((G.data[keep], (G.row[keep], G.col[keep])), shape=G.shape)
        # the trail steps: between two trail cells, and on bridges and tunnels (their nodes have the grade of the way)
        grade = np.r_[terrain.trail.ravel(), *(np.full(len(x["cells"]), x["grade"], np.uint8) for x in terrain.levels or [])]
        g, level = np.maximum(grade[G.row], grade[G.col]), (G.row >= H * W) | (G.col >= H * W)
        way = level | ((grade[G.row] > 0) & (grade[G.col] > 0) & (g <= prof.max_grade))
        G_way = sparse.csr_matrix((G.data[way], (G.row[way], G.col[way])), shape=G.shape)
        self.G = G = G.tocsr()

        # The places to check (terrain.points), each moved to the nearest cell where a team can stand, within 2 cells. A team on that
        # cell for CHECK_S checks it (looks inside): POD 1 (TAS: a checked point is "searched"). Else: the sight model.
        self.points, seen = [], set()
        if terrain.points:
            gap, (ir, ic) = ndimage.distance_transform_edt(no_go, return_indices=True)
            for cell, what in terrain.points:
                r, c = divmod(cell, W)
                cell = int(ir[r, c] * W + ic[r, c])
                if gap[r, c] <= 2 and cell not in seen:
                    seen.add(cell)
                    self.points.append((cell, what))
        self.inspect = np.zeros(H * W, bool)
        self.inspect[[c for c, _ in self.points]] = True
        self.pod[[c for c, what in self.points if what in HIDDEN]] = 0
        self._near_points()

        if starts is None:
            start = tuple(terrain.start)
            r, c = ndimage.distance_transform_edt(~self.passable, return_distances=False, return_indices=True)[:, start[0], start[1]]
            walk_G = terrain.graph(prof)  # no search on the walk from the IPP
            there, back = (dijkstra(g, indices=int(r * W + c), limit=self.budget)[:H * W] for g in (walk_G, walk_G.T.tocsr()))  # from the IPP
            way = ((terrain.trail > 0) & (terrain.trail <= prof.max_grade) & self.passable).ravel() & (there + back <= self.budget)  # by walking: not a cut-off trail
            if way.any():
                start = divmod(int(np.where(way, there, np.inf).argmin()), W)
            starts = [start] * teams
        starts = self._places("starts", starts, no_go)
        base = starts if base is None else self._places("base", base, no_go)
        ends = sorted({r * W + c for r, c in starts + base})
        d_out = dijkstra(G, indices=sorted({r * W + c for r, c in starts}), limit=self.budget).min(0)
        d_back = dijkstra(G.T.tocsr(), indices=sorted({r * W + c for r, c in base}), limit=self.budget).min(0)
        self.trip = d_out + d_back  # per node: the walk out to it and back (s)
        self.reach = self.trip <= self.budget

        # Hubs: local maxima (over HUB_M) of the detectable prior that a team sees there, reachable, best first; the
        # starts and bases first
        s = max(3, round(HUB_M / terrain.cell) | 1)
        det = (self.prob * self.pod).reshape(H, W)
        none = (np.zeros(0, int), np.zeros(0))
        self.area = None  # tasks: the cells of each task (a zone's, a walk's with the strips that only it sees, a point's), for figures
        if nodes == "tasks":
            node, exit_, serv, val, area, kind = self._tasks(det)
        else:
            prize = ndimage.uniform_filter(det, s) * s * s
            peak = (prize == ndimage.maximum_filter(prize, s)) & self.reach[:H * W].reshape(H, W) & (prize > 0)
            peak.flat[ends] = False
            r, c = np.nonzero(peak)
            node = exit_ = r * W + c
            serv, val, kind = [none] * len(node), prize[r, c], ["hub"] * len(node)
        is_p = np.array([k.startswith("P:") for k in kind], bool)  # points stay: CNSAS checks each of them
        # The time to do it alone, from the nearest start and back to the nearest base, in its better direction: over the
        # budget, no team can do it, and it takes no place under the cap
        def back_walk(n, c, t):  # the service walk from the other end: the cells after its entry, and their times
            if not len(c):
                return c, t
            walk_ = np.r_[n, c][::-1]
            cells, ts = self._route(walk_)  # up is not down
            return cells[1:], ts[1:]

        rev = [back_walk(n, *x) for n, x in zip(node, serv)]
        there, back = (np.array([t[-1] if len(t) else 0.0 for _, t in x]) for x in (serv, rev))
        fits = np.minimum(d_out[node] + there + d_back[exit_], d_out[exit_] + back + d_back[node]) <= self.budget
        self.n_cand = int(fits.sum())  # the tasks (hubs) before the cap
        order = np.argsort(-val, kind="stable")
        order = order[fits[order]]
        is_p &= fits
        best = np.r_[np.flatnonzero(is_p), order[~is_p[order]][:hubs]].astype(int)
        self.hubs = np.concatenate([ends, node[best]]).astype(int)  # entries
        self.exit = np.concatenate([ends, exit_[best]]).astype(int)
        self.serv = [none] * len(ends) + [serv[i] for i in best]  # the service walk after the entry: (cells, s)
        self.start_hub = [ends.index(r * W + c) for r, c in starts]
        self.base_hub = [ends.index(r * W + c) for r, c in base]
        self.n_ends = len(ends)
        self.prize = np.concatenate([np.zeros(len(ends)), val[best]])
        self.kind = ["end"] * len(ends) + [kind[i] for i in best]  # "Z", "L", "P:<POINTS kind>" or "hub"
        if nodes == "tasks":
            self.area = [np.zeros(0, int)] * len(ends) + [area[i] for i in best]
        self.task = self.twin = np.arange(len(self.hubs))
        two = np.flatnonzero(self.hubs != self.exit)
        if len(two):  # the same walk from the other end: the last cell is the entry
            M0 = len(self.hubs)
            for i in two:
                self.serv.append(rev[best[i - len(ends)]])
                self.kind.append(self.kind[i])
                self.area.append(self.area[i])
            self.task = np.r_[self.task, two]
            self.twin = np.r_[self.twin, two]
            self.twin[two] = M0 + np.arange(len(two))
            self.hubs, self.exit = np.r_[self.hubs, self.exit[two]], np.r_[self.exit, self.hubs[two]]
            self.prize = np.r_[self.prize, self.prize[two]]
        at = {c: n for n, (c, _) in enumerate(self.points)}  # per node: the places that its task checks
        self.own = [frozenset(at[c] for c in self.area[i]) if k.startswith("P:") else frozenset() for i, k in enumerate(self.kind)]
        self.serv_t = np.array([t[-1] if len(t) else 0.0 for _, t in self.serv])
        if not plan:
            return
        # Each hub's tree of legs, and the walking time along it, on the reach only: a leg through any other node is over the
        # budget. So is a leg longer than the time left when a team can first leave the hub. Then the same on the trails only
        self.reach[ends] = True
        left = np.maximum(self.budget - d_out[self.hubs] - self.serv_t, 0)
        self.legs = [self._legs(G, np.flatnonzero(self.reach), left, np.ones(len(self.hubs), bool))]
        self.T, self.back = self.legs[0][:2]
        on = np.zeros(G.shape[0], bool)
        on[G_way.nonzero()[0]] = True
        walks = [np.r_[h, c] for h, (c, _) in zip(self.hubs, self.serv)]
        stays = [bool(on[w].all() and ((w[1:] == w[:-1]) | (np.asarray(G_way[w[:-1], w[1:]]).ravel() > 0)).all()) if len(w) > 1 else bool(on[w[0]])
                 for w in walks]  # the tasks that a team can do on the trails
        self.legs.append(self._legs(G_way, np.flatnonzero(self.reach & on), left, np.array(stays)))
        team = np.arange(teams)
        self.can_stay = self.legs[1][1][self.start_hub, team] <= self.budget  # per team: the trails lead from its start to its base
        late = np.flatnonzero(self.back[self.start_hub, team] > self.budget)
        if late.size:  # else its route would have no way back
            raise ValueError(f"team {', '.join(map(str, late))} (from 0) cannot walk back to its base in {hours:g} h: a nearer base or more time")

    def _legs(self, G, ids, left, can):
        """The fastest walks between the tasks on graph G, through the nodes ids only, for the tasks in can (bool): T (the walk to
        the entry, then the service; inf: none), back (tasks, teams: to the team's base), at (node -> place in ids), ids, and each
        task's tree: dist and pred."""
        M, at = len(self.hubs), np.full(G.shape[0], -1)
        at[ids] = np.arange(len(ids))
        sub, roots = G[ids][:, ids], at[self.exit]
        # ponytail: M x N float32 + int32 (500 nodes on a 10 m 'medium' grid: ~1.1 GB); trees on demand if it hurts
        shape = M, max(len(ids), 1)
        dist, pred = (np.frombuffer(mmap.mmap(-1, 4 * M * shape[1]), t).reshape(shape)  # shared with the workers
                      for t in (np.float32, np.int32))

        def trees(w, jobs):
            for i in range(w, M, jobs):
                if can[i]:
                    dist[i], pred[i] = dijkstra(sub, indices=roots[i], return_predecessors=True, limit=left[i])
                else:
                    dist[i] = np.inf

        # scipy's dijkstra holds the GIL: processes, not threads. On a small grid they cost more than they save
        big = M * shape[1] > 5e7 and "fork" in mp.get_all_start_methods() and not mp.current_process().daemon
        jobs = min(4, os.cpu_count() or 1) if big else 1
        if jobs == 1:
            trees(0, 1)
        else:
            ps = [mp.get_context("fork").Process(target=trees, args=(w, jobs)) for w in range(jobs)]
            for x in ps:
                x.start()
            for x in ps:
                x.join()
            if any(x.exitcode for x in ps):
                raise RuntimeError(f"a tree worker stopped (exit codes {[x.exitcode for x in ps]}): out of memory?")
        T = np.where(can, dist[:, at[self.hubs]].astype(float) + self.serv_t, np.inf)
        np.fill_diagonal(T, np.inf)
        back = T[:, self.base_hub]
        back[self.base_hub, np.arange(self.teams)] = 0
        return T, back, at, ids, dist, pred

    def at_level(self, level):
        """This problem with a level per team: 0 free, 1 only on the trails (trail walks, and places on a trail; bridges and tunnels
        are trails; it leaves them only to check a place nearer than PASS_M). The tasks and the walks are shared, thus it is cheap, and a plan is valid only with its level."""
        level = np.broadcast_to(np.asarray(level, bool), self.teams)
        if (level & ~self.can_stay).any():
            raise ValueError(f"no trail from the start to the base: team {np.flatnonzero(level & ~self.can_stay).tolist()} (from 0)")
        p = copy.copy(self)
        p.level = level.astype(int).tolist()
        return p

    def _places(self, what, places, no_go):
        """One (row, col) per team, each on the nearest cell where a team can stand (a GPS position can fall in a river)."""
        H, W = self.shape
        places = [(int(r), int(c)) for r, c in places]
        if len(places) != self.teams:
            raise ValueError(f"{what}: {len(places)} places for {self.teams} teams")
        for r, c in places:
            if not (0 <= r < H and 0 <= c < W):
                raise ValueError(f"{what}: ({r}, {c}) is outside the area of {H} x {W} cells")
        near = ndimage.distance_transform_edt(no_go, return_distances=False, return_indices=True)
        return [(int(near[0, r, c]), int(near[1, r, c])) for r, c in places]

    def _tasks(self, det, zone_ha=32.0, sweep_s=7200.0, small_s=600.0):
        """Search tasks as CNSAS and the TAS cell cut an area (CNSAS 2010 guidelines; VVF TAS procedure 2021):
        - catchments of about zone_ha: Koester's searchable segment (p. 311: 32-65 ha, 2-6 h, thus 5-32 ha/h; the low
          end, so that one fits in a shift). One small team, an area search with a POD below 1: CNSAS's "ricerca veloce
          di area". Not its "battuta" (10-12 people in line, 5-7 ha in 3-5 h, must find the person). A watershed of the
          terrain's curvature (50 m scale) from the smoothest cell of each block, so the edges settle on ridges and gullies
          (CNSAS Annex C: ridges, gullies, streams and trails are the cut lines), and
          first of all on the edges of the land cover (by sight range, without small patches: one lane distance per zone);
        - the trails, and the streams and power lines (terrain.cuts), cut each catchment again: Z is each piece off them;
        - Z: a sweep in lanes 2R apart (R: the zone's median), along the grid direction (of 4) nearest to its mean contour,
          on the steps of the graph (_route: up is slower than down), with the walk from each lane to the next. It enters at the first lane cell and leaves at the last. A zone
          follows CNSAS's rules (2010, p. 17): done in one cycle (2-5 h; sweep_s: the low end), borders that a team can see,
          each point reachable from each other inside it (one connected piece). Thus a longer sweep is cut at the ridge,
          gully or slope change between its two ends, and short neighbours merge up to sweep_s, never across a walked
          line. The ground that the engine's Impassable overlay shows (walk.impassable: water, cliffs, off the trails
          steeper than the profile's limit) is in no zone. After the merges, a zone with every cell within R of a walked line is no zone: its cells go to the nearest L tasks, which see it;
        - L: a walk along a trail ("L"), or a stream or power line ("L:line"), from one junction or end to the next (a stub
          that a team sees whole from the other walks is no task: its value goes to the nearest one). A walk below
          small_s (10 min: our choice, no source) goes on into the straightest walk of its kind at one of its ends. The walks that
          meet at a junction share its middle cell. Each step goes to a neighbour cell of the trail or line, on an edge of the
          graph, at its time; a line goes on over the trail cells of a crossing. A walk longer than sweep_s is cut into consecutive parts;
        - P: each place to check (self.points: huts, malghe, shelters, wells, caves, lookouts) in the reach. Places of one
          kind within 30 m of each other are one task, a walk from each to the next: the team checks them all, CHECK_S each.
        Value: Z, what its sweep finds inside it; L, the detectable prior within R of the piece (nearest walked cell); P, what
        its own walk and checks find.
        Returns node (entries), exits (flat cells), serv [(cells, s)], value, the cells of each task, and its kind."""
        from skimage.measure import label
        from skimage.morphology import skeletonize
        from skimage.segmentation import find_boundaries, watershed
        H, W = self.shape
        a = self.terrain.cell
        ok = self.reach[:H * W].reshape(H, W) & self.passable
        check, ok = ok, ok & ~self.blocked  # a point (a peak) can be on steep ground
        trail = (self.terrain.trail > 0) & ok
        lines = ok & ~trail & (self.terrain.cuts if self.terrain.cuts is not None else False)
        walked = trail | lines
        s = max(1, round(np.sqrt(zone_ha * 1e4) / a))
        bend = np.abs(ndimage.gaussian_laplace(self.terrain.elev.astype(float), 50 / a))  # high on ridges and in gullies
        # the land cover, by its sight range (the lanes need one), without its small patches: its edges are the highest
        # ridges of bend, so a cut settles on them first
        R = self.R.reshape(H, W)
        ranges = np.unique(R)
        cover = np.argmax([ndimage.gaussian_filter((R == x).astype(np.float32), 50 / a) for x in ranges], 0)
        bend[find_boundaries(cover)] += bend.max()
        e = np.pad(np.where(ok, bend, np.inf), ((0, -H % s), (0, -W % s)), constant_values=np.inf)
        nb = e.shape[1] // s
        blk = e.reshape(-1, s, nb, s).transpose(0, 2, 1, 3).reshape(-1, s * s)
        has = np.isfinite(blk.min(1))
        lo = blk[has].argmin(1)
        bi, bj = np.divmod(np.flatnonzero(has), nb)
        markers = np.zeros((H, W), int)
        markers[bi * s + lo // s, bj * s + lo % s] = np.arange(1, has.sum() + 1)
        region = watershed(bend, markers, mask=ok).astype(np.int64)
        pocket = ndimage.label(ok & (region == 0))[0]  # ground that no marker can flood (between cliffs): a piece of its own
        region += np.where(pocket > 0, pocket + region.max(), 0)

        def groups(lab):  # per label 1..n: its flat cells, row-major
            idx = np.flatnonzero(lab)
            idx = idx[np.argsort(lab.flat[idx], kind="stable")]
            if not idx.size:
                return []
            return np.split(idx, np.cumsum(np.bincount(lab.flat[idx])[1:])[:-1])

        up = np.gradient(self.terrain.elev.astype(float))  # per row, per column

        def joined(a, b):  # cells a and b: neighbours (8), with a step both ways
            (r, c), (y, x) = np.divmod(a, W), np.divmod(b, W)
            out = np.maximum(abs(r - y), abs(c - x)) == 1
            a, b = a[out], b[out]  # the graph is slow to ask: only for neighbours
            if len(a):
                out[out] = (np.asarray(self.G[a, b]).ravel() > 0) & (np.asarray(self.G[b, a]).ravel() > 0)
            return out

        def pieces(g, by_fork):  # the pieces that the steps between the cells g join: [(cells, their distances (m / cell))]
            if not len(g):
                return []
            rc = np.column_stack(np.divmod(g, W))
            i, j = cKDTree(rc).query_pairs(1.5, output_type="ndarray").T
            can = joined(g[i], g[j]) & ~(by_fork[g[i]] & by_fork[g[j]])  # two arms of a junction touch at a corner: not one walk
            i, j = i[can], j[can]
            A = sparse.csr_matrix((np.hypot(*(rc[i] - rc[j]).T), (i, j)), shape=(len(g), len(g)))
            lab = connected_components(A, directed=False)[1]
            order = np.argsort(lab, kind="stable")
            return [(g[k], A[k][:, k]) for k in np.split(order, np.cumsum(np.bincount(lab))[:-1])]

        def along(g, A):  # the cells of a line piece from one end to the other: its longest shortest path
            end = int(np.argmax(dijkstra(A, directed=False, indices=0)))
            dist, pred = dijkstra(A, directed=False, indices=end, return_predecessors=True)
            k, path = int(np.argmax(dist)), []
            while k >= 0:
                path.append(k)
                k = pred[k]
            return g[path]

        def cut(t):  # the part of each cell of a walk: parts of at most sweep_s
            n = max(1, int(np.ceil(t[-1] / sweep_s)))
            return np.minimum((t / max(t[-1], 1e-9) * n).astype(int), n - 1)

        def join(walks):  # a walk below small_s goes on into the straightest walk that starts at one of its ends
            walks = dict(enumerate(walks))
            time = {i: self._route(q)[1][-1] for i, q in walks.items()}
            live = set(walks)
            head = lambda q: np.subtract(*(np.array(np.divmod(q[k], W), float) for k in (min(4, len(q) - 1), 0)))  # its direction at the first cell
            while live:
                i = min(live, key=lambda i: (time[i], i))
                live.discard(i)
                if time[i] >= small_s:
                    break
                best = None
                r, c = np.divmod(np.array([(q[0], q[-1]) for q in walks.values()]), W)  # the ends of all walks
                y, x = np.divmod(walks[i][[0, -1]], W)
                near = (np.maximum(abs(r[..., None] - y), abs(c[..., None] - x)) <= 1).any((1, 2))
                for j, b in [x for x, n in zip(walks.items(), near) if n]:
                    if j == i or time[i] + time[j] > sweep_s:
                        continue
                    for p in (walks[i], walks[i][::-1]):
                        for q in (b, b[::-1]):  # p, then q
                            same = p[-1] == q[0]  # a shared junction cell
                            if p[0] == q[-1] or not (same or joined(p[-1:], q[:1])[0]):
                                continue
                            u, v = -head(p[::-1]), head(q)
                            turn = u @ v / max(np.hypot(*u) * np.hypot(*v), 1e-9)
                            if best is None or turn > best[0]:
                                best = turn, j, np.r_[p, q[int(same):]]
                if best:
                    _, j, q = best
                    del walks[i]
                    walks[j], time[j] = q, self._route(q)[1][-1]
                    if time[j] < small_s:
                        live.add(j)
            return list(walks.values())

        def stretches(m):  # the walks along the centre lines of m: cut at the junctions, then the longest path of each piece
            sk = np.pad(skeletonize(m), 1)
            ring = np.array([np.roll(sk, o, (0, 1)) for o in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))])
            arms = (ring & ~np.roll(ring, 1, 0)).sum(0)  # the separate neighbours round each cell: 3 or more at a junction
            fork = sk & (arms >= 3)
            fork |= sk & (ndimage.convolve(fork.astype(int), np.ones((3, 3), int)) >= 2)  # a cell between two forks: one junction
            sk, fork = sk[1:-1, 1:-1], fork[1:-1, 1:-1]
            by_fork = ndimage.binary_dilation(fork, np.ones((3, 3))).ravel()
            rest, least, out = sk & ~fork, 1, []
            while rest.any():  # what is off the path (a branch, half a loop) is a walk of its own, from 3 cells on
                pcs = [x for x in pieces(np.flatnonzero(rest), by_fork) if len(x[0]) >= least]
                rest, least = np.zeros((H, W), bool), 3
                for g, A in pcs:
                    path = along(g, A)
                    out.append(path)
                    rest.flat[np.setdiff1d(g, path)] = True
            walks, own = dict(enumerate(out, 1)), np.zeros((H, W), int)
            for i, path in walks.items():
                own.flat[path] = i
            for i in sorted(walks, key=lambda i: len(walks[i])):  # as for Z: a walk that others see whole is no task (a stub)
                for r, c in zip(*np.divmod(walks[i], W)):
                    n = int(R[r, c] / a)
                    q = own[max(r - n, 0):r + n + 1, max(c - n, 0):c + n + 1]
                    y, x = np.nonzero((q > 0) & (q != i))
                    if not len(y) or np.hypot(y + max(r - n, 0) - r, x + max(c - n, 0) - c).min() * a > R[r, c]:
                        break
                else:
                    own.flat[walks.pop(i)] = 0
            node, fork = ndimage.label(fork, np.ones((3, 3)))[0], np.flatnonzero(fork)
            mid = {n: g[np.argmin(np.hypot(*(x - x.mean(1, keepdims=True))))] for n, g in enumerate(groups(node), 1) for x in [np.array(np.divmod(g, W))]}

            def grow(q):  # the walk goes on from its last cell to the middle of the junction there: all the walks that meet share that cell
                while len(f := fork[joined(np.full(len(fork), q[-1]), fork) & ~np.isin(fork, q)]):
                    m = divmod(mid[node.flat[f[0]]], W)
                    away = [np.hypot(*np.subtract(np.divmod(x, W), m)) for x in f]
                    if node.flat[q[-1]] and np.hypot(*np.subtract(divmod(q[-1], W), m)) <= min(away):
                        break
                    q = np.r_[q, f[np.argmin(away)]]
                return q
            walks = [grow(grow(q)[::-1])[::-1] for q in walks.values()]
            return join(walks)

        node, exit_, serv, val, area, kind = [], [], [], [], [], []
        if walked.any():
            d, (ir, ic) = ndimage.distance_transform_edt(~walked, return_indices=True)
            d *= a
            lab, n = np.zeros((H, W), int), 0
            over = trail & (self.terrain.cuts if self.terrain.cuts is not None else False)  # where a line crosses a trail: its walk goes on
            x = ndimage.label(over, np.ones((3, 3)))[0]
            over &= np.bincount(x.ravel())[x] <= 3  # more cells: the line runs along the trail, and the trail's walk has them
            for m, what in ((trail, "L"), (lines, "L:line")):
                if not m.any():
                    continue
                centre = np.zeros((H, W), int)
                for path in stretches(m if m is trail else m | over):
                    t = self._route(path)[1]
                    part = cut(t)
                    for k in np.unique(part):
                        cells, ts = path[part == k], t[part == k]
                        n += 1
                        centre.flat[cells] = n
                        node.append(cells[0])
                        exit_.append(cells[-1])
                        serv.append((cells[1:], ts[1:] - ts[0]))
                        kind.append(what)
                j = ndimage.distance_transform_edt(centre == 0, return_distances=False, return_indices=True)
                lab[m] = centre[tuple(j)][m]  # each cell of a way: its nearest walk
            near, by = ok & (d <= R), lab[ir, ic]  # by: the nearest walk to each cell
            val = list(np.bincount(by[near], det[near], minlength=n + 1)[1:])
            area = groups(lab)
        else:
            d = np.full((H, W), np.inf)
        def sweep(g):  # the walk that sweeps a zone, lane by lane, and the time to each of its nodes
            r, c = np.divmod(g, W)
            ur, uc = (u.flat[g].mean() for u in up)
            # v numbers the lanes, across the slope: rows, columns or diagonals (sqrt(2) closer), so a lane never zigzags
            _, v, x, k = max(((abs(ur), r, c, 1), (abs(uc), c, r, 1), (abs(ur + uc) / 2 ** 0.5, r + c, c, 2 ** 0.5),
                              (abs(ur - uc) / 2 ** 0.5, r - c, c, 2 ** 0.5)), key=lambda q: q[0])
            v = v - v.min()
            step = max(1, round(2 * np.median(R.flat[g]) / a * k))
            lane = v % step == step // 2
            if not lane.any():
                lane = v == np.sort(v)[len(v) // 2]
            v, x = v[lane], x[lane]
            cells = g[lane][np.lexsort((np.where((v // step) % 2, -x, x), v))]  # boustrophedon: every other lane backwards
            return self._route(cells)

        # each connected piece of a catchment off the walked lines
        todo = groups(label(np.where(ok & ~walked, region, 0), connectivity=1))
        zones, lab = {}, np.zeros((H, W), int)  # id: its cells, lanes and times
        while todo:
            g = todo.pop()
            cells, t = sweep(g)
            if t[-1] > sweep_s:  # cut at the ridge, gully or slope change between its two ends
                q = np.column_stack(np.divmod(g, W)).astype(float)
                q -= q.mean(0)
                o = g[np.argsort(q @ np.linalg.eigh(q.T @ q)[1][:, -1], kind="stable")]  # along its long side
                r, c = np.divmod(g, W)
                box = np.s_[r.min():r.max() + 1, c.min():c.max() + 1]
                m = np.zeros((H, W), int)
                m.flat[g] = -1
                seed = np.zeros((H, W), int)
                n = max(1, len(o) // 4)
                for k, end in ((1, o[:n]), (2, o[-n:])):
                    seed.flat[end[bend.flat[end].argmin()]] = k
                half = watershed(bend[box], seed[box], mask=m[box] < 0)[r - r.min(), c - c.min()]
                todo += [g[half == 1], g[half == 2]]
                continue
            zones[len(zones) + 1] = g, cells, t
            lab.flat[g] = len(zones)
        shared = {z: Counter() for z in zones}  # the border cells that two zones share: none across a walked line
        for x, y in ((lab[1:], lab[:-1]), (lab[:, 1:], lab[:, :-1])):
            for i, j in zip(x[(x != y) & (x > 0) & (y > 0)].tolist(), y[(x != y) & (x > 0) & (y > 0)].tolist()):
                shared[i][j] += 1
                shared[j][i] += 1
        live = set(zones)

        def main(z):  # a zone's most common cover
            return np.bincount(cover.flat[zones[z][0]]).argmax()

        while live:  # the shortest zone joins the neighbour with the longest shared border, if one team can still sweep both
            z = min(live, key=lambda i: (zones[i][2][-1], i))
            same = {y: main(y) == main(z) for y in shared[z]}  # first those with the same cover
            for y in sorted(shared[z], key=lambda y: (not same[y], -shared[z][y], y)):
                if zones[z][2][-1] + zones[y][2][-1] > 1.2 * sweep_s:  # hopeless: skip the lanes
                    continue
                g = np.sort(np.r_[zones[z][0], zones[y][0]])
                cells, t = sweep(g)
                if t[-1] <= sweep_s:
                    zones[z] = g, cells, t
                    del zones[y], shared[z][y]
                    for k, n in shared.pop(y).items():
                        if k != z:
                            shared[z][k] += n
                            shared[k][z] += n
                            del shared[k][y]
                    live.discard(y)
                    break
            else:
                live.discard(z)
        # after the merges, so that a thin strip beside a line can join a zone: what the lines see whole is no zone. Its value
        # is in the nearest walks (val), thus its cells too
        for z in [z for z, (g, *_) in zones.items() if (d.flat[g] <= R.flat[g]).all()]:
            g = zones.pop(z)[0]
            for i in np.unique(by.flat[g]):
                area[i - 1] = np.r_[area[i - 1], g[by.flat[g] == i]]
        for g, cells, t in zones.values():
            node.append(cells[0])
            exit_.append(cells[-1])
            serv.append((cells[1:], t[1:]))
            area.append(g)
            ids, _, q = self._see(cells, t)
            val.append((self.prob[ids] * q)[np.isin(ids, g)].sum())  # outside the zone: other tasks own it
            kind.append("Z")
        for what in sorted({k for _, k in self.points}):
            pts = np.array([x for x, k in self.points if k == what and check.flat[x]], int)
            if not len(pts):
                continue
            rc = np.column_stack(np.divmod(pts, W))
            i, j = cKDTree(rc).query_pairs(30 / a + 1e-6, output_type="ndarray").T  # a group of huts: one task
            near = connected_components(sparse.coo_matrix((np.ones(len(i)), (i, j)), shape=(len(pts), len(pts))), directed=False)[1]
            for g in [np.flatnonzero(near == k) for k in range(near.max() + 1)]:
                todo, cells = list(g[1:]), [g[0]]
                while todo:  # from each to the nearest that is left
                    cells.append(todo.pop(int(np.argmin([np.hypot(*(rc[k] - rc[cells[-1]])) for k in todo]))))
                cells = pts[cells]
                stay = np.repeat(cells, 2)  # each place twice: the team stays there for its check
                node.append(cells[0])
                exit_.append(cells[-1])
                stay, t = self._route(stay)
                serv.append((stay[1:], t[1:]))
                ids, _, q = self.sightings([(stay, t)])
                val.append(self.gain(ids, q).sum())  # what its own walk finds
                area.append(cells)
                kind.append("P:" + what)
        return np.array(node, int), np.array(exit_, int), serv, np.array(val, float), area, kind

    def _route(self, cells):
        """The walk through these cells in order on the graph: (nodes, s from the first). Two cells that no step joins
        (two lanes) get the fastest walk between them: in a box around them if one there takes at most 15 min, else on the whole graph."""
        if len(cells) < 2:
            return cells, np.zeros(len(cells))
        step = np.asarray(self.G[cells[:-1], cells[1:]]).ravel()  # 0: no edge
        step[cells[1:] == cells[:-1]] = CHECK_S
        gap = np.flatnonzero(step == 0)
        nodes, dts, done = [cells[:1]], [np.zeros(1)], 0
        if gap.size:  # search the box around them first: the whole graph is slow
            r, c = np.divmod(self.node_cell, self.shape[1])
            rr, cc = np.divmod(self.node_cell[cells], self.shape[1])
            ids = np.flatnonzero((r >= rr.min() - 12) & (r <= rr.max() + 12) & (c >= cc.min() - 12) & (c <= cc.max() + 12))
            box = self.G[ids][:, ids]
        for k in gap:
            a, b = np.searchsorted(ids, cells[k:k + 2])
            for G, at, i, j, limit in ((box, ids, a, b, 900), (self.G, None, cells[k], cells[k + 1], np.inf)):
                dist, pred = dijkstra(G, indices=i, return_predecessors=True, limit=limit)
                if np.isfinite(dist[j]):
                    path = [j]
                    while path[-1] != i:
                        path.append(pred[path[-1]])
                    path = np.array(path[::-1])
                    via, dt = path[1:] if at is None else at[path[1:]], np.diff(dist[path])
                    break
            else:  # no walk at all: straight, at the search speed
                log.warning("no walk from node %d to %d: a straight step", cells[k], cells[k + 1])
                via = cells[k + 1:k + 2]
                dt = self._run(cells[k:k + 1], via) / (SEARCH * walk.tobler(0))
            nodes += [cells[done + 1:k + 1], via]
            dts += [step[done:k], dt]
            done = k + 1
        nodes.append(cells[done + 1:])
        dts.append(step[done:])
        return np.concatenate(nodes), np.cumsum(np.concatenate(dts))

    def _near_points(self):
        """self.near: cell -> [(n, cells, s)], the walks from the cell to each place n nearer than PASS_M, its check, and back."""
        (H, W), a, self.near = self.shape, self.terrain.cell, {}
        k = int(np.ceil(PASS_M / a))
        for n, (c, _) in enumerate(self.points):
            r, q = divmod(c, W)
            y, x = np.mgrid[max(r - k - 2, 0):min(r + k + 3, H), max(q - k - 2, 0):min(q + k + 3, W)]  # ponytail: a detour stays in this box
            ids, d = (y * W + x).ravel(), np.hypot(y - r, x - q).ravel() * a
            box, i = self.G[ids][:, ids], int(np.searchsorted(ids, c))
            (there, to), (back, fro) = (dijkstra(g, indices=i, return_predecessors=True) for g in (box.T.tocsr(), box))
            for j in np.flatnonzero((d < PASS_M) & np.isfinite(there + back)):
                out, home = [j], [j]
                while out[-1] != i:
                    out.append(to[out[-1]])
                while home[-1] != i:
                    home.append(fro[home[-1]])
                home = home[::-1]
                s = np.r_[there[j] - there[out[1:]], there[j] + CHECK_S + back[home]]
                self.near.setdefault(int(ids[j]), []).append((n, ids[np.r_[out[1:], home].astype(int)], s))

    def _run(self, a, b):
        """The horizontal length (m) of the steps between nodes a and b."""
        W = self.shape[1]
        ra, ca = np.divmod(self.node_cell[a], W)
        rb, cb = np.divmod(self.node_cell[b], W)
        return self.terrain.cell * np.hypot(ra - rb, ca - cb)

    # ---- routes ----

    def path(self, i, j, level=0):
        """Cells after the exit of node i up to the entry of node j, then j's service walk, and their times from the
        exit of i (cached). level: of the team (at_level())."""
        if (i, j, level) not in self._paths:
            *_, at, ids, dist, pred = self.legs[level]
            cells, c, p, stop = [], at[self.hubs[j]], pred[i], at[self.exit[i]]
            while c != stop:
                cells.append(c)
                c = p[c]
            cells = np.array(cells[::-1], int)
            sc, st = self.serv[j]
            self._paths[i, j, level] = (np.concatenate([ids[cells], sc]),
                                        np.concatenate([dist[i, cells], dist[i, at[self.hubs[j]]] + st]).astype(float))
        return self._paths[i, j, level]

    def _passed(self, i, j, level, done):
        """The places that a team checks on its leg from node i to node j, because it comes near: [(place in the leg, walk, s)], and
        their numbers. done: the places that are checked before."""
        if (i, j, level) not in self._pass:
            cells, best = self.path(i, j, level)[0], {}
            if i < self.n_ends:  # the start too
                cells = np.r_[self.hubs[i], cells]
            for at, c in enumerate(cells.tolist(), int(i >= self.n_ends)):
                for n, w, s in self.near.get(c, ()):
                    if n not in self.own[j] and (n not in best or s[-1] < best[n][2][-1]):
                        best[n] = at, w, s
            self._pass[i, j, level] = sorted(((n, *x) for n, x in best.items()), key=lambda x: x[1])
        return [x for x in self._pass[i, j, level] if x[0] not in done]

    def _step(self, k, h, j, t, done):
        """Team k goes on from node h to node j at time t: (the time after j, the checks on the way, the places done), or None: it
        cannot be back in the budget, or j has only places that are done."""
        T, back = self.legs[self.level[k]][:2]
        if t + T[h, j] + back[j, k] > self.budget or self.own[j] and self.own[j] <= done:
            return None
        new = self._passed(h, j, self.level[k], done)
        t += T[h, j] + sum(x[3][-1] for x in new)
        done = done | self.own[j] | {x[0] for x in new}
        b = self.base_hub[k]
        home = back[j, k] + (sum(x[3][-1] for x in self._passed(j, b, self.level[k], done)) if j != b else 0)
        return None if t + home > self.budget else (t, new, done)

    def legs_of(self, seqs):
        """The legs that each team really walks: per team [(from node, to node, start s, checks on the way)], the way home last;
        and the places done. A node that is unreachable, too far to come back from, or taken is skipped."""
        out, taken, done = [], set(range(self.n_ends)), frozenset()
        for k, seq in enumerate(seqs):
            h, t, legs, b = self.start_hub[k], 0.0, [], self.base_hub[k]
            for j in seq:
                if self.task[j] in taken or (x := self._step(k, h, j, t, done)) is None:
                    continue
                legs.append((h, int(j), t, x[1]))
                t, _, done = x
                taken.add(self.task[j])
                h = int(j)
            if h != b:
                new, left = [], self.budget - t - self.legs[self.level[k]][1][h, k]
                for x in self._passed(h, b, self.level[k], done):
                    if x[3][-1] <= left:  # always, after a task (_step)
                        new.append(x)
                        left -= x[3][-1]
                legs.append((h, b, t, new))
                done = done | {x[0] for x in new}
            out.append(legs)
        return out, done

    def feasible(self, seqs):
        """The nodes that each team really does: one that is unreachable, too far to come back from in the budget, or
        whose task is taken (earlier in the route, or by a team before: a task has one owner) is skipped, and the team
        goes on with the next one."""
        return [[j for _, j, _, _ in legs if j >= self.n_ends] for legs in self.legs_of(seqs)[0]]

    def expand(self, seqs):
        """Hub sequences (one per team) to walked routes: [(cells, times s)], the feasible hubs in order, then back to
        the base."""
        routes = []
        for k, legs in enumerate(self.legs_of(seqs)[0]):
            cells, times = [np.array([self.hubs[self.start_hub[k]]])], [np.zeros(1)]
            for i, j, t, new in legs:
                c, dt = self.path(i, j, self.level[k])
                at = 0
                for _, n, w, s_ in new:  # a detour after the n-th cell of the leg
                    cells += [c[at:n], w]
                    times += [t + dt[at:n], t + (dt[n - 1] if n else 0.0) + s_]
                    t, at = t + s_[-1], n
                cells.append(c[at:])
                times.append(t + dt[at:])
            routes.append((np.concatenate(cells), np.concatenate(times)))
        return routes

    def construct(self, choose, seqs=None):
        """Build one hub sequence per team, the teams taking turns (shared 'taken' set: no task twice). seqs: a plan to
        go on from (its feasible part).
        choose(k, cur, cand, t) -> one hub of cand (indices of the free hubs team k can still reach and come back from), or
        None: the team goes back."""
        taken = np.zeros(len(self.hubs), bool)
        taken[:self.n_ends] = True
        plan, done = self.legs_of(seqs or [[]] * self.teams)
        seqs, active = [[j for _, j, _, _ in legs if j >= self.n_ends] for legs in plan], [True] * self.teams
        cur, t = list(self.start_hub), np.zeros(self.teams)
        for k, legs in enumerate(plan):
            taken[self.task[seqs[k]]] = True
            for i, j, t0, new in legs:
                if j >= self.n_ends:
                    cur[k], t[k] = j, t0 + self.legs[self.level[k]][0][i, j] + sum(x[3][-1] for x in new)
        while any(active):
            for k in range(self.teams):
                if not active[k]:
                    continue
                T, back = self.legs[self.level[k]][:2]
                cand = np.flatnonzero(~taken[self.task] & (t[k] + T[cur[k]] + back[:, k] <= self.budget))
                x = None
                while cand.size and (j := choose(k, cur[k], cand, t[k])) is not None and (x := self._step(k, cur[k], int(j), t[k], done)) is None:
                    cand = cand[cand != j]  # with the checks on the way it is too long
                if x is None:
                    active[k] = False
                    continue
                seqs[k].append(int(j))
                taken[self.task[j]] = True
                (t[k], _, done), cur[k] = x, int(j)
        return self.feasible(seqs)  # the teams took turns: in the order of the teams a check on the way can go to another one

    def eta(self, k, cur, cand, t):
        """The constructive heuristic for team k: the hub's prize, discounted at arrival, per hour walked."""
        walk_ = self.legs[self.level[k]][0][cur, cand]
        return self.prize[cand] * self.lam ** ((t + walk_) / 3600) / (np.maximum(walk_, 1.0) / 3600)  # 0 s: a task on the spot

    # ---- scoring ----

    def sightings(self, routes):
        """Every first sighting of a cell by a route: (cell, time s, p), sorted by cell then time. A team on cell s sees
        cell c within min(R_s, R_c) and finds a person there with p = POD_c x min(1, 2 R / cell): when R < cell / 2,
        it sees only that share of the cell's width. A team that stays on the cell of a place to check (self.points: the same
        cell twice in the route) checks it: a second sighting of that cell with p = 1, at the end of the check."""
        out = []
        for cells, times in routes:  # a planner's move changes one or two routes: the others come from the cache
            key = cells.tobytes(), times.tobytes()
            if key not in self._seen:
                if len(self._seen) >= 256:
                    self._seen.clear()
                self._seen[key] = self._see(cells, times)
            out.append(self._seen[key])
        ids, ts, ps = (np.concatenate(x) for x in zip(*out))
        order = np.lexsort((ts, ids))
        return ids[order], ts[order], ps[order]

    def _see(self, cells, times):
        """The first sightings of one route (sightings()), then its checks: (cell, time s, p)."""
        H, W = self.shape
        stay = np.r_[False, cells[1:] == cells[:-1]] & (cells < H * W) & self.inspect[self.node_cell[cells]]
        v, first = np.unique(cells[stay], return_index=True)
        checked = times[stay][first]
        see = self.node_level[cells] >= 0  # nobody sees the ground from a tunnel
        src, times = self.node_cell[cells][see], times[see]
        r, c = np.divmod(src, W)
        rr, cc = r[:, None] + self.off[0], c[:, None] + self.off[1]
        ok = (rr >= 0) & (rr < H) & (cc >= 0) & (cc < W)
        tgt = np.where(ok, rr * W + cc, 0)
        reach = np.minimum(self.R[src][:, None], self.R[tgt])
        ok &= self.off[2] <= reach
        u, first = np.unique(tgt[ok], return_index=True)  # row-major: in walking order, thus the first sighting
        ts = np.broadcast_to(times[:, None], ok.shape)[ok][first]
        ps = (self.pod[tgt] * np.minimum(1, 2 * reach / self.terrain.cell))[ok][first]
        return np.r_[u, v], np.r_[ts, checked], np.r_[ps, np.ones(len(v))]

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
        with Problem(..., starts=where the teams are now, base=the base). After a clue: first the clue map on the terrain before
        any search, then searched() with all the routes until now (a clue map does not know the searches)."""
        post = self.posterior(routes)
        kept = post.sum() / self.prob.sum()
        return replace(self.terrain, prob=post / post.sum(), row=rest_of_world(self.terrain.row, kept))

    # ---- the upper bound ----

    def bound(self):
        """Upper bounds on pos and disc: search theory's optimal allocation (Koopman; Stone 1975). It drops the path:
        no transit, no overlap, no return. Each pass over a cell costs the shortest time in which any route can see it,
        1 / (kappa(R) v): kappa(R) is the most new cells that one metre of a step reveals, v the fastest step into a
        cell within R (and in the reach). The best gain per second comes first, teams x budget seconds in all.
        The cells near a start are free (seen at time 0). Exact where R is the same everywhere; at an edge between
        covers (out of a wood into a meadow) a route sees a wider disk at once, which the bound does not count."""
        H, W = self.shape
        t = self._pass_time()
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
                "passes": np.bincount(o[use] % (H * W), minlength=H * W)}  # the bound's effort: passes per cell

    def _pass_time(self):
        """Per cell: the shortest time (s) in which a route can see it once, 1 / (kappa(R) v) (bound()); 0 near a
        start (seen at time 0), inf out of the reach."""
        H, W = self.shape
        a = self.terrain.cell
        start = np.zeros((H, W), bool)
        start.flat[self.hubs[self.start_hub]] = True
        v_in = self.speed_in()
        dr, dc, d = self.off
        n, out = dr.max(), np.zeros(H * W)
        for R in np.unique(self.R):  # each cell takes the map of its own R
            fp = np.zeros((2 * n + 1, 2 * n + 1), bool)
            fp[dr + n, dc + n] = d <= R
            disk = {(r, c) for r, c in np.argwhere(fp) - n}
            kappa = max(sum((r + mr, c + mc) not in disk for r, c in disk) / (a * np.hypot(mr, mc))
                        for mr, mc in walk.NEIGHBOURS)
            with np.errstate(divide="ignore"):
                t = 1 / (kappa * ndimage.maximum_filter(v_in, footprint=fp, mode="constant"))
            m = self.R == R
            out[m] = np.where(ndimage.binary_dilation(start, fp), 0, t).ravel()[m]
        return out

    def speed_in(self):
        """(H, W) the fastest step into each cell (m/s) from the nodes in the reach (0: none)."""
        return self.terrain.speed_in(self.G, self.reach[self.G.indices])
