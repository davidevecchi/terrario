// ---- Map engine: MapLibre map, basemap/overlay stack, layer switcher, terrain ----
//
// Shared by every app in the monorepo. An app calls initMap(container, opts)
// once, then adds its own layers on top and calls setMapLayerFloor() with the
// id of its bottom-most layer so basemaps/overlays always stay below it.
// The map fires "terraintoggle" ({active}) whenever 3D terrain is switched.
// It fires "basemapchange" once a newly picked basemap's layers are on the map.

import {icoHtml} from "./icons.js";
import {setLang, t, tr} from "./i18n.js";
import {ACTIVE_BASEMAPS, ACTIVE_OVERLAYS, SWITCHER_BUTTON_ICONS, TILES_CATEGORIES} from "./catalog.js";
import {
    configureDem,
    demCoverage,
    demSourceList,
    getCustomDemSources,
    getCustomMaptilerApiKey,
    resolveDemLink,
    setCustomDemSources,
    setCustomMaptilerApiKey,
    terrainDemSource,
    setTerrainServerTiles,
    terrainScheme,
    currentTerrainTiles,
    TERRAIN_DEM_SOURCE_ID,
} from "./dem.js";

// The one map this engine drives, plus its two view toggles.
let engineMap = null;
let terrainActive = false;
// Optional 3D surfaces (initMap's terrainModes: [{label, tiles, maxzoom?}], tiles as for
// setTerrainServer, null = the shared DEM): the 3D button then cycles off ->
// each mode -> off, the first mode being the default. terrainMode: the index.
let TERRAIN_MODES = null;
let terrainMode = 0;
let globeActive = true;
export const getMap = () => engineMap;
export const isTerrainActive = () => terrainActive;

// Two shared Popups: the transient hover tooltip and the pinned one (e.g.
// sterrario's POI signpost; see showHoverTooltip/showPinnedTooltip).
// Created lazily.
let hoverPopup = null;
let pinnedPopup = null;

// ---- MapLibre basemap/overlay descriptors ----
//
// Every catalog entry's `factory` (see catalog.js) is
// `(id) => descriptor | Promise<descriptor>`, where `descriptor` is
// `{ sources, layers, sprite?, glyphs? }` -- a small fragment of a MapLibre
// style, keyed by the caller's own `id` so it can be added/removed as a
// unit without ever touching `map.setStyle()` (which would wipe every other
// source/layer -- the app's own tracks, markers, etc. -- since it replaces the whole
// style document). See buildLayerSwitcher for how these get
// activated/torn down.

function slug(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-+|-+$)/g, "");
}

// The app calls setMapLayerFloor() with the id of the bottom-most of its own
// layers (sterrario: "tracks-halo") once they exist -- every basemap/overlay
// layer added after that point is inserted *below* it instead of on top of
// the whole stack, so switching basemaps after the app's layers are loaded
// can't bury them. Before that (nothing else on the map yet), undefined just
// means "add at the top", which is equivalent since basemaps are the only
// layers that exist.
let mapLayerFloor = null;

export function setMapLayerFloor(layerId) {
    mapLayerFloor = layerId;
}

// Single source of truth for the 3D-terrain toggle -- the switcher's button
// calls this instead of map.setTerrain() directly, and apps listen for the
// "terraintoggle" map event it fires (e.g. to widen their draped lines).
export function setTerrainActive(map, active) {
    terrainActive = active;
    map.setTerrain(active ? {source: TERRAIN_DEM_SOURCE_ID, exaggeration: 1} : null);
    // 84 with real relief to tilt is worth it; capped lower (70) on the flat
    // map, where a steep tilt just looks like an empty, foreshortened wall.
    // setMaxPitch clamps any pitch already past the new ceiling on its own.
    map.setMaxPitch(active ? 82 : 75);
    map.fire("terraintoggle", {active});
}

// Points the 3D terrain at another demServer URL template (or back to the
// demServer itself with null) -- e.g. a surface model with tree tops and roofs.
// Only the terrain mesh switches: slope, contours, shadows and demHeights()
// callers keep the shared DEM. The terrain tiles are fetched again.
export function setTerrainServer(map, tiles, maxzoom = null) {
    if (tiles === currentTerrainTiles()) return;
    setTerrainServerTiles(tiles, maxzoom);
    // setTiles() alone does not refresh the terrain mesh: rebuild the source.
    if (map.getSource(TERRAIN_DEM_SOURCE_ID)) reloadTerrainSource(map);
}

// Re-fetches the terrain-DEM source from scratch, against whichever
// MapTiler key is current (see dem.js's setCustomMaptilerApiKey)
// -- called right after a visitor saves their own key in the layer
// switcher's settings row, so it takes effect immediately instead of only on
// the next reload. setTerrain() has to be cleared before the source it
// points at can be removed (MapLibre throws otherwise), and re-applied
// after the replacement source is back in, so terrain visibly stays on
// throughout for anyone who had it active.
function reloadTerrainSource(map) {
    const wasActive = terrainActive;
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
export const BASEMAP_CEILING_ID = "layer-switcher-basemap-ceiling";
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

// Resolves once every tile the current view needs from desc's sources has
// arrived (or failed). Checked only on tile events: right after addSource
// a source with no tiles requested yet already counts as "loaded". The
// timeout covers a source whose every tile errors (no tile event at all).
function sourcesLoaded(map, desc, timeout = 5000) {
    const ids = Object.keys(desc.sources || {});
    return new Promise(resolve => {
        const done = () => {
            clearTimeout(timer);
            map.off("sourcedata", check);
            resolve();
        };
        const check = (e) => {
            if (e.tile && ids.includes(e.sourceId) && ids.every(id => !map.getSource(id) || map.isSourceLoaded(id))) done();
        };
        const timer = setTimeout(done, timeout);
        map.on("sourcedata", check);
    });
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


// Resolves once the map can take sources/layers (and the DEM config is in).
// Apps await this before adding their own layers.
export const whenMapReady = () => mapReady;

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
// viewport the app's floating bottom panel (initMap's `paddingEl`, e.g.
// sterrario's elevation card) currently covers -- read from its actual
// laid-out position rather than hardcoding its CSS height, so centering
// stays correct whichever state it's in. Falls back to a plain 30px if
// there's no such panel or it isn't laid out yet.
//
// Used two ways: as the map's *persistent* transform padding (see
// applyMapPadding/initMap below), which is what keeps the globe/map's own
// notion of "center" in the actually-visible area above the panel rather
// than the raw canvas center (half hidden behind it) -- and as one-off
// fitBounds() padding (e.g. sterrario's fitBoundsForTracks), which
// additionally needs it at the moment of framing a specific selection.
let paddingEl = null;
let containerEl = null;

export function mapPadding() {
    const wrapRect = containerEl.getBoundingClientRect();
    const panelRect = paddingEl?.getBoundingClientRect();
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
export function cameraForBoundsCorrected(map, bounds, padding) {
    // `padding` already fully determined the returned center/zoom -- passed
    // on to flyTo() too, it would shift the camera a second time on top of
    // that (fitBounds's own _fitInternal() strips it for the same reason).
    const {padding: _unused, ...camera} = map.cameraForBounds(bounds, {padding});
    return {...camera, center: bounds.getCenter()};
}

// Re-applies the padding above to the live map -- setPadding() shifts the
// view so whatever geographic point is currently "center" re-centers
// itself within the new padded box, which is exactly what's needed right
// after the bottom panel's height changes (expanding/collapsing) so the
// globe/map stays centered in the space actually visible above it.
function applyMapPadding() {
    if (engineMap) engineMap.setPadding(mapPadding());
}

// Options (all optional):
//   lang            "it" | "en" -- switcher/settings UI language
//   bounds          [[w, s], [e, n]] initial view (e.g. sterrario's
//                   all-trips bbox). Becomes the *initial* camera directly via
//                   the constructor's own bounds/fitBoundsOptions, so the map
//                   opens already framed on it with no visible gliding.
//   center, zoom    initial view when there are no bounds
//   defaultBasemap  catalog name picked on load
//   defaultOverlays overlay catalog names turned on after it
//   paddingEl       bottom panel overlapping the map (see mapPadding)
//   toggles         element with the app's own display toggle buttons, shown
//                   in the switcher's "Display" section before globe/terrain
//   storagePrefix, envUrl, localDemDir, demServer -- see dem.js's configureDem
export function initMap(container, {
    lang = "it", bounds = null, center = [11, 46], zoom = 10, defaultBasemap = "OpenStreetMap", defaultOverlays = [],
    paddingEl: padEl = null, toggles = null, storagePrefix, envUrl, localDemDir, demServer, terrainModes = null,
} = {}) {
    TERRAIN_MODES = terrainModes?.length ? terrainModes : null;
    if (TERRAIN_MODES) setTerrainServerTiles(TERRAIN_MODES[0].tiles, TERRAIN_MODES[0].maxzoom);  // the default 3D surface
    setLang(lang);
    paddingEl = padEl;
    containerEl = typeof container === "string" ? document.getElementById(container) : container;
    const demReady = configureDem({storagePrefix, envUrl, localDemDir, demServer});
    const map = new maplibregl.Map({
        container,
        style: {version: 8, sources: {}, layers: []},
        maxPitch: 70,
        // Persistent transform padding (not just this construction's own
        // one-off fitBoundsOptions below) -- see mapPadding()/
        // applyMapPadding() for why: it's what keeps "center" meaning
        // "center of the visible area above the bottom panel" for every
        // future camera operation too, not just this first frame.
        padding: mapPadding(),
        ...(bounds
            ? {bounds, fitBoundsOptions: {padding: mapPadding()}}
            : {center, zoom}),
        attributionControl: false,
    });
    engineMap = map;
    // Wider than MapLibre's 36.87deg default, so a pitched view takes in
    // more of the landscape toward the horizon.
    map.setVerticalFieldOfView(50);
    // Same fitBounds()-vs-asymmetric-padding center bug as a later fitBounds
    // (see cameraForBoundsCorrected) -- the constructor's own `bounds`/
    // `fitBoundsOptions` gets the initial zoom right but not the center. No
    // animation is running yet at construction time (nothing's even
    // rendered), so correcting it with an instant jumpTo right after is
    // enough -- no visible jump to avoid.
    if (bounds) map.jumpTo({center: new maplibregl.LngLatBounds(bounds[0], bounds[1]).getCenter()});
    // Also waits for configureDem: the terrain source and keyed basemaps
    // need the MapTiler key and the local DEM index.
    mapReady = Promise.all([new Promise((resolve) => {
        if (map.isStyleLoaded()) resolve();
        else map.once("load", resolve);
    }), demReady]);
    // Globe is the default projection -- see the switcher's globe toggle.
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
        // costs nothing while terrain is off (see the switcher's terrain toggle).
        if (!map.getSource(TERRAIN_DEM_SOURCE_ID)) map.addSource(TERRAIN_DEM_SOURCE_ID, terrainDemSource());
        setTerrainActive(map, terrainActive);
    });
    // Top-right, stacked above the app's own recenter/layer-switcher stamp
    // buttons (engine.css's .map-recenter-btn/.layer-switcher,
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
    // See .map-compass-ctrl in engine.css.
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
    buildLayerSwitcher(map, ACTIVE_BASEMAPS, ACTIVE_OVERLAYS, defaultBasemap, defaultOverlays, toggles);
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
    }).observe(containerEl);
    // Keeps the map's persistent padding (see mapPadding()/applyMapPadding)
    // in step with the bottom panel's own size -- fires continuously
    // through its expand/collapse CSS transition (smoothly re-centering as
    // it goes) as well as on any plain window resize, so there's no separate
    // one-off call needed at either of those call sites.
    if (paddingEl) new ResizeObserver(applyMapPadding).observe(paddingEl);
    return map;
}


// Basemap thumbnails for the layer switcher's card grid, all at a fixed
// spot so cards are comparable side by side. Raster entries just show the
// center tile itself as a CSS background (Esri pairs stacked ref-on-top) --
// parallel, HTTP-cached, no WebGL. Vector styles have no tile image, so they
// render one at a time through one hidden, offscreen MapLibre map and get
// snapshotted to a data URL. Only for cards actually shown (see
// renderLists), cached in memory per name.
// ponytail: vector snapshots are memory-only, so a reload re-renders them;
// persist the data URLs (or pre-render at build time) if that still drags.
const THUMB_ZOOM = 12;
// Garfagnana/Apuan Alps: villages, roads, forest and relief in one view.
const THUMB_CENTER = [10.40, 44.10];
// Regional basemaps show nothing outside their own country.
const THUMB_REGION_CENTERS = {ch: [8.0, 46.6], es: [0.4, 42.6], fr: [6.87, 45.92], no: [8.3, 61.6]};
let thumbMap = null;
let thumbQueue = Promise.resolve();
const thumbCache = new Map();

// Resolves to a CSS background-image value, or null on failure.
function basemapThumb(name, entry) {
    if (!thumbCache.has(name)) {
        thumbCache.set(name, loadThumb(name, entry).catch(err => {
            console.warn(`thumbnail failed (${name})`, err);
            return null;
        }));
    }
    return thumbCache.get(name);
}

async function loadThumb(name, entry) {
    const center = THUMB_REGION_CENTERS[entry.region] || THUMB_CENTER;
    const desc = await entry.factory(slug(`thumb-${name}`));
    const raster = rasterThumb(desc, center);
    if (raster) return raster;
    const job = thumbQueue.then(() => renderThumb(desc, center));
    thumbQueue = job.catch(() => {});
    return `url(${await job})`;
}

// Null unless every source is a plain {z}/{x}/{y} raster.
function rasterThumb(desc, [lng, lat]) {
    const sources = Object.values(desc.sources || {});
    // Custom-protocol tiles (slope://) can't be a CSS url() -- render those.
    if (!sources.length || !sources.every(s => s.type === "raster" && /^https?:/.test(s.tiles?.[0]))) return null;
    return sources.reverse().map(s => {
        const z = Math.min(THUMB_ZOOM, s.maxzoom ?? THUMB_ZOOM);
        const n = 2 ** z;
        const x = Math.floor((lng + 180) / 360 * n);
        const y = Math.floor((1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * n);
        return `url("${s.tiles[0].replace("{z}", z).replace("{x}", x).replace("{y}", y)}")`;
    }).join(", ");
}

async function renderThumb(desc, center) {
    if (!thumbMap) {
        const container = document.createElement("div");
        container.style.cssText = "position:absolute;left:-9999px;top:0;width:240px;height:160px;";
        document.body.appendChild(container);
        thumbMap = new maplibregl.Map({
            container,
            style: {version: 8, sources: {}, layers: []},
            interactive: false,
            attributionControl: false,
            pixelRatio: 1,
            fadeDuration: 0,
            canvasContextAttributes: {preserveDrawingBuffer: true},
        });
    }
    const loaded = new Promise(resolve => thumbMap.once("style.load", resolve));
    thumbMap.setStyle({
        version: 8,
        sources: desc.sources || {},
        layers: desc.layers || [],
        ...(desc.sprite && {sprite: desc.sprite}),
        ...(desc.glyphs && {glyphs: desc.glyphs}),
    }, {diff: false});
    thumbMap.jumpTo({center, zoom: THUMB_ZOOM});
    await loaded;
    // Failed tiles (bad key, dead host) still end in "idle"; the timeout
    // only guards a source that never settles.
    await new Promise(resolve => {
        const timer = setTimeout(resolve, 8000);
        thumbMap.once("idle", () => { clearTimeout(timer); resolve(); });
    });
    return thumbMap.getCanvas().toDataURL("image/webp", 0.8);
}

// One "Maps" stamp button revealing a single flyout panel (click to toggle
// via the "open" class) with stacked sections: the display toggles (the
// app's own `toggles` buttons, then globe and 3D terrain), a fixed-category
// quick-pick row (TILES_CATEGORIES from catalog.js, each clicking straight
// to a hand-picked default basemap and filtering the list below to it), the
// basemap list, the overlay chips, and the settings (MapTiler key, DEM
// sources). Built as a plain DOM node appended to the map container's
// parent rather than a MapLibre control, so it can be positioned freely by
// the app's CSS (.layer-switcher).
function buildLayerSwitcher(map, basemapCatalog, overlayCatalog, defaultBase, defaultOverlays, toggles) {
    const root = document.createElement("div");
    root.className = "layer-switcher";

    const group = document.createElement("div");
    group.className = "layer-switcher-group";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "layer-switcher-btn";
    btn.title = t("mapsAndLayers");
    btn.setAttribute("aria-label", t("mapsAndLayers"));
    btn.innerHTML = icoHtml(SWITCHER_BUTTON_ICONS.base);
    const panel = document.createElement("div");
    panel.className = "layer-switcher-panel ls-panel";

    const closeAll = () => group.classList.remove("open");
    // name -> reason, for basemaps/overlays whose last load hit an auth/quota
    // error (see flagLayerError below).
    const layerErrors = new Map();
    btn.addEventListener("click", () => group.classList.toggle("open"));

    // Same icon-grouped sort as before (still relevant within "Tutti"/
    // "other", where several icons mix together; within any of the 6 named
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
        if (entry.description) row.title = tr(entry.description);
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
            flagImg.src = new URL(`../res/flags/4x3/${entry.region}.svg`, import.meta.url).href;
            flagImg.alt = entry.region;
            row.appendChild(flagImg);
        }
        if (entry.needsApiKey) {
            const keyIcon = document.createElement("span");
            keyIcon.className = "layer-switcher-row-keyicon";
            keyIcon.title = t("needsApiKey");
            keyIcon.innerHTML = icoHtml("spa");
            row.appendChild(keyIcon);
        }
        const errorMsg = layerErrors.get(name);
        if (errorMsg) {
            row.classList.add("error");
            row.title = errorMsg;
        }
        row.addEventListener("click", (e) => {
            e.stopPropagation();
            Promise.resolve(onPick(name)).catch(err => {
                console.error(`layer switch failed (${name})`, err);
                flagLayerError(name, err.status);
            });
        });
        return row;
    }

    // --- Display: the app's own toggles, then globe and 3D terrain ---
    const vizHeading = document.createElement("div");
    vizHeading.className = "layer-switcher-title";
    vizHeading.textContent = t("display");
    const vizRow = toggles || document.createElement("div");
    vizRow.classList.add("topbar-toggles");
    vizRow.removeAttribute("hidden");
    function makeToggle(icon, label, title, active, onToggle) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "topbar-toggle";
        b.title = title;
        b.innerHTML = `${icoHtml(icon)}<span class="topbar-toggle-label">${label}</span>`;
        const show = (on) => {
            b.classList.toggle("active", on);
            b.setAttribute("aria-pressed", String(on));
        };
        show(active);
        // Projection/terrain calls throw before the style has loaded.
        b.addEventListener("click", () => mapReady.then(() => show(onToggle())));
        vizRow.appendChild(b);
        return {button: b, show};
    }
    makeToggle("globe", t("globe"), t("globeTitle"), globeActive, () => {
        globeActive = !globeActive;
        map.setProjection({type: globeActive ? "globe" : "mercator"});
        return globeActive;
    });
    // With terrainModes: off -> mode 0 -> mode 1 ... -> off; the label names the mode.
    const terrainToggle = makeToggle("3d_2", t("terrain3d"), t("terrain3d"), terrainActive, () => {
        if (!TERRAIN_MODES) {
            setTerrainActive(map, !terrainActive);
            return terrainActive;
        }
        const next = terrainActive ? terrainMode + 1 : 0;
        if (next >= TERRAIN_MODES.length) {
            setTerrainActive(map, false);
        } else {
            terrainMode = next;
            setTerrainServer(map, TERRAIN_MODES[next].tiles, TERRAIN_MODES[next].maxzoom);
            if (!terrainActive) setTerrainActive(map, true);
            showTerrainMode();
        }
        return terrainActive;
    });
    const terrainBtn = terrainToggle.button;
    const terrainLabel = terrainBtn.querySelector(".topbar-toggle-label");
    function showTerrainMode() {
        terrainLabel.textContent = t("terrain3d") + (TERRAIN_MODES && terrainActive ? ` · ${TERRAIN_MODES[terrainMode].label}` : "");
    }
    // Same "needs an API key" lotus as the MapTiler rows in the layer list.
    terrainBtn.insertAdjacentHTML("beforeend",
        `<span class="layer-switcher-row-keyicon" title="${t("needsApiKey")}">${icoHtml("spa")}</span>`);
    map.on("terraintoggle", ({active}) => {
        terrainToggle.show(active);
        showTerrainMode();
    });
    panel.append(vizHeading, vizRow);

    // --- Maps (basemap, radio) ---
    const mapHeading = document.createElement("div");
    mapHeading.className = "layer-switcher-title";
    mapHeading.textContent = t("maps");
    panel.append(mapHeading);

    // --- category quick-pick row ("(Carousel)" in res/original/ui.svg --
    // horizontally scrollable since 7 icons+labels don't always fit) ---
    const catRow = document.createElement("div");
    catRow.className = "ls-categories";
    // Always exactly one category active -- the basemap/overlay lists below
    // only ever show that category's entries, never the full unfiltered
    // catalog, so there's no "off" state to click back to.
    let selectedCategory = null;
    const catButtons = new Map();
    function makeCatButton(cat, label, icon) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ls-cat-btn";
        b.innerHTML = `${icoHtml(icon)}<span class="ls-cat-label">${tr(label)}</span>`;
        b.addEventListener("click", () => selectCategory(cat));
        catButtons.set(cat, b);
        catRow.appendChild(b);
    }
    Object.entries(TILES_CATEGORIES).forEach(([cat, {label, icon}]) => makeCatButton(cat, label, icon));
    panel.appendChild(catRow);

    // The category row above already switches straight to that category's
    // default basemap, so the full per-category list is a collapsed
    // "pick a specific one" fallback; its summary always names the active
    // basemap so the current choice stays visible while closed.
    const baseMore = document.createElement("details");
    baseMore.className = "ls-collapsible ls-base-more";
    const baseSummary = document.createElement("summary");
    const baseCurrent = document.createElement("span");
    baseCurrent.className = "ls-base-current";
    const baseCount = document.createElement("span");
    baseCount.className = "ls-base-count";
    baseSummary.append(baseCurrent, baseCount);
    const baseList = document.createElement("div");
    baseList.className = "layer-switcher-list";
    baseMore.append(baseSummary, baseList);
    // Thumbnails only render while open -- re-render on open to start them.
    baseMore.addEventListener("toggle", () => { if (baseMore.open) renderLists(); });
    panel.append(baseMore);


    // --- Overlays (toggle chips) ---
    const ovHeading = document.createElement("div");
    ovHeading.className = "layer-switcher-title";
    ovHeading.textContent = t("overlays");
    const ovList = document.createElement("div");
    ovList.className = "ls-overlay-grid";
    panel.append(ovHeading, ovList);

    // --- Settings (MapTiler key override) ---
    // Every needsApiKey basemap/overlay plus the terrain-RGB DEM (see
    // dem.js's terrainDemSource) ships with one shared,
    // rate-limited MapTiler key -- letting a visitor paste in their own
    // free-tier key here means their usage draws from their own quota
    // instead. Collapsed by default: rarely touched, so it shouldn't cost
    // panel height.
    const settings = document.createElement("details");
    settings.className = "ls-collapsible ls-settings";
    settings.innerHTML = `
        <summary class="layer-switcher-title">${t("settings")}</summary>
        <div class="ls-settings-row">
            <label class="ls-settings-label" for="ls-maptiler-key">${t("maptilerKey")}</label>
            <div class="ls-settings-field">
                <input type="password" id="ls-maptiler-key" class="ls-settings-input"
                       placeholder="${t("pasteKey")}" autocomplete="off" spellcheck="false">
                <button type="button" class="ls-settings-btn ls-settings-reveal" aria-label="${t("showKey")}" title="${t("showKey")}">${icoHtml("visibility")}</button>
            </div>
            <div class="ls-settings-hint">${t("keyHint")} <span class="layer-switcher-row-keyicon">${icoHtml("spa")}</span>.
                <a href="https://cloud.maptiler.com/account/keys/" target="_blank" rel="noopener">${t("getFreeKey")}</a></div>
            <div class="ls-settings-actions">
                <span class="ls-settings-status"></span>
                <button type="button" class="ls-settings-btn ls-settings-reset">${t("reset")}</button>
                <button type="button" class="ls-settings-btn ls-settings-save">${t("save")}</button>
            </div>
        </div>`;
    const keyInput = settings.querySelector("#ls-maptiler-key");
    const revealBtn = settings.querySelector(".ls-settings-reveal");
    const saveBtn = settings.querySelector(".ls-settings-save");
    const resetBtn = settings.querySelector(".ls-settings-reset");
    const keyStatus = settings.querySelector(".ls-settings-status");
    function renderKeyState() {
        const saved = getCustomMaptilerApiKey();
        keyStatus.textContent = saved ? t("usingOwnKey") : t("usingSharedKey");
        saveBtn.disabled = keyInput.value.trim() === saved;
        resetBtn.disabled = !saved;
    }
    function applyKey(value) {
        setCustomMaptilerApiKey(value);
        keyInput.value = getCustomMaptilerApiKey();
        renderKeyState();
        layerErrors.clear();
        terrainBtn.classList.remove("error");
        terrainBtn.title = t("terrain3d");
        reloadTerrainSource(map);
        reloadKeyedLayers().catch(err => console.error("reloading keyed layers failed", err));
    }
    keyInput.value = getCustomMaptilerApiKey();
    keyInput.addEventListener("input", renderKeyState);
    keyInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !saveBtn.disabled) applyKey(keyInput.value);
    });
    revealBtn.addEventListener("click", () => {
        const show = keyInput.type === "password";
        keyInput.type = show ? "text" : "password";
        revealBtn.innerHTML = icoHtml(show ? "visibility_off" : "visibility");
        revealBtn.title = revealBtn.ariaLabel = show ? t("hideKey") : t("showKey");
    });
    saveBtn.addEventListener("click", () => applyKey(keyInput.value));
    resetBtn.addEventListener("click", () => applyKey(""));
    renderKeyState();
    panel.append(settings);

    // --- DEM sources: the composite DEM behind 3D relief, Elevation and
    // Slope (see dem.js's demCandidates for the order) ---
    const demRow = document.createElement("div");
    demRow.className = "ls-settings-row";
    demRow.innerHTML = `
        <div class="ls-settings-label">${t("demSources")}</div>
        <div class="ls-dem-list"></div>
        <div class="ls-settings-hint">${t("demHint")}</div>
        <div class="ls-settings-field">
            <input type="url" class="ls-settings-input ls-dem-url" placeholder="${t("demUrlPlaceholder")}" autocomplete="off" spellcheck="false">
            <select class="ls-settings-input ls-dem-enc" title="${t("tileEncoding")}">
                <option value="terrarium">Terrarium</option>
                <option value="mapbox">Mapbox RGB</option>
            </select>
        </div>
        <div class="ls-settings-actions">
            <span class="ls-settings-status ls-dem-status"></span>
            <button type="button" class="ls-settings-btn ls-settings-save ls-dem-add">${t("add")}</button>
        </div>`;
    settings.appendChild(demRow);
    const demList = demRow.querySelector(".ls-dem-list");
    const demUrl = demRow.querySelector(".ls-dem-url");
    const demStatus = demRow.querySelector(".ls-dem-status");
    // Source names whose coverage outline is drawn on the map.
    const shownCoverage = new Set();

    function renderDemList() {
        demList.innerHTML = "";
        for (const s of demSourceList()) {
            const row = document.createElement("div");
            row.className = "ls-dem-row";
            const swatch = document.createElement("span");
            swatch.className = "ls-dem-swatch";
            if (s.color) swatch.style.background = s.color;
            const label = document.createElement("span");
            label.className = "ls-dem-name";
            label.textContent = s.name;
            label.title = s.tiles || s.name;
            const res = document.createElement("span");
            res.className = "ls-dem-res";
            res.textContent = s.global ? `${s.resolution || ""} ${t("global")}`.trim() : s.resolution || "";
            row.append(swatch, label, res);
            if (!s.global) {
                const shown = shownCoverage.has(s.name);
                row.append(demButton(shown ? "visibility" : "visibility_off", shown ? t("hideCoverage") : t("showCoverage"), () => {
                    shown ? shownCoverage.delete(s.name) : shownCoverage.add(s.name);
                    renderDemList();
                    updateCoverage();
                }));
            }
            if (s.kind === "custom") {
                row.append(demButton("delete", t("remove"), () => {
                    setCustomDemSources(getCustomDemSources().filter((_, i) => i !== s.index));
                    shownCoverage.delete(s.name);
                    onDemSourcesChanged();
                }));
            }
            demList.append(row);
        }
    }
    function demButton(icon, title, onClick) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ls-settings-btn ls-settings-reveal";
        b.title = b.ariaLabel = title;
        b.innerHTML = icoHtml(icon);
        // onClick re-renders the list, detaching this button -- the
        // document's outside-click handler would then close the panel.
        b.addEventListener("click", (e) => { e.stopPropagation(); onClick(); });
        return b;
    }
    function updateCoverage() {
        const data = demCoverage();
        data.features = data.features.filter(f => shownCoverage.has(f.properties.name));
        const source = map.getSource("dem-coverage");
        if (source) return source.setData(data);
        map.addSource("dem-coverage", {type: "geojson", data});
        map.addLayer({id: "dem-coverage-fill", type: "fill", source: "dem-coverage",
            paint: {"fill-color": ["get", "color"], "fill-opacity": 0.12}}, mapLayerFloor || undefined);
        map.addLayer({id: "dem-coverage-line", type: "line", source: "dem-coverage",
            paint: {"line-color": ["get", "color"], "line-width": 2, "line-dasharray": [2, 1]}}, mapLayerFloor || undefined);
    }
    function onDemSourcesChanged() {
        renderDemList();
        updateCoverage();
        reloadTerrainSource(map);
        reloadOverlaysWhere(e => e.usesDem).catch(err => console.error("reloading DEM layers failed", err));
    }
    async function addDemLink() {
        demStatus.textContent = t("checking");
        try {
            const src = await resolveDemLink(demUrl.value, demRow.querySelector(".ls-dem-enc").value);
            setCustomDemSources([...getCustomDemSources(), src]);
            if (src.bounds) shownCoverage.add(src.name);
            demUrl.value = "";
            demStatus.textContent = t("added", src.name);
            onDemSourcesChanged();
        } catch (err) {
            demStatus.textContent = err.message;
        }
    }
    demRow.querySelector(".ls-dem-add").addEventListener("click", addDemLink);
    demUrl.addEventListener("keydown", (e) => { if (e.key === "Enter") addDemLink(); });
    renderDemList();

    // Each basemap/overlay factory is called lazily, only once actually
    // picked (unlike the old eager `BASEMAPS[name]()` for all ~30 entries up
    // front) -- its returned/resolved descriptor is kept here just long
    // enough to remove exactly what was added, by id, on the next switch.
    let activeBaseName = null;
    let activeBaseDesc = null;
    // Basemaps still on the map under the active one, waiting for its tiles.
    let staleBaseDescs = [];
    let baseSwitch = 0;
    const activateBasemap = async (name) => {
        layerErrors.delete(name);
        const ticket = ++baseSwitch;
        const desc = await basemapCatalog[name].factory(slug(`bm-${name}`));
        // A newer pick landed while this style was still fetching.
        if (ticket !== baseSwitch) return;
        const firstId = desc.layers?.[0]?.id;
        if (activeBaseDesc) staleBaseDescs.push(activeBaseDesc);
        // Switching back to a still-lingering basemap reuses its layers as is.
        staleBaseDescs = staleBaseDescs.filter(d => d.layers?.[0]?.id !== firstId);
        // Add the new basemap's layers *before* removing the outgoing ones --
        // addDescriptorToMap always inserts just below BASEMAP_CEILING_ID, so
        // the new layers land on top of the still-visible old ones instead of
        // leaving a gap (the earth would flash empty mid-switch). The old ones
        // go as soon as the new basemap's own tiles are in -- not on map-wide
        // "idle", which also waits on terrain/overlays/camera moves and left
        // old basemaps fetching and peeking through on every zoom meanwhile.
        await addDescriptorToMap(map, desc, BASEMAP_CEILING_ID);
        map.fire("basemapchange");
        activeBaseName = name;
        activeBaseDesc = desc;
        renderLists();
        await sourcesLoaded(map, desc);
        // Superseded: the newer switch clears the whole stack.
        if (ticket !== baseSwitch) return;
        staleBaseDescs.forEach(d => removeDescriptorFromMap(map, d));
        staleBaseDescs = [];
    };

    const activeOverlayDescs = new Map();
    const activateOverlay = async (name) => {
        layerErrors.delete(name);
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

    // Tile URLs bake the MapTiler key in at factory time, so after a key
    // change every active keyed layer has to be torn down and rebuilt.
    // Removing first (same slug ids) means a brief ground-color flash for a
    // keyed basemap -- acceptable for a rare settings change.
    async function reloadKeyedLayers() {
        if (activeBaseName && basemapCatalog[activeBaseName].needsApiKey) {
            const name = activeBaseName;
            removeDescriptorFromMap(map, activeBaseDesc);
            activeBaseName = activeBaseDesc = null;
            await activateBasemap(name).catch(err => flagLayerError(name, err.status));
        }
        await reloadOverlaysWhere(e => e.needsApiKey);
    }
    async function reloadOverlaysWhere(pred) {
        for (const name of [...activeOverlayDescs.keys()]) {
            if (!pred(overlayCatalog[name])) continue;
            deactivateOverlay(name);
            await activateOverlay(name).catch(err => flagLayerError(name, err.status));
        }
    }

    // Auth/quota failures surface on the row (red, with the reason as its
    // tooltip) instead of as silently blank tiles. Other statuses (e.g. a
    // provider's 404 for an ocean tile) are routine and ignored.
    function flagLayerError(name, status) {
        const msg = status === 429 ? t("quotaExceeded")
            : status === 401 || status === 403 ? t("accessDenied", status)
            : t("loadFailed");
        layerErrors.set(name, msg);
        renderLists();
    }
    map.on("error", (e) => {
        const status = e.error?.status;
        if (!e.sourceId || ![401, 403, 429].includes(status)) return;
        if (e.sourceId === TERRAIN_DEM_SOURCE_ID) {
            terrainBtn.classList.add("error");
            terrainBtn.title = t("terrainError", status);
            return;
        }
        const owns = (desc) => desc && e.sourceId in (desc.sources || {});
        const name = owns(activeBaseDesc) ? activeBaseName
            : [...activeOverlayDescs].find(([, desc]) => owns(desc))?.[0];
        if (name && !layerErrors.has(name)) flagLayerError(name, status);
    });

    function renderLists() {
        const baseEntries = sortEntries(Object.entries(basemapCatalog).filter(([, e]) => e.category === selectedCategory));
        baseCurrent.textContent = activeBaseName || "";
        baseCount.textContent = t("mapCount", baseEntries.length);
        baseList.innerHTML = "";
        baseEntries.forEach(([name, entry]) => {
            const card = buildRow(name, entry, name === activeBaseName, (n) => {
                if (n === activeBaseName) return;
                return activateBasemap(n);
            });
            // Category icon until (or unless) the snapshot arrives.
            const thumb = document.createElement("div");
            thumb.className = "ls-thumb";
            thumb.innerHTML = icoHtml(entry.icon);
            card.prepend(thumb);
            if (baseMore.open) {
                basemapThumb(name, entry).then(bg => {
                    if (!bg) return;
                    thumb.innerHTML = "";
                    thumb.style.backgroundImage = bg;
                });
            }
            baseList.appendChild(card);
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

    containerEl.parentElement.appendChild(root);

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
    }).catch(err => console.error("initial basemap load failed", err))
        .then(() => Promise.all(defaultOverlays.map(n => activateOverlay(n).catch(err => flagLayerError(n, err.status)))));
}

// Every trip/track/marker hover tooltip on the map shares one Popup instead
// of each layer binding its own -- with dozens of colored track segments
// bound separately, crossing segment boundaries could leave the previous
// tooltip fading out while the next fades in (a visible ghost). Reusing one
// instance and just moving + rewriting it sidesteps that. Styled via
// .map-tooltip-popup in engine.css (pointer-events: none).
// The tip sits 12px below the old box edge, matching the offsets callers pass.
const TOOLTIP_TIP_OFFSET = 12;

function newTooltipPopup() {
    return new maplibregl.Popup({
        closeButton: false, closeOnClick: false, closeOnMove: false,
        focusAfterOpen: false, maxWidth: "none", className: "map-tooltip-popup",
    });
}

function showPopup(popup, latlng, html, opts) {
    const [dx, dy] = (opts && opts.offset) || [0, 0];
    popup.setOffset([dx, dy + TOOLTIP_TIP_OFFSET]).setLngLat([latlng.lng, latlng.lat]).setHTML(html);
    if (!popup.isOpen()) popup.addTo(engineMap);
}

export function showHoverTooltip(latlng, html, opts) {
    return; // temporarily disabled
    showPopup(hoverPopup || (hoverPopup = newTooltipPopup()), latlng, html, opts);
}

export function moveHoverTooltip(latlng) {
    if (hoverPopup && hoverPopup.isOpen()) hoverPopup.setLngLat([latlng.lng, latlng.lat]);
}

export function hideHoverTooltip() {
    if (hoverPopup) hoverPopup.remove();
}

// The pinned POI-signpost tooltip (see showPoiSignTooltip in poi.js): its own
// Popup so both can be shown at once, and it only ever closes via an
// explicit hidePinnedTooltip() call (showMilestone/closePoi).
export function showPinnedTooltip(latlng, html, opts) {
    showPopup(pinnedPopup || (pinnedPopup = newTooltipPopup()), latlng, html, opts);
}

export function hidePinnedTooltip() {
    if (pinnedPopup) pinnedPopup.remove();
}
