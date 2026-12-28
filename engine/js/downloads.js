// ---- Downloads in progress: one list for every kind of data ----
//
// downloadList(el) draws the `downloads` of the server's /cache/usage (mapengine.cache.downloads):
// one row per kind of data with its file, bar, percentage, size, speed and time left. Used by the Settings and by the apps' own panels. Call render() again every second or so.

import {cacheLabel, t} from "./i18n.js";

const WINDOW_MS = 15000;  // the speed is measured over this time: the server's mean hides a stall
const STALL_MS = 10000;  // no bytes for this long: stalled
const LINGER_MS = 2500;  // a kind stays this long after its last file: the next one often follows

export const formatBytes = (b) => b < 1e6 ? `${Math.round(b / 1e3)} kB` : b < 1e9 ? `${Math.round(b / 1e6)} MB` : `${(b / 1e9).toFixed(1)} GB`;
// "243 / 598 MB": both in the total's unit.
export const formatPart = (done, total) => {
    const [unit, size, digits] = total < 1e6 ? ["kB", 1e3, 0] : total < 1e9 ? ["MB", 1e6, 0] : ["GB", 1e9, 1];
    return `${(done / size).toFixed(digits)} / ${(total / size).toFixed(digits)} ${unit}`;
};
export const formatEta = (s) => s < 60 ? `${Math.max(1, Math.round(s))} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

// -> update(rows, now): [{id, files, done, total, speed, eta, idle}], one per kind.
// total: 0 if a size is unknown; eta: seconds, or null; idle: ms without bytes, 0 if not stalled.
export function downloadTracker() {
    let seen = new Map();  // "id/file" -> [{at, done}, ...]: the last WINDOW_MS, at = when done changed or was read
    return (rows, now = Date.now()) => {
        const next = new Map();
        const kinds = new Map();
        for (const r of rows) {
            const key = `${r.id}/${r.file}`;
            let s = seen.get(key);
            if (!s || r.done < s.done) s = {done: r.done, changed: now, samples: []};  // new, or started again
            if (r.done > s.done) Object.assign(s, {done: r.done, changed: now});
            s.samples = [...s.samples.filter(p => now - p.at <= WINDOW_MS), {at: now, done: r.done}];
            next.set(key, s);
            const first = s.samples[0], dt = (now - first.at) / 1000;
            const k = kinds.get(r.id) ?? {id: r.id, files: [], done: 0, total: 0, speed: 0, sized: true, changed: 0};
            kinds.set(r.id, k);
            k.files.push(r.file);
            k.done += r.done;
            k.total += r.total ?? 0;
            k.sized &&= !!r.total;
            k.speed += dt >= 3 ? (r.done - first.done) / dt : r.speed;
            k.changed = Math.max(k.changed, s.changed);
        }
        seen = next;
        return [...kinds.values()].map(({sized, changed, ...k}) => {
            const total = sized ? k.total : 0, idle = now - changed >= STALL_MS ? now - changed : 0;
            return {...k, total, idle, eta: total && k.speed > 0 && !idle ? Math.max(0, total - k.done) / k.speed : null};
        });
    };
}

const pct = (done, total) => total ? Math.min(100, Math.floor(100 * done / total)) : null;

// The bar of el: p = 0..100, or null (size unknown: a moving stripe).
function setBar(el, p) {
    el.classList.toggle("unknown", p == null);
    el.firstElementChild.style.width = p == null ? "" : `${p}%`;
    if (p == null) el.removeAttribute("aria-valuenow");
    else el.setAttribute("aria-valuenow", p);
}

const BAR = `<span class="dl-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"><span></span></span>`;

function newRow(id) {
    const el = document.createElement("div"), name = cacheLabel(id).replace(/ \(.*\)$/, "");  // the file is in place of the source
    el.className = "dl";
    el.innerHTML = `<div class="dl-head"><span class="dl-name"></span><span class="dl-file"></span><b class="dl-pct"></b></div>${BAR}
        <div class="dl-meta"><span class="dl-size"></span><span class="dl-eta"></span></div>`;
    const q = (s) => el.querySelector(s);
    q(".dl-name").textContent = name;
    q(".dl-bar").setAttribute("aria-label", `${t("downloading")}: ${name}`);
    return {el, file: q(".dl-file"), pct: q(".dl-pct"), bar: q(".dl-bar"), size: q(".dl-size"), eta: q(".dl-eta")};
}

// -> {render(rows) (returns downloadTracker's kinds), clear()}. The rows' elements stay between renders, so the bars glide.
export function downloadList(root) {
    let track = downloadTracker();
    const shown = new Map();  // kind -> {row, at}
    root.classList.add("dl-list");
    const render = (rows) => {
        const now = Date.now(), kinds = track(rows, now);
        for (const k of kinds) {
            if (!shown.has(k.id)) {
                shown.set(k.id, {row: newRow(k.id)});
                root.append(shown.get(k.id).row.el);
            }
            const s = shown.get(k.id), {row} = s, p = pct(k.done, k.total);
            s.at = now;
            row.el.classList.toggle("stalled", k.idle > 0);
            row.file.textContent = k.files.length > 1 ? t("files", k.files.length) : k.files[0];
            row.file.title = k.files.join("\n");
            row.pct.textContent = p == null ? "" : `${p}%`;
            setBar(row.bar, p);
            row.size.textContent = [k.total ? formatPart(k.done, k.total) : formatBytes(k.done),
                !k.idle && `${formatBytes(k.speed)}/s`].filter(Boolean).join(" · ");
            row.eta.textContent = k.idle ? t("dlStalled", formatEta(k.idle / 1000)) : k.eta == null ? "" : t("dlLeft", formatEta(k.eta));
        }
        for (const [id, s] of shown) {
            if (now - s.at < LINGER_MS) continue;
            s.row.el.remove();
            shown.delete(id);
        }
        return kinds;
    };
    const clear = () => {
        track = downloadTracker();
        shown.clear();
        root.replaceChildren();
    };
    return {render, clear};
}
