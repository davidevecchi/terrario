import { detailState, selectionState, drawLineState, searchState } from './state.js';
import { setStep, currentStep, stepBeforeLine } from './status.js';
import { map, setData, pointFeature, hideTip, mapLayersReady } from './map.js';
import { elevSvg, elevProfileSvgCompact, _smoothElevs, _svgDims } from './elev-profile.js';
import { _updateCatenaryAt, lineQuery } from './catenary-ui.js';
import {
    _PLACE_CATS, featureLabel, _escXml,
    featuresAtT, kindLabel, computeBearing, cardinal, compassSvg,
    anchorIcon, buildCorridorFeatureList
} from './corridor.js';
import { _dimOthers, _restoreAll } from './selection.js';
import { isTerrainActive } from '../engine/js/map.js';
import { pickSelected3d, pickLine3d, pickPair3d } from './lines-3d.js';

// "↗4.2°" rising A→B, "↘" falling, "→" flat; '' without a slope.
function _slopeTxt(p) {
    if (p.slope_deg == null) return '';
    const rise = (p.elev_b != null && p.elev_a != null) ? (p.elev_b - p.elev_a) : 0;
    return (rise > 0.5 ? '↗' : rise < -0.5 ? '↘' : '→') + p.slope_deg + '°';
}

// Line height at each anchor: ground + the backend's rig height (0 when unknown).
const _lineEnds = p => [p.elev_a, p.elev_b].map((e, i) => e == null ? null : e + ((i ? p.rig_b_m : p.rig_a_m) ?? 0));

export function buildTooltip(p) {
    const sdeg = p.slope_deg != null ? ` <span style="font-size:10px;font-weight:400;color:#78716c">${_slopeTxt(p)}</span>` : '';
    const svg = elevProfileSvgCompact(p.terrain_elevs, ..._lineEnds(p));
    return `<div class="tip-dist">${p.distance_m} m${sdeg}</div>${svg ? svg : ''}`;
}

export function buildSelectedTooltip(p, t) {
    const distFromA = Math.round(p.distance_m * t);
    const total = Math.round(p.distance_m);
    const distPart = `${distFromA}m <span style="font-weight:400">/ ${total}m</span>`;
    const at = featuresAtT(p.corridor_features, t);
    const terrainPart = at.length
        ? `<span class="data-note" style="color:#78716c">&ensp;${_escXml(featureLabel(at[0]))}</span>`
        : '';
    return `<div class="tip-dist">${distPart}${terrainPart}</div>`;
}

function _updateElevMarker(lat, lon) {
    setData('cursor', [pointFeature([lon, lat])]);
}

function _removeElevMarker() {
    setData('cursor', []);
}

function _updateElevCursorAt(t, tooltipClientX, tooltipClientY) {
    if (!detailState.svgCursorState || !detailState.currentPair) return;
    detailState.lastCatT = t;
    _updateCatenaryAt(t);
    const {cursorG, cLine, cDot, padLeft, innerW, padTop, innerH, minElev, maxElev, n, smoothed} = detailState.svgCursorState;
    const elevRange = maxElev - minElev;
    const {p} = detailState.currentPair;
    const cx = (padLeft + t * innerW).toFixed(2);
    cursorG.removeAttribute('display');
    cLine.setAttribute('x1', cx);
    cLine.setAttribute('x2', cx);

    const fi = t * (n - 1);
    const lo = Math.floor(fi), hi = Math.min(lo + 1, n - 1);
    const frac = fi - lo;
    const eL = (smoothed || [])[lo], eH = (smoothed || [])[hi];
    const elev = (eL != null && eH != null) ? eL + frac * (eH - eL) : (eL ?? eH);

    if (elev != null && elevRange > 0) {
        const cy = (padTop + innerH - ((elev - minElev) / elevRange) * innerH).toFixed(2);
        cDot.setAttribute('cx', cx);
        cDot.setAttribute('cy', cy);
        cDot.removeAttribute('display');
    } else {
        cDot.setAttribute('display', 'none');
    }

    const tip = document.getElementById('elev-tip');
    tip.innerHTML = buildSelectedTooltip(p, t);

    if (tooltipClientX != null) {
        const tipW = tip.offsetWidth || 170;
        tip.style.display = 'block';
        tip.style.left = (tooltipClientX + tipW > window.innerWidth ? tooltipClientX - tipW - 8 : tooltipClientX + 10) + 'px';
        tip.style.top = (tooltipClientY - 40) + 'px';
    } else {
        tip.style.display = 'none';
    }
}

function _hideCursor() {
    if (detailState.svgCursorState) detailState.svgCursorState.cursorG.setAttribute('display', 'none');
    document.getElementById('elev-tip').style.display = 'none';
    _removeElevMarker();
}

const _MAP_HOVER_PX = 12; // pixel snap distance

// Fraction along the flat (draped) line under a screen point, or null if farther than _MAP_HOVER_PX.
function _flatHoverT(pM, [[lonA, latA], [lonB, latB]]) {
    const pA = map.project([lonA, latA]);
    const pB = map.project([lonB, latB]);
    const dx = pB.x - pA.x, dy = pB.y - pA.y;
    const len2 = dx * dx + dy * dy;
    const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((pM.x - pA.x) * dx + (pM.y - pA.y) * dy) / len2));
    return Math.hypot(pM.x - pA.x - t * dx, pM.y - pA.y - t * dy) > _MAP_HOVER_PX ? null : t;
}

function _onMapHover(e) {
    if (!detailState.svgCursorState || !detailState.currentPair) return;
    const {coords} = detailState.currentPair;
    if (!coords || coords.length < 2) return;
    const [[lonA, latA], [lonB, latB]] = coords;
    const t = isTerrainActive() ? pickSelected3d(e.point) : _flatHoverT(e.point, coords);
    if (t == null) {
        _hideCursor();
        return;
    }

    hideTip();  // #elev-tip (positioned at the cursor) shows the distance along the line instead
    _updateElevCursorAt(t, e.originalEvent.clientX, e.originalEvent.clientY);
    _updateElevMarker(latA + t * (latB - latA), lonA + t * (lonB - lonA));
}

export function _attachElevHover() {
    detailState.svgCursorState = null;
    if (!detailState.currentPair) return;
    const {coords} = detailState.currentPair;
    const svg = document.querySelector('#detail-content svg[data-elev]');
    if (!svg) return;

    const {padLeft, innerW, padTop, innerH, minElev, maxElev} = _svgDims(svg);
    const n = +svg.dataset.n;

    const cursorG = svg.querySelector('.elev-cursor');
    const cLine = svg.querySelector('.elev-cursor-line');
    const cDot = svg.querySelector('.elev-cursor-dot');
    const overlay = svg.querySelector('.elev-overlay');
    if (!overlay) return;

    const {p} = detailState.currentPair;
    const smoothed = _smoothElevs(p.terrain_profile || p.terrain_elevs || []);
    detailState.svgCursorState = {cursorG, cLine, cDot, padLeft, innerW, padTop, innerH, minElev, maxElev, n, smoothed};

    overlay.addEventListener('mousemove', e => {
        const svgPt = svg.createSVGPoint();
        svgPt.x = e.clientX;
        svgPt.y = e.clientY;
        const pt = svgPt.matrixTransform(svg.getScreenCTM().inverse());
        const t = Math.max(0, Math.min(1, (pt.x - padLeft) / innerW));
        _updateElevCursorAt(t, e.clientX, e.clientY);
        if (coords && coords.length >= 2) {
            const [[lonA, latA], [lonB, latB]] = coords;
            _updateElevMarker(latA + t * (latB - latA), lonA + t * (lonB - lonA));
        }
    });

    overlay.addEventListener('mouseleave', _hideCursor);
}

function _showDetailWrap() {
    setStep('line');
}

function _hideDetailWrap() {
    if (currentStep() === 'line') setStep(stepBeforeLine());
}

export function buildDetailHtml(p, coords) {
    // ── Coords-dependent data ────────────────────────────────────────────────
    let deg = null, copyA = '', copyB = '';
    if (coords && coords.length >= 2) {
        const [[lonA, latA], [lonB, latB]] = coords;
        deg = computeBearing(lonA, latA, lonB, latB);
        copyA = `<button class="copy-btn" onclick="copyCoords('${latA.toFixed(6)},${lonA.toFixed(6)}',this)">Copy</button>`;
        copyB = `<button class="copy-btn" onclick="copyCoords('${latB.toFixed(6)},${lonB.toFixed(6)}',this)">Copy</button>`;
    }

    // ── Slope direction ──────────────────────────────────────────────────────
    const slopeTxt = p.slope_deg != null ? ` <span class="slope-suf">${_slopeTxt(p)}</span>` : '';

    // ── Anchor summary line ──────────────────────────────────────────────────
    const iconA = anchorIcon(p.anchor_a_kind, p.anchor_a_tags);
    const iconB = anchorIcon(p.anchor_b_kind, p.anchor_b_tags);
    const elevA = p.elev_a != null ? `<span class="anc-elev">${Math.round(p.elev_a)} m</span>` : '';
    const elevB = p.elev_b != null ? `<span class="anc-elev">${Math.round(p.elev_b)} m</span>` : '';
    const compassBtn = deg != null
        ? `<button class="compass-btn" onclick="focusLine()" title="Focus · ${Math.round(deg)}° ${cardinal(deg)}">${compassSvg(deg)}</button>`
        : '';
    const waterBadge = p.over_water ? `<div style="margin-bottom:5px">${'<span class="water-tag">Water crossing</span>'}</div>` : '';
    const block = _blockLabel(p);
    const blockedBadge = block
        ? `<div style="margin-bottom:5px"><span style="display:inline-block;background:#fee2e2;color:#991b1b;border:1px solid #fecaca;border-radius:3px;padding:1px 7px;font-size:11px;font-weight:600">⚠ ${block}</span></div>`
        : (p.custom_pair ? `<div style="margin-bottom:5px"><span style="display:inline-block;background:#d1fae5;color:#065f46;border:1px solid #a7f3d0;border-radius:3px;padding:1px 7px;font-size:11px;font-weight:600">✓ Clear</span></div>` : '');

    const rigRow = p.rig_a_m != null
        ? `<div class="rig-row${p.rig_ok === false ? ' bad' : ''}">Rig A ${p.rig_a_m} m · B ${p.rig_b_m} m · clearance ${p.clearance_m} m · peak anchor ${(p.anchor_load_n / 1000).toFixed(1)} kN${p.high_frac != null ? ` · ${Math.round(p.high_frac * 100)}% high` : ''}</div>`
        : '';
    const isaRow = p.isa_ok != null
        ? `<div class="rig-row${p.isa_ok ? '' : ' bad'}">ISA: needs ${p.isa_need_m} m free under the line · has ${p.isa_free_m} m ${p.isa_surface === 'dsm' ? '(tree tops)' : '(ground only: no DSM here)'}${p.isa_fail_m && (p.isa_fail_m[0] || p.isa_fail_m[1]) ? ` · fails ${p.isa_fail_m.join(' / ')} m at the ends` : ''}</div>`
            + (p.isa_std_ok === false ? `<div class="rig-row bad">⚠ Not ISA: the ISA's 2 (leash + sag), 1.5 m leash, needs ${p.isa_std_need_m} m</div>` : '')
        : '';
    const summaryLine = `<div class="anchor-summary-line">
      <i class="anc-icon material-symbols-rounded">${iconA}</i>
      ${elevA}
      <div class="line-spine"><span class="metrics-pill">${p.distance_m} m${slopeTxt}</span></div>
      ${elevB}
      <i class="anc-icon material-symbols-rounded">${iconB}</i>
      ${compassBtn}
    </div>`;

    // ── Anchor tag rows (always open) ────────────────────────────────────────
    const _tagRow = (label, id, kind, tags, copyBtn) => {
        tags = tags || {};
        const parts = [];
        const addT = (key, ...names) => {
            for (const n of names) if (tags[n]) {
                parts.push(`<span class="tag-key">${key}</span> ${_escXml(tags[n])}`);
                return;
            }
        };
        addT('Species', 'species', 'species:en');
        addT('Name', 'name');
        addT('Circ', 'circumference');
        addT('Height', 'height');
        const kindStr = kindLabel(kind);
        const tagsHtml = parts.length
            ? `<span class="at-tags"><b>${kindStr}</b><span style="color:rgba(58, 50, 41,0.4)"> · </span>${parts.join('<span style="color:rgba(58, 50, 41,0.4)"> · </span>')}</span>`
            : `<span class="at-tags"><b>${kindStr || '—'}</b></span>`;
        const osmLink = id > 0
            ? `<a href="https://www.openstreetmap.org/node/${id}" target="_blank">OSM↗</a>`
            : '';
        return `<div class="anchor-tag-row">
        <span class="at-label">${label}</span>
        ${tagsHtml}
        <div class="at-actions">${copyBtn || ''}${osmLink}</div>
      </div>`;
    };

    const anchorTagsSection = `<div class="anchor-tags">
      ${_tagRow('A', p.anchor_a_id, p.anchor_a_kind, p.anchor_a_tags, copyA)}
      ${_tagRow('B', p.anchor_b_id, p.anchor_b_kind, p.anchor_b_tags, copyB)}
    </div>`;

    // ── Corridor features (unchanged) ────────────────────────────────────────
    const feats = p.corridor_features || [];
    const corridorFeats = feats.filter(f => !_PLACE_CATS.has(f.category));
    const placeFeats = feats.filter(f => _PLACE_CATS.has(f.category));
    const _collapseCard = (title, list, open) => {
        if (!list.length) return '';
        const openAttr = open ? ' open' : '';
        return `<details${openAttr} style="margin-top:8px;border-top:1px solid rgba(190, 182, 130,0.15);padding-top:7px">` +
            `<summary style="font-size:12px;color:#a8a29e;margin-bottom:4px;cursor:pointer;list-style:none;-webkit-appearance:none">` +
            `<i class="sl-chev">›</i>` + title + `</summary>` +
            buildCorridorFeatureList(list) + `</details>`;
    };
    const corridorSection = _collapseCard('In Corridor', corridorFeats, true) +
        _collapseCard('Places', placeFeats, false);

    return `<div class="sl-detail">
    ${blockedBadge}${waterBadge}${summaryLine}
    ${anchorTagsSection}
    ${rigRow}
    ${p.dem_lowres ? '<div class="rig-row data-note">⚠ No LiDAR here: heights and clearance come from a coarser DEM</div>' : ''}
    ${elevSvg(p.terrain_profile || p.terrain_elevs, ..._lineEnds(p), p.corridor_features, p.distance_m, undefined, undefined,
        p.isa_need_m != null && p.isa_allow_m != null ? {mid: p.isa_need_mid_m ?? p.isa_need_m, end: p.isa_need_end_m, allow: p.isa_allow_m} : null)}
    ${corridorSection}
  </div>`;
}

function _mapHover(on) {
    const f = on ? 'on' : 'off';
    map[f]('mousemove', _onMapHover);
    map[f]('mouseout', _hideCursor);
}

// The line carries only 10 ground samples; fetch the high-res profile once,
// then redraw the chart if the same line is still shown.
async function _loadProfile(p, [[lonA, latA], [lonB, latB]]) {
    const qs = new URLSearchParams({lat_a: latA, lon_a: lonA, lat_b: latB, lon_b: lonB});
    const r = await fetch('/profile?' + qs).then(r => r.ok ? r.json() : null).catch(() => null);
    if (!r?.elevs?.some(e => e != null)) return;
    p.terrain_profile = r.elevs;
    if (detailState.currentPair?.p === p) _redraw(p);
}

// Re-render the open panel's content after p changed (same line still shown).
function _redraw(p) {
    document.getElementById('detail-content').innerHTML = buildDetailHtml(p, detailState.currentPair.coords);
    _attachElevHover();
    detailState.catState = null;  // new SVG: redraw the walker locus as well
    _updateCatenaryAt(detailState.lastCatT);
}

// Why the line can't be used, or null: blocked by OSM/landuse, or the rig fails.
function _blockLabel(p) {
    if (p.los_blocked || p.blocked_by_landuse) return 'Blocked';
    if (p.isa_ok === false) return 'Not enough free height (2 × leash + 1.2 × sag)';
    if (p.rig_ok === false) return 'Too low';  // the only rig limit left: clearance (no load limit)
    return null;
}

// Line inputs changed: re-rig the open line (a search re-filters every line).
let _rigTimer = null;
export function refreshRig() {
    clearTimeout(_rigTimer);
    _rigTimer = setTimeout(async () => {
        const cur = detailState.currentPair;
        if (!cur?.coords) return;
        const [[lonA, latA], [lonB, latB]] = cur.coords;
        const qs = new URLSearchParams({lat_a: latA, lon_a: lonA, lat_b: latB, lon_b: lonB, ...lineQuery()});
        const [r, isa] = await Promise.all([_get('/rig?' + qs), _fetchIsa(cur, qs)]);
        if ((!r && !isa) || detailState.currentPair !== cur) return;
        Object.assign(cur.p, r, isa);
        _redraw(cur.p);
    }, 300);
}

const _get = (url) => fetch(url).then(r => r.ok ? r.json() : null).catch(() => null);

// Highline: the open line's ISA verdict (tree tops included). The selected line stays whatever it says;
// a search drops the failing lines. A finder line's anchors are at z + h (else the server rigs it on the ground).
function _fetchIsa(cur, qs) {
    if (!_highTab()) return null;
    const {p, coords: [[lonA, latA], [lonB, latB]]} = cur;
    const q = new URLSearchParams(qs ?? {lat_a: latA, lon_a: lonA, lat_b: latB, lon_b: lonB, ...lineQuery()});
    q.set('fail_m', document.getElementById('failM').value || 0);  // the fall test may fail on this many m of the line, at the ends
    const drop = document.getElementById('maxDropM').value;
    if (drop !== '') q.set('max_drop_m', drop);
    if (p.z_a != null && p.h_a != null && p.z_b != null && p.h_b != null) {
        q.set('top_a_m', p.z_a + p.h_a);
        q.set('top_b_m', p.z_b + p.h_b);
    }
    return _get('/isa?' + q);
}

const _highTab = () => document.getElementById('panel-filters').dataset.tab === 'high';

function _render(p, coords) {
    if (!p.terrain_profile && coords?.length >= 2) _loadProfile(p, coords);
    document.getElementById('detail-content').innerHTML = buildDetailHtml(p, coords);
    _showDetailWrap();
    _attachElevHover();
    _updateCatenaryAt(0.5);
    _mapHover(true);
}

// ref: the line's key in lines.js's registry.
export function showDetail(p, coords, ref) {
    // The same line again after Back: just show it
    if (detailState.collapsedPair && detailState.collapsedPair.p === p) {
        detailState.collapsedPair = null;
        if (ref != null) _dimOthers(ref);
        _showDetailWrap();
        _mapHover(true);
        return;
    }
    detailState.collapsedPair = null;
    if (selectionState.selectedRef != null) _restoreAll();
    _mapHover(false);
    detailState.currentDetailCoords = coords || null;
    detailState.currentPair = {p, coords: coords || null};
    if (ref != null) _dimOthers(ref);
    detailState.catState = null;
    detailState.lastCatT = 0.5;
    _render(p, coords);
    if (_highTab() && p.isa_ok == null && coords?.length >= 2) {  // the line's ISA verdict
        const cur = detailState.currentPair;
        _fetchIsa(cur).then(isa => { if (isa && detailState.currentPair === cur) { Object.assign(p, isa); _redraw(p); } });
    }
}

// Back (the Line step's back link): deselects the line, the panel returns to the step before.
export function backFromLine() {
    _mapHover(false);
    detailState.collapsedPair = detailState.currentPair;  // the same line again: no new render
    _restoreAll();
    _removeElevMarker();
    document.getElementById('elev-tip').style.display = 'none';
    _hideDetailWrap();
}

// A map click on no line closes the open line, as Back. A click on a line opens that one instead
// (lines.js, anchors.js); the A / B labels stop their clicks (selection.js).
mapLayersReady.then(() => map.on('click', (e) => {
    if (selectionState.selectedRef == null || drawLineState.active || searchState.areaMode) return;
    const layers = ['lines-hit', 'anchor-pairs'].filter(id => map.getLayer(id));
    if (map.queryRenderedFeatures(e.point, {layers}).length) return;
    if (pickLine3d(e.point) != null || pickPair3d(e.point) != null || pickSelected3d(e.point) != null) return;
    backFromLine();
}));

export function closeDetail() {
    _mapHover(false);
    _restoreAll();
    detailState.collapsedPair = null;
    detailState.currentDetailCoords = null;
    detailState.currentPair = null;
    detailState.svgCursorState = null;
    detailState.catState = null;
    _removeElevMarker();
    document.getElementById('elev-tip').style.display = 'none';
    _hideDetailWrap();
    document.getElementById('detail-content').innerHTML = '';
}
