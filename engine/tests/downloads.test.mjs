// node engine/tests/downloads.test.mjs
import assert from "node:assert";
import {downloadTracker, formatEta, formatPart} from "../js/downloads.js";

const osm = (done) => ({id: "osm/geofabrik", file: "a.pbf", done, total: 1000, speed: 7});
let track = downloadTracker();
let [k] = track([osm(100)], 0);
assert(k.speed === 7 && k.eta === 900 / 7);  // one sample: the server's mean
[k] = track([osm(500)], 4000);
assert(k.speed === 100 && k.eta === 5 && k.idle === 0);  // then the measured speed
[k] = track([osm(500)], 14000);
assert(k.idle === 10000 && k.eta === null);  // no bytes for 10 s: stalled, no time left
[k] = track([osm(20)], 15000);
assert(k.idle === 0 && k.speed === 7);  // a retry starts again from 0

// Files of one kind are one row; an unknown size: no total, no time left.
const sheet = (file, total) => ({id: "dem/pat05", file, done: 50, total, speed: 10});
track = downloadTracker();
let rows = track([sheet("1", 100), sheet("2", 200), osm(0)], 0);
assert(rows.length === 2 && rows[0].total === 300 && rows[0].done === 100 && rows[0].eta === 10);
[k] = track([sheet("1", 100), sheet("2", null)], 1000);
assert(k.total === 0 && k.eta === null);
assert.deepEqual([0.2, 59, 120, 7200].map(formatEta), ["1 s", "59 s", "2 min", "2.0 h"]);
assert.deepEqual([formatPart(243e6, 598e6), formatPart(3e5, 2e9), formatPart(500, 9000)], ["243 / 598 MB", "0.0 / 2.0 GB", "1 / 9 kB"]);
console.log("downloads ok");
