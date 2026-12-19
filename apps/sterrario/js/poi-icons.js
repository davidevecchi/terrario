import { ICO_CODEPOINT, icoHtml } from "../engine/js/icons.js";

// Generic icon helpers live in the engine; re-exported so existing imports keep working.
export { ICO_CODEPOINT, icoHtml, drawIcoPath } from "../engine/js/icons.js";

// Icon name from the POI's own `#ico=` tag, or the generic default if absent.
export function poiIcoName(poi) {
  const text = `${poi.cmt || ""}\n${poi.desc || ""}`;
  const m = text.match(/#ico=([a-zA-Z0-9_]+)/);
  return m && ICO_CODEPOINT[m[1]] ? m[1] : "location_on";
}
export function poiIconHtml(poi) {
  return icoHtml(poiIcoName(poi));
}
export function boundaryIconHtml(end) {
  return icoHtml(end === "start" ? "trip_start" : "trip_end");
}
// Sets a collapse/expand chevron button's icon to match its current state.
export function setChevronIcon(el, collapsed) {
  el.innerHTML = icoHtml(collapsed ? "chevron_right" : "expand_more");
}

// `#tag=value` lines in a POI's cmt/desc are metadata for this app (icon
// hints, etc.), not part of the human-readable note -- strip them before
// showing the note to the user.
export function stripHashTags(text) {
  return text.split("\n").filter(line => !line.trim().startsWith("#")).join("\n").trim();
}
