// ---- Map layers: track rendering, halos/dimming, markers, hover tooltip ----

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
import {
  ACTIVE_BASEMAPS,
  ACTIVE_OVERLAYS,
  getCustomMaptilerApiKey,
  setCustomMaptilerApiKey,
  SWITCHER_BUTTON_ICONS,
  terrainDemSource,
  TERRAIN_DEM_SOURCE_ID,
  TILES_CATEGORIES
} from "./map-layers-data.js";

// Hover tooltip: one shared absolutely-positioned DOM div reused for every
// track/marker hover, re-projected on every map move (see showHoverTooltip).
let hoverTooltipEl = null;
let hoverTooltipAnchor = null;  // {lat,lng} the tooltip is pinned to
let hoverTooltipOpts = null;    // {direction, offset, className, sticky} of the last show call
let hoverTooltipCloseTimer = null;
let hoverTooltipRemoveTimer = null;
let hoverTooltipFading = false;
let hoverTooltipOnLayer = false; // cursor is actually over the track/marker that opened it
// Pinned (non-hover) tooltip over the selected POI, see showPinnedTooltip.
let poiSignTooltipEl = null;
let poiSignTooltipAnchor = null;
let poiSignTooltipOpts = null;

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

// ---- MapLibre basemap/overlay descriptors ----
//
// Every catalog entry's `factory` (see js/map-layers-data.js) is
// `(id) => descriptor | Promise<descriptor>`, where `descriptor` is
// `{ sources, layers, sprite?, glyphs? }` -- a small fragment of a MapLibre
// style, keyed by the caller's own `id` so it can be added/removed as a
// unit without ever touching `map.setStyle()` (which would wipe every other
// source/layer -- tracks, halos, markers -- since it replaces the whole
// style document). See buildLayerSwitcher for how these get
// activated/torn down.

function slug(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-+|-+$)/g, "");
}

// initTrackLayers() (below) calls setMapLayerFloor() with the id of the
// bottom-most of our own layers ("tracks-halo") once the track layers
// exist -- every basemap/overlay layer added after that point is inserted
// *below* it instead of on top of the whole stack, so switching basemaps
// after tracks are loaded can't bury them. Before that (nothing else on the
// map yet), undefined just means "add at the top", which is equivalent
// since basemaps are the only layers that exist.
let mapLayerFloor = null;

function setMapLayerFloor(layerId) {
    mapLayerFloor = layerId;
}

// Single source of truth for the 3D-terrain toggle -- the headbar button
// (js/app.js) calls this instead of poking state.terrainActive/
// map.setTerrain() directly, and listens for the "terraintoggle" map event
// it fires to stay in sync.
export function setTerrainActive(map, active) {
    state.terrainActive = active;
    map.setTerrain(active ? {source: TERRAIN_DEM_SOURCE_ID, exaggeration: 1} : null);
    // 84 with real relief to tilt is worth it; capped lower (70) on the flat
    // map, where a steep tilt just looks like an empty, foreshortened wall.
    // setMaxPitch clamps any pitch already past the new ceiling on its own.
    map.setMaxPitch(active ? 82 : 75);
    // See TRACK_LINE_WIDTHS -- compensates for terrain's draped-line
    // thinning. Guarded per layer since this can run before initTrackLayers
    // (the initial call in initMap's mapReady.then, terrain off by default).
    for (const [layerId, width] of Object.entries(TRACK_LINE_WIDTHS)) {
        if (map.getLayer(layerId)) map.setPaintProperty(layerId, "line-width", active ? width * TERRAIN_LINE_WIDTH_FACTOR : width);
    }
    map.fire("terraintoggle", {active});
}

// Re-fetches the terrain-DEM source from scratch, against whichever
// MapTiler key is current (see map-layers-data.js's setCustomMaptilerApiKey)
// -- called right after a visitor saves their own key in the layer
// switcher's settings row, so it takes effect immediately instead of only on
// the next reload. setTerrain() has to be cleared before the source it
// points at can be removed (MapLibre throws otherwise), and re-applied
// after the replacement source is back in, so terrain visibly stays on
// throughout for anyone who had it active.
function reloadTerrainSource(map) {
    const wasActive = state.terrainActive;
    if (wasActive) map.setTerrain(null);
    if (map.getSource(TERRAIN_DEM_SOURCE_ID)) map.removeSource(TERRAIN_DEM_SOURCE_ID);
    map.addSource(TERRAIN_DEM_SOURCE_ID, terrainDemSource());
    if (wasActive) map.setTerrain({source: TERRAIN_DEM_SOURCE_ID, exaggeration: 1});
}

// A permanent, invisible sentinel layer marking the boundary between the
// basemap and the overlay stack -- background layers need no source, and at
// zero opacity paint nothing, so it's otherwise undetectable. Every basemap
// layer is inserted *below* it (`beforeId: BASEMAP_CEILING_ID`); every
// overlay layer is inserted *above* it, same as before, at `mapLayerFloor`
// (just below the track layers). Without this, both groups shared the same
// insertion point (mapLayerFloor) and simply stacked in activation order --
// fine as long as overlays were always turned on after the basemap was
// picked, but switching basemap *after* an overlay was already on would
// re-add the new basemap's layers on top of it (each addLayer call lands
// its layer just below whatever `beforeId` names, i.e. at the current top
// of that shared stack). Giving the two groups distinct, stable anchors
// keeps overlays above the basemap no matter which one is (re)activated
// more recently.
const BASEMAP_CEILING_ID = "layer-switcher-basemap-ceiling";
// Sits permanently below every basemap layer -- raster tiles that haven't
// loaded yet (e.g. while panning/zooming the globe) are transparent, which
// would otherwise let the #map background (space/milky-way image) show
// through in gaps. A plain opaque fill hides that until the real tile
// arrives.
const BASEMAP_GROUND_ID = "layer-switcher-basemap-ground";

async function addDescriptorToMap(map, desc, beforeId) {
    for (const [srcId, srcDef] of Object.entries(desc.sources || {})) {
        if (!map.getSource(srcId)) map.addSource(srcId, srcDef);
    }
    for (const layerDef of desc.layers || []) {
        if (!map.getLayer(layerDef.id)) map.addLayer(layerDef, beforeId || undefined);
    }
    // Map-wide, not per-layer -- fine here since only one vector basemap is
    // ever active at a time (see vectorStyleBasemap's comment above).
    if (desc.sprite) map.setSprite(desc.sprite);
    if (desc.glyphs) map.setGlyphs(desc.glyphs);
}

function removeDescriptorFromMap(map, desc) {
    // Layers referencing a source must go before the source itself.
    for (const layerDef of desc.layers || []) {
        if (map.getLayer(layerDef.id)) map.removeLayer(layerDef.id);
    }
    for (const srcId of Object.keys(desc.sources || {})) {
        if (map.getSource(srcId)) map.removeSource(srcId);
    }
}


// MapLibre's "load" event fires exactly once per Map instance, ever --
// unlike `isStyleLoaded()`, which can go true -> false -> true again as
// sources/tiles come and go (e.g. while a freshly added raster basemap is
// still fetching its first tiles). Two separate places used to each do
// their own "if already loaded, run now, else map.once('load', ...)"
// check (here, for the default basemap, and in initTrackLayers()) --
// whichever one's check happened to run while `isStyleLoaded()` was
// (momentarily, again) false, *after* "load" had already fired once and
// been consumed by the other one, would register a listener for an event
// that could now never come again, hanging forever. One shared promise,
// subscribed exactly once at the earliest possible point, removes the race.
let mapReady;

// Asymmetric map padding, bottom-heavy by however much of the map's own
// viewport the floating elevation card (#elevationPanel) currently covers
// -- read from its actual laid-out position rather than hardcoding
// --elevation-h/-collapsed, so centering stays correct whichever state
// it's in (and needs no update if that CSS ever changes). Falls back to a
// plain 30px if the card isn't there/laid out yet for some reason.
//
// Used two ways: as the map's *persistent* transform padding (see
// applyMapPadding/initMap below), which is what keeps the globe/map's own
// notion of "center" in the actually-visible area above the card rather
// than the raw canvas center (half hidden behind it) -- and as one-off
// fitBounds() padding (fitBoundsForTracks), which additionally needs it at
// the moment of framing a specific selection.
function mapPadding() {
    const wrap = document.getElementById("mapWrap");
    const panel = document.getElementById("elevationPanel");
    const wrapRect = wrap.getBoundingClientRect();
    const panelRect = panel?.getBoundingClientRect();
    const bottom = panelRect ? Math.max(30, Math.round(wrapRect.bottom - panelRect.top) + 12) : 30;
    return {top: 30, bottom, left: 30, right: 30};
}

// MapLibre's own fitBounds()/cameraForBounds() gets the *zoom* right for
// asymmetric padding (top !== bottom, our normal case with the elevation
// card only eating into the bottom) but not the *center*: verified by
// comparing the fitted center against `bounds.getCenter()` -- with symmetric
// padding they match almost exactly, but with our top:30/bottom:~270 split
// the fitted center's latitude drifts by a large fraction of the bbox's own
// height towards the smaller-padding side. Once the (correct) zoom is
// known, simply overriding the center with the bounds' own geographic
// center is what actually lands the fitted box in the middle of the space
// visible above the elevation card, at any zoom level.
//
// Computed via cameraForBounds() (read-only -- doesn't move the map) rather
// than fitBounds()-then-correct, specifically so the corrected center can be
// baked into the *animated* transition itself: fitBounds()-then-correct-on-
// moveend flies to the (wrong) fitBounds center first and only snaps to the
// right one at the very end, which reads as a visible last-frame jump.
function cameraForBoundsCorrected(map, bounds, padding) {
    // `padding` already fully determined the returned center/zoom -- passed
    // on to flyTo() too, it would shift the camera a second time on top of
    // that (fitBounds's own _fitInternal() strips it for the same reason).
    const {padding: _unused, ...camera} = map.cameraForBounds(bounds, {padding});
    return {...camera, center: bounds.getCenter()};
}

// Re-applies the padding above to the live map -- setPadding() shifts the
// view so whatever geographic point is currently "center" re-centers
// itself within the new padded box, which is exactly what's needed right
// after the elevation card's height changes (expanding/collapsing) so the
// globe/map stays centered in the space actually visible above it. Call
// after that card's own CSS height transition finishes, not before (its
// bounding rect mid-transition would give a stale/intermediate padding).
function applyMapPadding() {
    if (state.map) state.map.setPadding(mapPadding());
}
// `bounds`, when given (the real all-trips bbox, computed in app.js
// straight from the loaded trip data before this ever runs), becomes the
// map's *initial* camera directly via the constructor's own bounds/
// fitBoundsOptions -- unlike a later `map.fitBounds()` call (see
// fitBoundsForTracks), there's no previous camera state to ease/fly away
// from at construction time, so the map opens already framed on it with
// no visible gliding. Falls back to a fixed Alps-ish placeholder view
// only if no trips loaded at all.
export function initMap(bounds) {
    const map = new maplibregl.Map({
        container: "map",
        style: {version: 8, sources: {}, layers: []},
        maxPitch: 70,
        // Persistent transform padding (not just this construction's own
        // one-off fitBoundsOptions below) -- see mapPadding()/
        // applyMapPadding() for why: it's what keeps "center" meaning
        // "center of the visible area above the elevation card" for every
        // future camera operation too, not just this first frame.
        padding: mapPadding(),
        ...(bounds
            ? {bounds, fitBoundsOptions: {padding: mapPadding()}}
            : {center: [11, 46], zoom: 10}),
        attributionControl: false,
    });
    // Same fitBounds()-vs-asymmetric-padding center bug as fitBoundsForTracks
    // (see cameraForBoundsCorrected) -- the constructor's own `bounds`/
    // `fitBoundsOptions` gets the initial zoom right but not the center. No
    // animation is running yet at construction time (nothing's even
    // rendered), so correcting it with an instant jumpTo right after is
    // enough -- no visible jump to avoid.
    if (bounds) map.jumpTo({center: new maplibregl.LngLatBounds(bounds[0], bounds[1]).getCenter()});
    mapReady = new Promise((resolve) => {
        if (map.isStyleLoaded()) resolve();
        else map.once("load", resolve);
    });
    // Globe is the default projection -- see state.globeActive/toggleGlobe.
    // setProjection() throws ("Style is not done loading") if called before
    // the style is ready, same as addSource/addLayer -- gated on the same
    // mapReady promise as everything else here for that reason.
    mapReady.then(() => {
        map.setProjection({type: "globe"});
        // MapLibre's atmosphere glow is a directional, sun-lit rim
        // (physically-based scattering), not a uniform halo. Its lighting
        // direction comes from the style's `light.position` (radial,
        // azimuthal, polar), not the sky paint properties themselves --
        // azimuthal angle only, keeping the default radial/polar.
        map.setLight({position: [1.15, 262, 30]});
        map.setSky({
            "sky-color": "#03070f",
            "sky-horizon-blend": 1,
            "horizon-color": "#4fb8ff",
            "horizon-fog-blend": 1,
            "fog-color": "#a9dcff",
            "fog-ground-blend": 1,
            "atmosphere-blend": 0.35,
        });
        // Added once, up front, regardless of whether terrain starts on --
        // an unused raster-dem source fetches no tiles of its own (only
        // map.setTerrain()/a hillshade layer referencing it does), so this
        // costs nothing while terrain is off (see toggleTerrain in app.js).
        if (!map.getSource(TERRAIN_DEM_SOURCE_ID)) map.addSource(TERRAIN_DEM_SOURCE_ID, terrainDemSource());
        setTerrainActive(map, state.terrainActive);
    });
    // Top-right, stacked above the app's own recenter/layer-switcher stamp
    // buttons (css/map-markers.css's .map-recenter-btn/.layer-switcher,
    // pushed down to clear this native stack's height) -- top-left is kept
    // free for the floating breadcrumb pill (see #breadcrumb's
    // .map-breadcrumb styling).
    // Compass is split into its own NavigationControl (showZoom: false)
    // instead of sharing the zoom buttons' group -- still the real built-in
    // compass button underneath (drag-to-rotate + click-to-reset-north both
    // keep working), just reskinned as a bigger squircle badge, with no
    // dial ring/fill of its own -- just a small north-pointing tick plus a
    // bold cardinal-direction label (N/NE/E/.../NW). MapLibre rotates
    // .maplibregl-ctrl-icon itself every frame, so only the tick goes
    // inside it; the label is injected as a separate, non-rotating sibling
    // so it stays upright and readable the way a compass housing's face
    // does while only its needle turns -- its text is kept in sync with
    // the bearing below instead of being driven by the per-frame rotation.
    // See .map-compass-ctrl in css/map-markers.css.
    // Stacked compass, then zoom, then geolocate -- compass on top since
    // it's the one you reach for to get oriented before zooming/locating.
    map.addControl(new maplibregl.NavigationControl({showZoom: false, visualizePitch: false}));
    const compassButton = map.getContainer().querySelector(".maplibregl-ctrl-compass");
    const compassGroup = compassButton?.closest(".maplibregl-ctrl-group");
    const compassIcon = compassButton?.querySelector(".maplibregl-ctrl-icon");
    if (compassGroup) compassGroup.classList.add("map-compass-ctrl");
    if (compassButton && compassIcon) {
        const compassLabel = document.createElement("div");
        compassLabel.className = "map-compass-label";
        compassLabel.textContent = "N";
        compassButton.appendChild(compassLabel);
        compassIcon.innerHTML = `<div class="map-compass-needle"></div>`;
        const CARDINALS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
        const updateCompassLabel = () => {
            const bearing = ((map.getBearing() % 360) + 360) % 360;
            compassLabel.textContent = CARDINALS[Math.round(bearing / 45) % 8];
        };
        map.on("rotate", updateCompassLabel);
        updateCompassLabel();
        // Two-stage reset: `visualizePitch: false` above means the built-in
        // click handler only resets bearing (map.resetNorth()), not pitch --
        // one click un-rotates north without touching pitch, but once
        // bearing is already at north, the same click flattens the tilt too,
        // same two-stage feel as the vendor's own resetNorthPitch, just not
        // firing the pitch reset on the very first click. Bearing is read on
        // pointerdown (before the built-in click handler's resetNorth() ever
        // runs) rather than on click itself, since both listeners fire on
        // the same element/phase in registration order -- by the time ours
        // ran, the built-in one would already have kicked off its own
        // bearing-reset animation.
        let bearingBeforeReset = map.getBearing();
        compassButton.addEventListener("pointerdown", () => {
            bearingBeforeReset = map.getBearing();
        });
        compassButton.addEventListener("click", () => {
            if (Math.abs(bearingBeforeReset) < 0.01 && map.getPitch() !== 0) {
                map.easeTo({pitch: 0, duration: 300});
            }
        });
    }
    map.addControl(new maplibregl.NavigationControl({showCompass: false}));
    map.addControl(new maplibregl.GeolocateControl({positionOptions: {enableHighAccuracy: true}, trackUserLocation: true}));
    // Swap the zoom/geolocate buttons' default vendor glyphs (plain SVG
    // background-images, just recolored via the .maplibregl-ctrl-icon
    // sepia filter above) for the app's own Material Symbols set, same as
    // the compass needle above -- only the icon's innerHTML/CSS changes,
    // so the real built-in buttons (and their click handlers) underneath
    // are untouched.
    const zoomInIcon = map.getContainer().querySelector(".maplibregl-ctrl-zoom-in .maplibregl-ctrl-icon");
    const zoomOutIcon = map.getContainer().querySelector(".maplibregl-ctrl-zoom-out .maplibregl-ctrl-icon");
    const geolocateIcon = map.getContainer().querySelector(".maplibregl-ctrl-geolocate .maplibregl-ctrl-icon");
    if (zoomInIcon) zoomInIcon.innerHTML = icoHtml("add");
    if (zoomOutIcon) zoomOutIcon.innerHTML = icoHtml("remove");
    if (geolocateIcon) geolocateIcon.innerHTML = icoHtml("my_location");
    map.addControl(new maplibregl.ScaleControl({maxWidth: 120, unit: "metric"}), "bottom-right");
    map.addControl(new maplibregl.AttributionControl({compact: true}));
    // The compact attribution control (a <details> element) shows its text
    // -- collapsed vs. expanded is keyed off its "maplibregl-compact-show"
    // class, which CSS uses to override the "maplibregl-compact" class's own
    // display:none on the text -- but only adds that class once its
    // attribution content is actually known, which happens asynchronously
    // (on the first "styledata"/"sourcedata" tick after the basemap's source
    // is added, not at control-creation time), so there's no single moment
    // right here where removing it once would reliably stick. Watch for it
    // instead and strip it immediately whenever it appears on its own,
    // while leaving it alone when the user's own click on the info-pill
    // button (MapLibre's built-in toggle) is what added it.
    const attrib = map.getContainer().querySelector(".maplibregl-ctrl-attrib");
    if (attrib) {
        let userToggling = false;
        attrib.querySelector(".maplibregl-ctrl-attrib-button")?.addEventListener("pointerdown", () => {
            userToggling = true;
        });
        new MutationObserver(() => {
            if (!userToggling && attrib.classList.contains("maplibregl-compact-show")) {
                attrib.classList.remove("maplibregl-compact-show");
            }
            userToggling = false;
        }).observe(attrib, {attributes: true, attributeFilter: ["class"]});
    }
    buildLayerSwitcher(map, ACTIVE_BASEMAPS, ACTIVE_OVERLAYS, "Esri Satellite");
    // Unlike Leaflet, MapLibre's WebGL canvas measures its container's size
    // once (at construction, and again on `window.resize`) and caches it for
    // every project()/unproject() call -- if #map's *actual* laid-out size
    // (via the app's CSS grid) settles to something different after that,
    // without a `window.resize` event ever firing (e.g. webfonts loading,
    // the sidebar's own layout settling, or just the container not being at
    // its final size yet on the very first synchronous frame), the canvas
    // itself still stretches to fill it via plain CSS (so tiles/tracks look
    // fine, drawn consistently within that stretched, if internally stale,
    // frame) but any DOM marker positioned via map.project() is computed
    // against the *stale* size -- producing exactly this kind of dramatic,
    // uniform-looking mispositioning for markers alone. A ResizeObserver
    // catches every such settle, not just the one at construction time.
    // The extra jumpTo (a no-op camera nudge back to its own current
    // center) forces every already-created Marker's own "move" listener to
    // fire and recompute its position against the now-correct size -- not
    // just future ones -- rather than relying on resize() itself to be
    // documented/guaranteed to trigger that on its own.
    new ResizeObserver(() => {
        map.resize();
        map.jumpTo({center: map.getCenter()});
    }).observe(document.getElementById("map"));
    // Keeps the map's persistent padding (see mapPadding()/applyMapPadding)
    // in step with the elevation card's own size -- fires continuously
    // through its expand/collapse CSS transition (smoothly re-centering as
    // it goes) as well as on any plain window resize, so there's no separate
    // one-off call needed at either of those call sites.
    new ResizeObserver(applyMapPadding).observe(document.getElementById("elevationPanel"));
    state.map = map;
    return map;
}


// One "Mappe" stamp button revealing a single flyout panel (hover on
// desktop, tap-to-toggle via the "open" class on touch) with four stacked
// sections: a fixed-category quick-pick row (TILES_CATEGORIES from
// map-layers-data.js, each clicking straight to a hand-picked default
// basemap and filtering the two lists below to it), the basemap radio list
// ("Mappe"), the overlay checkbox list ("Overlay"), and the relocated
// track/waypoint/POI/photo/globe visibility toggles ("Visualizzazione",
// moved here from the topbar -- see index.html's #topbarToggles). Built as
// a plain DOM node appended to #mapWrap rather than a Leaflet control --
// same approach as .map-recenter-btn (see css/map-markers.css), which
// already sits outside Leaflet's own control container with no z-index/
// positioning conflict against the zoom control that stays top-left.
function buildLayerSwitcher(map, basemapCatalog, overlayCatalog, defaultBase) {
    const root = document.createElement("div");
    root.className = "layer-switcher";

    const group = document.createElement("div");
    group.className = "layer-switcher-group";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "layer-switcher-btn";
    btn.title = "Mappe e livelli";
    btn.setAttribute("aria-label", "Mappe e livelli");
    btn.innerHTML = icoHtml(SWITCHER_BUTTON_ICONS.base);
    const panel = document.createElement("div");
    panel.className = "layer-switcher-panel ls-panel";

    const closeAll = () => group.classList.remove("open");
    btn.addEventListener("click", () => group.classList.toggle("open"));

    // Same icon-grouped sort as before (still relevant within "Tutti"/
    // "Altro", where several icons mix together; within any of the 6 named
    // categories every entry already shares one icon, so this just falls
    // back to a plain alphabetical sort).
    function sortEntries(entries) {
        const iconCounts = {};
        const iconFirstNames = {};
        for (const [name, entry] of entries) {
            iconCounts[entry.icon] = (iconCounts[entry.icon] || 0) + 1;
            if (!iconFirstNames[entry.icon] || name < iconFirstNames[entry.icon]) iconFirstNames[entry.icon] = name;
        }
        return [...entries].sort(([nameA, a], [nameB, b]) => {
            const countA = iconCounts[a.icon], countB = iconCounts[b.icon];
            if (countA !== countB) return countB - countA;
            if (a.icon !== b.icon) return iconFirstNames[a.icon].localeCompare(iconFirstNames[b.icon]);
            const hasRegionA = !!a.region, hasRegionB = !!b.region;
            if (hasRegionA !== hasRegionB) return hasRegionA ? 1 : -1;
            return nameA.localeCompare(nameB);
        });
    }

    function buildRow(name, entry, isActive, onPick) {
        const row = document.createElement("div");
        row.className = "layer-switcher-row";
        if (isActive) row.classList.add("selected");
        row.dataset.name = name;
        if (entry.description) row.title = entry.description;
        const iconSpan = document.createElement("span");
        iconSpan.className = "layer-switcher-row-icon";
        iconSpan.innerHTML = icoHtml(entry.icon);
        const label = document.createElement("span");
        label.className = "layer-switcher-row-label";
        label.textContent = name;
        row.append(iconSpan, label);
        if (entry.region) {
            const flagImg = document.createElement("img");
            flagImg.className = "layer-switcher-row-flag";
            flagImg.src = `res/flags/4x3/${entry.region}.svg`;
            flagImg.alt = entry.region;
            row.appendChild(flagImg);
        }
        if (entry.needsApiKey) {
            const keyIcon = document.createElement("span");
            keyIcon.className = "layer-switcher-row-keyicon";
            keyIcon.title = "Richiede una chiave API";
            keyIcon.innerHTML = icoHtml("spa");
            row.appendChild(keyIcon);
        }
        row.addEventListener("click", (e) => {
            e.stopPropagation();
            Promise.resolve(onPick(name)).catch(err => console.error(`layer switch failed (${name})`, err));
        });
        return row;
    }

    // --- Visualizzazione ---
    const vizHeading = document.createElement("div");
    vizHeading.className = "layer-switcher-title";
    vizHeading.textContent = "Visualizzazione";
    const vizRow = document.getElementById("topbarToggles");
    vizRow.removeAttribute("hidden");
    panel.append(vizHeading, vizRow);

    // --- Mappe (basemap, radio) ---
    const mapHeading = document.createElement("div");
    mapHeading.className = "layer-switcher-title";
    mapHeading.textContent = "Mappe";
    panel.append(mapHeading);

    // --- category quick-pick row ("(Carousel)" in res/original/ui.svg --
    // horizontally scrollable since 7 icons+labels don't always fit) ---
    const catRow = document.createElement("div");
    catRow.className = "ls-categories";
    // Always exactly one category active -- the Mappe/Overlay lists below
    // only ever show that category's entries, never the full unfiltered
    // catalog, so there's no "off" state to click back to.
    let selectedCategory = null;
    const catButtons = new Map();
    function makeCatButton(name, icon) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ls-cat-btn";
        b.innerHTML = `${icoHtml(icon)}<span class="ls-cat-label">${name}</span>`;
        b.addEventListener("click", () => selectCategory(name));
        catButtons.set(name, b);
        catRow.appendChild(b);
    }
    Object.entries(TILES_CATEGORIES).forEach(([cat, {icon}]) => makeCatButton(cat, icon));
    panel.appendChild(catRow);

    const baseList = document.createElement("div");
    baseList.className = "layer-switcher-list";
    panel.append(baseList);


    // --- Overlays (checkbox, 2-col) ---
    const ovHeading = document.createElement("div");
    ovHeading.className = "layer-switcher-title";
    ovHeading.textContent = "Overlay";
    const ovList = document.createElement("div");
    ovList.className = "ls-overlay-grid";
    panel.append(ovHeading, ovList);

    // --- Impostazioni (MapTiler key override) ---
    // The terrain-RGB DEM (see map-layers-data.js's terrainDemSource) ships
    // with one shared, rate-limited MapTiler key -- letting a visitor paste
    // in their own free-tier key here means their own 3D-terrain usage
    // draws from their own quota instead of the shared one.
    const settingsHeading = document.createElement("div");
    settingsHeading.className = "layer-switcher-title";
    settingsHeading.textContent = "Impostazioni";
    const settingsRow = document.createElement("div");
    settingsRow.className = "ls-settings-row";
    const keyLabel = document.createElement("label");
    keyLabel.className = "ls-settings-label";
    keyLabel.htmlFor = "ls-maptiler-key";
    keyLabel.textContent = "Chiave API MapTiler (rilievo 3D)";
    const keyInput = document.createElement("input");
    keyInput.type = "text";
    keyInput.id = "ls-maptiler-key";
    keyInput.className = "ls-settings-input";
    keyInput.placeholder = "Usa la chiave predefinita condivisa";
    keyInput.value = getCustomMaptilerApiKey();
    keyInput.addEventListener("click", (e) => e.stopPropagation());
    keyInput.addEventListener("change", () => {
        setCustomMaptilerApiKey(keyInput.value);
        reloadTerrainSource(map);
    });
    settingsRow.append(keyLabel, keyInput);
    panel.append(settingsHeading, settingsRow);

    // Each basemap/overlay factory is called lazily, only once actually
    // picked (unlike the old eager `BASEMAPS[name]()` for all ~30 entries up
    // front) -- its returned/resolved descriptor is kept here just long
    // enough to remove exactly what was added, by id, on the next switch.
    let activeBaseName = null;
    let activeBaseDesc = null;
    const activateBasemap = async (name) => {
        const desc = await basemapCatalog[name].factory(slug(`bm-${name}`));
        const outgoingDesc = activeBaseDesc;
        // Add the new basemap's layers *before* removing the outgoing one --
        // addDescriptorToMap always inserts just below BASEMAP_CEILING_ID, so
        // the new layers land on top of the still-visible old ones instead of
        // leaving a gap. Only swap the old ones out once the new tiles have
        // actually finished loading (`idle`), so the old basemap keeps
        // covering the globe the whole time the new one is still fetching --
        // otherwise the earth flashes empty/background-colored mid-switch.
        await addDescriptorToMap(map, desc, BASEMAP_CEILING_ID);
        activeBaseName = name;
        activeBaseDesc = desc;
        renderLists();
        if (outgoingDesc) {
            await new Promise((resolve) => map.once("idle", resolve));
            removeDescriptorFromMap(map, outgoingDesc);
        }
    };

    const activeOverlayDescs = new Map();
    const activateOverlay = async (name) => {
        const desc = await overlayCatalog[name].factory(slug(`ov-${name}`));
        await addDescriptorToMap(map, desc, mapLayerFloor || undefined);
        activeOverlayDescs.set(name, desc);
        renderLists();
    };
    const deactivateOverlay = (name) => {
        const desc = activeOverlayDescs.get(name);
        if (desc) removeDescriptorFromMap(map, desc);
        activeOverlayDescs.delete(name);
        renderLists();
    };

    function renderLists() {
        const baseEntries = sortEntries(Object.entries(basemapCatalog).filter(([, e]) => e.category === selectedCategory));
        baseList.innerHTML = "";
        baseEntries.forEach(([name, entry]) => {
            baseList.appendChild(buildRow(name, entry, name === activeBaseName, (n) => {
                if (n === activeBaseName) return;
                return activateBasemap(n);
            }));
        });

        const overlayEntries = sortEntries(Object.entries(overlayCatalog));
        ovList.innerHTML = "";
        overlayEntries.forEach(([name, entry]) => {
            ovList.appendChild(buildRow(name, entry, activeOverlayDescs.has(name), (n) => {
                return activeOverlayDescs.has(n) ? deactivateOverlay(n) : activateOverlay(n);
            }));
        });
    }

    function selectCategory(cat) {
        selectedCategory = cat;
        catButtons.forEach((b, name) => b.classList.toggle("active", name === cat));
        renderLists();
        if (cat) {
            const defaultName = Object.entries(basemapCatalog).find(([name, e]) => e.category === cat && e.defaultPick)?.[0];
            if (defaultName && defaultName !== activeBaseName) {
                activateBasemap(defaultName).catch(err => console.error("category default basemap failed", err));
            }
        }
    }
    // Just marks the initial category active -- doesn't go through
    // selectCategory itself, since that would also try to activateBasemap()
    // before the map's style/ceiling sentinel exist yet (see the mapReady
    // chain below, which activates `defaultBase` once they do and calls
    // renderLists() itself once that's done).
    selectedCategory = basemapCatalog[defaultBase]?.category || Object.keys(TILES_CATEGORIES)[0];
    catButtons.get(selectedCategory)?.classList.add("active");

    group.append(btn, panel);
    root.appendChild(group);
    // Only clicking (not hovering) sets the "open" class -- so it needs its
    // own outside-click dismissal, matching how a click anywhere else in the
    // app closes other flyouts/menus.
    document.addEventListener("click", (e) => {
        if (!root.contains(e.target)) closeAll();
    });

    document.getElementById("mapWrap").appendChild(root);

    // addSource/addLayer throw if the map's own (initially empty) style
    // hasn't finished its own async setup yet -- see the shared `mapReady`
    // promise (initMap) for why this doesn't do its own isStyleLoaded()/
    // once("load") check. The ceiling sentinel (see BASEMAP_CEILING_ID) has
    // to exist before the very first basemap is added, since that add is
    // what anchors below it.
    mapReady.then(() => {
        if (!map.getLayer(BASEMAP_GROUND_ID)) {
            map.addLayer({id: BASEMAP_GROUND_ID, type: "background", paint: {"background-color": "#2b2f36"}});
        }
        if (!map.getLayer(BASEMAP_CEILING_ID)) {
            map.addLayer({id: BASEMAP_CEILING_ID, type: "background", paint: {"background-opacity": 0}}, mapLayerFloor || undefined);
        }
        return activateBasemap(defaultBase);
    }).catch(err => console.error("initial basemap load failed", err));
}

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
// terrain is on (see setTerrainActive) -- MapLibre drapes GeoJSON line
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
    // Awaits the same shared `mapReady` promise buildLayerSwitcher's default-
    // basemap activation does, rather than its own isStyleLoaded()/
    // once("load") check -- see initMap for why a second independent check
    // here was a race.
    return mapReady.then(() => buildTrackLayers(state.map));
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

    rebuildColorSource();
    setupTrackEventHandlers(map);
    // The hover tooltip is a plain absolutely-positioned DOM div (see
    // showHoverTooltip), not a MapLibre Marker/Popup that repositions itself
    // automatically -- without this it would visually drift off its anchor
    // point during any pan/zoom/rotate that happens while it's shown (e.g.
    // scroll-zooming with the cursor still resting on a track).
    map.on("move", () => {
        if (hoverTooltipEl && hoverTooltipAnchor && !hoverTooltipFading) {
            positionHoverTooltip(hoverTooltipAnchor, hoverTooltipOpts || {});
        }
        if (poiSignTooltipEl && poiSignTooltipAnchor) {
            positionTooltipEl(poiSignTooltipEl, poiSignTooltipAnchor, poiSignTooltipOpts || {});
        }
    });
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

// Markers (POI dots, trip start/end, per-day activity signs) don't respect
// DOM/add order for stacking the way SVG paths do -- bringToFront doesn't
// work on them -- so their relative order is instead forced with a big
// enough zIndexOffset per rank, overriding Leaflet's own latitude-based
// auto z-index. `rank` follows the same "oldest wins" convention as
// tripTrackDrawOrder: 0 = bottom-most, higher = further to the front.
// Every trip's markers additionally sit in their own reserved band of the
// range, ordered by trip._buildIndex, so newer trips' markers always beat
// older trips' -- the same "newest trip on top" rule tracks/casings get
// for free from their add order.
const MARKER_TRIP_RANK_UNIT = 1e8;
const MARKER_TIER_RANK_UNIT = 1e6;
const MARKER_ITEM_RANK_UNIT = 1;

// Marker tiers, highest-first: day-start/end signs always sit above POI
// signs, which always sit above photo thumbnails/flags, regardless of any
// of their own dayRank/poiRank/photo-rank -- this ordering wins independent
// of (and on top of) each item's own rank within the per-trip band below.
export const MARKER_TIER_PHOTO = 0;
export const MARKER_TIER_POI = 1;
export const MARKER_TIER_START = 2;

// Pure rank math -- callers apply the result themselves via
// `marker.getElement().style.zIndex = String(offset)` (there's no
// `zIndexOffset` marker option on `maplibregl.Marker`, unlike Leaflet's).
export function markerZIndexOffset(trip, rank, tier) {
    return trip._buildIndex * MARKER_TRIP_RANK_UNIT + tier * MARKER_TIER_RANK_UNIT + rank * MARKER_ITEM_RANK_UNIT;
}

// A track's rank among its own trip's days -- day 1 (oldest) ranks highest
// (front-most).
export function dayRank(trip, trackIndex) {
    return trip.tracks.length - 1 - trackIndex;
}

// Same idea as dayRank, but for a trip's POIs (which aren't tied to one
// particular day) -- ranked by their own order in trip.pois, assumed
// chronological like everything else here.
export function poiRank(trip, poiIndex) {
    return trip.pois.length - 1 - poiIndex;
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

// Builds the plain DOM element a MapLibre `maplibregl.Marker` needs,
// replacing Leaflet's `L.divIcon` -- `iconAnchor` (the point of the icon
// that lands on the marker's own lngLat, same convention Leaflet used) is
// applied as a Marker `offset` paired with `anchor:"top-left"` by every
// call site below and in clusters.js; `iconSize` is set as an explicit
// inline width/height since MapLibre, unlike `L.divIcon`, doesn't size the
// element for you.
export function buildMarkerIcon({className, html, iconSize, iconAnchor}) {
    const element = document.createElement("div");
    element.className = className;
    element.innerHTML = html;
    element.style.width = `${iconSize[0]}px`;
    element.style.height = `${iconSize[1]}px`;
    return {element, offset: [-iconAnchor[0], -iconAnchor[1]]};
}

// One icon per POI, created once and never swapped: rebuilding a marker's
// element on every change can desync hover listeners from the new node and
// leave a pin stuck open. Instead both the resting dot and the full
// signpost pin are always in the DOM, and a "highlighted" CSS class on the
// (stable) icon element -- set when opened -- decides which one is visible.
export function poiMarkerIcon(poi, color) {
    const glyph = poiIconHtml(poi);
    return buildMarkerIcon({
        className: "poi-marker",
        html: `
      <div style="--poi-color: ${color}">
        <div class="poi-marker-dot"><span class="poi-dot-glyph">${glyph}</span></div>
        <div class="poi-divicon">
          <div class="poi-divicon-outer"></div>
          <div class="poi-divicon-inner"></div>
          <span class="poi-glyph">${glyph}</span>
        </div>
      </div>
    `,
        iconSize: [42, 48],
        iconAnchor: [21, 48],
    });
}

// Builds the divIcon for a trip/day marker, shown (like POIs) only while
// its trip is the selected one, with the full light-fill/colored-stroke
// treatment. `shape` is "triangle" (the trip's own first day only -- an
// equilateral triangle, apex pointing at that day's destination), "square"
// (every other day's start, with the day's cardinal number inside -- a
// rounded square with one sharp corner pointing the same way), or "ring"
// (trip end -- a double-stroke orienteering-style control circle, no
// number/direction). Hovering a triangle/square further turns it into a
// compass -- rim ticks plus a rotating triangle pointer, the same look as
// the map's own top-right compass control -- pointing the same direction
// as its own permanent shape, see .trip-marker-needle/-compass-dial in
// CSS. `bearing` sets the fixed heading via a plain rotate; the wobble on
// hover (.trip-marker-needle-wobble in CSS, a damped-oscillation keyframe
// animation) is a separate nested rotation so it adds on top of that
// heading instead of overriding it. `roundTrip` swaps the fixed heading
// for a slow, indefinite spin (see .trip-marker-needle-spin in CSS) --
// there's no destination bearing to point at, so the pointer keeps turning
// instead of pointing anywhere.
function compassNeedleHtml(bearing, roundTrip) {
    const rotateClass = roundTrip ? " trip-marker-needle-spin" : "";
    const rotateStyle = roundTrip ? "" : ` style="transform: rotate(${bearing}deg);"`;
    return `<div class="trip-marker-needle-rotate${rotateClass}"${rotateStyle}>
    <div class="trip-marker-needle-wobble">
      <div class="trip-marker-needle-triangle"></div>
    </div>
    </div>`;
}

export function tripMarkerIcon(shape, color, {dayNumber, bearing, roundTrip, poi} = {}) {
    const size = 36;
    const half = size / 2;
    const shapeClass = shape === "ring" ? "trip-marker-ring"
        : shape === "triangle" ? "trip-marker-triangle" : "trip-marker-square";
    let inner;
    if (shape === "ring") {
        inner = `<div class="trip-marker-ring-core"></div>`;
    } else if (shape === "triangle") {
        // No day-number label -- the trip start is always day 1, so instead
        // its apex (the direction point) gets a small colored triangle of its
        // own to draw the eye there -- unless it's a round trip, where there's
        // no destination for the apex to point at, so that dot is dropped and
        // the shape is left unrotated.
        const triangleStyle = roundTrip ? "" : ` style="transform: rotate(${bearing}deg);"`;
        const tip = roundTrip ? "" : `<div class="trip-marker-triangle-tip"></div>`;
        inner = `<div class="trip-marker-triangle-rotate"${triangleStyle}>
      <div class="trip-marker-triangle-shape trip-marker-triangle-outer"></div>
      <div class="trip-marker-triangle-shape trip-marker-triangle-inner"></div>
      ${tip}
      </div>
      <div class="trip-marker-compass">
      <div class="trip-marker-compass-dial"></div>
      ${compassNeedleHtml(bearing, roundTrip)}
      </div>`;
    } else {
        // Sharp corner sits at 225deg (down-left) before any rotation, so
        // +135deg brings it to due north -- the extra +bearing then swings it
        // to point at the day's destination, same convention as the triangle.
        // A round trip has no destination to point the corner at, so it's
        // rendered as a plain, unrotated rounded square instead (no notch).
        const squareStyle = roundTrip ? "" : ` style="transform: rotate(${bearing + 135}deg);"`;
        const squareOuterStyle = roundTrip ? ` style="border-radius: 50%;"` : "";
        const squareInnerStyle = roundTrip ? ` style="border-radius: 50%;"` : "";
        inner = `<div class="trip-marker-square-rotate"${squareStyle}>
      <div class="trip-marker-square-shape trip-marker-square-outer"${squareOuterStyle}></div>
      <div class="trip-marker-square-shape trip-marker-square-inner"${squareInnerStyle}></div>
      </div>
      <div class="trip-marker-compass">
      <div class="trip-marker-compass-dial"></div>
      ${compassNeedleHtml(bearing, roundTrip)}
      </div>
      <div class="trip-marker-label">${dayNumber}</div>`;
    }
    // A start/day marker that also absorbed a POI (see clusterIcon in
    // clusters.js) gets a small solid-fill badge on its corner, in the same
    // filled style as the plain POI dot, so the POI doesn't just vanish once
    // it's sharing a slot with a day-start shape.
    const poiBadge = poi ? `<div class="trip-marker-poi-badge">${poiIconHtml(poi)}</div>` : "";
    return buildMarkerIcon({
        // Hover/click listeners live on this outer icon element (fixed at
        // iconSize, never transformed) rather than on the inner
        // `.trip-marker-triangle`/`.trip-marker-square`/`.trip-marker-ring`
        // div it wraps -- see the CSS ":hover" rules keyed off
        // "trip-marker-hit" for why that separation matters.
        className: "trip-marker-hit",
        html: `<div class="trip-marker ${shapeClass}" style="--marker-color:${color}">${inner}${poiBadge}</div>`,
        iconSize: [size, size],
        iconAnchor: [half, half],
    });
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
export function trackTooltipOpts(offsetY, sticky) {
    const opts = {direction: "top", offset: [0, offsetY], className: "trip-marker-tooltip-wrap"};
    if (sticky) opts.sticky = true;
    return opts;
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
export function beginTrackHover(latlng, tooltipHtml, tooltipOpts, {trackId, tripId} = {}) {
    if (trackId) showTrackHoverHighlight(trackId);
    else if (tripId) showTripHoverHighlight(tripId);
    hoverTooltipOnLayer = true;
    showHoverTooltip(latlng, tooltipHtml, tooltipOpts);
}

export function endTrackHover() {
    clearTrackHoverHighlight();
    hoverTooltipOnLayer = false;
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
            const tooltipOpts = trackTooltipOpts(-10, true);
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

// Every trip/track/marker hover tooltip on the map shares this single
// absolutely-positioned DOM div instead of each layer binding its own --
// with dozens of colored track segments all bound separately, moving the
// mouse across segment boundaries could leave the previous segment's
// tooltip fading out while the next one fades in, showing a visible
// ghost/trace. Reusing one instance and just repositioning + rewriting its
// content sidesteps that. Positioned via map.project() rather than a
// MapLibre Popup, which isn't designed for this high-frequency a
// reposition; styled via .map-hover-tooltip in css/map-markers.css.
const HOVER_TOOLTIP_CLOSE_DELAY_MS = 100;
const HOVER_TOOLTIP_FADE_MS = 100;

function clearHoverTooltipTimers() {
    if (hoverTooltipCloseTimer) {
        clearTimeout(hoverTooltipCloseTimer);
        hoverTooltipCloseTimer = null;
    }
    if (hoverTooltipRemoveTimer) {
        clearTimeout(hoverTooltipRemoveTimer);
        hoverTooltipRemoveTimer = null;
    }
}

function ensureHoverTooltipEl() {
    if (!hoverTooltipEl) {
        const el = document.createElement("div");
        el.className = "map-hover-tooltip";
        document.getElementById("mapWrap").appendChild(el);
        hoverTooltipEl = el;
    }
    return hoverTooltipEl;
}

// Shared by the transient hover tooltip above and the pinned POI-signpost
// tooltip below (see showPinnedTooltip) -- both are plain absolutely
// positioned divs anchored to a map lngLat via the same math, just with
// different show/hide lifecycles, so this is the one place that math lives.
function positionTooltipEl(el, latlng, opts) {
    if (!state.map) return;
    const p = state.map.project([latlng.lng, latlng.lat]);
    const offset = (opts && opts.offset) || [0, 0];
    el.style.left = `${p.x}px`;
    el.style.top = `${p.y}px`;
    // Approximates Leaflet's direction:"top" (every call site in this app
    // uses "top") -- anchors the box's bottom-center at the point, nudged by
    // the caller's own offset.
    el.style.transform = `translate(calc(-50% + ${offset[0]}px), calc(-100% + ${offset[1]}px))`;
}

function positionHoverTooltip(latlng, opts) {
    if (hoverTooltipEl) positionTooltipEl(hoverTooltipEl, latlng, opts);
}

export function showHoverTooltip(latlng, html, opts) {
    return; // temporarily disabled
    // Cancel any pending close/fade from a moment ago -- e.g. crossing straight
    // from one track segment into the next shouldn't restart the tooltip.
    clearHoverTooltipTimers();
    hoverTooltipAnchor = latlng;
    hoverTooltipOpts = opts;
    const el = ensureHoverTooltipEl();
    el.className = `map-hover-tooltip ${opts.className || ""}`;
    el.innerHTML = html;
    el.style.display = "block";
    el.style.opacity = "1";
    positionHoverTooltip(latlng, opts);
    hoverTooltipFading = false;
}

export function moveHoverTooltip(latlng) {
    // Once the fade-out has started the tooltip is on its way out, so it
    // should hold still rather than hop to wherever the mouse ends up next.
    // Reuses the offset/direction from the last showHoverTooltip() call --
    // otherwise every mousemove would snap the box back to a zero offset,
    // only ever showing the real -10px-above-cursor placement on the very
    // first mouseover.
    if (hoverTooltipEl && !hoverTooltipFading) {
        hoverTooltipAnchor = latlng;
        positionHoverTooltip(latlng, hoverTooltipOpts || {});
    }
}

function hideHoverTooltip() {
    if (!hoverTooltipEl) return;
    clearHoverTooltipTimers();
    hoverTooltipCloseTimer = setTimeout(() => {
        hoverTooltipFading = true;
        hoverTooltipEl.style.opacity = "0";
        hoverTooltipRemoveTimer = setTimeout(() => {
            hoverTooltipEl.style.display = "none";
        }, HOVER_TOOLTIP_FADE_MS);
    }, HOVER_TOOLTIP_CLOSE_DELAY_MS);
}

// The pinned POI-signpost tooltip (see showPoiSignTooltip in poi.js) --
// same absolutely-positioned-div mechanism as the transient hover tooltip
// above, but its own separate element/state so both can be shown at once
// (e.g. a signpost pinned open while hovering an unrelated track
// elsewhere) and with no fade/auto-hide lifecycle: it only ever closes via
// an explicit hidePinnedTooltip() call (showMilestone/closePoi), matching
// the old Leaflet tooltip's `permanent: true`.
function ensurePinnedTooltipEl() {
    if (!poiSignTooltipEl) {
        const el = document.createElement("div");
        el.className = "map-hover-tooltip";
        document.getElementById("mapWrap").appendChild(el);
        poiSignTooltipEl = el;
    }
    return poiSignTooltipEl;
}

export function showPinnedTooltip(latlng, html, opts) {
    poiSignTooltipAnchor = latlng;
    poiSignTooltipOpts = opts;
    const el = ensurePinnedTooltipEl();
    el.className = `map-hover-tooltip ${opts.className || ""}`;
    el.innerHTML = html;
    el.style.display = "block";
    el.style.opacity = "1";
    positionTooltipEl(el, latlng, opts);
}

export function hidePinnedTooltip() {
    if (!poiSignTooltipEl) return;
    poiSignTooltipEl.style.display = "none";
    poiSignTooltipAnchor = null;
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
