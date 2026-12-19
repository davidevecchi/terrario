// ---- POIs: list panel, signpost navigation, note modal ----

import { state } from "./state.js";
import { poiIconHtml, boundaryIconHtml, stripHashTags, icoHtml } from "./poi-icons.js";
import {
  computeTripMilestones, poisForTrack, nearestTrackForPoi, milestoneShortLabel,
  findNextSign, trackSidebarDayNumber,
} from "./geo.js";
import { fmtSignDistKm } from "./format.js";
import { tripMarkerTooltipHtml } from "./map-layers.js";
import { showPinnedTooltip, hidePinnedTooltip } from "../engine/js/map.js";
import { setSelectedPoi, showMilestoneDot } from "./map-markers.js";

// Milestone-nav context: which trip/list/position is shown.
let navTripId = null;
let navMilestones = [];
let navIndex = -1;
export const isPoiNavOpen = () => navIndex >= 0;

export function openBoundaryMilestone(tripId, end) {
  const milestones = computeTripMilestones(state.tripById[tripId]);
  const idx = end === "start" ? 0 : milestones.length - 1;
  showMilestone(tripId, milestones, idx, true);
}

export function renderPoiListFor(tripId) {
  state.activePoiTripId = tripId;
  const trip = state.tripById[tripId];
  document.getElementById("poiListLabel").textContent = `Posti`;
  const ul = document.getElementById("poiList");
  ul.innerHTML = "";
  document.getElementById("poiCount").textContent = trip.pois.length;
  if (navIndex >= 0) closePoi();
  trip.pois.forEach((poi, i) => {
    const li = document.createElement("li");
    li.className = "poi-item";
    li.innerHTML = `<span class="icon">${poiIconHtml(poi)}</span><span class="poi-name">${poi.name || "(senza nome)"}</span>`;
    li.addEventListener("click", () => openPoiByIndex(tripId, i, true));
    ul.appendChild(li);
  });
}

// Opens a real POI by its index in trip.pois, building the signpost
// prev/next list for the whole trip in original GPX order.
export function openPoiByIndex(tripId, index, pan) {
  const trip = state.tripById[tripId];
  if (!trip.pois[index]) return;
  const milestones = computeTripMilestones(trip);
  const idx = milestones.findIndex(m => m.kind === "poi" && m.poiIndex === index);
  showMilestone(tripId, milestones, idx, pan);
}

export function navigatePoi(delta) {
  if (!navTripId || navIndex < 0) return;
  const newIdx = navIndex + delta;
  if (newIdx < 0 || newIdx >= navMilestones.length) return;
  showMilestone(navTripId, navMilestones, newIdx, true);
}

export function showMilestone(tripId, milestones, idx, pan) {
  const trip = state.tripById[tripId];
  const m = milestones[idx];

  // Unhighlight whatever POI was previously shown, and drop any milestone dot.
  showMilestoneDot(null);
  setSelectedPoi(-1);
  state.selectedPoiIndex = -1;
  state.activePoiTripId = null;
  removePoiSignTooltip();

  navTripId = tripId;
  navMilestones = milestones;
  navIndex = idx;

  let lat, lon, titleHtml, extraHtml;
  if (m.kind === "poi") {
    const poi = trip.pois[m.poiIndex];
    state.activePoiTripId = tripId;
    state.selectedPoiIndex = m.poiIndex;
    setSelectedPoi(m.poiIndex);
    const anchorLatLng = { lat: poi.lat, lng: poi.lon };
    lat = poi.lat; lon = poi.lon;
    titleHtml = `${poiIconHtml(poi)} ${poi.name || "(senza nome)"}`;
    const note = stripHashTags(poi.cmt || poi.desc || "");
    extraHtml = `
      ${note ? `<button class="poi-note-btn" id="poiNoteBtn">${icoHtml("sticky_note_2")} Leggi la nota</button>` : ""}
      ${poi.ele != null ? `<div class="poi-ele">Altitudine: ${Math.round(poi.ele)} mslm</div>` : ""}
    `;
    if (pan) state.map.panTo([lon, lat]);
    document.getElementById("poiDetailBody").innerHTML = `<div class="poi-title">${titleHtml}</div>${extraHtml}`;
    if (note) {
      document.getElementById("poiNoteBtn").addEventListener("click", () => openNoteModal(titleHtml, note));
    }
    showPoiSignTooltip(trip, poi, anchorLatLng);
  } else {
    lat = m.lat; lon = m.lon;
    titleHtml = `${boundaryIconHtml(m.end)} ${m.end === "start" ? "Partenza" : "Arrivo"}`;
    extraHtml = `
      <div class="poi-cmt">${trip.name}</div>
      ${m.ele != null ? `<div class="poi-ele">Altitudine: ${Math.round(m.ele)} mslm</div>` : ""}
    `;
    showMilestoneDot(lat, lon);
    if (pan) state.map.panTo([lon, lat]);
    document.getElementById("poiDetailBody").innerHTML = `<div class="poi-title">${titleHtml}</div>${extraHtml}`;
  }

  document.getElementById("poiNavRow").classList.remove("hidden");
  updateNavButtons(trip, milestones, idx);
  if (state.chart) state.chart.update();
}

// The day-sign tooltip (see tripMarkerTooltipHtml), pinned open over the
// selected POI for as long as its bottom card is -- unlike the plain
// hover version, this one is never opened/closed by mouseover/mouseout,
// only by showMilestone/closePoi, and it stays fixed at the POI's own
// latlng rather than tracking the cursor (matching the trip start/end
// markers' own tooltip, which is likewise never sticky).
function showPoiSignTooltip(trip, poi, latlng) {
  const track = nearestTrackForPoi(trip, poi).track;
  const html = tripMarkerTooltipHtml(
    trip, trackSidebarDayNumber(track), track.start_t, track.activity, poisForTrack(trip, track)
  );
  showPinnedTooltip(latlng, html, { offset: [0, -18] });
}

function removePoiSignTooltip() {
  hidePinnedTooltip();
}

export function openNoteModal(titleHtml, note) {
  document.getElementById("noteModalTitle").innerHTML = titleHtml;
  document.getElementById("noteModalBody").textContent = note;
  const angle = (Math.random() * 1 + 1) * (Math.random() < 0.5 ? -1 : 1); // +-1-2deg
  document.getElementById("noteModalPaper").style.transform = `rotate(${angle.toFixed(2)}deg)`;
  document.getElementById("noteModal").classList.remove("hidden");
}

export function closeNoteModal() {
  document.getElementById("noteModal").classList.add("hidden");
}

function updateNavButtons(trip, milestones, idx) {
  const prevBtn = document.getElementById("poiPrev");
  const nextBtn = document.getElementById("poiNext");
  const prevLabel = prevBtn.querySelector(".poi-side-nav-label");
  const prevDist = prevBtn.querySelector(".poi-side-nav-dist");
  const nextLabel = nextBtn.querySelector(".poi-side-nav-label");
  const nextDist = nextBtn.querySelector(".poi-side-nav-dist");

  if (idx > 0) {
    const sign = findNextSign(trip, milestones, idx, -1);
    prevLabel.textContent = sign ? milestoneShortLabel(trip, sign) : "";
    prevDist.textContent = sign ? fmtSignDistKm((milestones[idx].dist - sign.dist) / 1000) : "";
    prevBtn.classList.remove("disabled");
  } else {
    prevBtn.classList.add("disabled");
  }

  if (idx < milestones.length - 1) {
    const sign = findNextSign(trip, milestones, idx, 1);
    nextLabel.textContent = sign ? milestoneShortLabel(trip, sign) : "";
    nextDist.textContent = sign ? fmtSignDistKm((sign.dist - milestones[idx].dist) / 1000) : "";
    nextBtn.classList.remove("disabled");
  } else {
    nextBtn.classList.add("disabled");
  }
}

export function closePoi() {
  showMilestoneDot(null);
  removePoiSignTooltip();
  setSelectedPoi(-1);
  state.selectedPoiIndex = -1;
  state.activePoiTripId = null;
  navTripId = null;
  navMilestones = [];
  navIndex = -1;
  document.getElementById("poiNavRow").classList.add("hidden");
  if (state.chart) state.chart.update();
}
