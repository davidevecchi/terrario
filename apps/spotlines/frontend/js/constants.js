export const GRAVITY = 9.81;          // m/s²
export const DIM_ALPHA = 0.3;        // the alpha of the lines a selection dims (2D and 3D)
export const WALKER_SAMPLES = 21;     // points sampled along the solved catenary curve (post-solve, not per NR iteration)

// Webbing catalog, in datasheet units: w in N/m, mbs in kN, el = [[kN, % elongation], ...].
// The solver integrates the stretch from the table (strainFn): the stiffness is nonlinear.
// One entry per group of the Spider Slacklines webbings (≤ 25 mm, docs/spider-webbings.md, fetched
// 2026-11-30), clustered on the solver's inputs (log g/m, log stretch at 2, 5, 10 kN):
// el = the members' median stretch at each load, w = their mean weight,
// mbs = the group's lowest MBS, rounded down to whole kN (the % of MBS errs on the safe side). One maker's test method:
// other makers' % differ. Ordered from the stiffest to the most stretchy at 10 kN.
export const LINE_PRESETS = {
    dyneema: {w: 0.314, mbs: 32, el: [[1, 0.55], [2, 1.0], [5, 2.15], [10, 3.35], [15, 3.85], [20, 4.0]]},       // Jumanji, Skydiamond; 32 g/m
    static: {w: 0.535, mbs: 27, el: [[1, 0.5], [2, 1.0], [5, 2.45], [10, 5.15], [15, 7.35], [20, 9.75]]},        // Edge, Fly, Cosmic, Green Mamba, Joker, Solid; 54 g/m
    heavy: {w: 0.726, mbs: 31, el: [[1, 2.3], [2, 3.15], [5, 5.35], [10, 7.6], [15, 10.3], [20, 12.75]]},        // Jumbo, Zao; 74 g/m
    soft: {w: 0.446, mbs: 23, el: [[1, 1.6], [2, 2.5], [5, 5.8], [10, 10.7], [15, 14.0], [20, 17.1]]},          // Lemon Haze, Reggae, Tender; 46 g/m
    bouncy: {w: 0.574, mbs: 24, el: [[1, 3.05], [2, 4.7], [5, 9.5], [10, 14.65], [15, 17.45], [20, 19.65]]},      // Abysses, Funky, Nylove, Panther; 58 g/m
};
// The elongation chart's last load: a preset's points above it are not shown, only the solver uses them.
export const EL_TOP_KN = 15;
// Custom's first values: the groups' mean at each load up to EL_TOP_KN (all groups share the loads;
// no 20 kN point: Custom is the chart's points only), mean weight and MBS.
const groups = Object.values(LINE_PRESETS), mean = (f) => groups.reduce((s, g) => s + f(g), 0) / groups.length;
export const CUSTOM_LINE = {w: mean(g => g.w), mbs: Math.round(mean(g => g.mbs)),
    el: groups[0].el.map(([kn], i) => [kn, +mean(g => g.el[i][1]).toFixed(2)]).filter(([kn]) => kn <= EL_TOP_KN)};

// The elongation chart's drag: point i to pct (0.1 % steps, within 0.1..top), the others pushed only as far
// as needed to keep the % rising by at least 0.1 per point (higher loads up, lower loads down). A new table.
export function pushEl(pts, i, pct, top) {
    const r1 = (v) => +v.toFixed(1), n = pts.length, out = pts.map(p => [...p]);
    out[i][1] = r1(Math.min(top - 0.1 * (n - 1 - i), Math.max(0.1 * (i + 1), pct)));
    for (let j = i + 1; j < n; j++) out[j][1] = Math.max(out[j][1], r1(out[j - 1][1] + 0.1));
    for (let j = i - 1; j >= 0; j--) out[j][1] = Math.min(out[j][1], r1(out[j + 1][1] - 0.1));
    return out;
}

// strain(T) of a webbing from its elongation table el = [[kN, %], ...]: T in N, strain as a fraction.
// A monotone cubic through (0, 0) and the points (slopes: the harmonic mean of the neighbouring
// secants, the end secants at the ends; python: catenary.strain_fn, the same), straight on past the
// last point. One point = a linear webbing. `.ea` = the secant stiffness at the last point (N), for
// first guesses and bounds. A point that does not raise the strain is dropped.
export function strainFn(el) {
    const x = [0], y = [0];
    for (const [k, p] of [...el].filter(([k, p]) => k > 0 && p > 0).sort((a, b) => a[0] - b[0]))
        if (k * 1000 > x.at(-1) && p / 100 > y.at(-1)) { x.push(k * 1000); y.push(p / 100); }
    if (x.length < 2) { x.push(5000); y.push(0.0333); }
    const n = x.length, h = [], dl = [];
    for (let i = 0; i < n - 1; i++) { h.push(x[i + 1] - x[i]); dl.push((y[i + 1] - y[i]) / h[i]); }
    const d = [dl[0]];
    for (let i = 1; i < n - 1; i++) d.push(2 * dl[i - 1] * dl[i] / (dl[i - 1] + dl[i]));
    d.push(dl[n - 2]);
    const f = (T) => {
        T = Math.max(T, 0);
        if (T > x[n - 1]) return y[n - 1] + d[n - 1] * (T - x[n - 1]);
        let i = 0;
        while (i < n - 2 && T >= x[i + 1]) i++;
        const t = (T - x[i]) / h[i], t2 = t * t, t3 = t2 * t;
        return (2 * t3 - 3 * t2 + 1) * y[i] + (t3 - 2 * t2 + t) * h[i] * d[i] + (3 * t2 - 2 * t3) * y[i + 1] + (t3 - t2) * h[i] * d[i + 1];
    };
    f.ea = x[n - 1] / y[n - 1];
    return f;
}
