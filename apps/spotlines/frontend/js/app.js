import './map.js';
import './lines.js';
import './lines-3d.js';
import './draw.js';
import { toggleDrawLine } from './draw-line.js';
import { doSearch } from './search.js';
import { backFromLine } from './detail.js';
import { setStep } from './status.js';
import './flow.js';
import { updateLineHint, updateFiltersHint } from './controls.js';
import { focusLine, copyCoords } from './selection.js';
import './anchors.js';
import './downloads.js';
import './len-logo.js';
import './share.js';

// Expose for static onclick= attributes in HTML and dynamically-injected innerHTML
window.doSearch          = doSearch;
window.toggleDrawLine    = toggleDrawLine;
window.backFromLine      = backFromLine;
window.setStep           = setStep;
window.focusLine         = focusLine;
window.copyCoords        = copyCoords;

// Boot
updateLineHint();
updateFiltersHint();
