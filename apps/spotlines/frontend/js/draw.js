import { searchState, drawLineState, selectionState } from './state.js';
import { map, setData, ringPolygon, updateBlank, haversine } from './map.js';
import { setStatus } from './status.js';
import { _cancelDrawLine, toggleDrawLine } from './draw-line.js';
import { backFromLine } from './detail.js';

// ── The search area: the map toolbar's shapes (index.html #mapTools) ────────────
// View: the map view, at once. Box: press, drag, release. Pin: press at the centre,
// drag out the radius. Free: press and draw the outline (thinned to RING_MAX points,
// so it fits in the heat tiles' URLs). Esc cancels. The area is {shape, ring (closed
// [lon, lat] ring), radius_m (pin)}; searchState.currentBbox is its bounding box
// (Park line's /spots searches that box; search.js keeps the lines inside the ring).
// Each tab (Park line / Highline) keeps its own area; Search acts on the shown tab's.
const panel = document.getElementById('panel-filters');
const seg = document.getElementById('mapTools');
seg.addEventListener('click', () => seg.classList.add('touched'), {once: true});  // CSS: the pulse stops at the first click
const tabArea = {};
const RING_MAX = 64, FREE_STEP_PX = 4;
const HINT = {rect: 'Box: drag on the map', pin: 'Pin: press at the centre, drag out the radius',
    free: 'Free: press and draw the outline'};
let shape = null, start = null, sketch = [], lastPx = null;

export const bboxOf = (ring) => ({
    west: Math.min(...ring.map(p => p[0])), east: Math.max(...ring.map(p => p[0])),
    south: Math.min(...ring.map(p => p[1])), north: Math.max(...ring.map(p => p[1])),
});
// Box: a rectangle with round corners (RADIUS_PX on screen at the zoom it is drawn at, at most
// half the shorter side), in a local metric frame (x = lon x cos(lat)) so the corners stay round.
const RADIUS_PX = 12, VIEW_PAD_PX = 12, CORNER_STEPS = 6, FAR_RATIO = 3;
function boxRing(a, b) {
    const k = Math.cos((a.lat + b.lat) / 2 * Math.PI / 180);
    const x0 = Math.min(a.lng, b.lng) * k, x1 = Math.max(a.lng, b.lng) * k, y0 = Math.min(a.lat, b.lat), y1 = Math.max(a.lat, b.lat);
    const px = 360 * k / (512 * 2 ** map.getZoom());  // one screen px in the frame (Web Mercator, 512 px tiles)
    const r = Math.min(RADIUS_PX * px, (x1 - x0) / 2, (y1 - y0) / 2), ring = [];
    for (const [cx, cy, a0] of [[x1 - r, y0 + r, -90], [x1 - r, y1 - r, 0], [x0 + r, y1 - r, 90], [x0 + r, y0 + r, 180]])
        for (let i = 0; i <= CORNER_STEPS; i++) {
            const t = (a0 + 90 * i / CORNER_STEPS) * Math.PI / 180;
            ring.push([(cx + r * Math.cos(t)) / k, cy + r * Math.sin(t)]);
        }
    return [...ring, ring[0]];
}
// View: the ground under the screen, right of the left panel, inset VIEW_PAD_PX, with RADIUS_PX corners, made in screen px
// and unprojected: rotated or pitched (3D), it is the area seen, not the bounding box. Pitched,
// the top edge comes down until the far side is at most FAR_RATIO times as far from the centre as
// the near side (towards the horizon the ground has no end).
function viewRing() {
    const c = map.getCanvas(), w = c.clientWidth, h = c.clientHeight, p = VIEW_PAD_PX, r = RADIUS_PX;
    const left = Math.max(p, document.getElementById('left-col').getBoundingClientRect().right + p);  // not under the left panel
    const mid = map.getCenter().toArray();
    const dist = (y) => { const q = map.unproject([w / 2, y]).toArray(); return q.every(Number.isFinite) ? haversine(mid, q) : Infinity; };
    let top = p;
    if (map.getPitch() > 0) {
        const far = FAR_RATIO * dist(h - p);
        if (!(dist(p) <= far)) {               // bisect: the highest y whose ground is within far
            let lo = p, hi = h / 2;
            for (let i = 0; i < 20; i++) { const m = (lo + hi) / 2; if (dist(m) > far) lo = m; else hi = m; }
            top = hi;
        }
    }
    const ring = [];
    for (const [cx, cy, a0] of [[left + r, top + r, 180], [w - p - r, top + r, 270], [w - p - r, h - p - r, 0], [left + r, h - p - r, 90]])
        for (let i = 0; i <= CORNER_STEPS; i++) {
            const t = (a0 + 90 * i / CORNER_STEPS) * Math.PI / 180;
            ring.push(map.unproject([cx + r * Math.cos(t), cy + r * Math.sin(t)]).toArray());
        }
    return [...ring, ring[0]];
}
function circleRing([lon, lat], r) {
    const n = 48, dx = r / (111320 * Math.cos(lat * Math.PI / 180)), dy = r / 110540;
    return Array.from({length: n + 1}, (_, i) => [lon + dx * Math.cos(2 * Math.PI * i / n), lat + dy * Math.sin(2 * Math.PI * i / n)]);
}
function thin(pts) {
    const k = Math.ceil(pts.length / RING_MAX), out = pts.filter((_, i) => i % k === 0);
    return [...out, out[0]];
}

// The area on the map: its outline, and for a pin its centre (the circle's box centre).
function areaData(ring, shape) {
    if (shape !== 'pin') return [ringPolygon(ring)];
    const {west, east, south, north} = bboxOf(ring);
    return [ringPolygon(ring), {type: 'Feature', properties: {}, geometry: {type: 'Point', coordinates: [(west + east) / 2, (south + north) / 2]}}];
}

function showArea(area) {
    searchState.currentArea = area;
    searchState.currentBbox = area ? bboxOf(area.ring) : null;
    setData('area', area ? areaData(area.ring, area.shape) : []);
    updateBlank();
    document.getElementById('searchBtn').disabled = !area;
    seg.classList.toggle('empty', !area);  // CSS: the shapes pulse while there is no area
    syncSeg();
    syncPill();
    map.fire('spotlines.area');  // anchors.js: the size and the server's time
}
export function setArea(area) {
    tabArea[panel.dataset.tab] = area;
    showArea(area);
    setStatus('Area selected — click Search');
}
panel.addEventListener('tabchange', (e) => {
    if (searchState.areaMode) _cancelSelectArea();
    showArea(tabArea[e.detail] ?? null);
    setStatus(tabArea[e.detail] ? 'Area selected — click Search' : 'Draw an area with the map tools');
});

// The shape buttons: the area's shape checked, the one being drawn outlined.
function syncSeg() {
    seg.querySelectorAll('button[data-shape]').forEach(b => {
        b.setAttribute('aria-checked', b.dataset.shape === searchState.currentArea?.shape);
        b.classList.toggle('drawing', searchState.areaMode && b.dataset.shape === shape);
    });
}

export function startArea(s) {
    if (searchState.areaMode && shape === s) {  // the same shape again: stop drawing, the area comes back
        _cancelSelectArea();
        setStatus(searchState.currentArea ? 'Area selected — click Search' : 'Draw an area with the map tools');
        return;
    }
    if (searchState.areaMode) _cancelSelectArea();
    else if (drawLineState.active) _cancelDrawLine();
    if (s === 'view' || s === 'clear') {
        if (s === 'clear' || searchState.currentArea?.shape === 'view') {  // Clear, or View again: no area
            tabArea[panel.dataset.tab] = null;
            showArea(null);
            setStatus('Draw an area with the map tools');
            return;
        }
        setArea({shape: 'view', ring: viewRing()});
        return;
    }
    shape = s;
    searchState.areaMode = true;
    setData('area', []);  // the current area hides while a new shape is drawn (back on cancel)
    document.body.classList.add('draw-mode');
    setStatus(`${HINT[s]} (Esc cancels)`);
    syncSeg();
    syncPill();
}
seg.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-shape]');
    if (b?.dataset.shape === 'clear' && cancelTool()) return;  // the X while drawing: as Esc
    if (b) startArea(b.dataset.shape);
});

// The ring for the pointer at e while drawing.
function drawn(e) {
    if (shape === 'rect') return boxRing(start, e.lngLat);
    if (shape === 'pin') return circleRing([start.lng, start.lat], haversine([start.lng, start.lat], [e.lngLat.lng, e.lngLat.lat]));
    return [...sketch, sketch[0]];
}

function _onDown(e) {
    if (!searchState.areaMode) return;
    e.preventDefault();  // keeps MapLibre from panning on this drag
    start = e.lngLat;
    sketch = [[start.lng, start.lat]];
    lastPx = e.point;
    map.on('mousemove', _onMove);
    map.once('mouseup', _onUp);
}

function _onMove(e) {
    if (shape === 'free' && Math.hypot(e.point.x - lastPx.x, e.point.y - lastPx.y) >= FREE_STEP_PX) {
        sketch.push([e.lngLat.lng, e.lngLat.lat]);
        lastPx = e.point;
    }
    setData('area', areaData(drawn(e), shape));
}

function _onUp(e) {
    map.off('mousemove', _onMove);
    const ring = shape === 'free' ? (sketch.length >= 3 ? thin(sketch) : null) : drawn(e);
    const b = ring && bboxOf(ring);
    if (!b || b.north - b.south < 1e-5 || b.east - b.west < 1e-5) {  // a click, not a shape: keep the old area
        showArea(searchState.currentArea);
        return;
    }
    const area = {shape, ring};
    if (shape === 'pin') area.radius_m = haversine([start.lng, start.lat], [e.lngLat.lng, e.lngLat.lat]);
    _cancelSelectArea();
    setArea(area);
}

map.on('mousedown', _onDown);

export function _cancelSelectArea() {
    searchState.areaMode = false;
    const a = searchState.currentArea;
    setData('area', a ? areaData(a.ring, a.shape) : []);  // back if hidden (startArea) or half drawn
    document.body.classList.remove('draw-mode');
    syncSeg();
    syncPill();
}

// Keys: V B P F the shapes, L a line by hand, Enter Search, Esc cancels the tool in use.
// Not while typing in a field, nor with a modifier (the browser's own shortcuts).
const KEY_SHAPE = {v: 'view', b: 'rect', p: 'pin', f: 'free'};
// Cancel the tool in use (Esc, or the X that replaces Clear meanwhile); false if none.
function cancelTool() {
    if (searchState.areaMode) {
        _cancelSelectArea();
        showArea(searchState.currentArea);  // drop a half-drawn shape
    } else if (drawLineState.active) {
        _cancelDrawLine();
        setStatus('Draw cancelled');
    } else return false;
    return true;
}
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        // A tool first; else the open line closes, as Back (not from a field: Esc there is the field's)
        if (!cancelTool() && selectionState.selectedRef != null && !e.target.closest?.('input, select, textarea, [contenteditable]')) backFromLine();
        return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.target.closest?.('input, select, textarea, [contenteditable]')) return;
    const k = e.key.toLowerCase();
    if (KEY_SHAPE[k]) startArea(KEY_SHAPE[k]);
    else if (k === 'l') toggleDrawLine();
    else if (e.key === 'Enter' && !e.target.closest?.('button, a, summary')) document.getElementById('searchBtn').click();  // those take Enter themselves
    else return;
    e.preventDefault();
});

// The Search pill: on the map, under the area, in every step (not while a shape is drawn or a
// search runs). It mirrors the footer's Search button (label, server time, disabled).
// Placed on each map move from the area's ring on screen (so rotation and pitch count): under
// its lowest point; inside, above it, when under is off screen (View: the area fills the screen);
// then kept on the map, clear of the left panel.
const searchBtn = document.getElementById('searchBtn');
const pillEl = document.createElement('button');
pillEl.type = 'button';
pillEl.className = 'search-pill';
pillEl.hidden = true;
pillEl.addEventListener('click', () => searchBtn.click());
map.getContainer().append(pillEl);
const GAP = 10, EDGE = 16;
function placePill() {
    if (pillEl.hidden) return;
    const pts = searchState.currentArea.ring.map(p => map.project(p));
    const xs = pts.map(p => p.x), bottom = Math.max(...pts.map(p => p.y));
    const W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, w = pillEl.offsetWidth, h = pillEl.offsetHeight;
    const left = document.getElementById('left-col').getBoundingClientRect().right + EDGE;
    let y = bottom + GAP;
    if (y + h > H - EDGE) y = bottom - GAP - h;  // no room under it: inside
    y = Math.min(Math.max(y, EDGE), H - EDGE - h);
    const x = Math.min(Math.max((Math.min(...xs) + Math.max(...xs)) / 2 - w / 2, left), W - EDGE - w);
    pillEl.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
}
// The area's size: "1.2 × 0.8 km · 0.96 km²" (box: its bbox; free: bbox and the ring's area), "r 800 m · 2 km²" (pin)
const fmtM = (d) => d < 1000 ? `${Math.round(d)} m` : `${(d / 1000).toFixed(d < 10000 ? 1 : 0)} km`;
export function areaSize({shape, ring, radius_m}) {
    const km2 = (m2) => `${+(m2 / 1e6).toPrecision(2)} km²`;
    if (shape === 'pin') return `r ${fmtM(radius_m)} · ${km2(Math.PI * radius_m ** 2)}`;
    const {west, east, south, north} = bboxOf(ring);
    const w = haversine([west, south], [east, south]), h = haversine([west, south], [west, north]);
    // Shoelace on the bbox scaled to metres (flat over a few km)
    const kx = w / (east - west || 1), ky = h / (north - south || 1);
    const m2 = Math.abs(ring.reduce((s, [x, y], i) => { const [x2, y2] = ring[(i + 1) % ring.length]; return s + (x * y2 - x2 * y); }, 0)) / 2 * kx * ky;
    return `${fmtM(w)} × ${fmtM(h)} · ${km2(m2)}`;
}
function syncPill() {
    const show = !!searchState.currentArea && !searchState.areaMode && !searchBtn.classList.contains('busy');
    pillEl.hidden = !show;
    if (!show) return;
    pillEl.disabled = searchBtn.disabled;  // too large an area, or a Highline job running: the size says why
    pillEl.innerHTML = searchBtn.innerHTML.replace(/ id="[^"]*"/g, "")  // no second #searchTime
        + `<span class="pill-size">${areaSize(searchState.currentArea)}</span>`;
    pillEl.title = searchBtn.title;
    placePill();
}
map.on('move', placePill);
map.on('resize', placePill);
new MutationObserver(syncPill).observe(searchBtn, {attributes: true, childList: true, subtree: true, characterData: true});
