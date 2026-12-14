// node engine/tests/pending.test.mjs
// A DEM tile the engine server marks X-Pending must come back to MapLibre with a short
// max-age (MapLibre then reloads it in place), a complete one with a day.
import assert from "node:assert";

const protocols = {};
globalThis.maplibregl = {addProtocol: (name, fn) => protocols[name] = fn};
let pending = true;
globalThis.fetch = async () => new Response(new Uint8Array([1, 2, 3]), {headers: pending ? {"X-Pending": "2"} : {}});

const {configureDem} = await import("../js/dem.js");
await configureDem({server: "http://engine"});
// z16 tile over Trento (inside the server's bounds): the raw path, the server's own bytes.
const z = 16, x = Math.floor((11.1 + 180) / 360 * 2 ** z);
const lat = 46.07 * Math.PI / 180, y = Math.floor((1 - Math.asinh(Math.tan(lat)) / Math.PI) / 2 * 2 ** z);
const tile = () => protocols.dem({url: `dem://${z}/${x}/${y}`}, new AbortController());

assert.equal((await tile()).cacheControl, "max-age=10");
pending = false;
const done = await tile();
assert.equal(done.cacheControl, "max-age=86400");
assert.deepEqual([...new Uint8Array(done.data)], [1, 2, 3]);
console.log("pending ok");
