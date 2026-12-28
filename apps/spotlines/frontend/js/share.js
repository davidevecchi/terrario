// ---- Share: the map position, the shown tab, its area and its rules in the URL hash ----
//
// #m=zoom/lat/lng/bearing/pitch&t=high&len=100,400&a=rect~lon,lat;lon,lat;...&r=812&maxSlope=8&...
// Written on every change (replaceState: no history entries); a page opened with a hash
// gets them back (an older link without m: the map fits the area; a reload: no area). Only the fields that differ from the
// page's defaults are written. The URL bar is the share link.
import { map, mapLayersReady } from './map.js';
import { searchState } from './state.js';
import { lengthRange } from './length.js';
import { setTab, currentTab, setElRows } from './controls.js';
import { elPts } from './catenary-ui.js';
import { setArea, bboxOf } from './draw.js';

const panel = document.getElementById('panel-filters');
// Order matters on read: the line type before its custom values.
const FIELDS = ['maxSlope', 'water', 'anchorReachM', 'anchorReachDz', 'clearanceM', 'failM',
    'linePreset', 'lineW', 'lineMbs', 'backupW', 'sagPct', 'tensionMA', 'forceUnit', 'walkerKg', 'maxDropM'];
const $ = (id) => document.getElementById(id);
const defaultOf = (el) => el.tagName === 'SELECT'
    ? ([...el.options].find(o => o.defaultSelected) ?? el.options[0]).value
    : el.defaultValue;
const DEFAULTS = Object.fromEntries(FIELDS.map(id => [id, defaultOf($(id))]));
// Each tab has its own defaults (controls.js TAB_DEFAULTS), not the page's: written always, else a value
// equal to the page default would come back as the tab's. The webbing's own fields only for Custom.
const PER_TAB = ['clearanceM', 'backupW', 'sagPct'];
const CUSTOM = ['lineW', 'lineMbs'];

function write() {
    const {lng, lat} = map.getCenter();
    const kv = [['m', [map.getZoom().toFixed(2), lat.toFixed(5), lng.toFixed(5), Math.round(map.getBearing()), Math.round(map.getPitch())].join('/')],
        ['t', currentTab()], ['len', lengthRange.get().join()]];
    const a = searchState.currentArea;
    if (a) {
        kv.push(['a', `${a.shape}~` + a.ring.map(p => p.map(v => v.toFixed(5)).join()).join(';')]);
        if (a.radius_m) kv.push(['r', Math.round(a.radius_m)]);
    }
    const custom = $('linePreset').value === 'custom';
    for (const id of FIELDS) {
        if (CUSTOM.includes(id) && !custom) continue;
        if (PER_TAB.includes(id) || $(id).value !== DEFAULTS[id]) kv.push([id, encodeURIComponent($(id).value)]);
    }
    if (custom) kv.push(['el', encodeURIComponent(elPts().map(p => p.join(':')).join(';'))]);  // the whole elongation table
    history.replaceState(null, '', '#' + kv.map(([k, v]) => `${k}=${v}`).join('&'));
}
let timer = 0;
const later = () => { clearTimeout(timer); timer = setTimeout(write, 300); };

function read() {
    const h = Object.fromEntries(location.hash.slice(1).split('&').filter(Boolean).map(s => {
        const i = s.indexOf('=');
        return [s.slice(0, i), decodeURIComponent(s.slice(i + 1))];
    }));
    const m = h.m?.split('/').map(Number);
    const placed = m?.length === 5 && m.every(Number.isFinite) && Math.abs(m[1]) <= 90;
    if (placed) map.jumpTo({zoom: m[0], center: [m[2], m[1]], bearing: m[3], pitch: m[4]});
    if (h.t === 'high' || h.t === 'park') setTab(h.t);
    for (const id of FIELDS) {
        if (h[id] == null) continue;
        const el = $(id);
        if (el.tagName === 'SELECT' && ![...el.options].some(o => o.value === h[id])) continue;  // an old link's choice (e.g. tubular25)
        el.value = h[id];
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(new Event('change', {bubbles: true}));
    }
    const pts = h.el?.split(';').map(s => s.split(':').map(Number)).filter(p => p.length === 2 && p.every(v => v > 0));
    if (pts?.length > 1 && $('linePreset').value === 'custom') {  // Custom's elongation table
        setElRows(pts);
        $('lineEl').dispatchEvent(new Event('input', {bubbles: true}));
    }
    const len = h.len?.split(',').map(Number);
    if (len?.length === 2 && len.every(Number.isFinite)) lengthRange.set(len);
    // The area only from an opened link: a reload (the hash is kept) starts with no area.
    if (performance.getEntriesByType('navigation')[0]?.type !== 'navigate') return later();
    const [shape, ringStr] = h.a?.split('~') ?? [];
    const ring = ringStr?.split(';').map(p => p.split(',').map(Number));
    if (['view', 'rect', 'pin', 'free'].includes(shape) && ring?.length >= 4 && ring.every(p => p.length === 2 && p.every(Number.isFinite))) {
        mapLayersReady.then(() => {
            const area = {shape, ring};
            if (+h.r > 0) area.radius_m = +h.r;
            setArea(area);
            if (placed) return;
            const {west, south, east, north} = bboxOf(ring);
            const left = $('left-col').getBoundingClientRect().right;
            map.fitBounds([[west, south], [east, north]], {padding: {left: left + 60, top: 60, right: 60, bottom: 80}, duration: 0});
        });
    }
}

read();
panel.addEventListener('input', later);
panel.addEventListener('change', later);
panel.addEventListener('tabchange', later);
lengthRange.on('update', later);
map.on('spotlines.area', later);
map.on('moveend', later);
