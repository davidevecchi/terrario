// ---- Highline anchors (docs/anchor-finding.md, v1) ----
//
// Only inside the searched area (Highline tab: Select area, then Search): the
// server neither computes nor draws anything outside it. Within it, "Show" follows the map: the heatmap as map tiles from zoom 10 (/anchors/heat;
// the server prepares missing 500 m tiles from zoom 15, below it shows only
// what is cached), each cell from red (far) through yellow to green (passes
// every rule); the anchors that pass every rule as points from zoom 13. The area's lines (/anchors/view): the
// lines between facing anchors (backend find_pairs), coloured by score. Hover: the details.
import { searchState, drawLineState, selectionState } from './state.js';
import { isTerrainActive } from '../engine/js/map.js';
import { pickPair3d } from './lines-3d.js';
import { map, mapLayersReady, setData, showTip, hideTip } from './map.js';
import { setStatus, setHint, setStep, currentStep, searchProgress, jobProgress } from './status.js';
import { bboxOf, areaSize, startArea } from './draw.js';
import { downloads } from './downloads.js';
import { formatBytes, formatEta } from '../engine/js/downloads.js';
import { runCustomPairAnalysis } from './draw-line.js';
import { lengthRange } from './length.js';
import { cmapColor, _interp, WISTIA } from './colormaps.js';
import { _escXml as esc } from './corridor.js';
import { DIM_ALPHA } from './constants.js';
import { isaQuery } from './catenary-ui.js';

const props = [];  // index -> an anchor's properties (MapLibre returns flat ones)
const pairProps = [];  // the same for the lines
const pairCoords = [];  // index -> [A, B] [lon, lat] of each line
const pairColors = [];  // index -> the line's centre colour
export const viewPairs = () => pairProps.map((p, i) => ({p, coords: pairCoords[i]}));  // flow.js's results list
const HEAT_MINZOOM = 10;

// Score colours, as the points' and the 2D lines' paint: red 0.15, yellow 0.35, green 0.6 (the score's
// 10th percentile, between its median and 75th, and its 90th on a real area).
const SCORE_STOPS = [[0.15, [220, 38, 38]], [0.35, [250, 204, 21]], [0.6, [22, 163, 74]]];
export function scoreColor(v) {
    const s = SCORE_STOPS;
    if (v <= s[0][0]) return `rgb(${s[0][1]})`;
    for (let k = 1; k < s.length; k++) {
        if (v <= s[k][0]) {
            const t = (v - s[k - 1][0]) / (s[k][0] - s[k - 1][0]);
            return `rgb(${s[k - 1][1].map((c, j) => Math.round(c + t * (s[k][1][j] - c)))})`;
        }
    }
    return `rgb(${s[s.length - 1][1]})`;
}

const KIND_COLOR = {
    tree: '#15803d', forest: '#15803d',
    cliff: '#9a3412', rock_wall: '#9a3412', rock_surface: '#9a3412', climbing_top: '#9a3412',
    guard_rail: '#475569',
};
export const KIND_LABEL = {
    tree: 'Tree', forest: 'Forest (estimated)', cliff: 'Cliff (OSM)',
    rock_surface: 'Rock (bolts)', rock_wall: 'Rock wall (bolts, rope access)', climbing_top: 'Climbing route top', guard_rail: 'Guard rail',
};

mapLayersReady.then(() => {
    const empty = {type: 'FeatureCollection', features: []};
    map.addSource('anchor-pairs', {type: 'geojson', data: empty});
    map.addSource('anchors', {type: 'geojson', data: empty});
    map.addSource('anchor-hulls', {type: 'geojson', data: empty});
    map.addSource('anchor-heat', {type: 'raster', tiles: [heatUrl()], tileSize: 256,
        minzoom: HEAT_MINZOOM, maxzoom: 17});
    const before = 'lines-outline-solid';  // lines stay on top
    map.addLayer({id: 'anchor-heat', type: 'raster', source: 'anchor-heat', layout: {visibility: 'none'},
        paint: {'raster-opacity': 0.8, 'raster-resampling': 'linear', 'raster-fade-duration': 0}}, before);  // smooth, as the server's Gaussian
    // The anchors that pass every rule: fill by score, ring by kind.
    map.addLayer({id: 'anchors', type: 'circle', source: 'anchors', minzoom: 13, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 13, 1.5, 16, 3, 19, 7],
        'circle-color': ['interpolate', ['linear'], ['get', 'score'], 0.15, '#dc2626', 0.35, '#facc15', 0.6, '#16a34a'],
        'circle-stroke-color': ['get', 'kind_color'], 'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 13, 0.5, 16, 1.5],
    }}, before);
    applyDots();
    map.on('mousemove', 'anchors', (e) => showTip(e.lngLat, tooltip(props[e.features[0].properties.i])));
    map.on('mouseleave', 'anchors', hideTip);
    // The hull round each cluster of anchors at the end of a line (anchors within an ellipsoid of 20 m in the plan and 10 m in height, chained).
    // The two hulls of the clicked line are highlighted (`hl`).
    const hl = (on, off) => ['case', ['==', ['get', 'hl'], 1], on, off];
    map.addLayer({id: 'anchor-hulls', type: 'fill', source: 'anchor-hulls', paint: {
        'fill-color': '#2563eb', 'fill-opacity': hl(0.4, 0.15)}}, before);
    map.addLayer({id: 'anchor-hulls-outline', type: 'line', source: 'anchor-hulls', paint: {
        'line-color': hl('#1d4ed8', '#2563eb'),
        'line-width': ['interpolate', ['linear'], ['zoom'], 13, hl(2, 0.8), 18, hl(4, 2)]}}, before);
    // Lines between anchors (find_pairs), above the points: they are the result. Drawn as webbing: a flat band
    // with square ends (not a round cord), colour by the mean anchor score, a white edge and a dashed stitch down the middle.
    const band = (z13, z17) => ['interpolate', ['linear'], ['zoom'], 13, ['*', z13, ['get', 'w']], 17, ['*', z17, ['get', 'w']]];
    map.addLayer({id: 'anchor-pairs-casing', type: 'line', source: 'anchor-pairs', layout: {'line-cap': 'butt'},
        paint: {'line-color': ['get', 'edge'], 'line-width': band(3.6, 7.5)}}, before);
    map.addLayer({id: 'anchor-pairs', type: 'line', source: 'anchor-pairs', layout: {'line-cap': 'butt'}, paint: {
        'line-width': band(2.2, 5), 'line-color': ['get', 'color']}}, before);
    map.addLayer({id: 'anchor-pairs-stitch', type: 'line', source: 'anchor-pairs', layout: {'line-cap': 'butt'}, paint: {
        'line-width': ['interpolate', ['linear'], ['zoom'], 13, 0.4, 17, 0.8], 'line-color': '#ffffff',
        'line-dasharray': [3, 3], 'line-opacity': 0.8}}, before);
    map.on('mousemove', 'anchor-pairs', (e) => showTip(e.lngLat, pairTip(pairProps[e.features[0].properties.i])));
    // In 3D the draped lines are hidden: hover the lines as drawn in the air.
    let tip3d = false;
    map.on('mousemove', (e) => {
        const i = pickPair3d(e.point);
        if (i != null) showTip(e.lngLat, pairTip(pairProps[i]));
        else if (tip3d) hideTip();
        tip3d = i != null;
    });
    const open = (i) => {
        if (i == null || searchState.areaMode || drawLineState.active) return;
        openPair(i);
    };
    // A click on a line opens it; on a cluster's hull, it lights the lines that end in that cluster
    // (the others at DIM_ALPHA; again on the same hull or a click on nothing: all back).
    const pick = open;
    const onLine = (e) => pickPair3d(e.point) != null || map.queryRenderedFeatures(e.point, {layers: ['anchor-pairs']}).length > 0;
    const onHull = (e) => map.queryRenderedFeatures(e.point, {layers: ['anchor-hulls']}).length > 0;
    map.on('click', 'anchor-pairs', (e) => pick(e.features[0].properties.i));
    map.on('click', 'anchor-hulls', (e) => {
        if (onLine(e) || searchState.areaMode || drawLineState.active) return;
        const id = e.features[0].properties.id;
        setCluster(selectionState.cluster === id ? null : id);
    });
    map.on('click', (e) => {
        pick(pickPair3d(e.point));
        if (selectionState.cluster != null && !onLine(e) && !onHull(e)) setCluster(null);
    });
    map.on('mouseenter', 'anchor-pairs', () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', 'anchor-pairs', () => { map.getCanvas().style.cursor = ''; });
    map.on('mouseenter', 'anchor-hulls', () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', 'anchor-hulls', () => { map.getCanvas().style.cursor = ''; });
    map.on('terraintoggle', applyLines);
    map.on('spotlines.pairselect', applyPairDim);
    applyLines();
    applyShowHeat();
    map.on('mouseleave', 'anchor-pairs', hideTip);
    applyHideWarned();
});

function tooltip(p) {
    const terms = Object.entries(p.score_terms).map(([k, v]) => `${k} ${v}`).join(' · ');
    const warn = p.warnings.length ? `<br><span style="color:#b91c1c">⚠ ${p.warnings.map(esc).join(', ')}</span>` : '';
    const info = p.info.length ? `<br>${p.info.map(esc).join(', ')}` : '';
    return `<b>${KIND_LABEL[p.anchor_type] ?? esc(p.anchor_type)}</b> · score ${p.score}`
        + `<br>take-off ${p.takeoff_m} m · rig ${p.h_a} m · sector ${p.sector_deg[0]}°–${p.sector_deg[1]}° (${p.sector_width_deg}°)`
        + `<br><span style="font-size:11px">${terms}</span>${warn}${info}`
        + (p.dem_lowres ? '<br><i>Coarse DEM: a hint only</i>' : '')
        + (p.osm_refs.length ? `<br><span style="font-size:11px">${p.osm_refs.map(esc).join(', ')}</span>` : '');
}

function pairTip(p) {
    const warn = p.warnings.length ? `<br><span style="color:#b91c1c">⚠ ${p.warnings.map(esc).join(', ')}</span>` : '';
    const clear = (p.min_clearance_m == null ? 'inside the anchors\' crowns' : `min clearance ${p.min_clearance_m} m`)
        + (p.s_a_m || p.s_b_m ? ` · fall test fails ${p.s_a_m} m at A, ${p.s_b_m} m at B` : '');
    // The server's isa_std_ok: the ISA's own 2 (1.5 m leash + S) under the line (the search uses 2 × 1.5 m + S too)
    const notIsa = p.isa_std_ok === false ? '<br><span style="color:#b91c1c">⚠ Not ISA: too low for 2 (1.5 m leash + sag)</span>' : '';
    return `<b>Line ${p.length_m} m</b> · ${p.angle_deg}° · score ${p.score}` + (p.n_lines > 1 ? ` · best of ${p.n_lines} between these clusters` : '')
        + `<br>${clear}<br>${KIND_LABEL[p.type_a] ?? esc(p.type_a)} ↔ ${KIND_LABEL[p.type_b] ?? esc(p.type_b)}${warn}${notIsa}`
        + '<br><i style="font-size:11px">Click: open in details</i>';
}

// Open a line (map click or the results list): analysed as a custom line (/spot/pair) for the detail
// panel, but drawn as this ribbon, not as a line of its own (lines.js skips entries with a `pair`):
// lines-3d.js hangs the ribbon as the detail's loaded catenary, the other lines at half opacity.
export function openPair(i) {
    selectionState.cluster = null;  // the open line's dim replaces the cluster's
    const coords = pairCoords[i];
    const {ca, cb} = pairProps[i];
    runCustomPairAnalysis(coords[0], coords[1], null, {key: coords.flat().join(), coords, color: pairColors[i], ca, cb});
}

function setCluster(id) {
    selectionState.cluster = id;
    applyPairDim();
}

// The open line (selectionState.pair) at full opacity, the others at DIM_ALPHA; with no open line, the
// lines of the clicked cluster (selectionState.cluster) the same (2D; lines-3d.js does 3D).
function applyPairDim() {
    const pair = selectionState.pair, k = pair?.key, c = selectionState.cluster;
    light(pair ? {a: pair.ca, b: pair.cb} : c != null ? {a: c, b: c} : null);  // the open line's two hulls, or the cluster's
    const on = k ? ['==', ['get', 'key'], k] : c != null ? ['any', ['==', ['get', 'ca'], c], ['==', ['get', 'cb'], c]] : null;
    const op = (v) => on ? ['case', on, v, DIM_ALPHA] : v;
    for (const [id, v] of [['anchor-pairs-casing', 1], ['anchor-pairs', 1], ['anchor-pairs-stitch', 0.8]])
        if (map.getLayer(id)) map.setPaintProperty(id, 'line-opacity', op(v));
    map.fire('spotlines.setdata', {sourceId: 'anchor-pairs'});  // the 3D layer rebuilds
}

function drawPoints(features) {
    props.length = 0;
    setData('anchors', features.map(f => {
        const p = f.properties, i = props.push(p) - 1;
        return {type: 'Feature', geometry: f.geometry, properties: {
            i, score: p.score, n_warn: p.warnings.length, kind_color: KIND_COLOR[p.anchor_type] ?? '#475569'}};
    }));
}

// Width factor of a line: 1 for one line, more with the number of lines between its two clusters (log, at most 4).
const widthOf = (p) => Math.min(4, 1 + 0.6 * Math.log(p.n_lines || 1));
function drawPairs(features) {
    pairProps.length = 0;
    pairCoords.length = 0;
    pairColors.length = 0;
    // Centre colour: the length on the length colormap, across the Length range. Edge: the tilt on
    // Wistia, from 0° to the Line tilt maximum.
    const [lo, hi] = lengthRange.get();
    const lenColor = (m) => cmapColor(hi > lo ? (m - lo) / (hi - lo) : 0.5);
    const tiltMax = parseFloat(document.getElementById('maxSlope')?.value) || 0;
    const tiltColor = (deg) => _interp(WISTIA, tiltMax > 0 ? deg / tiltMax : 0);
    setData('anchor-pairs', features.map(f => {
        const i = pairProps.push(f.properties) - 1;
        pairCoords.push(f.geometry.coordinates);
        const color = pairColors[pairColors.push(lenColor(f.properties.length_m)) - 1];
        return {type: 'Feature', geometry: f.geometry,
            properties: {i, key: f.geometry.coordinates.flat().join(), ca: f.properties.ca, cb: f.properties.cb, w: widthOf(f.properties), score: f.properties.score, n_warn: f.properties.warnings.length,
                color, edge: tiltColor(f.properties.angle_deg), ha: f.properties.h_a, hb: f.properties.h_b,
                za: f.properties.z_a, zb: f.properties.z_b}};
    }));
}

// The rules as query parameters. The fall rules (length range, Unwalkable ends, Max drop, the sag
// of isaQuery) change only arithmetic on the server's cached tiles (heat and anchors use the
// mean length); the corridor and the reach need a new march per tile.
function ruleParams() {
    const num = (id) => parseFloat(document.getElementById(id).value);
    const [min_m, max_m] = lengthRange.get();
    const qs = new URLSearchParams({
        clearance_m: (num('clearanceM') || 0) / 2, reach_m: num('anchorReachM'), reach_dz: num('anchorReachDz'),
        min_m, max_m, fail_m: num('failM') || 0, max_slope: num('maxSlope') || 0, ...isaQuery(),
    });  // the surface: always the DSM on the server (the 3D button's DSM/DTM is the 3D map only)
    if (!Number.isNaN(num('maxDropM'))) qs.set('max_drop_m', num('maxDropM'));  // empty: 2 leash + S
    return qs;
}
// heatVersion: a new URL makes MapLibre fetch the tiles again (a DSM tile came in).
let heatVersion = 0;
// The searched area (draw.js {shape, ring}): heat, anchors, lines and warm-up stay in
// it. Sent as a box "west,south,east,north" (View, Box) or a ring "lon,lat;..." (Pin, Free).
let area = null;
const areaParams = () => {
    const qs = ruleParams();
    if (area) {
        qs.set('area', area.ring.map(([lon, lat]) => `${lon.toFixed(5)},${lat.toFixed(5)}`).join(';'));
    }
    return qs;
};
const heatUrl = () => `${location.origin}/anchors/heat/{z}/{x}/{y}.png?${areaParams()}&v=${heatVersion}`;
const active = () => area != null && document.getElementById('panel-filters').dataset.tab === 'high';  // the Highline tab's area

// Highline Search: the anchor finder in this area (Show on).
export function searchAnchors(a) {
    area = a;
    searching = 'start';
    shown = 0;
    jobProgress(0, 'Starting…');
    const on = document.getElementById('anchorsOn');
    on.dispatchEvent(new Event('change'));
    rulesChanged();  // new heat URL, the view again: the ready tiles show at once
    startJob(a);  // the server fetches and prepares the rest
}

function applyShowHeat() {
    if (map.getLayer('anchor-heat')) {
        map.setLayoutProperty('anchor-heat', 'visibility', active() && document.getElementById('anchorHeat').checked ? 'visible' : 'none');
    }
}
document.getElementById('anchorHeat').addEventListener('change', applyShowHeat);
// Draped lines only in 2D (lines-3d.js draws them in the air with terrain on).
function applyLines() {
    const v = document.getElementById('anchorLines').checked && !isTerrainActive() ? 'visible' : 'none';
    for (const id of ['anchor-pairs', 'anchor-pairs-casing', 'anchor-pairs-stitch']) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', v);
    for (const id of ['anchor-hulls', 'anchor-hulls-outline']) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', document.getElementById('anchorLines').checked ? 'visible' : 'none');
    map.fire('spotlines.setdata', {sourceId: 'anchor-pairs'});  // the 3D layer rebuilds
}
document.getElementById('anchorLines').addEventListener('change', applyLines);

function applyHideWarned() {
    const hide = document.getElementById('anchorHideWarned').checked;
    for (const id of ['anchors', 'anchor-pairs', 'anchor-pairs-casing', 'anchor-pairs-stitch']) {
        if (map.getLayer(id)) map.setFilter(id, hide ? ['==', ['get', 'n_warn'], 0] : null);
    }
}
document.getElementById('anchorHideWarned').addEventListener('change', () => {
    applyHideWarned();
    map.fire('spotlines.setdata', {sourceId: 'anchor-pairs'});
});


// Lines of the searched area, whatever the zoom; the previous request is
// dropped when the map moves on or a rule changes.
let viewCtl = null, viewTimer = null, dsmTimer = null, viewQueued = false;
const DSM_POLL_MS = 15000;  // while the server downloads DSM sheets (the view shows the DTM meanwhile)

function refreshView() {
    clearTimeout(viewTimer);
    viewQueued = true;
    viewTimer = setTimeout(loadView, 250);
}

// The searched area's box in cells of CELL_DEG (the server takes at most 12 km per side and
// builds one surface grid per request): the lines follow the area, not the map view.
const CELL_DEG = 0.02;
function areaCells() {
    const a = bboxOf(area.ring), out = [];
    for (let s = a.south; s < a.north; s += CELL_DEG)
        for (let w = a.west; w < a.east; w += CELL_DEG)
            out.push({south: s, north: Math.min(s + CELL_DEG, a.north), west: w, east: Math.min(w + CELL_DEG, a.east)});
    return out;
}

// What the views loaded, kept while the area and the rules stay the same: a pan or a zoom
// adds to it and never drops it (zoomed out or outside the area, it stays on the map).
// key: the view request without its box; a new key (a rule, the length range, the area)
// or a new DSM tile (the DSM replaces the DTM results) starts again; tiles the Search job
// gets ready only add. Anchors and lines are keyed by their coordinates.
let kept = {key: null, lines: new Map(), points: new Map(), hulls: new Map()};
// The open line's two cluster hulls are highlighted (applyPairDim). null: none.
let lit = null;  // {a, b}: cluster keys (the lines' ca, cb; the hulls' id)
function drawHulls() {
    setData('anchor-hulls', [...kept.hulls.values()].map(f =>
        ({...f, properties: {...f.properties, hl: lit && (f.properties.id === lit.a || f.properties.id === lit.b) ? 1 : 0}})));
}
function light(sel) {
    lit = sel;
    drawHulls();
}
function keep(key, lines = [], points = [], hulls = []) {
    if (key !== kept.key) {
        kept = {key, lines: new Map(), points: new Map(), hulls: new Map()};
        lit = null;
        if (selectionState.cluster != null) setCluster(null);  // new clusters: the old key matches none
    }
    for (const f of lines) kept.lines.set(f.geometry.coordinates.flat().join(), f);
    for (const f of points) kept.points.set(f.geometry.coordinates.join(), f);
    for (const f of hulls) kept.hulls.set(f.geometry.coordinates.flat(Infinity).join(), f);
    drawHulls();
    drawPairs([...kept.lines.values()]);
    drawPoints([...kept.points.values()]);
}

async function loadView() {
    viewQueued = false;
    try { await viewStep(); } finally { settle(); }
}
async function viewStep() {
    clearTimeout(dsmTimer);
    viewCtl?.abort();
    viewCtl = null;
    if (!active()) {
        keep(null);
        if (document.getElementById('panel-filters').dataset.tab === 'high') setStatus(null);
        return;
    }
    const qs = areaParams();  // with the fall rules (ruleParams)
    // The fall test (1.5 m leash: the server's) reads the sag % (the walker's mid-span sag) and, with a backup, what its
    // loaded sag needs (isaQuery): without a backup a webbing or walker change does not reload the lines.
    lastIsa = JSON.stringify(isaQuery());
    const key = String(qs);
    if (key !== kept.key) keep(key);  // the rules changed: what is kept no longer applies
    const ctl = viewCtl = new AbortController();
    setStatus('Anchors: loading the lines…');
    try {
        let pending = 0, outside = false;
        for (const cell of areaCells()) {  // ponytail: one cell at a time; parallel if slow
            for (const [k, v] of Object.entries(cell)) qs.set(k, v);
            const resp = await fetch('/anchors/view?' + qs, {signal: ctl.signal});
            if (!resp.ok) {
                const body = await resp.json().catch(() => ({}));
                throw new Error(body.detail || `HTTP ${resp.status}`);
            }
            const r = await resp.json();
            if (ctl !== viewCtl) return;
            pending += r.dsm_pending;
            outside ||= r.outside;
            keep(key, r.lines.features, r.anchors.features, r.hulls.features);
        }
        if (ctl !== viewCtl) return;
        if (pending) dsmTimer = setTimeout(() => {
            heatVersion++;
            kept.key = null;  // the DSM replaces the DTM results: start again
            map.getSource('anchor-heat')?.setTiles([heatUrl()]);
            loadView();
        }, DSM_POLL_MS);
        const m = kept.lines.size, n = kept.points.size;
        const none = !m && !pending && !outside && !running();  // final: say what to change
        setStatus((none ? n ? `${n} anchor${n !== 1 ? 's' : ''}, but no line fits the length and tilt.` : 'No anchors in this area.'
            : `${n} anchor${n !== 1 ? 's' : ''}, ${m} line${m !== 1 ? 's' : ''} found${running() ? ' so far' : ''}.`)
            + (pending ? ` DTM on ${pending} tile${pending !== 1 ? 's' : ''} until the DSM is downloaded.` : '')
            + (outside ? ' Outside the searched areas: only cached anchors show (Search to prepare this area).' : ''),
            none && currentStep() !== 'rules' ? {label: 'Edit rules', run: () => setStep('rules')} : null);
    } catch (err) {
        if (err.name !== 'AbortError') setStatus('Error: ' + err.message);
    } finally {
        if (viewCtl === ctl) viewCtl = null;
    }
}

// A rule changed: new heat tiles (only if their URL changed: 'change' also comes
// after the typed value was applied), and the view again.
let lastHeat = '';
function rulesChanged() {
    clearTimeout(rulesTimer);
    const url = heatUrl();
    if (url !== lastHeat) {
        lastHeat = url;
        map.getSource('anchor-heat')?.setTiles([url]);
    }
    refreshView();
    applyCoverage();
    updateEstimate();
}
// The corridor and the reach start a new march of every tile; the fall rules (Max drop, Sag %,
// Unwalkable ends, the length range) are arithmetic on the cached march: new heat tiles and the view.
['anchorReachM', 'anchorReachDz', 'clearanceM', 'maxSlope', 'maxDropM', 'sagPct', 'failM'].forEach(id =>
    document.getElementById(id).addEventListener('change', rulesChanged));
// The line tilt also applies while typing, after a short pause and only with a valid value.
let rulesTimer = null;
const slopeEl = document.getElementById('maxSlope');
slopeEl.addEventListener('input', () => {
    clearTimeout(rulesTimer);
    if (slopeEl.value !== '' && slopeEl.checkValidity()) rulesTimer = setTimeout(rulesChanged, 400);
});
lengthRange.on('set', rulesChanged);
// The Rig fields reload only when the fall test's rig changes (a backup's loaded sag reads them).
let lastIsa = '';
['walkerKg', 'lineW', 'lineEl', 'linePreset', 'backupW'].forEach(id =>
    ['input', 'change'].forEach(t => document.getElementById(id).addEventListener(t, () => {
        if (lastIsa && JSON.stringify(isaQuery()) !== lastIsa) rulesChanged();
    })));
// The Anchors checkbox hides only the dots; the heatmap and the lines have their own.
function applyDots() {
    if (map.getLayer('anchors')) map.setLayoutProperty('anchors', 'visibility', document.getElementById('anchorsOn').checked ? 'visible' : 'none');
}
document.getElementById('anchorsOn').addEventListener('change', () => {
    applyDots();
    applyShowHeat();
    refreshView();
});

// ---- Server time and the search job (backend/prefetch.py) ----
// The panel's Where row (index.html #whereSet): the area's size and the server's
// time to search it (/anchors/data: OSM region, LiDAR sheets to fetch, tiles to
// prepare; details in #whereMore), also on the Search button. The "Server data" tiles (/anchors/coverage: per 500 m tile ready
// / data on the server / to fetch / coarse DEM) show only with the switch in #whereMore. A Highline Search shows the
// ready tiles at once; the job (/anchors/prefetch) then fetches and prepares the
// rest, nearest the centre first, and the map follows as tiles get ready. During
// the job has its card (progress, Stop, downloads) and the logo's walker walks the line.
const $ = (id) => document.getElementById(id);
const tab = () => $('panel-filters').dataset.tab;
const TITLE = document.title;
const JOB_POLL_MS = 3000, REFRESH_MS = 10000;  // poll the job; redraw heat/view/coverage at most this often
let est = null, estKey = '', estSeq = 0, covVersion = 0, covUrl = '';
let searching = false, notifyAtEnd = false, jobShown = false, lining = false;  // the Search progress (settle)
let job = null, jobTimer = null, jobWasRunning = false, lastDone = -1, lastRefresh = 0;

const covParams = () => {
    const r = ruleParams();
    return new URLSearchParams({clearance_m: r.get('clearance_m'),  // W: the server's default, the surface the DSM
        reach_m: r.get('reach_m'), reach_dz: r.get('reach_dz')});
};
const coverageUrl = () => `${location.origin}/anchors/coverage/{z}/{x}/{y}.png?${covParams()}&v=${covVersion}`;
const running = () => job?.state === 'running';

mapLayersReady.then(() => {
    covUrl = coverageUrl();
    map.addSource('coverage', {type: 'raster', tiles: [covUrl], tileSize: 256, minzoom: 11, maxzoom: 16});
    map.addLayer({id: 'coverage', type: 'raster', source: 'coverage', layout: {visibility: 'none'},
        paint: {'raster-resampling': 'nearest', 'raster-fade-duration': 0}}, 'area-fill');  // under the area's shape
    applyCoverage();
});

function applyCoverage() {
    if (!map.getLayer('coverage')) return;
    const url = coverageUrl();
    if (url !== covUrl) map.getSource('coverage').setTiles([covUrl = url]);
    map.setLayoutProperty('coverage', 'visibility', $('abCov').checked ? 'visible' : 'none');
}
$('abCov').addEventListener('change', applyCoverage);

async function postArea(path, ring) {
    const resp = await fetch(`${path}?${ruleParams()}`, {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({area: ring})});
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${resp.status}`);
    return body;
}

// Minutes the server still needs for the area: Highline all of it; Park line
// (/spots) only fetches the DTM sheets.
function parts(s) {
    const p = s.parts;
    return tab() === 'high' ? {fetch: p.osm + p.dtm + p.dsm, prep: p.tiles} : {fetch: p.dtm, prep: 0};
}
const fmtMin = (m) => m <= 0 ? 'ready' : m < 1 ? `~${Math.max(5, Math.round(m * 12) * 5)} s`
    : m < 90 ? `~${Math.round(m)} min` : `~${(m / 60).toFixed(1)} h`;
const SHAPE_ICON = {view: 'crop_free', rect: 'rectangle', pin: 'radio_button_checked', free: 'gesture'};

// The estimate for the shown area (again only when the area, the tab or W / corridor / surface change).
async function updateEstimate(force = false) {
    const box = searchState.currentBbox, ring = searchState.currentArea?.ring;
    const key = box ? JSON.stringify([ring, tab(), String(covParams())]) : '';
    if (key === estKey && !force) return renderWhere();
    estKey = key;
    const seq = ++estSeq;
    est = null;
    if (box && tab() === 'park' && (box.north - box.south > 0.1 || box.east - box.west > 0.1)) {
        est = {error: 'Too large for Park line: at most 0.1° per side'};
    } else if (box) {
        renderWhere();
        try { est = await postArea('/anchors/data', ring); } catch (err) { est = {error: err.message}; }
        if (seq !== estSeq) return;
    }
    renderWhere();
}
map.on('spotlines.area', () => updateEstimate());

// The chevron at the Where card's top right: the Advanced part (#whereMore), with or without an area
$('whereToggle').addEventListener('click', () => {
    const more = $('whereMore');
    more.hidden = !more.hidden;
    $('whereToggle').setAttribute('aria-expanded', !more.hidden);
});

function renderWhere() {
    const box = searchState.currentBbox, a = searchState.currentArea;
    $('whereEmpty').hidden = !!box;
    $('whereSet').hidden = !box;
    $('whereEta').hidden = !box;
    const t = est && !est.error ? parts(est) : null;
    const total = t ? t.fetch + t.prep : null;
    if (a) $('whereIcon').textContent = SHAPE_ICON[a.shape];
    const tiles = est && !est.error ? `${est.tiles[1] - est.tiles[0]} of ${est.tiles[1]} tiles ready` : '';
    const left = running() && job.total ? `${job.done} of ${job.total} tiles ready · ${t ? fmtMin(total) + ' left' : '…'}` : '';
    $('abSize').textContent = a ? areaSize(a) : '';  // as on the Search pill
    $('whereNote').textContent = est?.error ? est.error : left
        || (t ? (tab() === 'high' ? `${fmtMin(total)} · ${tiles}` : total ? `${fmtMin(total)} to fetch the LiDAR` : 'LiDAR on the server')
        : box ? 'Asking the server…' : '');
    $('whereSet').classList.toggle('warn', !!est?.error);
    // Search: its time, off for a too-large area. The job card: its title and Stop
    if (box) $('searchBtn').disabled = !!est?.error;
    $('searchTime').hidden = !(t && total > 0);
    if (running()) $('jobTitle').textContent = `Highline search · ${job.km2} km²`;
    $('searchTime').textContent = t ? fmtMin(total) : '';
    $('adStop').hidden = !running();
    if (!running()) stopping = false;
    $('adStop').disabled = stopping;
    $('adStop').title = stopping ? 'Stopping…' : 'Stop search';
    areaHint(t, total);
    // The breakdown
    $('adFetch').style.width = t && total ? `${100 * t.fetch / total}%` : '0';
    $('adPrep').style.width = t && total ? `${100 * t.prep / total}%` : '0';
    const row = (label, val, cls = '') => `<tr class="${cls}"><td>${label}</td><td>${val}</td></tr>`;
    let rows = '';
    if (est?.error) rows = row(esc(est.error), '', 'err');
    else if (est) {
        const p = est.parts, high = tab() === 'high';
        if (high && est.osm_missing.length) rows += row(`OSM region <small>${esc(est.osm_missing.join(', '))}</small>`, fmtMin(p.osm));
        const miss = est.dtm[0] + (high ? est.dsm[0] : 0), all = est.dtm[1] + (high ? est.dsm[1] : 0);
        rows += row(`LiDAR sheets <small>${miss} of ${all} to fetch</small>`, all ? fmtMin(high ? p.dtm + p.dsm : p.dtm) : 'no LiDAR');
        if (high) rows += row(`Anchor tiles <small>${est.tiles[0]} of ${est.tiles[1]} to prepare</small>`, fmtMin(p.tiles));
        if (!all) rows += row('<small>No PAT LiDAR here: coarse DEM, results are less exact</small>', '');
    }
    $('adRows').innerHTML = rows;
    settle();
}

// The status line's hint: what to do next, from the area and what the server has for it.
function areaHint(t, total) {
    const useView = {label: 'Use the map view', run: () => startArea('view')};
    if (!searchState.currentBbox) {
        if (running()) setHint('A search still runs on the server.');
        else setHint('Where? Draw an area, or', 'idle', useView);
    } else if (est?.error) setHint(est.error, 'error');
    else if (!t) setHint('Checking what the server has…', 'loading');
    else if (total <= 0) setHint('All data is ready: Search is fast here.', 'ready');
    else {
        const high = tab() === 'high', sheets = est.dtm[0] + (high ? est.dsm[0] : 0);
        const fetch = [high && est.osm_missing.length && 'the OSM map', sheets && `${sheets} LiDAR sheet${sheets !== 1 ? 's' : ''}`].filter(Boolean).join(' and ');
        const prep = `${est.tiles[0]} tile${est.tiles[0] !== 1 ? 's' : ''} to prepare`;
        setHint(fetch ? `Search first downloads ${fetch}.` : `Data is here, ${prep}.`, 'ready');
    }
}

// The job's time left [minutes] and what it does now: [left, what]. The server's estimate of
// the job at its start (job.parts), with the measured speed where there is one. The OSM region
// first, if it is missing (its download, then the osmium filter), then the tiles.
const FILTER_SHARE = 0.1;  // of a region's time: the osmium filter after its download
const LINES_MIN = 0.1;  // the view's anchors and lines, after the job
let osmFetched = -1, tiles0 = null, stopping = false, shown = 0;  // osmFetched: the region (job.done) whose download was seen
function jobLeft() {
    const p = job.parts, tiles = p.dtm + p.dsm + p.tiles;
    if (job.stage === 'tiles') {
        const {done, total} = job, now = Date.now();
        if (tiles0?.total !== total || done < tiles0.done) tiles0 = {done, total, at: now};
        const n = done - tiles0.done;  // since the page saw this stage: its speed gives the time left
        const left = n >= 3 ? (total - done) * (now - tiles0.at) / 60000 / n : total ? tiles * (1 - done / total) : tiles;
        return [left, `${done} of ${total} tiles`];
    }
    if (!job.total) return [p.osm + tiles, 'Starting…'];
    const d = downloads().find(k => k.id === 'osm/geofabrik');
    if (d) osmFetched = job.done;
    const region = p.osm / job.total, later = region * (job.total - job.done - 1) + tiles;
    const now = d?.eta != null ? d.eta / 60 + region * FILTER_SHARE : osmFetched === job.done && !d ? region * FILTER_SHARE : region;
    return [now + later, d ? d.idle ? `Map data · no data for ${formatEta(d.idle / 1000)}` : 'Map data'
        : osmFetched === job.done ? 'Preparing the map data' : 'Getting map data'];
}
// The bar: the elapsed part of the whole time (elapsed + left). It never goes back.
function barAt(left) {
    const elapsed = (job?.elapsed_s ?? 0) / 60;
    return shown = Math.max(shown, elapsed / (elapsed + left + LINES_MIN || 1));
}
document.addEventListener('downloads', () => { if (running()) settle(); });

// A Highline Search's progress: the server's job first (fetch and prepare the data) on the job
// card, then the view's anchors and lines (the line step) on the Search button, then done.
// searching: 'start' until the job is asked for, 'on' after; false outside a search (a job
// resumed after a reload shows too).
function settle() {
    const lines = !running() && searching === 'on' && !!(viewQueued || viewCtl);
    if (running()) {
        const [left, what] = jobLeft();
        jobProgress(barAt(left), stopping ? 'Stopping after the current files…' : `${what} · ${formatEta(left * 60)} left`);
    } else if (searching === 'start') {
        jobProgress(0, 'Starting…');
    } else if (searching || jobShown) {
        jobProgress(null);
    }
    if (lines) searchProgress(barAt(0), 'Computing lines…');
    else if (lining) searchProgress(null);
    lining = lines;
    if (!running() && !lines && searching !== 'start' && (searching || jobShown)) {
        searching = false;
        shown = 0;
        if (notifyAtEnd) notifyDone();
        notifyAtEnd = false;
    }
    jobShown = running();
}

// Highline Search: the ready tiles show at once (searchAnchors); this job does the rest.
async function startJob(a) {
    try {
        job = await postArea('/anchors/prefetch', a.ring);
    } catch (err) {
        setStatus('Error: ' + err.message);
        searching = 'on';  // the ready tiles still show: the lines end the search
        settle();
        return;
    } finally {
        if (searching === 'start') searching = 'on';
    }
    lastDone = osmFetched = -1;
    stopping = false;
    shown = 0;
    tiles0 = null;
    setStep(est && !est.error && parts(est).fetch + parts(est).prep > 0 ? 'run' : 'results');
    pollJob();
}

async function pollJob() {
    clearTimeout(jobTimer);
    try { job = await (await fetch('/anchors/prefetch')).json(); } catch { job = null; }
    const now = Date.now();
    if (running() && job.done !== lastDone && now - lastRefresh > REFRESH_MS) {
        lastDone = job.done;
        lastRefresh = now;
        redraw();
    }
    if (running()) {
        clearTimeout(jobTimer);  // a new search polls while a poll is in flight: one chain only
        jobTimer = setTimeout(pollJob, JOB_POLL_MS);
    } else if (jobWasRunning) finished();
    jobWasRunning = running();
    applyCoverage();
    renderWhere();
}

// New tiles on the server: heat, view, coverage and the time left again.
function redraw() {
    heatVersion++;
    covVersion++;
    lastHeat = heatUrl();
    map.getSource('anchor-heat')?.setTiles([lastHeat]);
    applyCoverage();
    refreshView();
    updateEstimate(true);
}

function finished() {
    redraw();
    if (currentStep() === 'run') setStep('results');
    const msg = job?.state === 'done' ? 'Search done: every tile of the area is ready.'
        : job?.state === 'cancelled' ? 'Search stopped. What the server fetched stays: the next search here is faster.'
        : job?.state === 'error' ? `Error: ${job.error}` : '';
    if (msg) setStatus(msg);
    if (job?.state !== 'done') return;
    if (searching) notifyAtEnd = true;  // after the lines (settle)
    else notifyDone();
}
function notifyDone() {
    if (document.hidden) document.title = '✓ ' + TITLE;
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) document.title = TITLE; });

$('adStop').addEventListener('click', async () => {
    stopping = true;  // the server ends the files in progress first
    renderWhere();
    await fetch('/anchors/prefetch', {method: 'DELETE'}).catch(() => {});
    pollJob();
});

pollJob();  // a search started before a page reload: show its progress
