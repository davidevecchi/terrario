// ---- Composite DEM (3D terrain, Elevation, Slope, Contours, Sun shadows) ----

import {t} from "./i18n.js";

// Everything app-specific is set once by configureDem() (called from
// initMap) before any tile or layer is requested:
//   storagePrefix  localStorage key prefix for the visitor's DEM links
//   localDemDir    folder with baked terrain tiles + index.json, or null
//   server         URL of a mapengine server (python -m mapengine.serve, or an
//                  app server with the same routes), or null: see serverDem
// A local DSM is localDemDir + "_dsm" (its own index.json), when baked.
// With a DSM (either) the 3D button gets 3 states: see hasDsm.
let customDemStorageKey = "mapengine.demSources";
let localDemDir = null;
// {minzoom, maxzoom, tiles: ["z/x/y", ...], sources: [{name, resolution,
// attribution, color}], coverage: FeatureCollection} -- null when not built.
let LOCAL_DEM = null;
let LOCAL_DSM = null;  // the same for localDemDir + "_dsm", null when not baked
let DEM_SERVER = null;

// The server's Trentino LiDAR DTM and DSM, baked on demand; it 404s where it has nothing.
const serverDem = (url) => ({
    name: "TN LiDAR (server)", resolution: "0.5 m", color: "#e53935",
    tiles: `${url}/dem/{z}/{x}/{y}.webp`, minzoom: 14, maxzoom: 18,
    bounds: [10.4, 45.6, 12.0, 46.6],
    attribution: "DTM, DSM &copy; Provincia autonoma di Trento (CC BY 4.0)",
    // to z19: the server enlarges the 0.5 m DSM with a cubic B-spline (round crowns)
    // instead of MapLibre's straight-line overzoom
    dsm: {tiles: `${url}/dem/{z}/{x}/{y}.webp?surface=dsm`, maxzoom: 19},
});

export async function configureDem({storagePrefix = "mapengine.", localDemDir: dir = null, server = null} = {}) {
    registerDemProtocols();
    customDemStorageKey = `${storagePrefix}demSources`;
    localDemDir = dir;
    DEM_SERVER = server ? serverDem(server) : null;
    const index = (d) => fetch(`${d}/index.json`)
        .then(r => r.ok ? r.json() : null)
        .then(idx => idx && {...idx, tileSet: new Set(idx.tiles)})
        .catch(() => null);
    [LOCAL_DEM, LOCAL_DSM] = dir ? await Promise.all([index(dir), index(`${dir}_dsm`)]) : [null, null];
}

// A surface model (tree tops, roofs) for the 3D terrain: the server's, else the local one.
export const hasDsm = () => !!(DEM_SERVER?.dsm || LOCAL_DSM);

// ---- DEM: one composite elevation model for 3D terrain, Elevation, Slope ----
//
// "dem://{z}/{x}/{y}" (see demTile) resolves each tile from the first
// source that has it, best first:
//   0. (a demServer, after the local tiles: see configureDem)
//   1. high-res LiDAR tiles baked by the app (localDemDir, listed in its
//      index.json -- sterrario's scripts/build_dem.py)
//   2. custom links added in the layer menu (settings > DEM sources)
// Every tile is decoded to heights and re-encoded as DEM_DIM px Mapbox
// terrain-RGB: one raster-dem source needs one encoding and one tile size
// (MapLibre throws on mismatched neighbor dims when backfilling borders).
export const DEM_DIM = 256;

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
        ...(DEM_SERVER ? [{...DEM_SERVER, kind: "server"}] : []),
        ...getCustomDemSources().map((s, i) => ({...s, kind: "custom", index: i, color: CUSTOM_DEM_COLORS[i % CUSTOM_DEM_COLORS.length], global: !s.bounds})),
    ];
}
const CUSTOM_DEM_COLORS = ["#e040fb", "#00bcd4", "#ff9800", "#8bc34a"];

// Outlines for the "show coverage" toggles, one feature per source name.
export function demCoverage() {
    const features = [...(LOCAL_DEM?.coverage.features || [])];
    for (const s of demSourceList()) {
        if ((s.kind !== "custom" && s.kind !== "server") || !s.bounds) continue;
        const [w, s_, e, n] = s.bounds;
        features.push({type: "Feature", properties: {name: s.name, color: s.color},
            geometry: {type: "Polygon", coordinates: [[[w, s_], [e, s_], [e, n], [w, n], [w, s_]]]}});
    }
    return {type: "FeatureCollection", features};
}

const tileLon = (x, z) => x / 2 ** z * 360 - 180;
const tileLat = (y, z) => Math.atan(Math.sinh(Math.PI * (1 - 2 * y / 2 ** z))) * 180 / Math.PI;
const outside = ([w, s, e, n], z, x, y) => tileLon(x + 1, z) < w || tileLon(x, z) > e || tileLat(y, z) < s || tileLat(y + 1, z) > n;

// Fetchable sources for one tile: {tiles, encoding, zoom, basezoom, raw?} where
// `zoom` is the zoom actually fetched (an ancestor when z is past the source's
// max). raw: 256 px Mapbox terrain-RGB, as the 3D terrain takes it.
function demCandidates(z, x, y, dsm = false) {
    // dsm (the 3D terrain's DSM mode): the local DSM, the server's DSM, then the
    // local DTM -- a baked DTM tile must not hide the server's DSM.
    const out = [];
    let localDtm = null;
    if (LOCAL_DEM && z >= LOCAL_DEM.minzoom) {
        const zz = Math.min(z, LOCAL_DEM.maxzoom), d = z - zz, key = `${zz}/${x >> d}/${y >> d}`;
        const local = {encoding: "mapbox", zoom: zz, basezoom: zz, raw: true};
        if (dsm && LOCAL_DSM?.tileSet.has(key)) out.push({...local, tiles: `${localDemDir}_dsm/{z}/{x}/{y}.webp`});
        if (LOCAL_DEM.tileSet.has(key)) localDtm = {...local, tiles: `${localDemDir}/{z}/{x}/{y}.webp`};
    }
    if (localDtm && !dsm) out.push(localDtm);
    const server = dsm && DEM_SERVER?.dsm ? {...DEM_SERVER, ...DEM_SERVER.dsm} : DEM_SERVER;
    // Past its max zoom, or on a 404, the server walks down to its best zoom that answers
    // (the bounds check keeps the walk to covered tiles).
    if (server && z >= server.minzoom) {
        const zoom = Math.min(z, server.maxzoom), d = z - zoom;
        if (!outside(server.bounds, zoom, x >> d, y >> d)) {
            out.push({tiles: server.tiles, encoding: "mapbox", zoom, basezoom: server.minzoom, raw: true});
            // Best effort: the DSM not baked yet (or none here), show the server's DTM, not the coarse fallback.
            if (server !== DEM_SERVER) out.push({tiles: DEM_SERVER.tiles, encoding: "mapbox", zoom: Math.min(z, DEM_SERVER.maxzoom), basezoom: DEM_SERVER.minzoom, raw: true});
        }
    }
    if (localDtm && dsm) out.push(localDtm);
    for (const s of getCustomDemSources()) {
        if (z < s.minzoom || (s.bounds && outside(s.bounds, z, x, y))) continue;
        // A 512px tile one zoom up has this zoom's 256px resolution.
        const zoom = Math.max(0, Math.min(z - (s.tileSize === 512 ? 1 : 0), s.maxzoom));
        out.push({tiles: s.tiles, encoding: s.encoding, zoom, basezoom: Math.min(zoom, s.basezoom ?? zoom)});
    }
    return out;
}

// ---- Pixel I/O without trusting the canvas ----
//
// Anti-fingerprinting (Firefox strict tracking protection /
// resistFingerprinting, Brave) adds random noise to canvas readback and to
// canvas-encoded images. Invisible on a photo, fatal for terrain-RGB, where
// one unit of green is 25.6 m (Mapbox) or 1 m (Terrarium) and one of red far
// more -- elevation and 3D turn into speckle. So pixels are read through
// WebCodecs' VideoFrame when the canvas is distorted (MapLibre's own
// readImageNow does the same, with the same 5x5 probe), and tiles are
// encoded to PNG here rather than via canvas.convertToBlob().
let canvasDistorted;
function isCanvasDistorted() {
    if (canvasDistorted === undefined) {
        const ctx = new OffscreenCanvas(5, 5).getContext("2d", {willReadFrequently: true});
        for (let i = 0; i < 25; i++) {
            const v = i * 4;
            ctx.fillStyle = `rgb(${v},${v + 1},${v + 2})`;
            ctx.fillRect(i % 5, Math.floor(i / 5), 1, 1);
        }
        canvasDistorted = ctx.getImageData(0, 0, 5, 5).data.some((v, i) => i % 4 !== 3 && v !== i);
    }
    return canvasDistorted;
}

// RGBA bytes of a decoded image.
async function readPixels(img) {
    const {width: w, height: h} = img;
    if (isCanvasDistorted() && typeof VideoFrame !== "undefined") {
        const frame = new VideoFrame(img, {timestamp: 0});
        try {
            const format = frame.format || "";
            if (format.startsWith("RGB") || format.startsWith("BGR")) {
                const d = new Uint8ClampedArray(w * h * 4);
                await frame.copyTo(d, {rect: {x: 0, y: 0, width: w, height: h}, layout: [{offset: 0, stride: w * 4}]});
                if (format.startsWith("BGR")) for (let i = 0; i < d.length; i += 4) [d[i], d[i + 2]] = [d[i + 2], d[i]];
                return d;
            }
        } finally {
            frame.close();
        }
    }
    const ctx = new OffscreenCanvas(w, h).getContext("2d", {willReadFrequently: true});
    ctx.drawImage(img, 0, 0);
    return ctx.getImageData(0, 0, w, h).data;
}

const CRC_TABLE = Array.from({length: 256}, (_, n) => {
    for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n >>> 0;
});

function pngChunk(type, data) {
    const out = new Uint8Array(12 + data.length);
    const view = new DataView(out.buffer);
    view.setUint32(0, data.length);
    out.set([...type].map(ch => ch.charCodeAt(0)), 4);
    out.set(data, 8);
    let crc = ~0;
    for (let i = 4; i < 8 + data.length; i++) crc = CRC_TABLE[(crc ^ out[i]) & 255] ^ (crc >>> 8);
    view.setUint32(8 + data.length, ~crc >>> 0);
    return out;
}

// Minimal RGBA PNG: unfiltered rows, zlib via the native CompressionStream.
export async function encodePng(rgba, w, h) {
    const raw = new Uint8Array(h * (w * 4 + 1));
    for (let y = 0; y < h; y++) raw.set(rgba.subarray(y * w * 4, (y + 1) * w * 4), y * (w * 4 + 1) + 1);
    const idat = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
    const ihdr = new Uint8Array(13);
    new DataView(ihdr.buffer).setUint32(0, w);
    new DataView(ihdr.buffer).setUint32(4, h);
    ihdr.set([8, 6, 0, 0, 0], 8); // 8-bit RGBA, no interlace
    const signature = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
    return new Blob([signature, pngChunk("IHDR", ihdr), pngChunk("IDAT", idat), pngChunk("IEND", new Uint8Array())]).arrayBuffer();
}

// 2D tiles first: DEM tiles are fetched at low priority (Fetch Priority), and
// their main-thread work waits for a background task slot (scheduler.postTask),
// so the basemap's tiles load and draw before them. Where the browser lacks
// either, it has no effect.
const LOW = {priority: "low"};
const after2d = () => globalThis.scheduler?.postTask?.(() => {}, {priority: "background"}) ?? Promise.resolve();

// Decoded tiles by URL, in-flight included: past a source's max zoom every
// child tile on screen asks for the same ancestor (16 at a time at z17), so
// it's fetched and decoded once. 404s stay cached too (the walk-down's
// "nothing this deep"). Shared, thus aborted only when every caller that waits
// for it is aborted (its tiles left the view, the 3D surface changed): the engine
// server then pauses the sheet downloads behind it.
// Slope/shadow tiles also read their 8 neighbors, hence room for ~2 screens.
// ponytail: fixed 96-tile LRU (~100 MB worst case of 512px Float32s).
const heightCache = new Map();

// The engine server's X-Pending: a tile made while its sheets still download (or a 404
// while it has none yet). Such a tile is not cached here, and its map tile is made
// again in place every PENDING_S while in view: MapLibre reloads a tile when its
// max-age ends (refreshExpiredTiles). This also keeps the server's download wanted
// (its WANT_S). Every other tile gets a day: one that was pending must not stay expired.
const PENDING_S = 10;
const maxAge = (pending) => ({cacheControl: `max-age=${pending ? PENDING_S : 86400}`});
const isPending = (res) => res.headers.has("X-Pending");

function fetchHeights(url, encoding, signal, urgent = false) {
    signal.throwIfAborted();
    let e = heightCache.get(url);
    if (e) heightCache.delete(url);
    else {
        e = {ctl: new AbortController(), waiting: 0};
        const drop = () => heightCache.get(url) === e && heightCache.delete(url);
        e.p = decodeHeights(url, encoding, e.ctl.signal, urgent).then(tile => {
            if (tile.pending) drop();
            return tile;
        }, err => {
            if (err.status !== 404 || err.pending) drop();
            throw err;
        });
        e.p.then(() => e.ctl = null, () => e.ctl = null);  // settled: nothing to abort
        e.drop = drop;
    }
    heightCache.set(url, e);
    if (heightCache.size > 96) heightCache.delete(heightCache.keys().next().value);
    if (e.ctl) {
        e.waiting++;
        signal.addEventListener("abort", () => {
            if (--e.waiting || !e.ctl) return;
            e.ctl.abort();
            e.drop();  // the next caller fetches again
        }, {once: true});
    }
    return e.p;
}

// urgent (the 3D terrain): normal fetch priority and no wait for a background slot, which a
// moving map never grants: the mesh stayed flat (grey) until the camera stopped.
async function decodeHeights(url, encoding, signal, urgent = false) {
    const res = await fetch(url, urgent ? {signal} : {...LOW, signal});
    const pending = isPending(res);
    if (!res.ok) throw Object.assign(new Error(`DEM ${res.status}`), {status: res.status, pending});
    const blob = await res.blob();
    if (!urgent) await after2d();
    const img = await createImageBitmap(blob, {premultiplyAlpha: "none", colorSpaceConversion: "none"});
    const n = img.width;
    const d = await readPixels(img);
    img.close();
    const h = new Float32Array(n * n);
    if (encoding === "terrarium") for (let i = 0, j = 0; i < h.length; i++, j += 4) h[i] = d[j] * 256 + d[j + 1] + d[j + 2] / 256 - 32768;
    else for (let i = 0, j = 0; i < h.length; i++, j += 4) h[i] = -10000 + (d[j] * 65536 + d[j + 1] * 256 + d[j + 2]) * 0.1;
    return {h, n, pending};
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

// {h, up, pending}: heights on this tile's DEM_DIM grid, `up` = output px per
// source px (> 1 where a coarser tile was enlarged), and `pending`: a source on
// the way had X-Pending (see maxAge). Read-only: a small LRU shares it, since
// slope and shadow tiles each read their 8 neighbors too.
const resampledCache = new Map();  // ponytail: 64 tiles x 256 KB; key on bytes if memory matters
// First source that answers wins; a failing custom link (CORS, 404, dead
// host) just falls through. The last error (with .status) is what's left
// to surface when nothing answered -- see map.js's flagLayerError.
// raw (the 3D terrain): a raw candidate's tile at this zoom comes back as
// its own bytes, {raw: ArrayBuffer, pending}, not decoded and encoded again.
// The browser's HTTP cache keeps them (the engine server: a day).
export async function demHeights(z, x, y, signal, dsm = false, raw = false) {
    let lastErr, pending = false;
    for (const c of demCandidates(z, x, y, dsm)) {
        // A 404 above the source's basezoom means "no data this deep here"
        // (Mapterhorn's max zoom varies by country): retry the parent.
        // ponytail: one 404 per zoom level per tile, no memo -- cache the
        // learned max zoom per area if the extra requests ever matter.
        for (let zoom = c.zoom; zoom >= c.basezoom; zoom--) {
            const d = z - zoom;
            const url = c.tiles.replace("{z}", zoom).replace("{x}", x >> d).replace("{y}", y >> d);
            try {
                if (raw && c.raw && d === 0) {
                    // Normal priority: the 3D mesh must not wait behind the raster tiles, or it
                    // flips between coarse and fine heights as they arrive.
                    const get = fetch(url, {signal}).then(async (res) => {
                        pending ||= isPending(res);
                        if (!res.ok) throw Object.assign(new Error(`DEM ${res.status}`), {status: res.status, pending: isPending(res)});
                        return {raw: await res.arrayBuffer(), pending};
                    });
                    // Best effort: a tile slower than RAW_WAIT_MS gives way to its parent (the previous zoom,
                    // already seen or cheap) instead of a hole; the download goes on and fills the HTTP cache,
                    // and the 10 s refresh (pending) then swaps the sharp tile in.
                    if (zoom <= c.basezoom) return await get;
                    const slow = Symbol();
                    const first = await Promise.race([get, new Promise((ok) => setTimeout(ok, RAW_WAIT_MS, slow))]);
                    if (first !== slow) return first;
                    get.catch(() => {});
                    pending = true;
                    continue;
                }
                const key = `${url} ${z}/${x}/${y}`;
                let out = resampledCache.get(key);
                if (out) resampledCache.delete(key);
                else {
                    const tile = await fetchHeights(url, c.encoding, signal, raw);
                    if (!raw) await after2d();
                    signal.throwIfAborted();
                    out = {h: resampleHeights(tile, x, y, d), up: 2 ** d * DEM_DIM / tile.n, pending: tile.pending};
                }
                if (!out.pending) {  // a pending tile fills in later
                    resampledCache.set(key, out);
                    if (resampledCache.size > 64) resampledCache.delete(resampledCache.keys().next().value);
                }
                return pending ? {...out, pending} : out;
            } catch (err) {
                if (signal.aborted) throw err;
                pending ||= !!err.pending;
                lastErr = err;
                if (err.status !== 404) break;
            }
        }
    }
    const err = lastErr ?? Object.assign(new Error("no DEM source for this tile"), {status: 404});
    if (pending) err.pending = true;  // nothing yet, but the server is on it: demTile waits and asks again
    throw err;
}

const RAW_WAIT_MS = 1200;
const parseTileUrl = (url) => url.replace(/^[\w-]+:\/\//, "").split("/").map(Number);

function encodeMapbox(h) {
    const rgba = new Uint8Array(DEM_DIM * DEM_DIM * 4);
    for (let i = 0, j = 0; i < h.length; i++, j += 4) {
        const v = Math.max(0, Math.round((h[i] + 10000) * 10));
        rgba[j] = v >> 16 & 255, rgba[j + 1] = v >> 8 & 255, rgba[j + 2] = v & 255, rgba[j + 3] = 255;
    }
    return encodePng(rgba, DEM_DIM, DEM_DIM);
}

// "dem://{z}/{x}/{y}", "?dsm" for the surface model.
async function demTile({url}, abortController) {
    const [path, query] = url.split("?");
    const {signal} = abortController;
    let res;
    // Persist: a tile the server still bakes (X-Pending, nothing coarser to show) is asked for again
    // until it comes or leaves the view (abort). An error tile would stay grey until the next pan.
    for (;;) {
        try {
            res = await demHeights(...parseTileUrl(path), signal, query === "dsm", true);
            break;
        } catch (err) {
            if (!err.pending) throw err;
            await new Promise((ok) => setTimeout(ok, 3000));
            signal.throwIfAborted();
        }
    }
    const {h, raw, pending} = res;
    if (raw) return {data: raw, ...maxAge(pending)};
    return {data: await encodeMapbox(h), ...maxAge(pending)};
}

// ---- Smoothed heights for slope and shadows ----
//
// Per-pixel gradients of LiDAR heights show every rock, bush and 0.1 m
// encoding step, and bilinear-enlarged coarse tiles show their facets: both
// read as noise. So heights get a Gaussian blur of SMOOTH_M ground meters
// (more where a coarse tile was enlarged) first. The tile is padded with its
// 8 neighbors' edges, so blur and gradient have no seams at tile borders.
const SMOOTH_M = 2;

const cellMeters = (z, y) => 40075016.686 * Math.cos(tileLat(y + 0.5, z) * Math.PI / 180) / (DEM_DIM * 2 ** z);

function gaussianBlur(g, m, sigma, rad) {
    const k = Array.from({length: 2 * rad + 1}, (_, i) => Math.exp(-((i - rad) ** 2) / (2 * sigma * sigma)));
    const sum = k.reduce((a, b) => a + b);
    const tmp = new Float32Array(m * m), out = new Float32Array(m * m);
    const clamp = (v) => Math.min(m - 1, Math.max(0, v));
    for (let r = 0; r < m; r++) for (let c = 0; c < m; c++) {
        let v = 0;
        for (let i = -rad; i <= rad; i++) v += k[i + rad] * g[r * m + clamp(c + i)];
        tmp[r * m + c] = v / sum;
    }
    for (let r = 0; r < m; r++) for (let c = 0; c < m; c++) {
        let v = 0;
        for (let i = -rad; i <= rad; i++) v += k[i + rad] * tmp[clamp(r + i) * m + c];
        out[r * m + c] = v / sum;
    }
    return out;
}

// {g, m, pad, cell, pending}: blurred heights on an m x m grid, this tile at offset
// `pad`, plus `extra` px of valid border for a 3x3 kernel; pending: see demHeights.
async function smoothHeights(z, x, y, signal, extra) {
    const n = DEM_DIM, N = 2 ** z, cell = cellMeters(z, y);
    const center = await demHeights(z, x, y, signal);
    const sigma = Math.min(5, Math.max(SMOOTH_M / cell, 0.6 * center.up));
    const rad = sigma < 0.4 ? 0 : Math.ceil(3 * sigma);
    const pad = rad + extra, m = n + 2 * pad;
    // A missing neighbor (world edge, failed fetch) extends this tile's edge.
    const near = pad === 0 ? [center] : await Promise.all([-1, 0, 1].flatMap(dy => [-1, 0, 1].map(dx => {
        if (!dx && !dy) return center;
        if (y + dy < 0 || y + dy >= N) return null;
        return demHeights(z, (x + dx + N) % N, y + dy, signal).catch(() => null);
    })));
    const pending = near.some(t => t?.pending), tiles = near.map(t => t?.h);
    await after2d();
    signal.throwIfAborted();
    if (pad === 0) return {g: center.h, m, pad, cell, pending};
    const clamp = (v) => Math.min(n - 1, Math.max(0, v));
    const g = new Float32Array(m * m);
    for (let j = 0; j < m; j++) {
        const r = j - pad, ty = r < 0 ? 0 : r >= n ? 2 : 1;
        for (let i = 0; i < m; i++) {
            const c = i - pad, tx = c < 0 ? 0 : c >= n ? 2 : 1, t = tiles[ty * 3 + tx];
            g[j * m + i] = t ? t[(r - (ty - 1) * n) * n + c - (tx - 1) * n] : center.h[clamp(r) * n + clamp(c)];
        }
    }
    return {g: rad ? gaussianBlur(g, m, sigma, rad) : g, m, pad, cell, pending};
}

// ---- Sun shadows: "sun://{z}/{x}/{y}?t={ms}" ----
//
// Real sunlight for one instant: the sun's position at the tile center,
// Lambert light on the smoothed surface, and cast shadows from a ray march
// toward the sun. The march reads the smoothed tile (+ SUN_FINE px of its
// neighbors) for the first SUN_FINE px, then a 3x3 block of tiles
// SUN_COARSE zooms up (>= 2048 px of reach: ~14 km at z14), so long evening
// shadows from far ridges still land. The penumbra is the sun's disc.

// Sun azimuth (rad, clockwise from north) and altitude (rad) -- SunCalc's
// low-precision formulas, well under 0.1 deg.
export function sunPosition(ms, lat, lon) {
    const rad = Math.PI / 180, d = ms / 864e5 - 10957.5; // days since J2000
    const M = rad * (357.5291 + 0.98560028 * d);
    const L = M + rad * (1.9148 * Math.sin(M) + 0.02 * Math.sin(2 * M) + 0.0003 * Math.sin(3 * M) + 102.9372) + Math.PI;
    const e = rad * 23.4397, dec = Math.asin(Math.sin(e) * Math.sin(L));
    const H = rad * (280.16 + 360.9856235 * d + lon) - Math.atan2(Math.sin(L) * Math.cos(e), Math.cos(L));
    const phi = lat * rad;
    return {
        az: Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(phi) - Math.tan(dec) * Math.cos(phi)) + Math.PI,
        alt: Math.asin(Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(H)),
    };
}

const SUN_FINE = 64, SUN_COARSE = 3, SUN_DISC = 0.27 * Math.PI / 180;
const SHADOW_RGB = [20, 28, 52], LIGHT_RGB = [255, 236, 190];  // sky-lit shade, warm sun
const SHADOW_A = 0.6, LIGHT_A = 0.25;

const bilinear = (g, m, u, v) => {
    const c = Math.floor(u), r = Math.floor(v), fx = u - c, fy = v - r, i = r * m + c;
    return (g[i] * (1 - fx) + g[i + 1] * fx) * (1 - fy) + (g[i + m] * (1 - fx) + g[i + m + 1] * fx) * fy;
};

async function sunTile({url}, abortController) {
    const [path, query] = url.split("?");
    const [z, x, y] = parseTileUrl(path), signal = abortController.signal, n = DEM_DIM;
    const {az, alt} = sunPosition(Number(new URLSearchParams(query).get("t")), tileLat(y + 0.5, z), tileLon(x + 0.5, z));
    if (alt < -SUN_DISC) {  // night
        const rgba = new Uint8Array(n * n * 4), px = Uint8Array.of(...SHADOW_RGB, SHADOW_A * 255);
        for (let i = 0; i < rgba.length; i += 4) rgba.set(px, i);
        return {data: await encodePng(rgba, n, n)};
    }
    const d = Math.min(SUN_COARSE, z), zc = z - d, Nc = 2 ** zc, cx = x >> d, cy = y >> d, M = 3 * n;
    const [fine, coarseTiles] = await Promise.all([
        smoothHeights(z, x, y, signal, SUN_FINE + 2),  // +2: rays from px n, bilinear reads one px further
        Promise.all([-1, 0, 1].flatMap(dy => [-1, 0, 1].map(dx => cy + dy < 0 || cy + dy >= Nc ? null
            : demHeights(zc, (cx + dx + Nc) % Nc, cy + dy, signal).catch(() => null)))),
    ]);
    signal.throwIfAborted();
    const {g, m, pad, cell} = fine;
    // Missing coarse tiles (world edge, failed fetch) are low ground: no shadow.
    const coarse = new Float32Array(M * M).fill(-1e4);
    coarseTiles.forEach((t, k) => {
        if (t) for (let r = 0; r < n; r++) coarse.set(t.h.subarray(r * n, r * n + n), ((Math.floor(k / 3) * n) + r) * M + (k % 3) * n);
    });
    const pending = fine.pending || coarseTiles.some(t => t?.pending);
    return {data: await inSunWorker({g, m, pad, cell, coarse, az, alt, d, x, y, cx, cy}), ...maxAge(pending)};
}

// The heavy half, in sun-worker.js: fetching and the height caches stay on
// the main thread (the 3D terrain shares them), the march runs off it.
// ponytail: round-robin over a fixed pool, no load balancing or cancel; an
// aborted tile still finishes its march.
let sunWorkers = null, sunJobs = 0;
const sunPending = new Map();
function inSunWorker(job) {
    sunWorkers ??= Array.from({length: Math.min(4, Math.max(1, (navigator.hardwareConcurrency || 2) - 1))}, () => {
        const w = new Worker(new URL("./sun-worker.js", import.meta.url), {type: "module"});
        w.onmessage = ({data: {id, png, error}}) => {
            const p = sunPending.get(id);
            sunPending.delete(id);
            if (error) p.reject(new Error(error));
            else p.resolve(png);
        };
        // A worker that fails to load would leave its tiles waiting forever.
        w.onerror = (e) => {
            console.error("sun worker failed", e.message);
            sunPending.forEach(p => p.reject(new Error("sun worker failed")));
            sunPending.clear();
        };
        return w;
    });
    const id = sunJobs++;
    return new Promise((resolve, reject) => {
        sunPending.set(id, {resolve, reject});
        sunWorkers[id % sunWorkers.length].postMessage({id, job}, [job.coarse.buffer]);
    });
}

// Light and cast shadows of one tile, as PNG bytes. Pure: runs in the worker.
export async function shadeSun({g, m, pad, cell, coarse, az, alt, d, x, y, cx, cy}) {
    const n = DEM_DIM, M = 3 * n, rgba = new Uint8Array(n * n * 4);
    let hMax = -Infinity;
    for (const v of coarse) if (v > hMax) hMax = v;
    for (const v of g) if (v > hMax) hMax = v;

    const sx = Math.sin(az) * Math.cos(alt), sy = Math.cos(az) * Math.cos(alt), sz = Math.sin(alt);
    const dx = Math.sin(az), dy = -Math.cos(az);  // toward the sun, in px (rows run south)
    const tanHi = Math.tan(Math.min(alt + SUN_DISC, 1.55)), tanLo = Math.tan(alt - SUN_DISC);
    const flat = Math.max(sz, 0.05), cell8 = 8 * cell, scale = 2 ** -d;
    // Coarse px of fine px (c, r) of this tile: cell centers at integers.
    const offX = (x * n) * scale - (cx - 1) * n - 0.5, offY = (y * n) * scale - (cy - 1) * n - 0.5;
    const at = (c, r) => g[(r + pad) * m + c + pad];
    // Cast shadows on every 2nd px, up to px n (the neighbor's px 0, thus no
    // seams), then bilinear: 4x fewer rays, a ~1 px softer shadow edge.
    const H = n / 2 + 1, sun = new Float32Array(H * H);
    for (let k = 0; k < H * H; k++) {
        const c = 2 * (k % H), r = 2 * Math.floor(k / H), h0 = at(c, r);
        let maxT = -Infinity;
        for (let s = 1; ;) {
            let hh;
            if (s <= SUN_FINE) hh = bilinear(g, m, c + pad + s * dx, r + pad + s * dy);
            else {
                const u = offX + (c + 0.5 + s * dx) * scale, v = offY + (r + 0.5 + s * dy) * scale;
                if (u < 0 || v < 0 || u >= M - 1 || v >= M - 1) break;
                hh = bilinear(coarse, M, u, v);
            }
            const tt = (hh - h0) / (s * cell);
            if (tt > maxT && (maxT = tt) >= tanHi) break;  // sun fully hidden
            if (h0 + s * cell * tanLo > hMax) break;       // ray above all terrain
            s += s < SUN_FINE ? 1 : Math.min(s * 0.05, 1 / scale);  // <= 1 coarse px: no skipped ridges
        }
        sun[k] = Math.min(1, Math.max(0, (tanHi - maxT) / (tanHi - tanLo)));
    }
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        const lit = bilinear(sun, H, c / 2, r / 2);
        // Horn gradient: east and south, as in slopeTile.
        const gx = (at(c + 1, r - 1) + 2 * at(c + 1, r) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c - 1, r) - at(c - 1, r + 1)) / cell8;
        const gs = (at(c - 1, r + 1) + 2 * at(c, r + 1) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c, r - 1) - at(c + 1, r - 1)) / cell8;
        const light = lit * Math.max(0, (-gx * sx + gs * sy + sz) / Math.hypot(gx, gs, 1));
        // Flat sunlit ground stays clear; darker or brighter than it is painted.
        const i = 4 * (r * n + c), dark = light < flat, rgb = dark ? SHADOW_RGB : LIGHT_RGB;
        rgba[i] = rgb[0], rgba[i + 1] = rgb[1], rgba[i + 2] = rgb[2];
        rgba[i + 3] = Math.round(dark ? (1 - light / flat) * SHADOW_A * 255 : (light - flat) / (1 - flat) * LIGHT_A * 255);
    }
    return encodePng(rgba, n, n);
}

// Slope-angle classes, avalanche-map style; below the lowest is transparent.
const SLOPE_CLASSES = [[45, [160, 0, 200]], [40, [230, 0, 30]], [35, [255, 155, 0]], [30, [255, 225, 0]]];
const slopeClassColor = (deg) => SLOPE_CLASSES.find(([min]) => deg >= min)?.[1];

// Continuous ramp for the gentle slopes the classes leave blank (e.g. for
// picking flat ground): reversed viridis (perceptually uniform, CVD-safe),
// yellow at 0 deg to dark purple at 50+ deg. Stops are denser at low angles,
// where small differences matter most; 30 deg falls on a stop.
const SLOPE_RAMP = [[0, [253, 231, 37]], [3, [181, 222, 43]], [6, [110, 206, 88]], [10, [53, 183, 121]], [15, [31, 158, 137]],
    [20, [38, 130, 142]], [25, [49, 104, 142]], [30, [62, 73, 137]], [40, [72, 40, 120]], [50, [68, 1, 84]]];
function slopeRampColor(deg) {
    const i = Math.max(0, SLOPE_RAMP.findIndex(([d]) => d > deg) - 1);
    const [d0, c0] = SLOPE_RAMP[i], [d1, c1] = SLOPE_RAMP[Math.min(i + 1, SLOPE_RAMP.length - 1)];
    const f = d1 > d0 ? Math.min(1, (deg - d0) / (d1 - d0)) : 0;
    return c0.map((v, k) => Math.round(v + f * (c1[k] - v)));
}

// Colour per 0.1 deg (0..90), so no pixel searches the stops.
const slopeLut = (colorFor) => Array.from({length: 901}, (_, k) => colorFor(k / 10));
const SLOPE_CLASS_LUT = slopeLut(slopeClassColor), SLOPE_RAMP_LUT = slopeLut(slopeRampColor);

// MapLibre has no slope layer, so "slope://{z}/{x}/{y}" (classes) and
// "slope-ramp://{z}/{x}/{y}" (continuous) tiles are computed from the
// smoothed composite heights: Horn 3x3 gradient, colored, PNG.
async function slopeTile({url}, abortController, lut) {
    const n = DEM_DIM, {g, m, pad, cell, pending} = await smoothHeights(...parseTileUrl(url), abortController.signal, 1);
    const cell8 = 8 * cell;
    const at = (c, r) => g[(r + pad) * m + c + pad];
    const rgba = new Uint8Array(n * n * 4);
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        const dx = (at(c + 1, r - 1) + 2 * at(c + 1, r) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c - 1, r) - at(c - 1, r + 1)) / cell8;
        const dy = (at(c - 1, r + 1) + 2 * at(c, r + 1) + at(c + 1, r + 1) - at(c - 1, r - 1) - 2 * at(c, r - 1) - at(c + 1, r - 1)) / cell8;
        const rgb = lut[Math.floor(Math.atan(Math.hypot(dx, dy)) * 1800 / Math.PI)];
        if (!rgb) continue;
        const i = 4 * (r * n + c);
        rgba[i] = rgb[0], rgba[i + 1] = rgb[1], rgba[i + 2] = rgb[2], rgba[i + 3] = 255;
    }
    return {data: await encodePng(rgba, n, n), ...maxAge(pending)};
}

// "contour://{z}/{x}/{y}": contour lines drawn straight off the composite
// heights, so they're as sharp as the best DEM there (LiDAR, not the coarse global
// z14 vector contours). Each pixel's distance to the nearest isoline is
// |h - level| / |grad h| (in px), which gives anti-aliased lines with no
// tracing. Requested with tileSize DEM_DIM/2 (see catalog.js), so tile zoom
// is display zoom + 1 and the image is 2x supersampled.
const CONTOUR_RGB = [139, 90, 43];
async function contourTile({url}, abortController) {
    const [z, x, y] = parseTileUrl(url);
    const {h, pending} = await demHeights(z, x, y, abortController.signal);
    await after2d();
    const n = DEM_DIM, zoom = z - 1;
    const interval = zoom >= 16 ? 5 : zoom >= 15 ? 10 : zoom >= 14 ? 20 : zoom >= 12 ? 50 : 100;
    const at = (c, r) => h[Math.min(n - 1, Math.max(0, r)) * n + Math.min(n - 1, Math.max(0, c))];
    const rgba = new Uint8Array(n * n * 4);
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        // Central differences; a clamped edge spans one cell, not two.
        const gx = (at(c + 1, r) - at(c - 1, r)) / (c === 0 || c === n - 1 ? 1 : 2);
        const gy = (at(c, r + 1) - at(c, r - 1)) / (r === 0 || r === n - 1 ? 1 : 2);
        const grad = Math.hypot(gx, gy); // meters per px
        if (grad < 1e-6) continue;
        const v = at(c, r), k = Math.round(v / interval), index = k % 5 === 0;
        const dist = Math.abs(v - k * interval) / grad;
        const halfWidth = index ? 1.4 : 0.7;
        // Fade lines that crowd closer than ~3px (cliffs) instead of a solid smear.
        const spacing = (index ? 5 : 1) * interval / grad;
        const a = Math.min(1, Math.max(0, halfWidth + 0.5 - dist)) * Math.min(1, Math.max(0, (spacing - 2) / 2));
        if (a <= 0) continue;
        const i = 4 * (r * n + c);
        rgba[i] = CONTOUR_RGB[0], rgba[i + 1] = CONTOUR_RGB[1], rgba[i + 2] = CONTOUR_RGB[2], rgba[i + 3] = Math.round(a * 255);
    }
    return {data: await encodePng(rgba, n, n), ...maxAge(pending)};
}

// Called by configureDem (initMap): maplibregl exists by then.
function registerDemProtocols() {
    maplibregl.addProtocol("dem", demTile);
    maplibregl.addProtocol("sun", sunTile);
    maplibregl.addProtocol("slope", (req, ac) => slopeTile(req, ac, SLOPE_CLASS_LUT));
    maplibregl.addProtocol("slope-ramp", (req, ac) => slopeTile(req, ac, SLOPE_RAMP_LUT));
    maplibregl.addProtocol("contour", contourTile);
}

export const demMaxZoom = () => Math.max(14, LOCAL_DEM?.maxzoom ?? 0, DEM_SERVER?.maxzoom ?? 0, ...getCustomDemSources().map(s => s.maxzoom + (s.tileSize === 512 ? 1 : 0)));

export function demAttribution() {
    const credits = [...(LOCAL_DEM?.sources || []), ...(DEM_SERVER ? [DEM_SERVER] : []), ...getCustomDemSources()].map(s => s.attribution).filter(Boolean);
    return credits.join(" &middot; ");
}

// The composite DEM as a raster-dem source -- the one map.setTerrain() (see
// initMap) extrudes, and what the Elevation overlay tints. A function since
// its zoom range follows the current custom links (rebuilt on change, see
// map.js's reloadTerrainSource).
export const TERRAIN_DEM_SOURCE_ID = "terrain-dem";

// dsm: the surface model (tree tops, roofs), for the 3D terrain only (see
// map.js's setTerrainSurface); everything else reads the ground.
// terrain: the 3D mesh, which asks for no tile finer than TERRAIN_MAX_ZOOM (MapLibre overzooms
// beyond): at z18 a pitched view needs ~16x the tiles of z16 for detail the mesh does not show.
// Elevation, slope and shadows keep the full zoom.
export const TERRAIN_MAX_ZOOM = 16;
export function terrainDemSource(dsm = false, terrain = false) {
    return {
        type: "raster-dem",
        tiles: [`dem://{z}/{x}/{y}${dsm ? "?dsm" : ""}`],
        tileSize: DEM_DIM,
        maxzoom: Math.min(terrain ? TERRAIN_MAX_ZOOM : 99, Math.max(demMaxZoom(), dsm && DEM_SERVER?.dsm?.maxzoom || 0)),
        encoding: "mapbox",
        attribution: demAttribution(),
    };
}
