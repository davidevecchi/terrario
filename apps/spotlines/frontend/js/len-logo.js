// The header logo is the line length control and a small line simulator. On load it
// opens from the logo layout (as in logo.svg). Title: "Spot" is the anchor at 0 m and
// "Lines" the anchor at the maximum, with the main line between them and the walker (the
// pin) on it at the minimum's place. Slider: the same seen from the side, the line dashed
// from the 0 anchor to the walker (a person standing on it: the minimum), the anchors at
// one height; posts on grass for a park line, and for a highline the ground rises to the
// anchors with a gorge below. The line's form is the loaded elastic catenary from
// catenary.js (the line's and the walker's weight, the Line section's values); its sag
// is constant. Drag the pin (minimum), "Lines"
// (maximum), or the anchors or values on the slider; arrow keys on the pin, "Lines" and
// the minimum value. The range itself lives in length.js.
import { lengthRange, toMetres, toPercent, stepFrom, MIN, MAX, maxNow } from './length.js';
import { currentTab } from './controls.js';
import { _solveUnloaded, _solveLoaded } from './catenary.js';
import { _getLineParams } from './catenary-ui.js';

const VW = 200, VH = 66.25;               // narrow viewBox: the title is ~1.3x the 22 px font
const LINES = 61.611;                    // "Lines" width (fraunces-logo.woff2 at 22 px)
const Y = 14.325;                        // line height on the letters
const A = 53.064;                        // anchor at 0 m: the "t" of "Spot" (fixed)
const L_STEM = 1.979;                    // the max anchor: this far into "Lines"
const X0 = A, X1 = VW - LINES + L_STEM - 1, T = X1 - X0;  // title scale: 0 % at the "t"
const xAt = p => X0 + p / 100 * T;
// Drawn sag: with the walker at mid-span the line drops a constant depth (the title: the
// logo's, ×SLACK_TITLE for a highline; the slider: SIM_SAG, ×SLACK_SIM for a highline). That sets one vertical scale per
// line, applied to the real loaded shape (line weight + walker weight) wherever the walker
// stands: so walking it to an anchor, its drop shrinks as in the physics (the real ratios;
// the form close to the same line at a lower tension: tests/len-shape.test.mjs).
const SIM_SAG = 2.5, SLACK_SIM = 2.8;     // slider sag (park) and the highline's factor
const SLACK_TITLE = 1.4;                 // the title's highline factor (stays above the text baseline)
const TX0 = VW * 0.1, TX1 = VW * 0.9, TT = TX1 - TX0;  // slider: 80 % of the width, centred
const tAt = p => TX0 + p / 100 * TT;
// Positions (0..100) span 0 m .. the tab's limit (Park line 400 m: it uses the full width)
const pTop = () => toPercent(maxNow());
const posOf = m => toPercent(m) / pTop() * 100;
const metresAt = p => toMetres(p / 100 * pTop());
const GY = 47, POST = 5;                 // slider ground (highline cliff base) and post height
const PARK_DY = 2;                       // the park ground this much lower (the anchors stay)
// Gorge depth from the Anchors section's Drop (D, m), on a log scale below the cliff tops:
// 15 m 11 units, 50 m 23, 5 m (the input's minimum) ~0; down to the bottom of the title.
const RIM = GY - POST + 0.8;             // the highline cliff tops
const gorgeDepth = D => clamp(11 + 12 * Math.log(Math.max(D, 1) / 15) / Math.log(50 / 15), 0.5, VH - 1 - RIM);
const LOGO = {xl: 73.285, drop: 6.975};  // start of the intro: logo.svg's layout; the title's sag
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
const f = v => v.toFixed(2);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

const svg = document.getElementById('len-logo');

// ── Line shape ──────────────────────────────────────────────────────────────
// Loaded elastic catenary of length m (its weight, the walker's at fraction u, pretension,
// stretch), as points
// [x / m, drop / m] (drop + down) plus the walker's index. Cached per length, u and line.
const shapes = new Map();
let lineKey = '';
function shape(m, u) {
    const key = `${m}|${u.toFixed(3)}|${lineKey}`;
    let s = shapes.get(key);
    if (s) return s;
    const {EA, w, H0, W} = _getLineParams();
    const un = _solveUnloaded(m, 0, H0, w, EA);
    const ld = un && _solveLoaded(m, 0, un.L0, w, EA, u * m, W, H0);
    if (ld) {
        const pts = ld.pts.map(p => [p.x / m, p.y / m]);
        const wp = [ld.walkerPt.x / m, ld.walkerPt.y / m];
        let k = pts.findIndex(p => p[0] > wp[0]);
        if (k < 0) k = pts.length;
        pts.splice(k, 0, wp);  // the kink under the walker
        s = {pts, k, max: Math.max(...pts.map(q => q[1]))};
    } else {  // no solution (odd inputs): a plain V of 2.5 %
        s = {pts: [[0, 0], [u, 0.025], [1, 0]], k: 1, max: 0.025};
    }
    if (shapes.size > 400) shapes.clear();
    shapes.set(key, s);
    return s;
}
['anchorW', 'anchorD', 'maxSlope'].forEach(id => document.getElementById(id)?.addEventListener('input', () => draw()));  // the shoulders, the gorge depth, the far anchor's fall
['linePreset', 'lineEA', 'lineW', 'preTension', 'walkerKg', 'backupPreset'].forEach(id => {
    const el = document.getElementById(id);
    el?.addEventListener('input', lineChanged);
    el?.addEventListener('change', lineChanged);
});
function lineChanged() {
    const {EA, w, H0, W} = _getLineParams();
    lineKey = [EA, w, H0, W].join();
    draw();
}

// A shape laid from (x0, y0) over span units, drops (/ m) times k
// Rock: fixed noise by integer key. rough(): a polyline through key points (exact), a point
// every 1.2 units between them pushed along the segment's normal (r: 0 smooth, 1 rock).
const rock = k => { const v = Math.sin(k * 12.9898 + 1) * 43758.5453; return v - Math.floor(v); };
function rough(keys, r) {
    const pts = [keys[0]];
    keys.slice(1).forEach(([x1, y1], s) => {
        const [x0, y0] = keys[s], L = Math.hypot(x1 - x0, y1 - y0) || 1, n = Math.max(1, Math.round(L / 1.2));
        for (let i = 1; i < n; i++) {
            const d = (rock(s * 31 + i) - 0.5) * 1.6 * r;
            pts.push([x0 + (x1 - x0) * i / n - (y1 - y0) / L * d, y0 + (y1 - y0) * i / n + (x1 - x0) / L * d]);
        }
        pts.push([x1, y1]);
    });
    return pts;
}
// Round a polyline's corners (Chaikin), the end points kept.
function chaikin(pts, times) {
    for (; times > 0; times--) {
        const out = [pts[0]];
        for (let i = 0; i < pts.length - 1; i++) {
            const [[ax, ay], [bx, by]] = [pts[i], pts[i + 1]];
            out.push([ax * 0.75 + bx * 0.25, ay * 0.75 + by * 0.25], [ax * 0.25 + bx * 0.75, ay * 0.25 + by * 0.75]);
        }
        out.push(pts.at(-1));
        pts = out;
    }
    return pts;
}
const lay = (s, x0, y0, span, k) => s.pts.map(([x, y]) => [x0 + x * span, y0 + y * k]);
// The vertical scale that puts the mid-span walker's drop at depth, for a line of m metres
const scaleFor = (m, depth) => depth / (shape(m, 0.5).pts[shape(m, 0.5).k][1] || 1);

// Filled band along points, w0 wide at the ends and w1 at the walker (index kw).
function band(pts, kw, w0 = 1.9, w1 = 0.95) {
    const n = pts.length, left = [], right = [];
    for (let i = 0; i < n; i++) {
        const [ax, ay] = pts[Math.max(0, i - 1)], [bx, by] = pts[Math.min(n - 1, i + 1)];
        const L = Math.hypot(bx - ax, by - ay) || 1;
        const t = i <= kw ? (kw ? i / kw : 1) : (n - 1 - i) / (n - 1 - kw || 1);  // 0 at the ends, 1 at the walker
        const h = (w0 + (w1 - w0) * t) / 2, [x, y] = pts[i];
        left.push([x - (by - ay) / L * h, y + (bx - ax) / L * h]);
        right.push([x + (by - ay) / L * h, y - (bx - ax) / L * h]);
    }
    return 'M' + [...left, ...right.reverse()].map(([x, y]) => `${f(x)},${f(y)}`).join(' L') + ' Z';
}
const polyline = pts => 'M' + pts.map(([x, y]) => `${f(x)},${f(y)}`).join(' L');

function pinPath([tx, ty], r = 6, d = 10, hole = 2.6) {
    const cx = tx, cy = ty - d, th = Math.acos(r / d);
    const sx = r * Math.sin(th), sy = cy + r * Math.cos(th);
    const ring = rr => `M${f(cx + rr)},${f(cy)} A${rr},${rr} 0 1 0 ${f(cx - rr)},${f(cy)} A${rr},${rr} 0 1 0 ${f(cx + rr)},${f(cy)} Z`;
    return `M${f(tx)},${f(ty)} L${f(cx + sx)},${f(sy)} A${r},${r} 0 1 0 ${f(cx - sx)},${f(sy)} Z ${ring(hole)}`;
}

svg.setAttribute('viewBox', `0 0 ${VW} ${VH}`);
svg.innerHTML = `
    <defs>
        <linearGradient id="shoulder" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color: var(--mode); stop-opacity: 0.3"/><stop offset="1" style="stop-color: var(--mode); stop-opacity: 0.15"/></linearGradient>
    </defs>
    <text class="word" x="${A + 0.274}" y="22" text-anchor="end"><title>The anchor at 0 m</title>Spot</text>
    <g class="linesg" data-end="1" tabindex="0" role="slider" aria-label="Maximum line length">
        <title>Maximum line length: drag, or use the arrow keys (Shift: ten steps)</title>
        <rect class="hit" data-end="1" y="2" height="26" width="${LINES}"/>
        <text class="word lines" data-end="1" y="22">Lines</text>
    </g>
    <g class="webg"><path class="web"/><circle class="web" r="0.95"/><circle class="web" r="0.95"/></g>
    <g class="ping" data-end="0" tabindex="0" role="slider" aria-label="Minimum line length"><title>The walker stands at the minimum line length: drag it along the line, or use the arrow keys</title><path class="pin" data-end="0" fill-rule="evenodd"/><circle class="hit" data-end="0" r="5.5"/></g>
    <g class="sim">
        <path class="earth"/>
        <path class="shoulder" fill="url(#shoulder)"/>
        <path class="ground"/><path class="grass"/>
        <g class="posts"><line class="post"/><line class="post"/></g>
        <path class="sim-ghost"/><path class="sim-line"/><line class="sim-walker"/>
        <g class="bolts"><circle class="bolt" r="1"/><circle class="bolt" r="1"/></g>
        <rect class="hit" data-track="" x="${TX0 - 4}" width="${TT + 8}" y="${GY - POST - 3}" height="${VH - GY + POST + 3}"><title>Line length, seen from the side: press to move the nearest end there</title></rect>
    </g>
    <text class="len-val num" data-end="0" data-track="" text-anchor="middle" tabindex="0" role="slider" aria-label="Minimum line length"><title>Shortest line to search: drag, or use the arrow keys</title><tspan data-end="0" data-track=""></tspan></text>
    <text class="len-val num" data-end="1" data-track=""><title>Longest line to search: drag (Park line: up to 400 m)</title><tspan data-end="1" data-track=""></tspan></text>`;
const $ = sel => svg.querySelector(sel), $$ = sel => svg.querySelectorAll(sel);
const lines = $('.lines'), hitL = $('.linesg .hit');
const [web, endA, endB] = $$('.web');
const ping = $('.ping'), pin = $('.pin'), hitPin = $('.ping .hit');
const knobs = [ping, $('.linesg'), $('.len-val[data-end="0"]')];  // [min, max, min (the value)]
const sim = $('.sim'), earth = $('.earth'), ground = $('.ground'), grass = $('.grass');
const shoulder = $('.shoulder');      // the left shoulder's gradient (the Within zone)
const posts = $$('.post'), bolts = $$('.bolt');
const simGhost = $('.sim-ghost'), simLine = $('.sim-line'), simWalker = $('.sim-walker');
const [labMin, labMax] = $$('.len-val');
const [numMin, numMax] = $$('.len-val tspan');  // the values (the <title> stays)

let pos = [0, 100], val = [MIN, MAX];    // percent and metres of each end
let drag = null;                         // {end, x0, p0, k, span} while dragging
let mix = 0;                             // 0 = logo layout, 1 = range (> 1 while overshooting)
let hmix = currentTab() === 'high' ? 1 : 0;  // the title's highline sag, eased on a tab change (the slider switches at once)

// ── Walker physics ──────────────────────────────────────────────────────────
// The pin is a walker balancing on the line: an inverted pendulum on its tip (gravity
// tips it over) that the walker keeps up with corrections that come a reaction time
// late. So it drifts, catches itself, swings back past upright and settles, with small
// nervous corrections after a disturbance. Disturbances: the tip's acceleration (the
// head lags), the webbing tilting under the feet (when the walker or an anchor moves),
// and mouse moves near the head (air). The webbing also bounces under the walker.
// Fixed 1/240 s steps (the reaction delay is a step buffer), real time, any frame rate.
const H = 1 / 240;
const HEAD = 10;                              // tip -> head centre (the pendulum length)
const GRAV = (2 * Math.PI * 0.6) ** 2;        // how fast a lean grows (1/s^2)
const KP = 1.6 * GRAV, KD = 4.5;              // the walker's corrections (on the delayed state)
const DELAY = Math.round(0.12 / H);           // reaction time: 0.12 s
const GRIP = 0.25;                            // share of the tip's motion the head feels
const FOOT = 0.6;                             // share of a webbing tilt the body takes along
const AIR = 0.0025, AIR_R = 28;               // mouse push on the head and its reach (gentle)
const WEB = {w: 2 * Math.PI * 2.6, z: 0.18};  // webbing bounce: 2.6 Hz
let tipNow = null, slopeNow = null;           // last drawn tip (no bounce) and webbing tilt there
let th = 0, thV = 0;                          // pin angle (rad, + leans right) and its rate
let bo = 0, boV = 0;                          // webbing bounce (units, + down) and its rate
let nerves = 0, noise = 0;                    // activity after a disturbance, and its torque
let seen = [];                                // the walker's delayed view of [th, thV]
let simId = 0, simT = 0, acc = 0;

const tilt = () => tipNow && ping.setAttribute('transform',
    `rotate(${(th * 180 / Math.PI).toFixed(2)} ${f(tipNow[0])} ${f(tipNow[1] + bo)})`);

function physics(now) {
    acc += Math.min(0.05, (now - simT) / 1000);
    simT = now;
    for (; acc >= H; acc -= H) {
        seen.push([th, thV]);
        const [sth, sthV] = seen.length > DELAY ? seen.shift() : [0, 0];
        // nervous corrections: random torque (Ornstein-Uhlenbeck, 0.25 s), fading with the activity
        noise += (-noise / 0.25 + 6 * nerves * (Math.random() * 2 - 1) * Math.sqrt(2 / 0.25 / H)) * H;
        nerves *= Math.exp(-H / 1.2);
        thV += (GRAV * Math.sin(th) - KP * sth - KD * sthV + noise) * H;
        th = clamp(th + thV * H, -0.7, 0.7);
        boV += (-(WEB.w ** 2) * bo - 2 * WEB.z * WEB.w * boV) * H;
        bo = clamp(bo + boV * H, -2.5, 3.5);
    }
    draw();
    if (Math.abs(th) < 0.002 && Math.abs(thV) < 0.01 && Math.abs(bo) + Math.abs(boV) / WEB.w < 0.004 && nerves < 0.01) {
        th = thV = bo = boV = nerves = noise = simId = 0;
        seen = [];
        draw();
        return;
    }
    simId = requestAnimationFrame(physics);
}
function wake(n = 0) {
    if (reduceMotion.matches) { th = thV = bo = boV = 0; return; }
    nerves = Math.min(1, nerves + n);
    if (!simId) { simT = performance.now(); acc = 0; simId = requestAnimationFrame(physics); }
}

// After each draw: the tip moved by dx, dy and the webbing under it tilted by dphi.
// The head reacts to the tip's acceleration (a change dv of the tip speed changes the
// angle rate by -GRIP dv / HEAD: a quick jump leaves it behind, a steady glide does not),
// the body turns with part of the tilt, and the webbing takes the step.
let pv = 0, pt = 0;                           // tip speed (units/s), time of the last draw
function stepped(dx, dy, dphi) {
    const now = performance.now(), dt = Math.min(1 / 30, Math.max(H, (now - pt) / 1000));
    pt = now;
    const v = dx / dt, dv = v - pv;
    pv = v;
    if (!dv && !dy && !dphi) return;
    thV = clamp(thV - GRIP * dv / HEAD * Math.cos(th), -5, 5);
    th = clamp(th + FOOT * dphi, -0.7, 0.7);
    boV += Math.min(25, (Math.abs(dx) + Math.abs(dy)) * 6);
    wake(Math.min(0.5, Math.abs(dv) / 400 + Math.abs(dphi) * 4));
}

// Air: the mouse velocity near the head pushes it along, weaker with distance.
let last = null;
svg.addEventListener('pointermove', e => {
    const box = svg.getBoundingClientRect(), k = VW / box.width;
    const x = (e.clientX - box.left) * k, y = (e.clientY - box.top) * k, t = e.timeStamp;
    if (last && tipNow && t > last.t && !drag) {
        const dt = (t - last.t) / 1000, vx = clamp((x - last.x) / dt, -250, 250), vy = clamp((y - last.y) / dt, 0, 250);
        const near = Math.exp(-((x - tipNow[0]) ** 2 + (y - tipNow[1] + HEAD) ** 2) / (2 * AIR_R ** 2));
        thV += vx * AIR * near;
        boV += vy * 0.02 * near;
        if (near > 0.01) wake(Math.min(0.15, Math.abs(vx) * near / 2500));
    }
    last = {x, y, t};
});
svg.addEventListener('pointerleave', () => { last = null; });

// ── Drawing ─────────────────────────────────────────────────────────────────
const lerp = (u, v) => u + (v - u) * mix;
function draw() {

    // Title: "Spot" (A) -> "Lines" (b), the walker at walkU
    const b = lerp(LOGO.xl, xAt(pos[1]) - L_STEM) + L_STEM, span = b - A;
    // The walker stands at the minimum: both scales are linear in percent from the first
    // anchor, so it is the fraction min% / max% of the main line in the title and the slider.
    const walkU = clamp(lerp(0.5, pos[1] ? pos[0] / pos[1] : 0.5), 0.05, 0.95);
    const main = shape(val[1], walkU), KW = main.k;           // the walker's index
    // one scale per line: the mid-span walker drops the logo's sag; elsewhere the physics decides
    const mpts = lay(main, A, Y, span, scaleFor(val[1], lerp(LOGO.drop, LOGO.drop * (1 + (SLACK_TITLE - 1) * hmix))));
    const tip = [...mpts[KW]];
    // the webbing's direction at the walker: the mean of the two halves (+ down to the right)
    const slope = (Math.atan2(tip[1] - Y, tip[0] - A) - Math.atan2(tip[1] - Y, b - tip[0])) / 2;
    if (tipNow) stepped(tip[0] - tipNow[0], tip[1] - tipNow[1], slope - slopeNow);
    tipNow = [...tip];
    slopeNow = slope;
    // the bounce: full under the walker, down to 0 at each anchor (linear on each side)
    mpts.forEach(p => { p[1] += bo * clamp(p[0] <= tip[0] ? (p[0] - A) / (tip[0] - A || 1) : (b - p[0]) / (b - tip[0] || 1), 0, 1); });
    tip[1] += bo;
    lines.setAttribute('x', f(b - L_STEM));
    hitL.setAttribute('x', f(b - L_STEM));
    web.setAttribute('d', band(mpts, KW));
    [[endA, [A, Y]], [endB, [b, Y]]].forEach(([c, [x, y]]) => { c.setAttribute('cx', f(x)); c.setAttribute('cy', f(y)); });
    pin.setAttribute('d', pinPath(tip));
    tilt();
    hitPin.setAttribute('cx', f(tip[0])); hitPin.setAttribute('cy', f(tip[1] - 10));  // the head only


    // Slider: the same from the side. Park: posts on flat ground with grass; highline:
    // bolts on the cliff edges, the line over a gorge from the 0 anchor to the maximum.
    // The slider does not animate: the tab's final ground and the walker's final place
    // (the title keeps the intro and the tab morph).
    const hs = currentTab() === 'high' ? 1 : 0;
    svg.classList.toggle('high', !!hs);                      // brown soil (CSS)
    const smain = shape(val[1], clamp(pos[1] ? pos[0] / pos[1] : 0.5, 0.05, 0.95));
    const sx = [TX0, tAt(pos[0]), tAt(pos[1])];
    // The anchors stay at post height; for a highline the ground rises to them (cliff
    // tops under the bolts) and a gorge opens between them, as deep as the Drop (gorgeDepth).
    // The anchors are at the same height in both modes; the park ground is lower (taller posts).
    const park = 1 - hs, top = GY - POST, gy = (GY + PARK_DY) * park + (top + 0.8) * hs;
    const dz = gorgeDepth(+document.getElementById('anchorD')?.value || 15) * hs;  // the Drop sets the gorge
    // The Filters' Max slope lowers the far anchor (and its ground) at half the angle (the
    // display stays calm): tan(slope / 2) x the span, up to 9 units, and (highline) 2 above
    // the gorge floor.
    const maxSl = +document.getElementById('maxSlope')?.value || 0;
    const fall = clamp(Math.tan(maxSl / 2 * Math.PI / 180) * (sx[2] - sx[0]), 0, 9 * park + Math.max(0, Math.min(9, dz - 2)) * hs);
    const room = (GY + PARK_DY - top - 0.8) * park + (RIM + dz - 0.5 - top - fall) * hs;  // drop: clears the grass, or stays above the gorge floor
    // The ground profile, and the earth under it (filled to the bottom): a band under the
    // grass for a park line, two cliffs with the gorge between them for a highline.
    // (full width of the title, so inside the island's padding)
    // the ground (or cliff) to the 0 anchor, the gorge (highline) to the maximum, the
    // ground on to the right edge
    // Shoulders (highline): each cliff starts at its anchor and reaches the gorge floor
    // the Anchors section's "Within" (W, m) away, on the slider's scale from the 0 anchor,
    // mirrored at the far anchor; both shrink if the gorge would close. Profile: a rounded
    // rim; on the left a face down to a bench, a second face, on the right a steep face and
    // a gentle scree slope; the floor starts at W, the end of the zone ([share of W, share
    // of depth]); corners rounded (Chaikin), then a light rock jitter.
    const W = +document.getElementById('anchorW')?.value || 0, floor = gy + dz;
    const wv = Math.max(1.5, tAt(posOf(W)) - sx[0]);
    const wl = wv * Math.min(1, (sx[2] - sx[0] - 6) / (2 * wv)) * hs;
    // left: a bench shoulder; right: a gentle scree slope out to the foot
    const BENCH = [[0, 0], [0.06, 0.05], [0.14, 0.3], [0.22, 0.48], [0.5, 0.54], [0.72, 0.6], [0.8, 0.72], [0.88, 0.92], [1, 1]];
    const SCREE = [[0, 0], [0.1, 0.06], [0.2, 0.22], [0.28, 0.62], [0.45, 0.84], [0.7, 0.96], [1, 1]];
    // the floor: flat in a gorge; for a park line (no gorge) it slopes with the far anchor's fall
    const floorAt = x => floor + fall * park * (x - sx[0]) / (sx[2] - sx[0] || 1);
    const cliff = (x0, w, dir, KEYS, rim) => chaikin(KEYS.map(([a, t]) => [x0 + dir * a * w, rim + t * (floorAt(x0 + dir * w) - rim)]), 2)
        .map(([x, y], i, all) => i && i < all.length - 1 ? [x + (rock(i * 3 + dir) - 0.5) * 0.9 * hs, y + (rock(i * 5 + dir) - 0.5) * 0.6 * hs] : [x, y]);
    const left = cliff(sx[0], wl, 1, BENCH, gy), right = cliff(sx[2], wl, -1, SCREE, gy + fall).reverse();
    // after W the ground (the floor) starts: plain rough ground between the feet
    const bumps = rough([left.at(-1), right[0]], hs).slice(1, -1);
    const pts = [...rough([[0, gy], [sx[0], gy]], hs), ...left, ...bumps, ...right, ...rough([[sx[2], gy + fall], [VW, gy + fall]], hs)];
    // the Within zone: a vertical fade over the air only (rim line to W, down the cliff face)
    shoulder.setAttribute('d', `M${f(sx[0])},${f(gy)} H${f(sx[0] + wl)} V${f(floor)} L` + [...left].reverse().map(([x, y]) => `${f(x)},${f(y)}`).join(' L') + ' Z');
    shoulder.style.opacity = hs;
    const profile = 'M' + pts.map(([x, y]) => `${f(x)},${f(y)}`).join(' L');
    ground.setAttribute('d', profile);
    earth.setAttribute('d', `${profile} V${VH} H0 Z`);        // the earth under it
    let tufts = '';
    const gAt = x => gy + fall * (x - sx[0]) / (sx[2] - sx[0] || 1);  // the park ground slopes to the far anchor
    // grass: irregular tufts at fixed spots (some empty), one or two blades of varied height
    for (let k = Math.ceil((sx[0] + 2) / 2.6); k * 2.6 < sx[2] - 1.5; k++) {
        if (rock(k + 211) < 0.4) continue;
        const x = k * 2.6 + (rock(k + 223) - 0.5) * 1.4, y = gAt(x), h = 0.9 + rock(k + 233) * 1.5;
        tufts += `M${f(x - 0.5)},${f(y - h)} L${f(x)},${f(y)} L${f(x + 0.35)},${f(y - h * 0.75)} `;
        if (rock(k + 241) > 0.55) tufts += `M${f(x + 0.9)},${f(y - h * 0.6)} L${f(x + 1.1)},${f(y)} `;
    }
    grass.setAttribute('d', tufts);
    grass.style.opacity = 1 - hs;
    [sx[0], sx[2]].forEach((x, i) => {                      // the anchors at 0 and at the maximum
        posts[i].setAttribute('x1', f(x)); posts[i].setAttribute('x2', f(x));
        posts[i].setAttribute('y1', f(top + fall * i)); posts[i].setAttribute('y2', f(gy + fall * i));
        bolts[i].setAttribute('cx', f(x)); bolts[i].setAttribute('cy', f(top + fall * i));
    });
    // One line, the V at the walker (the minimum): dashed from the 0 anchor to it, solid on.
    const ks = scaleFor(val[1], SIM_SAG * (1 + (SLACK_SIM - 1) * hs));
    const spts = lay(smain, sx[0], top, sx[2] - sx[0], Math.min(ks, room / (smain.max || 1)))  // no bounce; stays above the ground
        .map(([x, y]) => [x, y + fall * (x - sx[0]) / (sx[2] - sx[0] || 1)]);              // the chord falls to the far anchor
    simGhost.setAttribute('d', polyline(spts.slice(0, smain.k + 1)));
    simLine.setAttribute('d', polyline(spts.slice(smain.k)));
    // the walker (the minimum): a person standing on the line, a short rounded dash
    const [wx, wy] = spts[smain.k];
    simWalker.setAttribute('x1', f(wx)); simWalker.setAttribute('x2', f(wx));
    simWalker.setAttribute('y1', f(wy - 3.6)); simWalker.setAttribute('y2', f(wy - 0.6));  // feet on the line

    // The values at what they measure (Courier: 0.6 em a character, ~7 units tall): the
    // maximum beside its anchor, centred on the bolt but above the ground (above it, right-aligned, if there is no
    // room on the right); the minimum just over the walker; the minimum moves left if they meet.
    const txt = [`>${val[0]}m`, `<${val[1]}m`], w = txt.map(t => t.length * 6);
    const ay = top + fall, fits = sx[2] + 3.5 + w[1] <= VW - 1;
    const maxBox = fits ? [sx[2] + 3.5, Math.min(ay + 3.5, gy + fall - 1.2) - 3] : [VW - 1 - w[1], ay - 2.5];  // left edge, baseline: above the ground
    let xm = clamp(wx, w[0] / 2 + 1, VW - 1 - w[0] / 2);
    const ym = wy - 6.1;
    if (xm + w[0] / 2 + 3 > maxBox[0] && Math.abs(ym - maxBox[1]) < 7.5) xm = Math.max(w[0] / 2 + 1, maxBox[0] - 3 - w[0] / 2);
    labMin.setAttribute('x', f(xm)); labMin.setAttribute('y', f(ym)); numMin.textContent = txt[0];
    labMax.setAttribute('x', f(maxBox[0])); labMax.setAttribute('y', f(maxBox[1])); numMax.textContent = txt[1];
    knobs.forEach((kn, j) => {
        const i = j % 2;
        kn.setAttribute('aria-valuenow', val[i]);
        kn.setAttribute('aria-valuetext', `${val[i]} m`);
        kn.setAttribute('aria-valuemin', i ? val[0] : MIN);
        kn.setAttribute('aria-valuemax', i ? maxNow() : val[1]);
    });
}

function fromRange() {
    val = lengthRange.get();
    pos = val.map(posOf);
    draw();
}
lengthRange.on('update', () => { if (!drag) fromRange(); });

// Intro: from the logo layout to the range once the logo font is in, with a small
// overshoot (the walker drops onto the line).
const backOut = t => 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2;
function intro() {
    const t0 = performance.now(), ms = reduceMotion.matches ? 0 : 700;
    const step = now => {
        const t = ms ? Math.min(1, (now - t0) / ms) : 1;
        mix = backOut(t);
        draw();
        if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
}

// ── Input ───────────────────────────────────────────────────────────────────
// Drag: preview locally, set the range once on release (its 'set' event refreshes the
// dependent views once, not on every move). The pin and "Lines" move along the title scale (T), the slider's anchors and values along the slider's (TT); a press
// on the slider takes the nearest anchor. All snap to the steps.
svg.addEventListener('pointerdown', e => {
    const box = svg.getBoundingClientRect(), k = VW / box.width, d = e.target.dataset ?? {};
    let end = d.end, span = T, p0;
    if (end !== undefined && d.track !== undefined) span = TT;  // a value: moves its anchor
    else if (d.track !== undefined) {
        const p = ((e.clientX - box.left) * k - TX0) / TT * 100;
        end = Math.abs(p - pos[0]) <= Math.abs(p - pos[1]) && p <= pos[1] ? 0 : 1;
        span = TT;
        p0 = p;
    }
    if (end === undefined) return;
    drag = {end: +end, x0: e.clientX, p0: p0 ?? pos[+end], k, span};
    move(e);
    svg.setPointerCapture(e.pointerId);
    svg.classList.add('dragging');
    e.preventDefault();
});
function move(e) {
    if (!drag) return;
    const i = drag.end;
    let p = drag.p0 + (e.clientX - drag.x0) * drag.k / drag.span * 100;
    p = clamp(p, i ? pos[0] : 0, i ? 100 : pos[1]);
    val[i] = metresAt(p);
    pos[i] = posOf(val[i]);  // jump from step to step
    draw();
}
svg.addEventListener('pointermove', move);
const release = () => {
    if (!drag) return;
    const d = drag;
    drag = null;
    svg.classList.remove('dragging');
    const v = [null, null];
    v[d.end] = val[d.end];
    lengthRange.set(v);
};
svg.addEventListener('pointerup', release);
svg.addEventListener('pointercancel', release);

// Keys on the focused pin or minimum value / "Lines": arrows one step (Shift: ten), Home / End to the limits.
svg.addEventListener('keydown', e => {
    const end = e.target.dataset?.end;
    if (end === undefined) return;
    const i = +end, dir = {ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1}[e.key];
    let m = val[i];
    if (dir) for (let n = e.shiftKey ? 10 : 1; n--;) m = stepFrom(m, dir);
    else if (e.key === 'Home') m = i ? val[0] : MIN;
    else if (e.key === 'End') m = i ? maxNow() : val[1];
    else return;
    e.preventDefault();
    const v = [null, null];
    v[i] = m;
    lengthRange.set(v);
});

// Mode change (the tabs): the title's sag eases to the new mode (the slider switches at once).
document.getElementById('panel-filters').addEventListener('tabchange', ev => {
    const from = hmix, to = ev.detail === 'high' ? 1 : 0, t0 = performance.now(), ms = reduceMotion.matches ? 0 : 450;
    const step = now => {
        const t = ms ? Math.min(1, (now - t0) / ms) : 1;
        hmix = from + (to - from) * (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
        draw();
        if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
});

lineChanged();
fromRange();
(document.fonts?.ready ?? Promise.resolve()).then(intro);
