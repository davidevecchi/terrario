// ---- Every map marker as a MapLibre symbol layer ----
//
// Day-start/end signs, POIs, photos, base camps and the milestone dot used
// to be DOM `maplibregl.Marker`s, but MapLibre projects markers on the CPU
// with a different model than the GPU uses for the tracks: on the globe
// with 3D terrain they visibly drift off their spot while the tracks stay
// put. GL symbol icons go through the same projection/terrain pipeline as
// the tracks, so they stay pinned (and fade behind terrain, see the shader
// patch noted in index.html). Every icon is centered on its coordinate,
// except the POI signpost pin, which stands on its tip.
//
// Each look is drawn once on a canvas and handed to MapLibre on demand
// through the map's missing-image resolver: `icon(key, draw)` registers a
// drawing function under the image id the features reference.

import { state } from "./state.js";
import { poiIcoName, poiIconHtml, drawIcoPath } from "./poi-icons.js";
import { beginTrackHover, endTrackHover, trackTooltipOpts, tripMarkerTooltipHtml } from "./map-layers.js";
import { trackStartBearing, isRoundTripTrack, trackSidebarDayNumber } from "./geo.js";
import { openPoiByIndex, openBoundaryMilestone } from "./poi.js";
import { selectDay } from "./selection.js";
import { isPhotoZoom, photoClustersForTrip } from "./clusters.js";
import { openPhoto } from "./photos.js";

// Bottom to top: photos, base camps, POIs, day signs, milestone dot --
// the same stacking the DOM markers' z-index tiers had.
const INTERACTIVE_LAYERS = ["trip-photos", "base-camps-dot", "trip-pois-dot", "trip-pois-pin", "trip-signs"];

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
// Base camps pass a CSS custom property ("var(--accent-2)"), trips a hex.
const resolveColor = (c) => c.startsWith("var(") ? cssVar(c.slice(4, -1)) : c;

// ---- Image registry ----

const drawers = new Map();
function icon(key, draw) {
  if (!drawers.has(key)) drawers.set(key, draw);
  return key;
}

function newCanvas(w, h) {
  const dpr = window.devicePixelRatio || 1;
  const canvas = document.createElement("canvas");
  canvas.width = w * dpr; canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  return { canvas, ctx, dpr };
}
const imageOf = ({ canvas, ctx, dpr }) => ({ image: ctx.getImageData(0, 0, canvas.width, canvas.height), pixelRatio: dpr });
const iconFont = () => document.fonts.load('300 24px "Material Symbols Outlined"');
const displayFont = (px) => `700 ${px}px ${cssVar("--font-display")}`;

async function loadImage(url) {
  const img = new Image();
  img.src = url;
  await img.decode();
  return img;
}
// Like CSS `background-size: cover; background-position: center`.
function drawCover(ctx, img, x, y, w, h) {
  const scale = Math.max(w / img.naturalWidth, h / img.naturalHeight);
  const dw = img.naturalWidth * scale, dh = img.naturalHeight * scale;
  ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
}

// `color-mix(in srgb, color 20%, --sign-white)`, the signs' pale fill.
function paleFill(hex) {
  const rgb = (h) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const a = rgb(hex), b = rgb(cssVar("--sign-white"));
  return `rgb(${a.map((v, i) => Math.round(v * 0.2 + b[i] * 0.8)).join(",")})`;
}

// Photo-count pill, centered at (cx, cy) -- the old .cluster-count-badge.
function drawCountBadge(ctx, count, cx, cy) {
  ctx.save();
  ctx.font = displayFont(10);
  const w = Math.max(16, ctx.measureText(String(count)).width + 6);
  ctx.shadowColor = cssVar("--shadow-color"); ctx.shadowOffsetX = ctx.shadowOffsetY = 1;
  ctx.fillStyle = cssVar("--sign-ink");
  ctx.beginPath(); ctx.roundRect(cx - w / 2, cy - 8, w, 16, 8); ctx.fill();
  ctx.shadowColor = "transparent";
  ctx.fillStyle = cssVar("--sign-white");
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(String(count), cx, cy + 0.5);
  ctx.restore();
}

// ---- Drawings (same looks as the old DOM marker CSS) ----

const DOT_SIZE = 30; // 24px dot + 2px hard shadow, padded to stay centered on the anchor
const PIN_W = 44, PIN_H = 50; // 42x48 signpost + 2px shadow
const SIGN_SIZE = 38; // 36px day sign + 1px shadow
const PHOTO_SIGN_SIZE = 64; // 50px ringed thumbnail + blurred shadow + count badge
const FLAG_SIZE = 48; // 35px ringed thumbnail + blurred shadow + count badge

// POI resting dot or open signpost pin.
async function drawPoi(kind, ico, color) {
  await iconFont();
  const [w, h] = kind === "pin" ? [PIN_W, PIN_H] : [DOT_SIZE, DOT_SIZE];
  const c = newCanvas(w, h);
  const { ctx } = c;
  const shadow = cssVar("--shadow-color");
  const white = cssVar("--sign-white");
  if (kind === "pin") {
    const flag = (x, y, fw, fh, shoulder) => {
      ctx.beginPath();
      ctx.moveTo(x, y); ctx.lineTo(x + fw, y); ctx.lineTo(x + fw, y + fh * shoulder);
      ctx.lineTo(x + fw / 2, y + fh); ctx.lineTo(x, y + fh * shoulder);
      ctx.closePath(); ctx.fill();
    };
    ctx.fillStyle = shadow; flag(2, 2, 42, 48, 0.66);
    ctx.fillStyle = cssVar("--sign-ink"); flag(0, 0, 42, 48, 0.66);
    ctx.fillStyle = color; flag(3, 3, 36, 39, 0.58);
    ctx.fillStyle = white; drawIcoPath(ctx, ico, 21, 16, 24);
  } else {
    const m = DOT_SIZE / 2;
    ctx.fillStyle = shadow; ctx.beginPath(); ctx.arc(m + 2, m + 2, 12, 0, 2 * Math.PI); ctx.fill();
    ctx.fillStyle = color; ctx.beginPath(); ctx.arc(m, m, 12, 0, 2 * Math.PI); ctx.fill();
    ctx.fillStyle = white; drawIcoPath(ctx, ico, m, m, 16);
  }
  return imageOf(c);
}

// Day-start triangle (trip's first day) / rounded square with one sharp
// corner (other days) pointing at `bearing`, or the trip-end double ring.
async function drawSign(shape, color, dayNumber, bearing, roundTrip) {
  await document.fonts.load(displayFont(14));
  const c = newCanvas(SIGN_SIZE, SIGN_SIZE);
  const { ctx, dpr } = c;
  // Drawn unshadowed first, then stamped with a 1px hard drop shadow as a
  // whole (a per-fill shadow would also land on the inner shapes).
  const s = newCanvas(36, 36);
  const g = s.ctx;
  const pale = paleFill(color);
  const circle = (r) => { g.beginPath(); g.arc(18, 18, r, 0, 2 * Math.PI); g.fill(); };
  const poly = (pts) => { g.beginPath(); pts.forEach(([x, y], i) => i ? g.lineTo(x * 36, y * 36) : g.moveTo(x * 36, y * 36)); g.closePath(); g.fill(); };
  const rotate = (deg) => { g.translate(18, 18); g.rotate(deg * Math.PI / 180); g.translate(-18, -18); };
  if (shape === "ring") {
    g.fillStyle = color; circle(15);
    g.fillStyle = pale; circle(12);
    g.fillStyle = color; circle(9);
    g.fillStyle = pale; circle(6);
  } else if (shape === "triangle") {
    if (!roundTrip) rotate(bearing);
    g.fillStyle = color; poly([[0.5, 0.13], [0.93, 0.87], [0.07, 0.87]]);
    g.fillStyle = pale; poly([[0.5, 0.24], [0.83, 0.82], [0.17, 0.82]]);
    if (!roundTrip) { g.fillStyle = color; circle(3); }
  } else {
    // Rounded square, sharp bottom-left corner; +135deg points it north.
    if (!roundTrip) rotate(bearing + 135);
    const rounded = (x, w, r, sharp) => {
      g.beginPath();
      if (roundTrip) g.arc(18, 18, w / 2, 0, 2 * Math.PI);
      else g.roundRect(x, x, w, w, [r, r, r, sharp]);
      g.fill();
    };
    g.fillStyle = color; rounded(3, 30, 15, 0);
    g.fillStyle = pale; rounded(6, 24, 12, 2);
    g.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
    g.fillStyle = color;
    g.font = displayFont(14);
    g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(String(dayNumber), 18, 18.5);
  }
  ctx.shadowColor = cssVar("--shadow-color");
  ctx.shadowOffsetX = ctx.shadowOffsetY = dpr; // shadow offsets ignore the transform
  ctx.drawImage(s.canvas, 0, 0, 36, 36);
  return imageOf(c);
}

// A day start that absorbed photos, once zoomed in: its earliest photo in
// the start's own pointed shape (circle on a round trip), photo upright,
// day number over it, photo count badged.
async function drawPhotoSign(thumb, count, dayNumber, bearing, roundTrip) {
  const [img] = await Promise.all([loadImage(thumb), document.fonts.load(displayFont(18))]);
  const c = newCanvas(PHOTO_SIGN_SIZE, PHOTO_SIGN_SIZE);
  const { ctx } = c;
  const m = PHOTO_SIGN_SIZE / 2;
  const shapePath = (r) => {
    ctx.beginPath();
    if (roundTrip) { ctx.arc(m, m, r, 0, 2 * Math.PI); return; }
    ctx.save();
    ctx.translate(m, m); ctx.rotate((bearing + 135) * Math.PI / 180);
    ctx.roundRect(-r, -r, 2 * r, 2 * r, [r, r, r, 0]);
    ctx.restore();
  };
  ctx.save();
  ctx.shadowColor = cssVar("--shadow-color"); ctx.shadowBlur = 4; ctx.shadowOffsetX = ctx.shadowOffsetY = 2;
  ctx.fillStyle = cssVar("--sign-white"); shapePath(25); ctx.fill();
  ctx.restore();
  ctx.fillStyle = cssVar("--bg-panel"); shapePath(22); ctx.fill();
  ctx.save(); shapePath(19); ctx.clip(); drawCover(ctx, img, m - 27, m - 27, 54, 54); ctx.restore();
  ctx.save();
  ctx.font = displayFont(18);
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.shadowColor = cssVar("--shadow-color"); ctx.shadowBlur = 2; ctx.shadowOffsetY = 1;
  ctx.fillStyle = cssVar("--sign-white");
  ctx.fillText(String(dayNumber), m, m + 1);
  ctx.restore();
  if (count > 1) drawCountBadge(ctx, count, m + 18, m + 18);
  return imageOf(c);
}

// Leftover-photo cluster: a small rounded-square thumbnail ringed in the
// trip color, photo count badged.
async function drawPhotoFlag(thumb, count, color) {
  const [img] = await Promise.all([loadImage(thumb), document.fonts.load(displayFont(10))]);
  const c = newCanvas(FLAG_SIZE, FLAG_SIZE);
  const { ctx } = c;
  const m = FLAG_SIZE / 2;
  const square = (half, r) => { ctx.beginPath(); ctx.roundRect(m - half, m - half, 2 * half, 2 * half, r); };
  ctx.save();
  ctx.shadowColor = cssVar("--shadow-color"); ctx.shadowBlur = 4; ctx.shadowOffsetX = ctx.shadowOffsetY = 2;
  ctx.fillStyle = color; square(17.5, 7.5); ctx.fill();
  ctx.restore();
  ctx.fillStyle = cssVar("--bg-panel"); square(16, 6); ctx.fill();
  ctx.save(); square(14, 4); ctx.clip(); drawCover(ctx, img, m - 14, m - 14, 28, 28); ctx.restore();
  if (count > 1) drawCountBadge(ctx, count, m + 14, m + 14);
  return imageOf(c);
}

// The trip start/end milestone dot (see showMilestoneDot).
async function drawMilestoneDot() {
  const c = newCanvas(16, 16);
  const { ctx } = c;
  // 14px dot with a 2px pale border, as the old DOM version.
  ctx.fillStyle = "#f7f2e4"; ctx.beginPath(); ctx.arc(8, 8, 7, 0, 2 * Math.PI); ctx.fill();
  ctx.fillStyle = "#ab2328"; ctx.beginPath(); ctx.arc(8, 8, 5, 0, 2 * Math.PI); ctx.fill();
  return imageOf(c);
}

// ---- Features ----

const empty = () => ({ type: "FeatureCollection", features: [] });
const collection = (features) => ({ type: "FeatureCollection", features });
const point = (lat, lon, properties) => ({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties });

function poiFeature(poi, index, color) {
  const ico = poiIcoName(poi);
  const hex = resolveColor(color);
  return point(poi.lat, poi.lon, {
    index,
    img: icon(`poi|${ico}|${hex}`, () => drawPoi("dot", ico, hex)),
    pinImg: icon(`pin|${ico}|${hex}`, () => drawPoi("pin", ico, hex)),
  });
}

// One day-start cluster: the plain sign, or its photo thumbnail when
// `withPhoto`. `rank`: day 1 on top.
function startFeature(trip, cluster, withPhoto) {
  const { track, shape } = cluster.start;
  const roundTrip = isRoundTripTrack(track);
  const bearing = roundTrip ? 0 : Math.round(trackStartBearing(track));
  const day = track._dayNumber;
  let img, photo = -1;
  if (withPhoto) {
    const first = cluster.photos[0];
    photo = first.sourceIndex;
    img = icon(`psign|${trip.id}|${photo}|${cluster.photoCount}|${day}|${bearing}|${roundTrip}`,
      () => drawPhotoSign(first.photo.thumb, cluster.photoCount, day, bearing, roundTrip));
  } else {
    img = icon(`sign|${shape}|${trip._color}|${day}|${bearing}|${roundTrip}`,
      () => drawSign(shape, trip._color, day, bearing, roundTrip));
  }
  return point(cluster.lat, cluster.lon, { trackId: track.id, end: false, photo, img, rank: cluster.rank });
}

function endFeature(trip) {
  const track = trip.tracks[trip.tracks.length - 1];
  const last = track.points[track.points.length - 1];
  const img = icon(`sign|ring|${trip._color}`, () => drawSign("ring", trip._color, 0, 0, false));
  return point(last.lat, last.lon, { trackId: track.id, end: true, photo: -1, img, rank: 0 });
}

function photoFlagFeature(trip, cluster) {
  const first = cluster.photos[0];
  const img = icon(`flag|${trip.id}|${first.sourceIndex}|${cluster.photoCount}`,
    () => drawPhotoFlag(cluster.firstPhoto.thumb, cluster.photoCount, trip._color));
  return point(cluster.lat, cluster.lon, { photo: first.sourceIndex, img, rank: cluster.rank });
}

// ---- Layers ----

const iconLayout = (image) => ({
  "icon-image": image,
  "icon-allow-overlap": true,
  "icon-ignore-placement": true,
  "symbol-sort-key": ["coalesce", ["get", "rank"], 0],
});

// The symbol shader drops a marker whose anchor lies past the rendered
// ground at the horizon (see the calculate_visibility patch noted in
// index.html), but MapLibre's hit-testing still finds it -- the same test
// on the CPU keeps it from being hovered or clicked too. Markers only
// faded behind a hill stay interactive, they're still drawn.
// MapLibre 6 has no public map.transform; the camera's is the same object.
function isShown(feature) {
  const map = state.map;
  return map._camera.transform.isPointOnMapSurface(map.project(feature.geometry.coordinates), map.terrain);
}
const shownFeature = (e) => e.features.find(isShown);

// Call once the track layers exist, so the markers draw on top of them.
export function initMapMarkers() {
  const map = state.map;
  map.setMissingStyleImageResolver(async (id) => {
    const draw = drawers.get(id);
    if (!draw) return;
    const { image, pixelRatio } = await draw();
    if (!map.hasImage(id)) map.addImage(id, image, { pixelRatio });
  });

  const addLayer = (id, source, layout = iconLayout(["get", "img"])) => {
    if (!map.getSource(source)) map.addSource(source, { type: "geojson", data: empty() });
    map.addLayer({ id, type: "symbol", source, layout });
  };
  addLayer("trip-photos", "trip-photos");
  addLayer("base-camps-dot", "base-camps");
  addLayer("trip-pois-dot", "trip-pois");
  // Tip (21, 48) on the coordinate: bottom anchor puts (22, 50) there.
  addLayer("trip-pois-pin", "trip-pois", { ...iconLayout(["get", "pinImg"]), "icon-anchor": "bottom", "icon-offset": [1, 2] });
  addLayer("trip-signs", "trip-signs");
  addLayer("milestone-dot", "milestone-dot");

  map.getSource("base-camps").setData(collection(state.baseCamps.map((p, i) => poiFeature(p, i, "var(--accent-2)"))));
  setSelectedPoi(state.selectedPoiIndex);

  INTERACTIVE_LAYERS.forEach(id => {
    map.on("mousemove", id, (e) => { map.getCanvas().style.cursor = shownFeature(e) ? "pointer" : ""; });
    map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
  });

  map.on("click", "trip-photos", (e) => {
    const f = shownFeature(e);
    if (f) openPhoto(state.activeTripId, f.properties.photo);
  });
  ["trip-pois-dot", "trip-pois-pin"].forEach(id => map.on("click", id, (e) => {
    const f = shownFeature(e);
    if (f) openPoiByIndex(state.activeTripId, f.properties.index, true);
  }));

  map.on("mouseenter", "base-camps-dot", (e) => {
    const f = shownFeature(e);
    if (!f) return;
    const poi = state.baseCamps[f.properties.index];
    beginTrackHover({ lat: poi.lat, lng: poi.lon }, poiIconHtml(poi) + ` ${poi.name || "(senza nome)"}`, trackTooltipOpts(-10));
  });
  map.on("mouseleave", "base-camps-dot", () => endTrackHover());
  map.on("click", "base-camps-dot", (e) => {
    const f = shownFeature(e);
    if (!f) return;
    const poi = state.baseCamps[f.properties.index];
    map.panTo([poi.lon, poi.lat]);
  });

  // Day tooltip + track highlight on hover. mouseenter fires once per layer,
  // not per feature, so neighbouring signs are told apart by hand.
  let hoveredSign = null;
  map.on("mousemove", "trip-signs", (e) => {
    const f = shownFeature(e);
    if (!f) {
      if (hoveredSign) { hoveredSign = null; endTrackHover(); }
      return;
    }
    const { trackId, end } = f.properties;
    const key = `${trackId}|${end}`;
    if (key === hoveredSign) return;
    hoveredSign = key;
    const { trip, track } = state.trackById[trackId];
    const [lon, lat] = f.geometry.coordinates;
    beginTrackHover(
      { lat, lng: lon },
      tripMarkerTooltipHtml(trip, trackSidebarDayNumber(track), end ? track.end_t : track.start_t, track.activity),
      trackTooltipOpts(-10),
      { trackId }
    );
  });
  map.on("mouseleave", "trip-signs", () => { hoveredSign = null; endTrackHover(); });
  // A shown photo wins the click over the day/milestone card.
  map.on("click", "trip-signs", (e) => {
    const f = shownFeature(e);
    if (!f) return;
    const { trackId, end, photo } = f.properties;
    const { trip, track } = state.trackById[trackId];
    if (photo >= 0) openPhoto(trip.id, photo);
    else if (end) openBoundaryMilestone(trip.id, "end");
    else if (track === trip.tracks[0]) openBoundaryMilestone(trip.id, "start");
    else selectDay(trip.id, trackId, { recenter: false });
  });

  updateMapMarkers();
}

// Redraws the active trip's POIs, day-start/end signs and photos (each
// behind its own headbar toggle), nothing otherwise. Photos only show from
// PHOTO_MIN_ZOOM on; there a start that absorbed photos shows its thumbnail
// instead of its plain sign (and stays visible on the photo toggle alone).
export function updateMapMarkers() {
  const map = state.map;
  if (!map.getSource("trip-signs")) return;
  const trip = state.tripById[state.activeTripId];
  const photoShowing = !!trip && state.photosVisible && isPhotoZoom(map.getZoom());

  map.getSource("trip-pois").setData(trip && state.poisVisible
    ? collection(trip.pois.map((p, i) => poiFeature(p, i, trip._color))) : empty());

  const signs = [];
  if (trip) {
    (state.clustersByTrip[trip.id] || []).forEach(cluster => {
      const withPhoto = cluster.hasPhoto && photoShowing;
      if (withPhoto || state.startsVisible) signs.push(startFeature(trip, cluster, withPhoto));
    });
    if (state.startsVisible) signs.push(endFeature(trip));
  }
  map.getSource("trip-signs").setData(collection(signs));

  map.getSource("trip-photos").setData(photoShowing
    ? collection(photoClustersForTrip(trip.id).map(cluster => photoFlagFeature(trip, cluster))) : empty());
}

// Swaps the given POI (index into the active trip's pois, -1 = none) from
// its resting dot to the full signpost pin.
export function setSelectedPoi(index) {
  const map = state.map;
  if (!map.getLayer("trip-pois-pin")) return;
  map.setFilter("trip-pois-dot", ["!=", ["get", "index"], index]);
  map.setFilter("trip-pois-pin", ["==", ["get", "index"], index]);
}

// Marks a trip start/end milestone opened from the POI nav (null = clear).
export function showMilestoneDot(lat, lon) {
  const source = state.map.getSource("milestone-dot");
  if (!source) return;
  source.setData(lat == null ? empty()
    : collection([point(lat, lon, { img: icon("milestone", drawMilestoneDot) })]));
}

// True when a marker is under `point` -- lets the track layer underneath
// ignore events meant for it (DOM markers used to swallow those).
export function markerAt(pt) {
  return state.map.queryRenderedFeatures(pt, { layers: INTERACTIVE_LAYERS }).some(isShown);
}
