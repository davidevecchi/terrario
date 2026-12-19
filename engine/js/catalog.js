// ---- Map layer catalog: basemap/overlay data (name, icon, description, tiles, attribution) ----
//
// Every selectable basemap/overlay lives here as one entry keyed by its
// display name, bundling everything the layer switcher (map.js's
// buildLayerSwitcher) needs to show and activate it: `icon` (a Material
// Symbols name from icons.js's ICO_CODEPOINT), `description` (native
// browser tooltip text), and `factory`, a `(id) => descriptor |
// Promise<descriptor>` producing a small fragment of a MapLibre style
// (`{ sources, layers, sprite?, glyphs? }`) keyed by the caller's own `id`.
// Previously these three facets (icon/description/tiles+attribution) lived
// in three separate dicts (LAYER_ICON/LAYER_DESCRIPTIONS/BASEMAPS|OVERLAYS)
// that all had to be kept in sync by hand, one entry per real-world layer.
// `description` is {it, en} (see i18n.js's tr()).

import {DEM_DIM, demAttribution, demMaxZoom, terrainDemSource} from "./dem.js";
import {t} from "./i18n.js";
import {walkBlockControl, walkBlockOverlay, walkSpeedControl, walkSpeedOverlay, walkTimeControl, walkTimeOverlay} from "./walk.js";

// Every selectable basemap, all free/keyless tile services -- shown to the
// user via the custom layer switcher's basemap panel (see
// buildLayerSwitcher, called from initMap), alphabetically (panel rows
// follow this dict's own key order). "Esri Clarity" no longer needs to
// stay first -- initMap looks it up by name for the default layer
// regardless of where it falls alphabetically.
export const BASEMAPS = {
    "CyclOSM": {
        icon: "forest",
        description: {it: "Pensato per il ciclismo, evidenzia piste e percorsi ciclabili", en: "Made for cycling, highlights bike lanes and routes"},
        factory: tileLayer("https://{s}.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; CyclOSM",
        }),
    },
    "EOX Terrain": {
        icon: "altitude",
        description: {it: "Ombreggiatura rilievo scura su scala globale", en: "Dark global hillshade"},
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/terrain_3857/default/g/{z}/{y}/{x}.jpg", {
            maxZoom: 13,
            attribution: "&copy; EOX",
        }),
    },
    "EOX Hillshade": {
        icon: "altitude",
        description: {it: "Rilievo ombreggiato chiaro e uniforme su scala globale", en: "Light, even global hillshade"},
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/terrain-light_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg", {
            maxZoom: 13,
            attribution: "Terrain Light { Data &copy; OpenStreetMap contributors and others, Rendering &copy; <a href=\"https://eox.at\" target=\"_blank\">EOX</a>",
        }),
    },
    // The same Esri World Imagery service as "Esri Satellite", with other (often sharper, other-date)
    // photos, published by Esri as a beta. Over HTTP/2: the browser loads all of a view's tiles at once.
    "Esri Clarity": {
        icon: "satellite_alt",
        description: {it: "Immagini satellitari/aeree Esri più nitide, di altre date (beta)", en: "Sharper Esri satellite/aerial imagery, from other dates (beta)"},
        factory: tileLayer("https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri, Vantor, Earthstar Geographics, IGN, and the GIS User Community",
        }),
    },
    "Esri NatGeo": {
        icon: "history_edu",
        description: {it: "Stile cartografico in stile National Geographic", en: "National Geographic-style cartography"},
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/NatGeo_World_Map/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 12,
            attribution: "Tiles &copy; Esri &mdash; Source: National Geographic, Esri, DeLorme, NAVTEQ",
        }),
    },
    "Esri Ocean": {
        icon: "water",
        description: {it: "Pensata per la batimetria marina, poco dettaglio in montagna", en: "Made for ocean bathymetry, little detail in the mountains"},
        factory: layerPair(
            "https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}",
            {maxZoom: 10, attribution: "Tiles &copy; Esri &mdash; Source: Esri, GEBCO, NOAA, National Geographic"},
            "https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}",
            {maxZoom: 10, attribution: "Tiles &copy; Esri &mdash; Source: Esri, GEBCO, NOAA, National Geographic"},
        ),
    },
    "Esri Satellite": {
        icon: "satellite_alt",
        description: {it: "Immagini satellitari/aeree", en: "Satellite/aerial imagery"},
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community",
        }),
    },
    "Esri Streets": {
        icon: "pin_road",
        description: {it: "Stradale generico, simile a una mappa cartacea classica", en: "General road map, like a classic paper map"},
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin",
        }),
    },
    "Freemap Outdoor KST": {
        icon: "forest",
        region: "eu",
        description: {it: "Curve di livello, ciclabili e sci alpinismo; i sentieri con i colori dei segnavia solo in Slovacchia e Cechia", en: "Contour lines, cycling and ski-touring trails; hiking trails in waymark colours only in Slovakia and Czechia"},
        factory: tileLayer("https://outdoor.tiles.freemap.sk/kst/{z}/{x}/{y}@2x", {
            tileSize: 384, maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; freemap.sk",
        }, {viaProxy: true}),
    },
    "Humanitarian": {
        icon: "map",
        description: {it: "OpenStreetMap curato dalla comunità umanitaria (HOT)", en: "OpenStreetMap by the Humanitarian OSM Team (HOT)"},
        factory: tileLayer("https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png", {
            maxZoom: 16,
            attribution: "&copy; OpenStreetMap contributors &mdash; Tiles style by Humanitarian OpenStreetMap Team",
        }),
    },
    "IGN France": {
        region: "fr",
        icon: "explore",
        description: {it: "Mappa stradale/topografica ufficiale francese, solo Francia", en: "Official French road/topo map, France only"},
        factory: tileLayer("https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/png", {
            maxZoom: 19,
            attribution: "&copy; IGN",
        }),
    },
    "IGN Spain": {
        icon: "explore",
        region: "es",
        description: {it: "Mappa topografica ufficiale spagnola (MTN), solo Spagna", en: "Official Spanish topo map (MTN), Spain only"},
        factory: tileLayer("https://www.ign.es/wmts/mapa-raster?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=MTN&STYLE=default&TILEMATRIXSET=GoogleMapsCompatible&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg", {
            maxZoom: 19,
            attribution: "&copy; Instituto Geográfico Nacional de España",
        }),
    },
    "Kartverket": {
        icon: "explore",
        region: "no",
        description: {it: "Mappa topografica ufficiale norvegese, solo Norvegia", en: "Official Norwegian topo map, Norway only"},
        factory: tileLayer("https://cache.kartverket.no/v1/wmts/1.0.0/topo/default/webmercator/{z}/{y}/{x}.png", {
            maxZoom: 18,
            attribution: "&copy; Kartverket",
        }),
    },
    "MapsForFree Relief": {
        icon: "altitude",
        description: {it: "Rilievo a basso dettaglio, utile solo per la vista d'insieme (zoom limitato)", en: "Low-detail relief, for overview only (limited zoom)"},
        factory: tileLayer("https://maps-for-free.com/layer/relief/z{z}/row{y}/{z}_{x}-{y}.jpg", {
            maxZoom: 11,
            attribution: "&copy; <a href=\"https://maps-for-free.com\" target=\"_blank\">maps-for-free.com</a>",
        }, {viaProxy: true}),
    },
    "NASA MODIS": {
        icon: "satellite_alt",
        description: {it: "Composito satellitare giornaliero MODIS, basso dettaglio (250m/px)", en: "Daily MODIS satellite composite, low detail (250m/px)"},
        // GIBS layers are date-stamped; there's no "latest"/"default" alias,
        // so a fixed recent date is hardcoded here (imagery for it is
        // permanently archived, unlike a rolling "today" that would 404
        // until GIBS finishes processing each day's pass).
        factory: tileLayer("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2026-01-01/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg", {
            maxZoom: 9,
            attribution: "Imagery courtesy of NASA GIBS / MODIS",
        }),
    },
    "OpenFreeMap": {
        icon: "map",
        description: {it: "Stile vettoriale chiaro e colorato, gratuito e senza chiave API", en: "Light, colorful vector style, free and keyless"},
        factory: vectorStyleBasemap("https://tiles.openfreemap.org/styles/bright"),
    },
    "OPNVKarte": {
        icon: "directions_bus",
        description: {it: "Pensato per il trasporto pubblico (linee e fermate)", en: "Made for public transport (lines and stops)"},
        factory: tileLayer("https://tileserver.memomaps.de/tilegen/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; MeMoMaps (CC-BY-SA)",
        }, {viaProxy: true}),
    },
    "OpenHikingMap": {
        icon: "forest",
        description: {it: "Pensato per l'escursionismo, evidenzia sentieri e rifugi", en: "Made for hiking, highlights trails and huts"},
        factory: tileLayer("https://tile.openmaps.fr/openhikingmap/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenHikingMap / openmaps.fr",
        }),
    },
    // tiles.openstreetmap.us/vector/openmaptiles.json is a bare TileJSON
    // (tiles/vector_layers), not a MapLibre style document -- vectorStyleBasemap
    // expects `sources`/`layers` and silently adds nothing when handed one, so
    // the basemap rendered blank. No provider publishes a real keyless
    // style.json for standard OSM-Carto, so back to the raster tiles.
    "OpenStreetMap": {
        icon: "map",
        description: {it: "Lo stile standard di OpenStreetMap", en: "The standard OpenStreetMap style"},
        factory: tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors",
        }),
    },
    "OpenTopoMap": {
        icon: "explore",
        description: {it: "Topografico con curve di livello, ombreggiatura del rilievo", en: "Topo with contour lines and hillshade"},
        factory: tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {
            maxZoom: 17,
            attribution: "Map data: &copy; OpenStreetMap contributors, SRTM &mdash; Map style: &copy; OpenTopoMap (CC-BY-SA)",
        }),
    },
    "OSMfr": {
        icon: "map",
        description: {it: "OSM-Carto con etichette in francese e zoom fino a 20", en: "OSM-Carto with French labels, zoom up to 20"},
        factory: tileLayer("https://{s}.tile.openstreetmap.fr/osmfr/{z}/{x}/{y}.png", {
            maxZoom: 20,
            attribution: "&copy; OpenStreetMap contributors",
        }),
    },
    "Swisstopo": {
        icon: "explore",
        region: "ch",
        description: {it: "Mappa topografica ufficiale svizzera, solo Svizzera", en: "Official Swiss topo map, Switzerland only"},
        factory: tileLayer("https://wmts20.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-farbe/default/current/3857/{z}/{x}/{y}.jpeg", {
            maxZoom: 19,
            attribution: "&copy; swisstopo",
        }),
    },
    "UtagawaVTT": {
        icon: "forest",
        description: {it: "Pensato per la mountain bike, evidenzia sentieri e single-track", en: "Made for mountain biking, highlights trails and single-track"},
        factory: tileLayer("https://maps.utagawavtt.com/styles/utagawavtt/{z}/{x}/{y}.png", {
            // Forum posts guessed 17-18, but direct tile checks over the Alps show
            // crisp contours/hillshade/elevation labels through z21 -- only goes
            // visually blank around z22, so 21 is the real usable max.
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &copy; OpenMapTiles &mdash; Map style: UtagawaVTT / www.UtagawaVTT.com",
        }),
    },
    "VersaTiles": {
        icon: "map",
        description: {it: "Stile vettoriale chiaro e minimale, licenza CC0", en: "Light, minimal vector style, CC0 license"},
        factory: vectorStyleBasemap("https://tiles.versatiles.org/assets/styles/neutrino/style.json"),
    },
};

// Optional overlays, layered on top of whichever basemap is active --
// unlike BASEMAPS these are checkboxes (any combination on at once), so
// they're kept in a separate map/control list rather than mixed into the
// mutually-exclusive base layer radios above. Alphabetical, same as BASEMAPS.
// SAREnv (github.com/namurproject/sarenv): Koester's 10 find-location categories. The colours are
// mapengine/sar.py COLORS (the tiles and sar-foot's plots): change both, a test checks they are the same.
const SARENV = {
    field: "#ffd772", brush: "#9ec450", scrub: "#5a9a4c", woodland: "#4ea585", rock: "#9a9fa6",
    water: "#276ed2", drainage: "#75caf2", structure: "#222222", road: "#92318d", linear: "#623512",
};
const OVERLAYS = {
    "Hydrography": {
        icon: "water",
        description: {it: "Fiumi e laghi, trasparente per il contesto idrico [EOX]", en: "Rivers and lakes, transparent water context [EOX]"},
        factory: tileLayer("https://tiles.maps.eox.at/wmts/1.0.0/hydrography_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors, EOX",
        }),
    },
    "Land use": {
        icon: "forest",
        // The WMS style's classes (GetLegendGraphic, format=application/json): CORINE Land Cover level 2, its colours
        legend: {classes: [
            [{it: "Tessuto urbano", en: "Urban fabric"}, "#E6004D"],
            [{it: "Industria, commercio, trasporti", en: "Industry, commerce, transport"}, "#CC4DF2"],
            [{it: "Cave, discariche, cantieri", en: "Mines, dumps, construction"}, "#A600CC"],
            [{it: "Verde urbano", en: "Urban green"}, "#FFA6FF"],
            [{it: "Seminativi", en: "Arable land"}, "#FFFFA8"],
            [{it: "Colture permanenti", en: "Permanent crops"}, "#E68000"],
            [{it: "Prati e pascoli", en: "Pastures"}, "#E6E64D"],
            [{it: "Boschi", en: "Forests"}, "#4DFF00"],
            [{it: "Arbusti e praterie", en: "Shrubs and grassland"}, "#CCF24D"],
            [{it: "Rocce, vegetazione rada", en: "Bare rock, sparse vegetation"}, "#E6E6E6"],
            [{it: "Zone umide", en: "Wetlands"}, "#A6A6FF"],
            [{it: "Zone umide costiere", en: "Coastal wetlands"}, "#E6E6FF"],
            [{it: "Acque", en: "Water bodies"}, "#00CCF2"],
        ]},
        description: {it: "Classi di uso del suolo da OSM, trasparente [osmlanduse.org]", en: "OSM land use classes, transparent [osmlanduse.org / HeiGIT]"},
        factory: (id) => ({
            sources: {
                [id]: {
                    type: "raster",
                    tiles: ["https://maps.heigit.org/osmlanduse/wms?service=WMS&request=GetMap&version=1.1.1"
                        + "&layers=osmlanduse:osm_lulc_combined_osm4eo,osmlanduse:osm_lulc&styles=&format=image/png"
                        + "&transparent=true&srs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}"],
                    tileSize: 256,
                    attribution: 'Land use &copy; <a href="https://osmlanduse.org" target="_blank">osmlanduse.org</a> / HeiGIT',
                },
            },
            layers: [{id, type: "raster", source: id, paint: {"raster-opacity": 0.5}}],
        }),
    },
    "Places": {
        icon: "edit_location_alt",
        description: {it: "Confini amministrativi e nomi di località, trasparente [Esri]", en: "Administrative borders and place names, transparent [Esri]"},
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri",
        }),
    },
    "Slope": {
        icon: "altitude",
        legend: {unit: "°", classes: [["30–35°", "rgb(255,225,0)"], ["35–40°", "rgb(255,155,0)"], ["40–45°", "rgb(230,0,30)"], ["45°+", "rgb(160,0,200)"]]},
        usesDem: true,
        description: {it: "Pendenza del terreno a classi 30°/35°/40°/45°+, calcolata dal DEM", en: "Terrain slope in 30°/35°/40°/45°+ classes, computed from the DEM"},
        factory: demRasterOverlay("slope"),
    },
    "Slope (gradient)": {
        icon: "altitude",
        legend: {unit: "°", stops: [[0, "rgb(253,231,37)"], [3, "rgb(181,222,43)"], [6, "rgb(110,206,88)"], [10, "rgb(53,183,121)"], [15, "rgb(31,158,137)"], [20, "rgb(38,130,142)"], [25, "rgb(49,104,142)"], [30, "rgb(62,73,137)"], [40, "rgb(72,40,120)"], [50, "rgb(68,1,84)"]]},
        usesDem: true,
        description: {it: "Pendenza del terreno a scala continua 0°-50°+ (viridis), calcolata dal DEM", en: "Terrain slope on a continuous 0°-50°+ scale (viridis), computed from the DEM"},
        factory: demRasterOverlay("slope-ramp"),
    },
    "nDSM": {
        icon: "forest",
        legend: {unit: " m", stops: [[0, "rgb(253,231,37)"], [10, "rgb(42,170,129)"], [20, "rgb(49,104,142)"], [30, "rgb(70,48,124)"], [40, "rgb(68,1,84)"]]},
        usesDem: true,
        description: {it: "Altezza della superficie sul terreno (DSM - DTM: alberi, edifici), dove c'è il DSM", en: "Surface height above ground (DSM - DTM: trees, buildings), where there is a DSM"},
        factory: demRasterOverlay("ndsm", {minzoom: 14, maxzoom: 19, opacity: 0.7}),
    },
    "Transportation": {
        icon: "directions_bus",
        description: {it: "Rete stradale, trasparente da sovrapporre a basi senza strade [Esri]", en: "Road network, transparent for basemaps without roads [Esri]"},
        factory: tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}", {
            maxZoom: 19,
            attribution: "Tiles &copy; Esri &mdash; Source: Esri",
        }),
    },
    "Contours": {
        icon: "altitude",
        usesDem: true,
        description: {it: "Curve di livello calcolate dal DEM, trasparente da sovrapporre a qualsiasi base", en: "Contour lines computed from the DEM, transparent over any basemap"},
        // 128px tiles = one zoom deeper than shown: 2x-supersampled lines.
        // Past the DEM's max zoom heights are resampled, so keep drawing to z22
        // rather than letting MapLibre blow up a blurry raster.
        // ponytail: 4x tiles even on 1x screens; key tileSize off devicePixelRatio if that costs.
        factory: demRasterOverlay("contour", {minzoom: 10, maxzoom: 22, tileSize: DEM_DIM / 2, opacity: 0.8}),
    },
    "Elevation": {
        icon: "altitude",
        legend: {unit: " m", stops: [[0, "#2c7a3f"], [500, "#8cc152"], [1000, "#f5e663"], [1500, "#f0a830"], [2000, "#c0602a"], [2500, "#8a4a3a"], [3000, "#d8d8d8"], [4000, "#ffffff"]]},
        usesDem: true,
        description: {it: "Fasce altimetriche colorate dal DEM, trasparente da sovrapporre a qualsiasi base", en: "Colored elevation bands from the DEM, transparent over any basemap"},
        factory: elevationOverlay,
    },
    "Hillshade": {
        icon: "altitude",
        usesDem: true,
        description: {it: "Luce e ombre reali del sole all'ora scelta (default: adesso), calcolate dal DEM", en: "Real sunlight and cast shadows at the chosen time (default: now), computed from the DEM"},
        factory: sunOverlay,
        control: sunTimeControl,
    },
    "Railways": {
        icon: "directions_bus",
        description: {it: "Linee e stazioni ferroviarie [OpenRailwayMap]", en: "Railway lines and stations [OpenRailwayMap]"},
        factory: tileLayer("https://{s}.tiles.openrailwaymap.org/standard/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenRailwayMap (CC-BY-SA)",
        }),
    },
    "Ski": {
        icon: "downhill_skiing",
        description: {it: "Piste da sci e impianti di risalita [OpenSnowMap]", en: "Ski runs and lifts [OpenSnowMap]"},
        factory: tileLayer("https://tiles.opensnowmap.org/pistes/{z}/{x}/{y}.png", {
            maxZoom: 16,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; OpenSnowMap (CC-BY-SA)",
        }),
    },
    "Cycling": {
        icon: "pedal_bike",
        description: {it: "Percorsi ciclabili segnalati [Waymarked]", en: "Waymarked cycling routes [Waymarked]"},
        factory: tileLayer("https://tile.waymarkedtrails.org/cycling/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
        }),
    },
    "Trail difficulty": {
        icon: "hiking",
        description: {it: "Difficoltà dei sentieri, scala SAC T1-T6 [Freemap]", en: "Trail difficulty, SAC scale T1-T6 [Freemap]"},
        factory: tileLayer("https://outdoor.tiles.freemap.sk/o/sac/{z}/{x}/{y}@2x", {
            minZoom: 12, tileSize: 384, maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; freemap.sk",
        }, {viaProxy: true}),
    },
    "Hiking": {
        icon: "hiking",
        description: {it: "Sentieri escursionistici segnalati [Freemap]", en: "Waymarked hiking trails [Freemap]"},
        factory: tileLayer("https://outdoor.tiles.freemap.sk/o/hiking/{z}/{x}/{y}@2x", {
            minZoom: 8, tileSize: 384, maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Map style: &copy; freemap.sk",
        }, {viaProxy: true}),
    },
    "MTB": {
        icon: "pedal_bike",
        description: {it: "Percorsi per mountain bike segnalati [Waymarked]", en: "Waymarked mountain bike routes [Waymarked]"},
        factory: tileLayer("https://tile.waymarkedtrails.org/mtb/{z}/{x}/{y}.png", {
            maxZoom: 18,
            attribution: "&copy; OpenStreetMap contributors &mdash; Icons/rendering &copy; Waymarked Trails",
        }),
    },
};

// Leaflet's `{s}` subdomain-sharding placeholder has no MapLibre
// equivalent -- a raster source's own `tiles` array is round-robined the
// same way, so `{s}` is expanded into one explicit URL per subdomain
// letter instead. Every provider here that uses `{s}` relies on Leaflet's
// own default subdomains ('abc'); none pass an explicit `subdomains`
// option, so that default is hardcoded here too.
// Not for Esri's second host (services.arcgisonline.com): MapLibre picks the URL by
// (x + y) % n, so two hosts that answer at different speeds load in a chess pattern.
function subdomainTiles(url, subdomains = "abc") {
    return url.includes("{s}") ? [...subdomains].map(s => url.replace("{s}", s)) : [url];
}

// A handful of raster tile hosts (Freemap, MapsForFree, OPNVKarte)
// never sent an Access-Control-Allow-Origin header -- invisible under
// Leaflet, which paints raster tiles as plain <img> tags with no CORS
// involved, but fatal under MapLibre: every raster tile is read into a
// WebGL texture, which the browser refuses for a cross-origin response with
// no CORS header (the fetch either errors outright or the image is
// "tainted" and texImage2D throws). There's no client-side workaround for a
// server that doesn't send the header -- routing the request through
// images.weserv.nl (a public image proxy that re-serves any image URL with
// `Access-Control-Allow-Origin: *` attached) is the only fix that doesn't
// mean dropping the layer. `{z}`/`{x}`/`{y}` placeholders are left
// untouched in the querystring; MapLibre's own template substitution runs
// on the final tile URL string regardless of what's wrapped around it.
function corsProxy(url) {
    return `https://images.weserv.nl/?url=${url}`;
}

// A loaded tile replaces the one shown at once: no 300 ms fade from transparent,
// which let the dark ground show through.
const SWAP = {"raster-fade-duration": 0};

// The "SAREnv" overlay: one category per cell, drawn by the engine server (/sarenv/{z}/{x}/{y}.png: mapengine/sar.py,
// the logic of sar-foot's prior): the cover from OSM, then ESA WorldCover for the gaps (shrubland as brush, built-up
// land as road: Koester's definitions); the shores; trails, railways, pipelines and power lines as linear, streams as
// drainage, canals and ditches as water, roads, buildings as structures: each 15 m wide, a cell takes the nearest.
// map.js registers it when the page has a server. ?v=: bump it when the colours or the categories change (browsers keep
// a tile for a day).
export function sarenvOverlay(server) {
    return {
        icon: "person_search",
        // no scrub: Koester's dry-domain word for brush, painted as brush
        legend: {classes: Object.entries(SARENV).filter(([k]) => k !== "scrub").map(([k, c]) => [k[0].toUpperCase() + k.slice(1), c])},
        description: {
            it: "Categorie di ritrovamento dei dispersi (Koester, Lost Person Behavior) come in SAREnv e sar-foot: OSM, poi ESA WorldCover dove manca; impluvi anche dal DEM (convergenza, Jacobs 2015); dallo zoom 13 [server del motore]",
            en: "Lost person find-location categories (Koester, Lost Person Behavior) as in SAREnv and sar-foot: OSM, then ESA WorldCover for the gaps; drainages from the DEM too (convergence, Jacobs 2015); from zoom 13 [engine server]",
        },
        factory: (id) => ({
            sources: {
                [id]: {
                    type: "raster", tiles: [`${server}/sarenv/{z}/{x}/{y}.png?v=9`], tileSize: 512, minzoom: 13, maxzoom: 16,
                    attribution: "Categories: SAREnv / Koester / Jacobs &mdash; &copy; OpenStreetMap contributors, ESA WorldCover 2021",
                },
            },
            layers: [{id, type: "raster", source: id, paint: {"raster-opacity": 0.5, "raster-resampling": "nearest"}}],
        }),
    };
}

// The "Easiest step" overlay: per 4 x 4 cells (~50 m at z14 in Trentino), the fans of the easy directions
// (mapengine/walk.py step_fans: the directions a walker who takes the easy way is likelier than average to head in,
// p >= 1.1, from the slope, the cover and the trails; cliffs and water block). The fan is longer where p is higher
// (sar.py fan_polygons: its area grows with p - 1): one fan down a gentle slope, two across a steep one (the
// traverse), long and thin along a trail, more at a junction, none on flat, even ground (every way is alike). The engine server makes them
// (/easiest/{z}/{x}/{y}.geojson?victim=: mapengine/sar.py easiest_tile, polygons, "v" in km/h; SPEED_STOPS: the
// legend below, a test checks it); the page fills them by speed, with a dark edge, from EASIEST_SHOW.
// Below EASIEST_SHOW, from z12, a texture of the same model (/grain/{z}/{x}/{y}.webp: sar.py grain_tile, a line
// integral convolution along walk.step_axis): streaks along the easy axis, coloured by speed, strong where one
// axis is clearly easier, faint where every way is.
const EASIEST_Z = 14;  // the tiles are made at this zoom; the page asks the ones in view and overzooms
const EASIEST_SHOW = 15;  // a fan is 16 px at z14: too small to read
const EASIEST_MAX_TILES = 16;

// km/h -> colour of the walk overlays: mapengine/sar.py SPEED_STOPS (a test checks it).
const SPEED_LEGEND = {unit: " km/h", stops: [[0, "#440154"], [1.5, "#3e4989"], [3, "#1f9e89"], [4.5, "#6ece58"], [6, "#fde725"]]};

// The walking overlays: the engine server runs the walk model (mapengine/walk.py: slope, cover, trails, bridges,
// cliffs, water; /walkspeed, /impassable, /walktime), walk.js holds the settings and draws the time bands.
export const walkEntries = (server) => ({
    "Walking speed": {
        icon: "altitude",
        usesDem: true,  // Settings' LiDAR tick reloads it
        legend: SPEED_LEGEND,
        description: {it: "Velocità a piedi in salita, in discesa o verso un punto cardinale: pendenza, copertura, sentieri; rosso: bloccato (troppo ripido, scogliera, acqua). Dallo zoom 12 [server del motore]", en: "Walking speed uphill, downhill or towards a compass point: slope, cover, trails; red: blocked (too steep, a cliff, water). From zoom 12 [engine server]"},
        factory: (id) => walkSpeedOverlay(id, server),
        control: walkSpeedControl,
    },
    "Impassable": {
        icon: "altitude",
        usesDem: true,  // Settings' LiDAR tick reloads it
        description: {it: "Scogliere, specchi d'acqua e, fuori dai sentieri, terreno troppo ripido per salire in linea retta (limite a scelta, 40° di default: nessuno studio dà un valore unico). Dallo zoom 12 [server del motore]", en: "Cliffs, open water and, off the trails, ground too steep to climb straight (the limit is a setting, 40° by default: no study gives one value). From zoom 12 [engine server]"},
        factory: (id) => walkBlockOverlay(id, server),
        control: walkBlockControl,
    },
    "Walking time": {
        icon: "altitude",
        description: {it: "Tempo a piedi fino a 2 h dal pin trascinabile (o verso di esso), a fasce di 15 min: pendenza, copertura, sentieri, ponti, scogliere e acqua [server del motore]", en: "Walking time up to 2 h from the draggable pin (or to it), in 15 min bands: slope, cover, trails, bridges, cliffs and water [engine server]"},
        factory: (id) => walkTimeOverlay(id, server),
        control: walkTimeControl,
    },
});

export function easiestOverlay(server, {victim = "hiker"} = {}) {  // victim: Koester's category (walk_tables.json "victims")
    const legend = SPEED_LEGEND;
    const color = ["interpolate", ["linear"], ["get", "v"], ...legend.stops.flat()];
    return {
        icon: "altitude",
        legend,
        description: {
            it: "Le direzioni facili, dove chi segue la via più facile va più spesso della media (pendenza, copertura, sentieri; scogliere e acqua invalicabili). Dallo zoom 12 una trama: strisce lungo l'asse facile, marcate dove un asse è chiaramente più facile, tenui in piano. Dallo zoom 15 i ventagli ogni ~50 m, più lunghi dove la direzione è più probabile: uno in discesa su un pendio dolce, due in traverso su un pendio ripido o lungo un sentiero, di più a un incrocio, nessuno in piano. Il colore è la velocità [server del motore]",
            en: "The easy directions, where a walker who takes the easy way heads more often than average (slope, cover, trails; cliffs and water block). From zoom 12 a texture: streaks along the easy axis, strong where one axis is clearly easier, faint on flat ground. From zoom 15 the fans every ~50 m, longer where the direction is more likely: one down a gentle slope, two across a steep slope or along a trail, more at a junction, none on flat ground. The colour is the speed [engine server]",
        },
        factory: (id) => ({
            sources: {[id]: {type: "geojson", data: {type: "FeatureCollection", features: []},
                attribution: "&copy; OpenStreetMap contributors, ESA WorldCover 2021, Mapterhorn"},
                [`${id}-grain`]: {type: "raster", tiles: [`${server}/grain/{z}/{x}/{y}.webp?victim=${victim}`], tileSize: 512,
                    minzoom: 12, maxzoom: 13}},
            layers: [
                {id: `${id}-grain`, type: "raster", source: `${id}-grain`, minzoom: 12, maxzoom: EASIEST_SHOW},
                {id: `${id}-fill`, type: "fill", source: id, minzoom: EASIEST_SHOW, paint: {"fill-color": color, "fill-opacity": 0.85}},
                {id: `${id}-edge`, type: "line", source: id, minzoom: EASIEST_SHOW, layout: {"line-join": "round"},
                    paint: {"line-color": "rgba(0,0,0,.6)", "line-width": ["interpolate", ["linear"], ["zoom"], 15, 0.5, 18, 1]}},
            ],
            // Called by map.js once the layers are on the map; returns the detach.
            attach(map) {
                const tiles = new Map();  // "x/y" -> Promise of the tile's features
                let want = [];
                const show = async () => {
                    const got = (await Promise.all(want.map(k => tiles.get(k)))).flat();
                    map.getSource(id)?.setData({type: "FeatureCollection", features: got});
                };
                const refresh = () => {
                    if (map.getZoom() < EASIEST_SHOW) return;  // the layers are hidden: keep what is drawn
                    const b = map.getBounds(), N = 2 ** EASIEST_Z, tx = (lo) => Math.floor((lo + 180) / 360 * N),
                        ty = (la) => Math.floor((1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * N);
                    const [x0, x1, y0, y1] = [tx(b.getWest()), tx(b.getEast()), ty(b.getNorth()), ty(b.getSouth())];
                    if ((x1 - x0 + 1) * (y1 - y0 + 1) > EASIEST_MAX_TILES) return;
                    want = [];
                    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
                        const k = `${x}/${y}`;
                        want.push(k);
                        if (!tiles.has(k)) {
                            const p = fetch(`${server}/easiest/${EASIEST_Z}/${x}/${y}.geojson?victim=${victim}`).then(r => r.ok ? r.json() : Promise.reject(r.status))
                                .then(fc => fc.features, (err) => { tiles.delete(k); console.warn("easiest step:", k, err); return []; });
                            tiles.set(k, p);
                            p.then(() => show());  // each tile as it arrives
                        }
                    }
                    show();
                };
                map.on("moveend", refresh);
                refresh();
                return () => map.off("moveend", refresh);
            },
        }),
    };
}

// Every basemap/overlay raster entry goes through this. `tileSize: 384` with an
// "@2x" URL (Freemap, which has no @1.5x) draws each 512 px tile at about 384:
// labels about 1.5x as large, still sharp. Leaflet's
// tileerror-retry-once behavior (transient 502s from small single-origin tile
// hosts) has no direct MapLibre hook and isn't reimplemented here.
function tileLayer(url, options, {viaProxy = false} = {}) {
    return (id) => ({
        sources: {
            [id]: {
                type: "raster",
                tiles: subdomainTiles(url).map(u => viaProxy ? corsProxy(u) : u),
                tileSize: options.tileSize ?? 256,
                attribution: options.attribution,
                // Never undefined: MapLibre copies it over its default, and a NaN minzoom stops the
                // search for a loaded parent tile (grey while zooming in).
                minzoom: options.minZoom ?? 0,
                maxzoom: options.maxZoom ?? 22,
            },
        },
        layers: [{id, type: "raster", source: id, paint: SWAP}],
    });
}

// A handful of Esri basemaps only ship as two separate tile services -- a
// plain "Base" and a transparent "Reference" carrying just labels/borders
// on top of it -- with no combined single-URL version: two raster layers.
function layerPair(baseUrl, baseOptions, refUrl, refOptions) {
    return (id) => {
        const base = tileLayer(baseUrl, baseOptions)(`${id}-base`), ref = tileLayer(refUrl, refOptions)(`${id}-ref`);
        return {sources: {...base.sources, ...ref.sources}, layers: [...base.layers, ...ref.layers]};
    };
}

// A full vector basemap, given as a style.json URL (OpenFreeMap/VersaTiles
// -- see TODO-map-tiles.md) -- fetched once and cached, then its own
// `sources`/`layers` are taken verbatim, just with every source id and
// layer id prefixed with the caller's own `id` (and every layer's `source`
// reference rewritten to match) so two different vector styles can never
// collide even if they happen to reuse a generic source name like
// "openmaptiles" -- they're never actually active as basemaps at the same
// time (mutually exclusive radio pick), but this keeps add/remove
// bookkeeping unambiguous either way. `sprite`/`glyphs` are style-wide
// properties with no per-layer equivalent -- applied via MapLibre's
// setSprite()/setGlyphs() by the caller once this descriptor is returned.
function vectorStyleBasemap(styleUrl) {
    let cached = null;
    return (id) => {
        // Throws on a non-2xx (e.g. a 4xx/5xx style) so the switcher
        // can flag the row instead of adding an empty style.
        if (!cached) cached = fetch(styleUrl).then(r => {
            if (!r.ok) throw Object.assign(new Error(`style fetch ${r.status}`), {status: r.status});
            return r.json();
        });
        return cached.then(style => {
            const sourceIdMap = {};
            const sources = {};
            for (const [srcId, srcDef] of Object.entries(style.sources || {})) {
                const newId = `${id}__${srcId}`;
                sourceIdMap[srcId] = newId;
                sources[newId] = srcDef;
            }
            const layers = (style.layers || []).map(layer => {
                const newLayer = {...layer, id: `${id}__${layer.id}`};
                if (newLayer.source) newLayer.source = sourceIdMap[newLayer.source] || newLayer.source;
                return newLayer;
            });
            return {sources, layers, sprite: style.sprite, glyphs: style.glyphs};
        });
    };
}

// Elevation tint straight off the terrain-RGB DEM via MapLibre's native
// color-relief layer -- its own raster-dem source of the ground, since
// removing this overlay removes its sources.
function elevationOverlay(id) {
    return {
        sources: {[id]: terrainDemSource()},
        layers: [{
            id, type: "color-relief", source: id,
            paint: {
                "color-relief-opacity": 0.55,
                "color-relief-color": ["interpolate", ["linear"], ["elevation"],
                    0, "#2c7a3f", 500, "#8cc152", 1000, "#f5e663", 1500, "#f0a830",
                    2000, "#c0602a", 2500, "#8a4a3a", 3000, "#d8d8d8", 4000, "#ffffff"],
            },
        }],
    };
}

// Sun shadows (dem.js's sun://) for one instant, in the tile URL so a new
// time is a new tile set. Follows "now" until the visitor picks a time.
let sunTime = null;
// Hi-DPI screens: 128 px tiles one zoom deeper (as Contours), thus one DEM px per device px;
// "hi" tells dem.js to keep the shadow reach in meters.
// ponytail: devicePixelRatio read once; a window moved to another screen keeps it.
const SUN_HI = devicePixelRatio > 1.25;
const sunTiles = () => [`sun://{z}/{x}/{y}?t=${sunTime ?? Math.floor(Date.now() / 6e4) * 6e4}${SUN_HI ? "&hi" : ""}`];
function sunOverlay(id) {
    return {
        // Below z8 one tile spans too much sky: its sun position seams at the edges.
        // Past the DEM's max zoom shadows are marched on resampled heights to z22: sharp
        // edges, not a blurry raster that MapLibre enlarges.
        sources: {[id]: {type: "raster", tiles: sunTiles(), tileSize: SUN_HI ? DEM_DIM / 2 : DEM_DIM, minzoom: SUN_HI ? 9 : 8, maxzoom: 22, attribution: demAttribution()}},
        layers: [{id, type: "raster", source: id, paint: SWAP}],
    };
}

// The legend box's date/time picker: local time of the browser.
function sunTimeControl(map, desc) {
    const id = Object.keys(desc.sources)[0];
    const wrap = document.createElement("span");
    const input = document.createElement("input");
    input.type = "datetime-local";
    const now = document.createElement("button");
    now.textContent = t("now");
    const show = () => {
        const d = new Date(sunTime ?? Date.now());
        input.value = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
    };
    // Every change goes out on a frame where this source has drawn the last time, thus a
    // drag or held arrow keys never pile up reloads. Not the map's "idle": that also waits
    // for the basemap, the camera and fades.
    let ticking = false;
    const tick = () => {
        ticking = !!map.getSource(id) && !map.isSourceLoaded(id);  // gone: stop; drawing: next frame
        if (ticking) requestAnimationFrame(tick);
        else if (map.getSource(id)) map.getSource(id).setTiles(sunTiles());
    };
    const change = (ms) => {
        sunTime = ms;
        show();
        if (!ticking) (ticking = true, requestAnimationFrame(tick));
    };
    input.onchange = () => {
        const ms = new Date(input.value).getTime();
        if (!Number.isNaN(ms)) change(ms);
    };
    now.onclick = () => change(null);
    show();
    wrap.append(input, now);
    // Drag the box sideways (←→ cursor) to shift the time: 1 px = 2 min.
    queueMicrotask(() => {
        const box = wrap.parentElement;
        if (!box) return;
        box.classList.add("ls-draggable");
        box.onpointerdown = (e) => {
            if (e.target.closest("input, button")) return;
            const x0 = e.clientX, t0 = sunTime ?? Date.now();
            box.setPointerCapture(e.pointerId);
            box.onpointermove = (m) => change(t0 + (m.clientX - x0) * 12e4);
            box.onpointerup = () => { box.onpointermove = box.onpointerup = null; };
        };
    });
    return wrap;
}

// scheme: "slope" (avalanche classes), "slope-ramp" (continuous) or
// "contour", see dem.js.
// Below ~z11 the DEM cells are so coarse every slope reads gentle.
// maxzoom defaults to the DEM's when the overlay is turned on.
function demRasterOverlay(scheme, {minzoom = 11, maxzoom, tileSize = DEM_DIM, opacity = 0.6} = {}) {
    return (id) => ({
        sources: {
            [id]: {
                type: "raster",
                tiles: [`${scheme}://{z}/{x}/{y}`],
                tileSize, minzoom, maxzoom: maxzoom ?? demMaxZoom(),
                attribution: demAttribution(),
            },
        },
        layers: [{id, type: "raster", source: id, paint: {...SWAP, "raster-opacity": opacity}}],
    });
}

// The layer-switcher panel's quick-pick category row is a fixed set of 7
// (see map.js's buildLayerSwitcher): each
// of the 6 named categories maps onto one existing `icon` value already on
// BASEMAPS/OVERLAYS entries (derived, not hand-tagged per entry, so newly
// added entries fall into a category automatically); every other icon
// group -- regardless of how many entries it has -- collapses into "other".
export const TILES_CATEGORIES = {
    standard: {label: "Standard", icon: "map", defaultBasemap: "OpenStreetMap"},
    topo: {label: "Topo", icon: "explore", defaultBasemap: "OpenTopoMap"},
    satellite: {label: "Satellite", icon: "satellite_alt", defaultBasemap: "Esri Clarity"},
    relief: {label: {it: "Rilievo", en: "Relief"}, icon: "altitude", defaultBasemap: "EOX Hillshade"},
    outdoor: {label: "Outdoor", icon: "forest", defaultBasemap: "UtagawaVTT"},
    other: {label: {it: "Altro", en: "Other"}, icon: "interests", defaultBasemap: "Esri NatGeo"},
};

function withCategory(catalog) {
    return Object.fromEntries(Object.entries(catalog).map(([name, entry]) => {
        const category = Object.entries(TILES_CATEGORIES).find(([, {icon}]) => icon === entry.icon)?.[0] || "other";
        const defaultPick = TILES_CATEGORIES[category].defaultBasemap === name;
        return [name, {...entry, category, defaultPick}];
    }));
}

export const ACTIVE_BASEMAPS = withCategory(BASEMAPS);
export const ACTIVE_OVERLAYS = withCategory(OVERLAYS);

// An app's own overlay (same entry shape as OVERLAYS), listed in the switcher
// next to the shared ones. Call before initMap.
export function registerOverlay(name, entry) {
    Object.assign(ACTIVE_OVERLAYS, withCategory({[name]: entry}));
}
