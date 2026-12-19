// ---- Result + custom lines: one registry, drawn through the "lines" source ----
//
// MapLibre hands back only a feature's flat properties on hover/click (nested
// ones arrive JSON-encoded), so every drawn feature carries just a `ref` into
// this registry, which keeps the original GeoJSON feature.
import { selectionState, drawLineState, searchState, detailState } from './state.js';
import { map, setData, showTip, hideTip, mapLayersReady } from './map.js';
import { cmapColor } from './colormaps.js';
import { showDetail, buildTooltip } from './detail.js';
import { isTerrainActive } from '../engine/js/map.js';
import { pickLine3d } from './lines-3d.js';

const entries = new Map(); // ref -> {feature, custom, pair}; pair: the open finder line (anchors.openPair), drawn as its ribbon
let nextRef = 0;

export const entry = (ref) => entries.get(ref);
export const allFeatures = () => [...entries.values()].map(e => e.feature);
export const allEntries = () => [...entries];  // [ref, {feature, custom}]

// Replace the search results (custom lines stay).
export function setResults(features) {
    for (const [ref, e] of entries) if (!e.custom) entries.delete(ref);
    for (const f of features) entries.set(nextRef++, {feature: f, custom: false});
    redraw();
}

export function addCustom(feature, pair = null) {
    const ref = nextRef++;
    entries.set(ref, {feature, custom: true, pair});
    redraw();
    return ref;
}

export function removeLine(ref) {
    entries.delete(ref);
    redraw();
}

export function lineColor(e) {
    const {lastRealMin: lo, lastRealMax: hi} = selectionState;
    const p = e.feature.properties;
    if (e.custom && p.los_blocked) return '#ef4444';
    return cmapColor(hi > lo ? (p.distance_m - lo) / (hi - lo) : 0.5);
}

// Colour scale spans every line on screen (results + custom). Returns [min, max] or null.
export function redraw() {
    const shown = [...entries].filter(([, e]) => !e.pair);
    const dists = shown.map(([, e]) => e.feature.properties.distance_m);
    if (dists.length) {
        selectionState.lastRealMin = Math.min(...dists);
        selectionState.lastRealMax = Math.max(...dists);
    }
    setData('lines', shown.map(([ref, e]) => ({
        ...e.feature,
        properties: {ref, color: lineColor(e), dash: e.custom ? 'custom' : e.feature.properties.over_water ? 'water' : 'none'},
    })));
    return dists.length ? [selectionState.lastRealMin, selectionState.lastRealMax] : null;
}

const busy = () => drawLineState.active || searchState.areaMode;

function hover(ref, lngLat) {
    map.getCanvas().style.cursor = 'pointer';
    // Over the selected line the detail panel's own hover cursor takes over.
    if (ref === selectionState.selectedRef && detailState.svgCursorState) return;
    showTip(lngLat, buildTooltip(entries.get(ref).feature.properties));
}

function leave() {
    map.getCanvas().style.cursor = '';
    hideTip();
}

function select(ref) {
    const f = entries.get(ref).feature;
    hideTip();
    showDetail(f.properties, f.geometry.coordinates, ref);
}

// Flat map: the draped "lines-hit" layer. 3D terrain: lines-3d.js's picking,
// since a span in the air is drawn far from the ground under it.
let hovered3d = false;

mapLayersReady.then(() => {
    map.on('mousemove', 'lines-hit', (e) => {
        if (!busy() && !isTerrainActive()) hover(e.features[0].properties.ref, e.lngLat);
    });
    map.on('mouseleave', 'lines-hit', () => {
        if (!isTerrainActive()) leave();
    });
    map.on('click', 'lines-hit', (e) => {
        if (!busy() && !isTerrainActive()) select(e.features[0].properties.ref);
    });
    map.on('mousemove', (e) => {
        if (busy() || !isTerrainActive()) return;
        const ref = pickLine3d(e.point);
        if (ref != null) hover(ref, e.lngLat);
        else if (hovered3d) leave();
        hovered3d = ref != null;
    });
    map.on('click', (e) => {
        if (busy() || !isTerrainActive()) return;
        const ref = pickLine3d(e.point);
        if (ref != null) select(ref);
    });
});
