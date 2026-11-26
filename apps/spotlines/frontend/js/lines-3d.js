// ---- Lines in 3D: spans in the air between the anchors when terrain is on ----
//
// MapLibre drapes line layers onto the 3D terrain, so a span across a valley
// would follow the ground. With terrain on, the draped "lines" and "selected"
// layers are hidden and the same features are drawn by the engine's undraped
// layer instead (engine/js/lines3d.js):
//   - every line straight from anchor to anchor, ANCHOR_HEIGHT_M above the
//     ground as drawn (map.queryTerrainElevation);
//   - the selected line as its loaded catenary (catenary-ui.js -> setSag3d),
//     with the walker standing on it and a drop line from the walker's feet to
//     the ground -- the walker follows the elevation profile's cursor;
//   - a faint "ghost" of what the terrain hides (depth GREATER), as
//     sterrario's track ghost.
// The invisible "lines-hit" layer stays draped, thus hover and click go
// through pickLine3d / pickSelected3d (screen distance to the drawn segments).
//
// The anchor lines (anchors.js, "anchor-pairs") go the same way: straight from
// rig point to rig point, each end its own rig height above the ground as drawn
// (0 m for bolts, up to the sling max), coloured by score, with ghosts. Their
// draped layers are hidden by anchors.js while terrain is on; hover through
// pickPair3d. The "Lines" and "Hide warned" checkboxes apply here too. Their
// ends use the backend's ground (DTM) height, not the drawn terrain, which may
// be the DSM (the 3D button's DSM mode): an end under a crown is a ghost.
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
import { isTerrainActive } from '../engine/js/map.js';
import {
    map, mapLayersReady, sourceFeatures, LINE_OUTLINE_LAYERS, LINE_COLOR_LAYERS,
    INFRA_ID, INFRA_LINE_LAYER, INFRA_POINT_LAYER, INFRA_POINT_FILTER,
} from './map.js';

const ANCHOR_HEIGHT_M = 1;  // line height above the ground at each anchor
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
const DRAPED = [...LINE_OUTLINE_LAYERS, ...LINE_COLOR_LAYERS, 'selected-outline', 'selected-color'];
// Half widths (px) and opacities as the draped layers in map.js / selection.js.
const LINE = {outline: 2.75, color: 1.5, alpha: 0.9, dimOutline: 0.5, dimColor: 0.45};
const SELECTED = {outline: 4.5, color: 2.75};
const PAIR = {outline: 2.5, color: 1.4};
// The anchor lines to draw: [{i, pts: [A, B] as [lon, lat, m], rgb}].
function anchorPairs() {
    const checked = (id, dflt) => document.getElementById(id)?.checked ?? dflt;
    if (!checked('anchorLines', true)) return [];
    const hideWarned = checked('anchorHideWarned', false);
    return (sourceFeatures['anchor-pairs'] || [])
        .filter(f => !(hideWarned && f.properties.n_warn))
        .map(f => {
            const [a, b] = f.geometry.coordinates;
            return {i: f.properties.i, rgb: cssToRgb(f.properties.color),
                // ends at the backend's ground height (DTM) + rig height: with the DSM drawn,
                // the terrain under a forest anchor is the canopy, not where the sling is
                pts: [[...a, (f.properties.za ?? ground(a)) + f.properties.ha],
                      [...b, (f.properties.zb ?? ground(b)) + f.properties.hb]]};
        });
}
const WHITE = [1, 1, 1], DARK = [0.11, 0.1, 0.09];

let layer = null, ghost = null, infra = null;
let sag = null;      // {coords: [A, B], d, h, pts: [{x, y}], walkerPt: {x, y}}, see setSag3d
let picks = [];      // [{ref, a, b}] with a, b = [lon, lat, m] as drawn
let pairPicks = [];  // [{i, a, b}] of the anchor lines as drawn (i: anchors.js's pair index)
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

// [lon, lat, m] points of a line as drawn, with their fraction t along it.
function curve(f) {
    const [a, b] = f.geometry.coordinates;
    const za = ground(a) + ANCHOR_HEIGHT_M, zb = ground(b) + ANCHOR_HEIGHT_M;
    if (!sag?.coords || !sameSpan(sag.coords, f.geometry.coordinates)) return {pts: [[...a, za], [...b, zb]], ts: [0, 1]};
    // The catenary ends at A's height + h (the backend's ground heights); the
    // drawn terrain differs a little, so spread that difference along the span.
    const fix = zb - za - sag.h;
    const at = ({x, y}) => [...lerp(a, b, x / sag.d), za - y + x / sag.d * fix];
    return {pts: sag.pts.map(at), ts: sag.pts.map(p => p.x / sag.d), walker: at(sag.walkerPt)};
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

const polyline = (pts, rgba, halfWidth) =>
    pts.slice(1).map((b, i) => ({a: pts[i], b, rgba, halfWidth}));

function build() {
    stale = false;
    syncPylonDots();
    if (!layer || !isTerrainActive()) return;
    buildInfra();
    const lines = (sourceFeatures.lines || []).map(f => ({...curve(f), ref: f.properties.ref, rgb: cssToRgb(f.properties.color)}));
    const selected = (sourceFeatures.selected || []).map(f => ({...curve(f), rgb: cssToRgb(f.properties.color)}));
    const dim = selected.length > 0;
    const sel = selected[0];
    const pairs = anchorPairs();
    // Anchor lines under the search lines; outlines first, then colors, then the
    // selected line on top -- as the layer order in map.js.
    const segs = [
        ...pairs.flatMap(p => polyline(p.pts, [...WHITE, 0.9], PAIR.outline)),
        ...pairs.flatMap(p => polyline(p.pts, [...p.rgb, 1], PAIR.color)),
        ...lines.flatMap(l => polyline(l.pts, [...WHITE, dim ? LINE.dimOutline : 1], LINE.outline)),
        ...lines.flatMap(l => polyline(l.pts, [...l.rgb, dim ? LINE.dimColor : LINE.alpha], LINE.color)),
    ];
    if (sel) {
        segs.push(...polyline(sel.pts, [...WHITE, 1], SELECTED.outline), ...polyline(sel.pts, [...sel.rgb, 1], SELECTED.color));
        if (sel.walker) {
            const w = sel.walker;
            segs.push({a: w, b: [w[0], w[1], ground(w)], rgba: [...DARK, 0.6], halfWidth: 0.75},
                {a: w, b: [w[0], w[1], w[2] + WALKER_HEIGHT_M], rgba: [...DARK, 1], halfWidth: 2.5});
        }
    }
    layer.setSegments(segs);
    ghost.setSegments([
        ...pairs.flatMap(p => polyline(p.pts, [...p.rgb, GHOST_ALPHA], PAIR.color)),
        ...lines.flatMap(l => polyline(l.pts, [...l.rgb, GHOST_ALPHA], LINE.color)),
        ...(sel ? polyline(sel.pts, [...sel.rgb, GHOST_ALPHA], SELECTED.color) : []),
    ]);
    picks = lines.map(l => ({ref: l.ref, a: l.pts[0], b: l.pts[l.pts.length - 1]}));
    pairPicks = pairs.map(p => ({i: p.i, a: p.pts[0], b: p.pts[1]}));
    selCurve = sel || null;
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
    for (const {ref, a, b} of picks) {
        const n = nearest([a, b], point);
        if (n && n.d < bestD) [best, bestD] = [ref, n.d];
    }
    return best;
}

// anchors.js's index of the 3D anchor line under a screen point, or null.
export function pickPair3d(point) {
    if (!layer || !isTerrainActive()) return null;
    let best = null, bestD = PICK_PX;
    for (const {i, a, b} of pairPicks) {
        const n = nearest([a, b], point);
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
    layer = addLines3dLayer(map, {id: 'lines-3d', visible: isTerrainActive, pull: PULL});
    ghost = addLines3dLayer(map, {id: 'lines-3d-ghost', visible: isTerrainActive, depthFunc: 'GREATER', pull: PULL});
    map.on('spotlines.setdata', ({sourceId}) => {
        if (sourceId === 'lines' || sourceId === 'selected' || sourceId === 'anchor-pairs') build();
    });
    map.on('terraintoggle', sync);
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
