// node tests/length.test.mjs -- the line length scales (frontend/js/length.js)
import assert from 'node:assert/strict';
import { snap, toMetres, toPercent, stepFrom, lengthRange, minNow, maxNow } from '../frontend/js/length.js';

// Highline (the opening scale): 10 m .. 3.2 km, knots at a constant distance
assert.equal(minNow(), 10); assert.equal(maxNow(), 3200);
for (const [p, m] of [[0, 10], [100 / 7, 50], [300 / 7, 200], [400 / 7, 400], [100, 3200], [-5, 10], [120, 3200]])
    assert.equal(toMetres(p), m, `toMetres(${p})`);
for (const m of [10, 15, 40, 50, 125, 200, 500, 1500, 3200]) assert.equal(toMetres(toPercent(m)), m, `round trip ${m}`);
assert.equal(toPercent(10), 0); assert.equal(toPercent(1600), 600 / 7);
assert.equal(snap(52), 50); assert.equal(snap(53), 55); assert.equal(snap(0), 10); assert.equal(snap(9999), 3200); assert.equal(snap(1530), 1550);
assert.equal(stepFrom(10, 1), 11); assert.equal(stepFrom(11, -1), 10); assert.equal(stepFrom(50, 1), 55); assert.equal(stepFrom(50, -1), 49);
assert.equal(stepFrom(200, 1), 210); assert.equal(stepFrom(3200, 1), 3200); assert.equal(stepFrom(10, -1), 10);
// the knots at a constant distance: each doubling from 50 m takes the same room
const d = [[50, 100], [200, 400], [1600, 3200]].map(([a, b]) => toPercent(b) - toPercent(a));
assert.ok(Math.max(...d) - Math.min(...d) < 1e-9, `doublings ${d}`);

lengthRange.set([15, 40]);
let fired = [];
lengthRange.on('update', () => fired.push('update'));
lengthRange.on('set', () => fired.push('set'));
lengthRange.set([null, 52]);
assert.deepEqual(lengthRange.get(), [15, 50]); assert.deepEqual(fired, ['update', 'set']);
fired = []; lengthRange.preview([20, null]);
assert.deepEqual(lengthRange.get(), [20, 50]); assert.deepEqual(fired, ['update']);  // a drag: no refetch
lengthRange.set([80, null]);  // min past max: min stops at max
assert.deepEqual(lengthRange.get(), [50, 50]);
lengthRange.set([null, 5]);   // max below min: max stops at min
assert.deepEqual(lengthRange.get(), [50, 50]);

// Park line: 5 m .. 400 m; the range clamps into it
lengthRange.set([100, 1000]);
lengthRange.setScale('park');
assert.deepEqual(lengthRange.get(), [100, 400]);
assert.equal(minNow(), 5); assert.equal(toMetres(0), 5); assert.equal(toMetres(100), 400); assert.equal(stepFrom(400, 1), 400);
assert.equal(toPercent(50), 50);
lengthRange.set([6, 3000]); assert.deepEqual(lengthRange.get(), [6, 400]);
lengthRange.setScale('high'); assert.deepEqual(lengthRange.get(), [10, 400]);
lengthRange.set([null, 3000]); assert.deepEqual(lengthRange.get(), [10, 3000]);
console.log('length.js ok');
