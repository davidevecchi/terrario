// ---- Sun shadows: "sun://{z}/{x}/{y}?t={ms}[&hi]", on the GPU ----
//
// Real sunlight for one instant: the sun's position at the tile center,
// Lambert light on the smoothed surface, and cast shadows from a ray march
// toward the sun, one ray per pixel. The march reads the smoothed tile (+ FINE px
// of its neighbors) for the first FINE px, then a 3x3 block of tiles COARSE
// zooms up (>= 2048 px of reach: ~14 km at z14; one zoom more for a "hi" tile,
// see catalog.js), so long evening shadows from far ridges still land. The
// penumbra is the sun's disc.
//
// The march is one WebGL2 fragment shader. The heights stay on the GPU as
// textures (an LRU), thus a new time is one draw per tile: the time drag
// (catalog.js) reloads the tiles once per frame. Raster tiles, not a custom
// layer: MapLibre drapes them on the globe and the 3D terrain.

// Nothing from dem.js at load time: it imports this module (a cycle).
import {DEM_DIM, demHeights, maxAge, parseTileUrl, smoothHeights, tileLat, tileLon} from "./dem.js";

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

const FINE = 64, COARSE = 3, DISC = 0.27 * Math.PI / 180;
const SHADOW_RGB = [20, 28, 52], LIGHT_RGB = [255, 236, 190];  // sky-lit shade, warm sun
const SHADOW_A = 0.6, LIGHT_A = 0.25;
const glsl = (rgb) => rgb.map(v => (v / 255).toFixed(4)).join(", ");

const VERTEX = `#version 300 es
void main() {  // one triangle over the whole tile
    gl_Position = vec4(float((gl_VertexID & 1) << 2) - 1.0, float((gl_VertexID & 2) << 1) - 1.0, 0.0, 1.0);
}`;

// Same march as the CPU version it replaces: bilinear heights (4 texelFetch:
// R32F has no linear filter without an extension), 1 px steps over the fine
// grid, then steps growing 5 % up to one coarse px (no skipped ridges).
const FRAGMENT = `#version 300 es
precision highp float;
precision highp int;
uniform highp sampler2D uFine, uCoarse;
uniform int uN, uPad;
uniform float uCell, uTanHi, uTanLo, uFlat, uScale, uHMax;
uniform vec2 uDir, uOff;
uniform vec3 uSun;
out vec4 color;

float h(highp sampler2D t, ivec2 p) { return texelFetch(t, p, 0).r; }
float bilinear(highp sampler2D t, vec2 p) {
    ivec2 i = ivec2(floor(p));
    vec2 f = p - vec2(i);
    return mix(mix(h(t, i), h(t, i + ivec2(1, 0)), f.x), mix(h(t, i + ivec2(0, 1)), h(t, i + ivec2(1, 1)), f.x), f.y);
}

void main() {
    int c = int(gl_FragCoord.x), r = uN - 1 - int(gl_FragCoord.y);  // row 0: north, the bitmap's top
    ivec2 p = ivec2(c, r) + uPad;
    float h0 = h(uFine, p);
    // Past sEnd the ray is above all terrain, even at the disc's lower edge.
    float sEnd = uTanLo > 0.0 ? (uHMax - h0) / (uCell * uTanLo) : 1e30;
    float maxT = -1e30;
    bool done = false;
    for (int s = 1; s <= ${FINE}; s++) {
        float fs = float(s);
        maxT = max(maxT, (bilinear(uFine, vec2(p) + fs * uDir) - h0) / (fs * uCell));
        if (maxT >= uTanHi || fs > sEnd) { done = true; break; }
    }
    if (!done) {
        float stepMax = 1.0 / uScale, lim = float(textureSize(uCoarse, 0).x - 1);
        vec2 q0 = uOff + (vec2(c, r) + 0.5) * uScale, dq = uDir * uScale;
        for (float s = ${FINE}.0 + min(${FINE * 0.05}, stepMax); s < 1e6; s += min(s * 0.05, stepMax)) {  // ends at the bounds check
            vec2 q = q0 + s * dq;
            if (q.x < 0.0 || q.y < 0.0 || q.x >= lim || q.y >= lim) break;
            maxT = max(maxT, (bilinear(uCoarse, q) - h0) / (s * uCell));
            if (maxT >= uTanHi || s > sEnd) break;
        }
    }
    float lit = clamp((uTanHi - maxT) / (uTanHi - uTanLo), 0.0, 1.0);
    // Horn gradient: east and south, as in dem.js's slopeTile.
    float nw = h(uFine, p + ivec2(-1, -1)), n = h(uFine, p + ivec2(0, -1)), ne = h(uFine, p + ivec2(1, -1));
    float w = h(uFine, p + ivec2(-1, 0)), e = h(uFine, p + ivec2(1, 0));
    float sw = h(uFine, p + ivec2(-1, 1)), s = h(uFine, p + ivec2(0, 1)), se = h(uFine, p + ivec2(1, 1));
    float gx = (ne + 2.0 * e + se - nw - 2.0 * w - sw) / (8.0 * uCell);
    float gs = (sw + 2.0 * s + se - nw - 2.0 * n - ne) / (8.0 * uCell);
    float light = lit * max(0.0, dot(vec3(-gx, gs, 1.0), uSun) / length(vec3(gx, gs, 1.0)));
    // Flat sunlit ground stays clear; darker or brighter than it is painted. Premultiplied.
    color = light < uFlat
        ? vec4(${glsl(SHADOW_RGB)}, 1.0) * (1.0 - light / uFlat) * ${SHADOW_A}
        : vec4(${glsl(LIGHT_RGB)}, 1.0) * (light - uFlat) / (1.0 - uFlat) * ${LIGHT_A};
}`;

// One WebGL2 context for all tiles, made on first use.
// ponytail: no context-loss handling; a lost context fails tiles until reload.
let gl = null, uniforms = null;
function context() {
    if (gl) return gl;
    const g = new OffscreenCanvas(DEM_DIM, DEM_DIM).getContext("webgl2", {antialias: false, depth: false});
    if (!g) throw new Error("sun shadows need WebGL2");
    const shader = (type, src) => {
        const s = g.createShader(type);
        g.shaderSource(s, src);
        g.compileShader(s);
        if (!g.getShaderParameter(s, g.COMPILE_STATUS)) throw new Error(g.getShaderInfoLog(s));
        return s;
    };
    const prog = g.createProgram();
    g.attachShader(prog, shader(g.VERTEX_SHADER, VERTEX));
    g.attachShader(prog, shader(g.FRAGMENT_SHADER, FRAGMENT));
    g.linkProgram(prog);
    if (!g.getProgramParameter(prog, g.LINK_STATUS)) throw new Error(g.getProgramInfoLog(prog));
    g.useProgram(prog);
    uniforms = Object.fromEntries(["uFine", "uCoarse", "uN", "uPad", "uCell", "uTanHi", "uTanLo", "uFlat", "uScale", "uHMax", "uDir", "uOff", "uSun"]
        .map(u => [u, g.getUniformLocation(prog, u)]));
    g.uniform1i(uniforms.uFine, 0);
    g.uniform1i(uniforms.uCoarse, 1);
    g.viewport(0, 0, DEM_DIM, DEM_DIM);
    return gl = g;
}

// Height grids by key, {h, w, max, tex, ...}: the CPU array stays (the fine one is
// smoothHeights' cached array anyway), the texture is uploaded on use and freed when
// the entry leaves the LRU. A pending grid (see dem.js's maxAge) is not kept.
// Tiles that want the same grid at once (a coarse block serves ~64) share one make;
// if its maker is aborted, the others make it again themselves.
// ponytail: LRU by bytes, 160 MB of GPU memory.
const grids = new Map(), making = new Map();
let gridBytes = 0;
async function grid(key, make, signal) {
    const e = grids.get(key);
    if (e) {
        grids.delete(key);
        grids.set(key, e);
        return e;
    }
    let p = making.get(key);
    const mine = !p;
    if (mine) {
        p = make().then(r => keep(key, r));
        making.set(key, p);
        p.then(() => making.delete(key), () => making.delete(key));
    }
    try {
        return await p;
    } catch (err) {
        if (mine || signal.aborted) throw err;
        return grid(key, make, signal);
    }
}
function keep(key, r) {
    let max = -Infinity;
    for (const v of r.h) if (v > max) max = v;
    const e = {...r, key, max, tex: null};
    if (e.pending) return e;
    grids.set(key, e);
    gridBytes += e.h.byteLength;
    for (const [k, old] of grids) {
        if (gridBytes <= 160e6) break;
        grids.delete(k);
        gridBytes -= old.h.byteLength;
        if (old.tex) gl.deleteTexture(old.tex), old.tex = null;
    }
    return e;
}

function bind(unit, e) {
    gl.activeTexture(gl.TEXTURE0 + unit);
    if (!e.tex) {
        e.tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, e.tex);
        // NEAREST: a float texture with mipmap filtering is incomplete (reads 0).
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, e.w, e.w, 0, gl.RED, gl.FLOAT, e.h);
    } else gl.bindTexture(gl.TEXTURE_2D, e.tex);
}

function draw(fine, coarse, az, alt, d, x, y, cx, cy) {
    const n = DEM_DIM, scale = 2 ** -d;
    context();
    bind(0, fine);
    bind(1, coarse);
    const u = uniforms;
    gl.uniform1i(u.uN, n);
    gl.uniform1i(u.uPad, fine.pad);
    gl.uniform1f(u.uCell, fine.cell);
    gl.uniform1f(u.uTanHi, Math.tan(Math.min(alt + DISC, 1.55)));
    gl.uniform1f(u.uTanLo, Math.tan(alt - DISC));
    gl.uniform1f(u.uFlat, Math.max(Math.sin(alt), 0.05));
    gl.uniform1f(u.uScale, scale);
    gl.uniform1f(u.uHMax, Math.max(fine.max, coarse.max));
    gl.uniform2f(u.uDir, Math.sin(az), -Math.cos(az));  // toward the sun, in px (rows run south)
    // Coarse px of fine px (c, r) of this tile: cell centers at integers.
    gl.uniform2f(u.uOff, x * n * scale - (cx - 1) * n - 0.5, y * n * scale - (cy - 1) * n - 0.5);
    gl.uniform3f(u.uSun, Math.sin(az) * Math.cos(alt), Math.cos(az) * Math.cos(alt), Math.sin(alt));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    // A grid that left the LRU (or never joined it) while this tile waited: free it now.
    for (const e of [fine, coarse]) if (grids.get(e.key) !== e && e.tex) gl.deleteTexture(e.tex), e.tex = null;
    return gl.canvas.transferToImageBitmap();
}

// A night tile: the shade color, no heights needed. Not a canvas readback, thus
// no anti-fingerprinting noise (as for the shadow tiles). One bitmap for all:
// MapLibre copies it into each tile's texture and never closes it.
let night = null;
function nightTile() {
    if (night) return night;
    const n = DEM_DIM, rgba = new Uint8ClampedArray(n * n * 4), px = Uint8Array.of(...SHADOW_RGB, SHADOW_A * 255);
    for (let i = 0; i < rgba.length; i += 4) rgba.set(px, i);
    return night = createImageBitmap(new ImageData(rgba, n, n));
}

export async function sunTile({url}, abortController) {
    const [path, query] = url.split("?"), q = new URLSearchParams(query);
    const [z, x, y] = parseTileUrl(path), signal = abortController.signal, n = DEM_DIM;
    const {az, alt} = sunPosition(Number(q.get("t")), tileLat(y + 0.5, z), tileLon(x + 0.5, z));
    if (alt < -DISC) return {data: await nightTile()};
    const d = Math.min(COARSE + (q.has("hi") ? 1 : 0), z), zc = z - d, Nc = 2 ** zc, cx = x >> d, cy = y >> d, M = 3 * n;
    const [fine, coarse] = await Promise.all([
        grid(`f${z}/${x}/${y}`, async () => {
            // +2: rays from px n - 1 read the bilinear one px further, and the gradient one px
            const {g, m, pad, cell, pending} = await smoothHeights(z, x, y, signal, FINE + 2);
            return {h: g, w: m, pad, cell, pending};
        }, signal),
        grid(`c${zc}/${cx}/${cy}`, async () => {
            const tiles = await Promise.all([-1, 0, 1].flatMap(dy => [-1, 0, 1].map(dx => cy + dy < 0 || cy + dy >= Nc ? null
                : demHeights(zc, (cx + dx + Nc) % Nc, cy + dy, signal).catch(() => null))));
            signal.throwIfAborted();
            // Missing coarse tiles (world edge, failed fetch) are low ground: no shadow.
            const h = new Float32Array(M * M).fill(-1e4);
            tiles.forEach((t, k) => {
                if (t) for (let r = 0; r < n; r++) h.set(t.h.subarray(r * n, r * n + n), ((Math.floor(k / 3) * n) + r) * M + (k % 3) * n);
            });
            return {h, w: M, pending: tiles.some(t => t?.pending)};
        }, signal),
    ]);
    signal.throwIfAborted();
    return {data: draw(fine, coarse, az, alt, d, x, y, cx, cy), ...maxAge(fine.pending || coarse.pending)};
}
