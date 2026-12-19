// ---- Lines in 3D: spans in the air between the anchors when terrain is on ----
//
// MapLibre drapes line layers onto the 3D terrain, so a span across a valley
// would follow the ground. With terrain on, the draped "lines" and "selected"
// layers are hidden and the same features are drawn by the engine's undraped
// layer instead (engine/js/lines3d.js):
//   - every line from anchor to anchor, each end its rig height (the server's
//     rig_a_m / rig_b_m: max(1.5 m, CHM / 4); ANCHOR_HEIGHT_M before it answers) above
//     its ground (the server's elev_a / elev_b, else the terrain as drawn), hanging on its own weight, nobody on
//     it (catenary-ui.js hangCurve: the Rig section's webbing, backup and
//     pre-tension for its Sag %);
//   - the line being drawn by hand (the "draft" source: preview, then pending)
//     the same way, in the draft pink;
//   - the selected line as its loaded catenary (catenary-ui.js -> setSag3d) -- an open finder
//     line (anchors.openPair) is not drawn twice: its ribbon hangs so, the other ribbons at DIM_ALPHA --
//     with the walker standing on it and a drop line from the walker's feet to
//     the ground, labelled with its length (the drop to the surface drawn: the
//     DSM or the DTM, the 3D button's mode) -- the walker follows the elevation
//     profile's cursor;
//   - a faint "ghost" of what the terrain hides (depth GREATER), as
//     sterrario's track ghost.
// The invisible "lines-hit" layer stays draped, thus hover and click go
// through pickLine3d / pickSelected3d (screen distance to the drawn segments).
//
// The anchor lines (anchors.js, "anchor-pairs") go the same way: hanging from
// rig point to rig point, each end its own rig height above the ground as drawn
// (max(1.5 m, a quarter of the canopy height, `h_a`), the centre coloured by length and the edge by tilt (anchors.js drawPairs), without ghosts: they hide behind the terrain. Their
// draped layers are hidden by anchors.js while terrain is on; hover through
// pickPair3d. The "Lines" and "Hide warned" checkboxes apply here too. Their
// ends use the backend's ground (DTM) height, not the drawn terrain, which may
// be the DSM (the 3D button's DSM mode): an end under a crown is hidden.
//
// The "Aerial hazards" overlay's lines (power, lifts, wires...) go the same
// way, in navy and without ghosts: each vertex INFRA_HEIGHT_M above the
// ground, each cable span hanging as a catenary of parameter INFRA_CAT_M (sag
// grows with the span squared; less where the cable would come within
// INFRA_CLEAR_M of the ground), pipes straight. A 20 m x 8 m T stands at each vertex in view from INFRA_T_MINZOOM;
// the pylon dots on the ground are hidden there.
//
// ponytail: no dashes in 3D (custom and over-water lines are solid there); add
// a distance-along attribute to the engine layer if they're missed.
// ponytail: no hover tooltip on aerial hazard lines in 3D (the draped layer is
// hidden); pick them as pickLine3d does if it's missed.
import { addLines3dLayer, cssToRgb } from '../engine/js/lines3d.js';
import { isTerrainActive, terrainModeLabel } from '../engine/js/map.js';
import { hangCurve } from './catenary-ui.js';
import { selectionState } from './state.js';
import { entry } from './lines.js';
import { DIM_ALPHA } from './constants.js';
import {
    map, mapLayersReady, sourceFeatures, haversine, LINE_OUTLINE_LAYERS, LINE_COLOR_LAYERS,
    INFRA_ID, INFRA_LINE_LAYER, INFRA_POINT_LAYER, INFRA_POINT_FILTER,
} from './map.js';

const ANCHOR_HEIGHT_M = 1.5;  // rig height at an end the server has not rigged yet (a draft): RIG_BASE
const WALKER_HEIGHT_M = 1.7;
const INFRA_HEIGHT_M = 20;    // aerial hazard lines: T height (line above the ground) at each vertex
const INFRA_T_RATIO = 0.4;    // T crossarm width / height: 8 m on 20 m
const INFRA_T_MINZOOM = 14;   // no Ts below this zoom
const INFRA_CAT_M = 1500;     // catenary parameter c = H/w: power lines ~1000-2000 m
const INFRA_CLEAR_M = 10;     // the sag stops this far above the ground
const NAVY = [0, 0, 0.5];     // as map.js's INFRA_COLOR
// Fraction of its distance from the camera a point must be behind the terrain
// to count as hidden (solid line -> ghost). Covers the terrain mesh's
// coarseness; raise it if lines near the ground speckle, lower it if short
// hidden stretches behind crests stay solid.
const PULL = 0.003;
const GHOST_ALPHA = 0.55;
const PICK_PX = 7;
const SELECTED_PICK_PX = 12;  // as detail.js's _MAP_HOVER_PX
const DRAPED = [...LINE_OUTLINE_LAYERS, ...LINE_COLOR_LAYERS, 'selected-outline', 'selected-color', 'draft-outline', 'draft-pending', 'draft-preview'];
const DRAFT_RGB = cssToRgb('#c65f8d');  // as map.js's draft layers
// Half widths (px) and opacities as the draped layers in map.js / selection.js.
const LINE = {outline: 2.75, color: 1.5, alpha: 0.9, dimOutline: DIM_ALPHA, dimColor: DIM_ALPHA};
const SELECTED = {outline: 4.5, color: 2.75};
const PAIR = {outline: 2.4, color: 1.4, flat: 0.6, flatEdge: 0.9, wall: 0.5};  // webbing: px floors; the flat ribbon's half-width and its edge's (m); the band's thickness × a single line's edge half-width (0.45 m, at least 1.2 px)
// The anchor lines to draw: [{i, pts: [[lon, lat, m]], ts, rgb, edge, alpha, sel, walker?}], the open one
// (selectionState.pair) last: hanging as the detail's loaded catenary with the walker, the others at DIM_ALPHA;
// with a clicked cluster (selectionState.cluster), the lines that do not end in it at DIM_ALPHA.
function anchorPairs() {
    const checked = (id, dflt) => document.getElementById(id)?.checked ?? dflt;
    if (!checked('anchorLines', true)) return [];
    const hideWarned = checked('anchorHideWarned', false);
    const open = selectionState.pair?.key, cl = selectionState.cluster;
    return (sourceFeatures['anchor-pairs'] || [])
        .filter(f => !(hideWarned && f.properties.n_warn))
        .map(f => {
            const [a, b] = f.geometry.coordinates;
            // ends at the backend's ground height (DTM) + rig height: with the DSM drawn,
            // the terrain under a forest anchor is the canopy, not where the sling is
            const a3 = [...a, (f.properties.za ?? ground(a)) + f.properties.ha];
            const b3 = [...b, (f.properties.zb ?? ground(b)) + f.properties.hb];
            const sel = open != null && f.properties.key === open;
            return {i: f.properties.i, w: f.properties.w ?? 1, rgb: cssToRgb(f.properties.color), edge: cssToRgb(f.properties.edge ?? '#fff'),
                alpha: open != null ? (sel ? 1 : DIM_ALPHA) : cl != null && f.properties.ca !== cl && f.properties.cb !== cl ? DIM_ALPHA : 1, sel, ...(sel && sag ? onSag(a3, b3) : hung(a3, b3))};
        })
        .sort((p, q) => p.sel - q.sel);
}
const THICK = [PAIR.wall * PAIR.flatEdge, PAIR.wall * PAIR.outline];  // the band's thickness: [m, px floor]
const WHITE = [1, 1, 1], DARK = [0.11, 0.1, 0.09];

let layer = null, ghost = null, infra = null;
let sag = null;      // {coords: [A, B], d, h, pts: [{x, y}], walkerPt: {x, y}}, see setSag3d
let picks = [];      // [{ref, pts}] with pts = [[lon, lat, m]] as drawn
let pairPicks = [];  // [{i, pts}] of the anchor lines as drawn (i: anchors.js's pair index)
let selCurve = null; // {pts: [[lon, lat, m]], ts: [0..1]} of the selected line as drawn
let stale = true;
let heights = new Map();  // "lon,lat" -> ground m as drawn; cleared when the terrain changes

// The selected line's loaded catenary from catenary-ui.js (x along the span,
// y drop below A, both in m; at x = d, y = -h), or null when it has none.
export function setSag3d(s) {
    sag = s;
    build();
}

function ground(c) {
    const key = `${c[0]},${c[1]}`;
    if (!heights.has(key)) heights.set(key, map.queryTerrainElevation(c) ?? 0);
    return heights.get(key);
}

const lerp = (a, b, t) => [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
const sameSpan = (p, q) => p[0][0] === q[0][0] && p[0][1] === q[0][1] && p[1][0] === q[1][0] && p[1][1] === q[1][1];

// The line from a to b ([lon, lat, m]) hanging on its own weight: [lon, lat, m] points
// with their fraction t along it; straight where the solver finds no curve.
function hung(a, b) {
    const d = haversine(a, b), h = b[2] - a[2];
    const c = d > 0 && hangCurve(d, h);
    if (!c) return {pts: [a, b], ts: [0, 1]};
    const fix = h + c[c.length - 1].y;  // hangCurve rounds the rise: spread the rest along the span
    return {pts: c.map(({x, y}) => [...lerp(a, b, x / d), a[2] - y + x / d * fix]), ts: c.map(p => p.x / d)};
}

// The detail's loaded catenary hung from a to b ([lon, lat, m]), with the walker. The catenary
// ends at A's height + h (the backend's heights); the drawn ends differ a little, so spread
// that difference along the span.
function onSag(a, b) {
    const fix = b[2] - a[2] - sag.h;
    const at = ({x, y}) => [...lerp(a, b, x / sag.d), a[2] - y + x / sag.d * fix];
    return {pts: sag.pts.map(at), ts: sag.pts.map(p => p.x / sag.d), walker: at(sag.walkerPt), bkLen: sag.bkLen};
}

// The backup under the open line `pts` ([lon, lat, m], as drawn), `len` m long: taped to the main every
// TAPE_M m of its arc (TAPE_SHORT_M on a main shorter than SHORT_M); each piece between two tapes hangs below the main as a parabola of its share of the
// extra length (piece arc a, length l = a × len / arc: sag √(3a(l − a)/8)). → {pts, tapes: [u], at(u)} (u: m along the main).
// ponytail: the backup's own stretch and weight left out of the shape; the read-out has the numbers.
// A tape is TAPE_LEN_M long, at least TAPE_PX on screen (re-measured when the map stops), at most TAPE_MAX_M.
const TAPE_M = 10, TAPE_SHORT_M = 5, SHORT_M = 20, TAPE_LEN_M = 0.3, TAPE_MAX_M = 2.5, TAPE_PX = 4, BK_N = 8;
function backup(pts, len) {
    const s = [0];
    for (let i = 1; i < pts.length; i++) s.push(s[i - 1] + Math.hypot(haversine(pts[i - 1], pts[i]), pts[i][2] - pts[i - 1][2]));
    const L = s[s.length - 1], r = Math.max(1, len / L);
    const at = (u) => {
        let i = 1;
        while (i < s.length - 1 && s[i] < u) i++;
        const t = Math.max(0, Math.min(1, (u - s[i - 1]) / (s[i] - s[i - 1] || 1)));
        return pts[i - 1].map((v, k) => v + t * (pts[i][k] - v));
    };
    const marks = [];
    const step = L < SHORT_M ? TAPE_SHORT_M : TAPE_M;
    for (let u = 0; u < L - 0.5; u += step) marks.push(u);
    marks.push(L);
    const out = [pts[0]];
    for (let j = 1; j < marks.length; j++) {
        const a = marks[j] - marks[j - 1], sg = Math.sqrt(3 * a * (a * r - a) / 8);
        for (let k = 1; k <= BK_N; k++) {
            const t = k / BK_N, p = at(marks[j - 1] + t * a);
            out.push([p[0], p[1], p[2] - sg * 4 * t * (1 - t)]);
        }
    }
    return {pts: out, tapes: marks.slice(1, -1), at};
}

// [lon, lat, m] points of a line as drawn, with their fraction t along it.
function curve(f) {
    const [a, b] = f.geometry.coordinates;
    const loaded = sag?.coords && sameSpan(sag.coords, f.geometry.coordinates);
    const p = entry(f.properties.ref ?? (loaded ? selectionState.selectedRef : null))?.feature.properties ?? {};  // the selected source has no ref
    const ra = (loaded ? sag.rigA : p.rig_a_m) ?? ANCHOR_HEIGHT_M, rb = (loaded ? sag.rigB : p.rig_b_m) ?? ANCHOR_HEIGHT_M;
    const a3 = [...a, (p.elev_a ?? ground(a)) + ra], b3 = [...b, (p.elev_b ?? ground(b)) + rb];
    return loaded ? onSag(a3, b3) : hung(a3, b3);
}

// One aerial hazard line as drawn: [lon, lat, m] at each vertex, INFRA_HEIGHT_M above the ground.
const infraPoints = (coords) => coords.map(c => [...c, ground(c) + INFRA_HEIGHT_M]);

// The cable of `pts` (vertices from infraPoints): each span hangs as a parabola
// (as a catenary to the eye up to ~10 % sag), the catenary's mid-span sag
// c(cosh(L/2c) - 1) for c = INFRA_CAT_M, less as needed to keep INFRA_CLEAR_M
// above the ground. Where the straight span is
// already lower than that (over a crest), it stays straight.
// ponytail: ground sampled at <= 16 points per span, a narrow crest between
// them is missed; sample every ~25 m if it shows.
function sagged(pts) {
    const out = [pts[0]];
    for (let i = 1; i < pts.length; i++) {
        const a = pts[i - 1], b = pts[i];
        const span = Math.hypot((b[0] - a[0]) * Math.cos(a[1] * Math.PI / 180), b[1] - a[1]) * 111111;
        let s = INFRA_CAT_M * (Math.cosh(span / (2 * INFRA_CAT_M)) - 1);
        const n = Math.min(16, Math.max(1, Math.ceil(s)));  // ~1 segment per metre of sag
        const at = [];
        for (let k = 1; k <= n; k++) {
            const t = k / n, c = lerp(a, b, t), chord = a[2] + t * (b[2] - a[2]), bow = 4 * t * (1 - t);
            if (bow > 0) s = Math.min(s, Math.max(0, (chord - ground(c) - INFRA_CLEAR_M) / bow));
            at.push({c, chord, bow});
        }
        out.push(...at.map(({c, chord, bow}) => [...c, chord - s * bow]));
    }
    return out;
}

// A T at each vertex inside `bounds`: a mast from the ground to the line, and
// a crossarm `width` m wide across the line's direction at the top.
function tees(pts, width, bounds) {
    return pts.flatMap((p, i) => {
        if (!bounds.contains([p[0], p[1]])) return [];
        const prev = pts[Math.max(0, i - 1)], next = pts[Math.min(pts.length - 1, i + 1)];
        const cos = Math.cos(p[1] * Math.PI / 180);
        const dx = (next[0] - prev[0]) * cos, dy = next[1] - prev[1], len = Math.hypot(dx, dy) || 1;
        // Half the crossarm, perpendicular to the line, in degrees.
        const ox = -dy / len * width / 2 / 111111 / cos, oy = dx / len * width / 2 / 111111;
        return [{a: [p[0], p[1], ground(p)], b: p}, {a: [p[0] - ox, p[1] - oy, p[2]], b: [p[0] + ox, p[1] + oy, p[2]]}];
    });
}

function buildInfra() {
    const feats = (sourceFeatures[INFRA_ID] || []).filter(f => f.geometry.type === 'LineString');
    const lines = feats.map(f => infraPoints(f.geometry.coordinates));
    const bounds = map.getBounds();
    const masts = map.getZoom() < INFRA_T_MINZOOM ? [] : lines.flatMap(pts => tees(pts, INFRA_HEIGHT_M * INFRA_T_RATIO, bounds));
    const wires = lines.map((pts, i) => feats[i].properties.kind === 'pipe' ? pts : sagged(pts));
    infra.setSegments([
        ...masts.map(m => ({...m, rgba: [...WHITE, 0.9], halfWidth: 3})),
        ...wires.flatMap(pts => polyline(pts, [...WHITE, 0.6], 2)),
        ...masts.map(m => ({...m, rgba: [...NAVY, 1], halfWidth: 1.75})),
        ...wires.flatMap(pts => polyline(pts, [...NAVY, 1], 1.25)),
    ]);
}

// Pylon dots (kind "support", always at a line vertex) only where no T stands on them.
let tees3d = false;
function syncPylonDots() {
    const on = isTerrainActive() && map.getZoom() >= INFRA_T_MINZOOM;
    if (!map.getLayer(INFRA_POINT_LAYER) || on === tees3d) return;
    tees3d = on;
    map.setFilter(INFRA_POINT_LAYER, on ? ['all', INFRA_POINT_FILTER, ['!=', ['get', 'kind'], 'support']] : INFRA_POINT_FILTER);
}

const polyline = (pts, rgba, halfWidth, flat = 0, bias = 0) =>
    pts.slice(1).map((b, i) => ({a: pts[i], b, rgba, halfWidth, flat, bias}));
// The solid layer writes depth: a colour sits over its white edge in one plane, so it is moved a little toward the camera.
const ON_TOP = 0.001;

// The drop line's label: a marker at its foot (MapLibre puts it on the terrain), w the walker's
// feet [lon, lat, m] or null.
let dropTip = null;
function setDropTip(w) {
    if (!w) return void (dropTip?.remove(), dropTip = null);
    if (!dropTip) {
        const el = document.createElement('div');
        el.className = 'drop-tip';
        dropTip = new maplibregl.Marker({element: el, anchor: 'left', offset: [6, -10]});
    }
    dropTip.getElement().textContent = `↕ ${(w[2] - ground(w)).toFixed(1)} m · ${terrainModeLabel() ?? 'ground'}`;
    dropTip.setLngLat([w[0], w[1]]).addTo(map);
}

// infraToo false: only the spotlines lines changed (the draft follows the mouse).
function build(infraToo = true) {
    if (infraToo) stale = false;
    syncPylonDots();
    if (!layer || !isTerrainActive()) return setDropTip(null);
    if (infraToo) buildInfra();
    const lines = (sourceFeatures.lines || []).map(f => ({...curve(f), ref: f.properties.ref, rgb: cssToRgb(f.properties.color)}));
    const selected = (sourceFeatures.selected || []).map(f => ({...curve(f), rgb: cssToRgb(f.properties.color)}));
    const dim = selected.length > 0;
    const sel = selected[0];
    const pairs = anchorPairs();
    const drafts = (sourceFeatures.draft || []).map(f => ({...curve(f), alpha: f.properties.role === 'pending' ? 0.8 : 0.6}));
    // Anchor lines under the search lines; outlines first, then colors, then the
    // selected line on top -- as the layer order in map.js.
    const segs = [
        // The webbing as a band: its underside (a copy PAIR.wall half-widths lower on screen, so at the top's depth),
        // the side walls, then the top. Each part `back` (bias steps of ON_TOP) behind the next, so the top
        // covers the rest where they overlap on screen.
        // One thickness for all (a cluster's wider line too): a single line's, in m with a px floor.
        ...[{wall: null, drop: THICK, back: 2}, {wall: THICK, drop: null, back: 1}, {wall: null, drop: null, back: 0}].flatMap(({wall, drop, back}) => [
            ...pairs.flatMap(p => polyline(p.pts, [...p.edge, Math.min(0.9, p.alpha)], PAIR.outline * p.w, PAIR.flatEdge * p.w, -back * ON_TOP)
                .map(s => ({...s, wall, drop}))),
            ...(wall ? [] : pairs.flatMap(p => polyline(p.pts, [...p.rgb, p.alpha], PAIR.color * p.w, PAIR.flat * p.w, (1 - back) * ON_TOP)
                .map(s => ({...s, drop})))),
        ]),
        ...lines.flatMap(l => polyline(l.pts, [...WHITE, dim ? LINE.dimOutline : 1], LINE.outline)),
        ...lines.flatMap(l => polyline(l.pts, [...l.rgb, dim ? LINE.dimColor : LINE.alpha], LINE.color, 0, ON_TOP)),
        ...drafts.flatMap(l => polyline(l.pts, [...WHITE, l.alpha], LINE.outline)),
        ...drafts.flatMap(l => polyline(l.pts, [...DRAFT_RGB, 1], LINE.color, 0, ON_TOP)),
    ];
    if (sel) segs.push(...polyline(sel.pts, [...WHITE, 1], SELECTED.outline), ...polyline(sel.pts, [...sel.rgb, 1], SELECTED.color, 0, ON_TOP));
    const open = sel || pairs.find(p => p.sel);  // the selected line, or the open finder line's ribbon
    setDropTip(open?.walker);
    if (open?.bkLen) {
        // The backup: a white band as wide as the main (ribbon + edge) and as thick (`tk`: a finder line's
        // band thickness, a search line's lower px edge), its top against the main's underside, behind it
        // where they touch; black tape every TAPE_M m (5 m under 20 m) all round both (top, walls, underside).
        const pair = open !== sel;
        const [flat, halfWidth, tk] = pair
            ? [PAIR.flatEdge * open.w, PAIR.outline * open.w, THICK] : [1e-3, SELECTED.outline, [0, SELECTED.outline]];  // 1e-3 m: px-floored
        const tk2 = tk.map(x => 2 * x);
        const bk = backup(open.pts, open.bkLen);
        // as the main's band: underside, walls, top, each a step (ON_TOP) in front of the one before
        segs.push(...polyline(bk.pts, [...WHITE, 1], halfWidth, flat)
            .flatMap(s => [{...s, drop: tk2, bias: -5 * ON_TOP}, {...s, drop: tk, wall: tk, bias: -4 * ON_TOP}, {...s, drop: tk, bias: -3 * ON_TOP}]));
        for (const u of bk.tapes) {
            const p = layer.project(bk.at(u - 1)), q = layer.project(bk.at(u + 1));
            const pxPerM = p && q ? Math.hypot(q[0] - p[0], q[1] - p[1]) / 2 : 0;
            const half = Math.min(TAPE_MAX_M / 2, Math.max(TAPE_LEN_M, pxPerM > 0 ? TAPE_PX / pxPerM : 0) / 2);
            const tape = {a: bk.at(u - half), b: bk.at(u + half), rgba: [0, 0, 0, 1], halfWidth, flat, bias: 3 * ON_TOP};
            segs.push(tape, {...tape, wall: tk2}, {...tape, drop: tk2});
        }
    }
    if (open?.walker) {
        const w = open.walker;
        segs.push({a: w, b: [w[0], w[1], ground(w)], rgba: [...DARK, 0.6], halfWidth: 0.75},
            {a: w, b: [w[0], w[1], w[2] + WALKER_HEIGHT_M], rgba: [...DARK, 1], halfWidth: 2.5});
    }
    layer.setSegments(segs);
    ghost.setSegments([
        ...lines.flatMap(l => polyline(l.pts, [...l.rgb, GHOST_ALPHA], LINE.color)),
        ...(sel ? polyline(sel.pts, [...sel.rgb, GHOST_ALPHA], SELECTED.color) : []),
        ...drafts.flatMap(l => polyline(l.pts, [...DRAFT_RGB, GHOST_ALPHA], LINE.color)),
    ]);
    picks = lines.map(l => ({ref: l.ref, pts: l.pts}));
    pairPicks = pairs.map(p => ({i: p.i, pts: p.pts}));
    selCurve = open || null;
}

function sync() {
    const on = isTerrainActive();
    for (const id of DRAPED) map.setLayoutProperty(id, 'visibility', on ? 'none' : 'visible');
    if (map.getLayer(INFRA_LINE_LAYER)) map.setLayoutProperty(INFRA_LINE_LAYER, 'visibility', on ? 'none' : 'visible');
    build();
}

// Nearest point of a drawn polyline to a screen point: {i, u, d} (segment, fraction, px).
function nearest(pts, point) {
    let best = null;
    for (let i = 1; i < pts.length; i++) {
        const p = layer.project(pts[i - 1]), q = layer.project(pts[i]);
        if (!p || !q) continue;
        const dx = q[0] - p[0], dy = q[1] - p[1], len2 = dx * dx + dy * dy;
        const u = len2 ? Math.max(0, Math.min(1, ((point.x - p[0]) * dx + (point.y - p[1]) * dy) / len2)) : 0;
        const d = Math.hypot(point.x - p[0] - u * dx, point.y - p[1] - u * dy);
        if (!best || d < best.d) best = {i, u, d};
    }
    return best;
}

// The ref of the 3D line under a screen point, or null (also when terrain is off).
export function pickLine3d(point) {
    if (!layer || !isTerrainActive()) return null;
    let best = null, bestD = PICK_PX;
    for (const {ref, pts} of picks) {
        const n = nearest(pts, point);
        if (n && n.d < bestD) [best, bestD] = [ref, n.d];
    }
    return best;
}

// anchors.js's index of the 3D anchor line under a screen point, or null.
export function pickPair3d(point) {
    if (!layer || !isTerrainActive()) return null;
    let best = null, bestD = PICK_PX;
    for (const {i, pts} of pairPicks) {
        const n = nearest(pts, point);
        if (n && n.d < bestD) [best, bestD] = [i, n.d];
    }
    return best;
}

// Fraction t (0..1) along the selected line under a screen point, or null.
export function pickSelected3d(point) {
    if (!layer || !isTerrainActive() || !selCurve) return null;
    const n = nearest(selCurve.pts, point);
    if (!n || n.d > SELECTED_PICK_PX) return null;
    const {ts} = selCurve;
    return ts[n.i - 1] + n.u * (ts[n.i] - ts[n.i - 1]);
}

mapLayersReady.then(() => {
    // Below the spotlines lines; only while the overlay is on.
    infra = addLines3dLayer(map, {id: 'infra-3d', visible: () => isTerrainActive() && !!map.getSource(INFRA_ID), pull: PULL});
    layer = addLines3dLayer(map, {id: 'lines-3d', visible: isTerrainActive, pull: PULL, depthWrite: true});  // depth written: a nearer line (its white edge too) hides a farther one
    ghost = addLines3dLayer(map, {id: 'lines-3d-ghost', visible: isTerrainActive, depthFunc: 'GREATER', pull: PULL});
    map.on('spotlines.setdata', ({sourceId}) => {
        if (sourceId === 'lines' || sourceId === 'selected' || sourceId === 'anchor-pairs') build();
        else if (sourceId === 'draft') build(false);
    });
    map.on('terraintoggle', sync);
    // The Rig fields (webbing, backup, walker, Sag %) set how the lines hang: re-hang after a pause.
    let rigTimer = 0;
    document.getElementById('panel-filters')?.addEventListener('input', () => {
        clearTimeout(rigTimer);
        rigTimer = setTimeout(() => build(false), 300);
    });
    // Terrain heights change as the camera moves (the mesh's detail follows
    // the view) and as elevation tiles arrive: resample once things settle.
    const changed = () => {
        stale = true;
        heights = new Map();
    };
    map.on('moveend', changed);
    map.on('sourcedata', (e) => {
        if (e.sourceId && map.getSource(e.sourceId)?.type === 'raster-dem') changed();
        if (e.sourceId === INFRA_ID) {  // overlay turned on (layers new, with the default filter) or refetched
            stale = true;
            tees3d = false;
        }
    });
    map.on('idle', () => { if (stale) build(); });
    sync();
});
