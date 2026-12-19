// ---- Undraped 3D lines: straight segments between points in the air ----
//
// With 3D terrain on, MapLibre drapes every line layer onto the terrain
// surface. This custom WebGL layer draws straight segments between
// [lon, lat, meters] points instead, a fixed pixel width on screen, depth-
// tested against the terrain already drawn. Same technique as sterrario's
// track-ghost.js (which could move onto this): one quad per segment, extruded
// in the vertex shader, projected with MapLibre's projectTileFor3D.
//
// Vertices are stored relative to an origin near the lines (float32 absolute
// mercator is ~1 m coarse: lines wobbled as the camera moved); the origin
// goes into the matrices in float64 instead (relative-to-center rendering).

const VERTEX_BODY = `
uniform vec2 u_viewport;
uniform float u_near;
uniform float u_far;
uniform float u_pull;
uniform vec2 u_origin;
in vec2 a_pos;
in vec2 a_other;
in vec2 a_ele;
in float a_side;
in vec4 a_color;
in float a_half_width;
in float a_flat;
in float a_bias;
in vec2 a_drop;
out vec4 v_color;

// Meters per mercator unit at pos (relative to u_origin).
float metersPerUnit(vec2 pos) {
  float lat = 2.0 * atan(exp(3.14159265 - 6.28318531 * (pos.y + u_origin.y))) - 1.57079633;
  return 40075016.686 * cos(lat);
}

// Globe takes elevation in meters, mercator in mercator units ("conformal" z).
// pos is relative to u_origin.
float zOf(vec2 pos, float meters) {
#ifdef GLOBE
  return meters;
#else
  return meters / metersPerUnit(pos);
#endif
}

void main() {
  vec4 p = projectTileFor3D(a_pos, zOf(a_pos, a_ele.x));
  vec4 q = projectTileFor3D(a_other, zOf(a_other, a_ele.y));
  vec2 dir = normalize((q.xy / q.w - p.xy / p.w) * u_viewport);
  vec2 normal = vec2(-dir.y, dir.x);
  vec2 d = a_other - a_pos;
  float dl = length(d);
  if (a_flat > 0.0 && dl > 1e-12) {
    // A flat ribbon: a_flat meters either side, horizontal across the segment's ground direction, so it
    // narrows to a line when seen from the side. At least a_half_width px wide, so it stays visible far away.
    vec2 across = vec2(-d.y, d.x) / dl * a_flat / metersPerUnit(a_pos);
    vec4 e = projectTileFor3D(a_pos + across, zOf(a_pos, a_ele.x));
    float px = length((e.xy / e.w - p.xy / p.w) * u_viewport * 0.5);
    float k = px > 0.0 ? max(1.0, a_half_width / px) : 1.0;
    vec2 edge = a_pos + across * a_side * k;
    p = projectTileFor3D(edge, zOf(a_pos, a_ele.x));
    if (a_drop.x > 0.0) {
      // Moved straight down on screen (the vertical's direction there): a_drop.x m at the ribbon's
      // scale across (px / a_flat px per m), at least a_drop.y px.
      vec4 below = projectTileFor3D(edge, zOf(a_pos, a_ele.x - 1.0));
      vec2 down = (below.xy / below.w - p.xy / p.w) * u_viewport;
      float dpx = max(a_drop.x * px / a_flat, a_drop.y);
      if (length(down) > 1e-6) p.xy += normalize(down) * dpx * 2.0 / u_viewport * p.w;
    }
  } else {
    p.xy += normal * a_side * a_half_width * 2.0 / u_viewport * p.w;
  }
  if (u_pull + a_bias > 0.0) {
    // Depth of this point moved u_pull (+ the segment's bias) of its distance toward the camera.
    float w = p.w * (1.0 - u_pull - a_bias);
    p.z = ((u_far + u_near) - 2.0 * u_far * u_near / w) / (u_far - u_near) * p.w;
  }
  gl_Position = p;
  v_color = a_color;
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 v_color;
out vec4 fragColor;
void main() {
  fragColor = vec4(v_color.rgb * v_color.a, v_color.a); // premultiplied, like MapLibre's own blending
}`;

const ATTRIBS = [["a_pos", 2], ["a_other", 2], ["a_ele", 2], ["a_side", 1], ["a_color", 4], ["a_half_width", 1], ["a_flat", 1], ["a_bias", 1], ["a_drop", 2]];
const STRIDE = ATTRIBS.reduce((s, [, n]) => s + n, 0);

// Any CSS color -> [r, g, b] in 0..1, via the canvas's own normalization to #rrggbb.
const colorCtx = document.createElement("canvas").getContext("2d");
const rgbCache = new Map();
export function cssToRgb(css) {
    if (!rgbCache.has(css)) {
        colorCtx.fillStyle = "#000";
        colorCtx.fillStyle = css;
        const hex = colorCtx.fillStyle;
        rgbCache.set(css, [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255));
    }
    return rgbCache.get(css);
}

// Adds the layer; returns {setSegments, project}.
//   setSegments([{a: [lon, lat, m], b: [lon, lat, m], rgba: [r, g, b, a] (0..1), halfWidth: px, flat?: m}])
//     draws them in order (later on top). `flat`: a ribbon `flat` m either side of the segment, horizontal
//     across it (a flat strap: thin seen from the side), never narrower than halfWidth px; without it
//     a band of halfWidth px facing the screen. `wall: [m, px]` (with `flat`): the ribbon's two side
//     walls instead of its top, each from a long edge straight down on screen, m metres at the ribbon's
//     scale, at least px. `drop: [m, px]` (with `flat`): the ribbon moved that far straight down on screen
//     (its underside, under the walls); with `wall` too, the walls start that far down (a band under a band). Both in absolute units, so ribbons of any width get the same. `bias`: its depth moved this fraction of its distance toward the
//     camera (0.001 for a colour over its white edge when depthWrite is on: they are in one plane).
//   project([lon, lat, m]) -> [x, y] in CSS px as last drawn, or null (not drawn
//     yet, behind the camera, or mid globe transition) -- for hit testing.
// depthFunc: "LEQUAL" hides what the terrain covers, "GREATER" shows only that.
// depthWrite: the segments write their depth, so a nearer one hides a farther one whatever the drawing order
// (else the later one is on top).
export function addLines3dLayer(map, {id, beforeId, visible = () => true, depthFunc = "LEQUAL", pull = 0, depthWrite = false}) {
    let gl, buffer, vertexCount = 0, last = null;
    let origin = [0, 0]; // mercator; vertices are stored relative to it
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
        return (programs[shaderData.variantName] = {
            prog,
            globe: shaderData.define.includes("GLOBE"),
            uniforms: {
                matrix: u("u_projection_matrix"), fallback: u("u_projection_fallback_matrix"),
                tileCoords: u("u_projection_tile_mercator_coords"), clipping: u("u_projection_clipping_plane"),
                transition: u("u_projection_transition"),
                viewport: u("u_viewport"), near: u("u_near"), far: u("u_far"), pull: u("u_pull"), origin: u("u_origin"),
            },
            attribs: ATTRIBS.map(([n, size]) => [gl.getAttribLocation(prog, n), size]),
        });
    }

    map.addLayer({
        id,
        type: "custom",
        // Shares the depth buffer the terrain was just drawn into.
        renderingMode: "3d",
        onAdd(_map, context) {
            gl = context;
            buffer = gl.createBuffer();
        },
        render(_gl, args) {
            if (!visible() || !vertexCount) {
                last = null;
                return;
            }
            const {prog, globe, uniforms: u, attribs} = program(args.shaderData);
            const pd = args.defaultProjectionData;
            // Mercator coords go through the main matrix (mercator) or the
            // fallback one (globe, past its transition to flat).
            last = {matrix: globe ? pd.fallbackMatrix : pd.mainMatrix, globe, transition: globe ? pd.projectionTransition : 0};
            // M * translate(origin), in float64: what the shader gets is then
            // only small numbers around the lines.
            const [ox, oy] = origin;
            const shifted = (m) => {
                const r = Float64Array.from(m);
                for (let i = 0; i < 4; i++) r[12 + i] += m[i] * ox + m[4 + i] * oy;
                return r;
            };
            const tc = pd.tileMercatorCoords;
            gl.useProgram(prog);
            gl.uniformMatrix4fv(u.matrix, false, shifted(pd.mainMatrix));
            gl.uniformMatrix4fv(u.fallback, false, shifted(pd.fallbackMatrix));
            gl.uniform4f(u.tileCoords, tc[0] + tc[2] * ox, tc[1] + tc[3] * oy, tc[2], tc[3]);
            gl.uniform2f(u.origin, ox, oy);
            gl.uniform4f(u.clipping, ...pd.clippingPlane);
            gl.uniform1f(u.transition, pd.projectionTransition);
            gl.uniform2f(u.viewport, gl.drawingBufferWidth, gl.drawingBufferHeight);
            gl.uniform1f(u.near, args.nearZ);
            gl.uniform1f(u.far, args.farZ);
            gl.uniform1f(u.pull, pull);

            gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
            let offset = 0;
            attribs.forEach(([loc, size]) => {
                if (loc >= 0) {
                    gl.enableVertexAttribArray(loc);
                    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, STRIDE * 4, offset);
                }
                offset += size * 4;
            });
            gl.enable(gl.DEPTH_TEST);
            gl.depthFunc(gl[depthFunc]);
            gl.depthMask(depthWrite);
            gl.disable(gl.CULL_FACE);
            gl.enable(gl.BLEND);
            gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
            gl.drawArrays(gl.TRIANGLES, 0, vertexCount);
            attribs.forEach(([loc]) => { if (loc >= 0) gl.disableVertexAttribArray(loc); });
        },
    }, beforeId);

    function setSegments(segments) {
        const out = [];
        const scale = window.devicePixelRatio || 1;
        if (segments.length) {
            const o = maplibregl.MercatorCoordinate.fromLngLat(segments[0].a);
            origin = [o.x, o.y];
        }
        const rel = (c) => {
            const m = maplibregl.MercatorCoordinate.fromLngLat(c);
            return [m.x - origin[0], m.y - origin[1], c[2]];
        };
        for (const {a, b, rgba, halfWidth, flat = 0, bias = 0, wall = null, drop = null} of segments) {
            const A = rel(a), B = rel(b), hw = halfWidth * scale;
            // Zero-length: no direction to extrude along. A vertical one (same
            // lon/lat, different heights) has one on screen unless seen from straight above.
            if (A[0] === B[0] && A[1] === B[1] && A[2] === B[2]) continue;
            // The far end sees the segment reversed, so its side sign flips too.
            const px = (t) => t && flat > 0 ? [t[0], t[1] * scale] : [0, 0];
            const down = px(drop);
            const v = (from, to, side, d = down) => out.push(from[0], from[1], to[0], to[1], from[2], to[2], side, ...rgba, hw, flat, bias, ...d);
            if (wall && flat > 0) {
                // from the dropped edge (none: the top) down `wall` more
                const up = down, dw = px(wall).map((x, k) => x + down[k]);
                for (const s of [1, -1]) {  // edge s at A is edge -s at B
                    v(A, B, s, up); v(A, B, s, dw); v(B, A, -s, up);
                    v(A, B, s, dw); v(B, A, -s, dw); v(B, A, -s, up);
                }
                continue;
            }
            v(A, B, 1); v(A, B, -1); v(B, A, -1);
            v(A, B, -1); v(B, A, 1); v(B, A, -1);
        }
        if (!gl) return;
        const data = new Float32Array(out);
        vertexCount = data.length / STRIDE;
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
        map.triggerRepaint();
    }

    function project([lon, lat, meters]) {
        if (!last || last.transition > 0.001) return null;
        const c = maplibregl.MercatorCoordinate.fromLngLat([lon, lat]);
        const z = last.globe ? meters : meters / (40075016.686 * Math.cos(lat * Math.PI / 180));
        const M = last.matrix; // column-major
        const w = M[3] * c.x + M[7] * c.y + M[11] * z + M[15];
        if (w <= 0) return null;
        const x = (M[0] * c.x + M[4] * c.y + M[8] * z + M[12]) / w;
        const y = (M[1] * c.x + M[5] * c.y + M[9] * z + M[13]) / w;
        const canvas = map.getCanvas();
        return [(x + 1) / 2 * canvas.clientWidth, (1 - y) / 2 * canvas.clientHeight];
    }

    return {setSegments, project};
}
