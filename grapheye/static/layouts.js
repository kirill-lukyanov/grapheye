// Geometric layouts: pure math, no dependencies.
// Input: nodes — array of view nodes ({id, attrs}), links — view edges
// (source/target — id or {id} objects). Output: Map id -> [x, y, z].
// Deterministic: the same input yields the same positions.
import { nid, groupComparator } from "./utils.js";

export const LOCAL_LAYOUTS = [
  { id: "circle", title: "Circle" },
  { id: "grid", title: "Grid" },
  { id: "hierarchy", title: "Hierarchy" },
  { id: "byGroup", title: "By group" },
  { id: "sphere", title: "Sphere" },
  { id: "spiral", title: "Spiral" },
];

// Server-side (networkx) layouts — computed by the backend.
export const SERVER_LAYOUTS = [
  { id: "spring", title: "Spring" },
  { id: "kamada_kawai", title: "Kamada-Kawai" },
  { id: "spectral", title: "Spectral" },
  { id: "shell", title: "Shells" },
  { id: "planar", title: "Planar" },
];

function sortedIds(nodes) {
  return nodes.map((n) => n.id).slice().sort();
}

function adjacency(nodes, links) {
  const adj = new Map(nodes.map((n) => [n.id, new Set()]));
  for (const l of links) {
    const s = nid(l.source);
    const t = nid(l.target);
    if (adj.has(s) && adj.has(t) && s !== t) {
      adj.get(s).add(t);
      adj.get(t).add(s);
    }
  }
  return adj;
}

function pickRoot(nodes, links, rootId) {
  if (rootId && nodes.some((n) => n.id === rootId)) return rootId;
  // Otherwise — the highest-degree node, ties broken by id (first one).
  const deg = new Map(nodes.map((n) => [n.id, 0]));
  for (const l of links) {
    const s = nid(l.source);
    const t = nid(l.target);
    if (deg.has(s)) deg.set(s, deg.get(s) + 1);
    if (deg.has(t)) deg.set(t, deg.get(t) + 1);
  }
  let best = null;
  let bestDeg = -1;
  for (const id of sortedIds(nodes)) {
    const d = deg.get(id) || 0;
    if (d > bestDeg) {
      bestDeg = d;
      best = id;
    }
  }
  return best;
}

function circlePos(n, linkDistance) {
  if (n <= 1) return new Map();
  const spacing = Math.max(60, linkDistance * 1.2);
  const R = Math.max(120, (n * spacing) / (2 * Math.PI));
  return { R, spacing };
}

export function layoutCircle(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const ids = sortedIds(nodes);
  const out = new Map();
  if (!ids.length) return out;
  if (ids.length === 1) {
    out.set(ids[0], [0, 0, 0]);
    return out;
  }
  const { R } = circlePos(ids.length, ld);
  ids.forEach((id, i) => {
    const a = (i / ids.length) * 2 * Math.PI - Math.PI / 2;
    out.set(id, [Math.cos(a) * R, Math.sin(a) * R, 0]);
  });
  return out;
}

export function layoutGrid(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const ids = sortedIds(nodes);
  const out = new Map();
  if (!ids.length) return out;
  const cols = Math.max(1, Math.ceil(Math.sqrt(ids.length)));
  const step = ld * 1.8;
  ids.forEach((id, i) => {
    const c = i % cols;
    const r = Math.floor(i / cols);
    const rows = Math.ceil(ids.length / cols);
    out.set(id, [(c - (cols - 1) / 2) * step, (r - (rows - 1) / 2) * step, 0]);
  });
  return out;
}

export function layoutSphere(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const ids = sortedIds(nodes);
  const out = new Map();
  if (!ids.length) return out;
  if (ids.length === 1) {
    out.set(ids[0], [0, 0, 0]);
    return out;
  }
  const R = Math.max(140, Math.sqrt(ids.length) * ld * 0.9);
  const golden = Math.PI * (3 - Math.sqrt(5));
  ids.forEach((id, i) => {
    const y = 1 - (i / (ids.length - 1)) * 2;
    const rad = Math.sqrt(Math.max(0, 1 - y * y));
    const th = golden * i;
    out.set(id, [Math.cos(th) * rad * R, y * R, Math.sin(th) * rad * R]);
  });
  return out;
}

export function layoutSpiral(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const ids = sortedIds(nodes);
  const out = new Map();
  if (!ids.length) return out;
  if (ids.length === 1) {
    out.set(ids[0], [0, 0, 0]);
    return out;
  }
  // The same Archimedean spiral as networkx.spiral_layout (resolution 0.35):
  // consecutive nodes lie close together along the turn instead of scattering
  // across the disk. Otherwise the "Spiral" button in the editor and the server
  // layout from the API produced visually different results.
  const resolution = 0.35;
  const raw = ids.map((_, i) => [i * Math.cos(resolution * i), i * Math.sin(resolution * i)]);
  const cx = raw.reduce((sum, p) => sum + p[0], 0) / raw.length;
  const cy = raw.reduce((sum, p) => sum + p[1], 0) / raw.length;
  const centered = raw.map(([x, y]) => [x - cx, y - cy]);
  const lim = Math.max(...centered.map(([x, y]) => Math.max(Math.abs(x), Math.abs(y))), 1e-9);
  // Like networkx's rescale_layout: the maximum absolute coordinate = scale.
  const scale = Math.max(140, ld * 4.3);
  ids.forEach((id, i) => {
    out.set(id, [(centered[i][0] * scale) / lim, (centered[i][1] * scale) / lim, 0]);
  });
  return out;
}

export function layoutByGroup(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const out = new Map();
  if (!nodes.length) return out;
  const groups = new Map();
  for (const n of nodes) {
    const g = n.attrs && n.attrs.group !== undefined && n.attrs.group !== null && String(n.attrs.group).trim() !== ""
      ? String(n.attrs.group)
      : "—";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(n.id);
  }
  const keys = [...groups.keys()].sort(groupComparator(opts.groupOrder));
  const colStep = Math.max(220, ld * 3);
  const rowStep = ld * 1.6;
  keys.forEach((g, gi) => {
    const ids = groups.get(g).slice().sort();
    const x = (gi - (keys.length - 1) / 2) * colStep;
    ids.forEach((id, j) => {
      out.set(id, [x, (j - (ids.length - 1) / 2) * rowStep, 0]);
    });
  });
  return out;
}

// Barycentric layer ordering (Sugiyama heuristic): several
// top-down and bottom-up sweeps, each layer sorted by the average
// position of its neighbors in the adjacent layer. Sharply reduces edge
// crossings. Deterministic: ties are broken by id, the sort is stable.
function orderLayersBarycenter(layers, adj) {
  const rank = new Map();
  layers.forEach((layer, li) => {
    layer.sort();
    for (const id of layer) rank.set(id, li);
  });
  const indexOf = new Map();
  const reindex = () => {
    indexOf.clear();
    for (const layer of layers) layer.forEach((id, j) => indexOf.set(id, j));
  };
  reindex();
  const barycenter = (id, other) => {
    let sum = 0;
    let count = 0;
    for (const nb of adj.get(id) || []) {
      if (rank.get(nb) === other) {
        sum += indexOf.get(nb);
        count++;
      }
    }
    // No neighbors in the adjacent layer — keep the current position.
    return count ? sum / count : indexOf.get(id);
  };
  const sortLayer = (li, other) => {
    const key = new Map(layers[li].map((id) => [id, barycenter(id, other)]));
    layers[li].sort((a, b) => key.get(a) - key.get(b) || (a < b ? -1 : a > b ? 1 : 0));
    reindex();
  };
  for (let sweep = 0; sweep < 4; sweep++) {
    for (let li = 1; li < layers.length; li++) sortLayer(li, li - 1);
    for (let li = layers.length - 2; li >= 0; li--) sortLayer(li, li + 1);
  }
}

// Hierarchy: BFS layers from the root + barycentric ordering.
// Unreachable nodes (other components) get their own BFS offset along X,
// so components sit side by side.
export function layoutHierarchy(nodes, links, opts = {}) {
  const ld = opts.linkDistance || 65;
  const out = new Map();
  if (!nodes.length) return out;
  const adj = adjacency(nodes, links);
  const hStep = ld * 1.6;
  const vStep = ld * 2.0;
  // In 3D the Y axis points up, in 2D (canvas force-graph) it points down. So that
  // the root is always on top, in flat view layers go to +Y, in 3D to -Y.
  const yDir = opts.flat ? 1 : -1;
  const visited = new Set();
  let compOffset = 0;
  const roots = [];
  const firstRoot = pickRoot(nodes, links, opts.rootId);
  if (firstRoot) roots.push(firstRoot);
  for (const id of sortedIds(nodes)) if (!roots.includes(id)) roots.push(id);

  for (const root of roots) {
    if (visited.has(root)) continue;
    // BFS of a single component.
    const layers = [];
    const depth = new Map([[root, 0]]);
    const queue = [root];
    visited.add(root);
    while (queue.length) {
      const cur = queue.shift();
      const d = depth.get(cur);
      if (!layers[d]) layers[d] = [];
      layers[d].push(cur);
      const neigh = [...(adj.get(cur) || [])].sort();
      for (const nb of neigh) {
        if (!visited.has(nb)) {
          visited.add(nb);
          depth.set(nb, d + 1);
          queue.push(nb);
        }
      }
    }
    orderLayersBarycenter(layers, adj);
    let compWidth = 0;
    for (const layer of layers) compWidth = Math.max(compWidth, layer.length);
    layers.forEach((layer, li) => {
      layer.forEach((id, j) => {
        out.set(id, [compOffset + (j - (layer.length - 1) / 2) * hStep, yDir * li * vStep, 0]);
      });
    });
    compOffset += compWidth * hStep + hStep * 2;
  }
  // Center everything around zero.
  if (out.size) {
    let sx = 0;
    let sy = 0;
    for (const [, p] of out) {
      sx += p[0];
      sy += p[1];
    }
    const cx = sx / out.size;
    const cy = sy / out.size;
    for (const [id, p] of out) out.set(id, [p[0] - cx, p[1] - cy, p[2]]);
  }
  return out;
}

export function computeLocalLayout(name, nodes, links, opts = {}) {
  switch (name) {
    case "circle":
      return layoutCircle(nodes, links, opts);
    case "grid":
      return layoutGrid(nodes, links, opts);
    case "hierarchy":
      return layoutHierarchy(nodes, links, opts);
    case "byGroup":
      return layoutByGroup(nodes, links, opts);
    case "sphere":
      return layoutSphere(nodes, links, opts);
    case "spiral":
      return layoutSpiral(nodes, links, opts);
    default:
      throw new Error(`Unknown layout: ${name}`);
  }
}
