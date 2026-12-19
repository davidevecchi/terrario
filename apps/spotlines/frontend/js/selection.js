import { detailState, selectionState } from './state.js';
import { map, setData, lineFeature, LINE_OUTLINE_LAYERS, LINE_COLOR_LAYERS } from './map.js';
import { entry, lineColor } from './lines.js';
import { showReach, hideReach, reachCenter } from './reach.js';
import { runCustomPairAnalysis } from './draw-line.js';
import { DIM_ALPHA } from './constants.js';

function _anchorLabel(letter, color) {
    const el = document.createElement('div');
    el.style.cursor = 'grab';
    el.innerHTML = `<div style="display:flex;flex-direction:column;align-items:center;width:20px">
  <div style="
    width:20px;height:20px;border-radius:50%;
    background:rgba(240, 238, 227,0.97);
    border:2px solid ${color};
    box-shadow:0 2px 8px rgba(0,0,0,0.18);
    display:flex;align-items:center;justify-content:center;
    font-size:12px;font-weight:600;
    color:${color};line-height:1;
  ">${letter}</div>
  <div style="height:3px;"></div>
  <div style="
    width:8px;height:8px;border-radius:50%;
    background:#fff;
    border:2px solid ${color};
    box-shadow:0 1px 3px rgba(0,0,0,0.2);
  "></div>
</div>`;
    return el;
}

export function _dimOthers(ref) {
    // Dim every line, then redraw the selected one on top at full opacity.
    for (const id of LINE_OUTLINE_LAYERS) map.setPaintProperty(id, 'line-opacity', DIM_ALPHA);
    for (const id of LINE_COLOR_LAYERS) map.setPaintProperty(id, 'line-opacity', DIM_ALPHA);
    const e = entry(ref);
    const f = e.feature;
    const color = e.pair ? e.pair.color : lineColor(e);
    selectionState.selectedRef = ref;
    // A finder line is drawn as its own ribbon (anchors.js, lines-3d.js), not as a selected line.
    if (e.pair) {
        selectionState.pair = e.pair;
        map.fire('spotlines.pairselect');
    } else setData('selected', [{...f, properties: {color}}]);

    // A / B labels at the anchor endpoints (a finder line: its ribbon's ends), coloured as the line
    const labelColor = !e.pair && f.properties.los_blocked ? '#ef4444' : color;
    const coords = e.pair ? e.pair.coords : f.geometry && f.geometry.coordinates;
    if (coords && coords.length >= 2) {
        // The label's dot (4 px above its bottom edge) sits on the anchor.
        // Click: reach hue around it. Drag: hue around the other end, then the
        // line is analysed again at the new position (as a custom line).
        const ends = [coords[0], coords[1]];
        const marker = (letter, i) => {
            const m = new maplibregl.Marker({element: _anchorLabel(letter, labelColor), anchor: 'bottom', offset: [0, 4], draggable: true})
                .setLngLat(ends[i]).addTo(map);
            const here = () => m.getLngLat().toArray();
            let dragged = false;
            m.getElement().addEventListener('click', (ev) => {
                ev.stopPropagation();  // not a click on the line below
                if (dragged) return void (dragged = false);
                const c = reachCenter();
                if (c && c[0] === here()[0] && c[1] === here()[1]) hideReach();
                else showReach(here());
            });
            m.on('dragstart', () => {
                dragged = true;
                showReach(ends[1 - i]);
            });
            m.on('drag', () => {
                ends[i] = here();
                setData('selected', [lineFeature(ends, {color})]);
            });
            m.on('dragend', () => {
                hideReach();
                setData('draft', [lineFeature(ends, {role: 'pending'})]);
                runCustomPairAnalysis(ends[0], ends[1], ref);
            });
            return m;
        };
        selectionState.anchorLabelA = marker('A', 0);
        selectionState.anchorLabelB = marker('B', 1);
    }
}

export function _restoreAll() {
    for (const id of LINE_OUTLINE_LAYERS) map.setPaintProperty(id, 'line-opacity', 1);
    for (const id of LINE_COLOR_LAYERS) map.setPaintProperty(id, 'line-opacity', 0.9);
    setData('selected', []);
    hideReach();
    selectionState.anchorLabelA?.remove();
    selectionState.anchorLabelB?.remove();
    selectionState.anchorLabelA = selectionState.anchorLabelB = null;
    selectionState.selectedRef = null;
    if (selectionState.pair) {
        selectionState.pair = null;
        map.fire('spotlines.pairselect');
    }
}

export function focusLine() {
    if (!detailState.currentDetailCoords) return;
    const [a, b] = detailState.currentDetailCoords;
    map.fitBounds(new maplibregl.LngLatBounds(a, a).extend(b), {padding: 60, maxZoom: 18});
}

export function copyCoords(text, btn) {
    navigator.clipboard.writeText(text).then(() => {
        btn.textContent = '✓';
        setTimeout(() => {
            btn.textContent = 'Copy';
        }, 1400);
    }).catch(() => {
    });
}
