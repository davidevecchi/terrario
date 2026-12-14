// node engine/tests/climbing.test.mjs
// OSM elements -> the overlay's features: route ways (line + foot), route nodes, crag nodes and ways.
import assert from "node:assert";

globalThis.devicePixelRatio = 1;
const {toGeojson, climbingOverlay} = await import("../js/climbing.js");
const els = [
    {type: "node", id: 3, lat: 46.0, lon: 11.005, tags: {climbing: "route_bottom", name: "A"}},
    {type: "node", id: 4, lat: 46.1, lon: 11.005, tags: {climbing: "route", "climbing:grade:french": "6a"}},
    {type: "node", id: 5, lat: 45.9, lon: 11.0, tags: {climbing: "route_bottom", name: "foot"}},
    {type: "node", id: 6, lat: 45.91, lon: 11.01},
    {type: "way", id: 11, nodes: [5, 6], tags: {climbing: "route", name: "B"}},
    {type: "node", id: 7, lat: 46.0, lon: 11.0, tags: {climbing: "crag", name: "C"}},
    {type: "way", id: 12, nodes: [3, 4, 3], tags: {climbing: "area", name: "D"}},
];
const fs = toGeojson(els).features;
assert.deepEqual(fs.filter(f => f.properties.kind === "route").map(f => f.properties.label), ["B", "A", "6a", "D", "C"]);
const line = fs.find(f => f.properties.kind === "line");
assert.deepEqual(line.geometry.coordinates, [[11.0, 45.9], [11.01, 45.91]]);
assert.deepEqual(fs.find(f => f.properties.label === "B").geometry.coordinates, [11.0, 45.9]);  // at the foot; node 5 not twice

// A static set: only the view's features, read once.
let loads = 0, data = null;
const desc = climbingOverlay(null, async () => (loads++, els)).factory("c");
const map = {getZoom: () => 14, hasImage: () => true, addImage() {}, on() {}, off() {}, getSource: () => ({setData: d => data = d}),
    getBounds: () => ({getSouth: () => 45.89, getWest: () => 10.99, getNorth: () => 45.92, getEast: () => 11.02})};
desc.attach(map);
await new Promise(r => setTimeout(r, 0));
assert.deepEqual(data.features.filter(f => f.properties.kind === "route").map(f => f.properties.label), ["B"]);
assert.equal(loads, 1);
console.log("ok");
