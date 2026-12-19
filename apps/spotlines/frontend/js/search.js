import { searchState, detailState } from './state.js';
import { setStatus, setLoading, streamJob, setStep, searchProgress } from './status.js';
import { closeDetail } from './detail.js';
import { lengthRange } from './length.js';
import { _updateColorScale } from './draw-line.js';
import { setResults } from './lines.js';
import { lineQuery } from './catenary-ui.js';
import { currentTab } from './controls.js';
import { searchAnchors } from './anchors.js';

// Point in a closed [lon, lat] ring (even-odd rule).
function inRing([x, y], ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 2; i < ring.length - 1; j = i++) {
        const [xi, yi] = ring[i], [xj, yj] = ring[j];
        if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
}

// /spots searches the area's box: keep the lines with both ends inside the area's ring.
export function renderResults(geojson) {
    detailState.currentDetailCoords = null;
    const a = searchState.currentArea;
    const clip = !!a;  // every shape: View and Box are rounded, View in 3D a trapezoid
    const kept = clip ? geojson.features.filter(f => f.geometry.coordinates.every(pt => inRing(pt, a.ring))) : geojson.features;
    setResults(kept);
    return kept.length;
}

export async function doSearch() {
    if (!searchState.currentBbox) {
        setStatus('Draw an area first');
        return;
    }
    // Highline: the anchor finder (heatmap, anchors, lines) inside the area
    if (currentTab() === 'high') return searchAnchors(searchState.currentArea);

    const vals = lengthRange.get();
    const minM = parseFloat(vals[0]);
    const maxM = parseFloat(vals[1]);
    const water = document.getElementById('water').value;
    const maxSlope = parseFloat(document.getElementById('maxSlope').value);
    const clearanceM = (parseFloat(document.getElementById('clearanceM').value) || 0) / 2;
    const {south, west, north, east} = searchState.currentBbox;

    setLoading(true);
    searchProgress(0, 'Searching…');
    closeDetail();
    setResults([]);
    setStep('run');

    try {
        const qs = new URLSearchParams({
            south,
            west,
            north,
            east,
            min_m: minM,
            max_m: maxM,
            water,
            max_slope: maxSlope,
            clearance_m: clearanceM,
            ...lineQuery(),
        });
        await streamJob('/spots?' + qs, (geojson) => {
            const n = renderResults(geojson);
            setStatus(`${n} pair${n !== 1 ? 's' : ''} found`);
            _updateColorScale(); // scale spans results + any existing custom lines; draws the legend
        });
    } catch (err) {
        setStatus('Error: ' + err.message);
    } finally {
        setLoading(false);
        searchProgress(null);
        setStep('results');
    }
}
