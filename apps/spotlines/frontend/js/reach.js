// ---- Reach hue: where the other end of a line can go ----
//
// Around one anchor, tints every point whose distance is inside the length
// slider and whose slope from the anchor (ground to ground, like the
// backend's slope_deg) is within Max slope: green when flat, red at the limit.
// Drawn by the "reach://" protocol from the engine's composite DEM, so it uses
// the same heights as the map (PAT LiDAR where cached).
import { demHeights, demMaxZoom, encodePng, DEM_DIM } from '../engine/js/dem.js';
import { map, haversine } from './map.js';
import { lengthRange } from './length.js';

let reach = null;  // {center: [lon, lat], h0, min, max, tan}
let version = 0;   // bumped on every show/hide: a late height lookup is dropped
let protocolReady = false;

const worldPx = (z) => DEM_DIM * 2 ** z;
const lonOf = (px, z) => px / worldPx(z) * 360 - 180;
const latOf = (py, z) => Math.atan(Math.sinh(Math.PI * (1 - 2 * py / worldPx(z)))) * 180 / Math.PI;

// HSL(120° * (1 - t), 90 %, 45 %): t = 0 green, 1 red.
function hue(t) {
    const hh = 2 * (1 - t), c = 0.81, x = c * (1 - Math.abs(hh % 2 - 1)), m = 0.045;
    const [r, g] = hh < 1 ? [c, x] : [x, c];
    return [r + m, g + m, m].map(v => Math.round(v * 255));
}

async function reachTile({url}, ac) {
    const [z, x, y] = url.slice('reach://'.length).split('/').map(Number);
    const r = reach;
    const rgba = new Uint8Array(DEM_DIM * DEM_DIM * 4);
    if (r) {
        const {h} = await demHeights(z, x, y, ac.signal);
        for (let j = 0; j < DEM_DIM; j++) {
            const lat = latOf(y * DEM_DIM + j + 0.5, z);
            for (let i = 0; i < DEM_DIM; i++) {
                const d = haversine(r.center, [lonOf(x * DEM_DIM + i + 0.5, z), lat]);
                if (d < r.min || d > r.max) continue;
                const t = Math.abs(h[j * DEM_DIM + i] - r.h0) / d / r.tan;  // 1 = at the slope limit
                if (t <= 1) rgba.set([...hue(t), 120], 4 * (j * DEM_DIM + i));
            }
        }
    }
    return {data: await encodePng(rgba, DEM_DIM, DEM_DIM)};
}

async function heightAt([lon, lat]) {
    const z = demMaxZoom(), n = 2 ** z;
    const fx = (lon + 180) / 360 * n;
    const fy = (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * n;
    const {h} = await demHeights(z, Math.floor(fx), Math.floor(fy), new AbortController().signal);
    return h[Math.floor(fy % 1 * DEM_DIM) * DEM_DIM + Math.floor(fx % 1 * DEM_DIM)];
}

function removeLayer() {
    if (map.getLayer('reach')) map.removeLayer('reach');
    if (map.getSource('reach')) map.removeSource('reach');
}

export const reachCenter = () => reach?.center ?? null;

export async function showReach(center) {
    if (!protocolReady) {
        maplibregl.addProtocol('reach', reachTile);
        protocolReady = true;
    }
    const [min, max] = lengthRange.get().map(Number);
    const slope = parseFloat(document.getElementById('maxSlope').value) || 0;
    const token = ++version;
    const h0 = await heightAt(center).catch(() => null);
    if (token !== version || h0 == null) return;
    reach = {center, h0, min, max, tan: Math.tan(Math.max(0.05, slope) * Math.PI / 180)};
    removeLayer();  // a new source: MapLibre keeps tiles per source
    const dLat = max / 111_320, dLon = dLat / Math.cos(center[1] * Math.PI / 180);
    map.addSource('reach', {
        type: 'raster', tiles: ['reach://{z}/{x}/{y}'], tileSize: DEM_DIM, maxzoom: demMaxZoom(),
        bounds: [center[0] - dLon, center[1] - dLat, center[0] + dLon, center[1] + dLat],
    });
    map.addLayer({id: 'reach', type: 'raster', source: 'reach'}, 'lines-outline-solid');
}

export function hideReach() {
    version++;
    reach = null;
    removeLayer();
}

// Follow the filters while shown.
const refresh = () => reach && showReach(reach.center);
lengthRange.on('set', refresh);
document.getElementById('maxSlope').addEventListener('input', refresh);
