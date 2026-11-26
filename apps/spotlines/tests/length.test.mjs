// node tests/length.test.mjs -- the line length scale (frontend/js/length.js)
import assert from 'node:assert/strict';
import { snap, toMetres, toPercent, stepFrom, lengthRange } from '../frontend/js/length.js';

for (const [p, m] of [[0, 10], [3, 10], [7, 10], [35, 50], [62, 200], [80, 500], [100, 4000], [48.5, 125], [-5, 10], [120, 4000]])
    assert.equal(toMetres(p), m, `toMetres(${p})`);
for (const m of [10, 15, 40, 50, 125, 200, 500, 4000]) assert.equal(toMetres(toPercent(m)), m, `round trip ${m}`);
assert.equal(toPercent(0), 0); assert.equal(toPercent(50), 35);  // the scale starts at 0 m
assert.equal(snap(52), 50); assert.equal(snap(53), 55); assert.equal(snap(0), 10); assert.equal(snap(9999), 4000);
assert.equal(stepFrom(10, 1), 11); assert.equal(stepFrom(11, -1), 10); assert.equal(stepFrom(50, 1), 55); assert.equal(stepFrom(50, -1), 49);
assert.equal(stepFrom(200, 1), 210); assert.equal(stepFrom(4000, 1), 4000); assert.equal(stepFrom(10, -1), 10);

lengthRange.set([15, 40]);  // a known start (the page default follows the opening tab)
let fired = [];
lengthRange.on('update', () => fired.push('update'));
lengthRange.on('set', () => fired.push('set'));
lengthRange.set([null, 52]);
assert.deepEqual(lengthRange.get(), [15, 50]); assert.deepEqual(fired, ['update', 'set']);
lengthRange.set([80, null]);  // min past max: min stops at max
assert.deepEqual(lengthRange.get(), [50, 50]);
lengthRange.set([null, 5]);   // max below min: max stops at min
assert.deepEqual(lengthRange.get(), [50, 50]);
lengthRange.set([100, 1000]);
lengthRange.setMax(400);      // Park line limit: the range clamps, values stop there
assert.deepEqual(lengthRange.get(), [100, 400]);
assert.equal(toMetres(100), 400); assert.equal(stepFrom(400, 1), 400);
lengthRange.set([null, 3000]); assert.deepEqual(lengthRange.get(), [100, 400]);
lengthRange.setMax(4000); lengthRange.set([null, 3000]); assert.deepEqual(lengthRange.get(), [100, 3000]);
console.log('length.js ok');
