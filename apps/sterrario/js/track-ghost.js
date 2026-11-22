// ---- Track "ghost": the hidden stretches of track, seen through the relief ----
//
// With 3D terrain on, MapLibre drapes every line layer onto the terrain
// surface, so stretches of track behind a mountain simply vanish. This
// custom WebGL layer draws a translucent, undraped copy of the tracks on
// top, depth-tested the other way round (GREATER): it only shows where the
// terrain already drawn in the depth buffer is in front of it, i.e. exactly
// the hidden stretches -- the visible ones are left to the real track.
// Vertices sit on the terrain as drawn (map.queryTerrainElevation), resampled
// once the map settles, and are pulled toward the camera by GHOST_PULL of
// their distance so a track running right on the surface doesn't flicker
// through. Projected with MapLibre's projectTileFor3D, so it follows the
// globe/flat projection like the rest of the map. Only drawn with terrain on.

import { state } from "./state.js";
import { isTerrainActive } from "../engine/js/map.js";

const LAYER_ID = "tracks-ghost";
const HALF_WIDTH_PX = 1.5; // TRACK_WEIGHT (3px) / 2
const ALPHA = 0.3;
// Fraction of its distance from the camera a stretch must be behind the
// terrain to ghost -- covers the terrain mesh's coarseness, which grows with
// distance too. Lower it if short hidden stretches behind crests don't show,
// raise it if the ghost speckles over visible track.
const GHOST_PULL = 0.01;

const VERTEX_BODY = `
uniform vec2 u_viewport;
uniform float u_half_width;
uniform float u_near;
uniform float u_far;
uniform float u_pull;
in vec2 a_pos;
in vec2 a_other;
in vec2 a_ele;
in float a_side;
in vec3 a_color;
out vec3 v_color;

// Globe takes elevation in meters, mercator in mercator units ("conformal" z).
float zOf(vec2 merc, float meters) {
#ifdef GLOBE
  return meters;
#else
  float lat = 2.0 * atan(exp(3.14159265 - 6.28318531 * merc.y)) - 1.57079633;
  return meters / (40075016.686 * cos(lat));
#endif
}

void main() {
  vec4 p = projectTileFor3D(a_pos, zOf(a_pos, a_ele.x));
  vec4 q = projectTileFor3D(a_other, zOf(a_other, a_ele.y));
  vec2 dir = normalize((q.xy / q.w - p.xy / p.w) * u_viewport);
  vec2 normal = vec2(-dir.y, dir.x);
  p.xy += normal * a_side * u_half_width * 2.0 / u_viewport * p.w;
  // Depth of this point moved u_pull of its distance toward the camera
  // (standard perspective depth for w' = w * (1 - u_pull)); x/y untouched.
  float w = p.w * (1.0 - u_pull);
  p.z = ((u_far + u_near) - 2.0 * u_far * u_near / w) / (u_far - u_near) * p.w;
  gl_Position = p;
  v_color = a_color;
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
uniform float u_alpha;
in vec3 v_color;
out vec4 fragColor;
void main() {
  fragColor = vec4(v_color * u_alpha, u_alpha); // premultiplied, like MapLibre's own blending
}`;

// Any CSS color -> [r, g, b] in 0..1, via the canvas's own normalization to #rrggbb.
const colorCtx = document.createElement("canvas").getContext("2d");
const rgbCache = new Map();
function cssToRgb(css) {
  if (!rgbCache.has(css)) {
    colorCtx.fillStyle = "#000";
    colorCtx.fillStyle = css;
    const hex = colorCtx.fillStyle;
    rgbCache.set(css, [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255));
  }
  return rgbCache.get(css);
}

let features = [];   // the "tracks-line" features, see setTrackGhostFeatures
let stale = true;    // vertices need rebuilding at the next idle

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

// One quad (two triangles) per segment, each vertex carrying both segment
// ends so the vertex shader can extrude it to a fixed pixel width on screen.
// ponytail: plain quads, no joins -- consecutive quads overlap slightly at
// sharp turns, showing a faint darker wedge there; add a stencil pass if it shows.
// ponytail: float32 mercator coordinates, ~2m precision -- may jitter at z17+;
// switch to tile-relative coordinates (getProjectionData) if it does.
function buildVertices(map) {
  const out = [];
  const shown = shownKey ? new Set(shownKey.split(",")) : null;
  features.forEach(f => {
    if (!f.properties.color || (shown && !shown.has(f.properties.trackId))) return;
    const color = cssToRgb(f.properties.color);
    const pts = f.geometry.coordinates.map(c => {
      const m = maplibregl.MercatorCoordinate.fromLngLat(c);
      return [m.x, m.y, map.queryTerrainElevation(c) ?? 0];
    });
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      if (a[0] === b[0] && a[1] === b[1]) continue; // zero-length: no direction to extrude along
      // The far end sees the segment reversed, so its side sign flips too.
      const v = (from, to, side) => out.push(from[0], from[1], to[0], to[1], from[2], to[2], side, ...color);
      v(a, b, 1); v(a, b, -1); v(b, a, -1);
      v(a, b, -1); v(b, a, 1); v(b, a, -1);
    }
  });
  return new Float32Array(out);
}

export function addTrackGhostLayer() {
  let gl, buffer, vertexCount = 0;
  const programs = {}; // per projection variant

  function program(shaderData) {
    if (programs[shaderData.variantName]) return programs[shaderData.variantName];
    const compile = (type, src) => {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
      return sh;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, `#version 300 es\n${shaderData.vertexShaderPrelude}\n${shaderData.define}\n${VERTEX_BODY}`));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    const u = (name) => gl.getUniformLocation(prog, name);
    const a = (name) => gl.getAttribLocation(prog, name);
    return (programs[shaderData.variantName] = {
      prog,
      uniforms: {
        matrix: u("u_projection_matrix"), fallback: u("u_projection_fallback_matrix"),
        tileCoords: u("u_projection_tile_mercator_coords"), clipping: u("u_projection_clipping_plane"),
        transition: u("u_projection_transition"),
        viewport: u("u_viewport"), halfWidth: u("u_half_width"), alpha: u("u_alpha"),
        near: u("u_near"), far: u("u_far"), pull: u("u_pull"),
      },
      attribs: [["a_pos", 2], ["a_other", 2], ["a_ele", 2], ["a_side", 1], ["a_color", 3]].map(([n, size]) => [a(n), size]),
    });
  }

  const map = state.map;
  // Terrain heights under the tracks change as the camera moves (the drawn
  // mesh's detail follows the view) and as elevation tiles arrive; resample
  // once things settle rather than every frame.
  // ponytail: resamples every track point (~56k, ~70ms) on each settle;
  // limit to points inside map.getBounds() if that hitch shows.
  map.on("moveend", () => { stale = true; });
  map.on("sourcedata", (e) => { if (e.sourceId && map.getSource(e.sourceId)?.type === "raster-dem") stale = true; });
  map.on("idle", () => {
    if (!stale || !isTerrainActive() || !buffer) return;
    stale = false;
    const data = buildVertices(map);
    vertexCount = data.length / 10;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
    map.triggerRepaint();
  });
  map.on("terraintoggle", ({active}) => { if (active) stale = true; });

  map.addLayer({
    id: LAYER_ID,
    type: "custom",
    // Shares the depth buffer the terrain was just drawn into.
    renderingMode: "3d",
    onAdd(_map, context) {
      gl = context;
      buffer = gl.createBuffer();
    },
    render(_gl, args) {
      if (!isTerrainActive() || !state.tracksVisible || !vertexCount) return;
      const { prog, uniforms: u, attribs } = program(args.shaderData);
      const pd = args.defaultProjectionData;
      gl.useProgram(prog);
      gl.uniformMatrix4fv(u.matrix, false, pd.mainMatrix);
      gl.uniformMatrix4fv(u.fallback, false, pd.fallbackMatrix);
      gl.uniform4f(u.tileCoords, ...pd.tileMercatorCoords);
      gl.uniform4f(u.clipping, ...pd.clippingPlane);
      gl.uniform1f(u.transition, pd.projectionTransition);
      gl.uniform2f(u.viewport, gl.drawingBufferWidth, gl.drawingBufferHeight);
      gl.uniform1f(u.halfWidth, HALF_WIDTH_PX * (window.devicePixelRatio || 1));
      gl.uniform1f(u.alpha, ALPHA);
      gl.uniform1f(u.near, args.nearZ);
      gl.uniform1f(u.far, args.farZ);
      gl.uniform1f(u.pull, GHOST_PULL);

      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      let offset = 0;
      attribs.forEach(([loc, size]) => {
        if (loc >= 0) {
          gl.enableVertexAttribArray(loc);
          gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 40, offset);
        }
        offset += size * 4;
      });
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.GREATER);
      gl.depthMask(false);
      gl.disable(gl.CULL_FACE);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.drawArrays(gl.TRIANGLES, 0, vertexCount);
      attribs.forEach(([loc]) => { if (loc >= 0) gl.disableVertexAttribArray(loc); });
    },
  });
}
