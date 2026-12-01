// ---- Map: the shared engine's MapLibre map + spotlines' own sources/layers ----
//
// Basemaps, overlays (slope, elevation, contours, hillshade, places...), the
// layer switcher, 3D terrain and the zoom/compass/geolocate controls all come
// from the engine (engine/js/map.js). Everything below the floor
// (setMapLayerFloor) is engine territory; spotlines' layers sit above it.
import { initMap, isTerrainActive, setMapLayerFloor, whenMapReady } from '../engine/js/map.js';
import { registerOverlay } from '../engine/js/catalog.js';
import { icoHtml } from '../engine/js/icons.js';
import { searchState } from './state.js';
import { _escXml as esc } from './corridor.js';

registerOverlay('Land use', {
    icon: 'forest',
    description: {it: 'Classi di uso del suolo da OSM, trasparente [osmlanduse.org]', en: 'OSM land use classes, transparent [osmlanduse.org / HeiGIT]'},
    factory: (id) => ({
        sources: {
            [id]: {
                type: 'raster',
                tiles: ['https://maps.heigit.org/osmlanduse/wms?service=WMS&request=GetMap&version=1.1.1'
                    + '&layers=osmlanduse:osm_lulc_combined_osm4eo,osmlanduse:osm_lulc&styles=&format=image/png'
                    + '&transparent=true&srs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}'],
                tileSize: 256,
                attribution: 'Land use &copy; <a href="https://osmlanduse.org" target="_blank">osmlanduse.org</a> / HeiGIT',
            },
        },
        layers: [{id, type: 'raster', source: id, paint: {'raster-opacity': 0.65}}],
    }),
});

registerOverlay('Surface height', {
    icon: 'height',
    description: {it: 'Altezza degli oggetti sul terreno (DSM - DTM), 0-30 m, dove i dati LiDAR sono sul server', en: 'Height of objects above the ground (DSM - DTM), 0-30 m, where the LiDAR sheets are on the server'},
    legend: {unit: ' m', stops: [[0, 'rgb(68,1,84)'], [3, 'rgb(59,82,139)'], [8, 'rgb(33,145,140)'], [15, 'rgb(94,201,98)'], [30, 'rgb(253,231,37)']]},
    factory: (id) => ({
        sources: {[id]: {type: 'raster', tiles: [`${location.origin}/ndsm/{z}/{x}/{y}.png`], tileSize: 256, minzoom: 14, maxzoom: 17}},
        layers: [{id, type: 'raster', source: id}],
    }),
});

// OSM overlays the backend serves for the viewport (/infra, /climbing),
// refetched on move. With 3D terrain on, lines-3d.js draws the aerial hazard
// lines in the air instead.
const VIEW_MINZOOM = 13;
const viewOverlays = [];  // {id, path, url, layers}

async function fetchFeatures(url) {
    const r = await fetch(url);
    if (!r.ok) throw Object.assign(new Error(`${url} ${r.status}`), {status: r.status});
    return (await r.json()).features;
}

// Viewport snapped out to the backend's 0.025° OSM tiles, so small pans reuse its cache.
function viewUrl(path) {
    if (map.getZoom() < VIEW_MINZOOM) return null;
    const b = map.getBounds(), g = 0.025;
    const [s, w] = [b.getSouth(), b.getWest()].map(v => (Math.floor(v / g) * g).toFixed(3));
    const [n, e] = [b.getNorth(), b.getEast()].map(v => (Math.ceil(v / g) * g).toFixed(3));
    if (n - s > 0.25 || e - w > 0.25) return null;
    return `${path}?south=${s}&west=${w}&north=${n}&east=${e}`;
}

// `name`'s source id is the engine's slug of `ov-${name}`; `layers(id)` are its
// MapLibre layers, each with a hover tooltip of the feature's name and label.
function registerViewOverlay(name, {path, icon, description, layers}) {
    const ovId = `ov-${name}`.toLowerCase().replace(/[^a-z0-9]+/g, '-');  // as the engine's slug()
    const ov = {id: ovId, path, url: null, layers: layers(ovId)};
    viewOverlays.push(ov);
    registerOverlay(name, {
        icon, description,
        factory: async (id) => {
            const url = viewUrl(path);
            const features = url ? await fetchFeatures(url) : [];
            if (id === ov.id) {
                ov.url = url;
                sourceFeatures[id] = features;  // the source is added after this returns; lines-3d reads it on idle
            }
            return {
                sources: {[id]: {type: 'geojson', data: {type: 'FeatureCollection', features},
                    attribution: '&copy; OpenStreetMap contributors'}},
                layers: layers(id),
            };
        },
    });
}

// Aerial hazards: wires, lifts, tall structures, heliports and paragliding sites.
export const INFRA_ID = 'ov-aerial-hazards';
export const INFRA_LINE_LAYER = `${INFRA_ID}-line`;
export const INFRA_POINT_LAYER = `${INFRA_ID}-point`;
export const INFRA_POINT_FILTER = ['==', ['geometry-type'], 'Point'];  // lines-3d.js drops pylons where it draws Ts
const INFRA_COLOR = '#000080';  // navy, as the 3D lines in lines-3d.js
registerViewOverlay('Aerial hazards', {
    path: '/infra', icon: 'cell_tower',
    description: {it: `Linee elettriche e telefoniche, funivie, tralicci, eliporti, decolli parapendio (zoom ${VIEW_MINZOOM}+) [OSM]`,
        en: `Power and telecom lines, aerial lifts, masts, helipads, paragliding sites (zoom ${VIEW_MINZOOM}+) [OSM]`},
    layers: (id) => [
        {id: `${id}-line`, type: 'line', source: id, filter: ['==', ['geometry-type'], 'LineString'],
            layout: {visibility: isTerrainActive() ? 'none' : 'visible'},
            paint: {'line-color': INFRA_COLOR, 'line-width': 2.5, 'line-dasharray': [3, 1.5]}},
        {id: `${id}-point`, type: 'circle', source: id, filter: INFRA_POINT_FILTER,
            paint: {'circle-color': INFRA_COLOR, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1,
                'circle-radius': ['match', ['get', 'kind'], 'support', 2.5, 'air', 7, 4.5]}},
    ],
});

// Climbing & rock: bare rock areas, cliffs (bottom on the right of the way),
// and climbing sites (crags, boulders, routes) on top.
// All orange with a thin white border; shape tells the kinds apart.
const CLIMB_COLOR = '#f57c00';
const isKind = (k) => ['==', ['get', 'kind'], k];
const isGeom = (...types) => ['in', ['geometry-type'], ['literal', types]];
const isArea = isGeom('Polygon', 'MultiPolygon');
const isLine = isGeom('LineString', 'MultiLineString');
registerViewOverlay('Climbing & rock', {
    path: '/climbing', icon: 'landscape',
    description: {it: `Falesie e siti di arrampicata, pareti rocciose, roccia nuda (zoom ${VIEW_MINZOOM}+) [OSM]`,
        en: `Crags and climbing sites, cliffs, bare rock (zoom ${VIEW_MINZOOM}+) [OSM]`},
    layers: (id) => [
        {id: `${id}-rock`, type: 'fill', source: id, filter: isArea,
            paint: {'fill-color': CLIMB_COLOR, 'fill-opacity': 0.35}},
        {id: `${id}-area-edge`, type: 'line', source: id, filter: isArea,
            paint: {'line-color': '#ffffff', 'line-width': 1}},
        {id: `${id}-casing`, type: 'line', source: id, filter: isLine,
            paint: {'line-color': '#ffffff', 'line-width': 4.5}},
        {id: `${id}-cliff`, type: 'line', source: id, filter: ['all', ['!', isKind('climbing')], isLine],
            paint: {'line-color': CLIMB_COLOR, 'line-width': 2.5}},
        {id: `${id}-climb-area`, type: 'line', source: id, filter: ['all', isKind('climbing'), isLine],
            paint: {'line-color': CLIMB_COLOR, 'line-width': 2.5, 'line-dasharray': [2, 1]}},
        {id: `${id}-point`, type: 'circle', source: id, filter: isGeom('Point'),
            paint: {'circle-color': CLIMB_COLOR, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1,
                'circle-radius': ['match', ['get', 'kind'], 'climbing', 5.5, 3.5]}},
    ],
});

// "Blank area": hides the basemap inside the search rectangle (white fill
// just above the basemaps, below overlays). Lives in the switcher's Display row.
const toggles = document.getElementById('map-toggles');
const blankBtn = document.createElement('button');
blankBtn.type = 'button';
blankBtn.className = 'topbar-toggle';
blankBtn.title = 'Hide the basemap inside the search area';
blankBtn.innerHTML = `${icoHtml('border_all')}<span class="topbar-toggle-label">Blank area</span>`;
let blankOn = false;
blankBtn.addEventListener('click', () => {
    blankOn = !blankOn;
    blankBtn.classList.toggle('active', blankOn);
    updateBlank();
});
toggles.appendChild(blankBtn);

// to z19: the server enlarges the 0.5 m DSM with a cubic B-spline (round
// crowns, ~0.2 m median change) instead of MapLibre's straight-line overzoom
const SURFACE_MODES = {
    dsm: {label: 'DSM', tiles: `${location.origin}/dem/{z}/{x}/{y}.webp?surface=dsm`, maxzoom: 19},
    dtm: {label: 'DTM', tiles: null},
};
export const map = initMap('map', {
    lang: 'en',
    center: [11.1167, 46.0667],
    zoom: 14,
    pitch: 50,
    terrain: true,
    defaultBasemap: 'Esri Satellite',
    defaultOverlays: ['Places', 'Aerial hazards'],
    toggles,
    storagePrefix: 'spotlines.',
    // PAT LiDAR tiles the backend bakes from the files it has cached (each
    // search prefetches its area); 404 elsewhere, so Mapterhorn takes over.
    demServer: {
        name: 'Trentino LiDAR (server)', resolution: '0.5 m', color: '#e53935',
        tiles: `${location.origin}/dem/{z}/{x}/{y}.webp`, minzoom: 14, maxzoom: 18,
        bounds: [10.4, 45.6, 12.0, 46.6],
        attribution: 'DTM &copy; Provincia autonoma di Trento (CC BY 4.0)',
    },
    // The 3D button cycles off -> DSM -> DTM -> off.
    // Only the 3D mesh changes: slope, contours, shadows and the reach hue keep the DTM.
    terrainModes: [SURFACE_MODES.dsm, SURFACE_MODES.dtm],
});

map.on('moveend', () => viewOverlays.forEach(async (ov) => {
    const url = viewUrl(ov.path);
    if (!url || url === ov.url || !map.getSource(ov.id)) return;  // zoomed out: keep what's drawn
    ov.url = url;
    const features = await fetchFeatures(url);
    if (url === ov.url && map.getSource(ov.id)) setData(ov.id, features);  // not superseded or turned off
}));
for (const layer of viewOverlays.flatMap(ov => ov.layers.map(l => l.id))) {
    map.on('mousemove', layer, (e) => {
        const {label, name} = e.features[0].properties;
        showTip(e.lngLat, name ? `<b>${esc(name)}</b><br>${esc(label)}` : esc(label));
    });
    map.on('mouseleave', layer, hideTip);
}

// ---- GeoJSON helpers ----

export const lineFeature = (coords, properties = {}) =>
    ({type: 'Feature', properties, geometry: {type: 'LineString', coordinates: coords}});
export const pointFeature = (lngLat, properties = {}) =>
    ({type: 'Feature', properties, geometry: {type: 'Point', coordinates: lngLat}});

// Last features set per source, for lines-3d.js (which redraws them undraped).
export const sourceFeatures = {};

export function setData(sourceId, features) {
    sourceFeatures[sourceId] = features;
    map.getSource(sourceId)?.setData({type: 'FeatureCollection', features});
    map.fire('spotlines.setdata', {sourceId});
}

export function bboxPolygon({south, west, north, east}) {
    return {type: 'Feature', properties: {}, geometry: {type: 'Polygon', coordinates: [[
        [west, south], [east, south], [east, north], [west, north], [west, south]]]}};
}

export function ringPolygon(ring) {
    return {type: 'Feature', properties: {}, geometry: {type: 'Polygon', coordinates: [ring]}};
}

export function updateBlank() {
    setData('blank', blankOn && searchState.currentArea ? [ringPolygon(searchState.currentArea.ring)] : []);
}

// MapLibre's line-dasharray is in units of the line's width (Leaflet's was px).
const dash = (px, width) => px.map(v => v / width);
const DASHES = {water: [9, 7], custom: [14, 7]};

// One layer per dash style: line-dasharray isn't data-driven.
function lineLayers(prefix, source, width, paint) {
    return [
        {id: `${prefix}-solid`, type: 'line', source, filter: ['==', ['get', 'dash'], 'none'],
            layout: {'line-cap': 'round'}, paint: {...paint, 'line-width': width}},
        ...Object.entries(DASHES).map(([kind, px]) => ({
            id: `${prefix}-${kind}`, type: 'line', source, filter: ['==', ['get', 'dash'], kind],
            paint: {...paint, 'line-width': width, 'line-dasharray': dash(px, width)},
        })),
    ];
}
export const LINE_OUTLINE_LAYERS = ['lines-outline-solid', 'lines-outline-water', 'lines-outline-custom'];
export const LINE_COLOR_LAYERS = ['lines-color-solid', 'lines-color-water', 'lines-color-custom'];

let modeColor = '#759299';  // the selected line's outline: the Park line / Highline colour (controls.js)
export function setModeColor(c) {
    modeColor = c;
    mapLayersReady.then(() => map.setPaintProperty('selected-outline', 'line-color', c));
}

export const mapLayersReady = whenMapReady().then(() => {
    const empty = {type: 'FeatureCollection', features: []};
    for (const id of ['blank', 'area', 'lines', 'selected', 'draft', 'draw-points', 'cursor']) {
        map.addSource(id, {type: 'geojson', data: empty});
    }
    const layers = [
        // Added first, so it lands right above the basemap ceiling; overlays
        // go in below the floor (area-fill) -- i.e. above it.
        {id: 'blank-fill', type: 'fill', source: 'blank', paint: {'fill-color': '#ffffff'}},
        {id: 'area-fill', type: 'fill', source: 'area', paint: {'fill-color': '#c65f8d', 'fill-opacity': 0.08}},
        {id: 'area-line', type: 'line', source: 'area', layout: {'line-join': 'round'}, paint: {'line-color': '#c65f8d', 'line-width': 3.5}},
        {id: 'area-center', type: 'circle', source: 'area', filter: ['==', ['geometry-type'], 'Point'],  // a pin's centre (draw.js)
            paint: {'circle-radius': 5, 'circle-color': '#c65f8d', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2}},
        ...lineLayers('lines-outline', 'lines', 5.5, {'line-color': '#ffffff'}),
        ...lineLayers('lines-color', 'lines', 3, {'line-color': ['get', 'color'], 'line-opacity': 0.9}),
        // Invisible, wide: makes the thin lines easy to hover/click.
        {id: 'lines-hit', type: 'line', source: 'lines', paint: {'line-color': '#000', 'line-opacity': 0, 'line-width': 14}},
        {id: 'selected-outline', type: 'line', source: 'selected', layout: {'line-cap': 'round'},
            paint: {'line-color': modeColor, 'line-width': 9}},
        {id: 'selected-color', type: 'line', source: 'selected', layout: {'line-cap': 'round'},
            paint: {'line-color': ['get', 'color'], 'line-width': 5.5}},
        {id: 'draft-outline', type: 'line', source: 'draft', filter: ['==', ['get', 'role'], 'pending'],
            paint: {'line-color': '#ffffff', 'line-width': 5.5}},
        {id: 'draft-pending', type: 'line', source: 'draft', filter: ['==', ['get', 'role'], 'pending'],
            paint: {'line-color': '#c65f8d', 'line-width': 3, 'line-opacity': 0.6, 'line-dasharray': dash([6, 5], 3)}},
        {id: 'draft-preview', type: 'line', source: 'draft', filter: ['==', ['get', 'role'], 'preview'],
            paint: {'line-color': '#c65f8d', 'line-width': 2, 'line-opacity': 0.5, 'line-dasharray': dash([5, 5], 2)}},
        {id: 'draw-points', type: 'circle', source: 'draw-points',
            paint: {'circle-radius': 6, 'circle-color': '#ffffff', 'circle-stroke-color': '#c65f8d', 'circle-stroke-width': 2.5}},
        {id: 'cursor', type: 'circle', source: 'cursor',
            paint: {'circle-radius': 7, 'circle-color': '#f97316', 'circle-opacity': 0.85, 'circle-stroke-color': '#f97316', 'circle-stroke-width': 2.5}},
    ];
    for (const layer of layers) map.addLayer(layer);
    setMapLayerFloor('area-fill');
});

// ---- Tooltip: one shared popup following the cursor ----

let tip = null;

export function showTip(lngLat, html) {
    tip ??= new maplibregl.Popup({
        closeButton: false, closeOnClick: false, closeOnMove: false, focusAfterOpen: false,
        className: 'sl-tip', offset: 12, maxWidth: '260px',
    });
    tip.setLngLat(lngLat).setHTML(html);
    if (!tip.isOpen()) tip.addTo(map);
}

export function hideTip() {
    tip?.remove();
}

// Great-circle distance in meters.
export function haversine([lon1, lat1], [lon2, lat2]) {
    const r = Math.PI / 180;
    const a = Math.sin((lat2 - lat1) * r / 2) ** 2
        + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
    return 2 * 6371008.8 * Math.asin(Math.sqrt(a));
}
