// ---- Map layers: track rendering, halos/dimming, hover tooltip ----
//
// The map itself, basemaps/overlays and the layer switcher live in the
// shared engine (engine/js/map.js); this is sterrario's own track stack on top.

import {state} from "./state.js";
import {closestPointOnPolyline, trackCategorySeries, trackGradeSeries, trackSidebarDayNumber} from "./geo.js";
import {
  ACTIVITY_DASH,
  ACTIVITY_ICON,
  ACTIVITY_LABELS,
  altitudeBucket,
  gradeColor,
  HIGHWAY_COLORS,
  HIGHWAY_FALLBACK,
  SURFACE_COLORS,
  SURFACE_FALLBACK
} from "./colors.js";
import {icoHtml, poiIconHtml} from "./poi-icons.js";
import {fmtDate, realDayNumber, toRoman} from "./format.js";
import {selectDay, selectTrip} from "./selection.js";
import {clearChartHover, onTrackHover} from "./chart.js";
import {markerAt} from "./map-markers.js";
import {addTrackGhostLayer, setTrackGhostFeatures, setTrackGhostTrackIds} from "./track-ghost.js";
import {
  cameraForBoundsCorrected,
  isTerrainActive,
  mapPadding,
  newTooltipPopup,
  setMapLayerFloor,
  showTooltipPopup,
  whenMapReady,
} from "../engine/js/map.js";


// Stroke width for the legend-hover highlight only -- the base map/chart
// lines stay their normal thickness; just the hovered category's segments
// get thickened, both on the map and directly on the elevation line.
export const LEGEND_HIGHLIGHT_WIDTH = 5;
export const LEGEND_HIGHLIGHT_HALO_WIDTH = LEGEND_HIGHLIGHT_WIDTH + 3;

// Every map track always gets a thin white casing underneath it (a wider
// white line added to the map first, so the colored line renders on top),
// +2px visible on each side -- doesn't apply to the elevation graph.
const TRACK_WEIGHT = 3;
const TRACK_CASING_WEIGHT = TRACK_WEIGHT + 3;
// The colored line itself (not its casing) draws a bit thicker for the
// currently-charted trip/day, on top of the white halo, so the selected
// track pops even where the halo alone wouldn't stand out (e.g. thin
// shared-lane runs).
const SELECTED_TRACK_WEIGHT = 5;

// Actual visible track/casing strokes are only a few px wide, too thin to
// reliably hover/click -- every track segment also gets an invisible line
// drawn this wide purely to widen the mouseover/mousemove/click hit area.
// MapLibre's WebGL hit-testing (unlike Leaflet's SVG picking) handles a
// literal `line-opacity: 0` line correctly, so no opaque-color-faded-by-
// element-opacity workaround is needed here.
const TRACK_HIT_WEIGHT = 40;

// The currently-charted track(s) -- the whole trip, or just one selected
// day -- get an extra-wide white halo, rendered on the "tracks-halo" layer,
// the bottom-most of our own layers, so it always sits below every
// track/casing regardless of add order. Hovering any other track reuses the
// exact same halo treatment, just for whichever track is under the cursor
// instead of the persistent selection.
const SELECTION_HIGHLIGHT_WEIGHT = TRACK_CASING_WEIGHT + 4;

// Once something is charted (a trip or a single day selected), every other
// track fades to this opacity so the selected one visually pops -- at the
// "all trips" level (nothing charted yet) everything stays at full opacity.
const DIMMED_TRACK_OPACITY = 0.4;
const FULL_TRACK_OPACITY = 1;


// ---- Map layers ----
//
// Every track (and each track's degenerate start-dot companion, see
// startDotId/buildStartDotLayers) is backed by plain data in
// state.dayLayers[trackId] -- points, trip color/activity, a precomputed
// bbox, and a lazily-built featuresByMode cache -- rendered through a
// small, fixed set of shared MapLibre sources/layers built once by
// initTrackLayers() rather than one Leaflet layer group per track. See
// initTrackLayers for the full source/layer stack and why it's shaped this
// way; the functions below are the render/update side of that model.

function pointsToLngLat(points) {
    return points.map(p => [p.lon, p.lat]);
}

export function computeBounds(points) {
    let minLng = Infinity, minLat = Infinity, maxLng = -Infinity, maxLat = -Infinity;
    points.forEach(p => {
        if (p.lon < minLng) minLng = p.lon;
        if (p.lon > maxLng) maxLng = p.lon;
        if (p.lat < minLat) minLat = p.lat;
        if (p.lat > maxLat) maxLat = p.lat;
    });
    return [[minLng, minLat], [maxLng, maxLat]];
}

// Leaflet's dashArray is in raw pixels; MapLibre's line-dasharray is in
// units of the line's own width -- divide by TRACK_WEIGHT so the same
// pixel dash/gap length still results, at the weight every dashed line
// here actually renders at.
function toMapLibreDashArray(pxDash) {
    return pxDash.split(",").map(n => Number(n) / TRACK_WEIGHT);
}

// Activities with a real (non-solid) dash pattern -- each gets its own
// fixed-dasharray layer (see addCasingColorLayers) since line-dasharray
// isn't a data-driven style property in MapLibre. "touring" (and anything
// with no ACTIVITY_DASH entry, e.g. a start-dot's null activity) falls
// through to the plain solid layer instead.
const DASHED_ACTIVITIES = Object.entries(ACTIVITY_DASH).filter(([, dash]) => dash).map(([activity]) => activity);

// Every track/halo layer's normal (2D) line-width, scaled up while 3D
// terrain is on (see applyTerrainLineWidths) -- MapLibre drapes GeoJSON line
// layers onto the terrain mesh through an offscreen, lower-resolution
// render pass rather than drawing them straight to the screen, which makes
// their line-width read thinner/softer than the flat case; scaling up
// compensates for that rather than fixing the underlying resolution limit.
// Same layer set as TRACKS_ALL_LAYER_IDS below, minus the invisible
// hit-test layer and the hover-point circle, neither of which has a real
// "weight" to scale.
const TERRAIN_LINE_WIDTH_FACTOR = 1.5;
const TRACK_LINE_WIDTHS = {
    "tracks-halo": SELECTION_HIGHLIGHT_WEIGHT,
    "tracks-casing": TRACK_CASING_WEIGHT,
    "tracks-line-solid": TRACK_WEIGHT,
    ...Object.fromEntries(DASHED_ACTIVITIES.map(a => [`tracks-line-dash-${a}`, TRACK_WEIGHT])),
    "tracks-overlay-trip-casing": TRACK_CASING_WEIGHT,
    "tracks-overlay-trip-solid": TRACK_WEIGHT,
    ...Object.fromEntries(DASHED_ACTIVITIES.map(a => [`tracks-overlay-trip-dash-${a}`, TRACK_WEIGHT])),
    "tracks-overlay-selected-casing": TRACK_CASING_WEIGHT,
    "tracks-overlay-selected-solid": SELECTED_TRACK_WEIGHT,
    ...Object.fromEntries(DASHED_ACTIVITIES.map(a => [`tracks-overlay-selected-dash-${a}`, SELECTED_TRACK_WEIGHT])),
    "tracks-legend-select-halo": LEGEND_HIGHLIGHT_HALO_WIDTH,
    "tracks-legend-select-color": LEGEND_HIGHLIGHT_WIDTH,
};

function emptyFeatureCollection() {
    return {type: "FeatureCollection", features: []};
}

// Adds a casing (optional) + solid-color + one-dash-per-activity set of
// line layers all reading `sourceId`, at the given weights -- shared by the
// dynamic "tracks-line" source (the normal per-mode coloring, no casing of
// its own since that's always the static "tracks-casing" source
// underneath) and the two "bring to front" overlay sources below (which DO
// need their own casing, since they have to repaint a track's full look on
// top of whatever it's crossing). Every feature on these sources carries a
// `role` ("casing" or "color") so a source that mixes both (the overlays)
// can't have its casing-styled layer accidentally paint a color feature
// solid white.
function addCasingColorLayers(map, sourceId, {casingWeight, colorWeight, includeCasing}) {
    if (includeCasing) {
        map.addLayer({
            id: `${sourceId}-casing`, type: "line", source: sourceId,
            filter: ["==", ["get", "role"], "casing"],
            layout: {"line-cap": "round", "line-join": "round"},
            paint: {"line-color": "#f7f2e4", "line-width": casingWeight},
        });
    }
    map.addLayer({
        id: `${sourceId}-solid`, type: "line", source: sourceId,
        // "!in" is only a legacy-filter operator (flat ["!in","activity",...]
        // shape) -- the modern expression form has no such token, so negation
        // has to wrap "in" in "!" instead, or MapLibre rejects the whole filter
        // at addLayer() time.
        filter: ["all", ["==", ["get", "role"], "color"], ["!", ["in", ["get", "activity"], ["literal", DASHED_ACTIVITIES]]]],
        layout: {"line-cap": "round", "line-join": "round"},
        paint: {"line-color": ["get", "color"], "line-width": colorWeight},
    });
    DASHED_ACTIVITIES.forEach(activity => {
        map.addLayer({
            id: `${sourceId}-dash-${activity}`, type: "line", source: sourceId,
            filter: ["all", ["==", ["get", "role"], "color"], ["==", ["get", "activity"], activity]],
            layout: {"line-cap": "round", "line-join": "round"},
            paint: {
                "line-color": ["get", "color"],
                "line-width": colorWeight,
                "line-dasharray": toMapLibreDashArray(ACTIVITY_DASH[activity])
            },
        });
    });
}

// Layer ids that get dimmed (see updateTrackDimming) -- the base
// casing+color layers only, never the "always on top" overlay layers
// (which by construction only ever contain full-opacity, kept-visible
// tracks) and never the invisible hit layer.
const TRACKS_DIM_LAYER_IDS = ["tracks-casing", "tracks-line-solid", ...DASHED_ACTIVITIES.map(a => `tracks-line-dash-${a}`)];

// Every track-related layer id (see buildTrackLayers), for the headbar
// "hide tracks" toggle -- unlike TRACKS_DIM_LAYER_IDS this also covers the
// hit-testing, halo, overlay and legend-highlight layers, so hiding tracks
// also turns off their hover/selection affordances.
const TRACKS_ALL_LAYER_IDS = [
    "tracks-halo", "tracks-casing", "tracks-hit",
    "tracks-line-solid", ...DASHED_ACTIVITIES.map(a => `tracks-line-dash-${a}`),
    "tracks-overlay-trip-casing", "tracks-overlay-trip-solid", ...DASHED_ACTIVITIES.map(a => `tracks-overlay-trip-dash-${a}`),
    "tracks-overlay-selected-casing", "tracks-overlay-selected-solid", ...DASHED_ACTIVITIES.map(a => `tracks-overlay-selected-dash-${a}`),
    "tracks-legend-select-halo", "tracks-legend-select-color",
    "tracks-hover-point",
];

// Headbar "hide tracks" toggle -- flips visibility on every track layer at
// once (see TRACKS_ALL_LAYER_IDS above).
export function setTracksVisible(visible) {
    const v = visible ? "visible" : "none";
    TRACKS_ALL_LAYER_IDS.forEach(id => {
        if (state.map.getLayer(id)) state.map.setLayoutProperty(id, "visibility", v);
    });
}

// Builds and adds every MapLibre source/layer backing track rendering, in
// bottom-to-top order, from the now-fully-populated state.dayLayers (called
// once from app.js after both the real-track and start-dot build passes).
// Order, bottom to top:
//  1. tracks-halo -- persistent/hover selection glow, always fully behind
//     every track/casing (see renderSelectionHalo) -- the bottom-most of
//     our own layers, so setMapLayerFloor() locks basemap switches below it.
//  2. tracks-casing (+ tracks-hit reading the same source) -- one static
//     whole-track casing feature per track/start-dot, built once and never
//     rebuilt (casing color never varies by mode, so there's nothing to
//     rebuild): the old per-run casing was only ever needed to dodge a
//     Leaflet-SVG-specific stacking notch at run joints, which doesn't
//     exist here. tracks-hit reads the same geometry, invisible and wide,
//     filtered to exclude start-dots (non-interactive, matching the old
//     `interactive:false`).
//  3. tracks-line -- the actual per-mode coloring (trip/surface/highway/
//     gradient/altimetry), rebuilt via setData whenever any track's mode
//     changes (see rebuildColorSource/applyColorMode).
//  4. tracks-overlay-trip -- a duplicate casing+color repaint of just the
//     active trip's own tracks (dimmedTrackIds()), so the whole trip visibly
//     wins over whatever unrelated (now-dimmed) track it crosses.
//  5. tracks-overlay-selected -- same idea, for whichever track(s) are
//     actually selected/hovered right now (highlightedTrackIds()), at
//     SELECTED_TRACK_WEIGHT instead of the normal weight, stacked above
//     tracks-overlay-trip so it wins when both apply.
//  6. tracks-legend-select -- the Esplora-dati legend's click-to-highlight
//     overlay (see setLegendSelectSegments, called from chart.js).
//  7. tracks-hover-point -- the elevation-chart-synced hover dot (see
//     showHoverMarker), topmost of our own canvas layers.
// MapLibre can't addSource/addLayer until the map's own style has finished
// its (async, even for the empty inline style initMap starts with) load --
// returns a promise so app.js can await this before touching any of the
// sources built here (rebuildColorSource, applyColorMode, etc. all assume
// they already exist).
export function initTrackLayers() {
    // Awaits the engine's shared `mapReady` promise, the same one its
    // default-basemap activation uses, rather than its own isStyleLoaded()/
    // once("load") check -- see the engine's initMap for why a second
    // independent check here was a race.
    return whenMapReady().then(() => {
        buildTrackLayers(state.map);
        applyTerrainLineWidths(isTerrainActive());
        state.map.on("terraintoggle", ({active}) => applyTerrainLineWidths(active));
    });
}

// See TRACK_LINE_WIDTHS -- compensates for terrain's draped-line thinning.
function applyTerrainLineWidths(active) {
    for (const [layerId, width] of Object.entries(TRACK_LINE_WIDTHS)) {
        if (state.map.getLayer(layerId)) state.map.setPaintProperty(layerId, "line-width", active ? width * TERRAIN_LINE_WIDTH_FACTOR : width);
    }
}

function buildTrackLayers(map) {
    const trackIds = Object.keys(state.dayLayers);

    map.addSource("tracks-halo", {type: "geojson", data: emptyFeatureCollection()});
    map.addLayer({
        id: "tracks-halo", type: "line", source: "tracks-halo",
        layout: {"line-cap": "round", "line-join": "round"},
        paint: {"line-color": "#ffffff", "line-width": SELECTION_HIGHLIGHT_WEIGHT},
    });
    setMapLayerFloor("tracks-halo");

    const casingFeatures = trackIds.map(casingFeature).filter(Boolean);
    map.addSource("tracks-casing", {type: "geojson", data: {type: "FeatureCollection", features: casingFeatures}});
    map.addLayer({
        id: "tracks-casing", type: "line", source: "tracks-casing",
        layout: {"line-cap": "round", "line-join": "round"},
        paint: {"line-color": "#f7f2e4", "line-width": TRACK_CASING_WEIGHT},
    });
    map.addLayer({
        id: "tracks-hit", type: "line", source: "tracks-casing",
        filter: ["!=", ["get", "isStartDot"], true],
        paint: {"line-color": "#000000", "line-opacity": 0, "line-width": TRACK_HIT_WEIGHT},
    });

    map.addSource("tracks-line", {type: "geojson", data: emptyFeatureCollection()});
    addCasingColorLayers(map, "tracks-line", {colorWeight: TRACK_WEIGHT, includeCasing: false});

    map.addSource("tracks-overlay-trip", {type: "geojson", data: emptyFeatureCollection()});
    addCasingColorLayers(map, "tracks-overlay-trip", {
        casingWeight: TRACK_CASING_WEIGHT,
        colorWeight: TRACK_WEIGHT,
        includeCasing: true
    });

    map.addSource("tracks-overlay-selected", {type: "geojson", data: emptyFeatureCollection()});
    addCasingColorLayers(map, "tracks-overlay-selected", {
        casingWeight: TRACK_CASING_WEIGHT,
        colorWeight: SELECTED_TRACK_WEIGHT,
        includeCasing: true
    });

    map.addSource("tracks-legend-select", {type: "geojson", data: emptyFeatureCollection()});
    map.addLayer({
        id: "tracks-legend-select-halo", type: "line", source: "tracks-legend-select",
        layout: {"line-cap": "round", "line-join": "round"},
        paint: {"line-color": "#f7f2e4", "line-width": LEGEND_HIGHLIGHT_HALO_WIDTH},
    });
    map.addLayer({
        id: "tracks-legend-select-color", type: "line", source: "tracks-legend-select",
        layout: {"line-cap": "round", "line-join": "round"},
        paint: {"line-color": ["get", "color"], "line-width": LEGEND_HIGHLIGHT_WIDTH},
    });

    map.addSource("tracks-hover-point", {
        type: "geojson",
        data: {type: "Feature", geometry: {type: "Point", coordinates: [0, 0]}}
    });
    map.addLayer({
        id: "tracks-hover-point", type: "circle", source: "tracks-hover-point",
        layout: {visibility: "none"},
        paint: {
            "circle-radius": 6,
            "circle-color": "#d79a1e",
            "circle-stroke-color": "#fbf4e5",
            "circle-stroke-width": 2
        },
    });

    addTrackGhostLayer();

    rebuildColorSource();
    setupTrackEventHandlers(map);
}

// Shared by the map (buildRunModeFeatures) and the elevation chart
// (chart.js's segmentColorFn) so a segment's mode-coloring is computed in
// exactly one place -- returns undefined for anything the given mode
// doesn't cover (including mode "trip", which has no segment coloring of
// its own), leaving the caller to decide its own fallback (the map has
// none to fall back to; the chart falls back to the trip's identity color).
export function segmentColorForMode(mode, surface, highway, grade, ele) {
    if (mode === "surface") return SURFACE_COLORS[surface] || SURFACE_FALLBACK;
    if (mode === "highway") return HIGHWAY_COLORS[highway] || HIGHWAY_FALLBACK;
    if (mode === "gradient") return gradeColor(grade);
    if (mode === "altimetry") return altitudeBucket(ele, state.altitudeBuckets)?.color;
    return null;
}

// The single whole-track feature every track shows in "trip" mode --
// solid trip color, dashed by activity (start-dots get a null activity, so
// they always fall through to the plain solid layer, matching the old
// undashed start-dot rendering).
function buildTripModeFeatures(trackId) {
    const d = state.dayLayers[trackId];
    return [{
        type: "Feature",
        properties: {
            trackId,
            tripId: d.tripId,
            role: "color",
            color: d.tripColor,
            activity: d.isStartDot ? null : d.activity
        },
        geometry: {type: "LineString", coordinates: pointsToLngLat(d.points)},
    }];
}

// Consecutive point-to-point segments sharing the same color are merged
// into one multi-point run/feature instead of one per pair -- a trip-wide
// coloring can otherwise mean thousands of individual features, which gets
// laggish fast. Color only changes where surface/highway/grade-bucket
// actually changes, so this is normally a small fraction of the raw point
// count. Only ever called for real tracks (start-dots never leave "trip"
// mode, see chartedTrackIds), so state.trackById[trackId] is always
// populated here.
function buildRunModeFeatures(trackId, mode) {
    const d = state.dayLayers[trackId];
    const {track} = state.trackById[trackId];
    const points = track.points;
    const grades = mode === "gradient" ? trackGradeSeries(track) : null;
    const surfaces = mode === "surface" ? trackCategorySeries(track, "surface") : null;
    const highways = mode === "highway" ? trackCategorySeries(track, "highway") : null;
    const colorAt = (i) => segmentColorForMode(
        mode,
        surfaces ? surfaces[i] : undefined,
        highways ? highways[i] : undefined,
        grades ? grades[i] : undefined,
        mode === "altimetry" ? points[i].ele : undefined
    );
    const runs = [];
    for (let i = 1; i < points.length; i++) {
        const color = colorAt(i - 1);
        const run = runs[runs.length - 1];
        if (run && run.color === color) run.end = i;
        else runs.push({color, start: i - 1, end: i});
    }
    return runs.map(run => ({
        type: "Feature",
        properties: {trackId, tripId: d.tripId, role: "color", color: run.color, activity: null},
        geometry: {type: "LineString", coordinates: pointsToLngLat(points.slice(run.start, run.end + 1))},
    }));
}

// This track/start-dot's static casing feature -- same geometry backs both
// the always-on "tracks-casing" layer and (duplicated in) whichever
// overlay source currently needs to repaint this track on top.
function casingFeature(trackId) {
    const d = state.dayLayers[trackId];
    if (!d) return null;
    return {
        type: "Feature",
        properties: {trackId, role: "casing", isStartDot: !!d.isStartDot},
        geometry: {type: "LineString", coordinates: pointsToLngLat(d.points)},
    };
}

function haloFeature(trackId) {
    const d = state.dayLayers[trackId];
    if (!d) return null;
    return {
        type: "Feature",
        properties: {trackId},
        geometry: {type: "LineString", coordinates: pointsToLngLat(d.points)},
    };
}

// Lazily builds (and caches) the given mode's feature array for one track
// -- the direct replacement for the old per-mode Leaflet layer group.
function groupForMode(trackId, mode) {
    const layers = state.dayLayers[trackId];
    if (!layers.featuresByMode[mode]) {
        layers.featuresByMode[mode] = mode === "trip" ? buildTripModeFeatures(trackId) : buildRunModeFeatures(trackId, mode);
    }
    return layers.featuresByMode[mode];
}

// Which color-mode a track is actually showing on the map right now.
// Defaults to "trip" -- the mode every track starts in at load -- since a
// track only ever gets switched to the surface/highway/gradient coloring
// while it's part of the current charted selection (see applyColorMode).
function currentModeForTrack(trackId) {
    const layers = state.dayLayers[trackId];
    return (layers && layers._currentMode) || "trip";
}

// Rebuilds the shared "tracks-line" source from every track's current mode
// -- called once at initial load and every time applyColorMode changes any
// track's mode.
function rebuildColorSource() {
    const features = [];
    Object.keys(state.dayLayers).forEach(trackId => {
        features.push(...groupForMode(trackId, currentModeForTrack(trackId)));
    });
    state.map.getSource("tracks-line").setData({type: "FeatureCollection", features});
    setTrackGhostFeatures(features);
}

// Casing + current-mode color features for the given track ids, in one
// array -- the content of whichever "bring to front" overlay source needs
// to repaint them (see tracks-overlay-trip/tracks-overlay-selected).
function overlayFeaturesFor(ids) {
    const features = [];
    ids.forEach(trackId => {
        const c = casingFeature(trackId);
        if (c) features.push(c);
        features.push(...groupForMode(trackId, currentModeForTrack(trackId)));
    });
    return features;
}

function renderOverlayTrip() {
    state.map.getSource("tracks-overlay-trip").setData({
        type: "FeatureCollection",
        features: overlayFeaturesFor(dimmedTrackIds())
    });
}

function renderOverlaySelected() {
    state.map.getSource("tracks-overlay-selected").setData({
        type: "FeatureCollection",
        features: overlayFeaturesFor(highlightedTrackIds())
    });
}

// Only the charted track(s) (see chartedTrackIds -- the selected day, or
// every day of the selected trip if no single day is picked) ever show the
// surface/highway/gradient coloring; every other track always stays in its
// own trip's identity color, no matter what "Colora tracce per" is set to.
export function applyColorMode() {
    const chartedIds = new Set(chartedTrackIds());
    Object.keys(state.dayLayers).forEach(trackId => {
        state.dayLayers[trackId]._currentMode = chartedIds.has(trackId) ? state.colorMode : "trip";
    });
    rebuildColorSource();
    // The persistent halo/weight-5 treatment only shows for a non-"Tracce"
    // coloring (see persistentHaloTrackIds) -- switching modes can turn it on
    // or off on its own, with no other selection change to trigger it.
    renderSelectionHalo(persistentHaloTrackIds());
    updateTrackDimming();
}

export function fitBoundsForTracks(tracks) {
    let bounds = null;
    tracks.forEach(track => {
        const layers = state.dayLayers[track.id];
        if (!layers) return;
        const b = new maplibregl.LngLatBounds(layers.bounds[0], layers.bounds[1]);
        bounds = bounds ? bounds.extend(b) : b;
    });
    if (!bounds) return;
    // flyTo, not easeTo, to match fitBounds()'s own default transition (its
    // internal _fitInternal() flies unless the caller passes `linear:true`).
    const camera = cameraForBoundsCorrected(state.map, bounds, mapPadding());
    state.map.flyTo(camera);
}

// The track(s) backing the color-mode scoping (see applyColorMode) and,
// unless "Tracce" is active, the persistent halo (see
// persistentHaloTrackIds) -- just the one selected day, or every day of the
// selected trip if no single day is picked.
function chartedTrackIds() {
    if (state.activeDayId) return [state.activeDayId];
    if (state.activeTripId) {
        const trip = state.tripById[state.activeTripId];
        return trip ? trip.tracks.map(t => t.id) : [];
    }
    return [];
}

// The track(s) that get the persistent halo/weight-5 treatment outside of
// any hover. A single selected day always gets it, in every coloring mode
// -- it's a real, specific selection, not just the trip-level default. But
// selecting a trip alone (no day picked) only gets it while a non-"trip"
// coloring is applied (surface/highway/gradient/altimetry): with "Tracce"
// (colorMode "trip") active, that looks exactly like the "all trips" view
// -- no halo, no thicker line -- until a hover (see highlightedTrackIds)
// previews it instead.
function persistentHaloTrackIds() {
    if (state.activeDayId) return chartedTrackIds();
    return state.colorMode === "trip" ? [] : chartedTrackIds();
}

// The track(s) that stay full-opacity (everything else dims): the whole
// active trip, whether or not a specific day within it is picked.
function dimmedTrackIds() {
    if (!state.activeTripId) return [];
    const trip = state.tripById[state.activeTripId];
    return trip ? [].concat(...trip.tracks.map(t => [t.id, startDotId(t.id)])) : [];
}

// Rebuilds the "tracks-halo" source's content to exactly the given track
// ids -- shared by the persistent selection halo and every hover-highlight
// variant below.
function renderSelectionHalo(ids) {
    const features = ids.map(haloFeature).filter(Boolean);
    state.map.getSource("tracks-halo").setData({type: "FeatureCollection", features});
}

export function updateSelectionHighlight() {
    renderSelectionHalo(persistentHaloTrackIds());
    // A click that changes the selection can fire while the cursor is still
    // sitting on the hit-line it just selected -- clear any stale hover
    // halo so it doesn't linger under/alongside the new selection halo.
    clearTrackHoverHighlight();
    updateTrackDimming();
}

// Which track id(s) currently get the "selected" weight-5/on-top treatment
// -- normally every charted track (see chartedTrackIds), but while
// hovering a track of the active trip, narrowed down to just the hovered
// one (see showTrackHoverHighlight); while hovering a different trip
// entirely, widened to every one of *its* tracks instead (see
// showTripHoverHighlight) -- either way the hovered thing always gets the
// same weight-5/on-top treatment the persistent selection itself would.
function highlightedTrackIds() {
    if (state.hoveredTrackId) return [state.hoveredTrackId];
    if (state.hoveredTripId) return state.tripById[state.hoveredTripId].tracks.map(t => t.id);
    return persistentHaloTrackIds();
}

// What the halo (tracks-halo source) should show right now: hovering one
// of the active trip's own tracks *narrows* the persistent halo down to
// just that track (matching highlightedTrackIds' own narrowing, since
// there's a real persistent selection to narrow from); hovering a
// *different* trip's track only ever *adds* a preview halo for that trip's
// tracks on top of whatever persistent halo already exists, since there's
// no persistent selection at that level to narrow -- see
// showTrackHoverHighlight/showTripHoverHighlight for which case is which.
function currentHaloIds() {
    if (state.hoveredTrackId) return [state.hoveredTrackId];
    if (state.hoveredTripId) return [...persistentHaloTrackIds(), ...state.tripById[state.hoveredTripId].tracks.map(t => t.id)];
    return persistentHaloTrackIds();
}

// Once a trip is active, every track outside it fades out so the active
// trip pops against the rest of the map -- applies to whichever
// color-mode is currently shown for each track, casing included, so
// dimming stays correct across "Colora tracce per" switches too. Picking a
// specific day within the trip only narrows the halo/color-mode (see
// chartedTrackIds), not the dimming: the rest of that trip's tracks stay
// at full opacity too.
function updateTrackDimming() {
    const dimmedIds = dimmedTrackIds();
    const dimActive = dimmedIds.length > 0;
    const opacityExpr = dimActive
        ? ["case", ["in", ["get", "trackId"], ["literal", dimmedIds]], FULL_TRACK_OPACITY, DIMMED_TRACK_OPACITY]
        : FULL_TRACK_OPACITY;
    TRACKS_DIM_LAYER_IDS.forEach(id => state.map.setPaintProperty(id, "line-opacity", opacityExpr));
    setTrackGhostTrackIds(dimmedIds);
    // The whole active trip repaints on top of the (now-dimmed) rest of the
    // map via tracks-overlay-trip; whichever track is actually
    // selected/hovered repaints highest of all, at the thicker weight, via
    // tracks-overlay-selected -- together the direct replacement for the old
    // bringTrackToFront-based DOM reordering, since MapLibre has no
    // per-feature draw order within a single layer to reorder.
    renderOverlayTrip();
    renderOverlaySelected();
}

// A trip's tracks are always drawn oldest-day-on-top (so a later/further
// day's line never buries the earlier one where they overlap). Returns
// tracks in bottom-to-top drawing order (last element ends up on top).
// Still used by app.js to decide build/registration order; the tracks
// themselves no longer have any real draw-order to control beyond that
// (see updateTrackDimming) since MapLibre draws per-layer, not per-feature.
export function tripTrackDrawOrder(trip) {
    return [...trip.tracks].reverse();
}

// Transient per-track halo shown only while hovering that track -- exactly
// the persistent selection's look, just cleared on mouseout instead of
// sticking around. Always the active trip's own track (see
// setupTrackEventHandlers/clusters.js's isActiveTrip() branch) -- narrows
// the persistent selection halo/weight down to just the hovered track,
// whether or not a specific day was already picked, so the rest of the
// trip visibly steps back and the hovered day gets the same weight-5
// treatment the real selection would.
export function showTrackHoverHighlight(trackId) {
    state.hoveredTrackId = trackId;
    renderSelectionHalo(currentHaloIds());
    updateTrackDimming();
}

// Same, but for every track of a whole trip at once -- used when hovering
// a track that isn't (yet) the active trip's own, so the halo *and*
// weight-5 line previews "clicking this selects the trip" rather than
// pretending to single out just the one day under the cursor. Unlike
// showTrackHoverHighlight, this never narrows/replaces the persistent
// selection halo (there's no "this trip's own selection" to narrow from at
// this level) -- see currentHaloIds.
export function showTripHoverHighlight(tripId) {
    state.hoveredTripId = tripId;
    renderSelectionHalo(currentHaloIds());
    updateTrackDimming();
}

export function clearTrackHoverHighlight() {
    state.hoveredTrackId = null;
    state.hoveredTripId = null;
    renderSelectionHalo(currentHaloIds());
    updateTrackDimming();
}

// Every track on the map -- the legend's percentages are a breakdown of
// these, matching what's actually shown (every trip/day is always visible).
export function visibleTracks() {
    return [].concat(...state.trips.map(trip => trip.tracks));
}

// Distance-weighted percent breakdown of `keyFn(track, pointIndex)` across
// every segment of the given tracks (each segment counted by its own length,
// so it's a true share of distance, not of point count).
export function categoryPercents(tracks, keyFn) {
    const totals = {};
    let total = 0;
    tracks.forEach(track => {
        for (let i = 1; i < track.points.length; i++) {
            const distM = track.points[i].dist - track.points[i - 1].dist;
            const key = keyFn(track, i - 1);
            totals[key] = (totals[key] || 0) + distM;
            total += distM;
        }
    });
    const percents = {};
    for (const key in totals) percents[key] = total > 0 ? (totals[key] / total) * 100 : 0;
    return percents;
}

// Hover content for a trip/day sign: which trip and day it is, its date,
// and the activity (with icon) for that day -- moved off the marker
// itself and into this tooltip so the map only shows the plain sign
// shapes. Accented in the trip's own color so it reads as "belonging" to
// that trip's markers even before you notice which sign you're hovering.
// (Which way a day heads is shown by the marker's own triangle shape on
// the map instead of duplicated here.)
//
// `poiList`, when given (only for the fixed tooltip pinned over a
// selected POI, see showMilestone -- never on plain hover), is the
// day's own POIs as `{ poi, index }` pairs, appended below a rule so the
// signpost also reads as "here's everything else this day passes".
// Shared option shape for every plain-hover trip/track tooltip (see
// showHoverTooltip call sites here and in clusters.js) -- only the vertical
// offset and stickiness actually differ per marker/line shape.
export function trackTooltipOpts(offsetY) {
    return {offset: [0, offsetY]};
}

export function tripMarkerTooltipHtml(trip, dayNumber, dateIso, activity, poiList) {
    const iconSrc = ACTIVITY_ICON[activity];
    const label = ACTIVITY_LABELS[activity] || activity;
    const realDay = realDayNumber(trip.summary.start_t, dateIso);
    const poiListHtml = poiList && poiList.length ? `
    <div class="tmt-poi-list">
      ${poiList.map(({poi, index}) => `
        <div class="tmt-poi${index === state.selectedPoiIndex ? " tmt-poi-selected" : ""}">
          <span class="tmt-poi-icon">${poiIconHtml(poi)}</span><span class="tmt-poi-name">${poi.name || "(senza nome)"}</span>
        </div>`).join("")}
    </div>` : "";
    return `<div class="trip-marker-tooltip" style="--marker-color:${trip._color}">
    <div class="tmt-trip">${trip.name}</div>
    <div class="tmt-day">Giorno ${toRoman(realDay != null ? realDay : dayNumber)}</div>
    <div class="tmt-date">${fmtDate(dateIso)}</div>
    <div class="tmt-activity">${iconSrc ? `<img class="tmt-icon" src="${iconSrc}">` : ""}<span>${label}</span></div>
    ${poiListHtml}
  </div>`;
}

// ---- Track hover -> tooltip + chart sync, and click -> drill down ----
//
// One delegated set of handlers on the shared "tracks-hit" layer, wired
// once from initTrackLayers, replaces the old per-track Leaflet listener
// bindings (attachTrackHandlers) -- MapLibre only fires one mousemove/click
// per *layer*, not per feature, so state.hoveredHitTrackId tracks "which
// feature is the cursor currently over" by hand, the same job Leaflet's
// per-object mouseover/mouseout used to do for free.
//
// Which level hover/click act on follows the trip that's currently active
// (if any), not just the track's own trip: for the active trip's own
// tracks, hovering/clicking always targets that specific track/day -- it's
// the one already drilled into, so there's nowhere shallower to go. For
// every other track -- including any/all of them at the "all trips" level,
// where no trip is active yet -- hovering/clicking targets the whole trip
// instead, since jumping straight to one of its days would skip the trip
// overview entirely.

// Shared by every hoverable track surface -- the map hit-line (below) and
// the start/end trip markers (clusters.js) -- so "hovering this track
// previews/confirms its selection halo and shows its day tooltip" is
// implemented exactly once. Either `trackId` (narrows the halo to just
// this track) or `tripId` (previews the whole trip) is given, matching
// showTrackHoverHighlight/showTripHoverHighlight's own split.
// The hover tooltip (the day card): one shared Popup for every track and
// marker -- with one per track segment, crossing segment boundaries left the
// previous tooltip fading out while the next faded in (a visible ghost).
let hoverPopup = null;
const showHoverTooltip = (latlng, html, opts) => showTooltipPopup(hoverPopup ??= newTooltipPopup(), latlng, html, opts);
const moveHoverTooltip = (latlng) => hoverPopup?.isOpen() && hoverPopup.setLngLat([latlng.lng, latlng.lat]);
const hideHoverTooltip = () => hoverPopup?.remove();

export function beginTrackHover(latlng, tooltipHtml, tooltipOpts, {trackId, tripId} = {}) {
    if (trackId) showTrackHoverHighlight(trackId);
    else if (tripId) showTripHoverHighlight(tripId);
    // The day card on hover is off for now: uncomment to show it again.
    // showHoverTooltip(latlng, tooltipHtml, tooltipOpts);
}

export function endTrackHover() {
    clearTrackHoverHighlight();
    hideHoverTooltip();
}

function setupTrackEventHandlers(map) {
    const isActiveTrip = (tripId) => state.activeTripId === tripId;
    // mousemove fires far more often than the screen can repaint, and the
    // handler's own work (re-syncing the elevation chart's active point,
    // which triggers a full Chart.js redraw) is too heavy to redo on every
    // single event -- doing so made the tooltip visibly lag behind the
    // cursor. Coalescing to one flush per animation frame keeps only the
    // latest position and matches the actual paint rate.
    let pendingLngLat = null, pendingCtx = null, rafScheduled = false;
    const flushMouseMove = () => {
        rafScheduled = false;
        if (!pendingLngLat) return;
        const lngLat = pendingLngLat, ctx = pendingCtx;
        pendingLngLat = null;
        moveHoverTooltip(closestPointOnPolyline(lngLat, ctx.track.points));
        onTrackHover(ctx.trip, ctx.track, lngLat);
    };
    map.on("mouseenter", "tracks-hit", () => {
        map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "tracks-hit", () => {
        map.getCanvas().style.cursor = "";
        pendingLngLat = null;
        if (state.hoveredHitTrackId) {
            state.hoveredHitTrackId = null;
            endTrackHover();
            clearChartHover();
        }
    });
    map.on("mousemove", "tracks-hit", (e) => {
        // A marker over the track gets the hover instead (its own handler
        // shows its tooltip); forget this track so moving back off the
        // marker re-opens the track's.
        if (markerAt(e.point)) {
            state.hoveredHitTrackId = null;
            pendingLngLat = null;
            return;
        }
        const trackId = e.features[0].properties.trackId;
        const entry = state.trackById[trackId];
        if (!entry) return;
        const {trip, track} = entry;
        const lngLat = {lat: e.lngLat.lat, lng: e.lngLat.lng};
        if (state.hoveredHitTrackId !== trackId) {
            if (state.hoveredHitTrackId) {
                endTrackHover();
                clearChartHover();
            }
            state.hoveredHitTrackId = trackId;
            const tooltipHtml = tripMarkerTooltipHtml(trip, trackSidebarDayNumber(track), track.start_t, track.activity);
            const tooltipOpts = trackTooltipOpts(-10);
            beginTrackHover(closestPointOnPolyline(lngLat, track.points), tooltipHtml, tooltipOpts, isActiveTrip(trip.id) ? {trackId} : {tripId: trip.id});
        }
        pendingLngLat = lngLat;
        pendingCtx = {trip, track};
        if (!rafScheduled) {
            rafScheduled = true;
            requestAnimationFrame(flushMouseMove);
        }
    });
    map.on("click", "tracks-hit", (e) => {
        if (markerAt(e.point)) return; // the marker's own click handler takes it
        const trackId = e.features[0].properties.trackId;
        const entry = state.trackById[trackId];
        if (!entry) return;
        const {trip, track} = entry;
        if (isActiveTrip(trip.id)) selectDay(trip.id, track.id, {recenter: false});
        else selectTrip(trip.id, {recenter: false});
    });
}

export function buildDayLayers(trip, track) {
    return {
        points: track.points,
        tripId: trip.id,
        tripColor: trip._color,
        activity: track.activity,
        isStartDot: false,
        bounds: computeBounds(track.points),
        featuresByMode: {},
        _currentMode: "trip",
    };
}

// Virtual track id for a track's start-dot companion (see buildStartDotLayers).
export function startDotId(trackId) {
    return trackId + "-start";
}

// A plain dot at every track's own start (including day 1's, unlike the
// per-day activity-start cluster markers above, which skip day 1) -- built
// as a degenerate one-point "track" (both endpoints the same point) fed
// through the exact same casing+colored-line styling as any real track, so
// a round line cap renders it as a dot with no dot-specific styling code.
// Registered in state.dayLayers like any other track so dimming picks it up
// for free (see dimmedTrackIds); isStartDot keeps it out of the hit layer
// (non-interactive, purely a visual anchor) and out of the dashed layers
// (always plain solid, see buildTripModeFeatures).
export function buildStartDotLayers(trip, track) {
    const p = track.points[0];
    const points = [p, p];
    return {
        points,
        tripId: trip.id,
        tripColor: trip._color,
        activity: track.activity,
        isStartDot: true,
        bounds: [[p.lon, p.lat], [p.lon, p.lat]],
        featuresByMode: {},
        _currentMode: "trip",
    };
}


export function showHoverMarker(lat, lon) {
    state.map.getSource("tracks-hover-point").setData({
        type: "Feature",
        geometry: {type: "Point", coordinates: [lon, lat]}
    });
    state.map.setLayoutProperty("tracks-hover-point", "visibility", "visible");
}

export function clearMapHover() {
    if (state.map.getLayer("tracks-hover-point")) state.map.setLayoutProperty("tracks-hover-point", "visibility", "none");
}

// The map-side half of the Esplora-dati legend's click-to-highlight (see
// setLegendSelect/clearLegendSelect in chart.js): a white halo + colored
// overlay over just the segments matching the selected category.
export function setLegendSelectSegments(segments, color) {
    const features = segments.map(([a, b]) => ({
        type: "Feature",
        properties: {color},
        geometry: {type: "LineString", coordinates: [[a[1], a[0]], [b[1], b[0]]]},
    }));
    state.map.getSource("tracks-legend-select").setData({type: "FeatureCollection", features});
}

export function clearLegendSelectSegments() {
    state.map.getSource("tracks-legend-select").setData(emptyFeatureCollection());
}
