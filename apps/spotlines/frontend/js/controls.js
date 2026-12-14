import { detailState } from './state.js';
import { _updateCatenaryAt, _getLineParams, elPts } from './catenary-ui.js';
import { refreshRig } from './detail.js';
import { lengthRange, maxNow, toPercent, toMetres, stepFrom, knots } from './length.js';
import { LINE_PRESETS, CUSTOM_LINE, EL_TOP_KN, GRAVITY, strainFn, pushEl } from './constants.js';
import { setModeColor } from './map.js';

const divider = ' · ';
const panel = document.getElementById('panel-filters');

// Park line / Highline: highline-only controls carry data-only="high" (CSS hides them),
// the mode colour (--mode, CSS) follows the tab, and the search sends the Anchors
// section's Drop as min_height_m in Highline mode. Each tab keeps its own length,
// corridor, backup and pre-tension; the defaults below are for a tab's first visit.
// The page opens on the tab in index.html (Highline), with its defaults.
const TAB_FIELDS = ['clearanceM', 'backupW', 'sagPct'];
const TAB_DEFAULTS = {
    park: {length: [15, 40], clearanceM: 3, backupW: 0, sagPct: 2},
    high: {length: [100, 400], clearanceM: 2, backupW: 45, sagPct: 4},  // highlines: a softer rig
};
const MODE_COLOR = {park: '#759299', high: '#c65f8d'};  // --teal, --pink
const tabValues = {};
export const currentTab = () => panel.dataset.tab;
export function setTab(tab) {
    const prev = panel.dataset.tab;
    if (prev === tab) return;
    tabValues[prev] = {length: lengthRange.get()};
    for (const id of TAB_FIELDS) tabValues[prev][id] = document.getElementById(id).value;
    panel.dataset.tab = tab;
    lengthRange.setScale(tab);
    applyTabValues(tabValues[tab] ?? TAB_DEFAULTS[tab]);
    panel.querySelectorAll('.mode-tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab));
    setModeColor(MODE_COLOR[tab]);
    document.getElementById('anchorsOn').dispatchEvent(new Event('change'));  // the anchor layers follow the tab
    panel.dispatchEvent(new CustomEvent('tabchange', {detail: tab}));
}
function applyTabValues(d) {
    lengthRange.set(d.length);
    for (const id of TAB_FIELDS) {
        const el = document.getElementById(id);
        el.value = d[id];
        el.dispatchEvent(new Event('input'));
        el.dispatchEvent(new Event('change'));
    }
}
panel.querySelectorAll('.mode-tabs button').forEach(btn => btn.addEventListener('click', () => setTab(btn.dataset.tab)));
lengthRange.setScale(panel.dataset.tab);
applyTabValues(TAB_DEFAULTS[panel.dataset.tab]);  // the opening tab's defaults
setModeColor(MODE_COLOR[panel.dataset.tab]);

// The closed Rig section's summary: weight (+ backup), the % at 10 kN (the chart's read-out), sag.
export function updateLineHint() {
    const preset = document.getElementById('linePreset'), v = (id) => document.getElementById(id).value;
    const hint = document.getElementById('line-hint');
    if (!hint) return;
    preset.title = preset.selectedOptions[0].title;  // the hover hint of the closed dropdown
    hint.textContent = [`${+v('lineW') + Math.max(0, v('backupW'))} g/m`, elOut.textContent, `${v('sagPct')}% sag`].join(divider);
}

// Type: fills the fields (weight, MBS, the elongation points); Custom: the groups' mean (CUSTOM_LINE).
// The fields are the webbing (catenary-ui reads them): an edit of one makes the type Custom, values kept.
const linePreset = document.getElementById('linePreset');
function onLinePresetChange() {
    fillLine(linePreset.value);
    if (linePreset.value === 'custom') openEl(true);
    detailState.catState = null;
    _updateCatenaryAt(detailState.lastCatT);
    updateLineHint();
    refreshRig();
}
linePreset.addEventListener('change', onLinePresetChange);
['lineEl', 'lineW', 'lineMbs'].forEach(id => document.getElementById(id).addEventListener('input', () => {
    if (linePreset.value === 'custom') return;
    linePreset.value = 'custom';
    setElRows(elPts());  // drops the preset's hidden 20 kN point: Custom is the chart's points
    openEl(true);
    updateLineHint();
}));

function fillLine(key) {
    const p = LINE_PRESETS[key] ?? CUSTOM_LINE;
    setElRows(p.el, p.el.filter(([kn]) => kn > EL_TOP_KN));
    document.getElementById('lineW').value = Math.round(p.w * 1000 / GRAVITY);
    document.getElementById('lineMbs').value = p.mbs;
}

// The elongation graph (#lineEl, SVG): x the load (kN), y the % at it, the solver's curve (strainFn)
// through the points. The points are the state: each circle keeps its kN and % (data-kn, data-pct;
// catenary-ui elPts). Drag a point up or down (0.1 % steps; the others pushed to keep the curve rising,
// pushEl), arrows 0.1 % (Shift 1 %); the loads stay. The y scale is fixed: 0..20 %, a line every 5 %
// (the groups reach 17.5 % at 15 kN). Each point's % over it; the read-out (#elOut): the % at 10 kN. The chevron
// (#elToggle) folds the chart: folded at first, open when the Type becomes Custom.
const elSvg = document.getElementById('lineEl'), elOut = document.getElementById('elOut');
const EG = {w: 260, h: 96, l: 26, r: 8, t: 6, b: 14};  // the viewBox and the plot's margins
const EL_TICKS_KN = [0, 1, 2, 5, 10, 15];  // x ticks and grid: the points' loads, up to EL_TOP_KN
const Y_TOP = 20, Y_STEP = 5;  // %
const EL_OUT_KN = 10;  // the read-out's load
let drag = -1, dragBase = null, dragY0 = 0;  // the point dragged, the table and the pointer's % at its press
const yOf = (p) => EG.t + (1 - p / Y_TOP) * (EG.h - EG.t - EG.b);
// pts: the points (those above EL_TOP_KN are not shown); tail: a preset's points above it, hidden, kept
// for the solver in data-tail (catenary-ui elTable). No tail = none (Custom, an edit).
export function setElRows(pts, tail = []) {
    pts = pts.filter(([kn]) => kn <= EL_TOP_KN).sort((a, b) => a[0] - b[0]);
    elSvg.dataset.tail = JSON.stringify(tail);
    const focus = [...elSvg.querySelectorAll('.e-pt')].indexOf(document.activeElement);
    const xTop = EL_TOP_KN, x = (kn) => EG.l + kn / xTop * (EG.w - EG.l - EG.r);
    const f = strainFn([...pts, ...tail]), xs = Array.from({length: 61}, (_, i) => i / 60 * xTop);
    elSvg.innerHTML = [
        ...EL_TICKS_KN.map(k => `<line class="e-grid" x1="${x(k)}" x2="${x(k)}" y1="${EG.t}" y2="${yOf(0)}"/>`
            + `<text x="${x(k)}" y="${EG.h - 2}" text-anchor="middle">${k}${k === xTop ? ' kN' : ''}</text>`),
        ...Array.from({length: Y_TOP / Y_STEP + 1}, (_, i) => i * Y_STEP).map(p => `<line class="e-grid" x1="${EG.l}" x2="${EG.w - EG.r}" y1="${yOf(p)}" y2="${yOf(p)}"/>`
            + `<text x="${EG.l - 4}" y="${yOf(p) + 3}" text-anchor="end">${p}%</text>`),
        `<path class="e-curve" d="M${xs.map(k => `${x(k).toFixed(1)},${yOf(Math.min(f(k * 1000) * 100, Y_TOP)).toFixed(1)}`).join('L')}"/>`,
        ...pts.map(([kn, p]) => `<text class="e-val" x="${x(kn)}" y="${yOf(p) - 9}" text-anchor="middle">${(+p).toFixed(1)}</text>`
            + `<circle class="e-pt" cx="${x(kn)}" cy="${yOf(p)}" r="5" data-kn="${kn}" data-pct="${p}"`
            + ` tabindex="0" role="slider" aria-label="Elongation at ${kn} kN" aria-valuenow="${p}" aria-valuetext="${(+p).toFixed(1)}%"/>`),
    ].join('');
    elOut.textContent = `${(f(EL_OUT_KN * 1000) * 100).toFixed(1)}% at ${EL_OUT_KN} kN`;
    if (focus >= 0) elSvg.querySelectorAll('.e-pt')[focus]?.focus();
}
// Point i to pct, the others pushed to keep the curve rising (pushEl), from base: a drag starts from
// the table at its press, so dragging back gives the pushed points back.
function moveEl(i, pct, base = elPts()) {
    const cur = elPts(), pts = pushEl(base, i, pct, Y_TOP);
    if (pts.every((p, j) => p[1] === cur[j][1])) return;
    setElRows(pts);
    elSvg.dispatchEvent(new Event('input', {bubbles: true}));
}
const ptIndex = (c) => [...elSvg.querySelectorAll('.e-pt')].indexOf(c);
elSvg.addEventListener('pointerdown', (e) => {
    const c = e.target.closest('.e-pt');
    if (!c) return;
    e.preventDefault();
    drag = ptIndex(c);
    dragBase = elPts();
    dragY0 = pctAtPointer(e);
    elSvg.setPointerCapture(e.pointerId);
});
// The pointer's height as a % on the y scale.
function pctAtPointer(e) {
    const y = new DOMPoint(e.clientX, e.clientY).matrixTransform(elSvg.getScreenCTM().inverse()).y;
    return (1 - (y - EG.t) / (EG.h - EG.t - EG.b)) * Y_TOP;
}
// The point moves half the pointer's move: finer control.
elSvg.addEventListener('pointermove', (e) => {
    if (drag < 0) return;
    moveEl(drag, dragBase[drag][1] + (pctAtPointer(e) - dragY0) / 2, dragBase);
});
['pointerup', 'pointercancel'].forEach(t => elSvg.addEventListener(t, () => { drag = -1; }));
const elToggle = document.getElementById('elToggle');
function openEl(open) {
    elSvg.toggleAttribute('hidden', !open);  // an <svg> has no .hidden property (HTML elements only)
    elToggle.setAttribute('aria-expanded', open);
}
elToggle.addEventListener('click', () => openEl(elSvg.hasAttribute('hidden')));
elSvg.addEventListener('keydown', (e) => {
    const c = e.target.closest('.e-pt'), d = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1}[e.key];
    if (!c || !d) return;
    e.preventDefault();
    moveEl(ptIndex(c), +c.dataset.pct + d * (e.shiftKey ? 1 : 0.1));
});

fillLine(linePreset.value);  // Static (autocomplete="off": a reload does not restore the choice; a share link can)

// Re-draw on any line/load param change (#lineEl: the rows' input events bubble to it)
['sagPct', 'walkerKg', 'lineEl', 'lineW', 'lineMbs', 'backupW'].forEach(id => {
    document.getElementById(id)?.addEventListener('input', () => {
        detailState.catState = null;
        _updateCatenaryAt(detailState.lastCatT);
        if (['sagPct', 'backupW', 'lineEl', 'lineW'].includes(id)) updateLineHint();
        refreshRig();
    });
});
// Read-out only (no new curve): the unit and the tensioner.
['tensionMA', 'forceUnit'].forEach(id => document.getElementById(id).addEventListener('input', _getLineParams));
_getLineParams();
// Rig limits: no live curve change, but the open line's rig/badge follow them.
// Max drop: the open line's ISA verdict, and its placeholder (2 leash + 1.2 sag).
['maxDropM'].forEach(id => document.getElementById(id)?.addEventListener('input', () => { _getLineParams(); refreshRig(); }));

// The Line section's length slider <-> the range (length.js; the Simulator sets it too).
// Two native range inputs on one track (0..R = 0 m .. the tab's limit on the piecewise
// scale, so short lengths get more room). A drag previews the range (lengthRange.preview:
// every 'update' listener follows it) and its release sets it once (its 'set' refetches). Arrow keys move one scale step
// (Shift: ten), as the Simulator's values.
const R = 1000;
const dual = document.querySelector('.dual'), lenIn = [document.getElementById('lenMin'), document.getElementById('lenMax')];
const lenPos = (m) => toPercent(m) / 100 * R;  // the tab's own scale (length.js): 0..100 %
const lenAt = (v) => toMetres(v / R * 100);
function paintLength(v) {
    dual.style.setProperty('--a', `${lenPos(v[0]) / R * 100}%`);
    dual.style.setProperty('--b', `${lenPos(v[1]) / R * 100}%`);
    dual.classList.toggle('min-top', lenPos(v[0]) > R / 2);  // stacked handles: the one that can still move takes the press
    document.getElementById('lenOut').textContent = `${v[0]} – ${v[1]} m`;
    lenIn.forEach((el, i) => el.setAttribute('aria-valuetext', `${v[i]} m`));
}
const showLength = (v) => {
    lenIn.forEach((el, i) => { el.value = lenPos(v[i]); });
    document.getElementById('lenTicks').innerHTML = knots()
        .map(m => `<span style="left:${lenPos(m) / R * 100}%">${m}</span>`).join('');
    paintLength(v);
};
let draft = null;
lenIn.forEach((el, i) => {
    el.addEventListener('input', () => {
        draft ??= lengthRange.get();
        const m = lenAt(+el.value);
        draft[i] = i ? Math.max(m, draft[0]) : Math.min(m, draft[1]);
        lengthRange.preview(draft);  // the title, the Simulator and the hints follow the drag
    });
    el.addEventListener('change', () => {
        if (!draft) return;
        const v = draft;
        draft = null;
        lengthRange.set(v);
    });
    el.addEventListener('keydown', (e) => {
        const dir = {ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1}[e.key];
        if (!dir) return;
        e.preventDefault();
        let m = lengthRange.get()[i];
        for (let n = e.shiftKey ? 10 : 1; n--;) m = stepFrom(m, dir);
        const v = [null, null];
        v[i] = m;
        lengthRange.set(v);
    });
});
lengthRange.on('update', showLength);
showLength(lengthRange.get());

// Max slope (0..15°): a mini dial beside its value. The arm turns down from the horizontal over a
// quarter: the dial's `scale` fills the 90° (so 15° is a full quarter), or (real) the true angle.
// Drag or click the dial; arrows one step (Shift x10), Home / End. The hidden number input keeps
// the value: 'input' while dragging, 'change' on release. lo..hi: the values allowed (the Max
// slope: a flat-only search finds nothing).
function gonio({svg, input, out, scale, lo, hi, tick, mj = 1, dec = 0, below = false, real = false}) {  // below: colour the part past the arm (the steeper side)
    const svgEl = document.getElementById(svg), inp = document.getElementById(input), outEl = document.getElementById(out);
    // real: the arm at the true angle (the Max slope: a long thin wedge), else the scale fills the quarter
    const R = real ? 154 : 40, P = 8, k = real ? Math.PI / 180 : Math.PI / 2 / scale;  // radians per unit
    const vw = R + 2 + (real ? 7 : P), vh = 54;  // 54 px high both (the arcs 40 px tall); from 2 px left of the pivot (the arm's cap): flush with the label
    svgEl.setAttribute('viewBox', `${P - 2} 0 ${vw} ${vh}`);
    svgEl.setAttribute('width', vw);  // drawn 1:1: no blank space around it
    svgEl.setAttribute('height', vh);
    const at = (v, r) => [P + r * Math.cos(v * k), P + r * Math.sin(v * k)].map(n => +n.toFixed(2));
    svgEl.innerHTML = '<path class="g-wedge"/>' + `<path class="g-rim" d="M${P + R},${P}A${R},${R} 0 0 1 ${real ? at(scale, R) : `${P},${P + R}`}"/>`
        + `<path class="g-base" d="M${P + R},${P}H${P}${real ? `L${at(scale, R)}` : `V${P + R}`}"/>`
        + Array.from({length: Math.floor(scale / tick) + 1}, (_, i) => `<line class="g-tick" x1="${at(i * tick, R)[0]}" y1="${at(i * tick, R)[1]}" x2="${at(i * tick, R - (i % mj ? 3 : 6))[0]}" y2="${at(i * tick, R - (i % mj ? 3 : 6))[1]}"/>`).join('')
        + '<path class="g-sel"/><line class="g-arm"/>' + `<circle class="g-hinge" cx="${P}" cy="${P}" r="3"/>` + '<circle class="g-halo" r="13"/><circle class="g-knob" r="6.75"/>';
    const q = (n) => svgEl.querySelector(n), clamp = (v) => Math.min(hi, Math.max(lo, v));
    function draw() {
        const v = clamp(+inp.value || 0), [ax, ay] = at(v, R);
        q('.g-wedge').setAttribute('d', below ? `M${P},${P}L${ax},${ay}A${R},${R} 0 0 1 ${P},${P + R}Z` : `M${P},${P}L${P + R},${P}A${R},${R} 0 0 1 ${ax},${ay}Z`);
        q('.g-sel').setAttribute('d', below ? `M${ax},${ay}A${R},${R} 0 0 1 ${at(scale, R)}` : `M${P + R},${P}A${R},${R} 0 0 1 ${ax},${ay}`);  // the rim's selected segment
        Object.entries({x1: P, y1: P, x2: ax, y2: ay}).forEach(([n, val]) => q('.g-arm').setAttribute(n, val));
        for (const n of ['.g-knob', '.g-halo']) {
            q(n).setAttribute('cx', ax);
            q(n).setAttribute('cy', ay);
        }
        svgEl.setAttribute('aria-valuemin', lo);
        svgEl.setAttribute('aria-valuemax', hi);
        svgEl.setAttribute('aria-valuenow', v);
        svgEl.setAttribute('aria-valuetext', outEl.textContent = `${v.toFixed(dec)}°`);
    }
    const step = +inp.step || 1;
    function set(v) {  // snapped to the step, within lo..hi; 'input' if it changed
        const txt = String(clamp(Math.round(v / step) * step));
        if (txt === inp.value) return;
        inp.value = txt;
        inp.dispatchEvent(new Event('input', {bubbles: true}));
    }
    const commit = () => inp.dispatchEvent(new Event('change', {bubbles: true}));
    const value = (e) => {
        const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svgEl.getScreenCTM().inverse());
        return Math.atan2(p.y - P, p.x - P) / k;
    };
    svgEl.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        const v0 = inp.value, move = (ev) => set(value(ev));
        svgEl.focus();
        svgEl.classList.remove('kb');
        svgEl.classList.add('drag');  // the halo only while dragging
        svgEl.setPointerCapture(e.pointerId);
        set(value(e));
        svgEl.addEventListener('pointermove', move);
        svgEl.addEventListener('lostpointercapture', () => {  // release or cancel
            svgEl.removeEventListener('pointermove', move);
            svgEl.classList.remove('drag');
            if (inp.value !== v0) commit();
        }, {once: true});
    });
    svgEl.addEventListener('keydown', (e) => {
        const dir = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1}[e.key], v0 = inp.value;
        if (dir) set(+inp.value + dir * step * (e.shiftKey ? 10 : 1));
        else if (e.key === 'Home' || e.key === 'End') set(e.key === 'Home' ? lo : hi);
        else return;
        e.preventDefault();
        svgEl.classList.add('kb');  // the halo while the keys are used
        if (inp.value !== v0) commit();
    });
    svgEl.addEventListener('blur', () => svgEl.classList.remove('kb'));
    // The bound first (capture: before every other listener of the input reads the value)
    ['input', 'change'].forEach(t => inp.addEventListener(t, () => { const v = clamp(Math.round(+inp.value / step) * step); if (+inp.value !== v) inp.value = v; }, {capture: true}));  // also a typed or shared value snaps to the step
    ['input', 'change'].forEach(t => inp.addEventListener(t, draw));
    draw();
}
gonio({svg: 'slopeGonio', input: 'maxSlope', out: 'slopeOut', scale: 15, lo: 1, hi: 15, tick: 5, real: true});

// The closed sections' one-line summaries: Line, Anchors (Highline), per tab.
export function updateFiltersHint() {
    const v = (id) => document.getElementById(id).value;
    const [minM, maxM] = lengthRange.get().map(Math.round);
    const water = v('water') === 'only' ? `${divider}water only` : v('water') === 'exclude' ? `${divider}no water` : '';
    document.getElementById('filters-hint').textContent = `${minM}–${maxM} m${divider}≤ ${v('maxSlope')}°` + (currentTab() === 'park' ? water : '');
        document.getElementById('nylonNote').hidden = minM >= 25;  // Highline only (data-only)
}

// Keep the hints up to date whenever values change
lengthRange.on('update', updateFiltersHint);
['maxSlope', 'water'].forEach(id => {
    document.getElementById(id).addEventListener('input', updateFiltersHint);
    document.getElementById(id).addEventListener('change', updateFiltersHint);
});
panel.addEventListener('tabchange', updateFiltersHint);

// ---- Input polish ----
// A <select data-seg> (2-3 choices) shows as a segmented control. The select stays
// (hidden) and keeps the value: every reader of .value and every 'change' listener
// (onLinePresetChange too) works as before.
function segmented(sel) {
    const seg = document.createElement('div');
    seg.className = 'seg';
    seg.setAttribute('role', 'radiogroup');
    const label = sel.parentElement.querySelector('.field-label');
    if (label) seg.setAttribute('aria-label', label.textContent);
    for (const o of sel.options) {
        const b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('role', 'radio');
        b.dataset.v = o.value;
        b.textContent = o.dataset.short ?? o.text;
        b.title = o.text;
        b.addEventListener('click', () => {
            if (sel.value === o.value) return;
            sel.value = o.value;
            sel.dispatchEvent(new Event('input', {bubbles: true}));
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        });
        seg.append(b);
    }
    const sync = () => seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-checked', b.dataset.v === sel.value));
    sel.addEventListener('change', sync);
    panel.addEventListener('tabchange', sync);
    sync();
    sel.hidden = true;
    sel.after(seg);
}
document.querySelectorAll('select[data-seg]').forEach(segmented);

// Drag a number field sideways to change it (6 px per step, within min/max); a
// click without a drag focuses it for typing, as before.
panel.addEventListener('pointerdown', (e) => {
    const inp = e.target.closest('input.mini-input');
    if (!inp || inp.disabled || e.button !== 0 || document.activeElement === inp) return;
    e.preventDefault();  // not focused yet: a drag must not select text
    const x0 = e.clientX, v0 = parseFloat(inp.value) || 0, step = parseFloat(inp.step) || 1;
    const dec = (String(inp.step).split('.')[1] || '').length;
    let moved = false;
    const move = (ev) => {
        if (!moved && Math.abs(ev.clientX - x0) < 3) return;
        moved = true;
        let v = v0 + Math.round((ev.clientX - x0) / 6) * step;
        if (inp.min !== '') v = Math.max(+inp.min, v);
        if (inp.max !== '') v = Math.min(+inp.max, v);
        const txt = String(+v.toFixed(dec));
        if (txt !== inp.value) {
            inp.value = txt;
            inp.dispatchEvent(new Event('input', {bubbles: true}));
        }
    };
    const up = () => {
        removeEventListener('pointermove', move);
        removeEventListener('pointerup', up);
        document.body.classList.remove('scrubbing');
        if (moved) inp.dispatchEvent(new Event('change', {bubbles: true}));
        else { inp.focus(); inp.select(); }
    };
    document.body.classList.add('scrubbing');
    addEventListener('pointermove', move);
    addEventListener('pointerup', up);
});
