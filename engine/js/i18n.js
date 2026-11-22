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
    mapCount: {it: (n) => `${n} ${n === 1 ? "mappa" : "mappe"}`, en: (n) => `${n} ${n === 1 ? "map" : "maps"}`},
    needsApiKey: {it: "Richiede una chiave API", en: "Requires an API key"},
    globe: {it: "Globo", en: "Globe"},
    globeTitle: {it: "Vista a globo", en: "Globe view"},
    terrain3d: {it: "Rilievo 3D", en: "3D relief"},
    terrainError: {
        it: (status) => `Rilievo 3D: ${status === 429 ? "quota esaurita" : "chiave API non valida?"}`,
        en: (status) => `3D relief: ${status === 429 ? "quota exceeded" : "invalid API key?"}`,
    },
    maptilerKey: {it: "Chiave MapTiler", en: "MapTiler key"},
    pasteKey: {it: "Incolla la tua chiave", en: "Paste your key"},
    showKey: {it: "Mostra chiave", en: "Show key"},
    hideKey: {it: "Nascondi chiave", en: "Hide key"},
    keyHint: {it: "Usata da rilievo 3D e dai livelli con", en: "Used by 3D relief and by layers marked"},
    getFreeKey: {it: "Ottieni una chiave gratuita", en: "Get a free key"},
    reset: {it: "Ripristina", en: "Reset"},
    save: {it: "Salva", en: "Save"},
    usingOwnKey: {it: "Usando la tua chiave", en: "Using your key"},
    usingSharedKey: {it: "Usando la chiave condivisa", en: "Using the shared key"},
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
        it: (status) => `Accesso negato (${status}): chiave API non valida?`,
        en: (status) => `Access denied (${status}): invalid API key?`,
    },
    loadFailed: {it: "Caricamento non riuscito", en: "Loading failed"},
    needHttpUrl: {it: "Serve un URL http(s)", en: "An http(s) URL is required"},
    tileJsonNoTiles: {it: "TileJSON senza 'tiles'", en: "TileJSON has no 'tiles'"},
};

export function t(key, ...args) {
    const value = tr(STRINGS[key]);
    return typeof value === "function" ? value(...args) : value;
}
