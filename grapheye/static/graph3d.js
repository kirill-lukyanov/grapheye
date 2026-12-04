import { state, LINK_CURVE_3D } from "./state.js";
import { DANGER, DANGER_RGB, watchResize } from "./utils.js";
import { labelColor, labelOutlineColor, labelOutlineSize } from "./theme.js";
import {
  nodeTooltip,
  linkTooltip,
  isSpotMode,
  hyperAreaOpacity,
  isHyperView,
  isLinkHidden,
  linkOpacity3d,
  collectGroups,
  hyperLabel,
  linkCurveK,
  loopGeometry,
  loopCaptionPos,
} from "./viewcommon.js";
import { convexHull } from "./hyperblob.js";

let Graph3 = null;
let graph3El = null;
let graph3Size = { w: 0, h: 0 };

const nidOf = (v) => (v && typeof v === "object" ? v.id : v);

/** Camera pan speed on right-drag (OrbitControls.panSpeed).
 * 1 is the default; smaller is slower, larger is faster. */
const PAN_SPEED = 0.1;

/** Flat hyperedge polygons in 3D: hubId / `group:name` -> entry. */
const hyperPolys = new Map();

const NO_PICK = () => {};
/** Hub picking in the Hypergraph view: the invisible hub body must not catch
 * the mouse (like in 2D) — only the caption label sprite stays interactive. */
function setHubPickable(n, pickable) {
  const meshPick = pickable ? THREE.Mesh.prototype.raycast : NO_PICK;
  const spritePick = pickable ? THREE.Sprite.prototype.raycast : NO_PICK;
  if (n.__hyperMesh) n.__hyperMesh.raycast = meshPick;
  if (n.__glow) n.__glow.raycast = spritePick;
  if (n.__shadow) n.__shadow.raycast = spritePick;
}

/** Fit the renderer and camera aspect to the current container size.
 * By default 3d-force-graph reads window.innerWidth/innerHeight once
 * at creation and does not track resizes itself → without this the canvas gets stuck
 * at the window size from load time. */
function syncSize3d() {
  if (!Graph3 || !graph3El) return;
  const w = Math.max(1, Math.round(graph3El.clientWidth));
  const h = Math.max(1, Math.round(graph3El.clientHeight));
  if (w === graph3Size.w && h === graph3Size.h) return;
  graph3Size = { w, h };
  Graph3.width(w).height(h);
}

export function init3d(el) {
  graph3El = el;
  // preserveDrawingBuffer is needed for PNG export: otherwise WebGL clears the buffer
  // right after compositing and canvas.toBlob() returns a blank image.
  Graph3 = ForceGraph3D({ rendererConfig: { preserveDrawingBuffer: true } })(el);
  Graph3.controls().panSpeed = PAN_SPEED;
  syncSize3d();
  watchResize(el, syncSize3d);
}

export function get3d() {
  return Graph3;
}

/** Pause/resume the hidden 3D view: visibility does not stop rAF. */
export function setActive3d(active) {
  if (!Graph3) return;
  const method = active ? "resumeAnimation" : "pauseAnimation";
  if (typeof Graph3[method] === "function") Graph3[method]();
  // No d3ReheatSimulation(): after structure edits the engine already gets
  // alpha = 1 from graphData(), and a reheat on every return to the window makes the graph jiggle.
}

const NODE_VS = `
  varying vec3 vNormal;
  varying vec3 vViewDir;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vViewDir = normalize(-mv.xyz);
    gl_Position = projectionMatrix * mv;
  }`;

const NODE_FS = `
  uniform vec3 uColor;
  uniform float uLight;
  uniform float uOpacity;
  varying vec3 vNormal;
  varying vec3 vViewDir;
  void main() {
    vec3 nrm = normalize(vNormal);
    vec3 lightDir = normalize(vec3(-0.45, 0.8, 0.65));
    float diff = clamp(dot(nrm, lightDir), 0.0, 1.0);
    float rim = pow(1.0 - clamp(dot(nrm, normalize(vViewDir)), 0.0, 1.0), 2.0);
    vec3 lit = uColor * (0.4 + 0.65 * diff) + uColor * rim * 0.45;
    gl_FragColor = vec4(mix(uColor, lit, uLight), uOpacity);
  }`;

let _glowTex = null;
function glowTexture() {
  if (_glowTex) return _glowTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d");
  const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.35, "rgba(255,255,255,0.55)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  _glowTex = new THREE.CanvasTexture(c);
  return _glowTex;
}

let _shadowTex = null;
function shadowTexture() {
  if (_shadowTex) return _shadowTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d");
  const g = ctx.createRadialGradient(64, 64, 6, 64, 64, 64);
  g.addColorStop(0, "rgba(0,0,0,0.85)");
  g.addColorStop(0.45, "rgba(0,0,0,0.35)");
  g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  _shadowTex = new THREE.CanvasTexture(c);
  return _shadowTex;
}

function makeLabelTexture(segments) {
  const list = Array.isArray(segments) ? segments : [segments];
  const padX = 10;
  const padY = 8;
  const gap = 6;
  const fontOf = (seg) => `600 ${seg.fontPx || 26}px Inter, 'Segoe UI', system-ui, sans-serif`;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const widths = [];
  let total = 0;
  let maxFont = 0;
  for (const seg of list) {
    ctx.font = fontOf(seg);
    const w = ctx.measureText(seg.text).width;
    widths.push(w);
    total += w;
    maxFont = Math.max(maxFont, seg.fontPx || 26);
  }
  const w = Math.ceil(total + gap * Math.max(0, list.length - 1)) + padX * 2;
  const h = Math.max(38, Math.ceil(maxFont * 1.3)) + padY * 2;
  canvas.width = w;
  canvas.height = h;
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  const cy = h / 2;
  let x = padX;
  for (let i = 0; i < list.length; i++) {
    const seg = list[i];
    ctx.font = fontOf(seg);
    if (seg.outlineSize > 0 && seg.outlineColor) {
      ctx.lineWidth = seg.outlineSize;
      ctx.strokeStyle = seg.outlineColor;
      ctx.strokeText(seg.text, x, cy);
    }
    ctx.fillStyle = seg.color;
    ctx.fillText(seg.text, x, cy);
    x += widths[i] + gap;
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  return tex;
}

export function setLabelSprite(n, text, color) {
  const size = Math.max(1, Number(state.settings.nodeLabelSize) || 12);
  const outlineColor = labelOutlineColor("node");
  const outlineSize = labelOutlineSize("node");
  if (
    n.__label &&
    n.__labelText === text &&
    n.__labelColor === color &&
    n.__labelSize === size &&
    n.__labelOutlineColor === outlineColor &&
    n.__labelOutlineSize === outlineSize
  ) return;
  if (!n.__label) {
    n.__label = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false }));
    n.__group.add(n.__label);
  }
  const oldMap = n.__label.material.map;
  const map = makeLabelTexture({
    text,
    color,
    fontPx: 26,
    outlineColor,
    outlineSize: outlineSize * 2,
  });
  n.__label.material.map = map;
  n.__label.material.needsUpdate = true;
  if (oldMap) oldMap.dispose();
  const h = 14 * (size / 12);
  n.__label.scale.set((map.image.width / map.image.height) * h, h, 1);
  n.__label.position.y = (n.__r || 3.5) + 8;
  n.__labelText = text;
  n.__labelColor = color;
  n.__labelSize = size;
  n.__labelOutlineColor = outlineColor;
  n.__labelOutlineSize = outlineSize;
}

/** Edge caption segments: label and weight may have different sizes, colors
 * and outlines, so they are kept separate. */
function linkCaption(l) {
  const attrs = l.attrs || {};
  const label = state.settings.showEdgeLabels !== false ? String(attrs.label ?? "").trim() : "";
  const showWeight = !!state.settings.showWeights;
  if (!label && !showWeight) return null;
  const weight =
    attrs.weight === undefined || attrs.weight === null || String(attrs.weight).trim() === ""
      ? 1
      : attrs.weight;
  const edgeSize = Math.max(1, Number(state.settings.edgeLabelSize) || 11);
  const weightSize = Math.max(1, Number(state.settings.weightLabelSize) || 10);
  const base = Math.max(label ? edgeSize : 0, showWeight ? weightSize : 0);
  const segments = [];
  if (label) {
    segments.push({
      text: label,
      color: labelColor("edge"),
      fontPx: 26 * (edgeSize / base),
      outlineColor: labelOutlineColor("edge"),
      outlineSize: labelOutlineSize("edge") * 2,
    });
  }
  if (showWeight) {
    segments.push({
      text: label ? `(${weight})` : String(weight),
      color: labelColor("weight"),
      fontPx: 26 * (weightSize / base),
      outlineColor: labelOutlineColor("weight"),
      outlineSize: labelOutlineSize("weight") * 2,
    });
  }
  return { segments, size: base };
}

/** Edge caption (a sprite, child of the line). The texture is recreated only
 * when text/color/size change; the position is updated in updateLinkCurve. */
export function refreshLinkWeightSprite(l) {
  const sprite = l.__weightSprite;
  if (!sprite) return;
  const caption = linkCaption(l);
  if (!caption || isLinkHidden(l)) {
    sprite.visible = false;
    return;
  }
  const dimColor = state.settings.theme === "light" ? "#b9c1d4" : "#4b5266";
  const segments = l.__dim
    ? caption.segments.map((seg) => ({ ...seg, color: dimColor }))
    : caption.segments;
  const sig = segments
    .map((seg) => `${seg.text}\u0000${seg.color}\u0000${seg.fontPx}\u0000${seg.outlineColor}\u0000${seg.outlineSize}`)
    .join("\u0001");
  if (l.__weightSig !== sig || l.__weightSize !== caption.size) {
    const oldMap = sprite.material.map;
    const map = makeLabelTexture(segments);
    sprite.material.map = map;
    sprite.material.needsUpdate = true;
    if (oldMap) oldMap.dispose();
    const h = 9 * (caption.size / 11);
    sprite.scale.set((map.image.width / map.image.height) * h, h, 1);
    l.__weightSig = sig;
    l.__weightSize = caption.size;
  }
  sprite.visible = true;
  sprite.material.opacity = l.__dim ? 0.3 : 0.9;
}

function disposeMaterial(mat) {
  if (!mat) return;
  const map = mat.map;
  mat.dispose?.();
  // glowTexture/shadowTexture are shared by all nodes — they must not be disposed.
  if (map && map !== _glowTex && map !== _shadowTex) map.dispose?.();
}

/** Release the node's GPU resources before deletion/recreation. */
export function disposeNode3d(n) {
  if (!n || !n.__group) return;
  n.__group.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose?.();
    if (obj.material) disposeMaterial(obj.material);
  });
  n.__group.clear?.();
  delete n.__group;
  delete n.__sphereMat;
  delete n.__sphereMesh;
  delete n.__hyperMesh;
  delete n.__glow;
  delete n.__glowMat;
  delete n.__shadow;
  delete n.__shadowMat;
  delete n.__label;
  delete n.__ring;
  delete n.__frozenRing;
}

/** Release the edge's GPU resources before deletion/recreation. */
export function disposeLink3d(l) {
  if (!l) return;
  l.__geo?.dispose?.();
  l.__mat?.dispose?.();
  if (l.__weightSprite) {
    const mat = l.__weightSprite.material;
    if (mat.map) mat.map.dispose();
    mat.dispose();
    l.__weightSprite.parent?.remove(l.__weightSprite);
    delete l.__weightSprite;
  }
  delete l.__obj;
  delete l.__geo;
  delete l.__mat;
  delete l.__colors;
  delete l.__positions;
  delete l.__weightText;
  delete l.__weightColor;
  delete l.__weightSize;
  delete l.__weightSig;
}

function nodeThreeObject(n) {
  if (n.__group) disposeNode3d(n);
  const group = new THREE.Group();
  n.__group = group;
  n.__ring = null;
  n.__frozenRing = null;
  const r = n.__r || 3.5;
  const mat = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(n.__color) },
      uLight: { value: state.settings.light !== false ? 1 : 0 },
      uOpacity: { value: 1 },
    },
    vertexShader: NODE_VS,
    fragmentShader: NODE_FS,
  });
  n.__sphereMat = mat;
  // A hyperedge hub is an octahedron instead of a sphere (hidden in the
  // hypergraph view — only the caption + area remain, see applyHyperMode3d).
  const mesh = n.__isHyper
    ? new THREE.Mesh(new THREE.OctahedronGeometry(r * 1.15), mat)
    : new THREE.Mesh(new THREE.SphereGeometry(r, 32, 32), mat);
  mesh.userData.baseR = r;
  n.__sphereMesh = mesh;
  n.__hyperMesh = n.__isHyper ? mesh : null;
  n.__geomR = r;
  group.add(mesh);
  const glow = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: glowTexture(),
      color: new THREE.Color(n.__color),
      transparent: true,
      opacity: 0.55,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    })
  );
  const gs = r * 3.2;
  glow.scale.set(gs, gs, 1);
  glow.visible = state.settings.bloom !== false;
  n.__glow = glow;
  n.__glowMat = glow.material;
  group.add(glow);
  // Soft contact shadow: a sprite slightly behind the node, visible as a dark
  // halo around the silhouette. Disabled together with the "Light" setting.
  const shadow = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: shadowTexture(),
      color: 0x000000,
      transparent: true,
      opacity: 0.32,
      depthWrite: false,
    })
  );
  const sh = r * 3.1;
  shadow.scale.set(sh, sh, 1);
  shadow.position.set(r * 0.45, -r * 0.65, -r * 0.3);
  // No shadow for hubs hidden in the Hypergraph view (like the body itself).
  shadow.visible =
    state.settings.light !== false && !(n.__isHyper && isHyperView() && isSpotMode());
  n.__shadow = shadow;
  n.__shadowMat = shadow.material;
  group.add(shadow);
  if (state.settings.showLabels) setLabelSprite(n, hyperLabel(n), n.__labelColor || labelColor("node"));
  n.__born = performance.now();
  group.scale.setScalar(0.01);
  // Apply the current hyper mode to the newly created node:
  // in the "Hypergraph" view the hub is hidden (the caption and area remain).
  // The hub body is also removed from picking — only its caption stays clickable.
  if (n.__isHyper && isHyperView() && isSpotMode()) {
    mesh.visible = false;
    glow.visible = false;
    setHubPickable(n, false);
  }
  return group;
}

/** Toggle hub/edge visibility for the current view (without rebuild).
 * "Hypergraph" view: membership spokes are hidden, hubs are hidden too
 * (only the area + caption remain). Regular view: everything is visible,
 * hubs are octahedra with spokes. */
export function applyHyperMode3d() {
  if (!Graph3) return;
  const hideHubs = isHyperView() && isSpotMode();
  for (const n of state.view3d.nodes) {
    if (!n.__isHyper || !n.__group) continue;
    if (n.__hyperMesh) n.__hyperMesh.visible = !hideHubs;
    if (n.__glow) n.__glow.visible = !hideHubs && state.settings.bloom !== false;
    if (n.__shadow) n.__shadow.visible = !hideHubs && state.settings.light !== false;
    // Invisible hub bodies must not intercept the mouse; captions stay pickable.
    setHubPickable(n, !hideHubs);
  }
  for (const l of state.view3d.links) {
    if (l.__mat) {
      l.__mat.opacity = linkOpacity3d(l);
      if (l.__born && !isLinkHidden(l)) delete l.__born;
    }
    refreshLinkWeightSprite(l);
  }
  // Arrow color: hidden and dimmed edges get the corresponding color.
  try {
    Graph3.linkDirectionalArrowColor((l) =>
      isLinkHidden(l)
        ? "rgba(0,0,0,0)"
        : l.__selected
          ? DANGER
          : l.__dim
            ? l.__dimArrowColor || "rgba(0,0,0,0.08)"
            : l.__tgtColor || l.__arrowColor || "#7aa2f7"
    );
  } catch {}
  syncHyperPolys();
}

/** (Re)build an area caption texture when text, color or label settings change. */
function setShellLabel(shell, text, color) {
  const size = Math.max(1, Number(state.settings.nodeLabelSize) || 12);
  const outlineColor = labelOutlineColor("node");
  const outlineSize = labelOutlineSize("node");
  if (
    shell.labelText === text &&
    shell.labelColor === color &&
    shell.labelSize === size &&
    shell.labelOutlineColor === outlineColor &&
    shell.labelOutlineSize === outlineSize
  ) return;
  const oldMap = shell.label.material.map;
  const map = makeLabelTexture({
    text,
    color,
    fontPx: 26,
    outlineColor,
    outlineSize: outlineSize * 2,
  });
  shell.label.material.map = map;
  shell.label.material.needsUpdate = true;
  if (oldMap) oldMap.dispose();
  const h = 12 * (size / 12);
  shell.label.scale.set((map.image.width / map.image.height) * h, h, 1);
  shell.labelText = text;
  shell.labelColor = color;
  shell.labelSize = size;
  shell.labelOutlineColor = outlineColor;
  shell.labelOutlineSize = outlineSize;
}

/** Flat hyperedge polygons in 3D: one entry per
 * hyperedge/group — a fan-triangulated mesh through member centers
 * (no borders, like the 2D polygon style), a segment for 2-member sets and
 * a small dot for singletons, plus a caption sprite. Geometry is stored in
 * world coordinates (the group stays at the origin) and refreshed every frame,
 * so polygons follow physics/drag just like the 2D areas. Cheap: a few
 * triangles per hyperedge, no volumetric field like the 2D blob's metaballs. */
const V3 = (m) => ({ x: m.x, y: m.y, z: m.z || 0 });

function polyEntryAlpha(selected, dimmed, depth, outer) {
  const k = hyperAreaOpacity();
  if (dimmed) return 0.15 * k;
  if (selected) return Math.min(1, Math.max(k * 1.6, 0.25));
  if (outer) return 0.5 * k;
  return Math.min(1, k * (1 + depth * 0.2));
}

function makePoly(scene, color) {
  const group = new THREE.Group();
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(0), 3));
  const mat = new THREE.MeshBasicMaterial({
    transparent: true,
    opacity: 0.12,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  try {
    mat.color.set(color);
  } catch {}
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  group.add(mesh);
  const lineGeo = new THREE.BufferGeometry();
  lineGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
  const lineMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.65 });
  try {
    lineMat.color.set(color);
  } catch {}
  const line = new THREE.Line(lineGeo, lineMat);
  line.frustumCulled = false;
  line.visible = false;
  group.add(line);
  const dot = new THREE.Mesh(new THREE.OctahedronGeometry(1), mat);
  dot.frustumCulled = false;
  dot.visible = false;
  group.add(dot);
  const label = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false }));
  group.add(label);
  scene.add(group);
  return { group, mesh, mat, line, lineMat, dot, label, labelText: null, labelColor: null };
}

function disposePoly(scene, poly) {
  try {
    scene.remove(poly.group);
  } catch {}
  poly.mesh.geometry.dispose?.();
  poly.mat.dispose?.();
  poly.line.geometry.dispose?.();
  poly.lineMat.dispose?.();
  // The dot shares poly.mat — only its static geometry is disposed here.
  poly.dot.geometry.dispose?.();
  if (poly.label.material.map) poly.label.material.map.dispose();
  poly.label.material.dispose();
}

/** Order members around the dominant projection plane (largest 2D hull area).
 * Returns {order, normal} with hull vertices CCW, or null when degenerate
 * (fewer than 3 hull points in every projection). */
function polyHullOrder(members) {
  const planes = [
    ["x", "y"],
    ["x", "z"],
    ["y", "z"],
  ];
  let best = null;
  for (const [ax, ay] of planes) {
    const pts = members.map((m) => {
      const p = V3(m);
      return { x: p[ax], y: p[ay], ref: m };
    });
    const hull = convexHull(pts);
    if (hull.length < 3) continue;
    let area = 0;
    for (let i = 0; i < hull.length; i++) {
      const a = hull[i];
      const b = hull[(i + 1) % hull.length];
      area += a.x * b.y - b.x * a.y;
    }
    area = Math.abs(area) / 2;
    if (!best || area > best.area) best = { area, order: hull.map((p) => p.ref) };
  }
  if (!best || !(best.area > 1e-9)) return null;
  // Newell's method for the plane normal of the ordered hull.
  const ord = best.order.map(V3);
  let nx = 0;
  let ny = 0;
  let nz = 0;
  for (let i = 0; i < ord.length; i++) {
    const p = ord[i];
    const q = ord[(i + 1) % ord.length];
    nx += (p.y - q.y) * (p.z + q.z);
    ny += (p.z - q.z) * (p.x + q.x);
    nz += (p.x - q.x) * (p.y + q.y);
  }
  const len = Math.hypot(nx, ny, nz);
  return { order: best.order, normal: len > 1e-9 ? { x: nx / len, y: ny / len, z: nz / len } : { x: 0, y: 1, z: 0 } };
}

function drawPolyEntry(poly, members, { selected, dimmed, depth, outer, color, labelText, labelColor: lc, caption = true }) {
  const alpha = polyEntryAlpha(selected, dimmed, depth, outer);
  try {
    poly.mat.color.set(color);
    poly.lineMat.color.set(color);
  } catch {}
  poly.mat.opacity = alpha;
  poly.lineMat.opacity = polyEntryAlpha(selected, dimmed, 0, false);
  // Explicit hyperedges show no area caption: the hub's own label sprite is
  // the caption (and the only clickable target). Groups keep the area caption.
  if (caption && state.settings.showLabels) setShellLabel(poly, labelText, lc);
  poly.label.visible = caption && state.settings.showLabels;
  const live = members.filter((m) => m.x !== undefined);
  poly.mesh.visible = false;
  poly.line.visible = false;
  poly.dot.visible = false;
  if (!live.length) {
    poly.group.visible = false;
    return;
  }
  poly.group.visible = true;
  poly.group.renderOrder = depth;
  let cx = 0;
  let cy = 0;
  let cz = 0;
  for (const m of live) {
    cx += m.x;
    cy += m.y;
    cz += m.z || 0;
  }
  cx /= live.length;
  cy /= live.length;
  cz /= live.length;
  if (live.length === 1) {
    const m = live[0];
    const r = Math.max((m.__r || 3.5) + 5, 4);
    poly.dot.visible = true;
    poly.dot.position.set(m.x, m.y, m.z || 0);
    poly.dot.scale.setScalar(r);
    poly.label.position.set(m.x, m.y + r + 9, m.z || 0);
    return;
  }
  const hull = polyHullOrder(live);
  if (!hull) {
    // Degenerate (colinear): a segment through the two extreme members.
    let a = live[0];
    let b = live[0];
    let bd = -1;
    for (let i = 0; i < live.length; i++) {
      for (let j = i + 1; j < live.length; j++) {
        const d =
          (live[i].x - live[j].x) ** 2 + (live[i].y - live[j].y) ** 2 + ((live[i].z || 0) - (live[j].z || 0)) ** 2;
        if (d > bd) {
          bd = d;
          a = live[i];
          b = live[j];
        }
      }
    }
    poly.line.visible = true;
    const lp = poly.line.geometry.getAttribute("position");
    lp.setXYZ(0, a.x, a.y, a.z || 0);
    lp.setXYZ(1, b.x, b.y, b.z || 0);
    lp.needsUpdate = true;
    poly.label.position.set((a.x + b.x) / 2, (a.y + b.y) / 2 + 10, ((a.z || 0) + (b.z || 0)) / 2);
    return;
  }
  const { order, normal } = hull;
  poly.mesh.visible = true;
  const need = order.length * 9;
  let attr = poly.mesh.geometry.getAttribute("position");
  if (!attr || attr.array.length !== need) {
    attr = new THREE.BufferAttribute(new Float32Array(need), 3);
    poly.mesh.geometry.setAttribute("position", attr);
  }
  const arr = attr.array;
  let o = 0;
  for (let i = 0; i < order.length; i++) {
    const p = order[i];
    const q = order[(i + 1) % order.length];
    arr[o++] = cx;
    arr[o++] = cy;
    arr[o++] = cz;
    arr[o++] = p.x;
    arr[o++] = p.y;
    arr[o++] = p.z || 0;
    arr[o++] = q.x;
    arr[o++] = q.y;
    arr[o++] = q.z || 0;
  }
  attr.needsUpdate = true;
  poly.label.position.set(cx + normal.x * 12, cy + normal.y * 12, cz + normal.z * 12);
}

/** Create/remove flat polygons in 3D (explicit hyperedges and groups).
 * The 2D Style setting does not apply here: polygons stay cheap while
 * volumetric blobs would not. Nothing in the regular view. */
export function syncHyperPolys() {
  if (!Graph3) return;
  const scene = Graph3.scene();
  const live = new Set();
  const groups = state.settings.showGroupsInHyper
    ? state.view3d.__groups || collectGroups(state.view3d)
    : [];
  if (isHyperView()) {
    for (const n of state.view3d.nodes) {
      if (!n.__isHyper) continue;
      live.add(n.id);
      if (!hyperPolys.get(n.id)) hyperPolys.set(n.id, makePoly(scene, n.__color || "#7aa2f7"));
    }
    for (const g of groups) {
      const key = `group:${g.group}`;
      live.add(key);
      if (!hyperPolys.get(key)) hyperPolys.set(key, makePoly(scene, g.color));
    }
  }
  for (const [id, poly] of [...hyperPolys]) {
    if (!live.has(id)) {
      disposePoly(scene, poly);
      hyperPolys.delete(id);
    }
  }
  updateHyperPolys();
}

/** Refresh polygon geometry at the current positions (called every frame). */
export function updateHyperPolys() {
  if (!hyperPolys.size) return;
  if (!isHyperView()) {
    for (const poly of hyperPolys.values()) poly.group.visible = false;
    return;
  }
  for (const n of state.view3d.nodes) {
    if (!n.__isHyper) continue;
    const poly = hyperPolys.get(n.id);
    if (!poly) continue;
    if (n.x === undefined) {
      poly.group.visible = false;
      continue;
    }
    drawPolyEntry(poly, n.__members || [], {
      selected: !!n.__selected,
      dimmed: !!n.__dim,
      depth: n.__nestDepth || 0,
      outer: !!n.__hasNested,
      color: n.__color || "#7aa2f7",
      labelText: hyperLabel(n),
      labelColor: n.__labelColor || labelColor("node"),
      caption: false,
    });
  }
  const groups = state.settings.showGroupsInHyper
    ? state.view3d.__groups || collectGroups(state.view3d)
    : [];
  const hovered = state.hovered;
  const hoverSet = state.view3d.__hoverSet || null;
  for (const g of groups) {
    const poly = hyperPolys.get(`group:${g.group}`);
    if (!poly) continue;
    const live = g.members.filter((m) => m.x !== undefined);
    if (live.length < 2) {
      poly.group.visible = false;
      continue;
    }
    const hot = hovered && live.some((m) => m.id === hovered || (hoverSet && hoverSet.has(m.id)));
    drawPolyEntry(poly, live, {
      selected: false,
      dimmed: !!hovered && !hot,
      depth: 0,
      outer: false,
      color: g.color,
      labelText: g.group,
      labelColor: labelColor("node"),
    });
  }
}

const LINK_SEGMENTS = 20;

export function recolorLink(l) {
  const col = l.__colors;
  if (!col) return;
  const s = l.__selected ? DANGER_RGB : l.__srcRGB || [122, 162, 247];
  const e = l.__selected ? DANGER_RGB : l.__tgtRGB || s;
  const n = col.length / 3 - 1;
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    col[i * 3] = (s[0] + (e[0] - s[0]) * t) / 255;
    col[i * 3 + 1] = (s[1] + (e[1] - s[1]) * t) / 255;
    col[i * 3 + 2] = (s[2] + (e[2] - s[2]) * t) / 255;
  }
  l.__geo.attributes.color.needsUpdate = true;
}

export function updateLinkCurve(lineObj, pos) {
  const start = pos && pos.start;
  const end = pos && pos.end;
  const arr = lineObj.__positions;
  if (!arr || !start || !end) return true;
  // 3d-force-graph passes the line object itself as the first argument; the edge data
  // lives in line.__linkData.
  const l = lineObj.__linkData || lineObj;
  const sprite = lineObj.__weightSprite || l.__weightSprite;
  const n = arr.length / 3 - 1;
  const loopNode = l.source && typeof l.source === "object" ? l.source : null;
  const isLoop = String(nidOf(l.source)) === String(nidOf(l.target));
  if (isLoop && loopNode) {
    // Loop: a circle around the node (single) or a fan petal, otherwise
    // the zero-length line is invisible.
    const g = loopGeometry(l, loopNode);
    const cx = start.x + g.dx;
    const cy = start.y + g.dy;
    const cz = start.z || 0;
    for (let i = 0; i <= n; i++) {
      const a = (i / n) * Math.PI * 2;
      arr[i * 3] = cx + Math.cos(a) * g.R;
      arr[i * 3 + 1] = cy + Math.sin(a) * g.R;
      arr[i * 3 + 2] = cz;
    }
    lineObj.__geo.attributes.position.needsUpdate = true;
    lineObj.__geo.computeBoundingSphere();
    if (sprite) {
      const caption = linkCaption(l);
      const [lx, ly] = loopCaptionPos(l, g, cx, cy, caption ? caption.size : 10);
      sprite.position.set(lx, ly, cz);
      refreshLinkWeightSprite(l);
    }
    return true;
  }
  const curve = l.__curve || (l.__linkData && l.__linkData.__curve);
  if (curve) {
    for (let i = 0; i <= n; i++) {
      const p = curve.getPoint(i / n);
      arr[i * 3] = p.x;
      arr[i * 3 + 1] = p.y;
      arr[i * 3 + 2] = p.z;
    }
  } else {
    const sx = start.x;
    const sy = start.y;
    const sz = start.z || 0;
    const ex = end.x;
    const ey = end.y;
    const ez = end.z || 0;
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      arr[i * 3] = sx + (ex - sx) * t;
      arr[i * 3 + 1] = sy + (ey - sy) * t;
      arr[i * 3 + 2] = sz + (ez - sz) * t;
    }
  }
  lineObj.__geo.attributes.position.needsUpdate = true;
  lineObj.__geo.computeBoundingSphere();
  if (sprite) {
    const chord = {
      x: (start.x + end.x) / 2,
      y: (start.y + end.y) / 2,
      z: ((start.z || 0) + (end.z || 0)) / 2,
    };
    const mid = curve ? curve.getPoint(0.5) : chord;
    const caption = linkCaption(l);
    const off = (caption && caption.size ? caption.size * 0.55 : 5) + 3;
    let nx;
    let ny;
    if (curve) {
      // The caption goes outside its arc: direction from the chord to the curve midpoint.
      nx = mid.x - chord.x;
      ny = mid.y - chord.y;
      const d = Math.hypot(nx, ny);
      if (d > 1e-6) {
        nx /= d;
        ny /= d;
      } else {
        nx = 0;
        ny = 1;
      }
    } else {
      // In a bidirectional pair the directions give opposite normals —
      // the captions go to opposite sides of the line.
      const dx = end.x - start.x;
      const dy = end.y - start.y;
      const len = Math.hypot(dx, dy) || 1;
      nx = -dy / len;
      ny = dx / len;
      if (!l.__bidirected && ny > 0) {
        nx = -nx;
        ny = -ny;
      }
    }
    sprite.position.set(mid.x + nx * off, mid.y + ny * off, mid.z);
    refreshLinkWeightSprite(l);
  }
  return true;
}

/** Recompute __curve and the 3D edge geometry from the current node positions —
 * the same math as the library (QuadraticBezier through a control point),
 * but without a simulation tick. Needed when the graph has settled and there are no ticks. */
export function refreshLinkCurves3d() {
  const byId = new Map(state.view3d.nodes.map((n) => [n.id, n]));
  for (const l of state.view3d.links) {
    const line = l.__obj;
    if (!line || !line.__positions) continue;
    const curv = linkCurveK(l) * LINK_CURVE_3D;
    const src = l.source && typeof l.source === "object" ? l.source.id : l.source;
    const tgt = l.target && typeof l.target === "object" ? l.target.id : l.target;
    const a = byId.get(src);
    const b = byId.get(tgt);
    if (!a || !b || a.x === undefined || b.x === undefined) continue;
    const u = new THREE.Vector3(a.x, a.y, a.z || 0);
    const h = new THREE.Vector3(b.x, b.y, b.z || 0);
    let curve = null;
    if (curv && u.distanceTo(h) > 0) {
      const g = new THREE.Vector3().subVectors(h, u);
      const f = h.x - u.x;
      const m = h.y - u.y || 0;
      const v = g
        .clone()
        .multiplyScalar(curv)
        .cross(f !== 0 || m !== 0 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0))
        .add(new THREE.Vector3().addVectors(u, h).divideScalar(2));
      curve = new THREE.QuadraticBezierCurve3(u, v, h);
    }
    l.__curve = curve;
    if (line.__linkData) line.__linkData.__curve = curve;
    updateLinkCurve(line, {
      start: { x: a.x, y: a.y, z: a.z || 0 },
      end: { x: b.x, y: b.y, z: b.z || 0 },
    });
  }
}

function nodeNearScreen(clientX, clientY) {
  if (!Graph3 || !graph3El || state.settings.showNodes === false) return false;
  const cam = Graph3.camera();
  const h = graph3El.clientHeight || innerHeight;
  const tanFov = Math.tan(((cam.fov || 50) * Math.PI) / 360);
  for (const n of state.view3d.nodes) {
    if (!isFinite(n.x) || !isFinite(n.y)) continue;
    const p = Graph3.graph2ScreenCoords(n.x, n.y, n.z || 0);
    const dist = cam.position.distanceTo(n);
    const rpx = Math.max(20, ((n.__r || 3.5) * (h / 2)) / Math.max(1, dist * tanFov)) + 8;
    if (Math.hypot(clientX - p.x, clientY - p.y) <= rpx) return true;
  }
  return false;
}

function loopAt3d(clientX, clientY) {
  if (!Graph3 || nodeNearScreen(clientX, clientY)) return null;
  const cam = Graph3.camera();
  const h = graph3El.clientHeight || innerHeight;
  const tanFov = Math.tan(((cam.fov || 50) * Math.PI) / 360);
  for (const l of state.view3d.links) {
    if (String(nidOf(l.source)) !== String(nidOf(l.target)) || isLinkHidden(l)) continue;
    const n = l.source;
    if (!n || typeof n !== "object" || !isFinite(n.x)) continue;
    const g = loopGeometry(l, n);
    const p = Graph3.graph2ScreenCoords(n.x + g.dx, n.y + g.dy, n.z || 0);
    const dist = cam.position.distanceTo(n);
    const rpx = g.R * (h / 2) / Math.max(1, dist * tanFov);
    if (Math.abs(Math.hypot(clientX - p.x, clientY - p.y) - rpx) <= Math.max(9, rpx * 0.4)) return l;
  }
  return null;
}

let loopSelectAt3 = 0;
export function setUp3d(handlers) {
  const trySelectLoop = (e) => {
    if (e.button !== 0) return false;
    const loop = loopAt3d(e.clientX, e.clientY);
    if (!loop) return false;
    loopSelectAt3 = performance.now();
    e.preventDefault();
    e.stopPropagation();
    handlers.onLinkClick(loop, e);
    return true;
  };
  graph3El.addEventListener("pointerup", (e) => trySelectLoop(e), true);
  graph3El.addEventListener(
    "click",
    (e) => {
      if (performance.now() - loopSelectAt3 < 500) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      trySelectLoop(e);
    },
    true
  );

  Graph3.nodeLabel(nodeTooltip)
    .linkLabel(linkTooltip)
    .nodeThreeObject(nodeThreeObject)
    .linkThreeObject((l) => {
      if (l.__obj) disposeLink3d(l);
      const geo = new THREE.BufferGeometry();
      const pos = new Float32Array((LINK_SEGMENTS + 1) * 3);
      const col = new Float32Array((LINK_SEGMENTS + 1) * 3);
      const s = l.__srcRGB || [122, 162, 247];
      const e = l.__tgtRGB || s;
      for (let i = 0; i <= LINK_SEGMENTS; i++) {
        const t = i / LINK_SEGMENTS;
        col[i * 3] = (s[0] + (e[0] - s[0]) * t) / 255;
        col[i * 3 + 1] = (s[1] + (e[1] - s[1]) * t) / 255;
        col[i * 3 + 2] = (s[2] + (e[2] - s[2]) * t) / 255;
      }
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
      const mat = new THREE.LineBasicMaterial({
        vertexColors: true,
        transparent: true,
        opacity: isLinkHidden(l) ? 0 : l.__opacity || 0.85,
        linewidth: Math.max(
          0.5,
          (state.settings.widthByWeight === false ? 1 : l.__weight || 1) * (state.settings.edgeWidth || 1)
        ),
      });
      const line = new THREE.Line(geo, mat);
      line.__geo = geo;
      line.__positions = pos;
      line.__colors = col;
      line.__linkData = l;
      const weightSprite = new THREE.Sprite(
        new THREE.SpriteMaterial({ transparent: true, depthWrite: false })
      );
      weightSprite.visible = false;
      line.add(weightSprite);
      l.__weightSprite = weightSprite;
      line.__weightSprite = weightSprite;
      l.__obj = line;
      l.__mat = mat;
      l.__geo = geo;
      l.__positions = pos;
      l.__colors = col;
      l.__born = performance.now();
      return line;
    })
    .linkPositionUpdate(updateLinkCurve)
    .linkDirectionalArrowLength((l) =>
      String(nidOf(l.source)) === String(nidOf(l.target)) || !state.directed ? 0 : 5
    )
    .linkDirectionalArrowRelPos(0.9)
    .linkOpacity(1)
    .linkDirectionalArrowColor((l) =>
      isLinkHidden(l)
        ? "rgba(0,0,0,0)"
        : l.__selected
          ? DANGER
          : l.__dim
            ? l.__dimArrowColor || "rgba(0,0,0,0.08)"
            : l.__tgtColor || l.__arrowColor || "#7aa2f7"
    )
    .onNodeClick((n, e) => {
      if (state.settings.showNodes !== false) handlers.onNodeClick(n, e);
    })
    .onNodeRightClick((n, e) => {
      if (state.settings.showNodes !== false) handlers.onNodeRightClick(n, e);
    })
    .onLinkClick((l, e) => {
      // Hidden links (membership spokes) are not clickable: treat as background.
      if (l && isLinkHidden(l)) {
        handlers.onBackgroundClick();
        return;
      }
      handlers.onLinkClick(l, e);
    })
    .onLinkRightClick((l, e) => {
      // Hidden links have no context menu: let the background menu open.
      if (l && isLinkHidden(l)) return;
      handlers.onLinkRightClick(l, e);
    })
    .onBackgroundClick(handlers.onBackgroundClick)
    .onNodeHover((n) => {
      // Hidden nodes must not catch hover/clicks (the Three.js raycaster
      // does not check visible).
      const visible = state.settings.showNodes !== false ? n : null;
      graph3El.style.cursor = visible ? "pointer" : "default";
      handlers.onNodeHover(visible);
    })
    .onLinkHover((l) => {
      // Hidden edges must not catch hover (the Three.js raycaster
      // does not check opacity).
      const visible = l && !isLinkHidden(l) ? l : null;
      graph3El.style.cursor = visible ? "pointer" : "default";
      handlers.onLinkHover(visible);
    })
    .onNodeDrag((n) => {
      // After stopping by alphaMin, the library's alphaTarget alone is not enough:
      // the engine checks alpha < alphaMin before it has time to grow,
      // and drag no longer "revives" the physics. We explicitly reheat on drag start.
      if (state.dragNode !== n) {
        state.dragNode = n;
        try {
          // softenTransition() after edits weakens center and damps
          // velocities; drag is an explicit reheat with full forces.
          const center = Graph3.d3Force("center");
          if (center) center.strength(state.settings.physics ? state.settings.gravity : 0);
          Graph3.d3VelocityDecay(0.4);
          Graph3.d3ReheatSimulation();
        } catch {}
      }
    })
    .onNodeDragEnd(handlers.onNodeDragEnd3d)
    .enableNodeDrag(true)
    .warmupTicks(60)
    .cooldownTime(1200);

  graph3El.addEventListener("pointerleave", () => {
    handlers.onNodeHover(null);
    handlers.onLinkHover(null);
  });

  const scene = Graph3.scene();
  for (const child of [...scene.children]) if (child.isLight) scene.remove(child);
  scene.add(new THREE.HemisphereLight(0x8899cc, 0x141a26, 0.9));
  const key = new THREE.DirectionalLight(0xffffff, 1.4);
  key.position.set(60, 100, 80);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x7aa2f7, 0.7);
  rim.position.set(-90, -30, -60);
  scene.add(rim);
}

/** Toggle the cheap sprite glow of nodes (the "Glow" setting). */
export function setGlowEnabled(on) {
  const enabled = !!on;
  const hideHubs = isHyperView() && isSpotMode();
  for (const n of state.view3d.nodes) {
    if (n.__glow) n.__glow.visible = enabled && !(n.__isHyper && hideHubs);
  }
}

/** The "Light" setting: diffuse/specular in the shader and node contact shadows. */
/** Hide/show nodes without touching edges and hyperedge shells. */
export function applyNodeVisibility3d() {
  const show = state.settings.showNodes !== false;
  for (const n of state.view3d.nodes) {
    if (n.__group) n.__group.visible = show;
  }
  if (Graph3) Graph3.enableNodeDrag(show);
}

export function applyLighting3d() {
  const on = state.settings.light !== false;
  // Hubs hidden in the Hypergraph view keep no shadow (like the body itself).
  const hideHubs = isHyperView() && isSpotMode();
  for (const n of state.view3d.nodes) {
    if (n.__sphereMat && n.__sphereMat.uniforms && n.__sphereMat.uniforms.uLight) {
      n.__sphereMat.uniforms.uLight.value = on ? 1 : 0;
    }
    if (n.__shadow) n.__shadow.visible = on && !(n.__isHyper && hideHubs);
  }
}

/** Apply edge width to existing 3D lines.
 * LineBasicMaterial.linewidth is not supported by all WebGL platforms,
 * but where it is, the setting works in 3D too. */
export function applyEdgeWidth3d() {
  const k = state.settings.edgeWidth || 1;
  for (const l of state.view3d.links) {
    const weightK = state.settings.widthByWeight === false ? 1 : l.__weight || 1;
    if (l.__mat) l.__mat.linewidth = Math.max(0.5, Math.min(8, weightK * k));
  }
}

/** Apply node size to existing 3D objects by scaling —
 * without recreating geometry or restarting the simulation. */
export function applyNodeSizes3d() {
  for (const n of state.view3d.nodes) {
    if (!n.__group) continue;
    const base = n.__geomR || n.__r || 3.5;
    const k = (n.__r || 3.5) / base;
    if (n.__sphereMesh) n.__sphereMesh.scale.setScalar(k);
    if (n.__glow) {
      const gs = base * 3.2 * k;
      n.__glow.scale.set(gs, gs, 1);
    }
    if (n.__label) n.__label.position.y = (n.__r || 3.5) + 8;
    if (n.__ring) n.__ringSizeK = k;
  }
}

export function releaseControls() {
  setTimeout(() => {
    const controls = Graph3 && Graph3.controls();
    if (controls && controls.domElement) {
      controls.domElement.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 0 }));
    }
  }, 0);
}

const tmpV = new THREE.Vector3();

export function animTick(now) {
  requestAnimationFrame(animTick);
  if (!state.mode3d) return;
  const t = now * 0.001;
  const cam = Graph3.camera();
  for (const n of state.view3d.nodes) {
    if (n.__born && n.__group) {
      const k = Math.min((now - n.__born) / 450, 1);
      const e = 1 - Math.pow(1 - k, 3);
      n.__group.scale.setScalar(0.01 + 0.99 * e);
      if (k >= 1) delete n.__born;
    }
    if (n.__ring) {
      const base = n.__ringSizeK || 1;
      // Distance compensation: in a wide shot the ring does not shrink to a thread,
      // up close it stays fit to the node (no smaller than proportional).
      tmpV.set(n.x, n.y, n.z || 0);
      const dist = cam.position.distanceTo(tmpV);
      const s = base * Math.max(1, dist / 550) * (1 + 0.12 * Math.sin(t * 5));
      n.__ring.scale.setScalar(s);
      n.__ring.material.opacity = 0.42 + 0.15 * (0.5 + 0.5 * Math.sin(t * 5));
    }
    if (n.__frozenRing) {
      n.__frozenRing.quaternion.copy(cam.quaternion);
    }
    if (n.__label && state.settings.showLabels && n.x !== undefined) {
      // No distance falloff: captions look the same at any distance.
      n.__label.material.opacity = n.__labelOpacity === undefined ? 1 : n.__labelOpacity;
    }
  }
  for (const l of state.view3d.links) {
    if (l.__born && l.__mat) {
      const k = Math.min((now - l.__born) / 400, 1);
      const e = 1 - Math.pow(1 - k, 3);
      const target = linkOpacity3d(l);
      l.__mat.opacity = target * e;
      if (k >= 1) delete l.__born;
    }
    // Hidden links (membership spokes in the Hypergraph view) must stay fully
    // invisible: the library refreshes arrow materials only on data join, and
    // line opacity can go stale across mode switches, so enforce visibility here.
    // (Raycast ignores visibility, so picking is filtered separately in setUp3d.)
    const hide = isLinkHidden(l);
    if (l.__obj && l.__obj.visible === hide) l.__obj.visible = !hide;
    const arrow = l.__arrowObj;
    if (arrow && arrow.visible === hide) arrow.visible = !hide;
  }
  updateHyperPolys();
}
