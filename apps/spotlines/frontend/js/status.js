// The left panel follows the task (index.html #panel-filters[data-step]):
// rules -> run -> results -> line. Elements with data-step-show="a b" show in those steps.
let step = 'rules', prevStep = 'rules';
export const currentStep = () => step;
export function setStep(next) {
    if (next === 'line' && step !== 'line') prevStep = step;
    step = next;
    const panel = document.getElementById('panel-filters');
    panel.dataset.step = next;
    panel.querySelectorAll('[data-step-show]').forEach(el => { el.hidden = !el.dataset.stepShow.split(' ').includes(next); });
    panel.dispatchEvent(new CustomEvent('stepchange', {detail: next}));
}
// Back from a line: where it was opened from (results, or the rules if there are none yet).
export const stepBeforeLine = () => prevStep;

// The status line. msg null: the hint, the next thing to do (setHint). action: {label, run}, a button in the line.
let hint = {msg: '', state: 'idle', action: null}, hintOn = true;
export function setHint(msg, state = 'idle', action = null) {
    if (hint.msg === msg && hint.state === state) return;  // the button stays under the pointer
    hint = {msg, state, action};
    if (hintOn) setStatus(null);
}
export function setStatus(msg, action = null) {
    const el = document.getElementById('status');
    hintOn = msg == null;
    if (hintOn) ({msg, action} = hint);
    el.textContent = msg;
    if (action) {
        const b = Object.assign(document.createElement('button'), {type: 'button', className: 'link-btn', textContent: action.label});
        b.addEventListener('click', action.run);
        el.append(b);
    }
    if (hintOn) {
        el.dataset.state = hint.state;
        return;
    }
    let state = 'idle';
    if (msg.startsWith('Error:')) state = 'error';
    else if (/\d+ (pairs?|anchors?|lines?) found/.test(msg)) state = 'done';
    el.dataset.state = state;
}

const PHASES = [3, 35, 45, 55, 63, 75, 100];

// Jump to pct, then creep towards the next phase while the server works.
export function setProgress(pct) {
    const bar = document.getElementById('progress-bar');
    bar.style.opacity = '1';
    bar.style.transition = 'none';
    bar.style.width = pct + '%';
    if (document.getElementById('searchLabel').textContent === 'Searching…') searchProgress(pct / 100, 'Searching…');  // a search's, not a line's
    const next = PHASES.find(p => p > pct);
    if (next == null) return;
    void bar.offsetWidth;  // apply the jump before the creep starts
    bar.style.transition = 'width 4s ease-out';
    bar.style.width = (next - 0.5) + '%';
}

// Progress 0..1 of the Highline job (its card) and of short work on the Search button (a spinner);
// null: it ended. 'searchprogress' (len-logo.js) has the job's, else the short work's.
let jobFrac = null, shortFrac = null;
const clamp = (f) => f == null ? null : Math.min(1, Math.max(0, f));
const emit = () => document.dispatchEvent(new CustomEvent('searchprogress', {detail: jobFrac ?? shortFrac}));

export function jobProgress(frac, label) {
    jobFrac = clamp(frac);
    const on = jobFrac != null, card = document.getElementById('jobCard');
    card.hidden = !on;
    if (on) {
        const pct = Math.round(100 * jobFrac);
        document.getElementById('jobBar').firstElementChild.style.width = `${pct}%`;
        document.getElementById('jobBar').setAttribute('aria-valuenow', pct);
        document.getElementById('jobPct').textContent = `${pct}%`;
        document.getElementById('jobLabel').textContent = label;
    } else document.getElementById('jobDetails').open = false;
    document.dispatchEvent(new CustomEvent('jobprogress', {detail: on}));
    emit();
}

export function searchProgress(frac, label) {
    shortFrac = clamp(frac);
    document.getElementById('searchBtn').classList.toggle('busy', shortFrac != null);
    document.getElementById('searchLabel').textContent = shortFrac != null ? label : 'Search';
    emit();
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
