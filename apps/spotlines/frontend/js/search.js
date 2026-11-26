import { searchState, detailState } from './state.js';
import { setStatus, setLoading, streamJob } from './status.js';
import { closeDetail } from './detail.js';
import { lengthRange } from './length.js';
import { _updateColorScale } from './draw-line.js';
import { setResults } from './lines.js';
import { lineQuery } from './catenary-ui.js';
import { currentTab } from './controls.js';

export function renderResults(geojson) {
    detailState.currentDetailCoords = null;
    setResults(geojson.features);
}

export async function doSearch() {
    if (!searchState.currentBbox) {
        setStatus('Draw an area first');
        return;
    }

    const vals = lengthRange.get();
    const minM = parseFloat(vals[0]);
    const maxM = parseFloat(vals[1]);
    const water = document.getElementById('water').value;
    const maxSlope = parseFloat(document.getElementById('maxSlope').value);
    const clearanceM = (parseFloat(document.getElementById('clearanceM').value) || 0) / 2;
    // Highline: the same Drop as the anchor finder; 0 is park line mode on the server
    const minHeightM = currentTab() === 'high' ? parseFloat(document.getElementById('anchorD').value) || 0 : 0;
    const {south, west, north, east} = searchState.currentBbox;

    setLoading(true);
    closeDetail();
    setResults([]);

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
            min_height_m: minHeightM,
            ...lineQuery(),
        });
        await streamJob('/spots?' + qs, (geojson) => {
            renderResults(geojson);
            const n = geojson.features.length;
            setStatus(`${n} pair${n !== 1 ? 's' : ''} found`);
            _updateColorScale(); // scale spans results + any existing custom lines; draws the legend
        });
    } catch (err) {
        setStatus('Error: ' + err.message);
    } finally {
        setLoading(false);
    }
}
