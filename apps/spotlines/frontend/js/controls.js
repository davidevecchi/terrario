import { detailState } from './state.js';
import { _updateCatenaryAt } from './catenary-ui.js';
import { refreshRig } from './detail.js';
import { lengthRange, MAX } from './length.js';
import { LINE_PRESETS, GRAVITY } from './constants.js';
import { setModeColor } from './map.js';

const divider = ' · ';
const panel = document.getElementById('panel-filters');

// Park line / Highline: highline-only controls carry data-only="high" (CSS hides them),
// the mode colour (--mode, CSS) follows the tab, and the search sends the Anchors
// section's Drop as min_height_m in Highline mode. Each tab keeps its own length,
// corridor, backup and pre-tension; the defaults below are for a tab's first visit.
// The page opens on the tab in index.html (Highline), with its defaults.
const TAB_FIELDS = ['clearanceM', 'backupPreset', 'preTension'];
const TAB_DEFAULTS = {
    park: {length: [15, 40], clearanceM: 2, backupPreset: 'none', preTension: 8},
    high: {length: [30, 300], clearanceM: 10, backupPreset: 'same', preTension: 3},  // highlines: a softer rig
};
const MODE_COLOR = {park: '#759299', high: '#c65f8d'};  // --teal, --pink
const MAX_M = {park: 400, high: MAX};                    // longest line on each tab
const tabValues = {};
export const currentTab = () => panel.dataset.tab;
export function setTab(tab) {
    const prev = panel.dataset.tab;
    if (prev === tab) return;
    tabValues[prev] = {length: lengthRange.get()};
    for (const id of TAB_FIELDS) tabValues[prev][id] = document.getElementById(id).value;
    panel.dataset.tab = tab;
    lengthRange.setMax(MAX_M[tab]);
    applyTabValues(tabValues[tab] ?? TAB_DEFAULTS[tab]);
    panel.querySelectorAll('.mode-tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab));
    setModeColor(MODE_COLOR[tab]);
    const anchors = document.getElementById('anchorsOn');
    if (tab !== 'high' && anchors.checked) {  // the Anchors section is hidden: take its layers off the map
        anchors.checked = false;
        anchors.dispatchEvent(new Event('change'));
    }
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
lengthRange.setMax(MAX_M[panel.dataset.tab]);
applyTabValues(TAB_DEFAULTS[panel.dataset.tab]);  // the opening tab's defaults
setModeColor(MODE_COLOR[panel.dataset.tab]);

export function updateLineHint() {
    const preset = document.getElementById('linePreset');
    const tension = document.getElementById('preTension');
    const walker = document.getElementById('walkerKg');
    const hint = document.getElementById('line-hint');
    if (!hint) return;
    const label = preset.options[preset.selectedIndex].text;
    const backup = document.getElementById('backupPreset').value !== 'none' ? ' + backup' : '';
    hint.textContent = `${label}${backup}${divider}${tension.value} kN${divider}${walker.value} kg`;
}

// Preset dropdown handler
export function onLinePresetChange() {
    const preset = document.getElementById('linePreset').value;
    const isCustom = preset === 'custom';
    document.querySelectorAll('.line-custom input').forEach(input => {
        input.disabled = !isCustom;
    });
    if (!isCustom) {
        const p = LINE_PRESETS[preset] || LINE_PRESETS.tubular25;
        document.getElementById('lineEA').value = +(p.EA / 1000).toFixed(1);
        document.getElementById('lineW').value  = +(p.w * 1000 / GRAVITY).toFixed(1);
    }
    detailState.catState = null;
    _updateCatenaryAt(detailState.lastCatT);
    updateLineHint();
    refreshRig();
}

// Re-draw on any line/load param change
['preTension', 'walkerKg', 'lineEA', 'lineW', 'backupPreset'].forEach(id => {
    document.getElementById(id)?.addEventListener('input', () => {
        detailState.catState = null;
        _updateCatenaryAt(detailState.lastCatT);
        if (id === 'preTension' || id === 'backupPreset') updateLineHint();
        refreshRig();
    });
});
// Rig limits: no live curve change, but the open line's rig/badge follow them.
['maxRig', 'minClear', 'maxLoad', 'bounce'].forEach(id => document.getElementById(id)?.addEventListener('input', refreshRig));

export function updateFiltersHint() {
    const hint = document.getElementById('filters-hint');
    if (!hint) return;
    const vals = lengthRange.get();
    const minM = Math.round(vals[0]);
    const maxM = Math.round(vals[1]);
    const slope = document.getElementById('maxSlope').value;
    const clr = document.getElementById('clearanceM').value;
    const water = document.getElementById('water').value;
    const waterTxt = water === 'only' ? `${divider}water only` : water === 'exclude' ? `${divider}no water` : '';
    hint.textContent = `${minM}–${maxM} m${divider}≤ ${slope}°${divider}←${clr} m→${waterTxt}`;
}

// Keep filters hint up-to-date whenever values change
lengthRange.on('update', updateFiltersHint);
['maxSlope', 'clearanceM', 'water'].forEach(id => {
    document.getElementById(id)?.addEventListener('input', updateFiltersHint);
    document.getElementById(id)?.addEventListener('change', updateFiltersHint);
});
