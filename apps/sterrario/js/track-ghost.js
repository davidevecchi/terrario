// ---- Track "ghost": the hidden stretches of track, seen through the relief ----
//
// With 3D terrain on, MapLibre drapes every line layer onto the terrain
// surface, so stretches of track behind a mountain simply vanish. The engine's
// undraped line layer (engine/js/lines3d.js) draws a translucent copy of the
// tracks on top, depth-tested the other way round (GREATER): it only shows
// where the terrain already drawn in the depth buffer is in front of it, i.e.
// exactly the hidden stretches -- the visible ones are left to the real track.
// Vertices sit on the terrain as drawn (map.queryTerrainElevation), resampled
// once the map settles, and are pulled toward the camera by GHOST_PULL of
// their distance so a track running right on the surface doesn't flicker
// through. Only drawn with terrain on.

import { state } from "./state.js";
import { isTerrainActive } from "../engine/js/map.js";
import { addLines3dLayer, cssToRgb } from "../engine/js/lines3d.js";

const LAYER_ID = "tracks-ghost";
const HALF_WIDTH_PX = 1.5; // TRACK_WEIGHT (3px) / 2
const ALPHA = 0.3;
// Fraction of its distance from the camera a stretch must be behind the
// terrain to ghost -- covers the terrain mesh's coarseness, which grows with
// distance too. Lower it if short hidden stretches behind crests don't show,
// raise it if the ghost speckles over visible track.
const GHOST_PULL = 0.01;

let features = [];   // the "tracks-line" features, see setTrackGhostFeatures
let stale = true;    // segments need rebuilding at the next idle

let shownKey = "";  // the trackIds the ghost is limited to, see setTrackGhostTrackIds

// Called with the same features the visible tracks are drawn from, every
// time they change (color mode, selection), so the ghost matches them.
export function setTrackGhostFeatures(f) {
  features = f;
  stale = true;
}

// Limits the ghost to these trackIds (empty = every track) -- the active
// trip's, so dimmed trips get no ghost. Called on every hover too, hence
// the rebuild only when the set actually changes.
export function setTrackGhostTrackIds(ids) {
  const key = ids.join();
  if (key === shownKey) return;
  shownKey = key;
  stale = true;
}

// ponytail: plain quads, no joins -- consecutive quads overlap slightly at
// sharp turns, showing a faint darker wedge there; add a stencil pass if it shows.
function buildSegments(map) {
  const out = [];
  const shown = shownKey ? new Set(shownKey.split(",")) : null;
  features.forEach(f => {
    if (!f.properties.color || (shown && !shown.has(f.properties.trackId))) return;
    const rgba = [...cssToRgb(f.properties.color), ALPHA];
    const pts = f.geometry.coordinates.map(c => [c[0], c[1], map.queryTerrainElevation(c) ?? 0]);
    for (let i = 1; i < pts.length; i++) out.push({a: pts[i - 1], b: pts[i], rgba, halfWidth: HALF_WIDTH_PX});
  });
  return out;
}

export function addTrackGhostLayer() {
  const map = state.map;
  const layer = addLines3dLayer(map, {
    id: LAYER_ID,
    visible: () => isTerrainActive() && state.tracksVisible,
    depthFunc: "GREATER",
    pull: GHOST_PULL,
  });
  // Terrain heights under the tracks change as the camera moves (the drawn
  // mesh's detail follows the view) and as elevation tiles arrive; resample
  // once things settle rather than every frame.
  // ponytail: resamples every track point (~56k, ~70ms) on each settle;
  // limit to points inside map.getBounds() if that hitch shows.
  map.on("moveend", () => { stale = true; });
  map.on("sourcedata", (e) => { if (e.sourceId && map.getSource(e.sourceId)?.type === "raster-dem") stale = true; });
  map.on("idle", () => {
    if (!stale || !isTerrainActive()) return;
    stale = false;
    layer.setSegments(buildSegments(map));
  });
  map.on("terraintoggle", ({active}) => { if (active) stale = true; });
}
