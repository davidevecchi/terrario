// ---- "Climbing routes" overlay: OSM crags and routes, from the engine server's /osm/climbing, from a static set of
// elements that the page loads (load), or, with neither, straight from Overpass. All give OSM elements; toGeojson turns them into features.
//
// Each route foot gets a climber icon and its name, horizontal; labels give way where they collide. Each icon + label is one image, drawn on a canvas
// when the data arrives (symbol text would need glyphs from a web service). Not on
// MapLibre's request: v6 has one missing-image resolver per map, and sterrario owns it. The data follows the view from MINZOOM.

const MINZOOM = 13;
const CELL = 0.025;  // the server's OSM cache cells: small pans ask for the same bbox
const COLOR = "#1b5e20";
const ICON = 18;     // css px
const SCALE = Math.max(devicePixelRatio || 1, 2);  // canvas px per css px: at least 2, sharp on any screen
const PREFIX = "climb|";

const ICON_ONLY = `${PREFIX}r|`;

const OVERPASS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"];  // mirrors of mapengine/osm.py with CORS (kumi answers 200 with an HTML error)

// The view's [south, west, north, east], snapped to CELL; null below MINZOOM or over 0.3 degrees.
function viewBbox(map) {
    if (map.getZoom() < MINZOOM) return null;
    const b = map.getBounds();
    const [s, w] = [b.getSouth(), b.getWest()].map(v => (Math.floor(v / CELL) * CELL).toFixed(3));
    const [n, e] = [b.getNorth(), b.getEast()].map(v => (Math.ceil(v / CELL) * CELL).toFixed(3));
    return n - s > 0.3 || e - w > 0.3 ? null : [s, w, n, e];
}

// The Overpass QL query's elements (the first mirror that answers).
export async function overpass(ql) {
    let err;
    for (const u of OVERPASS) {
        try {
            const r = await fetch(`${u}?data=${encodeURIComponent(ql)}`), d = r.ok && await r.json();
            if (d?.elements) return d.elements;
            err = new Error(d ? d.error || d.remark : `${r.status}`);  // overpass-api.de sends a ban as 200 + {"error"}
        } catch (x) { err = x; }
    }
    throw err;
}

// The bbox's OSM elements: the server's cache, else Overpass. Also for tools that
// write a static set (e.g. valle-incantata's tools/osm_climbing.mjs).
export async function fetchElements(server, [s, w, n, e]) {
    if (!server) return overpass(`[out:json][timeout:60];nwr[climbing](${s},${w},${n},${e});out body;>;out skel qt;`);
    const r = await fetch(`${server}/osm/climbing?south=${s}&west=${w}&north=${n}&east=${e}`), d = r.ok && await r.json();
    if (d?.elements) return d.elements;
    throw new Error(d ? d.error || d.remark : `${r.status}`);
}

// The features with a point in the bbox.
const inView = ({features}, [s, w, n, e]) => ({type: "FeatureCollection", features: features.filter(({geometry: g}) =>
    (g.type === "Point" ? [g.coordinates] : g.coordinates).some(([x, y]) => x >= w && x <= e && y >= s && y <= n))});

// OSM elements -> features. A route (`climbing=route` way, drawn bottom to top, or a `climbing=route_bottom|route`
// node) gets a "route" point at its foot with `label` (name, else grade); a route way also comes as a "line".
// A crag (`climbing=crag|area` node, or the centre of such a way) gets a "route" point too.
export function toGeojson(elements) {
    const nodes = new Map(elements.filter(e => e.type === "node").map(e => [e.id, e]));
    const ways = elements.filter(e => e.type === "way" && e.nodes?.length > 1).map(w => [w, w.tags || {}, w.nodes.map(i => nodes.get(i)).filter(Boolean)]);
    const grade = t => Object.entries(t).find(([k]) => k.startsWith("climbing:grade:"))?.[1];
    const point = ({lon, lat}, label) => ({type: "Feature", properties: {kind: "route", label: label || ""}, geometry: {type: "Point", coordinates: [lon, lat]}});
    const crag = t => t.climbing === "crag" || t.climbing === "area";
    const feats = [], feet = new Set();
    for (const [w, t, pts] of ways) {
        if (t.climbing !== "route" || pts.length < 2) continue;
        feet.add(w.nodes[0]);
        feats.push({type: "Feature", properties: {kind: "line"}, geometry: {type: "LineString", coordinates: pts.map(n => [n.lon, n.lat])}});
        const foot = nodes.get(w.nodes[0])?.tags || {};
        feats.push(point(pts[0], t.name || foot.name || grade(t) || grade(foot)));
    }
    for (const n of nodes.values()) {
        const t = n.tags || {};
        if ((t.climbing === "route_bottom" || t.climbing === "route") && !feet.has(n.id)) feats.push(point(n, t.name || grade(t)));
    }
    for (const [, t, pts] of ways) {
        if (crag(t) && pts.length) feats.push(point({lon: pts.reduce((a, n) => a + n.lon, 0) / pts.length, lat: pts.reduce((a, n) => a + n.lat, 0) / pts.length}, t.name));
    }
    for (const n of nodes.values()) if (crag(n.tags || {})) feats.push(point(n, n.tags.name));
    return {type: "FeatureCollection", features: feats};
}

function climber(ctx, x, y) {
    // A stick figure on the wall: arms up, legs apart. White casing first.
    const lines = [[[0, -3], [0, 2]], [[0, -2], [-4, -6]], [[0, -2], [4, -4]], [[0, 2], [-4, 6]], [[0, 2], [4, 4]]];
    for (const [color, width] of [["#fff", 4], [COLOR, 2]]) {
        ctx.strokeStyle = ctx.fillStyle = color;
        ctx.lineWidth = width;
        ctx.lineCap = "round";
        ctx.beginPath();
        for (const [[x0, y0], [x1, y1]] of lines) { ctx.moveTo(x + x0, y + y0); ctx.lineTo(x + x1, y + y1); }
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(x, y - 5.5, width === 4 ? 3 : 2, 0, 2 * Math.PI);
        ctx.fill();
    }
}

// The image id of a route: the icon, then the text, drawn horizontal.
const imageId = ({label}) => `${PREFIX}r|${label}`;

// The image for "climb|<l or r>|<label>".
function drawImage(id) {
    const [, side, label] = id.split("|");
    const r = SCALE;
    const font = `600 12px ${getComputedStyle(document.body).fontFamily}`;
    const ctx = new OffscreenCanvas(1, 1).getContext("2d");
    ctx.font = font;
    const tw = label ? Math.ceil(ctx.measureText(label).width) + 6 : 0;
    const w = ICON + tw, h = ICON;
    const c = new OffscreenCanvas(Math.ceil(w * r), h * r).getContext("2d");
    c.scale(r, r);
    climber(c, side === "r" ? ICON / 2 : tw + ICON / 2, h / 2);
    if (label) {
        c.font = font;
        c.textBaseline = "middle";
        c.lineJoin = "round";
        c.lineWidth = 3;
        c.strokeStyle = "#fff";
        c.fillStyle = COLOR;
        const x = side === "r" ? ICON + 2 : 2;
        c.strokeText(label, x, h / 2);
        c.fillText(label, x, h / 2);
    }
    return c.getImageData(0, 0, c.canvas.width, c.canvas.height);
}

// server: the engine server URL, or null for Overpass. load: or () => Promise of all the OSM elements (e.g. a static
// file, made with the engine server), read once; the overlay still shows only the view's features (one image per label).
export function climbingOverlay(server = null, load = null) {
    return {
        icon: "landscape",
        description: {it: `Vie di arrampicata, nome orizzontale (zoom ${MINZOOM}+) [OSM]`,
            en: `Climbing routes, horizontal names (zoom ${MINZOOM}+) [OSM]`},
        factory: (id) => ({
            sources: {[id]: {type: "geojson", data: {type: "FeatureCollection", features: []},
                attribution: "&copy; OpenStreetMap contributors"}},
            layers: [
                {id: `${id}-line`, type: "line", source: id, filter: ["==", ["get", "kind"], "line"],
                    paint: {"line-color": COLOR, "line-width": 1.5, "line-dasharray": [2, 2]}},
                // Every foot keeps its climber; only the labels below give way where they collide.
                {id: `${id}-icon`, type: "symbol", source: id, filter: ["==", ["get", "kind"], "route"],
                    layout: {"icon-image": ICON_ONLY, "icon-allow-overlap": true, "icon-ignore-placement": true}},
                {id: `${id}-route`, type: "symbol", source: id, filter: ["==", ["get", "kind"], "route"],
                    layout: {
                        "icon-image": ["get", "img"],
                        "icon-anchor": "left",
                        "icon-offset": [-ICON / 2, 0],
                    }},
            ],
            // Called by map.js once the layers are on the map; returns the detach.
            attach(map) {
                let key = null, all = null;
                if (!map.hasImage(ICON_ONLY)) map.addImage(ICON_ONLY, drawImage(ICON_ONLY), {pixelRatio: SCALE});
                const refresh = async () => {
                    const bbox = viewBbox(map), next = bbox?.join();
                    if (!next || next === key) return;  // zoomed out: keep what's drawn
                    key = next;
                    try {
                        const data = load ? inView(await (all ??= load().then(toGeojson)), bbox) : toGeojson(await fetchElements(server, bbox));
                        if (key !== next) return;  // superseded or turned off
                        for (const {properties: p} of data.features) {
                            if (p.kind !== "route") continue;
                            p.img = imageId(p);
                            if (!map.hasImage(p.img)) map.addImage(p.img, drawImage(p.img), {pixelRatio: SCALE});
                        }
                        map.getSource(id)?.setData(data);
                    } catch (err) {
                        if (key === next) key = all = null;  // the next move tries again
                        console.warn("climbing routes:", err);
                    }
                };
                map.on("moveend", refresh);
                refresh();
                return () => {
                    key = null;
                    map.off("moveend", refresh);
                };
            },
        }),
    };
}
