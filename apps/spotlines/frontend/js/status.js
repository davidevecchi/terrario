export function setStatus(msg) {
    const el = document.getElementById('status');
    el.textContent = msg;
    let state = 'idle';
    if (msg.startsWith('Error:')) state = 'error';
    else if (/\d+ (pairs?|anchors?) found/.test(msg)) state = 'done';
    else if (msg.includes('Area selected')) state = 'ready';
    else if (msg.includes('Draw') || msg.includes('first')) state = 'idle';
    el.dataset.state = state;
}

const PHASES = [3, 35, 45, 55, 63, 75, 100];

// Jump to pct, then creep towards the next phase while the server works.
export function setProgress(pct) {
    const bar = document.getElementById('progress-bar');
    bar.style.opacity = '1';
    bar.style.transition = 'none';
    bar.style.width = pct + '%';
    const next = PHASES.find(p => p > pct);
    if (next == null) return;
    void bar.offsetWidth;  // apply the jump before the creep starts
    bar.style.transition = 'width 4s ease-out';
    bar.style.width = (next - 0.5) + '%';
}

export function setLoading(on) {
    document.getElementById('searchBtn').disabled = on;
    const bar = document.getElementById('progress-bar');
    if (on) {
        bar.style.transition = 'none';
        bar.style.width = '0%';
        bar.style.opacity = '1';
        document.getElementById('status').dataset.state = 'loading';
    } else {
        bar.style.transition = 'width 0.2s ease, opacity 0.5s ease 0.25s';
        bar.style.width = '100%';
        setTimeout(() => {
            bar.style.opacity = '0';
        }, 50);
    }
}

// GET a server-sent event stream of {status, pct} / {result} / {error} messages:
// status and progress go to the status bar, each result to onResult.
// Throws on an HTTP error or an {error} message.
export async function streamJob(url, onResult) {
    const resp = await fetch(url);
    if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.detail || `HTTP ${resp.status}`);
    }
    const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = '';
    for (;;) {
        const {done, value} = await reader.read();
        if (done) return;
        const parts = (buf += value).split('\n\n');
        buf = parts.pop();
        for (const part of parts.map(p => p.trim()).filter(p => p.startsWith('data: '))) {
            const msg = JSON.parse(part.slice(6));
            if (msg.error) throw new Error(msg.error);
            if (msg.status) setStatus(msg.status);
            if (msg.pct != null) setProgress(msg.pct);
            if (msg.result) onResult(msg.result);
        }
    }
}
