// ---- The left panel's flow: rule chips and the results list ----
//
// The panel follows the task (status.js setStep): Rules -> Searching -> Results
// -> Line. After a search the rules fold into chips: a chip opens the rules at its
// field ("Edit": all of them), and "Back" returns to where they were opened from.
// Results lists the lines on the map: Park line, the search results; Highline,
// the anchor lines found so far (the whole area, whatever the zoom); both, the lines added by hand. A
// click opens the line in the Line step.
import { map } from './map.js';
import { currentStep, setStep, stepBeforeLine } from './status.js';
import { allEntries, lineColor } from './lines.js';
import { showDetail } from './detail.js';
import { viewPairs, openPair, KIND_LABEL, scoreColor } from './anchors.js';
import { _escXml as esc } from './corridor.js';
import { lengthRange } from './length.js';

const panel = document.getElementById('panel-filters');
const $ = (id) => document.getElementById(id);
const tab = () => panel.dataset.tab;
const LIST_MAX = 40;

// The chips, in the rules' order: Line, Anchors, Rig. [field id, text (null: no chip), tabs, group]
// (The scan settings need no chip: the Where card shows them in every step.)
const CHIPS = [
    ['lenMin', () => lengthRange.get().join('–') + ' m', 'high park', 'line'],
    ['maxSlope', v => `tilt ≤ ${v}°`, 'high park', 'line'],
    ['water', v => v === 'any' ? null : `water: ${v}`, 'park', 'line'],
    ['linePreset', () => `${$('linePreset').selectedOptions[0].text} · ${$('walkerKg').value} kg`, 'high park', 'rig'],
];
function ruleChips() {
    let html = '', last = null;
    for (const [id, text, tabs, group] of CHIPS) {
        const t = tabs.includes(tab()) && text($(id).value);
        if (!t) continue;
        if (last && group !== last) html += '<i class="chip-sep"></i>';
        last = group;
        const label = id === 'linePreset' ? 'the rig' : id === 'lenMin' ? 'the length' : $(id).closest('.section-row > div, .gonio-field').querySelector('.field-label').firstChild.textContent;
        html += `<button type="button" class="chip" data-edit="${id}" title="Edit ${esc(label)}">${esc(t)}</button>`;
    }
    $('ruleChips').innerHTML = html;
}

// Open the rules (at one field: its sections unfold, it gets the focus and a short glow).
let editFrom = null;  // the step the rules were opened from
function editRules(id) {
    const from = currentStep();
    if (from !== 'rules') editFrom = from === 'line' ? stepBeforeLine() : from;
    setStep('rules');
    if (!id) return;
    const el = $(id), field = el.closest('.section-row > div, .gonio-field') ?? el.parentElement;
    for (let d = el.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
    const target = el.hidden ? field.querySelector('.seg button[aria-checked="true"], [role="slider"]') : el;
    field.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    target?.focus({preventScroll: true});
    target?.select?.();
    field.classList.remove('flash');
    void field.offsetWidth;  // restart the animation
    field.classList.add('flash');
}
$('ruleChips').addEventListener('click', (e) => {
    const c = e.target.closest('.chip');
    if (c) editRules(c.dataset.edit);
});
$('ruleEdit').addEventListener('click', () => editRules());
$('rulesBack').addEventListener('click', () => setStep(editFrom));

function item(color, title, sub, score, attrs) {
    return `<button type="button" class="res-item" ${attrs}><i style="background:${color}"></i>`
        + `<span><b>${title}</b><small>${sub}</small></span><span class="sc">${score}</span></button>`;
}

function renderList() {
    if (currentStep() !== 'results') return;
    const high = tab() === 'high';
    const rows = [];
    for (const [ref, e] of allEntries()) {
        if ((high && !e.custom) || e.pair) continue;  // Park line results: the other tab; an open finder line: its ribbon
        const p = e.feature.properties;
        rows.push({key: e.custom ? 2 : p.distance_m / 1e4, html: item(lineColor(e), `${p.distance_m} m`
            + (p.slope_deg != null ? ` · ${p.slope_deg}°` : ''), e.custom ? 'By hand' : 'OSM anchors', '', `data-ref="${ref}"`)});
    }
    const pairs = high ? viewPairs() : [];
    pairs.forEach(({p}, i) => rows.push({key: p.score, html: item(scoreColor(p.score), `${p.length_m} m · ${p.angle_deg}°`,
        `${KIND_LABEL[p.type_a] ?? esc(p.type_a)} ↔ ${KIND_LABEL[p.type_b] ?? esc(p.type_b)}`, p.score, `data-pair="${i}"`)}));
    rows.sort((a, b) => b.key - a.key);
    const custom = allEntries().filter(([, e]) => e.custom && !e.pair).length;
    $('resCount').textContent = high
        ? `${pairs.length} line${pairs.length !== 1 ? 's' : ''} found`
        : `${rows.length - custom} line${rows.length - custom !== 1 ? 's' : ''}`;
    $('resList').innerHTML = rows.slice(0, LIST_MAX).map(r => r.html).join('')
        + (rows.length > LIST_MAX ? `<div class="res-more">+ ${rows.length - LIST_MAX} more on the map</div>` : '');
}

$('resList').addEventListener('click', (e) => {
    const b = e.target.closest('.res-item');
    if (!b) return;
    if (b.dataset.ref != null) {
        const f = allEntries().find(([ref]) => String(ref) === b.dataset.ref)?.[1].feature;
        if (f) showDetail(f.properties, f.geometry.coordinates, Number(b.dataset.ref));
    } else {
        openPair(Number(b.dataset.pair));
    }
});

// The Line step: the Rig section moves under the line's chart, open, as "Rig this line" (its
// changes re-rig the open line at once: controls.js -> refreshRig); back to the rules after.
const rig = $('rigSec'), rigHome = rig.nextElementSibling;
panel.addEventListener('stepchange', (e) => {
    const line = e.detail === 'line';
    if (line && rig.previousElementSibling !== $('detail-content')) {
        $('detail-content').after(rig);
        rig.querySelector('details').open = true;
    } else if (!line && rig.nextElementSibling !== rigHome) rigHome.before(rig);
    rig.querySelector('.sum-title').textContent = line ? 'Rig this line' : 'Rig';
});
panel.addEventListener('stepchange', (e) => {
    if (e.detail !== 'rules') editFrom = null;
    $('rulesBack').hidden = !(e.detail === 'rules' && editFrom);
    $('rulesBackLabel').textContent = editFrom === 'run' ? 'Back to the search' : 'Back to results';
    if (e.detail !== 'rules') ruleChips();
    renderList();
});
map.on('spotlines.setdata', (e) => { if (['lines', 'anchor-pairs'].includes(e.sourceId)) renderList(); });
// A new tab: its own rules and area, so the panel starts again at the rules.
panel.addEventListener('tabchange', () => { editFrom = null; setStep('rules'); });
setStep('rules');
