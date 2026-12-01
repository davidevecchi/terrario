import { WALKER_SAMPLES } from './constants.js';

// 3-point Gauss rule on [-1, 1]: the tension varies smoothly along a segment.
const GL3 = [[-Math.sqrt(0.6), 5 / 9], [0, 8 / 9], [Math.sqrt(0.6), 5 / 9]];

// Elastic catenary position at natural arc-length s from start.
// H = horizontal tension (N), V = upward reaction at s=0 (N),
// w = weight per unit natural length (N/m). EA = axial stiffness (N: strain = T / EA, closed
// form) or a function strain(T) of the tension (constants.js strainFn: the webbing's
// elongation table; the stretch is then integrated along the arc).
export function _catAt(H, V, s, w, EA) {
    if (s === 0) return {x: 0, y: 0};
    const T0 = Math.hypot(H, V);
    const Vs = V - w * s;
    const Ts = Math.hypot(H, Vs);
    let ex, ey;  // the stretch part of x and y: the integral of strain(T) (H, V - w s) / T ds
    if (typeof EA === 'function') {
        ex = ey = 0;
        for (const [u, g] of GL3) {
            const Vi = V - w * s * (1 + u) / 2, Ti = Math.hypot(H, Vi), e = EA(Ti);
            ex += g * e * H / Ti;
            ey += g * e * Vi / Ti;
        }
        ex *= s / 2;
        ey *= s / 2;
    } else {
        ex = H * s / EA;
        ey = (V * s - w * s * s / 2) / EA;
    }
    return {x: ex + H / w * (Math.asinh(V / H) - Math.asinh(Vs / H)), y: ey + (T0 - Ts) / w};
}

// Secant stiffness (N) of a model: the number, or a table function's `.ea` (at its last point).
export const _secant = (EA) => typeof EA === 'function' ? EA.ea : EA;

// How much the pre-tensioned line (natural length L0, reaction V0 at A) is stretched: the integral of strain(T) ds.
export function _stretchOf(H0, V0, L0, w, EA) {
    const strain = typeof EA === 'function' ? EA : (T) => T / EA;
    let sum = 0;
    for (const [u, g] of GL3) sum += g * strain(Math.hypot(H0, V0 - w * L0 * (1 + u) / 2));
    return sum * L0 / 2;
}

// Newton–Raphson, finite-difference Jacobian with relative steps (H is ~1e4 N,
// lengths ~1e1 m). f(x) returns the residuals. Returns x or null.
export function _nr(f, x0) {
    const x = [...x0], n = x.length;
    for (let it = 0; it < 80; it++) {
        const r = f(x);
        if (r.every(v => Math.abs(v) < 1e-7)) return x;
        // Augmented [J | r], then Gauss–Jordan with partial pivoting: J·dx = r.
        const M = r.map(v => [...Array(n).fill(0), v]);
        for (let j = 0; j < n; j++) {
            const xj = [...x], h = 1e-6 * Math.max(1, Math.abs(x[j]));
            xj[j] += h;
            f(xj).forEach((v, i) => { M[i][j] = (v - r[i]) / h; });
        }
        for (let c = 0; c < n; c++) {
            let p = c;
            for (let i = c + 1; i < n; i++) if (Math.abs(M[i][c]) > Math.abs(M[p][c])) p = i;
            if (Math.abs(M[p][c]) < 1e-14) return null;
            [M[c], M[p]] = [M[p], M[c]];
            for (let i = 0; i < n; i++) {
                if (i === c) continue;
                const k = M[i][c] / M[c][c];
                for (let j = c; j <= n; j++) M[i][j] -= k * M[c][j];
            }
        }
        M.forEach((row, i) => { x[i] -= row[n] / row[i]; });
    }
    return null;
}

// Find natural length L0 and vertical reaction V0 for an unloaded catenary
// spanning (0,0)→(span,rise) with horizontal tension H0.
export function _solveUnloaded(span, rise, H0, w, EA) {
    const Lgeom = Math.hypot(span, rise);
    const r = _nr(
        ([V, L]) => {
            if (L <= 0 || H0 <= 0) return [1e9, 1e9];
            const e = _catAt(H0, V, L, w, EA);
            return [e.x - span, e.y - rise];
        },
        [H0 * rise / span + w * Lgeom * 0.5, Lgeom * (1 - H0 / _secant(EA))],
    );
    return r ? {V0: r[0], L0: r[1]} : null;
}

// Solve two coupled elastic catenaries with walker at horizontal position xw (m).
// d = span, h = rise (elev_b − elev_a), L0 = natural length, W = walker load (N).
// Returns { pts[21], walkerPt, TA, TB } or null.
export function _solveLoaded(d, h, L0, w, EA, xw, W, H0) {
    if (xw < 0.02 * d || xw > 0.98 * d) return null;
    const L1i = L0 * (xw / d);
    const Hi = H0 || 2000;
    // Taut-string guess for the downward tension component at A (y is down, B is h
    // above A): the line's own slope, the walker's share by lever arm, half the rope.
    const V1i = -Hi * h / d + W * (d - xw) / d + w * L0 / 2;
    const res = _nr(
        ([H, V1, L1]) => {
            if (H < 1 || L1 < 0.005 * L0 || L1 > 0.995 * L0) return [1e9, 1e9, 1e9];
            const L2 = L0 - L1, V2 = V1 - w * L1 - W;
            const e1 = _catAt(H, V1, L1, w, EA);
            const e2 = _catAt(H, V2, L2, w, EA);
            return [e1.x - xw, e2.x - (d - xw), e1.y + e2.y + h];
        },
        [Hi, V1i, L1i],
    );
    if (!res) return null;
    const [H, V1, L1] = res;
    if (H < 0 || L1 <= 0 || L1 >= L0) return null;
    const L2 = L0 - L1, V2 = V1 - w * L1 - W;
    const walkerPt = _catAt(H, V1, L1, w, EA);

    // Sample WALKER_SAMPLES points evenly along natural length (post-solve curve reconstruction)
    const pts = [];
    for (let i = 0; i < WALKER_SAMPLES; i++) {
        const s = (i / (WALKER_SAMPLES - 1)) * L0;
        if (s <= L1) {
            pts.push(_catAt(H, V1, s, w, EA));
        } else {
            const p2 = _catAt(H, V2, s - L1, w, EA);
            pts.push({x: walkerPt.x + p2.x, y: walkerPt.y + p2.y});
        }
    }
    return {pts, walkerPt, TA: Math.hypot(H, V1), TB: Math.hypot(H, V2 - w * L2)};
}

// Pre-tension H0 (N) at which the walker W at mid-span hangs sagFrac × span below the chord,
// or null. The sag falls as H0 rises: bisection on log H0 (a failed solve counts as too soft).
export function _solveH0ForSag(d, h, w, EA, W, sagFrac) {
    const sagAt = (H0) => {
        const un = _solveUnloaded(d, h, H0, w, EA);
        const ld = un && _solveLoaded(d, h, un.L0, w, EA, d / 2, W, H0);
        return ld ? (ld.walkerPt.y + h / 2) / d : Infinity;
    };
    let lo = Math.log(50), hi = Math.log(Math.min(0.3 * _secant(EA), 1e6));
    for (let i = 0; i < 50; i++) {
        const mid = (lo + hi) / 2;
        if (sagAt(Math.exp(mid)) > sagFrac) lo = mid; else hi = mid;
    }
    const H0 = Math.exp(hi);
    return Math.abs(sagAt(H0) - sagFrac) < 0.01 * sagFrac ? H0 : null;
}
