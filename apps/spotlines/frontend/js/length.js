// The line length range [min, max] in metres: the search filter, set by the header
// logo (len-logo.js) and the Park line / Highline tabs. A piecewise scale (percent of
// the control <-> metres), finer at short lengths, with a step per piece.
const SCALE = [  // [percent, metres, step of the piece that starts here]
    [0, 0, 1], [35, 50, 5], [62, 200, 10], [80, 500, 25], [100, 4000, 0],
];
export const MIN = 10, MAX = SCALE.at(-1)[1];  // the scale starts at 0 m, the values at MIN

function piece(i, x) {  // index of the piece that holds x (column i: 0 percent, 1 metres)
    const k = SCALE.findIndex(s => s[i] > x);
    return k < 0 ? SCALE.length - 2 : Math.max(0, k - 1);
}

/** Round metres to the step of their piece. */
let top = MAX;  // the current tab's upper limit (setMax): Park line 400 m
export const maxNow = () => top;

export function snap(m) {
    m = Math.min(top, Math.max(MIN, m));
    const [, m0, step] = SCALE[piece(1, m)];
    return step ? m0 + Math.round((m - m0) / step) * step : Math.round(m);
}

export function toMetres(p) {
    const k = piece(0, p), [p0, m0] = SCALE[k], [p1, m1] = SCALE[k + 1];
    return snap(m0 + (m1 - m0) * (Math.min(100, Math.max(0, p)) - p0) / (p1 - p0));
}

export function toPercent(m) {
    const k = piece(1, m), [p0, m0] = SCALE[k], [p1, m1] = SCALE[k + 1];
    return p0 + (p1 - p0) * (Math.min(MAX, Math.max(0, m)) - m0) / (m1 - m0);
}

/** Next value one step up (dir 1) or down (dir -1). */
export function stepFrom(m, dir) {
    const step = SCALE[piece(1, dir > 0 ? m : m - 1e-9)][2] || 1;
    return snap(m + dir * step);
}

let value = [30, 300];  // the Highline tab's defaults (controls.js TAB_DEFAULTS)
const handlers = {update: [], set: []};

export const lengthRange = {
    get: () => [...value],
    positions: () => value.map(toPercent),
    /** Set [min, max]; null keeps that end. Fires 'update' then 'set'. */
    set(v) {
        const next = v.map((m, i) => m == null ? value[i] : snap(+m));
        if (next[0] > next[1]) next[v[0] == null ? 1 : 0] = next[v[0] == null ? 0 : 1];
        value = next;
        handlers.update.forEach(h => h(value));
        handlers.set.forEach(h => h(value));
    },
    on: (event, h) => handlers[event].push(h),
    /** Upper limit for the values (the scale stays 0..MAX); clamps the current range. */
    setMax(m) {
        top = Math.min(MAX, m);
        if (value[1] > top) this.set([Math.min(value[0], top), top]);
    },
};
