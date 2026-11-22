// ---- Entry point: wiring + bootstrap ----

import { state } from "./state.js";
import { assignTripColors, buildAltitudeBuckets, buildAltitudeLegendBuckets } from "./colors.js";
import {
  initMap, initTrackLayers, buildDayLayers, buildStartDotLayers, startDotId, tripTrackDrawOrder,
  computeBounds, setTracksVisible, setTerrainActive,
} from "./map-layers.js";
import { buildTripClusterLayer, updateClusterVisibility } from "./clusters.js";
import { initMapMarkers } from "./map-markers.js";
import { renderExploreLegend, setExploreLegendMode, TRIP_SORT_DEFAULT_DIR, TRACK_SORT_DEFAULT_DIR, renderPicker, showAllTripsFooter } from "./sidebar.js";
import { selectAll, selectTrip, switchColorMode, COLOR_MODE_ICONS } from "./selection.js";
import { closePoi, navigatePoi, isPoiNavOpen, openNoteModal, closeNoteModal } from "./poi.js";
import {
  activePhotos, openPhoto, closePhoto, openPresentation, closePresentation, setPhotosVisible,
  clampPresTx, applyPresentationLevel, pres,
} from "./photos.js";
import { themeChartDefaults } from "./chart.js";
import { icoHtml, setChevronIcon } from "./poi-icons.js";

async function loadTrips() {
  // Gzipped by build_trips.py, inflated here so it works on any static host.
  const res = await fetch("data/.generated/trips.json.gz");
  return await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).json();
}

async function loadPhotos() {
  try {
    const res = await fetch("data/.generated/photos.json");
    if (!res.ok) {
      console.warn(`loadPhotos: fetch failed with status ${res.status}`);
      return [];
    }
    const photos = (await res.json()).photos || [];
    photos.sort((a, b) => (a.t || "").localeCompare(b.t || ""));
    return photos;
  } catch (e) {
    console.warn("loadPhotos: failed to load or parse photos.json", e);
    return [];
  }
}

function wireUi() {
  const toggleSidebarOpen = () => document.getElementById("app").classList.toggle("sidebar-open");
  document.getElementById("sidebarToggle").innerHTML = icoHtml("menu");
  document.getElementById("sidebarToggle").addEventListener("click", toggleSidebarOpen);
  // Floating mobile-only twin of the button above -- see index.html's
  // #mobileMenuBtn comment for why the sidebar's own hamburger can't reopen
  // it once it's off-canvas.
  document.getElementById("mobileMenuBtn").innerHTML = icoHtml("menu");
  document.getElementById("mobileMenuBtn").addEventListener("click", toggleSidebarOpen);

  // The app title doubles as the breadcrumb's root crumb.
  const tripTitleEl = document.getElementById("tripTitle");
  tripTitleEl.insertAdjacentHTML("afterbegin", icoHtml("landscape_2_edit"));
  tripTitleEl.addEventListener("click", () => selectAll());

  const colorModePicker = document.getElementById("colorModeToggle");
  const colorModeBtn = document.getElementById("colorModeBtn");
  const colorModeDropdown = document.getElementById("colorModeDropdown");
  colorModeBtn.insertAdjacentHTML("afterbegin", icoHtml(COLOR_MODE_ICONS[state.colorMode]));
  colorModeDropdown.querySelectorAll(".dropdown-item[data-mode]").forEach(btn => {
    btn.insertAdjacentHTML("afterbegin", icoHtml(COLOR_MODE_ICONS[btn.dataset.mode]));
  });
  // The picker's own dropdown escapes #elevationPanel's overflow:hidden
  // (clipping the chart canvas) by being position:fixed -- which means it
  // has to be placed in viewport coordinates by hand, flush against the
  // button's own top edge (the CSS gap to the visible card is baked into
  // .color-mode-dropdown's padding-bottom, so it stays inside this
  // hoverable box instead of a dead zone that would drop :hover).
  function positionColorModeDropdown() {
    const btnRect = colorModeBtn.getBoundingClientRect();
    colorModeDropdown.style.bottom = `${window.innerHeight - btnRect.top}px`;
    colorModeDropdown.style.right = `${window.innerWidth - btnRect.right}px`;
  }
  colorModePicker.addEventListener("mouseenter", positionColorModeDropdown);
  window.addEventListener("resize", () => {
    if (colorModePicker.matches(":hover")) positionColorModeDropdown();
  });
  colorModeDropdown.querySelectorAll("button").forEach(btn => {
    btn.addEventListener("click", () => switchColorMode(btn.dataset.mode));
  });

  setChevronIcon(document.getElementById("pickerChevron"), false);
  document.getElementById("pickerToggle").addEventListener("click", () => {
    const collapsed = document.getElementById("pickerPanel").classList.toggle("collapsed");
    setChevronIcon(document.getElementById("pickerChevron"), collapsed);
  });

  document.querySelectorAll("#tripSort button").forEach(btn => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.sort;
      if (state.tripSort === key) {
        state.tripSortDir *= -1;
      } else {
        state.tripSort = key;
        const defaults = state.activeTripId ? TRACK_SORT_DEFAULT_DIR : TRIP_SORT_DEFAULT_DIR;
        state.tripSortDir = defaults[key];
      }
      renderPicker();
    });
  });

  setChevronIcon(document.getElementById("elevationCollapse"), false);
  document.getElementById("elevationCollapse").addEventListener("click", () => {
    document.getElementById("app").classList.toggle("elevation-collapsed");
    // Map padding re-centering is handled continuously by the
    // ResizeObserver on #elevationPanel itself (see initMap) -- only the
    // chart needs this one-off deferred resize.
    setTimeout(() => { if (state.chart) state.chart.resize(); }, 220);
  });

  setChevronIcon(document.getElementById("exploreModeChevron"), true);
  document.getElementById("exploreModeToggle").addEventListener("click", () => {
    const collapsed = document.getElementById("exploreModePanel").classList.toggle("collapsed");
    setChevronIcon(document.getElementById("exploreModeChevron"), collapsed);
  });

  // Esplora-dati's own tabs only swap which legend is displayed here for
  // browsing -- deliberately not switchColorMode, so they never repaint
  // the map/chart (that's the footer's real #colorModeToggle, wired above).
  document.querySelectorAll("#exploreLegendTabs button").forEach(btn => {
    btn.addEventListener("click", () => {
      setExploreLegendMode(btn.dataset.mode);
    });
  });

  setChevronIcon(document.getElementById("poiListChevron"), true);
  document.getElementById("poiListToggle").addEventListener("click", () => {
    const collapsed = document.getElementById("poiListPanel").classList.toggle("collapsed");
    setChevronIcon(document.getElementById("poiListChevron"), collapsed);
  });

  document.getElementById("poiClose").innerHTML = icoHtml("close");
  document.getElementById("poiClose").addEventListener("click", closePoi);
  setChevronIcon(document.getElementById("poiCollapse"), false);
  document.getElementById("poiCollapse").addEventListener("click", () => {
    const detail = document.getElementById("poiDetail");
    const collapsed = detail.classList.toggle("collapsed");
    setChevronIcon(document.getElementById("poiCollapse"), collapsed);
  });
  document.getElementById("poiPrev").addEventListener("click", () => navigatePoi(-1));
  document.getElementById("poiNext").addEventListener("click", () => navigatePoi(1));

  document.getElementById("noteModalClose").innerHTML = icoHtml("close");
  document.getElementById("noteModalClose").addEventListener("click", closeNoteModal);
  document.getElementById("noteModal").addEventListener("click", (e) => {
    if (e.target.id === "noteModal") closeNoteModal();
  });

  // Headbar layer toggles -- each flips its own boolean and re-runs the
  // matching visibility function, which still layers the trip-scoping
  // (only the active trip's group) on top of the toggle.
  function wireHeadbarToggle(id, icon, label, onToggle) {
    const btn = document.getElementById(id);
    btn.innerHTML = `${icoHtml(icon)}<span class="topbar-toggle-label">${label}</span>`;
    btn.addEventListener("click", () => {
      const active = onToggle();
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }
  wireHeadbarToggle("toggleTracks", "timeline", "Tracce", () => {
    state.tracksVisible = !state.tracksVisible;
    setTracksVisible(state.tracksVisible);
    return state.tracksVisible;
  });
  wireHeadbarToggle("toggleStarts", "flag", "Tappe", () => {
    state.startsVisible = !state.startsVisible;
    updateClusterVisibility();
    return state.startsVisible;
  });
  wireHeadbarToggle("togglePois", "location_on", "Posti", () => {
    state.poisVisible = !state.poisVisible;
    updateClusterVisibility();
    return state.poisVisible;
  });
  wireHeadbarToggle("togglePhotos", "photo_camera", "Foto", () => {
    setPhotosVisible(!state.photosVisible);
    return state.photosVisible;
  });
  wireHeadbarToggle("toggleGlobe", "globe", "Globo", () => {
    state.globeActive = !state.globeActive;
    state.map.setProjection({ type: state.globeActive ? "globe" : "mercator" });
    return state.globeActive;
  });
  wireHeadbarToggle("toggleTerrain", "3d_2", "Rilievo 3D", () => {
    setTerrainActive(state.map, !state.terrainActive);
    return state.terrainActive;
  });
  // Same "needs an API key" lotus as the MapTiler rows in the layer list.
  document.getElementById("toggleTerrain").insertAdjacentHTML("beforeend",
    `<span class="layer-switcher-row-keyicon" title="Richiede una chiave API">${icoHtml("spa")}</span>`);
  // Keeps this button's active class in sync with state.terrainActive
  // whenever setTerrainActive() fires "terraintoggle" (js/map-layers.js).
  state.map.on("terraintoggle", ({active}) => {
    const btn = document.getElementById("toggleTerrain");
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("photoLightbox").addEventListener("click", closePhoto);
  document.getElementById("photoLightboxClose").innerHTML = icoHtml("close");
  document.getElementById("photoLightboxClose").addEventListener("click", (e) => { e.stopPropagation(); closePhoto(); });
  document.getElementById("photoLightboxBody").addEventListener("click", (e) => e.stopPropagation());
  document.getElementById("photoLightboxImg").addEventListener("click", openPresentation);
  document.getElementById("photoLightboxPrev").innerHTML = icoHtml("arrow_back_ios");
  document.getElementById("photoLightboxNext").innerHTML = icoHtml("arrow_forward_ios");
  document.getElementById("photoLightboxPanoBadge").innerHTML = icoHtml("360");
  document.getElementById("photoLightboxPrev").addEventListener("click", (e) => {
    e.stopPropagation();
    if (state.selectedPhotoIndex < 0) return;
    const newIndex = Math.max(0, state.selectedPhotoIndex - 1);
    openPhoto(state.activeTripId, newIndex);
  });
  document.getElementById("photoLightboxNext").addEventListener("click", (e) => {
    e.stopPropagation();
    if (state.selectedPhotoIndex < 0) return;
    const photos = activePhotos();
    const newIndex = Math.min(photos.length - 1, state.selectedPhotoIndex + 1);
    openPhoto(state.activeTripId, newIndex);
  });
  document.getElementById("photoPresentationClose").innerHTML = icoHtml("close");
  document.getElementById("photoPresentationPrev").innerHTML = icoHtml("arrow_back_ios");
  document.getElementById("photoPresentationNext").innerHTML = icoHtml("arrow_forward_ios");
  document.getElementById("photoPresentationClose").addEventListener("click", (e) => {
    e.stopPropagation();
    closePresentation();
  });
  document.getElementById("photoPresentationPrev").addEventListener("click", (e) => {
    e.stopPropagation();
    if (state.selectedPhotoIndex < 0) return;
    openPhoto(state.activeTripId, Math.max(0, state.selectedPhotoIndex - 1));
  });
  document.getElementById("photoPresentationNext").addEventListener("click", (e) => {
    e.stopPropagation();
    if (state.selectedPhotoIndex < 0) return;
    const photos = activePhotos();
    openPhoto(state.activeTripId, Math.min(photos.length - 1, state.selectedPhotoIndex + 1));
  });

  // Drag-to-pan and auto-hide UI in presentation mode.
  (function () {
    const el = document.getElementById("photoPresentation");
    const img = document.getElementById("photoPresentationImg");
    let dragActive = false, dragX = 0, dragY = 0, didDrag = false;
    let uiTimer = null;

    function showUI() {
      el.classList.add("ui-active");
      clearTimeout(uiTimer);
      uiTimer = setTimeout(() => el.classList.remove("ui-active"), 3000);
    }

    el.addEventListener("mousemove", showUI);

    // Pointer cursor over the left/right nav zones (like hovering a real
    // button), overriding the zoom-in/zoom-out cursor that otherwise
    // covers the whole presentation area -- inline style beats the
    // .zoom-in-next/.zoom-out-next CSS classes' cursor, and clearing it
    // (empty string) lets those classes take back over outside the zones.
    el.addEventListener("mousemove", (e) => {
      const zone = sideZoneWidth();
      const inSideZone = zone > 0 && (e.clientX < zone || e.clientX > window.innerWidth - zone);
      el.style.cursor = inSideZone ? "pointer" : "";
    });

    el.addEventListener("mousedown", (e) => {
      if (!state.presentationOpen) return;
      if (e.button !== 0) return;
      if (e.target.tagName === "BUTTON") return;
      dragActive = true; didDrag = false;
      dragX = e.clientX; dragY = e.clientY;
      el.classList.add("dragging");
    });

    window.addEventListener("mousemove", (e) => {
      if (!dragActive) return;
      const dx = e.clientX - dragX;
      const dy = e.clientY - dragY;
      dragX = e.clientX; dragY = e.clientY;
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) didDrag = true;
      if (el.classList.contains("panorama")) {
        el.scrollLeft -= dx;
      } else if (el.classList.contains("tall-fit")) {
        el.scrollTop -= dy;
      } else if (pres.zoom > pres.baseZoom) {
        pres.tx += dx;
        pres.ty += dy;
        clampPresTx();
        img.style.transform = `translate(${pres.tx}px,${pres.ty}px) scale(${pres.zoom})`;
      }
    });

    // Left/right click-to-navigate zones, sized like the letterbox bars a
    // 4:3 photo would get on a 16:9 screen -- not actual bars (any photo's
    // real aspect ratio is irrelevant here), just a familiar-feeling
    // fixed proportion for "click the edge of the screen to go prev/next"
    // that's wider than the small prev/next buttons alone.
    function sideZoneWidth() {
      const vw = window.innerWidth, vh = window.innerHeight;
      return Math.max(0, (vw - vh * 4 / 3) / 2);
    }

    window.addEventListener("mouseup", (e) => {
      if (!dragActive) return;
      const wasDrag = didDrag;
      dragActive = false;
      el.classList.remove("dragging");
      if (!wasDrag && state.presentationOpen && img.naturalWidth > 0) {
        const zone = sideZoneWidth();
        if (zone > 0 && e.clientX < zone) {
          if (state.selectedPhotoIndex > 0) openPhoto(state.activeTripId, state.selectedPhotoIndex - 1);
          return;
        }
        if (zone > 0 && e.clientX > window.innerWidth - zone) {
          const photos = activePhotos();
          if (state.selectedPhotoIndex < photos.length - 1) openPhoto(state.activeTripId, state.selectedPhotoIndex + 1);
          return;
        }
        pres.level = 1 - pres.level;
        pres.zoom = 1; pres.tx = 0; pres.ty = 0;
        img.style.transform = "";
        applyPresentationLevel(img);
      }
    });
  }());
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && state.presentationOpen) closePresentation();
  });
  document.getElementById("photoPresentation").addEventListener("wheel", (e) => {
    if (!state.presentationOpen) return;
    e.preventDefault();
    const el = document.getElementById("photoPresentation");
    const img = document.getElementById("photoPresentationImg");

    // Horizontal scroll: trackpad swipe L/R or shift+wheel.
    const isHoriz = e.shiftKey || (e.deltaX !== 0 && Math.abs(e.deltaX) >= Math.abs(e.deltaY));
    if (isHoriz) {
      const delta = e.shiftKey ? e.deltaY : e.deltaX;
      if (el.classList.contains("panorama")) {
        el.scrollLeft += delta;
      } else if (el.classList.contains("tall-fit")) {
        el.scrollTop += delta;
      } else if (pres.zoom > 1) {
        pres.tx -= delta;
        clampPresTx();
        img.style.transform = `translate(${pres.tx}px,${pres.ty}px) scale(${pres.zoom})`;
      }
      return;
    }

    // Seamlessly exit scroll-layout modes into transform-based zoom.
    if (el.classList.contains("panorama")) {
      const containH = window.innerWidth * img.naturalHeight / img.naturalWidth;
      pres.baseZoom = window.innerHeight / containH;
      pres.zoom = pres.baseZoom;
      pres.tx = 0; pres.ty = 0;
      el.classList.remove("panorama");
      el.scrollLeft = 0;
      img.style.transform = `scale(${pres.zoom})`;
    } else if (el.classList.contains("tall-fit")) {
      const containW = window.innerHeight * img.naturalWidth / img.naturalHeight;
      pres.baseZoom = window.innerWidth / containW;
      pres.zoom = pres.baseZoom;
      pres.tx = 0; pres.ty = 0;
      el.classList.remove("tall-fit");
      el.scrollTop = 0;
      img.style.transform = `scale(${pres.zoom})`;
    }

    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    const rawZoom = pres.zoom * factor;

    // Zoomed all the way out: snap to whichever level shows the full width (contain = scale 1).
    if (rawZoom <= 1) {
      const ir = img.naturalWidth / img.naturalHeight;
      pres.level = ir > window.innerWidth / window.innerHeight ? 1 : 0;
      applyPresentationLevel(img);
      return;
    }

    const newZoom = Math.min(10, rawZoom);
    const rect = img.getBoundingClientRect();
    const imgCx = rect.left + rect.width / 2;
    const imgCy = rect.top + rect.height / 2;
    const dx = (e.clientX - imgCx) / pres.zoom;
    const dy = (e.clientY - imgCy) / pres.zoom;
    const layoutCx = imgCx - pres.tx;
    const layoutCy = imgCy - pres.ty;

    pres.zoom = newZoom;
    pres.tx = e.clientX - dx * newZoom - layoutCx;
    pres.ty = e.clientY - dy * newZoom - layoutCy;
    img.style.transform = `translate(${pres.tx}px,${pres.ty}px) scale(${pres.zoom})`;
  }, { passive: false });

  document.addEventListener("keydown", (e) => {
    // The note modal takes priority, then presentation, then the photo lightbox, then POI navigation.
    if (!document.getElementById("noteModal").classList.contains("hidden")) {
      if (e.key === "Escape") closeNoteModal();
      return;
    }
    if (state.presentationOpen) {
      const photos = activePhotos();
      if (e.key === "ArrowLeft") {
        openPhoto(state.activeTripId, Math.max(0, state.selectedPhotoIndex - 1));
      } else if (e.key === "ArrowRight") {
        openPhoto(state.activeTripId, Math.min(photos.length - 1, state.selectedPhotoIndex + 1));
      } else if (e.key === "Escape") closePresentation();
      return;
    }
    if (state.selectedPhotoIndex >= 0) {
      const photos = activePhotos();
      if (e.key === "ArrowLeft") {
        const newIndex = Math.max(0, state.selectedPhotoIndex - 1);
        openPhoto(state.activeTripId, newIndex);
      }
      else if (e.key === "ArrowRight") {
        const newIndex = Math.min(photos.length - 1, state.selectedPhotoIndex + 1);
        openPhoto(state.activeTripId, newIndex);
      }
      else if (e.key === "Escape") closePhoto();
      return;
    }
    if (!isPoiNavOpen()) return;
    if (e.key === "ArrowLeft") navigatePoi(-1);
    else if (e.key === "ArrowRight") navigatePoi(1);
    else if (e.key === "Escape") closePoi();
  });
}

async function main() {
  themeChartDefaults();
  const { trips, base_camps, ele_stats } = await loadTrips();
  state.trips = trips;
  state.baseCamps = base_camps || [];
  assignTripColors(trips);
  state.eleRange = ele_stats;
  state.altitudeBuckets = buildAltitudeBuckets(state.eleRange.min, state.eleRange.max, state.eleRange.p995);
  state.altitudeLegendBuckets = buildAltitudeLegendBuckets(state.eleRange.min, state.eleRange.max, state.eleRange.p995);

  trips.forEach((trip, i) => {
    trip._buildIndex = i; // matches the trip index `points[*].near` refers to (see build_trips.py)
    state.tripById[trip.id] = trip;
    trip.tracks.forEach((track, idx) => {
      track._dayNumber = idx + 1; // 1-based sequential day, independent of track.name
      state.trackById[track.id] = { trip, track };
    });
  });

  // Computed straight from the raw trip data (state.dayLayers doesn't
  // exist yet -- that's only built below) so the map can open already
  // framed on every trip's real extent, with no gliding fit-bounds
  // animation once tracks load later (see initMap's own bounds param).
  const allPoints = [].concat(...trips.map(trip => [].concat(...trip.tracks.map(t => t.points))));
  const bounds = allPoints.length ? computeBounds(allPoints) : null;
  const map = initMap(bounds);

  // Photos are loaded before any markers are built (traded off against a
  // small delay to first paint of the start/POI markers) so
  // buildTripClusterLayer can fold each trip's photos into its unified
  // start/POI/photo clustering pass in one go, rather than needing a
  // second marker-rebuild pass once photos land later.
  const photos = await loadPhotos();
  const photosByTrip = {};
  photos.forEach(photo => {
    if (!photo.trip_id) return;
    (photosByTrip[photo.trip_id] || (photosByTrip[photo.trip_id] = [])).push(photo);
  });
  Object.values(photosByTrip).forEach(list => list.sort((a, b) => (a.t || "").localeCompare(b.t || "")));
  state.photosByTrip = photosByTrip;

  trips.forEach(trip => {
    tripTrackDrawOrder(trip).forEach(track => {
      state.dayLayers[track.id] = buildDayLayers(trip, track);
    });
    buildTripClusterLayer(trip, photosByTrip[trip.id] || []);
  });
  // Start dots are registered in a second pass, after every trip's tracks
  // -- no longer a real draw-order concern (see tracks-overlay-trip/
  // tracks-overlay-selected in map-layers.js), just preserved for parity
  // with how the original per-trip/per-track iteration was structured.
  trips.forEach(trip => {
    trip.tracks.forEach(track => {
      state.dayLayers[startDotId(track.id)] = buildStartDotLayers(trip, track);
    });
  });
  // Builds and adds every MapLibre source/layer backing track rendering
  // now that state.dayLayers is fully populated -- see initTrackLayers.
  // Awaited since MapLibre can't add sources/layers until the map's style
  // has finished loading, which selectAll()/applyColorMode() right below
  // assume has already happened (they read/write those sources directly).
  await initTrackLayers();
  initMapMarkers();
  // Re-applies the current terrain on/off state now that the track/halo
  // layers actually exist -- covers the (unlikely but possible) case where
  // the user toggled terrain before this finished, which setTerrainActive's
  // own per-layer map.getLayer() guard would have silently skipped.
  setTerrainActive(state.map, state.terrainActive);

  renderExploreLegend();
  wireUi();
  showAllTripsFooter();

  const togglePhotosBtn = document.getElementById("togglePhotos");
  togglePhotosBtn.classList.toggle("hidden", photos.length === 0);
  if (photos.length) {
    togglePhotosBtn.classList.add("active");
    togglePhotosBtn.setAttribute("aria-pressed", "true");
  }

  if (trips.length) {
    selectAll();
  } else {
    map.jumpTo({ center: [11, 46], zoom: 10 });
  }
}


main();
