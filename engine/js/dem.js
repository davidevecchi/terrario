// ---- MapTiler key + composite DEM (3D terrain, Elevation, Slope) ----

import {t} from "./i18n.js";

// MapTiler API key: used by the terrain-RGB DEM fallback below and by the
// catalog's needsApiKey entries. Restricted to the app's origin(s) in the
// MapTiler dashboard, so it's fine to ship client-side. It's shared by every
// visitor and rate-limited on MapTiler's end, though -- a visitor can
// override it with their own free-tier key (the switcher's settings row) if
// the shared one ever gets throttled.
//
// Everything app-specific is set once by configureDem() (called from
// initMap) before any tile or layer is requested:
//   storagePrefix  localStorage key prefix for the visitor's key/DEM links
//   envUrl         where the shared key comes from (`MAPTILER_API_KEY=` line)
//   localDemDir    folder with baked terrain tiles + index.json, or null
let maptilerKeyStorageKey = "mapengine.maptilerApiKey";
let customDemStorageKey = "mapengine.demSources";
let envMaptilerApiKey;
let localDemDir = null;
// {minzoom, maxzoom, tiles: ["z/x/y", ...], sources: [{name, resolution,
// attribution, color}], coverage: FeatureCollection} -- null when not built.
let LOCAL_DEM = null;

export async function configureDem({storagePrefix = "mapengine.", envUrl = ".env", localDemDir: dir = null} = {}) {
    maptilerKeyStorageKey = `${storagePrefix}maptilerApiKey`;
    customDemStorageKey = `${storagePrefix}demSources`;
    localDemDir = dir;
    [envMaptilerApiKey, LOCAL_DEM] = await Promise.all([
        fetch(envUrl)
            .then(r => r.ok ? r.text() : "")
            .then(text => text.match(/^MAPTILER_API_KEY=(.+)$/m)?.[1].trim())
            .catch(() => undefined),
        dir && fetch(`${dir}/index.json`)
            .then(r => r.ok ? r.json() : null)
            .then(idx => idx && {...idx, tileSet: new Set(idx.tiles)})
            .catch(() => null),
    ]);
}

export function getMaptilerApiKey() {
    return localStorage.getItem(maptilerKeyStorageKey)?.trim() || envMaptilerApiKey;
}

export function getCustomMaptilerApiKey() {
    return localStorage.getItem(maptilerKeyStorageKey) || "";
}

export function setCustomMaptilerApiKey(key) {
    const trimmed = key.trim();
    if (trimmed) localStorage.setItem(maptilerKeyStorageKey, trimmed);
    else localStorage.removeItem(maptilerKeyStorageKey);
}

// ---- DEM: one composite elevation model for 3D terrain, Elevation, Slope ----
//
// "dem://{z}/{x}/{y}" (see demTile) resolves each tile from the first
// source that has it, best first:
//   1. high-res LiDAR tiles baked by the app (localDemDir, listed in its
//      index.json -- sterrario's scripts/build_dem.py)
//   2. custom links added in the layer menu (settings > DEM sources)
//   3. MapTiler's global ~30m terrain-RGB
// Every tile is decoded to heights and re-encoded as DEM_DIM px Mapbox
// terrain-RGB: one raster-dem source needs one encoding and one tile size
// (MapLibre throws on mismatched neighbor dims when backfilling borders).
export const DEM_DIM = 256;
const MAPTILER_ATTRIBUTION = "&copy; <a href=\"https://www.maptiler.com/copyright/\" target=\"_blank\">MapTiler</a> &copy; OpenStreetMap contributors";

// Pre-filled until the visitor edits the list. Mapterhorn composites the
// open national LiDAR DTMs (AT/SI/SK 1 m up to z16, Alto Adige 2.5 m z15,
// Trentino 5 m z14, TINITALY 10 m elsewhere in Italy) over Copernicus 30 m
// (z12, global). Its tiles 404 above each area's own max zoom -- see
// demHeights' walk-down.
const DEFAULT_DEM_LINKS = [{
    name: "Mapterhorn", resolution: "1–30 m",
    tiles: "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp", encoding: "terrarium", tileSize: 512,
    minzoom: 0, maxzoom: 16, basezoom: 12, bounds: null,
    attribution: "<a href=\"https://mapterhorn.com/attribution\" target=\"_blank\">&copy; Mapterhorn</a>",
}];

export function getCustomDemSources() {
    try { return JSON.parse(localStorage.getItem(customDemStorageKey)) ?? DEFAULT_DEM_LINKS; } catch { return DEFAULT_DEM_LINKS; }
}

export function setCustomDemSources(list) {
    localStorage.setItem(customDemStorageKey, JSON.stringify(list));
}

// A custom link is either an XYZ template ({z}/{x}/{y}) or a TileJSON URL
// (which also brings bounds/zooms/encoding). Templates are assumed global.
export async function resolveDemLink(url, encoding) {
    url = url.trim();
    if (!/^https?:\/\//.test(url)) throw new Error(t("needHttpUrl"));
    let def = {tiles: url, minzoom: 0, maxzoom: 14, bounds: null};
    if (!url.includes("{z}")) {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`TileJSON: HTTP ${res.status}`);
        const tj = await res.json();
        if (!tj.tiles?.[0]) throw new Error(t("tileJsonNoTiles"));
        def = {tiles: new URL(tj.tiles[0], url).href.replace(/%7B/g, "{").replace(/%7D/g, "}"),
               minzoom: tj.minzoom ?? 0, maxzoom: tj.maxzoom ?? 14, bounds: tj.bounds || null,
               tileSize: tj.tileSize ?? 256, attribution: tj.attribution};
        encoding = tj.encoding || encoding;
        if (tj.name) def.name = tj.name;
    }
    return {name: def.name || new URL(url).hostname, encoding, ...def};
}

// Everything the layer menu lists, best first; `global` ones have no outline.
export function demSourceList() {
    return [
        ...(LOCAL_DEM?.sources || []).map(s => ({...s, kind: "local"})),
        ...getCustomDemSources().map((s, i) => ({...s, kind: "custom", index: i, color: CUSTOM_DEM_COLORS[i % CUSTOM_DEM_COLORS.length], global: !s.bounds})),
        {name: "MapTiler Terrain", resolution: "~30 m", kind: "maptiler", global: true},
    ];
}
const CUSTOM_DEM_COLORS = ["#e040fb", "#00bcd4", "#ff9800", "#8bc34a"];

// Outlines for the "show coverage" toggles, one feature per source name.
export function demCoverage() {
    const features = [...(LOCAL_DEM?.coverage.features || [])];
    for (const s of demSourceList()) {
        if (s.kind !== "custom" || !s.bounds) continue;
        const [w, s_, e, n] = s.bounds;
        features.push({type: "Feature", properties: {name: s.name, color: s.color},
            geometry: {type: "Polygon", coordinates: [[[w, s_], [e, s_], [e, n], [w, n], [w, s_]]]}});
    }
    return {type: "FeatureCollection", features};
}

const tileLon = (x, z) => x / 2 ** z * 360 - 180;
const tileLat = (y, z) => Math.atan(Math.sinh(Math.PI * (1 - 2 * y / 2 ** z))) * 180 / Math.PI;

// Fetchable sources for one tile: {url(z,x,y), encoding, zoom} where `zoom`
// is the zoom actually fetched (an ancestor when z is past the source's max).
function demCandidates(z, x, y) {
    const out = [];
    if (LOCAL_DEM && z >= LOCAL_DEM.minzoom) {
        const zz = Math.min(z, LOCAL_DEM.maxzoom), d = z - zz;
        if (LOCAL_DEM.tileSet.has(`${zz}/${x >> d}/${y >> d}`)) {
            out.push({tiles: `${localDemDir}/{z}/{x}/{y}.webp`, encoding: "mapbox", zoom: zz, basezoom: zz});
        }
    }
    for (const s of getCustomDemSources()) {
        if (z < s.minzoom) continue;
        if (s.bounds) {
            const [w, so, e, n] = s.bounds;
            if (tileLon(x + 1, z) < w || tileLon(x, z) > e || tileLat(y, z) < so || tileLat(y + 1, z) > n) continue;
        }
        // A 512px tile one zoom up has this zoom's 256px resolution.
        const zoom = Math.max(0, Math.min(z - (s.tileSize === 512 ? 1 : 0), s.maxzoom));
        out.push({tiles: s.tiles, encoding: s.encoding, zoom, basezoom: Math.min(zoom, s.basezoom ?? zoom)});
    }
    out.push({tiles: `https://api.maptiler.com/tiles/terrain-rgb-v2/{z}/{x}/{y}.webp?key=${getMaptilerApiKey()}`, encoding: "mapbox", zoom: Math.min(z, 14), basezoom: Math.min(z, 14)});
    return out;
}

async function fetchHeights(url, encoding, signal) {
    const res = await fetch(url, {signal});
    if (!res.ok) throw Object.assign(new Error(`DEM ${res.status}`), {status: res.status});
    const img = await createImageBitmap(await res.blob(), {premultiplyAlpha: "none", colorSpaceConversion: "none"});
    const n = img.width;
    const ctx = new OffscreenCanvas(n, n).getContext("2d", {willReadFrequently: true});
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, n, n).data;
    const h = new Float32Array(n * n);
    for (let i = 0; i < h.length; i++) {
        const [r, g, b] = [d[4 * i], d[4 * i + 1], d[4 * i + 2]];
        h[i] = encoding === "terrarium" ? r * 256 + g + b / 256 - 32768 : -10000 + (r * 65536 + g * 256 + b) * 0.1;
    }
    return {h, n};
}

// Bilinear resample of an ancestor tile `d` zooms up (d = 0: same tile,
// maybe a different pixel size) into this tile's DEM_DIM x DEM_DIM grid.
function resampleHeights({h, n}, x, y, d) {
    if (d === 0 && n === DEM_DIM) return h;
    const s = 2 ** d, ox = x % s, oy = y % s;
    const out = new Float32Array(DEM_DIM * DEM_DIM);
    const at = (c, r) => h[Math.min(n - 1, Math.max(0, r)) * n + Math.min(n - 1, Math.max(0, c))];
    for (let j = 0; j < DEM_DIM; j++) {
        const v = (oy + (j + 0.5) / DEM_DIM) / s * n - 0.5, r = Math.floor(v), fy = v - r;
        for (let i = 0; i < DEM_DIM; i++) {
            const u = (ox + (i + 0.5) / DEM_DIM) / s * n - 0.5, c = Math.floor(u), fx = u - c;
            out[j * DEM_DIM + i] = (at(c, r) * (1 - fx) + at(c + 1, r) * fx) * (1 - fy)
                + (at(c, r + 1) * (1 - fx) + at(c + 1, r + 1) * fx) * fy;
        }
    }
    return out;
}

// First source that answers wins; a failing custom link (CORS, 404, dead
// host) just falls through. MapTiler's error (with .status) is what's left
// to surface when nothing answered -- see map.js's auth/quota flags.
async function demHeights(z, x, y, signal) {
    let lastErr;
    for (const c of demCandidates(z, x, y)) {
        // A 404 above the source's basezoom means "no data this deep here"
        // (Mapterhorn's max zoom varies by country): retry the parent.
        // ponytail: one 404 per zoom level per tile, no memo -- cache the
        // learned max zoom per area if the extra requests ever matter.
        for (let zoom = c.zoom; zoom >= c.basezoom; zoom--) {
            const d = z - zoom;
            const url = c.tiles.replace("{z}", zoom).replace("{x}", x >> d).replace("{y}", y >> d);
            try {
                return resampleHeights(await fetchHeights(url, c.encoding, signal), x, y, d);
            } catch (err) {
                if (signal.aborted) throw err;
                lastErr = err;
                if (err.status !== 404) break;
            }
        }
    }
    throw lastErr;
}

const parseTileUrl = (url) => url.replace(/^\w+:\/\//, "").split("/").map(Number);

async function demTile({url}, abortController) {
    const h = await demHeights(...parseTileUrl(url), abortController.signal);
    const ctx = new OffscreenCanvas(DEM_DIM, DEM_DIM).getContext("2d");
    const img = ctx.createImageData(DEM_DIM, DEM_DIM);
    for (let i = 0; i < h.length; i++) {
        const v = Math.max(0, Math.round((h[i] + 10000) * 10));
        img.data.set([v >> 16 & 255, v >> 8 & 255, v & 255, 255], 4 * i);
    }
    ctx.putImageData(img, 0, 0);
    return {data: await (await ctx.canvas.convertToBlob()).arrayBuffer()};
}

// Slope-angle classes, avalanche-map style; below the lowest is transparent.
const SLOPE_CLASSES = [[45, [160, 0, 200]], [40, [230, 0, 30]], [35, [255, 155, 0]], [30, [255, 225, 0]]];

// MapLibre has no slope layer, so "slope://{z}/{x}/{y}" tiles are computed
// from the same composite heights: Horn 3x3 gradient, classified, PNG.
// Edge pixels clamp to the tile (no neighbor tiles): the clamped side's
// difference then spans one cell instead of two, so it's doubled back.
async function slopeTile({url}, abortController) {
    const [z, x, y] = parseTileUrl(url);
    const h = await demHeights(z, x, y, abortController.signal);
    const n = DEM_DIM;
    const lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + 0.5) / 2 ** z)));
    const cell8 = 8 * 40075016.686 * Math.cos(lat) / (n * 2 ** z);
    const at = (c, r) => h[Math.min(n - 1, Math.max(0, r)) * n + Math.min(n - 1, Math.max(0, c))];
    const ctx = new OffscreenCanvas(n, n).getContext("2d");
    const img = ctx.createImageData(n, n);
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        const fx = c === 0 || c === n - 1 ? 2 : 1, fy = r === 0 || r === n - 1 ? 2 : 1;
        const dx = fx * (at(c + 1, r - 1) + 2 * at(c + 1, r) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c - 1, r) - at(c - 1, r + 1)) / cell8;
        const dy = fy * (at(c - 1, r + 1) + 2 * at(c, r + 1) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c, r - 1) - at(c + 1, r - 1)) / cell8;
        const deg = Math.atan(Math.hypot(dx, dy)) * 180 / Math.PI;
        const rgb = SLOPE_CLASSES.find(([min]) => deg >= min)?.[1];
        if (rgb) img.data.set([...rgb, 255], 4 * (r * n + c));
    }
    ctx.putImageData(img, 0, 0);
    return {data: await (await ctx.canvas.convertToBlob()).arrayBuffer()};
}

// Registered lazily: window.maplibregl isn't guaranteed at module eval.
let demProtocolsReady = false;
export function ensureDemProtocols() {
    if (demProtocolsReady) return;
    maplibregl.addProtocol("dem", demTile);
    maplibregl.addProtocol("slope", slopeTile);
    demProtocolsReady = true;
}

export const demMaxZoom = () => Math.max(14, LOCAL_DEM?.maxzoom ?? 0, ...getCustomDemSources().map(s => s.maxzoom + (s.tileSize === 512 ? 1 : 0)));

export function demAttribution() {
    const credits = [...(LOCAL_DEM?.sources || []), ...getCustomDemSources()].map(s => s.attribution).filter(Boolean);
    return [...credits, MAPTILER_ATTRIBUTION].join(" &middot; ");
}

// The composite DEM as a raster-dem source -- the one map.setTerrain() (see
// initMap) extrudes, and what the Elevation overlay tints. A function since
// its zoom range follows the current custom links (rebuilt on change, see
// map.js's reloadTerrainSource).
export const TERRAIN_DEM_SOURCE_ID = "terrain-dem";
export function terrainDemSource() {
    ensureDemProtocols();
    return {
        type: "raster-dem",
        tiles: ["dem://{z}/{x}/{y}"],
        tileSize: DEM_DIM,
        maxzoom: demMaxZoom(),
        encoding: "mapbox",
        attribution: demAttribution(),
    };
}
