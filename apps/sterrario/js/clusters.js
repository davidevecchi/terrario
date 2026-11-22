// ---- Unified priority-based marker clustering (start > photo; POIs never cluster) ----
//
// The map used to render three completely independent marker families --
// trip/day starts, POIs, photos -- each its own layer group. At dense
// zoom levels or dense photo spots they'd visually collide with no shared
// spatial de-duplication. This instead does one manual clustering pass per
// trip, per anchor checking on-screen pixel distance first
// (CLUSTER_RADIUS_PX) and falling back to the real-world 30m radius from
// haversineM (CLUSTER_RADIUS_M) only when nothing's in pixel range, so the
// map shows one clean marker per visually-close spot, previewing whichever
// content is most relevant there. Because the pixel check depends on the
// map's live zoom, this whole pass is rebuilt on every zoomend (see
// refreshActiveTripClusterLayer) instead of computed once -- day-start
// markers can now merge into a nearby photo, or split back apart, as the
// user zooms. POIs are deliberately excluded from all of this: every POI
// always gets its own standalone marker, never merged into a start marker
// and never absorbing a photo, so a POI's identity/icon is never hidden
// behind someone else's marker.
//
// Photos that land within range of a start stay part of that same unified
// pass -- they're clearly "about" that place. Every other photo (the bulk
// of a typical trip's roll, including any near a POI, since POIs never
// claim photos) used to also self-cluster by the same 30m rule, but that
// reads as clutter: dense photo spans hide the track under a wall of
// overlapping thumbnails while sparse ones scatter pins the 30m radius
// doesn't merge. Those leftovers now get their own pixel-based clustering
// pass instead (buildPhotoPixelClusters), which recomputes on every
// zoom/pan (see hookPhotoClusterZoomRefresh) so density on screen -- not
// real-world distance -- decides how many markers show.
//
// Photos never render below PHOTO_MIN_ZOOM, however they were clustered.
// Below that zoom the map looks exactly like it did before this feature
// existed -- plain start signs and POI dots, no thumbnails -- since at
// that scale a photo pin can't be pinpointed to a real spot anyway and
// only adds clutter.

import { state } from "./state.js";
import { haversineM } from "./geo.js";
import { ACTIVITY_ICON } from "./colors.js";
import { updateMapMarkers } from "./map-markers.js";

const CLUSTER_RADIUS_M = 30;

// Pixel radius the unified start/POI/photo pass (pass 1/2 below) now
// checks *first*, before falling back to CLUSTER_RADIUS_M -- so on-screen
// density takes precedence over real-world distance whenever the two
// disagree (e.g. two starts far apart in real terms but visually on top of
// each other at a low zoom still merge). Recomputing this pass's anchor
// membership needs the map's live zoom, so the whole pass -- not just
// photo icons -- is now rebuilt on every zoomend (see
// refreshActiveTripClusterLayer/onPhotoClusterZoomEnd) instead of staying
// fixed once built like it used to.
const CLUSTER_RADIUS_PX = 60;

// Leftover-photo pixel clustering (pass 3 replacement) -- see the module
// comment above for why this is separate from the 30m start/POI pass.
const PHOTO_CLUSTER_RADIUS_PX = 60;
// Below this zoom, no photo markers show at all -- neither the leftover
// pixel-clusters nor the thumbnail on a start/POI cluster that absorbed a
// photo. See the module comment above.
const PHOTO_MIN_ZOOM = 12;
export const isPhotoZoom = (zoom) => typeof zoom === "number" && zoom >= PHOTO_MIN_ZOOM;

// Returns { clusters, leftoverPhotos }, no Marker/DOM objects, so the
// clustering logic itself stays easy to reason about independent of the
// map's own object model -- it does, however, need the live `map` to
// project anchors into screen pixels for its pixel-first check (see
// nearestAnchor below), so unlike before it is NOT independent of the
// map's current camera state. First-in-order-wins (each photo attaches to
// its nearest start), NOT nearest-wins -- when two starts are both in
// range of the same photo, the earlier one in iteration order (day/rank
// order) claims it even if another start is technically closer. Photos no
// start claims are returned as `leftoverPhotos`, unclustered -- see
// buildPhotoPixelClusters for how those get grouped instead. POIs never
// participate as anchors or candidates here -- every POI always gets its
// own standalone marker (see the module comment above). The trip's own end
// ("ring") marker is never a candidate here either -- always rendered
// standalone by buildTripClusterLayer, same as before.
export function buildTripClusters(trip, photos, map) {
  const starts = [];
  trip.tracks.forEach((track, idx) => {
    if (idx === 0) {
      starts.push({ track, idx, shape: "triangle" });
    } else if (ACTIVITY_ICON[track.activity]) {
      starts.push({ track, idx, shape: "square" });
    }
  });
  starts.sort((a, b) => (a.track.start_t || "").localeCompare(b.track.start_t || ""));
  starts.forEach(s => {
    s.lat = s.track.points[0].lat; s.lon = s.track.points[0].lon;
    s.poiIndices = []; s.photoList = [];
  });

  // sourceIndex is the photo's own index into `photos` -- the exact same
  // array as state.photosByTrip[trip.id], so it doubles as the index
  // openPhoto(tripId, index) expects, untouched by this function's own
  // (re-)sort by time.
  const photoEntries = photos
    .map((photo, sourceIndex) => ({ photo, sourceIndex }))
    .filter(e => e.photo.trip_id === trip.id)
    .sort((a, b) => (a.photo.t || "").localeCompare(b.photo.t || ""));

  const claimedPhoto = new Set();
  const clusters = [];

  function makeCluster({ type, lat, lon, hasStart, hasPoi, hasPhoto, start, poiIndices, poiIndex, photoList, rank }) {
    const sortedPhotos = photoList.slice().sort((a, b) => (a.photo.t || "").localeCompare(b.photo.t || ""));
    return {
      type, lat, lon, hasStart, hasPoi, hasPhoto,
      start: start || null,
      dayNumber: start ? start.track._dayNumber : null,
      poiIndices: poiIndices || (poiIndex != null ? [poiIndex] : []),
      poiIndex: poiIndex != null ? poiIndex : null,
      photos: sortedPhotos,
      firstPhoto: sortedPhotos.length ? sortedPhotos[0].photo : null,
      photoCount: sortedPhotos.length,
      rank,
    };
  }

  // Finds the first of `anchors` (in iteration order) within
  // CLUSTER_RADIUS_PX on-screen pixels of (lat, lon), falling back to the
  // first within CLUSTER_RADIUS_M real-world meters if none qualify by
  // pixels -- shared by both passes below so "first in order, not
  // nearest" is enforced the same way for POIs and photos alike, in both
  // the pixel and the meter pass. Order, not distance, breaks ties within
  // each pass: if two anchors are both in range, the earlier one in the
  // `anchors` array wins even when the later one is technically closer.
  // The pixel pass runs to completion over every anchor before the meter
  // pass is even tried, so pixel proximity always wins over real-world
  // proximity when the two disagree.
  function nearestAnchor(anchors, lat, lon) {
    const pt = map.project([lon, lat]);
    for (const a of anchors) {
      const apt = map.project([a.lon, a.lat]);
      if (Math.hypot(pt.x - apt.x, pt.y - apt.y) <= CLUSTER_RADIUS_PX) return a;
    }
    for (const a of anchors) {
      if (haversineM(a.lat, a.lon, lat, lon) <= CLUSTER_RADIUS_M) return a;
    }
    return null;
  }

  // POIs never merge into a start or absorb photos (see js/map-markers.js),
  // so only `starts` are candidate anchors for pass 2 below.
  // Pass 2: each photo attaches to its nearest remaining anchor -- a start
  // only, since POIs never absorb photos -- pixel radius first, then 30m.
  const anchors = starts;
  photoEntries.forEach(pe => {
    const anchor = nearestAnchor(anchors, pe.photo.lat, pe.photo.lon);
    if (anchor) {
      claimedPhoto.add(pe.sourceIndex);
      anchor.photoList.push(pe);
    }
  });

  starts.forEach(start => {
    clusters.push(makeCluster({
      type: "start", lat: start.lat, lon: start.lon,
      hasStart: true, hasPoi: start.poiIndices.length > 0, hasPhoto: start.photoList.length > 0,
      start, poiIndices: start.poiIndices, photoList: start.photoList,
      rank: trip.tracks.length - 1 - start.idx, // day 1 ranks highest (front-most)
    }));
  });

  // Whatever photos no anchor claimed don't self-cluster here by the same
  // rule (see the module comment) -- they're returned as-is and
  // handed to buildPhotoPixelClusters instead, which re-clusters them by
  // on-screen pixel distance every time the map zooms/pans.
  const leftoverPhotos = photoEntries.filter(pe => !claimedPhoto.has(pe.sourceIndex));

  return { clusters, leftoverPhotos };
}

// Clusters (and their leftover photos) for one trip, kept in state for
// js/map-markers.js to draw. Callable more than once for the same trip --
// refreshActiveTripClusterLayer re-invokes this on every zoomend (and on
// trip switch), since pixel proximity, not just real-world distance,
// decides anchor membership (see the module comment above).
export function buildTripClusterLayer(trip, photos) {
  const { clusters, leftoverPhotos } = buildTripClusters(trip, photos, state.map);
  state.clustersByTrip[trip.id] = clusters;
  state.leftoverPhotosByTrip[trip.id] = leftoverPhotos;
  hookClusterZoomRefresh();
}

// ---- Leftover-photo pixel clustering (declutter pass replacing the old
// 30m self-clustering -- see the module comment at the top of this file)

// Anchor-based greedy clustering, same shape as the old 30m pass-3, but
// measured in on-screen pixels (map.project, current zoom) so it reflects
// visual density instead of real-world distance -- rebuilt from scratch on
// every zoom change (see hookPhotoClusterZoomRefresh) rather than cached,
// since the same photos cluster differently at every zoom.
function buildPhotoPixelClusters(map, leftoverPhotos, totalPhotoCount) {
  const pts = leftoverPhotos.map(pe => map.project([pe.photo.lon, pe.photo.lat]));
  const claimed = new Set();
  const pixelClusters = [];
  // Bucket every point into a PHOTO_CLUSTER_RADIUS_PX-sized grid cell first,
  // so each anchor only has to check the ~9 neighboring cells instead of
  // every other leftover photo -- this pass reruns on every zoom/pan (see
  // hookPhotoClusterZoomRefresh), so the naive all-pairs check would get
  // quadratically slower as a trip's leftover-photo count grows.
  const cellOf = (pt) => `${Math.floor(pt.x / PHOTO_CLUSTER_RADIUS_PX)},${Math.floor(pt.y / PHOTO_CLUSTER_RADIUS_PX)}`;
  const grid = new Map();
  pts.forEach((pt, i) => {
    const key = cellOf(pt);
    if (!grid.has(key)) grid.set(key, []);
    grid.get(key).push(i);
  });
  leftoverPhotos.forEach((anchorPe, i) => {
    if (claimed.has(i)) return;
    claimed.add(i);
    const photoList = [anchorPe];
    const [cx, cy] = cellOf(pts[i]).split(",").map(Number);
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        const neighbors = grid.get(`${cx + dx},${cy + dy}`);
        if (!neighbors) continue;
        neighbors.forEach(j => {
          if (claimed.has(j)) return;
          // Not .distanceTo() -- map.project()'s returned Point isn't a
          // guaranteed-stable public API beyond its own .x/.y.
          if (Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) <= PHOTO_CLUSTER_RADIUS_PX) {
            claimed.add(j);
            photoList.push(leftoverPhotos[j]);
          }
        });
      }
    }
    const sortedPhotos = photoList.slice().sort((a, b) => (a.photo.t || "").localeCompare(b.photo.t || ""));
    const centroidLat = photoList.reduce((sum, pe) => sum + pe.photo.lat, 0) / photoList.length;
    const centroidLon = photoList.reduce((sum, pe) => sum + pe.photo.lon, 0) / photoList.length;
    pixelClusters.push({
      lat: centroidLat, lon: centroidLon,
      photos: sortedPhotos,
      firstPhoto: sortedPhotos[0].photo,
      photoCount: sortedPhotos.length,
      // Scaled against the trip's *total* photo count (not leftoverPhotos'
      // own, smaller length) so this stays consistent with the start
      // clusters' own rank -- sourceIndex indexes into the
      // full per-trip photos array, so scaling against a shorter length
      // would send rank deeply negative for early-index leftover photos.
      rank: totalPhotoCount - 1 - anchorPe.sourceIndex,
    });
  });
  return pixelClusters;
}

// The active trip's leftover photos, pixel-clustered at the current zoom --
// none below PHOTO_MIN_ZOOM.
export function photoClustersForTrip(tripId) {
  if (!isPhotoZoom(state.map.getZoom())) return [];
  const totalPhotoCount = (state.photosByTrip[tripId] || []).length;
  return buildPhotoPixelClusters(state.map, state.leftoverPhotosByTrip[tripId] || [], totalPhotoCount);
}

// Rebuilds the active trip's whole start/photo cluster pass from scratch
// at the map's current zoom (see buildTripClusters' pixel-first anchor
// check) and redraws. Only the active trip needs this -- every other
// trip's markers stay hidden regardless, and get rebuilt the moment they
// become active (see selectTrip/selectDay in selection.js).
export function refreshActiveTripClusterLayer() {
  const trip = state.tripById[state.activeTripId];
  if (trip) buildTripClusterLayer(trip, state.photosByTrip[trip.id] || []);
  updateClusterVisibility();
}

let clusterZoomHooked = false;
function hookClusterZoomRefresh() {
  if (clusterZoomHooked) return;
  clusterZoomHooked = true;
  state.map.on("zoomend", refreshActiveTripClusterLayer);
}

// Waypoints, trip/day starts, and photos only make sense in the context of
// a single trip -- at the "all trips" level they'd just be a wall of
// overlapping pins -- so only the active trip's are drawn, each family
// behind its own headbar toggle (see updateMapMarkers).
export function updateClusterVisibility() {
  updateMapMarkers();
}
