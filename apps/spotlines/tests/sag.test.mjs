// node tests/sag.test.mjs -- sag % -> pre-tension -> sag % round trip, and the elongation table.
import assert from 'node:assert/strict';
import { _solveUnloaded, _solveLoaded, _solveH0ForSag, _stretchOf } from '../frontend/js/catenary.js';
import { LINE_PRESETS, strainFn, pushEl } from '../frontend/js/constants.js';

// strain(T): one point = linear; a table is a smooth monotone curve through the points, straight past the last.
const near = (a, b, tol = 1e-9) => assert.ok(Math.abs(a - b) < tol, `${a} vs ${b}`);
const lin = strainFn([[6, 4.5]]);  // one point: linear, 4.5 % at 6 kN
near(lin(6000), 0.045); near(lin(3000), 0.0225); near(lin(8000), 0.06); near(lin.ea, 6000 / 0.045, 1e-6);
const tab = strainFn([[1, 1.2], [5, 3.6], [10, 6]]);
[[1000, 0.012], [5000, 0.036], [10000, 0.06]].forEach(([T, e]) => near(tab(T), e));
near(tab(3000), 0.025333333333333336); near(tab(12000), 0.0696);  // python's tests pin the same numbers
let prev = 0;
for (let T = 0; T <= 15000; T += 250) { assert.ok(tab(T) >= prev); prev = tab(T); }  // monotone
assert.ok(strainFn([[5, 3], [5, 4], [8, 2]])(5000) === 0.03);  // a point that does not raise the strain is dropped
// The webbing groups (constants.js): every point raises the strain, and the Type control's order is stiffest first at 10 kN.
const at10 = Object.values(LINE_PRESETS).map(p => {
    p.el.forEach(([k, pct], i) => i && assert.ok(k > p.el[i - 1][0] && pct > p.el[i - 1][1]));
    return strainFn(p.el)(10000);
});
at10.forEach((e, i) => i && assert.ok(e > at10[i - 1], `group ${i} not stiffer-first`));
// The chart's drag (pushEl): the higher loads pushed up, the lower ones down, only as far as needed; within 0.1..top.
const tbl = [[1, 1], [2, 2], [5, 5], [10, 8]];
assert.deepEqual(pushEl(tbl, 1, 6, 25), [[1, 1], [2, 6], [5, 6.1], [10, 8]]);
assert.deepEqual(pushEl(tbl, 2, 0.5, 25), [[1, 0.3], [2, 0.4], [5, 0.5], [10, 8]]);
assert.deepEqual(pushEl(tbl, 2, 0, 25), [[1, 0.1], [2, 0.2], [5, 0.3], [10, 8]]);  // the floor leaves room below
assert.deepEqual(pushEl(tbl, 3, 30, 25), [[1, 1], [2, 2], [5, 5], [10, 25]]);
assert.deepEqual(pushEl(tbl, 0, 24.95, 25), [[1, 24.7], [2, 24.8], [5, 24.9], [10, 25]]);

const W = 70 * 9.81;
for (const [d, h, w, EA, pct] of [[20, 0, 0.7, 150e3, 2], [100, 0, 1.4, 150e3, 5], [200, 12, 0.14, 1.5e6, 4], [800, 0, 0.14, 1.5e6, 6]]) {
    const H0 = _solveH0ForSag(d, h, w, EA, W, pct / 100);
    assert.ok(H0, `no H0: ${d} m, ${pct}%`);
    const un = _solveUnloaded(d, h, H0, w, EA), ld = _solveLoaded(d, h, un.L0, w, EA, d / 2, W, H0);
    assert.ok(Math.abs((ld.walkerPt.y + h / 2) / d - pct / 100) < 1e-4 * pct, `${d} m: sag off`);
}
assert.equal(_solveH0ForSag(20, 0, 0.7, 150e3, W, 1e-9), null);  // an impossible sag
// A nonlinear webbing: the same round trip; a linear table is the number EA; the stretch is the strain's integral.
{
    const w = 0.9, un = _solveUnloaded(100, 5, 4000, w, tab), ld = _solveLoaded(100, 5, un.L0, w, tab, 50, W, 4000);
    near(un.L0, 97.13734281991117, 1e-6); near(ld.walkerPt.y, 1.4704891314841488, 1e-6);  // python's numbers
    near(_stretchOf(4000, un.V0, un.L0, w, tab), 2.9895619811790413, 1e-6);
    const H0 = _solveH0ForSag(100, 5, w, tab, W, 0.04), un2 = _solveUnloaded(100, 5, H0, w, tab);
    near((_solveLoaded(100, 5, un2.L0, w, tab, 50, W, H0).walkerPt.y + 2.5) / 100, 0.04, 1e-4);
    const one = strainFn([[5, 3.33]]), EA = 5000 / 0.0333;
    near(_solveUnloaded(100, 5, 4000, w, one).L0, _solveUnloaded(100, 5, 4000, w, EA).L0, 1e-6);
}
console.log('sag ok');
