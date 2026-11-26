import './map.js';
import './lines.js';
import './lines-3d.js';
import { toggleSelectArea } from './draw.js';
import { toggleDrawLine } from './draw-line.js';
import { doSearch } from './search.js';
import { collapseDetail, reopenDetail, hideLegend } from './detail.js';
import { onLinePresetChange, updateLineHint, updateFiltersHint } from './controls.js';
import { focusLine, copyCoords } from './selection.js';
import './anchors.js';
import './len-logo.js';

// Expose for static onclick= attributes in HTML and dynamically-injected innerHTML
window.toggleSelectArea  = toggleSelectArea;
window.doSearch          = doSearch;
window.toggleDrawLine    = toggleDrawLine;
window.collapseDetail    = collapseDetail;
window.reopenDetail      = reopenDetail;
window.hideLegend        = hideLegend;
window.onLinePresetChange = onLinePresetChange;
window.focusLine         = focusLine;
window.copyCoords        = copyCoords;

// Boot
updateLineHint();
updateFiltersHint();
