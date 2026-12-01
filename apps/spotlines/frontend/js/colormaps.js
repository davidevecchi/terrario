// Cyan → blue → violet → magenta
export const PLASMA = [
    [0.00, [0, 220, 240]],
    [0.33, [0, 100, 255]],
    [0.67, [130, 0, 255]],
    [1.00, [255, 0, 180]],
];

// Wistia-like, balanced: lime → yellow → orange, a third each
export const WISTIA = [
    [0.00, [170, 230, 30]],
    [0.25, [215, 235, 10]],
    [0.50, [255, 225, 0]],
    [0.75, [255, 180, 0]],
    [1.00, [255, 130, 0]],
];

export function _interp(cmap, t) {
    t = Math.max(0, Math.min(1, t));
    let i = 0;
    while (i < cmap.length - 2 && t >= cmap[i + 1][0]) i++;
    const [t0, c0] = cmap[i];
    const [t1, c1] = cmap[Math.min(i + 1, cmap.length - 1)];
    const f = t1 > t0 ? (t - t0) / (t1 - t0) : 0;
    const ch = v => Math.round(v).toString(16).padStart(2, '0');
    return '#' + [0, 1, 2].map(k => ch(c0[k] + f * (c1[k] - c0[k]))).join('');
}

export const cmapColor = t => _interp(PLASMA, t);

document.getElementById('legend-bar').style.background = 'linear-gradient(to right, '
    + PLASMA.map(([t, [r, g, b]]) => `rgb(${r} ${g} ${b}) ${t * 100}%`).join(', ') + ')';

export function drawLegend(minM, maxM) {
    document.getElementById('legend').hidden = false;
    document.getElementById('leg-min').textContent = minM + ' m';
    document.getElementById('leg-max').textContent = maxM + ' m';
}
