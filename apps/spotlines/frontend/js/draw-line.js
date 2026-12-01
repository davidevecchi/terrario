import { drawLineState, searchState } from './state.js';
import { map, setData, lineFeature, pointFeature, haversine } from './map.js';
import { setStatus, setLoading, streamJob } from './status.js';
import { showDetail } from './detail.js';
import { drawLegend } from './colormaps.js';
import { addCustom, allFeatures, allEntries, redraw, removeLine } from './lines.js';
import { showReach, hideReach } from './reach.js';
import { computeBearing } from './corridor.js';
import { lineQuery } from './catenary-ui.js';
import { _cancelSelectArea } from './draw.js';

// Points are [lon, lat] throughout.
function _setDrawPoints(...points) {
    setData('draw-points', points.map(p => pointFeature(p)));
}

export function _clearDrawLine() {
    hideReach();
    _setDrawPoints();
    setData('draft', []);
    drawLineState.label?.remove();
    drawLineState.label = null;
    drawLineState.pointA = null;
}

// Return true if A → B duplicates a line already on screen
// (checks regular search results + existing custom lines, ±5 m tolerance).
function _isDuplicateLine(a, b) {
    const close = (p, q) => haversine(p, q) < 5;
    return allFeatures().some(f => {
        const [c0, c1] = f.geometry.coordinates;
        return (close(a, c0) && close(b, c1)) || (close(a, c1) && close(b, c0));
    });
}

// Recolour every line on the global scale (results + custom) and draw the legend.
function _updateColorScale() {
    const range = redraw();
    if (range) drawLegend(Math.round(range[0]), Math.round(range[1]));
}

export { _updateColorScale };

function _onDrawLinePreview(e) {
    if (!drawLineState.pointA) return;
    const a = drawLineState.pointA;
    const b = [e.lngLat.lng, e.lngLat.lat];
    setData('draft', [lineFeature([a, b], {role: 'preview'})]);
    const d = haversine(a, b);
    const brg = computeBearing(a[0], a[1], b[0], b[1]);
    const len = d >= 1000 ? (d / 1000).toFixed(2) + ' km' : d.toFixed(1) + ' m';
    if (!drawLineState.label) {
        const el = document.createElement('div');
        el.className = 'sl-label';
        drawLineState.label = new maplibregl.Marker({element: el}).setLngLat(a).addTo(map);
    }
    drawLineState.label.getElement().textContent = `${len} · ${brg.toFixed(0)}°`;
    drawLineState.label.setLngLat([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
}

// replaceRef: the line this one replaces (an anchor was dragged).
// pair: the finder line opened (anchors.openPair), kept hidden: one at a time.
function _showCustomPairResult(feature, replaceRef, pair) {
    if (replaceRef != null) removeLine(replaceRef);
    if (pair) for (const [ref, e] of allEntries()) if (e.pair) removeLine(ref);
    const p = feature.properties;
    const coords = feature.geometry.coordinates;  // ends snapped to the anchors clicked on
    const blocked = p.los_blocked;

    setData('draft', []);
    const distStr = p.distance_m >= 1000
        ? (p.distance_m / 1000).toFixed(2) + ' km'
        : Math.round(p.distance_m) + ' m';

    // Dedup: skip if this line already exists on screen (within 5 m tolerance).
    if (!pair && _isDuplicateLine(...coords)) {
        setStatus(`Custom line: ${distStr} — already on map`);
        _setDrawPoints();
        return;
    }

    // Custom lines always use long dashes to stay visually distinct from solid
    // search results (see lines.js / map.js's "custom" dash).
    const ref = addCustom(feature, pair);

    // Recompute global scale (widens range to include this line, recolours all
    // lines, draws legend) BEFORE showDetail so the selection sees the final colour.
    _updateColorScale();

    showDetail(p, coords, ref);
    _setDrawPoints();

    const stateLabel = blocked ? 'blocked' : p.rig_ok === false ? 'not rigable' : 'clear';
    setStatus(`Custom line: ${distStr} — ${stateLabel}`);
}

export async function runCustomPairAnalysis(a, b, replaceRef = null, pair = null) {
    const clearanceM = (parseFloat(document.getElementById('clearanceM').value) || 2.0) / 2;
    const qs = new URLSearchParams({
        lat_a: a[1], lon_a: a[0], lat_b: b[1], lon_b: b[0],
        clearance_m: clearanceM,
        ...lineQuery(),
    });

    setLoading(true);
    setStatus('Analysing custom line…');

    try {
        await streamJob('/spot/pair?' + qs, (feature) => _showCustomPairResult(feature, replaceRef, pair));
    } catch (err) {
        setStatus('Error: ' + err.message);
        _clearDrawLine();
    } finally {
        setLoading(false);
    }
}

function _onDrawLineClick(e) {
    const pt = [e.lngLat.lng, e.lngLat.lat];
    if (!drawLineState.pointA) {
        // First click — place marker A
        drawLineState.pointA = pt;
        _setDrawPoints(pt);
        showReach(pt);
        setStatus('Click second anchor point…');
        map.on('mousemove', _onDrawLinePreview);
    } else {
        // Second click — finalize
        const a = drawLineState.pointA;

        map.off('click', _onDrawLineClick);
        map.off('mousemove', _onDrawLinePreview);
        drawLineState.active = false;
        document.body.classList.remove('draw-mode');
        document.getElementById('draw-line-btn').classList.remove('active');

        // Replace the live preview with a static pending line that stays until results arrive
        hideReach();
        drawLineState.label?.remove();
        drawLineState.label = null;
        setData('draft', [lineFeature([a, pt], {role: 'pending'})]);
        _setDrawPoints(a, pt);

        runCustomPairAnalysis(a, pt);
    }
}

export function _cancelDrawLine() {
    drawLineState.active = false;
    document.getElementById('draw-line-btn').classList.remove('active');
    document.body.classList.remove('draw-mode');
    map.off('click', _onDrawLineClick);
    map.off('mousemove', _onDrawLinePreview);
    _clearDrawLine();
}

export function toggleDrawLine() {
    const btn = document.getElementById('draw-line-btn');
    if (drawLineState.active) {
        _cancelDrawLine();
        setStatus('Draw cancelled');
        return;
    }
    // Cancel select-area mode if active
    if (searchState.areaMode) _cancelSelectArea();
    drawLineState.active = true;
    btn.classList.add('active');
    document.body.classList.add('draw-mode');
    _clearDrawLine();
    setStatus('Click first anchor point…');
    map.on('click', _onDrawLineClick);
}
