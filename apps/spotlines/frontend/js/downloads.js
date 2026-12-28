// The server's downloads in the job card while a job runs: the engine's
// list (engine/js/downloads.js) of the engine server's /cache/usage, which has every process's.
import { ENGINE_SERVER } from '../engine/js/map.js';
import { downloadList } from '../engine/js/downloads.js';

const POLL_MS = 1000;
const list = downloadList(document.getElementById('downloads'));
let on = false, timer = null, kinds = [];
export const downloads = () => kinds;  // now, per kind (downloadTracker); 'downloads' fires on document at each poll

async function poll() {
    if (!document.hidden) {
        let rows = [];
        try { rows = (await (await fetch(`${ENGINE_SERVER}/cache/usage`)).json()).downloads; } catch { /* no engine server: no list */ }
        if (!on) return;  // the job ended meanwhile
        kinds = list.render(rows);
        document.dispatchEvent(new Event('downloads'));
    }
    timer = setTimeout(poll, POLL_MS);
}

document.addEventListener('jobprogress', (e) => {  // status.js jobProgress: the job runs or not
    if (e.detail === on) return;
    on = !on;
    clearTimeout(timer);
    if (on) poll();
    else {
        list.clear();
        kinds = [];
    }
});
