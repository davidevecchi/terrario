// All shared mutable state

export const drawLineState = {
    active: false,
    pointA: null,       // [lon, lat] of the first click
    label: null,        // maplibregl.Marker showing length/bearing of the preview
};

export const searchState = {
    areaMode: false,
    currentBbox: null,
};

export const detailState = {
    currentPair: null,
    svgCursorState: null,
    catState: null,
    lastCatT: 0.5,
    collapsedPair: null,
    currentDetailCoords: null,
};

export const selectionState = {
    selectedRef: null,
    lastRealMin: 0,
    lastRealMax: 1,
    anchorLabelA: null,
    anchorLabelB: null,
};
