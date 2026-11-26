// ---- Highline anchors (docs/anchor-finding.md, v1) ----
//
// "Show" follows the map: the heatmap as map tiles from zoom 12 (/anchors/heat;
// the server prepares missing 500 m tiles from zoom 15, below it shows only
// what is cached), each cell from red (far) through yellow to green (passes
// every rule). From zoom 16, the view's anchors and lines (/anchors/view): each
// anchor as a circle coloured by
// score (red 0.3 → green 0.8) and outlined by kind, from zoom 16. On top, the
// lines between facing anchors (backend find_pairs). Hover: the details.
import { searchState, drawLineState } from './state.js';
import { isTerrainActive } from '../engine/js/map.js';
import { pickPair3d } from './lines-3d.js';
import { map, mapLayersReady, setData, showTip, hideTip } from './map.js';
import { setStatus } from './status.js';
import { runCustomPairAnalysis } from './draw-line.js';
import { lengthRange } from './length.js';
import { _escXml as esc } from './corridor.js';

const props = [];  // index -> the anchor's full properties (MapLibre flattens nested ones)
const pairProps = [];  // the same for the lines
const pairCoords = [];  // index -> [A, B] [lon, lat] of each line
const VIEW_MINZOOM = 15;   // anchors from here (the heatmap from HEAT_MINZOOM, computed from 14)
const LINES_MINZOOM = 16;  // lines from here: the same request, with lines=true
const HEAT_MINZOOM = 12;

// Score colours, as the points' and the 2D lines' paint: red 0.3, yellow 0.55, green 0.8.
const SCORE_STOPS = [[0.3, [220, 38, 38]], [0.55, [250, 204, 21]], [0.8, [22, 163, 74]]];
function scoreColor(v) {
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
const KIND_LABEL = {
    tree: 'Tree', forest: 'Forest (estimated)', cliff: 'Cliff (OSM)',
    rock_surface: 'Rock (bolts)', rock_wall: 'Rock wall (bolts, rope access)', climbing_top: 'Climbing route top', guard_rail: 'Guard rail',
};

mapLayersReady.then(() => {
    const empty = {type: 'FeatureCollection', features: []};
    map.addSource('anchor-pairs', {type: 'geojson', data: empty});
    map.addSource('anchors', {type: 'geojson', data: empty});
    map.addSource('anchor-heat', {type: 'raster', tiles: [heatUrl()], tileSize: 256,
        minzoom: HEAT_MINZOOM, maxzoom: 17});
    const before = 'lines-outline-solid';  // lines stay on top
    // The heatmap is the overview; points from zoom 15, lines from 16.
    map.addLayer({id: 'anchor-heat', type: 'raster', source: 'anchor-heat', layout: {visibility: 'none'},
        paint: {'raster-opacity': 0.8, 'raster-resampling': 'nearest', 'raster-fade-duration': 0}}, before);
    map.addLayer({id: 'anchors', type: 'circle', source: 'anchors', minzoom: VIEW_MINZOOM, paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 2, 16, 3, 19, 7],
        'circle-color': ['interpolate', ['linear'], ['get', 'score'], 0.3, '#dc2626', 0.55, '#facc15', 0.8, '#16a34a'],
        'circle-stroke-color': ['get', 'kind_color'], 'circle-stroke-width': 1.5,
    }}, before);
    // Lines between anchors (find_pairs), above the points: they are the result.
    // White casing, colour by the mean anchor score.
    map.addLayer({id: 'anchor-pairs-casing', type: 'line', source: 'anchor-pairs', layout: {'line-cap': 'round'},
        paint: {'line-color': '#ffffff', 'line-width': ['interpolate', ['linear'], ['zoom'], 13, 2.5, 17, 5]}}, before);
    map.addLayer({id: 'anchor-pairs', type: 'line', source: 'anchor-pairs', layout: {'line-cap': 'round'}, paint: {
        'line-width': ['interpolate', ['linear'], ['zoom'], 13, 1.2, 17, 3],
        'line-color': ['get', 'color'],
    }}, before);
    map.on('mousemove', 'anchors', (e) => showTip(e.lngLat, tooltip(props[e.features[0].properties.i])));
    map.on('mouseleave', 'anchors', hideTip);
    map.on('mousemove', 'anchor-pairs', (e) => showTip(e.lngLat, pairTip(pairProps[e.features[0].properties.i])));  // after the points: wins
    // In 3D the draped lines are hidden: hover the lines as drawn in the air.
    let tip3d = false;
    map.on('mousemove', (e) => {
        const i = pickPair3d(e.point);
        if (i != null) showTip(e.lngLat, pairTip(pairProps[i]));
        else if (tip3d) hideTip();
        tip3d = i != null;
    });
    // Click a line: analyse it as a custom line (/spot/pair) and open it in the detail panel.
    const open = (i) => {
        if (i == null || searchState.areaMode || drawLineState.active) return;
        const [a, b] = pairCoords[i];
        runCustomPairAnalysis(a, b);
    };
    map.on('click', 'anchor-pairs', (e) => open(e.features[0].properties.i));
    map.on('click', (e) => open(pickPair3d(e.point)));
    map.on('mouseenter', 'anchor-pairs', () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', 'anchor-pairs', () => { map.getCanvas().style.cursor = ''; });
    map.on('terraintoggle', applyLines);
    map.on('moveend', () => refreshView());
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
        + `<br>drop ${p.max_drop_m} m · rig ${p.h_a} m · sector ${p.sector_deg[0]}°–${p.sector_deg[1]}° (${p.sector_width_deg}°)`
        + `<br><span style="font-size:11px">${terms}</span>${warn}${info}`
        + (p.dem_lowres ? '<br><i>Coarse DEM: a hint only</i>' : '')
        + (p.osm_refs.length ? `<br><span style="font-size:11px">${p.osm_refs.map(esc).join(', ')}</span>` : '');
}

function pairTip(p) {
    const warn = p.warnings.length ? `<br><span style="color:#b91c1c">⚠ ${p.warnings.map(esc).join(', ')}</span>` : '';
    const clear = p.min_clearance_m == null ? 'no inner part (L ≤ 2W)' : `min clearance ${p.min_clearance_m} m`;
    return `<b>Line ${p.length_m} m</b> · ${p.angle_deg}° · score ${p.score}`
        + `<br>${clear}<br>${KIND_LABEL[p.type_a] ?? esc(p.type_a)} ↔ ${KIND_LABEL[p.type_b] ?? esc(p.type_b)}${warn}`
        + '<br><i style="font-size:11px">Click: open in details</i>';
}

function drawPairs(features) {
    pairProps.length = 0;
    pairCoords.length = 0;
    setData('anchor-pairs', features.map(f => {
        const i = pairProps.push(f.properties) - 1;
        pairCoords.push(f.geometry.coordinates);
        return {type: 'Feature', geometry: f.geometry,
            properties: {i, score: f.properties.score, n_warn: f.properties.warnings.length,
                color: scoreColor(f.properties.score), ha: f.properties.h_a, hb: f.properties.h_b,
                za: f.properties.z_a, zb: f.properties.z_b}};
    }));
}

function draw(features) {
    props.length = 0;
    setData('anchors', features.map(f => {
        const p = f.properties, i = props.push(p) - 1;
        return {type: 'Feature', geometry: f.geometry, properties: {
            i, score: p.score, n_warn: p.warnings.length, kind_color: KIND_COLOR[p.anchor_type] ?? '#475569'}};
    }));
}

// The rules as query parameters: D, the sling max and the reach limits change only arithmetic on
// the server's cached tiles; W and the corridor need a new march per tile.
function ruleParams() {
    const num = (id) => parseFloat(document.getElementById(id).value);
    return new URLSearchParams({d: num('anchorD'), h_max: num('anchorH'), w: num('anchorW'),
        clearance_m: (num('clearanceM') || 0) / 2, reach_m: num('anchorReachM'), reach_dz: num('anchorReachDz'),
        surface: document.getElementById('anchorSurface').value});
}
// heatVersion: a new URL makes MapLibre fetch the tiles again (a DSM tile came in).
let heatVersion = 0;
const heatUrl = () => `${location.origin}/anchors/heat/{z}/{x}/{y}.png?${ruleParams()}&v=${heatVersion}`;
const isOn = () => document.getElementById('anchorsOn').checked;

function applyShowHeat() {
    if (map.getLayer('anchor-heat')) {
        map.setLayoutProperty('anchor-heat', 'visibility', isOn() && document.getElementById('anchorHeat').checked ? 'visible' : 'none');
    }
}
document.getElementById('anchorHeat').addEventListener('change', applyShowHeat);
// Draped lines only in 2D (lines-3d.js draws them in the air with terrain on).
function applyLines() {
    const v = document.getElementById('anchorLines').checked && !isTerrainActive() ? 'visible' : 'none';
    for (const id of ['anchor-pairs', 'anchor-pairs-casing']) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', v);
    map.fire('spotlines.setdata', {sourceId: 'anchor-pairs'});  // the 3D layer rebuilds
}
document.getElementById('anchorLines').addEventListener('change', applyLines);

function applyHideWarned() {
    const hide = document.getElementById('anchorHideWarned').checked;
    for (const id of ['anchors', 'anchor-pairs', 'anchor-pairs-casing']) {
        if (map.getLayer(id)) map.setFilter(id, hide ? ['==', ['get', 'n_warn'], 0] : null);
    }
}
document.getElementById('anchorHideWarned').addEventListener('change', () => {
    applyHideWarned();
    map.fire('spotlines.setdata', {sourceId: 'anchor-pairs'});
});

function updateHint() {
    const hint = document.getElementById('anchors-hint');
    if (!hint) return;
    const v = (id) => document.getElementById(id).value;
    hint.textContent = `sling ≤${v('anchorH')} m · ↓${v('anchorD')} m in ${v('anchorW')} m · path ≤${v('anchorReachM')} m, ±${v('anchorReachDz')} m`;
}
['anchorH', 'anchorD', 'anchorW', 'anchorReachM', 'anchorReachDz'].forEach(id => document.getElementById(id).addEventListener('input', updateHint));
updateHint();

// Anchors of the view from zoom VIEW_MINZOOM, lines too from LINES_MINZOOM (one
// request; below LINES_MINZOOM it skips the line step); the previous request is
// dropped when the map moves on or a rule changes.
let viewCtl = null, viewTimer = null, dsmTimer = null;
const DSM_POLL_MS = 15000;  // while the server downloads DSM sheets (the view shows the DTM meanwhile)

function refreshView() {
    clearTimeout(viewTimer);
    viewTimer = setTimeout(loadView, 250);
}

// The view's bounds, at most MAX_VIEW_DEG around the map centre: a pitched 3D view
// reaches the horizon, past the server's limits (the heat tiles still cover it).
const MAX_VIEW_DEG = 0.04;
function viewBox() {
    const b = map.getBounds(), c = map.getCenter(), h = MAX_VIEW_DEG / 2;
    return {south: Math.max(b.getSouth(), c.lat - h), north: Math.min(b.getNorth(), c.lat + h),
            west: Math.max(b.getWest(), c.lng - h), east: Math.min(b.getEast(), c.lng + h)};
}

// Ask the server to prepare the tiles around the view in the background (from
// zoom 14; it ignores tiles it already has). Fire and forget.
const WARM_MINZOOM = 14;
function warmAround() {
    if (!isOn() || map.getZoom() < WARM_MINZOOM) return;
    const qs = ruleParams();
    for (const [k, v] of Object.entries(viewBox())) qs.set(k, v);
    fetch('/anchors/warm?' + qs).catch(() => {});
}

async function loadView() {
    clearTimeout(dsmTimer);
    warmAround();
    viewCtl?.abort();
    viewCtl = null;
    if (!isOn() || map.getZoom() < VIEW_MINZOOM) {
        draw([]);
        drawPairs([]);
        if (isOn()) setStatus(`Anchors: heatmap only — zoom in to ${VIEW_MINZOOM} for points, ${LINES_MINZOOM} for lines`);
        return;
    }
    const ctl = viewCtl = new AbortController();
    const num = (id) => parseFloat(document.getElementById(id).value);
    const [min_m, max_m] = lengthRange.get();  // the line length range (header logo)
    const qs = ruleParams();
    for (const [k, v] of Object.entries({...viewBox(),
        min_m, max_m, max_slope: num('maxSlope'),
        lines: map.getZoom() >= LINES_MINZOOM})) qs.set(k, v);
    setStatus('Anchors: loading the view…');
    try {
        const resp = await fetch('/anchors/view?' + qs, {signal: ctl.signal});
        if (!resp.ok) {
            const body = await resp.json().catch(() => ({}));
            throw new Error(body.detail || `HTTP ${resp.status}`);
        }
        const {anchors, lines, dsm_pending, outside} = await resp.json();
        if (ctl !== viewCtl) return;
        if (dsm_pending) dsmTimer = setTimeout(() => {
            heatVersion++;
            map.getSource('anchor-heat')?.setTiles([heatUrl()]);
            loadView();
        }, DSM_POLL_MS);
        draw(anchors.features);
        drawPairs(lines.features);
        const n = anchors.features.length, m = lines.features.length;
        setStatus(`${n} anchor${n !== 1 ? 's' : ''} found, `
            + (map.getZoom() >= LINES_MINZOOM ? `${m} line${m !== 1 ? 's' : ''} in view.` : `zoom to ${LINES_MINZOOM} for lines.`)
            + (dsm_pending ? ` DTM on ${dsm_pending} tile${dsm_pending !== 1 ? 's' : ''} until the DSM is downloaded.` : '')
            + (outside ? ' Outside the chosen areas: only cached anchors show (Download data… to add this area).' : ''));
    } catch (err) {
        if (err.name !== 'AbortError') setStatus('Error: ' + err.message);
    }
}

// A rule changed: new heat tiles (only if their URL changed: 'change' also comes
// after the typed value was applied), and the view again.
let lastHeat = '';
function rulesChanged() {
    clearTimeout(rulesTimer);
    updateHint();
    const url = heatUrl();
    if (url !== lastHeat) {
        lastHeat = url;
        map.getSource('anchor-heat')?.setTiles([url]);
    }
    refreshView();
}
['anchorH', 'anchorD', 'anchorW', 'anchorReachM', 'anchorReachDz', 'anchorSurface', 'clearanceM', 'maxSlope'].forEach(id =>
    document.getElementById(id).addEventListener('change', rulesChanged));
// The rules applied by arithmetic on the cached march (D, sling max, reach, line
// angle) also apply while typing, after a short pause and only with valid values.
// W, the corridor and the surface start a new march of every tile: 'change' only.
let rulesTimer = null;
['anchorH', 'anchorD', 'anchorReachM', 'anchorReachDz', 'maxSlope'].forEach(id => {
    const el = document.getElementById(id);
    el.addEventListener('input', () => {
        clearTimeout(rulesTimer);
        if (el.value !== '' && el.checkValidity()) rulesTimer = setTimeout(rulesChanged, 400);
    });
});
lengthRange.on('set', refreshView);
document.getElementById('anchorsOn').addEventListener('change', () => {
    applyShowHeat();
    if (!isOn()) setStatus('Anchors off');
    refreshView();
});

// ---- Data download (backend/prefetch.py, backend/areas.py) ----
// The anchor finder works in full only inside the chosen areas (dashed outlines);
// outside, the server uses cached tiles only and downloads nothing. The dialog
// chooses an area (the view, a pin + radius, or a freehand outline), shows what
// it misses and downloads it in the background. It is not modal: the map stays
// live for the pin and the drawing. It opens by itself once per page load when
// the shown view (zoom >= WARM_MINZOOM) is not all inside the chosen areas.
const dlg = document.getElementById('dataDialog');
const NOASK_KEY = 'spotlines.anchorData.noAsk';
const AREA_COLOR = '#0e7490';
const FC = (features) => ({type: 'FeatureCollection', features});
const POLY = (ring) => ({type: 'Feature', properties: {}, geometry: {type: 'Polygon', coordinates: [ring]}});
let autoAsked = false, jobTimer = null, jobRunning = false, tableTimer = null, tableSeq = 0;
let mode = 'view', pin = null, drawn = null, marker = null;
let drawingOn = false, sketch = null, lastPx = null;

mapLayersReady.then(() => {
    map.addSource('dl-done', {type: 'geojson', data: FC([])});
    map.addSource('dl-area', {type: 'geojson', data: FC([])});
    map.addLayer({id: 'dl-done-line', type: 'line', source: 'dl-done',
        paint: {'line-color': AREA_COLOR, 'line-width': 1.5, 'line-dasharray': [3, 2], 'line-opacity': 0.8}});
    map.addLayer({id: 'dl-area-fill', type: 'fill', source: 'dl-area', paint: {'fill-color': AREA_COLOR, 'fill-opacity': 0.22}});
    map.addLayer({id: 'dl-area-line', type: 'line', source: 'dl-area', paint: {'line-color': AREA_COLOR, 'line-width': 2}});
    loadAreas();
});

// The chosen areas, drawn while Show is on or the dialog is open.
async function loadAreas() {
    let fc = FC([]);
    if (isOn() || dlg.open) {
        try { fc = await (await fetch('/anchors/areas')).json(); } catch { /* keep empty */ }
    }
    map.getSource('dl-done')?.setData(fc);
}

function noAsk() {
    try { return localStorage.getItem(NOASK_KEY) === '1'; } catch { return false; }
}
document.getElementById('ddNoAsk').addEventListener('change', (e) => {
    try { e.target.checked ? localStorage.setItem(NOASK_KEY, '1') : localStorage.removeItem(NOASK_KEY); } catch { /* private mode */ }
});

// ---- The area: view, pin + radius, or freehand ----
const boxRing = (b) => [[b.west, b.south], [b.east, b.south], [b.east, b.north], [b.west, b.north], [b.west, b.south]];
const radius = () => Number(document.getElementById('ddRadius').value);
function circleRing([lng, lat], r, n = 64) {
    const k = Math.cos(lat * Math.PI / 180);
    return Array.from({length: n + 1}, (_, i) => {
        const a = 2 * Math.PI * (i % n) / n;
        return [lng + r * Math.cos(a) / (111320 * k), lat + r * Math.sin(a) / 111320];
    });
}
function areaRing() {
    if (mode === 'view') return boxRing(viewBox());
    if (mode === 'pin') return pin && circleRing(pin, radius());
    return drawn;
}

function showArea() {
    const ring = areaRing();
    map.getSource('dl-area')?.setData(FC(ring ? [POLY(ring)] : []));
    clearTimeout(tableTimer);
    tableTimer = setTimeout(refreshTable, 300);
}

function setMode(m) {
    stopDrawing();
    mode = m;
    dlg.querySelectorAll('[data-mode]').forEach(b => b.classList.toggle('active', b.dataset.mode === m));
    document.getElementById('ddPinRow').hidden = m !== 'pin';
    document.getElementById('ddDrawRow').hidden = m !== 'draw';
    marker?.remove();
    marker = null;
    if (m === 'pin') {
        pin ??= map.getCenter().toArray();
        marker = new maplibregl.Marker({draggable: true, color: AREA_COLOR}).setLngLat(pin).addTo(map);
        marker.on('drag', () => { pin = marker.getLngLat().toArray(); showArea(); });
    }
    if (m === 'draw' && !drawn) startDrawing();
    document.getElementById('ddRedraw').hidden = m !== 'draw' || drawingOn;
    showArea();
}
dlg.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));

document.getElementById('ddRadius').addEventListener('input', () => {
    const r = radius();
    document.getElementById('ddRadiusVal').textContent = r < 1000 ? `${r} m` : `${(r / 1000).toFixed(r % 1000 ? 2 : 0).replace(/0$/, '')} km`;
    showArea();
});
// On release: zoom out to the whole circle if the view does not hold it.
document.getElementById('ddRadius').addEventListener('change', () => {
    const ring = areaRing();
    if (!ring) return;
    const lngs = ring.map(p => p[0]), lats = ring.map(p => p[1]);
    const box = [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
    const v = map.getBounds();
    if (!(v.contains(box[0]) && v.contains(box[1]))) map.fitBounds(box, {padding: 60});
});
map.on('click', (e) => {
    if (!dlg.open || mode !== 'pin' || !marker) return;
    pin = e.lngLat.toArray();
    marker.setLngLat(pin);
    showArea();
});
map.on('moveend', () => { if (dlg.open && mode === 'view') showArea(); });

// Freehand: press and drag; the map does not pan meanwhile.
function startDrawing() {
    drawingOn = true;
    map.dragPan.disable();
    map.getCanvas().style.cursor = 'crosshair';
    document.getElementById('ddDrawHint').textContent = 'Press and drag on the map to outline the area.';
    document.getElementById('ddRedraw').hidden = true;
}
function stopDrawing() {
    if (!drawingOn) return;
    drawingOn = false;
    sketch = null;
    map.dragPan.enable();
    map.getCanvas().style.cursor = '';
}
function sketchDown(e) {
    if (!drawingOn) return;
    e.preventDefault();
    sketch = [e.lngLat.toArray()];
    lastPx = e.point;
}
function sketchMove(e) {
    if (!sketch || Math.hypot(e.point.x - lastPx.x, e.point.y - lastPx.y) < 4) return;
    lastPx = e.point;
    sketch.push(e.lngLat.toArray());
    map.getSource('dl-area')?.setData(FC([{type: 'Feature', properties: {},
        geometry: {type: 'LineString', coordinates: sketch}}]));
}
function sketchUp() {
    if (!sketch) return;
    const pts = sketch;
    sketch = null;
    if (pts.length < 3) return;  // a click: keep drawing
    const step = Math.ceil(pts.length / 500);  // the server takes at most 2000 points
    drawn = pts.filter((_, i) => i % step === 0);
    drawn.push(drawn[0]);
    stopDrawing();
    document.getElementById('ddDrawHint').textContent = 'Area drawn.';
    document.getElementById('ddRedraw').hidden = false;
    showArea();
}
map.on('mousedown', sketchDown);
map.on('mousemove', sketchMove);
map.on('mouseup', sketchUp);
map.on('touchstart', sketchDown);
map.on('touchmove', sketchMove);
map.on('touchend', sketchUp);
document.getElementById('ddRedraw').addEventListener('click', () => { drawn = null; startDrawing(); showArea(); });
document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !dlg.open) return;
    if (drawingOn) { stopDrawing(); setMode(drawn ? 'draw' : 'view'); } else closeDataDialog();
});

// ---- Status, download, progress ----
async function postArea(path, ring, extra = {}) {
    const qs = ruleParams();
    for (const [k, v] of Object.entries(extra)) qs.set(k, v);
    const resp = await fetch(`${path}?${qs}`, {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({area: ring})});
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${resp.status}`);
    return body;
}

async function refreshTable() {
    const tb = document.getElementById('ddTable'), start = document.getElementById('ddStart');
    const ring = areaRing();
    if (!ring) {
        tb.innerHTML = '<tr><td>Draw the area on the map.</td><td></td></tr>';
        start.disabled = true;
        return;
    }
    tb.innerHTML = '<tr><td>Checking…</td><td></td></tr>';
    const seq = ++tableSeq;
    try {
        const s = await postArea('/anchors/data', ring);
        if (seq !== tableSeq) return;  // the area changed meanwhile
        const row = (label, val, cls = '') => `<tr class="${cls}"><td>${esc(label)}</td><td>${esc(val)}</td></tr>`;
        const frac = ([miss, all]) => miss ? `${miss} of ${all} missing` : `all ${all} present`;
        tb.innerHTML =
            row('Area', `${s.km2} km²` + (s.in_areas ? ' (already chosen)' : ''))
            + row('OSM (' + s.osm_regions.join(', ') + ')', s.osm_missing.length ? 'not downloaded (~600 MB)' : 'local')
            + row('LiDAR DTM sheets', frac(s.dtm))
            + (s.dsm[1] ? row('LiDAR DSM sheets', frac(s.dsm)) : '')
            + row('Anchor tiles', frac(s.tiles))
            + row('To download', s.download_mb ? `~${s.download_mb} MB, ~${Math.ceil(s.minutes)} min` : `nothing; ~${Math.ceil(s.minutes)} min to prepare`, 'dd-total');
        start.disabled = jobRunning;
    } catch (err) {
        if (seq !== tableSeq) return;
        tb.innerHTML = `<tr><td>${esc(err.message)}</td><td></td></tr>`;
        start.disabled = true;
    }
}

function showJob(j) {
    const running = j.state === 'running';
    document.getElementById('ddProgress').hidden = j.state === 'idle';
    document.getElementById('ddCancel').hidden = !running;
    if (running) document.getElementById('ddStart').disabled = true;
    document.getElementById('ddBar').value = j.total ? j.done / j.total : 0;
    const slow = /sheets/.test(j.stage || '') ? ' (the PAT server needs 1–5 min per sheet, 8 at a time)' : '';
    const text = running ? `Downloading: ${j.stage}, ${j.done} of ${j.total}${slow}`
        : j.state === 'done' ? 'Download complete.'
        : j.state === 'cancelled' ? 'Download stopped.'
        : j.state === 'error' ? `Download failed: ${j.error}` : '';
    document.getElementById('ddStage').textContent = text;
    if (running && !dlg.open) setStatus('Anchors: ' + text);
}

async function pollJob() {
    clearTimeout(jobTimer);
    let j;
    try { j = await (await fetch('/anchors/prefetch')).json(); } catch { j = {state: 'idle'}; }
    showJob(j);
    if (j.state === 'running') {
        jobRunning = true;
        jobTimer = setTimeout(pollJob, 2000);
    } else if (jobRunning) {  // a job of this page ended: new data, draw it again
        jobRunning = false;
        heatVersion++;
        lastHeat = heatUrl();
        map.getSource('anchor-heat')?.setTiles([lastHeat]);
        refreshView();
        if (dlg.open) refreshTable();
        if (!dlg.open && j.state === 'done') setStatus('Anchors: download complete.');
    }
}

export function openDataDialog() {
    document.getElementById('ddNoAsk').checked = noAsk();
    if (!dlg.open) dlg.show();
    setMode(mode);
    loadAreas();
    pollJob();
}

function closeDataDialog() {
    stopDrawing();
    marker?.remove();
    marker = null;
    map.getSource('dl-area')?.setData(FC([]));
    dlg.close();
    loadAreas();
}

document.getElementById('anchorDataBtn').addEventListener('click', openDataDialog);
document.getElementById('ddClose').addEventListener('click', closeDataDialog);
document.getElementById('ddStart').addEventListener('click', async () => {
    const ring = areaRing();
    if (!ring) return;
    try {
        await postArea('/anchors/prefetch', ring, {tiles: document.getElementById('ddTiles').checked});
    } catch (err) {
        document.getElementById('ddProgress').hidden = false;
        document.getElementById('ddStage').textContent = 'Error: ' + err.message;
        return;
    }
    loadAreas();
    heatVersion++;  // the area is chosen now: its tiles are prepared on request
    lastHeat = heatUrl();
    map.getSource('anchor-heat')?.setTiles([lastHeat]);
    pollJob();
});
document.getElementById('ddCancel').addEventListener('click', async () => {
    await fetch('/anchors/prefetch', {method: 'DELETE'});
    pollJob();
});
document.getElementById('ddForget').addEventListener('click', async () => {
    if (!confirm('Forget all chosen areas? The downloaded data stays on disk; outside the areas only cached anchors show.')) return;
    await fetch('/anchors/areas', {method: 'DELETE'});
    loadAreas();
    refreshTable();
});

// Ask once per page load, the first time the shown view is not all inside the chosen areas.
async function maybeAskForData() {
    if (autoAsked || noAsk() || !isOn() || map.getZoom() < WARM_MINZOOM || dlg.open) return;
    autoAsked = true;
    try {
        const s = await postArea('/anchors/data', boxRing(viewBox()));
        if (!s.in_areas) openDataDialog();
        else autoAsked = false;  // this view is covered: check the next one
    } catch { autoAsked = false; }
}
map.on('moveend', maybeAskForData);
document.getElementById('anchorsOn').addEventListener('change', () => { loadAreas(); maybeAskForData(); });
pollJob();  // a download started before a page reload: show its progress
