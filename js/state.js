// Single shared mutable app state object -- every module imports this same
// instance and reads/writes its fields directly (not reassigned wholesale,
// so the one shared reference stays valid across every importer).
export const state = {
  trips: [],
  baseCamps: [],         // flat POI array from data/base-camps.gpx (or similar trackless
                          // GPX files) -- not a trip, so it lives outside `trips`/`tripById`
                          // and isn't scoped by activeTripId; see build_base_camps in
                          // build_trips.py
  tripById: {},         // tripId -> trip
  trackById: {},        // trackId -> {trip, track}
  colorMode: "trip",
  tripSort: "date",      // "date" | "distance" | "gain" | "days" -- All Trips list order
  tripSortDir: -1,       // 1 = ascending, -1 = descending; flips on re-clicking the active sort
  activeTripId: null,     // null = "All Trips" level
  activeDayId: null,      // null = whole-trip view for activeTripId ("Trip" level); set = "Track" level
  dayLayers: {},         // trackId -> { points, tripId, tripColor, activity, isStartDot, bounds,
                          //              featuresByMode, _currentMode } -- plain data backing the
                          // shared MapLibre tracks-casing/tracks-line/etc sources (see
                          // initTrackLayers in map-layers.js), not a Leaflet layer anymore.
                          // Also holds a "<trackId>-start" entry per track, the degenerate
                          // one-point track rendering its start dot (see buildStartDotLayers)
  chartDayRanges: null,  // Map<dayIndex, {start, end}> index ranges into chartPoints
  clustersByTrip: {},    // tripId -> day-start cluster descriptors (see buildTripClusters),
                          // drawn by updateMapMarkers in map-markers.js
  poisVisible: true,     // headbar toggle -- on top of the trip-scoping in updateMapMarkers
  startsVisible: true,   // headbar toggle -- on top of the trip-scoping in updateMapMarkers
  tracksVisible: true,   // headbar toggle -- see setTracksVisible in map-layers.js
  globeActive: true,     // headbar toggle -- MapLibre projection, "mercator" (flat) vs "globe" (default)
  terrainActive: false,  // headbar toggle -- MapLibre 3D terrain (map.setTerrain()), off by default
  leftoverPhotosByTrip: {},    // tripId -> photo entries the 30m start/POI pass didn't claim
                                // (see buildTripClusters) -- re-clustered by on-screen pixel
                                // distance on every zoom/pan, see buildPhotoPixelClusters.
  hoveredTrackId: null,  // track the persistent selection halo/stroke is narrowed to while hovering it (see showTrackHoverHighlight)
  hoveredTripId: null,   // trip whose every track gets the halo/weight-5 preview while hovering one of its tracks on a different (or no) active trip (see showTripHoverHighlight)
  hoveredHitTrackId: null, // trackId currently under the cursor on the shared tracks-hit layer --
                            // MapLibre only fires one delegated mousemove per layer, not per
                            // feature, so this is how the handler notices "the cursor moved onto a
                            // different track" and re-fires begin/endTrackHover (see
                            // setupTrackEventHandlers in map-layers.js)
  activePoiTripId: null,
  selectedPoiIndex: -1,
  chart: null,
  chartPoints: [],       // unified array backing whatever is currently charted
  map: null,

  eleRange: { min: 0, max: 0 },   // global elevation min/max across every trip -- computed
                                   // build-time (global_ele_stats in build_trips.py), loaded
                                   // via ele_stats in main() (app.js). Fixed once at startup
                                   // so the altimetry color scale never shifts per selection.
  altitudeBuckets: [],     // fine 100m render bands, built from eleRange -- see buildAltitudeBuckets (colors.js)
  altitudeLegendBuckets: [], // coarser <=10-row legend bands -- see buildAltitudeLegendBuckets (colors.js)

  photosByTrip: {},       // tripId -> photos[], each sorted by time
  photosVisible: true,
  selectedPhotoIndex: -1,
  presentationOpen: false,
};
