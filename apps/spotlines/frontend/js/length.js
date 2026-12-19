// The line length range [min, max] in metres: the search filter, set by the header
// logo (len-logo.js) and the Park line / Highline tabs. One scale per tab (percent of the
// control <-> metres): the knots at a constant distance, linear between them, with a step per piece.
// Highline 10 m .. 3.2 km (ISA: a highline is >= 10 m); Park line 5 m .. 400 m (a first line: 5-9 m).
// The knots are the slider's ticks: [metres, step of the piece that starts here].
const KNOTS = {
    high: [[10, 1], [50, 5], [100, 5], [200, 10], [400, 20], [800, 50], [1600, 100], [3200, 0]],
    park: [[5, 1], [10, 1], [20, 1], [50, 5], [100, 5], [200, 10], [400, 0]],
};
const SCALES = Object.fromEntries(Object.entries(KNOTS).map(([tab, ks]) => [tab,  // [percent, metres, step]
    ks.map(([m, step], i) => [100 * i / (ks.length - 1), m, step])]));
let SCALE = SCALES.high;

function piece(i, x) {  // index of the piece that holds x (column i: 0 percent, 1 metres)
    const k = SCALE.findIndex(s => s[i] > x);
    return k < 0 ? SCALE.length - 2 : Math.max(0, k - 1);
}

/** The current tab's scale ends (setScale). */
export const minNow = () => SCALE[0][1], maxNow = () => SCALE.at(-1)[1];
/** The current tab's knots in metres: the slider's ticks. */
export const knots = () => SCALE.map(s => s[1]);

/** Round metres to the step of their piece. */
export function snap(m) {
    m = Math.min(maxNow(), Math.max(minNow(), m));
    const [, m0, step] = SCALE[piece(1, m)];
    return step ? m0 + Math.round((m - m0) / step) * step : Math.round(m);
}

export function toMetres(p) {
    const k = piece(0, p), [p0, m0] = SCALE[k], [p1, m1] = SCALE[k + 1];
    return snap(m0 + (m1 - m0) * (Math.min(100, Math.max(0, p)) - p0) / (p1 - p0));
}

export function toPercent(m) {
    const k = piece(1, m), [p0, m0] = SCALE[k], [p1, m1] = SCALE[k + 1];
    return p0 + (p1 - p0) * (Math.min(maxNow(), Math.max(minNow(), m)) - m0) / (m1 - m0);
}

/** Next value one step up (dir 1) or down (dir -1). */
export function stepFrom(m, dir) {
    const step = SCALE[piece(1, dir > 0 ? m : m - 1e-9)][2] || 1;
    return snap(m + dir * step);
}

let value = [100, 400];  // the Highline tab's defaults (controls.js TAB_DEFAULTS)
const handlers = {update: [], set: []};

export const lengthRange = {
    get: () => [...value],
    positions: () => value.map(toPercent),
    /** Set [min, max]; null keeps that end. Fires 'update' then 'set'. */
    set(v) {
        this.preview(v);
        handlers.set.forEach(h => h(value));
    },
    /** As set(), but fires only 'update' (a drag in progress: no refetch until its set()). */
    preview(v) {
        const next = v.map((m, i) => m == null ? value[i] : snap(+m));
        if (next[0] > next[1]) next[v[0] == null ? 1 : 0] = next[v[0] == null ? 0 : 1];
        value = next;
        handlers.update.forEach(h => h(value));
    },
    on: (event, h) => handlers[event].push(h),
    /** The tab's scale ('high' | 'park'); clamps the current range into it. */
    setScale(tab) {
        SCALE = SCALES[tab];
        const v = value.map(snap);
        if (v.join() !== value.join()) this.set(v);
    },
};
