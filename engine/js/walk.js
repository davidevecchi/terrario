// ---- Walking overlays: the engine server's walk model (mapengine/walk.py: slope, cover, trails, bridges, cliffs,
// water), the settings and the time bands here ----
//
// Walking is not symmetric (up is slower than down), so every overlay has a direction:
//   Walking speed   the speed heading uphill, downhill or to a compass point (/walkspeed: sar.speed_tile);
//   Impassable      cliffs, water and ground too steep to climb straight (/impassable: walk.impassable);
//   Walking time    time from the pin to each pixel, or from each pixel to the pin (/walktime: sar.walk_time),
//                   drawn here in 15 min bands (walktime://).
import {DEM_DIM, encodePng, maxAge, parseTileUrl, serverDemOn} from "./dem.js";
import {t} from "./i18n.js";

// The steepest slope a walker climbs straight. No study gives one angle: Tobler's and Naismith's rules have no cutoff,
// and the walk.py value (tan 40 deg = 0.84) has no source. So it is a setting.
const LIMITS = [30, 35, 40, 45, 50];

// ---- the time field: from the engine server ----

const Z = 12, MAX_T = 7200, BAND = 900;  // the server's grid (sar.walk_time): z12 = 27 m cells at 46 N; 2 h in 15 min bands
const state = {server: null, start: null, to: false, field: null, ctl: null, v: 0, bearing: "up", limit: 40};
const refreshers = new Set();  // each active overlay's "load my tiles again" (see attach)

// {T, W, px0, py0}: the times (s; Infinity: farther than 2 h) on the z12 pixel grid, window top-left (px0, py0).
async function walkField(lon, lat, to, signal) {
    const q = new URLSearchParams({lon, lat, to: +to, limit: state.limit});
    const r = await fetch(`${state.server}/walktime?${q}`, {signal});
    if (!r.ok) throw new Error(`walking time: ${r.status}`);
    const buf = await r.arrayBuffer();  // int32 [W, px0, py0, 0], then W x W uint16 seconds (65535: farther)
    const [W, px0, py0] = new Int32Array(buf, 0, 4);
    return {T: Float32Array.from(new Uint16Array(buf, 16), (t) => t === 65535 ? Infinity : t), W, px0, py0};
}

// A new pin or direction: abort the older solve, start this one, return its promise.
function recompute() {
    state.ctl?.abort();
    state.ctl = new AbortController();
    state.v++;
    const {lng, lat} = state.start;
    state.field = walkField(lng, lat, state.to, state.ctl.signal);
    state.field.catch(() => {});  // an aborted one is no error; a tile asks it again
    return state.field;
}

// ---- colours ----

const hex = (c) => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
const TIME_COLORS = ["#fde725", "#b5de2b", "#6ece58", "#35b779", "#1f9e89", "#26828e", "#31688e", "#482878"];  // viridis, fast to slow
const TIME_RGB = TIME_COLORS.map(hex);
// ---- protocols ----

// 8 headings, clockwise from north; "up" and "down" follow the steepest line (sar.BEARINGS).
const BEARINGS = ["up", "down", "N", "NE", "E", "SE", "S", "SW", "W", "NW"];

function timeTile({url}, abortController) {
    const [z, x, y] = parseTileUrl(url);
    // Before the pin exists (the layer is added, then attached): an empty field.
    return (state.field ?? Promise.resolve({T: new Float32Array(1).fill(Infinity), W: 1, px0: 0, py0: 0})).then(async ({T, W, px0, py0}) => {
        const n = DEM_DIM, s = 2 ** (Z - z), rgba = new Uint8Array(n * n * 4);
        const at = (c, r) => (c < 0 || r < 0 || c >= W || r >= W) ? Infinity : T[r * W + c];
        for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
            const u = (x * n + i + 0.5) * s - 0.5 - px0, v = (y * n + j + 0.5) * s - 0.5 - py0;  // window coordinates
            const c = Math.floor(u), r = Math.floor(v), fx = u - c, fy = v - r;
            const a = at(c, r), b = at(c + 1, r), d = at(c, r + 1), e = at(c + 1, r + 1);
            // Bilinear where all four are reached, else the nearest cell: no ramp into the unreached.
            const tt = a + b + d + e < Infinity ? (a * (1 - fx) + b * fx) * (1 - fy) + (d * (1 - fx) + e * fx) * fy
                : at(Math.round(u), Math.round(v));
            if (!(tt < MAX_T)) continue;
            const o = 4 * (j * n + i), rgb = TIME_RGB[Math.min(7, Math.floor(tt / BAND))];
            rgba[o] = rgb[0], rgba[o + 1] = rgb[1], rgba[o + 2] = rgb[2], rgba[o + 3] = 255;
        }
        return {data: await encodePng(rgba, n, n), ...maxAge(false)};
    });
}

export function registerWalkProtocols() {
    maplibregl.addProtocol("walktime", timeTile);
}

// ---- catalog factories and controls ----

const lidar = () => serverDemOn() ? "&lidar=1" : "";  // Settings: "TN LiDAR (server)" ticked
const URLS = {  // the tile URL of each overlay for the current settings
    speed: () => `${state.server}/walkspeed/{z}/{x}/{y}.webp?d=${state.bearing}&limit=${state.limit}${lidar()}`,
    block: () => `${state.server}/impassable/{z}/{x}/{y}.png?limit=${state.limit}${lidar()}`,
    time: () => `walktime://{z}/{x}/{y}?v=${state.v}`,
};
const ATTRIBUTION = "&copy; OpenStreetMap contributors, ESA WorldCover 2021, Mapterhorn";
// The server's tiles: 512 px at z12-13 (sar.TILE_ZOOMS, ~6.6 m a pixel at z13), and with the LiDAR to z15
// (sar.LIDAR_ZOOMS, ~1.6 m), overzoomed above. Settings reloads them when the LiDAR is ticked (the entries' usesDem).
const rasterDesc = (id, kind) => ({
    sources: {[id]: kind === "time"
        ? {type: "raster", tiles: [URLS.time()], tileSize: DEM_DIM, minzoom: 9, maxzoom: 22, attribution: ATTRIBUTION}
        : {type: "raster", tiles: [URLS[kind]()], tileSize: 512, minzoom: 12, maxzoom: serverDemOn() ? 15 : 13,
            attribution: ATTRIBUTION + (serverDemOn() ? ", DTM &copy; Provincia autonoma di Trento (CC BY 4.0)" : "")}},
    layers: [{id, type: "raster", source: id, paint: {"raster-fade-duration": 0, "raster-opacity": 0.6}}],
    // Its tiles again when a setting changed. Returns the detach.
    attach: (map) => {
        const f = () => map.getSource(id)?.setTiles([URLS[kind]()]);
        refreshers.add(f);
        return () => refreshers.delete(f);
    },
});
const refreshAll = () => refreshers.forEach(f => f());

const select = (options, value, label, onchange) => {
    const el = document.createElement("select");
    for (const o of options) el.add(new Option(label(o), o, false, o == value));
    el.onchange = () => onchange(el.value);
    return el;
};
const limitSelect = () => select(LIMITS, state.limit, (d) => `${t("walkLimit")} ${d}°`, (d) => {
    state.limit = +d;
    state.reload?.();  // the walk time is solved again; the others load their tiles
    refreshAll();
});

export const walkSpeedOverlay = (id, server) => (state.server = server, rasterDesc(id, "speed"));
export function walkSpeedControl() {
    return select(BEARINGS, state.bearing, (b) => b === "up" || b === "down" ? t(b === "up" ? "walkUp" : "walkDown") : `${t("walkHeading")} ${b}`, (b) => {
        state.bearing = b;
        refreshAll();
    });
}

export const walkBlockOverlay = (id, server) => (state.server = server, rasterDesc(id, "block"));
export const walkBlockControl = limitSelect;

// The pin is draggable; the server solves the walk again when it is dropped (the first pin in an area: ~15-30 s, as
// the server loads the ground; then ~1 s).
export function walkTimeOverlay(id, server) {
    state.server = server;
    const desc = rasterDesc(id, "time"), raster = desc.attach;
    desc.attach = (map) => {
        const detach = raster(map);
        const pin = new maplibregl.Marker({draggable: true, color: "#482878"});
        const go = () => recompute().then(() => refreshAll(), (err) => err.name !== "AbortError" && console.warn(err));
        state.start ??= map.getCenter();
        state.reload = go;
        pin.setLngLat(state.start).addTo(map);
        pin.on("dragend", () => { state.start = pin.getLngLat(); go(); });
        go();
        return () => { pin.remove(); state.ctl?.abort(); state.reload = null; detach(); };
    };
    return desc;
}
export function walkTimeControl() {
    const wrap = document.createElement("span");
    const bar = document.createElement("i");  // the bands: 0 .. 2 h
    bar.style.cssText = `width:60px;background:linear-gradient(to right,${TIME_COLORS.join(",")})`;
    bar.title = "0 – 2 h";
    wrap.append(select(["from", "to"], state.to ? "to" : "from", (d) => t(d === "to" ? "walkTo" : "walkFrom"), (d) => { state.to = d === "to"; state.reload?.(); }), bar);
    return wrap;
}
