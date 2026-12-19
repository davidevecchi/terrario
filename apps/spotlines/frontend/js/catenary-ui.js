import { detailState } from './state.js';
import { _catAt, _solveUnloaded, _solveLoaded, _solveH0ForSag, _stretchOf, _secant } from './catenary.js';
import { GRAVITY, strainFn } from './constants.js';
import { lengthRange } from './length.js';
import { setSag3d } from './lines-3d.js';
import { _svgDims } from './elev-profile.js';

const $ = (id) => document.getElementById(id);
const num = (id, fallback) => { const v = parseFloat($(id)?.value); return v > 0 ? v : fallback; };
const UNITS = {kN: [1000, 2], kgf: [GRAVITY, 0]};
// Walker's force × this = the peak anchor load when bouncing. Rule of thumb 1.5–2 for tight
// jump/trick lines (Bergfreunde slackline forces calculator); 2 is the conservative end.
const BOUNCE = 2;
const LEASH_M = 1.5;
const BACKUP_SLACK = 0.01;  // the backup past the main's length under the bounce (backend anchors.BACKUP_SLACK)  // the free-height test's leash (backend main.LEASH_M): 2 leash + S
const PARK_DROP_M = 0.3;  // Max drop's default on a Park line (Highline: the ISA formula)
const gpm = (npm) => Math.round(npm * 1000 / GRAVITY);  // N/m -> g/m
const fmtF = (N) => {
    const u = $('forceUnit')?.value in UNITS ? $('forceUnit').value : 'kN';
    return `${(N / UNITS[u][0]).toFixed(UNITS[u][1])} ${u}`;
};

// The elongation graph's points (controls.js setElRows) as [[kN, %], ...], in their order.
export const elPts = () => [...document.querySelectorAll('#lineEl .e-pt')].map(c => [+c.dataset.kn, +c.dataset.pct]);
// The webbing's elongation points, sorted by kN: the chart's points + a preset's hidden ones above 15 kN (data-tail).
function elTable() {
    const pts = [...elPts(), ...JSON.parse($('lineEl')?.dataset.tail || '[]')].filter(([kn, pct]) => kn > 0 && pct > 0).sort((a, b) => a[0] - b[0]);
    return pts.length ? pts : [[5, 3.33]];
}

// Read current line params from toolbar inputs. The pre-tension is solved from the sag
// for the open line's span (else the middle of the length range); the result is memoised.
// The stiffness is the webbing's strain(T) from its elongation table (constants.js strainFn).
// ponytail: the search's pre-tension is solved per line by the backend; this one is for the open line.
let memo = {key: '', H0: 0, EA: null, info: null};
// The Rig section's fields (the line, the backup, the walker, the sag), in SI.
function rigInputs() {
    const line = {w: num('lineW', 70) * GRAVITY / 1000, mbs: num('lineMbs', 0), el: elTable()};  // the fields: any Type fills them
    const W = num('walkerKg', 70) * GRAVITY;
    // The backup hangs on the main (rings/tape): its weight loads the main, its stiffness does not
    // (it is slack). Its g/m per metre of the main's natural length: × (1 + its extra length).
    // ponytail: per metre of the main, not × the backup's few % extra length (< 1 g/m off).
    const backupGpm = Math.max(0, parseFloat($('backupW')?.value) || 0);
    const wBackup = backupGpm * GRAVITY / 1000;
    return {line, W, backupGpm, wBackup, w: line.w + wBackup, sag: num('sagPct', 4) / 100};
}

// The webbing on its own weight (nobody on it) over span d, rise h (B above A), at the
// pre-tension that gives the Sag % with the walker at mid-span (as the search's rig()):
// HANG_N + 1 points [{x, y}], x along the span, y the drop below A (at x = d, y = -h).
// Memoised per 1 m of span and 0.5 m of rise; the caller spreads the rounding along the span.
// ponytail: ~2 ms per new (d, h); hundreds of new lines at once take a fraction of a second.
const HANG_N = 16;
let hang = {key: '', EA: null, curves: new Map()};
export function hangCurve(d, h) {
    const {line, W, w, sag} = rigInputs();
    const key = [w, W, sag, JSON.stringify(line.el)].join('|');
    if (key !== hang.key) hang = {key, EA: strainFn(line.el), curves: new Map()};
    const dr = Math.max(1, Math.round(d)), hr = Math.round(h * 2) / 2, ck = `${dr}|${hr}`;
    if (!hang.curves.has(ck)) {
        const {EA} = hang;
        const H0 = _solveH0ForSag(dr, hr, w, EA, W, sag) ?? 8000;
        // _catAt's y points down, so the end at y = -hr is hr above A (the length L0 is the same either way)
        const un = _solveUnloaded(dr, -hr, H0, w, EA);
        hang.curves.set(ck, un && Array.from({length: HANG_N + 1}, (_, i) => {
            const {x, y} = _catAt(H0, un.V0, i / HANG_N * un.L0, w, EA);
            return {x: x * d / dr, y};
        }));
    }
    return hang.curves.get(ck);
}

export function _getLineParams() {
    const {line, W, backupGpm, wBackup, w, sag} = rigInputs();
    const p = detailState.currentPair?.p;
    const d = p?.distance_m ?? (lengthRange.get().reduce((a, b) => a + b, 0) / 2 || 50);
    const h = p && p.elev_b != null && p.elev_a != null
        ? p.elev_b + (p.rig_b_m ?? 0) - (p.elev_a + (p.rig_a_m ?? 0)) : 0;
    const key = [d, h, w, line.w, W, sag, JSON.stringify(line.el)].join('|');
    if (key !== memo.key) {
        const EA = strainFn(line.el);
        const H0 = _solveH0ForSag(d, h, w, EA, W, sag);
        const solved = H0 != null, T0 = solved ? H0 : 8000;
        const un = _solveUnloaded(d, h, T0, w, EA);
        const ld = un && _solveLoaded(d, h, un.L0, w, EA, d / 2, W, T0);
        // Peak anchor load: the walker's force × BOUNCE, the worst of a few positions (as the backend's rig())
        const peakN = ld && Math.max(...[0.1, 0.3, 0.5, 0.7, 0.9].map(t => {
            const b = _solveLoaded(d, h, un.L0, w, EA, t * d, W * BOUNCE, T0);
            return b ? Math.max(b.TA, b.TB) : 0;
        }));
        // The backup (as the backend's anchors.backup_sag): as long as the main stretched under the walker's
        // bounce (× BOUNCE at mid-span: it takes no load while walking) + BACKUP_SLACK of the main's natural length.
        // The ISA's S is the walker's sag on it after the main fails: one line of that natural length, the
        // main + backup weight spread over it, the main's stiffness.
        let sagB = null, bkPct = null;
        const lb = ld && backupGpm > 0 && _solveLoaded(d, h, un.L0, w, EA, d / 2, W * BOUNCE, T0);
        if (lb) {
            const p = [...lb.pts.filter(q => q.x < lb.walkerPt.x), lb.walkerPt, ...lb.pts.filter(q => q.x > lb.walkerPt.x)];
            const L0b = p.slice(1).reduce((s, q, k) => s + Math.hypot(q.x - p[k].x, q.y - p[k].y), 0) + BACKUP_SLACK * un.L0;
            bkPct = (L0b / un.L0 - 1) * 100;
            const vee = 0.5 * Math.sqrt(Math.max(L0b * L0b - d * d - h * h, 0));  // the V of its length: the fallback
            const b = _solveLoaded(d, h, L0b, w * un.L0 / L0b, EA, d / 2, W, (W + w * L0b / 2) * d / (4 * Math.max(vee, sag * d)));
            sagB = Math.max(b ? b.walkerPt.y + h / 2 : vee, ld.walkerPt.y + h / 2);
        }
        memo = {key, H0: T0, EA, info: ld && {
            d, H0: T0, solved, L0: un.L0, stretch: _stretchOf(T0, un.V0, un.L0, w, EA), sagM: ld.walkerPt.y + h / 2, sagB, bkPct,
            anchorN: Math.max(ld.TA, ld.TB), peakN, wMain: line.w, wBackup, backupGpm, el: line.el},
        };
    }
    paintInfo(memo.info, line.mbs);
    return {EA: memo.EA, el: line.el, w, H0: memo.H0, W, mbs: line.mbs};
}

// The Rig section's read-outs: the solved pre-tension (Sag % mode), tensions, tensioner pull, cut length.
function paintInfo(i, mbs) {
    const box = $('rigInfo');
    if (!box) return;
    // Max drop's placeholder (its default): Park line 0.3 m; Highline 2 leash + 1.2 sag (on the backup) for this line
    const drop = $('maxDropM');
    if (drop) drop.placeholder = $('panel-filters').dataset.tab === 'park' ? String(PARK_DROP_M) : i ? `2L+1.2S=${(2 * LEASH_M + 1.2 * (i.sagB ?? i.sagM)).toFixed(0)}` : '2L+1.2S';
    const ma = num('tensionMA', 3);
    const text = !i ? 'No solution for these values' : [
        `${Math.round(i.d)} m line${!i.solved ? ' (this sag is out of reach)' : ''}`,
        `Pre-tension ${fmtF(i.H0)} · sag ${(i.sagM / i.d * 100).toFixed(1)}% (${i.sagM.toFixed(1)} m)${i.sagB != null ? ` · on the backup ${i.sagB.toFixed(1)} m` : ''}`,
        `Anchor ${fmtF(i.anchorN)} static · ${fmtF(i.peakN)} peak (bounce ×${BOUNCE})${mbs ? ` · ${(i.peakN / 10 / mbs).toFixed(0)}% of MBS` : ''}`,
        `Weight ${gpm(i.wMain)} g/m${i.backupGpm ? ` + ${i.backupGpm} backup` : ''} · ${((i.wMain + i.wBackup) * i.L0 / GRAVITY).toFixed(1)} kg on the ${i.L0.toFixed(1)} m cut`,
        ...(i.bkPct != null ? [`Backup ${i.bkPct.toFixed(1)}% longer (${(i.L0 * (1 + i.bkPct / 100)).toFixed(1)} m: the main under the bounce + ${BACKUP_SLACK * 100}%)`] : []),
        `Pull ${fmtF(i.H0 / ma)} at ${ma}:1`,
        `Cut ${i.L0.toFixed(1)} m · stretch ${i.stretch.toFixed(2)} m`,
    ].join('\n');
    if (box.textContent !== text) box.textContent = text;
}

// Line + rigging limits for /spots and /spot/pair (SI, as the backend's LineParams).
export function lineQuery() {
    const {EA, el, w, H0, W} = _getLineParams();
    const num = (id, fallback) => {
        const v = parseFloat(document.getElementById(id)?.value);
        return Number.isFinite(v) ? v : fallback;
    };
    return {
        ea_n: _secant(EA), el: el.map(p => p.join(':')).join(';'), w_npm: w, pretension_n: H0, walker_n: W, dyn_factor: BOUNCE,
        // each end rigs at max(1.5 m, CHM / 4) (server). Park line: the Max drop is the walker's least gap over the DSM; Highline's test is /isa
        min_clearance_m: $('panel-filters').dataset.tab === 'park' ? num('maxDropM', PARK_DROP_M) : PARK_DROP_M,
        ...isaQuery(),
    };
}

// The ISA test's rig (/anchors/view, /isa): the main's sag as given, per line (not from the one pre-tension);
// with a backup (Weight > 0) its loaded sag is S, from the webbing, the weights, the walker and Longer by %.
export function isaQuery() {
    const {line, W, backupGpm, w} = rigInputs();
    return {sag_pct: num('sagPct', 4), ...(backupGpm > 0 && {backup: true, dyn_factor: BOUNCE,
        el: line.el.map(p => p.join(':')).join(';'), w_npm: w, walker_n: W})};
}

// Clear catenary overlay elements in the open SVG.
export function _clearCatenary(svg) {
    svg = svg || document.querySelector('#detail-content svg[data-elev]');
    if (!svg) return;
    svg.querySelector('#cat-locus')?.setAttribute('points', '');
    svg.querySelector('#cat-line')?.setAttribute('points', '');
    const cw = svg.querySelector('#cat-walker');
    if (cw) {
        cw.setAttribute('cx', '-100');
        cw.setAttribute('cy', '-100');
    }
    const ct = svg.querySelector('#cat-tension');
    if (ct) ct.textContent = '';
}

// Draw the walker-position locus: sample 25 walker positions across the span,
// plot where the walker's foot would be for each position.
export function _drawLocus(svg, d, h, elevA, toSvg, W) {
    const locus = svg.querySelector('#cat-locus');
    if (!locus || !detailState.catState) return;
    const {L0, w, EA, H0} = detailState.catState;
    const pts = [];
    for (let i = 1; i <= 24; i++) {      // 24 interior positions (skip endpoints)
        const xw = (i / 25) * d;
        const r = _solveLoaded(d, h, L0, w, EA, xw, W, H0);
        if (r) pts.push(toSvg(r.walkerPt.x, r.walkerPt.y));
    }
    locus.setAttribute('points', pts.map(p => p.join(',')).join(' '));
}

// Recompute and draw the loaded catenary with walker at horizontal fraction t.
export function _updateCatenaryAt(t) {
    if (!detailState.currentPair) return;
    const svg = document.querySelector('#detail-content svg[data-elev]');
    if (!svg) return;

    const p = detailState.currentPair.p;
    const d = p.distance_m;
    // Line ends: ground + the rig height the backend chose (0 when unknown).
    const elevA = (p.elev_a ?? 0) + (p.rig_a_m ?? 0);
    const h = (p.elev_b != null && p.elev_a != null) ? p.elev_b + (p.rig_b_m ?? 0) - elevA : 0;
    const xw = Math.max(0.02, Math.min(0.98, t)) * d;

    const {padLeft, innerW, padTop, innerH, minElev, maxElev} = _svgDims(svg);
    const elevRange = maxElev - minElev;
    if (elevRange <= 0) return;

    const {EA, w, H0, W} = _getLineParams();

    // Physical → SVG pixel coordinates (shared by locus and catenary)
    const toSvg = (xm, ym) => [
        (padLeft + (xm / d) * innerW).toFixed(2),
        (padTop + innerH - ((elevA - ym - minElev) / elevRange) * innerH).toFixed(2),
    ];

    // Recompute unloaded natural length when params or pair change; also redraw locus
    const paramsChanged = !detailState.catState || detailState.catState.d !== d || detailState.catState.h !== h ||
        detailState.catState.H0 !== H0 || detailState.catState.w !== w || detailState.catState.EA !== EA;
    if (paramsChanged) {
        const r = _solveUnloaded(d, h, H0, w, EA);
        if (!r) {
            _clearCatenary(svg);
            setSag3d(null);
            return;
        }
        detailState.catState = {d, h, H0, w, EA, L0: r.L0};
        _drawLocus(svg, d, h, elevA, toSvg, W);
    }

    const result = _solveLoaded(d, h, detailState.catState.L0, w, EA, xw, W, H0);
    const catLine = svg.querySelector('#cat-line');
    const catWalker = svg.querySelector('#cat-walker');
    const catTension = svg.querySelector('#cat-tension');
    if (!result) {
        setSag3d(null);
        catLine?.setAttribute('points', '');
        catWalker && (catWalker.setAttribute('cx', '-100'), catWalker.setAttribute('cy', '-100'));
        return;
    }

    const {pts, walkerPt, TA, TB} = result;
    // bkLen: the backup's natural length (the Rig read-out's), null without a backup
    const bk = memo.info?.bkPct;
    setSag3d({coords: detailState.currentPair.coords, d, h, pts, walkerPt, rigA: p.rig_a_m, rigB: p.rig_b_m,
        bkLen: bk != null ? memo.info.L0 * (1 + bk / 100) : null});

    catLine.setAttribute('points', pts.map(({x, y}) => toSvg(x, y).join(',')).join(' '));
    const [wx, wy] = toSvg(walkerPt.x, walkerPt.y);
    catWalker.setAttribute('cx', wx);
    catWalker.setAttribute('cy', wy);
    catTension.textContent = `T_A ${(TA / 1000).toFixed(2)} kN  ·  T_B ${(TB / 1000).toFixed(2)} kN  (static)`;
}
