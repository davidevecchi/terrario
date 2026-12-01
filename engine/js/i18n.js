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
    tileJsonNoTiles: {it: "TileJSON senza 'tiles'", en: "TileJSON has no 'tiles'"},
};

export function t(key, ...args) {
    const value = tr(STRINGS[key]);
    return typeof value === "function" ? value(...args) : value;
}
