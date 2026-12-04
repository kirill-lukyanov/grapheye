import { state, DEFAULT_GROUP_PALETTE, defaultNodeColor } from "./state.js";

export const DANGER = "#f7768e";
export const DANGER_RGB = [247, 118, 142];

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/** Stable hash of a group name: fallback when the group isn't in the data yet. */
export function hashCode(s) {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return Math.abs(h);
}

function currentGroupPalette() {
  return Array.isArray(state.settings.groupPalette) && state.settings.groupPalette.length
    ? state.settings.groupPalette
    : DEFAULT_GROUP_PALETTE;
}

let groupPaletteKey = "";
let groupPaletteMap = new Map();
let paletteSignatureRef = null;
let paletteSignature = "";

function currentPaletteSignature() {
  const palette = state.settings.groupPalette;
  if (palette !== paletteSignatureRef) {
    paletteSignatureRef = palette;
    paletteSignature = Array.isArray(palette) ? palette.join(",") : "";
  }
  return paletteSignature;
}

/** Groups get palette colors in order of first appearance in the data:
 * this keeps up to 8 groups distinguishable, and new groups don't recolor
 * existing ones. */
function groupColorMap() {
  const palette = currentGroupPalette();
  const key = `${state.appliedRevision || ""}\u0000${currentPaletteSignature()}`;
  if (key === groupPaletteKey) return groupPaletteMap;
  const names = [];
  const seen = new Set();
  for (const n of state.data.nodes || []) {
    if (n.hyper) continue;
    const raw = n.attrs && n.attrs.group;
    if (raw === undefined || raw === null || String(raw).trim() === "") continue;
    const name = String(raw);
    if (seen.has(name)) continue;
    seen.add(name);
    names.push(name);
  }
  const map = new Map();
  names.forEach((name, i) => map.set(name, palette[i % palette.length]));
  groupPaletteKey = key;
  groupPaletteMap = map;
  return map;
}

/** Node color: an explicit attrs.color is handled by the caller.
 * For a group: explicit override from "Graph" → palette color.
 * For a node without a group — the shared default color. */
export function nodeColor(group) {
  const name = group === undefined || group === null ? "" : String(group);
  const groupColors = state.settings.groupColors;
  const custom = name.trim() && groupColors ? groupColors[name] : null;
  if (validColor(custom)) return custom;
  if (name.trim()) {
    const palette = currentGroupPalette();
    return groupColorMap().get(name) || palette[hashCode(name) % palette.length];
  }
  return validColor(state.settings.nodeColor) ? state.settings.nodeColor : defaultNodeColor();
}

/** Group comparator by custom order. Groups missing from the order go
 * after the listed ones and are sorted by name — so a new set of groups
 * doesn't reshuffle an already configured list. */
export function groupComparator(order = state.settings.groupOrder) {
  const rank = new Map();
  if (Array.isArray(order)) {
    order.forEach((name, i) => rank.set(String(name), i));
  }
  return (a, b) => {
    const ra = rank.has(String(a)) ? rank.get(String(a)) : Number.MAX_SAFE_INTEGER;
    const rb = rank.has(String(b)) ? rank.get(String(b)) : Number.MAX_SAFE_INTEGER;
    if (ra !== rb) return ra - rb;
    return String(a).localeCompare(String(b));
  };
}

export function sortGroupNames(names, order = state.settings.groupOrder) {
  return [...names].sort(groupComparator(order));
}

/** Display label: an empty label falls back to the ID (spec: the default label is empty). */
export function displayLabel(n) {
  if (!n) return "";
  const label = n.label === null || n.label === undefined ? "" : String(n.label);
  return label.trim() ? label : n.id === null || n.id === undefined ? "" : String(n.id);
}

export function validColor(v) {
  return typeof v === "string" && v.length > 0 && !!(window.CSS && CSS.supports && CSS.supports("color", v));
}

export function toHex(v) {
  try {
    return "#" + new THREE.Color(v).getHexString();
  } catch {
    return null;
  }
}

export function hexToRgb(hex) {
  const n = parseInt(String(hex).slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function shadeHex(hex, f) {
  return "#" + hexToRgb(hex).map((v) => ("0" + Math.min(255, Math.round(v * f)).toString(16)).slice(-2)).join("");
}

export function hexToRgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

export const nid = (v) => (v && typeof v === "object" ? v.id : v);

export function sameLinkIds(a, b) {
  return (nid(a.source) === nid(b.source) && nid(a.target) === nid(b.target)) || (nid(a.source) === nid(b.target) && nid(a.target) === nid(b.source));
}

/** Multiedge key. In a simple graph key is empty; for a MultiGraph networkx
 * provides the key in the payload, and without it parallel edges are indistinguishable. */
export function edgeKeyOf(l) {
  const key = l && typeof l === "object" ? l.key : undefined;
  return key === undefined || key === null ? "" : String(key);
}

/** Stable edge key for selection/hover and structural comparison. */
export function linkKey(source, target, directed = false, key = "", multi = state.multigraph) {
  const s = String(nid(source));
  const t = String(nid(target));
  const base = directed ? `${s}\u0000${t}` : s < t ? `${s}\u0000${t}` : `${t}\u0000${s}`;
  return multi ? `${base}\u0000${String(key ?? "")}` : base;
}

/** Edge key from a payload/view object: endpoints + key for multigraphs. */
export function linkIdentity(l, directed = false, multi = false) {
  return linkKey(l.source, l.target, directed, edgeKeyOf(l), multi);
}

export function distToSeg(x, y, x1, y1, x2, y2) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const l2 = dx * dx + dy * dy;
  let t = l2 ? ((x - x1) * dx + (y - y1) * dy) / l2 : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(x - (x1 + t * dx), y - (y1 + t * dy));
}

const PTR_SUPPRESS_MS = 350;

function ptrActivated(el) {
  el.__grapheyePtr = true;
  clearTimeout(el.__grapheyePtrTimer);
  el.__grapheyePtrTimer = setTimeout(() => {
    el.__grapheyePtr = false;
  }, PTR_SUPPRESS_MS);
}

function ptrActive(el) {
  return !!el.__grapheyePtr;
}

export function bindActivate(el, fn) {
  el.onpointerup = (e) => {
    if (e.button !== 0) return;
    ptrActivated(el);
    fn();
  };
  el.onclick = () => {
    if (ptrActive(el)) {
      el.__grapheyePtr = false;
      return;
    }
    fn();
  };
}

export function bindCheckbox(el, fn) {
  el.onpointerup = (e) => {
    if (e.button !== 0) return;
    ptrActivated(el);
    fn(!el.checked);
  };
  el.onclick = (e) => {
    if (ptrActive(el)) {
      el.__grapheyePtr = false;
      e.preventDefault();
      return;
    }
    fn(el.checked);
  };
}

// Keep observers alive: without a reference the browser may collect a ResizeObserver
// even while it's still observing an element.
const resizeWatchers = new Set();

/** Subscribe to element size changes. ResizeObserver catches both window
 * resizes and layout changes; the callback is coalesced into one rAF frame.
 * Returns an unsubscribe function. */
export function watchResize(el, cb) {
  let raf = 0;
  const schedule = () => {
    if (raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      cb();
    });
  };
  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(schedule);
    resizeWatchers.add(observer);
    observer.observe(el);
    return () => {
      resizeWatchers.delete(observer);
      observer.disconnect();
    };
  }
  window.addEventListener("resize", schedule);
  return () => {
    if (raf) cancelAnimationFrame(raf);
    window.removeEventListener("resize", schedule);
  };
}
