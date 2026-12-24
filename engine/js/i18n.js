// ---- Engine UI strings (it/en) ----
//
// Apps pick the language once via initMap's `lang` option. Catalog entries
// can carry their own {it, en} values (descriptions, category labels); tr()
// resolves those, falling back to Italian, and passes plain strings through.

let lang = "it";

export function setLang(value) {
    lang = value;
}

export function tr(value) {
    return value == null || typeof value === "string" ? value : value[lang] ?? value.it;
}

const STRINGS = {
    mapsAndLayers: {it: "Mappe e livelli", en: "Maps and layers"},
    display: {it: "Visualizzazione", en: "Display"},
    maps: {it: "Mappe", en: "Maps"},
    overlays: {it: "Overlay", en: "Overlays"},
    settings: {it: "Impostazioni", en: "Settings"},
    globe: {it: "Globo", en: "Globe"},
    globeTitle: {it: "Vista a globo", en: "Globe view"},
    terrain3d: {it: "Rilievo 3D", en: "3D relief"},
    terrainError: {
        it: (status) => `Rilievo 3D: ${status === 429 ? "quota esaurita" : "errore di caricamento"}`,
        en: (status) => `3D relief: ${status === 429 ? "quota exceeded" : "load error"}`,
    },
    demSources: {it: "Sorgenti DEM", en: "DEM sources"},
    demHint: {
        it: "Rilievo 3D, Elevation e Slope usano la prima sorgente che copre la zona, nell'ordine sopra.",
        en: "3D relief, Elevation and Slope use the first source covering the area, in the order above.",
    },
    demUrlPlaceholder: {it: "URL {z}/{x}/{y} o TileJSON", en: "{z}/{x}/{y} or TileJSON URL"},
    tileEncoding: {it: "Codifica delle tile", en: "Tile encoding"},
    add: {it: "Aggiungi", en: "Add"},
    checking: {it: "Verifica...", en: "Checking..."},
    added: {it: (name) => `Aggiunta: ${name}`, en: (name) => `Added: ${name}`},
    global: {it: "globale", en: "global"},
    hideCoverage: {it: "Nascondi copertura", en: "Hide coverage"},
    showCoverage: {it: "Mostra copertura sulla mappa", en: "Show coverage on the map"},
    remove: {it: "Rimuovi", en: "Remove"},
    quotaExceeded: {it: "Quota esaurita (429)", en: "Quota exceeded (429)"},
    accessDenied: {
        it: (status) => `Accesso negato (${status})`,
        en: (status) => `Access denied (${status})`,
    },
    loadFailed: {it: "Caricamento non riuscito", en: "Loading failed"},
    needHttpUrl: {it: "Serve un URL http(s)", en: "An http(s) URL is required"},
    now: {it: "Adesso", en: "Now"},
    walkUp: {it: "In salita", en: "Uphill"},
    walkDown: {it: "In discesa", en: "Downhill"},
    walkHeading: {it: "Verso", en: "Heading"},
    walkFrom: {it: "Dal pin", en: "From the pin"},
    walkLimit: {it: "Limite", en: "Limit"},
    walkTo: {it: "Verso il pin", en: "To the pin"},
    clear: {it: "Azzera", en: "Clear"},
    clearOverlays: {it: "Ripristina i livelli predefiniti", en: "Restore the default overlays"},
    tileJsonNoTiles: {it: "TileJSON senza 'tiles'", en: "TileJSON has no 'tiles'"},
    cacheUsage: {it: "Dati in cache sul server", en: "Cached data on the server"},
    total: {it: "Totale", en: "Total"},
    ofBudget: {it: (used, budget) => `${used} di ${budget}`, en: (used, budget) => `${used} of ${budget}`},
    downloading: {it: "Download in corso", en: "Downloading"},
    dlLeft: {it: (time) => `ancora ${time}`, en: (time) => `${time} left`},
    dlStalled: {it: (time) => `nessun dato da ${time}`, en: (time) => `no data for ${time}`},
    files: {it: (n) => `${n.toLocaleString("it")} file`, en: (n) => `${n.toLocaleString("en")} file${n === 1 ? "" : "s"}`},
};

// The engine's kinds of cached data (mapengine.cache.usage ids); others show their id.
const CACHE_LABELS = {
    "dem/pat05": {it: "DTM TN 0,5 m", en: "DTM TN 0.5 m"},
    "dem/pat": {it: "DTM TN 1 m", en: "DTM TN 1 m"},
    "dem/pat05_dsm": {it: "DSM TN 0,5 m", en: "DSM TN 0.5 m"},
    "dem/pat05_dsm_clean": {it: "DSM TN senza cavi", en: "DSM TN without wires"},
    "dem/mapterhorn": {it: "Tile Mapterhorn", en: "Mapterhorn tiles"},
    "osm/geofabrik": {it: "Estratti OSM (Geofabrik)", en: "OSM extracts (Geofabrik)"},
    "osm/overpass": {it: "Tile Overpass", en: "Overpass tiles"},
};
export const cacheLabel = (id) => tr(CACHE_LABELS[id]) ?? id;

export function t(key, ...args) {
    const value = tr(STRINGS[key]);
    return typeof value === "function" ? value(...args) : value;
}
