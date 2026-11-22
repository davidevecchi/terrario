// ---- Map layer catalog: basemap/overlay data (name, icon, description, tiles, attribution) ----
//
// Every selectable basemap/overlay lives here as one entry keyed by its
// display name, bundling everything the layer switcher (js/map-layers.js's
// buildLayerSwitcher) needs to show and activate it: `icon` (a Material
// Symbols name from poi-icons.js's ICO_CODEPOINT), `description` (native
// browser tooltip text), and `factory`, a `(id) => descriptor |
// Promise<descriptor>` producing a small fragment of a MapLibre style
// (`{ sources, layers, sprite?, glyphs? }`) keyed by the caller's own `id`.
// Previously these three facets (icon/description/tiles+attribution) lived
// in three separate dicts (LAYER_ICON/LAYER_DESCRIPTIONS/BASEMAPS|OVERLAYS)
// that all had to be kept in sync by hand, one entry per real-world layer.

// MapTiler API key (project "Sterrario") -- only used for the terrain-RGB
// DEM source below (map.setTerrain() in map-layers.js's initMap), not for
// any of the free/keyless basemaps above/below. Restricted to this app's
// origin(s) in the MapTiler dashboard, so it's fine to ship client-side.
// It's shared by every visitor and rate-limited on MapTiler's end, though --
// a visitor can override it with their own free-tier key (see the "Chiave
// MapTiler" row in map-layers.js's buildLayerSwitcher) if the shared one
// ever gets throttled.
const MAPTILER_API_KEY_STORAGE_KEY = "sterrario.maptilerApiKey";

// The shared key, from the `MAPTILER_API_KEY=` line of the .env served
// next to index.html, if there is one.
const ENV_MAPTILER_API_KEY = await fetch(".env")
    .then(r => r.ok ? r.text() : "")
    .then(text => text.match(/^MAPTILER_API_KEY=(.+)$/m)?.[1].trim())
    .catch(() => undefined);

function getMaptilerApiKey() {
    return localStorage.getItem(MAPTILER_API_KEY_STORAGE_KEY)?.trim() || ENV_MAPTILER_API_KEY;
}

export function getCustomMaptilerApiKey() {
    return localStorage.getItem(MAPTILER_API_KEY_STORAGE_KEY) || "";
}

export function setCustomMaptilerApiKey(key) {
    const trimmed = key.trim();
    if (trimmed) localStorage.setItem(MAPTILER_API_KEY_STORAGE_KEY, trimmed);
    else localStorage.removeItem(MAPTILER_API_KEY_STORAGE_KEY);
}

// ---- DEM: one composite elevation model for 3D terrain, Elevation, Slope ----
//
// "dem://{z}/{x}/{y}" (see demTile) resolves each tile from the first
// source that has it, best first:
//   1. high-res LiDAR tiles baked along the track corridors by
//      scripts/build_dem.py (data/.generated/dem/, listed in its index.json)
//   2. custom links added in the layer menu (Impostazioni > Sorgenti DEM)
//   3. MapTiler's global ~30m terrain-RGB
// Every tile is decoded to heights and re-encoded as DEM_DIM px Mapbox
// terrain-RGB: one raster-dem source needs one encoding and one tile size
// (MapLibre throws on mismatched neighbor dims when backfilling borders).
const DEM_DIM = 256;
const LOCAL_DEM_DIR = "data/.generated/dem";
const CUSTOM_DEM_STORAGE_KEY = "sterrario.demSources";
const MAPTILER_ATTRIBUTION = "&copy; <a href=\"https://www.maptiler.com/copyright/\" target=\"_blank\">MapTiler</a> &copy; OpenStreetMap contributors";

// {minzoom, maxzoom, tiles: ["z/x/y", ...], sources: [{name, resolution,
// attribution, color}], coverage: FeatureCollection} -- null when not built.
const LOCAL_DEM = await fetch(`${LOCAL_DEM_DIR}/index.json`)
    .then(r => r.ok ? r.json() : null)
    .then(idx => idx && {...idx, tileSet: new Set(idx.tiles)})
    .catch(() => null);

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
    try { return JSON.parse(localStorage.getItem(CUSTOM_DEM_STORAGE_KEY)) ?? DEFAULT_DEM_LINKS; } catch { return DEFAULT_DEM_LINKS; }
}

export function setCustomDemSources(list) {
    localStorage.setItem(CUSTOM_DEM_STORAGE_KEY, JSON.stringify(list));
}

// A custom link is either an XYZ template ({z}/{x}/{y}) or a TileJSON URL
// (which also brings bounds/zooms/encoding). Templates are assumed global.
export async function resolveDemLink(url, encoding) {
    url = url.trim();
    if (!/^https?:\/\//.test(url)) throw new Error("Serve un URL http(s)");
    let def = {tiles: url, minzoom: 0, maxzoom: 14, bounds: null};
    if (!url.includes("{z}")) {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`TileJSON: HTTP ${res.status}`);
        const tj = await res.json();
        if (!tj.tiles?.[0]) throw new Error("TileJSON senza 'tiles'");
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
            out.push({tiles: `${LOCAL_DEM_DIR}/{z}/{x}/{y}.webp`, encoding: "mapbox", zoom: zz, basezoom: zz});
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
// to surface when nothing answered -- see map-layers.js's auth/quota flags.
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
function ensureDemProtocols() {
    if (demProtocolsReady) return;
    maplibregl.addProtocol("dem", demTile);
    maplibregl.addProtocol("slope", slopeTile);
    demProtocolsReady = true;
}

const demMaxZoom = () => Math.max(14, LOCAL_DEM?.maxzoom ?? 0, ...getCustomDemSources().map(s => s.maxzoom + (s.tileSize === 512 ? 1 : 0)));

function demAttribution() {
    const credits = [...(LOCAL_DEM?.sources || []), ...getCustomDemSources()].map(s => s.attribution).filter(Boolean);
    return [...credits, MAPTILER_ATTRIBUTION].join(" &middot; ");
}

// The composite DEM as a raster-dem source -- the one map.setTerrain() (see
// initMap) extrudes, and what the Elevation overlay tints. A function since
// its zoom range follows the current custom links (rebuilt on change, see
// map-layers.js's reloadTerrainSource).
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

// Every selectable basemap, all free/keyless tile services -- shown to the
// user via the custom layer switcher's basemap panel (see
// buildLayerSwitcher, called from initMap), alphabetically (panel rows
// follow this dict's own key order). "Esri Satellite" no longer needs to
// stay first -- initMap looks it up by name for the default layer
// regardless of where it falls alphabetically.
export const BASEMAPS = {
    // "basemap.at": {icon: "fiber_new", description: "Mappa ufficiale austriaca, dettagliata ma solo per il territorio austriaco", factory: null},
    // "basemap.at Grayscale": {icon: "fiber_new", description: "Come basemap.at ma in scala di grigi, solo Austria", factory: null},
    // "basemap.at Orthophoto": {icon: "fiber_new", description: "Ortofoto aerea ufficiale a 30cm, solo Austria", factory: null},
    // "CartoDB Dark Matter": {
    //     icon: "fiber_new",
    //     description: "Stile vettoriale scuro e minimale, ottimo contrasto per le tracce colorate",
    //     // "CartoDB Voyager": vectorStyleBasemap("https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json"),
    //     factory: null,
    // },
    // "CartoDB Positron": {
    //     icon: "map",
    //     description: "Stile vettoriale chiaro e minimale, fa risaltare le tracce",
    //     factory: tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/light_nolabels/{z}/{x}/{y}{r}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    //     }),
    // },
    // "CartoDB Voyager": {
    //     icon: "map",
    //     description: "Chiaro e tenue, con strade, edifici ed etichette",
    //     factory: tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager_nolabels/{z}/{x}/{y}{r}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    //     }),
    // },
    "CyclOSM": {
        icon: "forest",
        description: "Pensato per il ciclismo, evidenzia piste e percorsi ciclabili",
        factory: tileLayer("https://{s}.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; CyclOSM",
        }),
    },
    // "EOX Sentinel-2 Cloudless": {
    //     icon: "satellite_alt",
    //     description: "Composito satellitare Sentinel-2 privo di nuvole",
    //     factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg", {
    //         maxZoom: 19,
    //         attribution: "Sentinel-2 cloudless by <a href=\"https://s2maps.eu\" target=\"_blank\">EOX IT Services GmbH</a> (Contains modified Copernicus Sentinel data)",
    //     }),
    // },
    "EOX Terrain": {
        icon: "altitude",
        description: "Ombreggiatura rilievo scura su scala globale",
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/terrain_3857/default/g/{z}/{y}/{x}.jpg", {
            maxZoom: 13,
            attribution: "&copy; EOX",
        }),
    },
    "EOX Hillshade": {
        icon: "altitude",
        description: "Rilievo ombreggiato chiaro e uniforme su scala globale",
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/terrain-light_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg", {
            maxZoom: 13,
            attribution: "Terrain Light { Data &copy; OpenStreetMap contributors and others, Rendering &copy; <a href=\"https://eox.at\" target=\"_blank\">EOX</a>",
        }),
    },
    // "Esri Canvas Dark": {icon: "fiber_new", description: "Base scura minimale con soli confini ed etichette essenziali", factory: layerPair(
    //   "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    //   { maxZoom: 19, attribution: "Tiles &copy; Esri &mdash; Source: Esri" },
    //   "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    //   { maxZoom: 19, attribution: "Tiles &copy; Esri &mdash; Source: Esri" },
    // )},
    // "Esri Canvas Light": {icon: "fiber_new", description: "Base chiara minimale con soli confini ed etichette essenziali", factory: layerPair(
    //   "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    //   { maxZoom: 19, attribution: "Tiles &copy; Esri &mdash; Source: Esri" },
    //   "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    //   { maxZoom: 19, attribution: "Tiles &copy; Esri &mdash; Source: Esri" },
    // )},
    "Esri NatGeo": {
        icon: "history_edu",
        description: "Stile cartografico in stile National Geographic",
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/NatGeo_World_Map/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 12,
            attribution: "Tiles &copy; Esri &mdash; Source: National Geographic, Esri, DeLorme, NAVTEQ",
        }),
    },
    "Esri Ocean": {
        icon: "water",
        description: "Pensata per la batimetria marina, poco dettaglio in montagna",
        factory: layerPair(
            "https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}",
            {maxZoom: 10, attribution: "Tiles &copy; Esri &mdash; Source: Esri, GEBCO, NOAA, National Geographic"},
            "https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}",
            {maxZoom: 10, attribution: "Tiles &copy; Esri &mdash; Source: Esri, GEBCO, NOAA, National Geographic"},
        ),
    },
    "Esri Satellite": {
        icon: "satellite_alt",
        description: "Immagini satellitari/aeree",
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community",
        }),
    },
    // "Esri Shaded Relief": {icon: "fiber_new", description: "Solo rilievo ombreggiato del terreno, senza strade o etichette", factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile/{z}/{y}/{x}", {
    //   maxZoom: 19,
    //   attribution: "Tiles &copy; Esri &mdash; Source: Esri",
    // })},
    // "Esri Shaded Relief Dark": {icon: "fiber_new", description: "Come Esri Shaded Relief ma in tono scuro", factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade_Dark/MapServer/tile/{z}/{y}/{x}", {
    //   maxZoom: 19,
    //   attribution: "Tiles &copy; Esri &mdash; Source: Esri",
    // })},
    // "Esri USA Topo Maps": {
    //     icon: "explore",
    //     region: "us",
    //     description: "Stile topografico NPS/USGS con curve di livello, solo Stati Uniti",
    //     factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/USA_Topo_Maps/MapServer/tile/{z}/{y}/{x}", {
    //         maxZoom: 15,
    //         attribution: "Tiles &copy; Esri &mdash; Source: USGS",
    //     }),
    // },
    // "Esri World Hillshade": {icon: "fiber_new", description: "Ombreggiatura rilievo, leggera e uniforme su scala globale", factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}", {
    //     maxZoom: 19,
    //     attribution: "Tiles &copy; Esri",
    // })},
    // "Esri World Physical Map": {icon: "fiber_new", description: "Mappa fisica con montagne e rilievi ombreggiati", factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Physical_Map/MapServer/tile/{z}/{y}/{x}", {
    //     maxZoom: 12,
    //     attribution: "Tiles &copy; Esri",
    // })},
    // "Esri World Terrain Base": {icon: "fiber_new", description: "Base rilievo neutro con batimetria, dettaglio moderato", factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Terrain_Base/MapServer/tile/{z}/{y}/{x}", {
    //     maxZoom: 13,
    //     attribution: "Tiles &copy; Esri &mdash; Source: USGS",
    // })},
    "Esri Streets": {
        icon: "pin_road",
        description: "Stradale generico, simile a una mappa cartacea classica",
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin",
        }),
    },
    // "Esri World Topo": {
    //     icon: "explore",
    //     description: "Topografico con curve di livello e rilievo ombreggiato",
    //     factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
    //         maxZoom: 19,
    //         attribution: "Tiles &copy; Esri &mdash; Source: Esri, DeLorme, NAVTEQ",
    //     }),
    // },
    "Freemap Outdoor": {
        icon: "forest",
        region: "eu",
        description: "Sentieri escursionistici, ciclabili e per lo sci alpinismo con curve di livello",
        factory: tileLayer("https://outdoor.tiles.freemap.sk/{z}/{x}/{y}", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; freemap.sk",
        }, {viaProxy: true}),
    },
    "Humanitarian": {
        icon: "map",
        description: "OpenStreetMap curato dalla comunità umanitaria (HOT)",
        factory: tileLayer("https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png", {
            maxZoom: 16,
            attribution: "&copy; OpenStreetMap contributors &mdash; Tiles style by Humanitarian OpenStreetMap Team",
        }),
    },
    "IGN France": {
        region: "fr",
        icon: "explore",
        description: "Mappa stradale/topografica ufficiale francese, solo Francia",
        factory: tileLayer("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/png", {
            maxZoom: 19,
            attribution: "&copy; IGN",
        }),
    },
    // "IGN France Ortho": {
    //     region: "fr",
    //     icon: "satellite_alt",
    //     description: "Ortofoto aerea ufficiale francese, solo Francia",
    //     factory: tileLayer("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg", {
    //         maxZoom: 19,
    //         attribution: "&copy; IGN",
    //     }),
    // },
    // Belgium's IGN/NGI equivalent (cartoweb.wmts.ngi.be) only publishes an
    // 11-level, non-standard tile matrix -- its TileMatrix identifiers don't
    // correspond 1:1 to normal {z} zoom levels, so it can't be dropped in as
    // a plain {z}/{x}/{y} raster source like the other IGN entries here.
    "IGN Spain": {
        icon: "explore",
        region: "es",
        description: "Mappa topografica ufficiale spagnola (MTN), solo Spagna",
        factory: tileLayer("https://www.ign.es/wmts/mapa-raster?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=MTN&STYLE=default&TILEMATRIXSET=GoogleMapsCompatible&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg", {
            maxZoom: 19,
            attribution: "&copy; Instituto Geográfico Nacional de España",
        }),
    },
    // "IGN Spain Ortho": {
    //     icon: "satellite_alt",
    //     region: "es",
    //     description: "Ortofoto aerea ufficiale spagnola (PNOA), solo Spagna",
    //     factory: tileLayer("https://www.ign.es/wmts/pnoa-ma?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=OI.OrthoimageCoverage&STYLE=default&TILEMATRIXSET=GoogleMapsCompatible&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg", {
    //         maxZoom: 19,
    //         attribution: "&copy; Instituto Geográfico Nacional de España",
    //     }),
    // },
    "Kartverket": {
        icon: "explore",
        region: "no",
        description: "Mappa topografica ufficiale norvegese, solo Norvegia",
        factory: tileLayer("https://cache.kartverket.no/v1/wmts/1.0.0/topo/default/webmercator/{z}/{y}/{x}.png", {
            maxZoom: 18,
            attribution: "&copy; Kartverket",
        }),
    },
    "MapsForFree Relief": {
        icon: "altitude",
        description: "Rilievo a basso dettaglio, utile solo per la vista d'insieme (zoom limitato)",
        factory: tileLayer("https://maps-for-free.com/layer/relief/z{z}/row{y}/{z}_{x}-{y}.jpg", {
            maxZoom: 11,
            attribution: "&copy; <a href=\"https://maps-for-free.com\" target=\"_blank\">maps-for-free.com</a>",
        }, {viaProxy: true}),
    },
    "NASA MODIS": {
        icon: "satellite_alt",
        description: "Composito satellitare giornaliero MODIS, basso dettaglio (250m/px)",
        // GIBS layers are date-stamped; there's no "latest"/"default" alias,
        // so a fixed recent date is hardcoded here (imagery for it is
        // permanently archived, unlike a rolling "today" that would 404
        // until GIBS finishes processing each day's pass).
        factory: tileLayer("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2026-01-01/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg", {
            maxZoom: 9,
            attribution: "Imagery courtesy of NASA GIBS / MODIS",
        }),
    },
    "MapTiler Aquarelle": {
        // "landscape" isn't one of TILES_CATEGORIES' icons -- keeps this
        // in the "Altro" catch-all instead of "Standard" (icon: "map"),
        // since it's an artistic style, not a plain reference basemap.
        icon: "history_edu",
        needsApiKey: true,
        description: "Stile vettoriale ad acquerello, aspetto artistico e disegnato a mano",
        // See "MapTiler Outdoor" below for why this is a fresh factory call
        // per invocation instead of one built at module-eval time.
        factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/aquarelle-v4/style.json?key=${getMaptilerApiKey()}`)(id),
    },
    "MapTiler Outdoor": {
        icon: "forest",
        needsApiKey: true,
        description: "Stile pensato per l'escursionismo: sentieri, rifugi, sorgenti e curve di livello in evidenza",
        // A fresh vectorStyleBasemap(...) call per invocation (rather than
        // one cached at module-eval time) so it always picks up the
        // *current* getMaptilerApiKey() -- a visitor can override the
        // shared key at runtime via the "Chiave MapTiler" settings row
        // (see setCustomMaptilerApiKey, wired in map-layers.js's
        // buildLayerSwitcher), same as terrainDemSource() below.
        factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/outdoor-v2/style.json?key=${getMaptilerApiKey()}`)(id),
    },
    // "MapTiler Planet v4": {
    //     icon: "map",
    //     description: "Presentazione neutra del nuovo dataset vettoriale globale Planet v4 di MapTiler",
    //     factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/base-v4/style.json?key=${getMaptilerApiKey()}`)(id),
    // },
    "MapTiler Satellite": {
        icon: "satellite_alt",
        needsApiKey: true,
        description: "Immagini satellitari MapTiler, senza etichette (stile Satellite Plain)",
        factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/satellite/style.json?key=${getMaptilerApiKey()}`)(id),
    },
    "MapTiler Topo": {
        icon: "explore",
        needsApiKey: true,
        description: "Topografico MapTiler con curve di livello e ombreggiatura del rilievo",
        factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/topo-v2/style.json?key=${getMaptilerApiKey()}`)(id),
    },
    // "NLS Finland": {
    //     icon: "explore",
    //     description: "Mappa topografica ufficiale finlandese, solo Finlandia",
    //     factory: tileLayer("https://avoin-karttakuva.maanmittauslaitos.fi/avoin/wmts/1.0.0/maastokartta/default/WGS84_Pseudo-Mercator/{z}/{x}/{y}.png", {
    //         maxZoom: 18,
    //         attribution: "&copy; Maanmittauslaitos",
    //     }),
    // },
    "OpenFreeMap": {
        icon: "map",
        description: "Stile vettoriale chiaro e colorato, gratuito e senza chiave API",
        factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/bright"),
    },
    // "OpenFreeMap Dark": {
    //     icon: "map",
    //     description: "Stile vettoriale scuro, gratuito e senza chiave API",
    //     factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/dark"),
    //     factory: null,
    // },
    // "OpenFreeMap Fiord": {
    //     icon: "fiber_new",
    //     description: "Stile vettoriale blu-grigio scuro, gratuito e senza chiave API",
    //     factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/fiord"),
    //     factory: null,
    // },
    "OpenFreeMap Liberty": {
        icon: "map",
        description: "Stile vettoriale in stile OSM Liberty, gratuito e senza chiave API",
        // factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/liberty"),
        factory: null,
    },
    "OpenFreeMap Positron": {
        icon: "map",
        description: "Stile vettoriale minimale e chiaro, gratuito e senza chiave API",
        // factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/positron"),
        factory: null,
    },
    // "OpenMapTiles": {
    //     icon: "map",
    //     description: "Stile OpenStreetMap standard di MapTiler, basato sullo schema vettoriale OpenMapTiles",
    //     factory: (id) => vectorStyleBasemap(`https://api.maptiler.com/maps/openstreetmap/style.json?key=${getMaptilerApiKey()}`)(id),
    // },
    "OPNVKarte": {
        icon: "directions_bus",
        description: "Pensato per il trasporto pubblico (linee e fermate)",
        factory: tileLayer("https://tileserver.memomaps.de/tilegen/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; MeMoMaps (CC-BY-SA)",
        }, {viaProxy: true}),
    },
    "OpenHikingMap": {
        icon: "forest",
        description: "Pensato per l'escursionismo, evidenzia sentieri e rifugi",
        factory: tileLayer("https://tile.openmaps.fr/openhikingmap/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenHikingMap / openmaps.fr",
        }),
    },
    // tiles.openstreetmap.us/vector/openmaptiles.json is a bare TileJSON
    // (tiles/vector_layers), not a MapLibre style document -- vectorStyleBasemap
    // expects `sources`/`layers` and silently adds nothing when handed one, so
    // the basemap rendered blank. No provider publishes a real keyless
    // style.json for standard OSM-Carto, so back to the raster tiles.
    "OpenStreetMap": {
        icon: "map",
        description: "Lo stile standard di OpenStreetMap",
        factory: tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors",
        }),
    },
    "OpenTopoMap": {
        icon: "explore",
        description: "Topografico con curve di livello, ombreggiatura del rilievo",
        factory: tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {
            maxZoom: 17,
            attribution: "Map data: &copy; OpenStreetMap contributors, SRTM &mdash; Map style: &copy; OpenTopoMap (CC-BY-SA)",
        }),
    },
    // "OpenTopoMap-R": {
    //     icon: "fiber_new",
    //     description: "Clone indipendente di OpenTopoMap, re-renderizzato da openmaps.fr",
    //     factory: tileLayer("https://tile.openmaps.fr/opentopomap/{z}/{x}/{y}.png", {
    //         maxZoom: 17,
    //         attribution: "Map data: &copy; OpenStreetMap contributors, SRTM &mdash; Map style: &copy; OpenTopoMap (CC-BY-SA)",
    //     }),
    // },
    "OSMfr": {
        icon: "map",
        description: "OSM-Carto con etichette in francese e zoom fino a 20",
        factory: tileLayer("https://{s}.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png", {
            maxZoom: 20,
            attribution: "&copy; OpenStreetMap contributors",
        }),
    },
    "Swisstopo": {
        icon: "explore",
        region: "ch",
        description: "Mappa topografica ufficiale svizzera, solo Svizzera",
        factory: tileLayer("https://wmts20.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-farbe/default/current/3857/{z}/{x}/{y}.jpeg", {
            maxZoom: 19,
            attribution: "&copy; swisstopo",
        }),
    },
    // "Swisstopo SwissImage": {
    //     icon: "satellite_alt",
    //     region: "ch",
    //     description: "Ortofoto aerea ufficiale svizzera, solo Svizzera",
    //     factory: tileLayer("https://wmts20.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/default/current/3857/{z}/{x}/{y}.jpeg", {
    //         maxZoom: 19,
    //         attribution: "&copy; swisstopo",
    //     }),
    // },
    // "USGS Topo": {
    //     icon: "explore",
    //     region: "us",
    //     description: "Mappa topografica ufficiale statunitense (USGS), solo Stati Uniti",
    //     factory: tileLayer("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", {
    //         maxZoom: 16,
    //         attribution: "Tiles courtesy of the U.S. Geological Survey",
    //     }),
    // },
    "UtagawaVTT": {
        icon: "forest",
        description: "Pensato per la mountain bike, evidenzia sentieri e single-track",
        factory: tileLayer("https://maps.utagawavtt.com/styles/utagawavtt/{z}/{x}/{y}.png", {
            // Forum posts guessed 17-18, but direct tile checks over the Alps show
            // crisp contours/hillshade/elevation labels through z21 -- only goes
            // visually blank around z22, so 21 is the real usable max.
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &copy; OpenMapTiles &mdash; Map style: UtagawaVTT / www.UtagawaVTT.com",
        }),
    },
    // "VersaTiles Colorful": {
    //     icon: "map",
    //     description: "Stile vettoriale colorato, licenza CC0",
    //     factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/colorful/style.json"),
    // },
    "VersaTiles Eclipse": {
        icon: "map",
        description: "Stile vettoriale scuro, licenza CC0",
        // factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/eclipse/style.json"),
        factory: null,
    },
    "VersaTiles Graybeard": {
        icon: "map",
        description: "Stile vettoriale in scala di grigi, licenza CC0",
        // factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/graybeard/style.json"),
        factory: null,
    },
    "VersaTiles": {
        icon: "map",
        description: "Stile vettoriale chiaro e minimale, licenza CC0",
        factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/neutrino/style.json"),
    },
    // "VersaTiles Satellite": {
    //     icon: "fiber_new",
    //     description: "Immagini satellitari con overlay vettoriale di strade e confini",
    //     factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/satellite/style.json"),
    // },
    // "VersaTiles Shadow": {
    //     icon: "fiber_new",
    //     description: "Stile vettoriale grigio scuro, licenza CC0",
    //     factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/shadow/style.json"),
    // },
    // Non-commercial license (CC-BY-NC-SA) -- fine for this project, but
    // can't be enabled if the app is ever monetized.
    // "Wanderreitkarte": {
    //     icon: "fiber_new",
    //     description: "Pensata per escursionismo ed equitazione, con curve di livello e condizione dei sentieri (uso non commerciale)",
    //     factory: tileLayer("https://topo.wanderreitkarte.de/topo/{z}/{x}/{y}.png", {
    //         maxZoom: 18,
    //         attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; wanderreitkarte.de (CC-BY-NC-SA)",
    //     }),
    // },
};

// Optional overlays, layered on top of whichever basemap is active --
// unlike BASEMAPS these are checkboxes (any combination on at once), so
// they're kept in a separate map/control list rather than mixed into the
// mutually-exclusive base layer radios above. Alphabetical, same as BASEMAPS.
const OVERLAYS = {
    // "CartoDB Labels": {
    //     icon: "edit_location_alt",
    //     description: "Solo le etichette di testo dello stile Voyager, trasparente",
    //     // "CartoDB Dark Matter (Labels Only)": "Solo le etichette di testo dello stile Dark Matter, trasparente",
    //     // "CartoDB Positron (Labels Only)": "Solo le etichette di testo dello stile Positron, trasparente",
    //     factory: tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager_only_labels/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    //     }),
    // },
    // "EOX Coastline": {
    //     icon: "water",
    //     description: "Linee costiere, trasparente da sovrapporre a immagini satellitari",
    //     factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/coastline_3857/default/g/{z}/{y}/{x}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, EOX",
    //     }),
    // },
    "Hydrography": {
        icon: "water",
        description: "Fiumi e laghi, trasparente per il contesto idrico [EOX]",
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/hydrography_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors, EOX",
        }),
    },
    "Places": {
        icon: "edit_location_alt",
        description: "Confini amministrativi e nomi di località, trasparente [Esri]",
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri",
        }),
    },
    "Slope": {
        icon: "altitude",
        needsApiKey: true,
        usesDem: true,
        description: "Pendenza del terreno a classi 30°/35°/40°/45°+, calcolata dal DEM [MapTiler]",
        factory: (id) => slopeOverlay()(id),
    },
    "Transportation": {
        icon: "directions_bus",
        description: "Rete stradale, trasparente da sovrapporre a basi senza strade [Esri]",
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri",
        }),
    },
    // "MapsForFree Admin": {
    //     icon: "fiber_new",
    //     description: "Confini amministrativi VMap0, risoluzione bassa (max zoom 11)",
    //     factory: tileLayer("https://maps-for-free.com/layer/admin/z{z}/row{y}/{z}_{x}-{y}.gif", {
    //         maxZoom: 11,
    //         attribution: "&copy; maps-for-free.com",
    //     }, {viaProxy: true}),
    // },
    // "MapsForFree Streets": {
    //     icon: "pin_road",
    //     description: "Strade VMap0, risoluzione bassa (max zoom 11)",
    //     factory: tileLayer("https://maps-for-free.com/layer/streets/z{z}/row{y}/{z}_{x}-{y}.gif", {
    //         maxZoom: 11,
    //         attribution: "&copy; maps-for-free.com",
    //     }, {viaProxy: true}),
    // },
    // "Water": {
    //     icon: "water",
    //     description: "Idrografia VMap0, risoluzione bassa (max zoom 11) [MapsForFree]",
    //     factory: tileLayer("https://maps-for-free.com/layer/water/z{z}/row{y}/{z}_{x}-{y}.gif", {
    //         maxZoom: 11,
    //         attribution: "&copy; maps-for-free.com",
    //     }, {viaProxy: true}),
    // },
    "Contours": {
        icon: "altitude",
        needsApiKey: true,
        description: "Curve di livello, trasparente da sovrapporre a qualsiasi base [MapTiler]",
        factory: (id) => maptilerContoursOverlay()(id),
    },
    "Elevation": {
        icon: "altitude",
        needsApiKey: true,
        usesDem: true,
        description: "Fasce altimetriche colorate dal DEM, trasparente da sovrapporre a qualsiasi base [MapTiler]",
        factory: (id) => elevationOverlay()(id),
    },
    "Hillshade (shadows)": {
        icon: "altitude",
        needsApiKey: true,
        description: "Ombreggiatura rilievo, trasparente da sovrapporre a qualsiasi base [MapTiler]",
        factory: (id) => tileLayer(`https://api.maptiler.com/tiles/hillshade/{z}/{x}/{y}.webp?key=${getMaptilerApiKey()}`, {
            maxZoom: 12,
            attribution: "&copy; <a href=\"https://www.maptiler.com/copyright/\" target=\"_blank\">MapTiler</a>",
        })(id),
    },
    // "MapTiler Landform": {
    //     icon: "altitude",
    //     description: "Cime, creste, pareti rocciose e selle, trasparente da sovrapporre a qualsiasi base",
    //     factory: (id) => maptilerLandformOverlay()(id),
    // },
    "Railways": {
        icon: "directions_bus",
        description: "Linee e stazioni ferroviarie [OpenRailwayMap]",
        factory: tileLayer("https://{s}.tiles.openrailwaymap.org/standard/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenRailwayMap (CC-BY-SA)",
        }),
    },
    // "OpenRailwayMap Electrification": {
    //     icon: "fiber_new",
    //     description: "Stato di elettrificazione ferroviaria (tensione e frequenza)",
    //     factory: tileLayer("https://{s}.tiles.openrailwaymap.org/electrification/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, OpenRailwayMap",
    //     }),
    // },
    // "OpenRailwayMap Gauge": {
    //     icon: "fiber_new",
    //     description: "Scartamento dei binari",
    //     factory: tileLayer("https://{s}.tiles.openrailwaymap.org/gauge/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, OpenRailwayMap",
    //     }),
    // },
    // "OpenRailwayMap Maxspeed": {
    //     icon: "fiber_new",
    //     description: "Velocità massima consentita per tratta ferroviaria",
    //     factory: tileLayer("https://{s}.tiles.openrailwaymap.org/maxspeed/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, OpenRailwayMap",
    //     }),
    // },
    // "OpenRailwayMap Signals": {
    //     icon: "fiber_new",
    //     description: "Segnali ferroviari e sistemi di protezione del treno",
    //     factory: tileLayer("https://{s}.tiles.openrailwaymap.org/signals/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, OpenRailwayMap",
    //     }),
    // },
    // "OpenSeaMap": {
    //     icon: "water",
    //     description: "Segnali nautici e informazioni marittime",
    //     factory: tileLayer("https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png", {
    //       maxZoom: 17,
    //       attribution: "&copy; OpenSeaMap contributors",
    //     }),
    // },
    "Ski": {
        icon: "downhill_skiing",
        description: "Piste da sci e impianti di risalita [OpenSnowMap]",
        factory: tileLayer("https://tiles.opensnowmap.org/pistes/{z}/{x}/{y}.png", {
            maxZoom: 16,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenSnowMap (CC-BY-SA)",
        }),
    },
    // "OSM GPS Traces": {
    //     icon: "my_location",
    //     description: "Densità delle tracce GPS registrate dalla comunità OpenStreetMap",
    //     factory: tileLayer("https://gps.tile.openstreetmap.org/lines/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors",
    //     }),
    // },
    // "UtagawaVTT Biodiv": {
    //     icon: "fiber_new",
    //     description: "Stile outdoor Biodiv Sports con sentieri ricreazionali",
    //     factory: tileLayer("https://maps.utagawavtt.com/styles/biodiv/{z}/{x}/{y}.png", {
    //         maxZoom: 19,
    //         attribution: "&copy; OpenStreetMap contributors, OpenMapTiles",
    //     }),
    // },
    "Hillshade (valleys)": {
        icon: "altitude",
        description: "Ombreggiatura rilievo ad alta definizione [UtagawaVTT]",
        factory: tileLayer("https://maps.utagawavtt.com/styles/hillshade-HD/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors, OpenMapTiles",
        }),
    },
    "Cycling": {
        icon: "pedal_bike",
        description: "Percorsi ciclabili segnalati [Waymarked]",
        factory: tileLayer("https://tile.waymarkedtrails.org/cycling/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
        }),
    },
    "Hiking": {
        icon: "hiking",
        description: "Sentieri escursionistici segnalati [Waymarked]",
        factory: tileLayer("https://tile.waymarkedtrails.org/hiking/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
        }),
    },
    "MTB": {
        icon: "pedal_bike",
        description: "Percorsi per mountain bike segnalati [Waymarked]",
        factory: tileLayer("https://tile.waymarkedtrails.org/mtb/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
        }),
    },
    // "Waymarked Riding": {
    //     icon: "route",
    //     description: "Percorsi per equitazione segnalati",
    //     factory: tileLayer("https://tile.waymarkedtrails.org/riding/{z}/{x}/{y}.png", {
    //       maxZoom: 18,
    //       attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
    //     }),
    // },
    // "Waymarked Skating": {
    //     icon: "fiber_new",
    //     description: "Percorsi per pattinaggio in linea segnalati",
    //     factory: tileLayer("https://tile.waymarkedtrails.org/skating/{z}/{x}/{y}.png", {
    //       maxZoom: 18,
    //       attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
    //     }),
    // },
    // "Waymarked Slopes": {
    //     icon: "downhill_skiing",
    //     description: "Piste sciistiche e sport invernali segnalati",
    //     factory: tileLayer("https://tile.waymarkedtrails.org/slopes/{z}/{x}/{y}.png", {
    //         maxZoom: 18,
    //         attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
    //     }),
    // },
};

// Leaflet's `{s}` subdomain-sharding placeholder has no MapLibre
// equivalent -- a raster source's own `tiles` array is round-robined the
// same way, so `{s}` is expanded into one explicit URL per subdomain
// letter instead. Every provider here that uses `{s}` relies on Leaflet's
// own default subdomains ('abc'); none pass an explicit `subdomains`
// option, so that default is hardcoded here too.
function subdomainTiles(url, subdomains = "abc") {
    return url.includes("{s}") ? [...subdomains].map(s => url.replace("{s}", s)) : [url];
}

// A handful of raster tile hosts (Freemap Outdoor, MapsForFree, OPNVKarte)
// never sent an Access-Control-Allow-Origin header -- invisible under
// Leaflet, which paints raster tiles as plain <img> tags with no CORS
// involved, but fatal under MapLibre: every raster tile is read into a
// WebGL texture, which the browser refuses for a cross-origin response with
// no CORS header (the fetch either errors outright or the image is
// "tainted" and texImage2D throws). There's no client-side workaround for a
// server that doesn't send the header -- routing the request through
// images.weserv.nl (a public image proxy that re-serves any image URL with
// `Access-Control-Allow-Origin: *` attached) is the only fix that doesn't
// mean dropping the layer. `{z}`/`{x}`/`{y}` placeholders are left
// untouched in the querystring; MapLibre's own template substitution runs
// on the final tile URL string regardless of what's wrapped around it.
function corsProxy(url) {
    return `https://images.weserv.nl/?url=${url}`;
}

// Every basemap/overlay raster entry goes through this instead of calling
// L.tileLayer directly. The `{r}` retina placeholder (CartoDB's `retina:
// true` entries) is simply blanked out -- MapLibre has no built-in
// `detectRetina` equivalent, and none of the other providers expose a real
// retina asset worth the effort of reimplementing Leaflet's zoom-level
// fallback for. Leaflet's own tileerror-retry-once behavior (transient
// 502s from small single-origin tile hosts) also has no direct MapLibre
// hook and isn't reimplemented here.
function tileLayer(url, options, {retina = false, viaProxy = false} = {}) {
    return (id) => ({
        sources: {
            [id]: {
                type: "raster",
                tiles: subdomainTiles(url).map(u => u.replace("{r}", retina ? "@2x" : "")).map(u => viaProxy ? corsProxy(u) : u),
                tileSize: 256,
                attribution: options.attribution,
                maxzoom: options.maxZoom,
            },
        },
        layers: [{id, type: "raster", source: id}],
    });
}

// A handful of Esri basemaps only ship as two separate tile services -- a
// plain "Base" and a transparent "Reference" carrying just labels/borders
// on top of it -- with no combined single-URL version. Becomes two raster
// sources + two raster layers (instead of one Leaflet L.layerGroup);
// MapLibre's AttributionControl dedupes attribution text per-source the
// same way Leaflet's did per-layer.
function layerPair(baseUrl, baseOptions, refUrl, refOptions) {
    return (id) => {
        const baseId = `${id}-base`, refId = `${id}-ref`;
        return {
            sources: {
                [baseId]: {
                    type: "raster",
                    tiles: subdomainTiles(baseUrl),
                    tileSize: 256,
                    attribution: baseOptions.attribution,
                    maxzoom: baseOptions.maxZoom
                },
                [refId]: {
                    type: "raster",
                    tiles: subdomainTiles(refUrl),
                    tileSize: 256,
                    attribution: refOptions.attribution,
                    maxzoom: refOptions.maxZoom
                },
            },
            layers: [
                {id: baseId, type: "raster", source: baseId},
                {id: refId, type: "raster", source: refId},
            ],
        };
    };
}

// A full vector basemap, given as a style.json URL (OpenFreeMap/VersaTiles
// -- see TODO-map-tiles.md) -- fetched once and cached, then its own
// `sources`/`layers` are taken verbatim, just with every source id and
// layer id prefixed with the caller's own `id` (and every layer's `source`
// reference rewritten to match) so two different vector styles can never
// collide even if they happen to reuse a generic source name like
// "openmaptiles" -- they're never actually active as basemaps at the same
// time (mutually exclusive radio pick), but this keeps add/remove
// bookkeeping unambiguous either way. `sprite`/`glyphs` are style-wide
// properties with no per-layer equivalent -- applied via MapLibre's
// setSprite()/setGlyphs() by the caller once this descriptor is returned.
function vectorStyleBasemap(styleUrl) {
    let cached = null;
    return (id) => {
        // Throws on a non-2xx (e.g. a rejected MapTiler key) so the switcher
        // can flag the row instead of adding an empty style.
        if (!cached) cached = fetch(styleUrl).then(r => {
            if (!r.ok) throw Object.assign(new Error(`style fetch ${r.status}`), {status: r.status});
            return r.json();
        });
        return cached.then(style => {
            const sourceIdMap = {};
            const sources = {};
            for (const [srcId, srcDef] of Object.entries(style.sources || {})) {
                const newId = `${id}__${srcId}`;
                sourceIdMap[srcId] = newId;
                sources[newId] = srcDef;
            }
            const layers = (style.layers || []).map(layer => {
                const newLayer = {...layer, id: `${id}__${layer.id}`};
                if (newLayer.source) newLayer.source = sourceIdMap[newLayer.source] || newLayer.source;
                return newLayer;
            });
            return {sources, layers, sprite: style.sprite, glyphs: style.glyphs};
        });
    };
}

// MapTiler Contours: a vector tileset (contour lines every 10m/5m of
// elevation, in both meters and feet -- see docs.maptiler.com/schema/contours)
// styled here as a single plain line layer, no index-line/label styling, to
// keep this a thin transparent overlay rather than its own cartography.
function maptilerContoursOverlay() {
    return (id) => ({
        sources: {
            [id]: {
                type: "vector",
                tiles: [`https://api.maptiler.com/tiles/contours-v2/{z}/{x}/{y}.pbf?key=${getMaptilerApiKey()}`],
                minzoom: 9,
                maxzoom: 14,
                attribution: "&copy; <a href=\"https://www.maptiler.com/copyright/\" target=\"_blank\">MapTiler</a>",
            },
        },
        layers: [{
            id, type: "line", source: id, "source-layer": "contour",
            paint: {"line-color": "#8b5a2b", "line-width": 0.6, "line-opacity": 0.7},
        }],
    });
}

// MapTiler Landform: a vector tileset of named topographic features -- see
// docs.maptiler.com/schema/landform -- points for peaks/saddles, lines for
// ridgelines/cliffs. No text labels (would need the active basemap's own
// glyphs, which this overlay has no way to depend on).
function maptilerLandformOverlay() {
    return (id) => ({
        sources: {
            [id]: {
                type: "vector",
                tiles: [`https://api.maptiler.com/tiles/landform/{z}/{x}/{y}.pbf?key=${getMaptilerApiKey()}`],
                attribution: "&copy; <a href=\"https://www.maptiler.com/copyright/\" target=\"_blank\">MapTiler</a>",
            },
        },
        layers: [
            {id: `${id}-ridge`, type: "line", source: id, "source-layer": "ridge", paint: {"line-color": "#7a5230", "line-width": 1}},
            {id: `${id}-cliff`, type: "line", source: id, "source-layer": "cliff", paint: {"line-color": "#7a5230", "line-width": 1, "line-dasharray": [1, 1]}},
            {id: `${id}-peak`, type: "circle", source: id, "source-layer": "peak", paint: {"circle-radius": 3, "circle-color": "#7a5230"}},
            {id: `${id}-saddle`, type: "circle", source: id, "source-layer": "saddle", paint: {"circle-radius": 2, "circle-color": "#a67c52"}},
        ],
    });
}

// Elevation tint straight off the terrain-RGB DEM via MapLibre's native
// color-relief layer -- its own raster-dem source (same tile URLs, so the
// browser cache is shared with 3D terrain), since removing this overlay
// removes its sources.
function elevationOverlay() {
    return (id) => ({
        sources: {[id]: terrainDemSource()},
        layers: [{
            id, type: "color-relief", source: id,
            paint: {
                "color-relief-opacity": 0.55,
                "color-relief-color": ["interpolate", ["linear"], ["elevation"],
                    0, "#2c7a3f", 500, "#8cc152", 1000, "#f5e663", 1500, "#f0a830",
                    2000, "#c0602a", 2500, "#8a4a3a", 3000, "#d8d8d8", 4000, "#ffffff"],
            },
        }],
    });
}

function slopeOverlay() {
    return (id) => {
        ensureDemProtocols();
        return {
            sources: {
                [id]: {
                    type: "raster",
                    tiles: ["slope://{z}/{x}/{y}"],
                    tileSize: DEM_DIM,
                    // Below ~z11 the DEM cells are so coarse every slope reads gentle.
                    minzoom: 11,
                    maxzoom: demMaxZoom(),
                    attribution: demAttribution(),
                },
            },
            layers: [{id, type: "raster", source: id, paint: {"raster-opacity": 0.6}}],
        };
    };
}

// The two group-toggle buttons' own icons (distinct from the per-row
// pictograms below): a folded map for basemaps, a stack of layers for
// overlays.
export const SWITCHER_BUTTON_ICONS = {base: "layers", overlay: "layers"};

// Only keep entries with a real (non-null) factory -- commented-out
// providers above stay documented in place (icon/description preserved for
// whenever they're re-enabled) without cluttering the live switcher.
function activeEntries(catalog) {
    return Object.fromEntries(Object.entries(catalog).filter(([, entry]) => entry.factory));
}

// The layer-switcher panel's quick-pick category row is a fixed set of 7
// (see js/map-layers.js's buildLayerSwitcher / res/original/ui.svg): each
// of the 6 named categories maps onto one existing `icon` value already on
// BASEMAPS/OVERLAYS entries (derived, not hand-tagged per entry, so newly
// added entries fall into a category automatically); every other icon
// group -- regardless of how many entries it has -- collapses into "Altro".
export const TILES_CATEGORIES = {
    Standard: {icon: "map", defaultBasemap: "OpenStreetMap"},
    Topo: {icon: "explore", defaultBasemap: "OpenTopoMap"},
    Satellite: {icon: "satellite_alt", defaultBasemap: "Esri Satellite"},
    Rilievo: {icon: "altitude", defaultBasemap: "EOX Hillshade"},
    Outdoor: {icon: "forest", defaultBasemap: "UtagawaVTT"},
    Altro: {icon: "interests", defaultBasemap: "Esri NatGeo"},
};

function withCategory(catalog) {
    return Object.fromEntries(Object.entries(catalog).map(([name, entry]) => {
        const category = Object.entries(TILES_CATEGORIES).find(([, {icon}]) => icon === entry.icon)?.[0] || "Altro";
        const defaultPick = TILES_CATEGORIES[category].defaultBasemap === name;
        return [name, {...entry, category, defaultPick}];
    }));
}

export const ACTIVE_BASEMAPS = withCategory(activeEntries(BASEMAPS));
export const ACTIVE_OVERLAYS = withCategory(activeEntries(OVERLAYS));
