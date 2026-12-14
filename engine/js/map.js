// ---- Map engine: MapLibre map, basemap/overlay stack, layer switcher, terrain ----
//
// Shared by every app in the monorepo. An app calls initMap(container, opts)
// once, then adds its own layers on top and calls setMapLayerFloor() with the
// id of its bottom-most layer so basemaps/overlays always stay below it.
// The map fires "terraintoggle" ({active}) whenever 3D terrain is switched.
// It fires "basemapchange" once a newly picked basemap's layers are on the map.

import {icoHtml} from "./icons.js";
import {cacheLabel, setLang, t, tr} from "./i18n.js";
import {ACTIVE_BASEMAPS, ACTIVE_OVERLAYS, TILES_CATEGORIES, registerOverlay} from "./catalog.js";
import {climbingOverlay} from "./climbing.js";
import {
    configureDem,
    demCoverage,
    demSourceList,
    getCustomDemSources,
    hasDsm,
    resolveDemLink,
    setCustomDemSources,
    terrainDemSource,
    TERRAIN_DEM_SOURCE_ID,
} from "./dem.js";

// The one map this engine drives, plus its two view toggles.
let engineMap = null;
let terrainActive = false;
// The 3D surfaces, set by initMap when the DEM has a DSM (dem.js's hasDsm):
// [DSM, DTM]. The 3D button then cycles off -> DSM -> DTM -> off; without a
// DSM it is on/off. terrainMode: the index; terrainDsm: the surface shown.
let TERRAIN_MODES = null;
let terrainMode = 0;
let terrainDsm = false;
let showTerrainModeFn = null;
let globeActive = true;
// The server's /cache/usage URL, or null -- see the Settings' "Cached data" row.
let CACHE_USAGE = null;
const CACHE_POLL_MS = 5000;
// The cache bar's segments, in this fixed order: their colours (the first 5 of the
// reference categorical palette) pass the colour checks as neighbours on the apps'
// light panels. Not for all pairs, thus the order must not follow the sizes.
const CACHE_GROUPS = [
    {label: "DTM TN", color: "#257de0"},
    {label: "DSM TN", color: "#f47230"},
    {label: "Mapterhorn", color: "#00b894"},
    {label: "OSM", color: "#f2a600"},
    {label: {it: "Altro", en: "Other"}, color: "#ee7fac"},
];
const cacheGroup = (id) => id.startsWith("dem/pat05_dsm") ? 1 : id.startsWith("dem/pat") ? 0
    : id === "dem/mapterhorn" ? 2 : id.startsWith("osm/") ? 3 : 4;
// The engine server (python -m mapengine.serve, port 8080) on the page's host: pass as initMap's `server`.
export const ENGINE_SERVER = `${location.protocol}//${location.hostname}:8080`;
export const isTerrainActive = () => terrainActive;

// The pinned tooltip's Popup (e.g. sterrario's POI signpost; see
// showPinnedTooltip). Created lazily.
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
// The terrain source in use: reloadTerrainSource() swaps between two ids (see there).
let terrainSrcId = TERRAIN_DEM_SOURCE_ID;
const TERRAIN_ALT_ID = `${TERRAIN_DEM_SOURCE_ID}-b`;
let terrainSwap = 0;

export function setTerrainActive(map, active) {
    terrainActive = active;
    map.setTerrain(active ? {source: terrainSrcId, exaggeration: 1} : null);
    // 84 with real relief to tilt is worth it; capped lower (70) on the flat
    // map, where a steep tilt just looks like an empty, foreshortened wall.
    // setMaxPitch clamps any pitch already past the new ceiling on its own.
    map.setMaxPitch(active ? 82 : 75);
    map.fire("terraintoggle", {active});
}

// Shows the surface model (dsm: tree tops, roofs) or the ground as the 3D
// terrain. Only the terrain mesh switches: slope, contours, shadows and
// demHeights() callers keep the ground. The terrain tiles are fetched again.
function setTerrainSurface(map, dsm) {
    if (dsm === terrainDsm) return;
    terrainDsm = dsm;
    // setTiles() alone does not refresh the terrain mesh: rebuild the source.
    if (map.getSource(terrainSrcId)) reloadTerrainSource(map);
}

// The label of the 3D surface shown ("DSM" / "DTM"), or null with 3D off or no DSM.
export const terrainModeLabel = () => (TERRAIN_MODES && terrainActive ? TERRAIN_MODES[terrainMode].label : null);

// Replaces the terrain-DEM source -- after the DEM source list or the 3D surface (DSM / DTM)
// changes. With 3D on, the new source loads beside the old one and takes over when its tiles
// are in: the terrain never goes flat in between.
function reloadTerrainSource(map) {
    const old = terrainSrcId, token = ++terrainSwap;
    const alt = old === TERRAIN_DEM_SOURCE_ID ? TERRAIN_ALT_ID : TERRAIN_DEM_SOURCE_ID;
    const drop = (id) => {
        if (map.getLayer(`${id}-warm`)) map.removeLayer(`${id}-warm`);
        if (map.getSource(id)) map.removeSource(id);
    };
    if (!terrainActive) {  // nothing on screen: a plain swap
        drop(old);
        map.addSource(old, terrainDemSource(terrainDsm, true));
        return;
    }
    // Terrain on: load the new tiles beside the old ones and switch when they are in, so the
    // relief never drops to flat while the new surface (DSM / DTM) downloads. Tiles of a source
    // load only if a layer uses it: an invisible hillshade (exaggeration 0) stands in for the terrain.
    drop(alt);
    map.addSource(alt, terrainDemSource(terrainDsm, true));
    map.addLayer({id: `${alt}-warm`, type: "hillshade", source: alt, paint: {"hillshade-exaggeration": 0}});
    let timer;
    const finish = () => {
        clearTimeout(timer);
        map.off("sourcedata", onData);
        if (token !== terrainSwap) return;  // a newer swap took over
        terrainSrcId = alt;
        if (terrainActive) map.setTerrain({source: alt, exaggeration: 1});
        drop(old);
        map.removeLayer(`${alt}-warm`);
    };
    const onData = (e) => e.sourceId === alt && e.sourceDataType !== "metadata" && map.isSourceLoaded(alt) && finish();
    map.on("sourcedata", onData);
    timer = setTimeout(finish, 8000);  // ponytail: no tile event (nothing to load): switch anyway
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

// Grey basemap gaps while zooming or panning: MapLibre 5 draws a raster tile that is not loaded yet
// with a loaded ancestor only if that ancestor is still in view: never one from its out-of-view
// cache, and it does not fetch one. Here every ancestor between the missing tile and the closest
// loaded one is kept: taken from the cache, else fetched (coarse tiles are few, thus they arrive
// first). The closest one with data shows. Above the source's maxzoom an ancestor is the same
// image, thus it is used only if already here, never fetched again.
// ponytail: patches MapLibre's private TileManager (_updateRetainedTiles, _outOfViewCache,
// _addTile); check it again after a MapLibre update.
function retainCachedAncestors(proto) {
    const orig = proto._updateRetainedTiles;
    if (!orig || proto._retainsCachedAncestors) return;
    proto._retainsCachedAncestors = true;
    proto._updateRetainedTiles = function (idealTileIDs, zoom) {
        const retain = orig.call(this, idealTileIDs, zoom);
        if (this._source.type !== "raster") return retain;
        for (const id of idealTileIDs) {
            if (this.getTile(id)?.hasData()) continue;
            for (let z = id.overscaledZ - 1; z >= this._source.minzoom; z--) {
                const p = id.scaledTo(z);
                const tile = this.getTile(p) ?? (z < id.canonical.z || this._outOfViewCache.has(p) ? this._addTile(p) : null);
                if (!tile) continue;
                retain[p.key] = p;
                if (tile.hasData()) break;
            }
        }
        return retain;
    };
}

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
//   pitch           initial tilt (degrees)
//   terrain         start with 3D terrain on (default; the DSM where there is one)
//   defaultBasemap  catalog name picked on load (default: Esri Clarity)
//   defaultOverlays overlay catalog names turned on after it
//   paddingEl       bottom panel overlapping the map (see mapPadding)
//   toggles         element with the app's own display toggle buttons, shown
//                   in the switcher's "Display" section before globe/terrain
//   storagePrefix, localDemDir -- see dem.js's configureDem
//   server          the URL of a mapengine server (python -m mapengine.serve, or an
//                   app server with its routes): the Trentino LiDAR DTM + DSM (the
//                   3D button's 3 states), and Settings lists the server's cache
//                   per kind of data (mapengine.cache.usage) and the total; the
//                   "Climbing routes" overlay reads its /osm/climbing (cached), else Overpass
export function initMap(container, {
    lang = "it", bounds = null, center = [11, 46], zoom = 10, defaultBasemap = "Esri Clarity", defaultOverlays = [],
    pitch = 0, terrain = true, paddingEl: padEl = null, toggles = null, storagePrefix, localDemDir, server = null,
} = {}) {
    CACHE_USAGE = server && `${server}/cache/usage`;
    registerOverlay("Climbing routes", climbingOverlay(server));  // without a server: Overpass from the page
    terrainActive = terrain;
    setLang(lang);
    paddingEl = padEl;
    containerEl = typeof container === "string" ? document.getElementById(container) : container;
    // Before the terrain source exists (mapReady waits for this): the DSM, if any, is the default 3D surface.
    const demReady = configureDem({storagePrefix, localDemDir, server}).then(() => {
        terrainDsm = hasDsm();
        TERRAIN_MODES = terrainDsm ? [{label: "DSM", dsm: true}, {label: "DTM", dsm: false}] : null;
        showTerrainModeFn?.();
    });
    // MapLibre loads at most 16 image tiles at a time (8 while the map moves) in one
    // first-in queue for every raster and DEM source, ours included (dem://, slope://...).
    // Slow DEM tiles (the engine server bakes them, 6 connections over HTTP/1.1) held the
    // slots and the basemap waited behind them. The browser still limits each host.
    Object.assign(maplibregl.config, {MAX_PARALLEL_IMAGE_REQUESTS: 64, MAX_PARALLEL_IMAGE_REQUESTS_PER_FRAME: 64});
    const map = new maplibregl.Map({
        container,
        style: {version: 8, sources: {}, layers: []},
        maxPitch: 70,
        // The out-of-view tile cache, sized per zoom level of the view (default 5): it keeps the
        // ancestors that retainCachedAncestors shows in place of a tile not yet loaded.
        maxTileCacheZoomLevels: 12,
        pitch,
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
    map.on("sourcedata", function patch(e) {
        const tm = map.style?.tileManagers?.[e.sourceId];
        if (!tm) return;
        map.off("sourcedata", patch);
        retainCachedAncestors(Object.getPrototypeOf(tm));
    });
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
    // need the local DEM index.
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
            "atmosphere-blend": 0.35,
        });
        // Added once, up front, regardless of whether terrain starts on --
        // an unused raster-dem source fetches no tiles of its own (only
        // map.setTerrain()/a hillshade layer referencing it does), so this
        // costs nothing while terrain is off (see the switcher's terrain toggle).
        if (!map.getSource(terrainSrcId)) map.addSource(terrainSrcId, terrainDemSource(terrainDsm, true));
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
    // No ResizeObserver of our own: MapLibre 6 has one on the container (resize, then a
    // redraw in the same frame; resize() fires "move", so markers follow). A resize()
    // without that redraw cleared the canvas: one empty frame per container resize.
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

// Vector snapshots persist in localStorage (webp data URLs, ~10 KB each); raster
// thumbnails are plain tile URLs and the HTTP cache already covers them.
// The key holds the version, zoom and centre: change any of them and the old
// snapshots are dropped at load. Bump THUMB_V when a style itself changes.
const THUMB_V = 1;
const THUMB_PREFIX = `mapThumb:${THUMB_V}:${THUMB_ZOOM}:${THUMB_CENTER}:`;
const thumbKey = name => THUMB_PREFIX + name;
const storage = {
    keys: () => { try { return Object.keys(localStorage).filter(k => k.startsWith("mapThumb")); } catch { return []; } },
    get: k => { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) {
        try { localStorage.setItem(k, v); return; } catch { /* full or blocked */ }
        // Full: drop our own snapshots (they re-render) and retry once.
        try { this.keys().forEach(x => localStorage.removeItem(x)); localStorage.setItem(k, v); } catch { /* blocked */ }
    },
};
storage.keys().filter(k => !k.startsWith(THUMB_PREFIX)).forEach(k => { try { localStorage.removeItem(k); } catch { /* blocked */ } });

// After the first paint, one basemap at a time, so the cards are ready before a hover.
function warmThumbs(catalog) {
    const idle = window.requestIdleCallback || (f => setTimeout(f, 2000));
    const todo = Object.entries(catalog);
    const next = () => {
        const item = todo.shift();
        if (item) basemapThumb(...item).finally(() => idle(next));
    };
    idle(next);
}

async function loadThumb(name, entry) {
    const saved = storage.get(thumbKey(name));
    if (saved) return `url(${saved})`;
    const center = THUMB_REGION_CENTERS[entry.region] || THUMB_CENTER;
    const desc = await entry.factory(slug(`thumb-${name}`));
    const raster = rasterThumb(desc, center);
    if (raster) return raster;
    const job = thumbQueue.then(() => renderThumb(desc, center));
    thumbQueue = job.catch(() => {});
    const url = await job;
    storage.set(thumbKey(name), url);
    return `url(${url})`;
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
// to a hand-picked default basemap; hovering one pops up that category's
// basemap cards), the overlay chips, and the settings (DEM
// sources). Built as a plain DOM node appended to the map container's
// parent rather than a MapLibre control, so it can be positioned freely by
// the app's CSS (.layer-switcher).
const formatBytes = (b) => b < 1e6 ? `${Math.round(b / 1e3)} kB` : b < 1e9 ? `${Math.round(b / 1e6)} MB` : `${(b / 1e9).toFixed(1)} GB`;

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
    btn.innerHTML = icoHtml("layers");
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
    // With a DSM: off -> DSM -> DTM -> off; the label names the mode.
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
            setTerrainSurface(map, TERRAIN_MODES[next].dsm);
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
    showTerrainModeFn = showTerrainMode;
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
        b.dataset.cat = cat;
        b.addEventListener("click", () => selectCategory(cat));
        catButtons.set(cat, b);
        catRow.appendChild(b);
    }
    Object.entries(TILES_CATEGORIES).forEach(([cat, {label, icon}]) => makeCatButton(cat, label, icon));

    // Hovering a category pops up that category's basemap cards (cached
    // thumbnails, see basemapThumb) over the lists below; click a card to pick.
    const baseList = document.createElement("div");
    baseList.className = "layer-switcher-list";
    baseList.hidden = true;
    let hoverCategory = null;
    function showPreview(cat) {
        hoverCategory = cat;
        baseList.hidden = !cat;
        if (cat) renderBaseList();
    }
    catRow.addEventListener("mouseover", (e) => {
        const cat = e.target.closest(".ls-cat-btn")?.dataset.cat;
        if (cat && cat !== hoverCategory) showPreview(cat);
    });
    const baseMore = document.createElement("div");
    baseMore.className = "ls-base-more";
    baseMore.addEventListener("mouseleave", () => showPreview(null));
    baseMore.append(catRow, baseList);
    panel.append(baseMore);


    // --- Overlays (toggle chips) ---
    const ovHeading = document.createElement("div");
    ovHeading.className = "layer-switcher-title";
    ovHeading.textContent = t("overlays");
    const ovClear = document.createElement("button");
    ovClear.type = "button";
    ovClear.className = "ls-title-btn";
    ovClear.textContent = t("clear");
    ovClear.title = t("clearOverlays");
    // Back to the app's defaultOverlays, in their order (bottom first).
    const defaultNames = defaultOverlays.filter(n => overlayCatalog[n]);
    const isDefaultState = () => [...activeOverlayDescs.keys()].join("\n") === defaultNames.join("\n");
    ovClear.onclick = async (e) => {
        e.stopPropagation();
        [...activeOverlayDescs.keys()].filter(n => !defaultNames.includes(n)).forEach(deactivateOverlay);
        for (const n of defaultNames) {
            if (!activeOverlayDescs.has(n)) await activateOverlay(n).catch(err => flagLayerError(n, err.status));
        }
        setOverlayOrder(defaultNames.filter(n => activeOverlayDescs.has(n)));
        renderLists();
    };
    ovHeading.append(ovClear);
    const ovList = document.createElement("div");
    ovList.className = "ls-overlay-grid";
    panel.append(ovHeading, ovList);

    const settings = document.createElement("details");
    settings.className = "ls-collapsible ls-settings";
    settings.innerHTML = `<summary class="layer-switcher-title">${t("settings")}</summary>`;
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

    // --- Cached data: the server's disk use per kind as one bar over its budget
    // (cache.BUDGET), the list, and the downloads in progress. Measured again every
    // CACHE_POLL_MS while Settings is open and on screen, every second while downloading ---
    // ponytail: the server walks the whole cache each time; poll slower if a big cache makes that slow.
    if (CACHE_USAGE) {
        const cacheRow = document.createElement("div");
        cacheRow.className = "ls-settings-row";
        cacheRow.innerHTML = `<div class="ls-settings-label">${t("cacheUsage")}</div>
            <div class="ls-cache-bar" role="img"></div>
            <div class="ls-dem-list ls-cache-downloads"></div>
            <div class="ls-dem-list"></div>`;
        settings.appendChild(cacheRow);
        const [bar, downloadList, list] = cacheRow.querySelectorAll(".ls-cache-bar, .ls-dem-list");
        const line = (name, value, {cls = "", color = null, title = name} = {}) => {
            const row = document.createElement("div");
            row.className = `ls-dem-row ${cls}`;
            row.innerHTML = `${color ? `<span class="ls-dem-swatch" style="background:${color}"></span>` : ""}<span class="ls-dem-name"></span><span class="ls-dem-res"></span>`;
            const [nameEl, valueEl] = row.querySelectorAll(".ls-dem-name, .ls-dem-res");
            nameEl.textContent = name;
            nameEl.title = title;
            valueEl.textContent = value;
            return row;
        };
        const render = ({items, total, budget, downloads = []}) => {
            const sums = CACHE_GROUPS.map(() => 0);
            items.forEach(i => sums[cacheGroup(i.id)] += i.bytes);
            const scale = Math.max(budget, total);  // over budget until the next trim
            const named = sums.map((bytes, g) => [g, bytes, `${tr(CACHE_GROUPS[g].label)}: ${formatBytes(bytes)}`]).filter(([, bytes]) => bytes);
            bar.replaceChildren(...named.map(([g, bytes, label]) => {
                const seg = document.createElement("span");
                seg.style.cssText = `width:${bytes / scale * 100}%;background:${CACHE_GROUPS[g].color}`;
                seg.title = label;
                return seg;
            }), Object.assign(document.createElement("span"), {className: "ls-cache-free"}));
            bar.ariaLabel = named.map(([, , label]) => label).join(", ");
            const speed = downloads.reduce((sum, d) => sum + d.speed, 0);
            // One row per kind of data: its files together, as one progress bar.
            const byKind = Map.groupBy(downloads, d => d.id);
            downloadList.replaceChildren(...(downloads.length ? [line(t("downloading"), `${formatBytes(speed)}/s`, {cls: "ls-cache-total"})] : []),
                ...[...byKind].map(([id, ds]) => {
                    const sum = (key) => ds.reduce((acc, d) => acc + (d[key] ?? 0), 0);
                    const total = ds.every(d => d.total) ? sum("total") : 0;  // 0: some sizes unknown
                    const row = line(cacheLabel(id), `${t("files", ds.length)} · ${formatBytes(sum("done"))}${total ? ` / ${formatBytes(total)}` : ""} · ${formatBytes(sum("speed"))}/s`,
                        {title: ds.map(d => d.file).join("\n")});
                    const progress = document.createElement("progress");
                    if (total) Object.assign(progress, {max: total, value: sum("done")});  // else indeterminate
                    row.lastChild.before(progress);
                    return row;
                }));
            // By tile type, in the bar's order: the type, then its kinds when it has more than one.
            const sizeOf = (bytes, files) => `${t("files", files)} · ${formatBytes(bytes)}`;
            const files = items.reduce((sum, i) => sum + i.files, 0);
            list.replaceChildren(...CACHE_GROUPS.flatMap(({label, color}, g) => {
                const kinds = items.filter(i => cacheGroup(i.id) === g);
                if (!kinds.length) return [];
                const head = line(tr(label), sizeOf(sums[g], kinds.reduce((sum, i) => sum + i.files, 0)), {cls: "ls-cache-group", color});
                return kinds.length === 1 ? [head] : [head, ...kinds.map(i => line(cacheLabel(i.id), sizeOf(i.bytes, i.files), {cls: "ls-cache-kind"}))];
            }), line(t("total"), `${t("files", files)} · ${t("ofBudget", formatBytes(total), formatBytes(budget))}`, {cls: "ls-cache-total"}));
            return downloads.length;
        };
        // One refresh at a time: a toggle during a fetch joins the running loop.
        let timer, busy = false;
        const refresh = async () => {
            clearTimeout(timer);
            if (busy || !settings.open) return;
            busy = true;
            let downloading = 0;
            if (!document.hidden && settings.checkVisibility()) {
                try {
                    const r = await fetch(CACHE_USAGE);
                    if (!r.ok) throw new Error(r.status);
                    downloading = render(await r.json());
                } catch {
                    list.textContent = t("loadFailed");
                }
            }
            busy = false;
            if (settings.open) timer = setTimeout(refresh, downloading ? 1000 : CACHE_POLL_MS);
        };
        settings.addEventListener("toggle", refresh);
        // Reopening the panel shows fresh numbers at once, not up to CACHE_POLL_MS late.
        btn.addEventListener("click", () => group.classList.contains("open") && refresh());
    }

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
        markCategory(basemapCatalog[name].category);
        activeBaseDesc = desc;
        renderLists();
        await sourcesLoaded(map, desc);
        // Superseded: the newer switch clears the whole stack.
        if (ticket !== baseSwitch) return;
        staleBaseDescs.forEach(d => removeDescriptorFromMap(map, d));
        staleBaseDescs = [];
    };

    const activeOverlayDescs = new Map();
    // Colour key of each active overlay that has `legend`: {unit, stops: [[value, css colour]]}
    // (a gradient, min and max labelled) or {classes: [[label, css colour]]} (swatches),
    // or its own `control(map, desc)` element (e.g. the Hillshade's time picker).
    const legends = document.createElement("div");
    legends.className = "ls-legends";
    map.getContainer().parentElement.appendChild(legends);
    const renderLegends = () => {
        legends.replaceChildren(...[...activeOverlayDescs].filter(([n]) => overlayCatalog[n].legend || overlayCatalog[n].control).map(([name, desc]) => {
            const {legend, control} = overlayCatalog[name];
            const {unit = "", stops, classes} = legend || {};
            const box = document.createElement("div");
            box.className = "ls-legend";
            const title = document.createElement("b");
            title.textContent = name;
            box.append(title);
            if (control) {
                box.append(control(map, desc));
            } else if (classes) {
                const grid = document.createElement("div");
                grid.className = "ls-legend-classes";
                classes.forEach(([label, color]) => {
                    const row = document.createElement("span");
                    row.innerHTML = `<i style="background:${color}"></i>`;
                    row.append(label);
                    grid.append(row);
                });
                box.append(grid);
            } else {
                const [lo, hi] = [stops[0][0], stops.at(-1)[0]];
                const bar = document.createElement("div");
                bar.className = "ls-legend-bar";
                bar.style.background = `linear-gradient(to right, ${stops.map(([v, c]) => `${c} ${(v - lo) / (hi - lo) * 100}%`).join(", ")})`;
                const labels = document.createElement("div");
                labels.className = "ls-legend-labels";
                labels.innerHTML = `<span>${lo}${unit}</span><span>${hi}${unit}</span>`;
                box.append(bar, labels);
            }
            return box;
        }));
    };
    const activateOverlay = async (name) => {
        layerErrors.delete(name);
        const desc = await overlayCatalog[name].factory(slug(`ov-${name}`));
        await addDescriptorToMap(map, desc, mapLayerFloor || undefined);
        desc.detach = desc.attach?.(map);  // an overlay's own map listeners (e.g. data that follows the view)
        activeOverlayDescs.set(name, desc);
        renderLegends();
        renderLists();
    };
    // Z-order = activeOverlayDescs order (first = bottom), set by dragging the
    // chips (see renderLists); the legends follow the same order.
    const setOverlayOrder = (names) => {
        const descs = names.map(n => [n, activeOverlayDescs.get(n)]);
        activeOverlayDescs.clear();
        for (const [n, d] of descs) {
            activeOverlayDescs.set(n, d);
            for (const l of d.layers || []) if (map.getLayer(l.id)) map.moveLayer(l.id, mapLayerFloor || undefined);
        }
        renderLegends();
    };
    const deactivateOverlay = (name) => {
        const desc = activeOverlayDescs.get(name);
        if (desc) removeDescriptorFromMap(map, desc);
        desc?.detach?.();
        activeOverlayDescs.delete(name);
        renderLegends();
        renderLists();
    };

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
        if (e.sourceId === terrainSrcId || e.sourceId === TERRAIN_ALT_ID) {
            terrainBtn.classList.add("error");
            terrainBtn.title = t("terrainError", status);
            return;
        }
        const owns = (desc) => desc && e.sourceId in (desc.sources || {});
        const name = owns(activeBaseDesc) ? activeBaseName
            : [...activeOverlayDescs].find(([, desc]) => owns(desc))?.[0];
        if (name && !layerErrors.has(name)) flagLayerError(name, status);
    });

    function renderBaseList() {
        const baseEntries = sortEntries(Object.entries(basemapCatalog).filter(([, e]) => e.category === (hoverCategory || selectedCategory)));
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
            basemapThumb(name, entry).then(bg => {
                if (!bg) return;
                thumb.innerHTML = "";
                thumb.style.backgroundImage = bg;
            });
            baseList.appendChild(card);
        });
    }

    // Button face: the active basemap's snapshot, with the active overlays' icons on top.
    function updateBtn() {
        const base = activeBaseName && basemapCatalog[activeBaseName];
        const counts = new Map();
        for (const n of activeOverlayDescs.keys()) { const i = overlayCatalog[n].icon; if (i) counts.set(i, (counts.get(i) || 0) + 1); }
        const all = [...counts];
        const shown = all.length > 4 ? all.slice(0, 3) : all;
        const icons = shown.map(([i, c]) => `<span class="ls-btn-ico">${icoHtml(i)}${c > 1 ? `<sup>${c}</sup>` : ""}</span>`);
        if (all.length > 4) icons.push(`<span class="ls-btn-ico more">+${all.length - 3}</span>`);
        btn.innerHTML = (base ? "" : icoHtml("layers")) + (icons.length ? `<span class="ls-btn-ov">${icons.join("")}</span>` : "");
        btn.style.backgroundImage = "";
        if (base) basemapThumb(activeBaseName, base).then(bg => { if (bg && base === basemapCatalog[activeBaseName]) btn.style.backgroundImage = bg; });
    }

    function renderLists() {
        updateBtn();
        ovClear.hidden = isDefaultState();
        if (!baseList.hidden) renderBaseList();

        // Active ones first, in stacking order, then a line, then the rest.
        const rest = sortEntries(Object.entries(overlayCatalog).filter(([n]) => !activeOverlayDescs.has(n)));
        const overlayEntries = [...[...activeOverlayDescs.keys()].map(n => [n, overlayCatalog[n]]), ...rest];
        ovList.innerHTML = "";
        overlayEntries.forEach(([name, entry]) => {
            const row = buildRow(name, entry, activeOverlayDescs.has(name), (n) => {
                return activeOverlayDescs.has(n) ? deactivateOverlay(n) : activateOverlay(n);
            });
            row.draggable = true;
            row.ondragstart = (e) => {
                e.dataTransfer.setData("text/plain", name);
                drag = {name, el: row};
                ovList.classList.add("sorting");
                requestAnimationFrame(() => row.classList.add("dragging"));
            };
            // Cancelled (no drop): put everything back.
            row.ondragend = () => {
                ovList.classList.remove("sorting");
                if (drag) { drag = null; renderLists(); }
            };
            ovList.appendChild(row);
        });
        // Always there (hidden by CSS while a side is empty and nothing is dragged):
        // chips before it are on, after it off.
        const sep = Object.assign(document.createElement("div"), {className: "ls-overlay-sep"});
        ovList.insertBefore(sep, ovList.children[activeOverlayDescs.size] || null);
    }

    let drag = null;
    // FLIP: run a DOM move, then slide each chip from where it is drawn now to its new spot.
    function flipMove(mutate) {
        const rows = [...ovList.children];
        const old = new Map(rows.map(r => [r, r.getBoundingClientRect()]));
        mutate();
        for (const r of rows) {
            r.getAnimations().forEach(a => a.cancel());
            const o = old.get(r), n = r.getBoundingClientRect();
            const dx = o.left - n.left, dy = o.top - n.top;
            if (dx || dy) r.animate([{transform: `translate(${dx}px, ${dy}px)`}, {transform: "none"}], {duration: 180, easing: "cubic-bezier(.2,.8,.2,1)"});
        }
    }
    const isOnSide = (r, sep) => !!(r.compareDocumentPosition(sep) & Node.DOCUMENT_POSITION_FOLLOWING);
    // The pointer's side of the line picks on/off; in that side, the nearest chip (layout
    // position, not the animated one) and the pointer's half of it pick the gap.
    ovList.ondragover = (e) => {
        if (!drag) return;
        e.preventDefault();
        const sep = ovList.querySelector(".ls-overlay-sep");
        const g = ovList.getBoundingClientRect();
        const x = e.clientX - g.left, y = e.clientY - g.top;
        const on = y < sep.offsetTop + sep.offsetHeight / 2;
        const rows = [...ovList.children].filter(r => r.dataset.name && r !== drag.el && isOnSide(r, sep) === on);
        const dist = (r) => Math.hypot(x - r.offsetLeft - r.offsetWidth / 2, 2 * (y - r.offsetTop - r.offsetHeight / 2));
        let ref = on ? sep : sep.nextSibling;
        if (rows.length) {
            const near = rows.reduce((a, r) => dist(r) < dist(a) ? r : a);
            ref = x > near.offsetLeft + near.offsetWidth / 2 ? near.nextSibling : near;
        }
        if (ref !== drag.el && ref !== drag.el.nextSibling) flipMove(() => ovList.insertBefore(drag.el, ref));
    };
    ovList.ondrop = async (e) => {
        e.preventDefault();
        const d = drag;
        drag = null;
        if (!d) return;
        const sep = ovList.querySelector(".ls-overlay-sep");
        const wasOn = activeOverlayDescs.has(d.name);
        try {
            if (isOnSide(d.el, sep)) {
                const kids = [...ovList.children];
                const names = kids.slice(0, kids.indexOf(sep)).map(r => r.dataset.name);
                if (!wasOn) await activateOverlay(d.name);
                setOverlayOrder(names);
            } else if (wasOn) deactivateOverlay(d.name);
        } catch (err) { flagLayerError(d.name, err.status); }
        renderLists();
    };

    // Highlights the category button; the active basemap's category follows every switch.
    function markCategory(cat) {
        if (!cat) return;
        selectedCategory = cat;
        catButtons.forEach((b, name) => b.classList.toggle("active", name === cat));
    }
    function selectCategory(cat) {
        markCategory(cat);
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
    warmThumbs(basemapCatalog);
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
        .then(() => Promise.all(defaultNames.map(n => activateOverlay(n).catch(err => flagLayerError(n, err.status)))))
        // Loaded in parallel, so they finish in any order: stack them as listed.
        .then(() => { setOverlayOrder(defaultNames.filter(n => activeOverlayDescs.has(n))); renderLists(); });
}

// A tooltip Popup, styled via .map-tooltip-popup in engine.css
// (pointer-events: none). An app reuses one per kind of tooltip, moving and
// rewriting it with showTooltipPopup.
// The tip sits 12px below the old box edge, matching the offsets callers pass.
const TOOLTIP_TIP_OFFSET = 12;

export function newTooltipPopup() {
    return new maplibregl.Popup({
        closeButton: false, closeOnClick: false, closeOnMove: false,
        focusAfterOpen: false, maxWidth: "none", className: "map-tooltip-popup",
    });
}

export function showTooltipPopup(popup, latlng, html, opts) {
    const [dx, dy] = (opts && opts.offset) || [0, 0];
    popup.setOffset([dx, dy + TOOLTIP_TIP_OFFSET]).setLngLat([latlng.lng, latlng.lat]).setHTML(html);
    if (!popup.isOpen()) popup.addTo(engineMap);
}

// The pinned POI-signpost tooltip (see showPoiSignTooltip in poi.js): its own
// Popup so both can be shown at once, and it only ever closes via an
// explicit hidePinnedTooltip() call (showMilestone/closePoi).
export function showPinnedTooltip(latlng, html, opts) {
    showTooltipPopup(pinnedPopup || (pinnedPopup = newTooltipPopup()), latlng, html, opts);
}

export function hidePinnedTooltip() {
    if (pinnedPopup) pinnedPopup.remove();
}
