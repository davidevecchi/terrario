import { searchState, drawLineState } from './state.js';
import { map, setData, bboxPolygon, updateBlank } from './map.js';
import { setStatus } from './status.js';
import { _cancelDrawLine } from './draw-line.js';

// ── Draw rectangle: press, drag, release ─────────────────────────────────────
let dragStart = null;

const boxOf = (a, b) => ({
    south: Math.min(a.lat, b.lat), north: Math.max(a.lat, b.lat),
    west: Math.min(a.lng, b.lng), east: Math.max(a.lng, b.lng),
});

function _onDown(e) {
    if (!searchState.areaMode) return;
    e.preventDefault();  // keeps MapLibre from panning on this drag
    dragStart = e.lngLat;
    map.on('mousemove', _onMove);
    map.once('mouseup', _onUp);
}

function _onMove(e) {
    setData('area', [bboxPolygon(boxOf(dragStart, e.lngLat))]);
}

function _onUp(e) {
    map.off('mousemove', _onMove);
    const bbox = boxOf(dragStart, e.lngLat);
    dragStart = null;
    if (bbox.north - bbox.south < 1e-6 || bbox.east - bbox.west < 1e-6) return;  // a click, not a box
    setData('area', [bboxPolygon(bbox)]);
    searchState.currentBbox = bbox;
    updateBlank();
    _cancelSelectArea();
    document.getElementById('searchBtn').disabled = false;
    setStatus('Area selected — click Search');
}

map.on('mousedown', _onDown);

export function _cancelSelectArea() {
    searchState.areaMode = false;
    document.body.classList.remove('draw-mode');
    document.getElementById('selectAreaBtn').classList.remove('active');
}

export function toggleSelectArea() {
    if (searchState.areaMode) {
        _cancelSelectArea();
        return;
    }
    if (drawLineState.active) _cancelDrawLine();
    searchState.areaMode = true;
    document.body.classList.add('draw-mode');
    document.getElementById('selectAreaBtn').classList.add('active');
}
