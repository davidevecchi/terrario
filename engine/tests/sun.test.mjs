// node engine/tests/sun.test.mjs
import assert from "node:assert";
import {sunPosition} from "../js/dem.js";

const deg = (r) => r * 180 / Math.PI;
// Rome, summer solstice, solar noon (~11:12 UTC): sun due south at 90 - 41.9 + 23.44 deg.
let {az, alt} = sunPosition(Date.UTC(2026, 5, 21, 11, 12), 41.9, 12.5);
assert(Math.abs(deg(alt) - 71.5) < 0.5 && Math.abs(deg(az) - 180) < 3, `noon ${deg(alt)} ${deg(az)}`);
// Same day, 06:00 UTC: low in the east-northeast.
({az, alt} = sunPosition(Date.UTC(2026, 5, 21, 6), 41.9, 12.5));
assert(deg(alt) > 15 && deg(alt) < 30 && deg(az) > 70 && deg(az) < 100, `morning ${deg(alt)} ${deg(az)}`);
// Midnight: below the horizon.
assert(sunPosition(Date.UTC(2026, 5, 21, 23), 41.9, 12.5).alt < 0);
console.log("sun ok");
