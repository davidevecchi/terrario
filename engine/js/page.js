// A page that is only the engine's map: initMap's defaults with the engine server
// (3D: DSM, DTM; the cache size in Settings) and a printed map's bottom margin: the
// page's name, whose first "i" is MapLibre's (i), then MapLibre's ruler, the scale and
// the center's coordinates.
// The page links js/vendor/maplibre-gl.css, css/base.css and css/engine.css.
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { ENGINE_SERVER, initMap } from "./map.js";

window.maplibregl = maplibregl;

const CSS_PX_M = 0.0254 / 96;  // a CSS pixel: 1/96 inch
const EARTH_M = 40075016.686;  // the equator

// 46.0712 -> "46°04′ N"
function dm(v, pos, neg) {
    const a = Math.abs(v), d = Math.floor(a), m = Math.floor((a - d) * 60);
    return `${d}°${String(m).padStart(2, "0")}′ ${v >= 0 ? pos : neg}`;
}

// The scale at the center, as a map sheet prints it: 1:25 000 (two digits, then zeros)
function scale(lat, zoom) {
    const n = EARTH_M * Math.cos(lat * Math.PI / 180) / (512 * 2 ** zoom) / CSS_PX_M;
    const step = 10 ** Math.max(Math.floor(Math.log10(n)) - 1, 0);
    return "1:" + (Math.round(n / step) * step).toLocaleString("en").replaceAll(",", "\u2009");
}

export function mapPage({ name, storagePrefix, lang = "en", ...options }) {  // options: more for initMap
    const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls, textContent: text ?? "" });
    const label = el("span", "map-brand-name", name);
    const ratio = el("span", "map-brand-data"), coords = el("span", "map-brand-data");
    const brand = el("header", "map-brand");
    const mapEl = el("div");
    mapEl.id = "map";
    document.body.append(brand, mapEl);  // brand first: .map-brand + #map starts the map below it
    const map = initMap(mapEl, { lang, storagePrefix, server: ENGINE_SERVER, ...options });
    // initMap adds the ruler and the (i) at once, in the map's bottom-right group
    const group = mapEl.querySelector(".maplibregl-ctrl-bottom-right");
    const attrib = group.querySelector(".maplibregl-ctrl-attrib");
    // MapLibre's (i) (its <summary>, with its click) in the name: its first "i", else after it; its text inline after the name
    const button = attrib.querySelector(".maplibregl-ctrl-attrib-button");
    button.tabIndex = 0;  // out of its <details>, a <summary> takes no focus
    button.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        button.dispatchEvent(new PointerEvent("pointerdown"));  // map.js keeps the (i) shut but for a user's toggle
        button.click();
    });
    const at = name.search(/i/i);
    if (at >= 0) label.replaceChildren(name.slice(0, at), button, name.slice(at + 1));
    else label.append(button);
    label.classList.toggle("map-brand-name-i-after", at < 0);
    // The ruler's label beside its bar (MapLibre writes it inside, as wide as the bar)
    const ruler = group.querySelector(".maplibregl-ctrl-scale"), rulerLabel = el("span", "map-brand-ruler");
    const copyLabel = () => rulerLabel.textContent = ruler.textContent;
    new MutationObserver(copyLabel).observe(ruler, { childList: true, characterData: true, subtree: true });
    copyLabel();
    ruler.after(rulerLabel);
    // the <details>: emptied, kept for its open class
    brand.append(label, attrib.querySelector(".maplibregl-ctrl-attrib-inner"), attrib, group, ratio, coords);
    const update = () => {
        const { lng, lat } = map.getCenter();
        coords.textContent = `${dm(lat, "N", "S")}\u2003${dm(lng, "E", "W")}`;
        ratio.textContent = scale(lat, map.getZoom());
    };
    update();
    map.on("move", update);
    return map;
}
