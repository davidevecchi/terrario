// node tests/len-shape.test.mjs -- the header logo draws the solver's loaded line with one
// vertical scale E per line, set so the walker at mid-span drops a constant sag
// (frontend/js/len-logo.js). Wherever the walker stands that is the real shape scaled by E:
// (1) its form is close to the same line + walker at a lower tension H / E (within 5 % of
// the sag, normalised), and (2) the walker's drawn drop / the mid-span sag is its real
// drop / the real mid-span drop.
import assert from 'node:assert/strict';
import { _solveUnloaded, _solveLoaded } from '../frontend/js/catenary.js';

const W = 80 * 9.81, SAG = 6.975;  // the walker; the title's drawn sag (units, LOGO.drop)
function solve(L, u, H0, w, EA) {
    const un = _solveUnloaded(L, 0, H0, w, EA);
    const ld = un && _solveLoaded(L, 0, un.L0, w, EA, u * L, W, H0);
    assert.ok(ld, `no solution: ${L} m, u ${u}, ${H0} N`);
    const pts = [...ld.pts, ld.walkerPt].map(p => [p.x / L, p.y]).sort((a, b) => a[0] - b[0]);
    return {pts, max: Math.max(...pts.map(p => p[1]))};
}
function dropAt({pts}, x) {  // linear between the samples
    const i = Math.max(1, pts.findIndex(p => p[0] >= x));
    const [[x0, y0], [x1, y1]] = [pts[i - 1], pts[i]];
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0 || 1);
}
for (const [w, EA, H0] of [[1.4, 150000, 3000], [0.7, 150000, 8000], [0.07, 1.5e6, 3000]])  // tubular + backup, tubular, dyneema
    for (const [L, span] of [[40, 30], [300, 85], [2000, 120]])                              // metres, drawn units
        for (const u of [0.15, 0.5, 0.9]) {
            const real = solve(L, u, H0, w, EA), mid = solve(L, 0.5, H0, w, EA);
            const E = (SAG / span) / (mid.max / L);   // the drawing's vertical scale (from the mid-span walker)
            const eff = solve(L, u, H0 / E, w, EA);
            let err = 0;
            for (let x = 0; x <= 1; x += 0.01) err = Math.max(err, Math.abs(dropAt(real, x) / real.max - dropAt(eff, x) / eff.max));
            assert.ok(err < 0.05, `${L} m, u ${u}, ${H0} N: form off by ${(err * 100).toFixed(1)} % of the sag`);
            // (2) the code's scale: k = SAG / (mid drop / L), drawn = (drop / L) k, so drawn / SAG = drop / mid drop
            const k = SAG / (dropAt(mid, 0.5) / L), walker = dropAt(real, u);
            assert.ok(Math.abs((walker / L) * k / SAG - walker / dropAt(mid, 0.5)) < 1e-9);
            if (u !== 0.5) assert.ok(walker < dropAt(mid, 0.5), `${L} m, u ${u}: off mid-span the walker drops less`);
        }
console.log('len-shape ok');
