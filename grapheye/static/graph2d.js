import { state, LINK_CURVE_2D } from "./state.js";
import { nid, hexToRgba, shadeHex, distToSeg, DANGER, watchResize } from "./utils.js";
import { THEMES, themeLink, labelColor, labelOutlineColor, labelOutlineSize } from "./theme.js";
import {
  nodeTooltip,
  linkTooltip,
  isPinned,
  isSpotMode,
  isPolygonMode,
  hyperAreaOpacity,
  isHyperView,
  isLinkHidden,
  collectGroups,
  hyperLabel,
  linkCurveK,
  loopGeometry,
  loopCaptionPos,
} from "./viewcommon.js";
import { traceBlob, tracePolygon } from "./hyperblob.js";

/** Edge caption: label and weight in parentheses. The label and weight
 * sizes, colors and outlines are configured separately, so segments are drawn one by one. */
function drawEdgeCaption(ctx, l, cx, cy) {
  const attrs = l.attrs || {};
  const label = state.settings.showEdgeLabels !== false ? String(attrs.label ?? "").trim() : "";
  const showWeight = !!state.settings.showWeights;
  if (!label && !showWeight) return;
  const weight =
    attrs.weight === undefined || attrs.weight === null || String(attrs.weight).trim() === ""
      ? 1
      : attrs.weight;
  const labelText = label;
  const weightText = label ? `(${weight})` : String(weight);
  const labelSize = Math.max(1, Number(state.settings.edgeLabelSize) || 11);
  const weightSize = Math.max(1, Number(state.settings.weightLabelSize) || 10);
  const labelFont = `600 ${labelSize}px system-ui, sans-serif`;
  const weightFont = `600 ${weightSize}px system-ui, sans-serif`;
  const dimColor = state.settings.theme === "light" ? "#b9c1d4" : "#4b5266";

  ctx.save();
  ctx.font = labelFont;
  const lw = labelText ? ctx.measureText(labelText).width : 0;
  ctx.font = weightFont;
  const ww = showWeight ? ctx.measureText(weightText).width : 0;
  const gap = labelText && showWeight ? Math.max(2, labelSize * 0.25) : 0;
  let x = cx - (lw + gap + ww) / 2;

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";

  if (labelText) {
    ctx.font = labelFont;
    const strokeSize = labelOutlineSize("edge");
    if (strokeSize > 0) {
      ctx.lineWidth = strokeSize;
      ctx.strokeStyle = labelOutlineColor("edge");
      ctx.strokeText(labelText, x, cy);
    }
    ctx.fillStyle = l.__dim ? dimColor : labelColor("edge");
    ctx.fillText(labelText, x, cy);
    x += lw + gap;
  }
  if (showWeight) {
    ctx.font = weightFont;
    const strokeSize = labelOutlineSize("weight");
    if (strokeSize > 0) {
      ctx.lineWidth = strokeSize;
      ctx.strokeStyle = labelOutlineColor("weight");
      ctx.strokeText(weightText, x, cy);
    }
    ctx.fillStyle = l.__dim ? dimColor : labelColor("weight");
    ctx.fillText(weightText, x, cy);
  }
  ctx.restore();
}

/** Edge caption position. For a curved edge we take the midpoint of the quadratic
 * curve (the same control point as force-graph) and move the caption
 * outward from the chord — so in a bidirectional pair each caption sits by its
 * arc. For straight edges we keep the previous logic: one above, the other below. */
function edgeCaptionPosition(l, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const len = Math.hypot(dx, dy) || 1;
  const size = Math.max(Number(state.settings.edgeLabelSize) || 11, Number(state.settings.weightLabelSize) || 10);
  const d = size * 0.75 + 3;
  let nx = -dy / len;
  let ny = dx / len;
  let x = (ax + bx) / 2;
  let y = (ay + by) / 2;

  const curvature = linkCurveK(l) * LINK_CURVE_2D;
  if (curvature) {
    // force-graph: control = midpoint + (dy, -dx) * curvature.
    const cx = x + dy * curvature;
    const cy = y - dx * curvature;
    x = 0.25 * ax + 0.5 * cx + 0.25 * bx;
    y = 0.25 * ay + 0.5 * cy + 0.25 * by;
    // Outward — to the same side the arc bulges.
    const side = Math.sign(curvature);
    x += (dy / len) * d * side;
    y += (-dx / len) * d * side;
  } else if (l.__bidirected) {
    x += nx * d;
    y += ny * d;
  } else {
    if (ny > 0) {
      nx = -nx;
      ny = -ny;
    }
    x += nx * d;
    y += ny * d;
  }
  return [x, y];
}

/** Fill + a thin bright area edge (blob or polygon). Path is already built.
 * selColor — edge color of the selected area (theme accent by default).
 * level — nesting depth (inner areas are denser), outer — the area
 * has nested hyperedges: its edge is thinner and dashed.
 * stroke=false — fill only, no border (used for the polygon style).
 * All alphas are scaled by the "Area opacity" hyperedge setting. */
export function paintBlob2d(ctx, color, selected, dimmed, R, selColor, level = 0, outer = false, stroke = true) {
  // The slider sets the fill directly: 0 hides the area, 1 is fully opaque.
  const k = hyperAreaOpacity();
  const sel = selColor || (THEMES[state.settings.theme] || THEMES.dark).labelSel;
  const fillAlpha = dimmed
    ? 0.15 * k
    : selected
      ? Math.min(1, Math.max(k * 1.6, 0.25))
      : outer
        ? 0.5 * k
        : Math.min(1, k * (1 + level * 0.2));
  ctx.globalAlpha = 1;
  ctx.fillStyle = hexToRgba(color, fillAlpha);
  ctx.fill();
  if (!stroke) return;
  const strokeAlpha = (dimmed ? 0.15 : Math.min(0.8, 0.55 + level * 0.1)) * k;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.lineWidth = selected ? 2.5 : outer ? 1.4 : 1.8 + level * 0.1;
  ctx.strokeStyle = selected ? sel : hexToRgba(color, strokeAlpha);
  if (outer && !selected) ctx.setLineDash([6, 4]);
  else ctx.setLineDash([]);
  ctx.stroke();
  ctx.setLineDash([]);
}

let Graph2 = null;
let graph2El = null;
let graph2Size = { w: 0, h: 0 };

/** Fit the 2D canvas to the container size. By default force-graph
 * starts with window.innerWidth/innerHeight and does not track resizes itself. */
function syncSize2d() {
  if (!Graph2 || !graph2El) return;
  const w = Math.max(1, Math.round(graph2El.clientWidth));
  const h = Math.max(1, Math.round(graph2El.clientHeight));
  if (w === graph2Size.w && h === graph2Size.h) return;
  graph2Size = { w, h };
  // force-graph width/height do not restart the simulation: they only
  // recreate the canvas buffer and keep the current zoom center.
  Graph2.width(w).height(h);
}

export function init2d(el) {
  graph2El = el;
  Graph2 = ForceGraph()(el);
  syncSize2d();
  watchResize(el, syncSize2d);
}

export function get2d() {
  return Graph2;
}

/** Pause/resume the hidden 2D view. */
export function setActive2d(active) {
  if (!Graph2) return;
  if (!active) cancelSmoothZoom2d();
  const method = active ? "resumeAnimation" : "pauseAnimation";
  if (typeof Graph2[method] === "function") Graph2[method]();
  // No reheat is needed here: after structural edits graphData() sets
  // alpha = 1 itself, and explicit physics settings call reheat(). Restarting on
  // every return to the window/view switch is what makes the whole graph jump.
}

/** Blob/polygon geometry and caption position. The caption of a nested hyperedge
 * is raised above the top edge of the contour so it does not end up inside
 * the child area. */
function hyperSpotMetrics(node) {
  const members = (node.__members || []).filter((m) => isFinite(m.x) && isFinite(m.y));
  const maxR = members.length ? Math.max(...members.map((m) => m.__r || 3.5)) : 3.5;
  const nestH = node.__nestHeight || 0;
  const R = Math.max(16, maxR) + 30 + 18 * nestH;
  const polyPad = maxR + 12 + 10 * nestH;
  let labelX = node.x;
  let labelY = node.y;
  if (node.__hasNested && members.length) {
    // Take the nodes at the top edge (within 0.15R) so the caption does not
    // drift away from the top edge of the area.
    const minY = Math.min(...members.map((m) => m.y));
    const top = members.filter((m) => m.y <= minY + R * 0.15);
    labelX = top.reduce((s, m) => s + m.x, 0) / top.length;
    labelY = minY - R * 0.55 - 10;
  }
  let polyLabelX = node.x;
  let polyLabelY = node.y;
  if (node.__hasNested && !node.__nestedChild && members.length) {
    // Only the root of each nesting tree raises its polygon caption above the
    // top edge (like the blob one): nested hyperedges often share extreme vertices,
    // so raising every level stacks the captions on top of each other.
    // Inner labels stay at the hub centroid.
    const minY = Math.min(...members.map((m) => m.y));
    const top = members.filter((m) => m.y <= minY + 6);
    const base = top.length ? top : members;
    polyLabelX = base.reduce((s, m) => s + m.x, 0) / base.length;
    polyLabelY = minY - 14;
  }
  return { members, R, polyPad, labelX, labelY, polyLabelX, polyLabelY };
}

let labelMeasureCtx = null;
/** Hyperedge caption rectangle in graph coordinates (for hit testing). */
function hyperLabelRect(node, ctx) {
  const m = hyperSpotMetrics(node);
  const lx = isPolygonMode() ? m.polyLabelX : m.labelX;
  const ly = isPolygonMode() ? m.polyLabelY : m.labelY;
  const size = Math.max(1, Number(state.settings.nodeLabelSize) || 12);
  if (!ctx) {
    if (!labelMeasureCtx) labelMeasureCtx = document.createElement("canvas").getContext("2d");
    ctx = labelMeasureCtx;
  }
  ctx.font = `600 ${size}px system-ui, sans-serif`;
  const width = ctx.measureText(hyperLabel(node)).width;
  const padX = Math.max(6, size * 0.45);
  const padY = Math.max(4, size * 0.3);
  return {
    x: lx - width / 2 - padX,
    y: ly - size / 2 - padY,
    w: width + 2 * padX,
    h: size + 2 * padY,
  };
}

/** Whether a screen point hits the hyperedge caption (screen coordinates). */
function hyperLabelContains(sx, sy, node) {
  if (!Graph2) return false;
  const r = hyperLabelRect(node);
  const a = Graph2.graph2ScreenCoords(r.x, r.y);
  const b = Graph2.graph2ScreenCoords(r.x + r.w, r.y + r.h);
  return sx >= a.x && sx <= b.x && sy >= a.y && sy <= b.y;
}

/** Stroke a degenerate 2-member polygon (a segment between centers).
 * A fill would be invisible on a zero-area path, so the segment itself is drawn. */
function strokeSegment2d(ctx, color, selected, dimmed) {
  const k = hyperAreaOpacity();
  const sel = (THEMES[state.settings.theme] || THEMES.dark).labelSel;
  ctx.globalAlpha = 1;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.lineWidth = selected ? 2.5 : 2;
  ctx.strokeStyle = selected ? sel : hexToRgba(color, (dimmed ? 0.15 : 1) * k);
  ctx.stroke();
}

/** Hyperedge area: an organic blob or a filled polygon around the members + hub caption.
 * For nested hyperedges the area is built from the leaves of the whole subtree, and
 * the outer contour gets padding per level — child areas stay visible
 * inside instead of crossing the parent border. */
export function drawHyperSpot2d(node, ctx, drawLabel = true) {
  const { members, R, polyPad, labelX, labelY, polyLabelX, polyLabelY } = hyperSpotMetrics(node);
  const dimmed = !!node.__dim;
  const polygon = isPolygonMode();
  if (members.length) {
    const pts = members.map((m) => ({ x: m.x, y: m.y }));
    if (polygon) {
      const kind = tracePolygon(ctx, pts, polyPad);
      if (kind === "segment") {
        strokeSegment2d(ctx, node.__color, node.__selected, dimmed);
      } else if (kind) {
        paintBlob2d(
          ctx,
          node.__color,
          node.__selected,
          dimmed,
          R,
          undefined,
          node.__nestDepth || 0,
          !!node.__hasNested,
          false
        );
      }
    } else if (traceBlob(ctx, pts, R)) {
      paintBlob2d(
        ctx,
        node.__color,
        node.__selected,
        dimmed,
        R,
        undefined,
        node.__nestDepth || 0,
        !!node.__hasNested
      );
    }
  }
  const lx = polygon ? polyLabelX : labelX;
  const ly = polygon ? polyLabelY : labelY;
  if (drawLabel && state.settings.showLabels && isFinite(node.x) && isFinite(node.y)) {
    ctx.globalAlpha = dimmed ? 0.25 : 1;
    ctx.font = `600 ${state.settings.nodeLabelSize || 12}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const outlineSize = labelOutlineSize("node");
    const title = hyperLabel(node);
    if (outlineSize > 0) {
      ctx.lineWidth = outlineSize;
      ctx.strokeStyle = labelOutlineColor("node");
      ctx.strokeText(title, lx, ly);
    }
    ctx.fillStyle = node.__labelColor || labelColor("node");
    ctx.fillText(title, lx, ly);
    ctx.globalAlpha = 1;
  }
  if (node.__selected) {
    // Marker of the selected invisible hub — a small diamond at the centroid.
    ctx.strokeStyle = (THEMES[state.settings.theme] || THEMES.dark).labelSel;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(node.x, node.y - 7);
    ctx.lineTo(node.x + 7, node.y);
    ctx.lineTo(node.x, node.y + 7);
    ctx.lineTo(node.x - 7, node.y);
    ctx.closePath();
    ctx.stroke();
  }
}

/** Hyperedge hub in "Star" mode: a diamond instead of a circle. */
export function drawHyperHub2d(node, ctx) {
  const x = node.x;
  const y = node.y;
  const r = (node.__r || 4.6) * 1.25;
  const alpha = node.__dim ? 0.18 : 1;
  ctx.globalAlpha = alpha;
  drawNodeShadow(ctx, x, y, r);
  if (state.settings.bloom !== false) {
    const gr = r * 2.4;
    const glow = ctx.createRadialGradient(x, y, r * 0.25, x, y, gr);
    glow.addColorStop(0, hexToRgba(node.__color, 0.4));
    glow.addColorStop(1, hexToRgba(node.__color, 0));
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(x, y, gr, 0, 2 * Math.PI);
    ctx.fill();
  }
  const body = ctx.createLinearGradient(x - r, y - r, x + r, y + r);
  if (state.settings.light === false) {
    ctx.fillStyle = node.__color;
  } else {
    body.addColorStop(0, "#ffffff");
    body.addColorStop(0.3, node.__color);
    body.addColorStop(1, shadeHex(node.__color, 0.55));
    ctx.fillStyle = body;
  }
  ctx.beginPath();
  ctx.moveTo(x, y - r);
  ctx.lineTo(x + r, y);
  ctx.lineTo(x, y + r);
  ctx.lineTo(x - r, y);
  ctx.closePath();
  ctx.fill();
  // The dashed outline distinguishes a hub from regular nodes.
  ctx.strokeStyle = hexToRgba(node.__color, 0.9);
  ctx.lineWidth = 1.2;
  ctx.setLineDash([4, 3]);
  ctx.stroke();
  ctx.setLineDash([]);
  if (node.__selected) {
    ctx.strokeStyle = (THEMES[state.settings.theme] || THEMES.dark).labelSel;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(x, y - r - 4);
    ctx.lineTo(x + r + 4, y);
    ctx.lineTo(x, y + r + 4);
    ctx.lineTo(x - r - 4, y);
    ctx.closePath();
    ctx.stroke();
  }
  if (isPinned(node)) {
    ctx.strokeStyle = "rgba(125, 207, 255, 0.8)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x, y, r + 5.5, 0, 2 * Math.PI);
    ctx.stroke();
  }
  if (state.settings.showLabels) {
    ctx.font = `600 ${state.settings.nodeLabelSize || 12}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const outlineSize = labelOutlineSize("node");
    const ly = y + r + 10;
    const title = hyperLabel(node);
    if (outlineSize > 0) {
      ctx.lineWidth = outlineSize;
      ctx.strokeStyle = labelOutlineColor("node");
      ctx.strokeText(title, x, ly);
    }
    ctx.fillStyle = node.__labelColor || labelColor("node");
    ctx.fillText(title, x, ly);
  }
  ctx.globalAlpha = 1;
}

/** Soft shadow under the node: an ellipse with radial falloff. Cheaper than
 * canvas shadowBlur on every node, and disabled by the "Light" setting. */
function drawNodeShadow(ctx, x, y, r) {
  if (state.settings.light === false) return;
  const cy = y + r * 0.85;
  const grad = ctx.createRadialGradient(x, cy, r * 0.1, x, cy, r * 1.75);
  grad.addColorStop(0, "rgba(0,0,0,0.38)");
  grad.addColorStop(0.55, "rgba(0,0,0,0.14)");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.ellipse(x, cy, r * 1.45, r * 0.7, 0, 0, Math.PI * 2);
  ctx.fill();
}

export function nodeCanvas2d(node, ctx, gs) {
  const x = node.x;
  const y = node.y;
  if (!isFinite(x) || !isFinite(y)) return;
  // The "Show nodes" setting: edges and hyperedge areas remain,
  // spheres/diamonds and node labels are hidden.
  if (state.settings.showNodes === false) {
    if (node.__isHyper && isHyperView() && isSpotMode()) drawHyperSpot2d(node, ctx, false);
    return;
  }
  // Draw the area only in the "Hypergraph" view + area style.
  // In the regular graph view the hub is always a diamond with spokes (classic node-link).
  if (node.__isHyper && isHyperView() && isSpotMode()) {
    drawHyperSpot2d(node, ctx);
    return;
  }
  if (node.__isHyper) {
    drawHyperHub2d(node, ctx);
    return;
  }
  const r = node.__r || 3.5;
  if (!isFinite(x) || !isFinite(y) || !isFinite(r) || r <= 0) return;
  const alpha = node.__dim ? 0.18 : 1;
  ctx.globalAlpha = alpha;
  drawNodeShadow(ctx, x, y, r);
  if (state.settings.bloom !== false) {
    const gr = r * 2.6;
    const glow = ctx.createRadialGradient(x, y, r * 0.25, x, y, gr);
    glow.addColorStop(0, hexToRgba(node.__color, 0.45));
    glow.addColorStop(1, hexToRgba(node.__color, 0));
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(x, y, gr, 0, 2 * Math.PI);
    ctx.fill();
  }
  if (state.settings.light === false) {
    ctx.fillStyle = node.__color;
  } else {
    const body = ctx.createRadialGradient(x - r * 0.4, y - r * 0.45, r * 0.15, x, y, r);
    body.addColorStop(0, "#ffffff");
    body.addColorStop(0.28, node.__color);
    body.addColorStop(1, shadeHex(node.__color, 0.6));
    ctx.fillStyle = body;
  }
  ctx.beginPath();
  ctx.arc(x, y, r, 0, 2 * Math.PI);
  ctx.fill();
  if (node.__selected) {
    ctx.strokeStyle = (THEMES[state.settings.theme] || THEMES.dark).labelSel;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(x, y, r + 3, 0, 2 * Math.PI);
    ctx.stroke();
  }
  if (isPinned(node)) {
    ctx.strokeStyle = "rgba(125, 207, 255, 0.8)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x, y, r + 5.5, 0, 2 * Math.PI);
    ctx.stroke();
  }
  if (state.settings.showLabels) {
    ctx.font = `600 ${state.settings.nodeLabelSize || 12}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const outlineSize = labelOutlineSize("node");
    const ly = y + r + 10;
    const title = hyperLabel(node);
    if (outlineSize > 0) {
      ctx.lineWidth = outlineSize;
      ctx.strokeStyle = labelOutlineColor("node");
      ctx.strokeText(title, x, ly);
    }
    ctx.fillStyle = node.__labelColor || labelColor("node");
    ctx.fillText(title, x, ly);
  }
  ctx.globalAlpha = 1;
}

/** While the animated reset/centering is running, a forced redraw via
 * zoom(k, 0) would cut the tween short. We pause during the animation. */
let redrawHoldUntil = 0;
export function hold2dRedraw(ms) {
  redrawHoldUntil = performance.now() + Math.max(0, ms);
}

/** Prevent force-graph's built-in auto-zoom from firing on graphData():
 * it checks zoom() === lastSetZoom. A micro shift of k breaks that condition.
 * During the animated view reset we leave the tween alone. */
export function breakAutoZoom2d() {
  if (performance.now() < redrawHoldUntil || !Graph2) return;
  const k = Graph2.zoom();
  if (typeof k === "number" && k > 0) Graph2.zoom(k * (1 + 1e-9), 0);
}

export function redraw2d() {
  if (performance.now() < redrawHoldUntil) return;
  const k = Graph2.zoom();
  if (typeof k === "number") Graph2.zoom(k, 0);
}

/** Backing layer for group areas (automatic hyperedges): a separate canvas
 * under the main one — force-graph has no "draw under nodes" hook, and the areas
 * must lie below all nodes and update every frame (physics/zoom). */
let hyperOverlay = null;
let hyperOverlayCtx = null;
export function ensureHyperOverlay() {
  if (hyperOverlay || !graph2El) return;
  hyperOverlay = document.createElement("canvas");
  hyperOverlay.className = "hyper-overlay";
  hyperOverlay.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none;display:none;";
  graph2El.prepend(hyperOverlay);
  hyperOverlayCtx = hyperOverlay.getContext("2d");
}

function redrawHyperOverlay() {
  if (!hyperOverlay || !hyperOverlayCtx || !Graph2) return;
  const active = !state.mode3d && isHyperView() && !!state.settings.showGroupsInHyper;
  hyperOverlay.style.display = active ? "block" : "none";
  if (!active) return;
  const dpr = window.devicePixelRatio || 1;
  const w = graph2El.clientWidth;
  const h = graph2El.clientHeight;
  if (!w || !h) return;
  if (hyperOverlay.width !== Math.round(w * dpr) || hyperOverlay.height !== Math.round(h * dpr)) {
    hyperOverlay.width = Math.round(w * dpr);
    hyperOverlay.height = Math.round(h * dpr);
  }
  const ctx = hyperOverlayCtx;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, hyperOverlay.width, hyperOverlay.height);
  const zoom = Graph2.zoom();
  if (typeof zoom !== "number" || zoom <= 0) return;
  // graph2ScreenCoords is in viewport coordinates, so subtract the container rect.
  const rect = graph2El.getBoundingClientRect();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const hovered = state.hovered;
  const hoverSet = state.view2d.__hoverSet || null;
  for (const g of state.view2d.__groups || collectGroups(state.view2d)) {
    const live = g.members.filter((m) => isFinite(m.x) && isFinite(m.y));
    if (live.length < 2) continue;
    const pts = live.map((m) => {
      const p = Graph2.graph2ScreenCoords(m.x, m.y);
      return { x: p.x - rect.left, y: p.y - rect.top };
    });
    const maxR = Math.max(...live.map((m) => m.__r || 3.5));
    const polygon = isPolygonMode();
    const R = (Math.max(14, maxR) + 30) * zoom;
    const polyPad = (maxR + 12) * zoom;
    const hot = hovered && live.some((m) => m.id === hovered || (hoverSet && hoverSet.has(m.id)));
    const dimmed = !!hovered && !hot;
    if (polygon) {
      const kind = tracePolygon(ctx, pts, polyPad);
      if (!kind) continue;
      if (kind === "segment") {
        strokeSegment2d(ctx, g.color, false, dimmed);
      } else {
        paintBlob2d(ctx, g.color, false, dimmed, R, undefined, 0, false, false);
      }
    } else {
      if (!traceBlob(ctx, pts, R)) continue;
      paintBlob2d(ctx, g.color, false, dimmed, R);
    }
    if (state.settings.showLabels) {
      const cx = pts.reduce((s, q) => s + q.x, 0) / pts.length;
      const cy = Math.min(...pts.map((q) => q.y)) - 12;
      ctx.globalAlpha = dimmed ? 0.3 : 0.9;
      ctx.font = `600 ${state.settings.nodeLabelSize || 12}px system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineJoin = "round";
      const outlineSize = labelOutlineSize("node");
      if (outlineSize > 0) {
        ctx.lineWidth = outlineSize;
        ctx.strokeStyle = labelOutlineColor("node");
        ctx.strokeText(g.group, cx, cy);
      }
      ctx.fillStyle = labelColor("node");
      ctx.fillText(g.group, cx, cy);
      ctx.globalAlpha = 1;
    }
  }
  // Regular edges in the hyper view are drawn by force-graph's own lines,
  // so the capsule clouds are no longer needed.
}

export function tickHyperOverlay() {
  requestAnimationFrame(tickHyperOverlay);
  try {
    redrawHyperOverlay();
  } catch {
    // The container is not in the layout yet — try again next frame.
  }
}

export function refresh2dShadow() {
  if (state.mode3d) return;
  redraw2d();
  setTimeout(redraw2d, 400);
  setTimeout(redraw2d, 900);
  setTimeout(redraw2d, 1400);
}

/** Node under the cursor in 2D (for right-click when force-graph has not updated hover yet). */
export function nodeAt2d(clientX, clientY) {
  if (!Graph2) return null;
  const zoom = Graph2.zoom() || 1;
  const hidden = state.settings.showNodes === false;
  for (const node of state.view2d.nodes) {
    if (!isFinite(node.x) || !isFinite(node.y)) continue;
    if (hidden && !(node.__isHyper && isHyperView() && isSpotMode())) continue;
    // In the hyper view the hub is invisible: the caption is a full hit area.
    if (
      !hidden &&
      node.__isHyper &&
      isHyperView() &&
      isSpotMode() &&
      state.settings.showLabels &&
      hyperLabelContains(clientX, clientY, node)
    ) {
      return node;
    }
    const point = Graph2.graph2ScreenCoords(node.x, node.y);
    const radius = hidden ? 10 * zoom : ((node.__r || 3.5) + 3) * zoom;
    if (Math.hypot(clientX - point.x, clientY - point.y) <= radius) return node;
  }
  return null;
}

export function isPhantom2dNodeClick(sx, sy, n) {
  if (
    n.__isHyper &&
    isHyperView() &&
    isSpotMode() &&
    state.settings.showNodes !== false &&
    state.settings.showLabels &&
    hyperLabelContains(sx, sy, n)
  ) {
    return false;
  }
  const p = Graph2.graph2ScreenCoords(n.x, n.y);
  const r = (n.__r || 3.5) * Graph2.zoom() + 14;
  return Math.hypot(sx - p.x, sy - p.y) > r;
}

/** Distance from a point to a quadratic Bezier curve (approximated by segments).
 * Needed for hit testing curved edges: the library draws them as curves,
 * while a straight "to segment" check gives false misses. */
function distToQuadratic(x, y, x0, y0, cx, cy, x1, y1, steps = 24) {
  let best = Infinity;
  let px = x0;
  let py = y0;
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const mt = 1 - t;
    const qx = mt * mt * x0 + 2 * mt * t * cx + t * t * x1;
    const qy = mt * mt * y0 + 2 * mt * t * cy + t * t * y1;
    const d = distToSeg(x, y, px, py, qx, qy);
    if (d < best) best = d;
    px = qx;
    py = qy;
  }
  return best;
}

export function isPhantom2dLinkClick(sx, sy, l) {
  // Hidden edges ("Hypergraph" view) always miss, the click goes to the background.
  if (isLinkHidden(l)) return true;
  const byId = new Map(state.view2d.nodes.map((x) => [x.id, x]));
  const a = byId.get(nid(l.source));
  const b = byId.get(nid(l.target));
  if (!a || !b || a.x === undefined || b.x === undefined) return false;
  const pa = Graph2.graph2ScreenCoords(a.x, a.y);
  if (String(nid(l.source)) === String(nid(l.target))) {
    // A loop is drawn as a ring (single — around the node, several — as a fan):
    // the hit is measured against its ring edge.
    const zoom = Graph2.zoom() || 1;
    const g = loopGeometry(l, a);
    const pc = Graph2.graph2ScreenCoords(a.x + g.dx, a.y + g.dy);
    return Math.abs(Math.hypot(sx - pc.x, sy - pc.y) - g.R * zoom) > 12;
  }
  const pb = Graph2.graph2ScreenCoords(b.x, b.y);
  const curvatureK = linkCurveK(l);
  if (curvatureK) {
    // The same control point as in force-graph: midpoint + perpendicular
    // at distance len * curvature. The sign matters for the fan of parallel edges.
    const dx = pb.x - pa.x;
    const dy = pb.y - pa.y;
    const len = Math.hypot(dx, dy);
    if (len > 0) {
      const angle = Math.atan2(dy, dx);
      const offset = len * LINK_CURVE_2D * curvatureK;
      const cx = (pa.x + pb.x) / 2 + offset * Math.cos(angle - Math.PI / 2);
      const cy = (pa.y + pb.y) / 2 + offset * Math.sin(angle - Math.PI / 2);
      return distToQuadratic(sx, sy, pa.x, pa.y, cx, cy, pb.x, pb.y) > 12;
    }
  }
  return distToSeg(sx, sy, pa.x, pa.y, pb.x, pb.y) > 12;
}

function loopAt2d(clientX, clientY) {
  if (!Graph2 || nodeAt2d(clientX, clientY)) return null;
  for (const l of state.view2d.links) {
    if (String(nid(l.source)) !== String(nid(l.target)) || isLinkHidden(l)) continue;
    if (!isPhantom2dLinkClick(clientX, clientY, l)) return l;
  }
  return null;
}

/** Current smooth zoom animation in 2D (goal, anchor point and start). */
let zoom2dAnim = null;

/** Stop smooth zoom: e.g. before resetView or switching to 3D. */
export function cancelSmoothZoom2d() {
  if (zoom2dAnim && zoom2dAnim.raf) cancelAnimationFrame(zoom2dAnim.raf);
  zoom2dAnim = null;
}

function clamp2dZoom(k) {
  const min = Graph2 && typeof Graph2.minZoom === "function" ? Graph2.minZoom() : 0.01;
  const max = Graph2 && typeof Graph2.maxZoom === "function" ? Graph2.maxZoom() : 1e6;
  return Math.min(max ?? 1e6, Math.max(min ?? 0.01, k));
}

/** Smooth wheel zoom in 2D. The built-in d3-zoom changes the scale in jumps,
 * so we intercept wheel and drive the scale toward the goal via rAF. The center
 * is recomputed so the graph point under the cursor stays in place. */
function smoothZoom2d(e) {
  if (!Graph2 || !graph2El || typeof Graph2.zoom !== "function") return;
  e.preventDefault();
  e.stopPropagation();
  e.stopImmediatePropagation();
  const rect = graph2El.getBoundingClientRect();
  const k0 = Graph2.zoom();
  if (!(k0 > 0)) return;
  const c0 = Graph2.centerAt();
  const anchor = Graph2.screen2GraphCoords(e.clientX - rect.left, e.clientY - rect.top);
  if (!anchor || !c0) return;
  const delta = -e.deltaY * (e.deltaMode === 1 ? 0.05 : e.deltaMode ? 1 : 0.002) * (e.ctrlKey ? 10 : 1);
  const base = zoom2dAnim ? zoom2dAnim.goal : k0;
  const goal = clamp2dZoom(base * Math.pow(2, delta));
  if (!isFinite(goal) || Math.abs(goal - base) < 1e-9) return;
  cancelSmoothZoom2d();
  const anim = { goal, k0, c0, anchor, raf: 0 };
  zoom2dAnim = anim;
  const step = () => {
    if (zoom2dAnim !== anim) return;
    if (state.mode3d) {
      cancelSmoothZoom2d();
      return;
    }
    const cur = Graph2.zoom();
    const left = anim.goal - cur;
    const next = Math.abs(left) < Math.max(1e-4, anim.goal * 1e-3) ? anim.goal : cur + left * 0.35;
    // screen(g) = (g - center) * k + viewport/2; keep the anchor in place.
    const ratio = anim.k0 / next;
    const cx = anim.anchor.x + (anim.c0.x - anim.anchor.x) * ratio;
    const cy = anim.anchor.y + (anim.c0.y - anim.anchor.y) * ratio;
    Graph2.centerAt(cx, cy, 0);
    Graph2.zoom(next, 0);
    if (next === anim.goal) {
      cancelSmoothZoom2d();
      return;
    }
    anim.raf = requestAnimationFrame(step);
  };
  anim.raf = requestAnimationFrame(step);
}

let loopSelectAt = 0;
export function setUp2d(handlers) {
  ensureHyperOverlay();
  tickHyperOverlay();
  // Intercept the wheel before d3-zoom: otherwise the scale changes in jumps.
  graph2El.addEventListener("wheel", smoothZoom2d, { capture: true, passive: false });
  graph2El.addEventListener("pointerdown", cancelSmoothZoom2d, true);
  // Loops are drawn manually and have no built-in force-graph hit test:
  // we select one on pointerup and swallow the following click so the background
  // does not clear the selection.
  const trySelectLoop = (e) => {
    if (e.button !== 0) return false;
    const loop = loopAt2d(e.clientX, e.clientY);
    if (!loop) return false;
    loopSelectAt = performance.now();
    e.preventDefault();
    e.stopPropagation();
    handlers.onLinkClick(loop, e);
    return true;
  };
  graph2El.addEventListener("pointerup", (e) => trySelectLoop(e), true);
  graph2El.addEventListener(
    "click",
    (e) => {
      if (performance.now() - loopSelectAt < 500) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      trySelectLoop(e);
    },
    true
  );
  // Right-click on a node should not depend on the library's hover state: on trackpads
  // and with synthetic clicks hoverObj may not be set.
  graph2El.addEventListener(
    "pointerdown",
    (e) => {
      if (e.button !== 2 || state.dragNode) return;
      const node = nodeAt2d(e.clientX, e.clientY);
      if (!node) return;
      e.preventDefault();
      e.stopPropagation();
      handlers.onNodeRightClick(node);
    },
    true
  );
  graph2El.addEventListener("pointerleave", () => {
    handlers.onNodeHover(null);
    handlers.onLinkHover(null);
  });
  Graph2.backgroundColor("transparent")
    .nodeLabel(nodeTooltip)
    .linkLabel(linkTooltip)
    .nodeCanvasObjectMode(() => "replace")
    .nodeCanvasObject(nodeCanvas2d)
    // Hit area = the node's visual radius. Without this the library catches
    // hover with a fixed-radius circle (nodeVal/nodeRelSize = 4): edges of
    // large nodes did not hover, and for small ones the area was larger than the node.
    .nodePointerAreaPaint((node, color, ctx) => {
      if (state.settings.showNodes === false && !(node.__isHyper && isHyperView() && isSpotMode())) return;
      ctx.fillStyle = color;
      ctx.beginPath();
      if (node.__isHyper) {
        if (isHyperView() && isSpotMode()) {
          // Invisible hub: the main hit area is the caption, plus
          // a small area at the centroid if labels are hidden.
          if (state.settings.showNodes !== false && state.settings.showLabels) {
            const r = hyperLabelRect(node, ctx);
            ctx.rect(r.x, r.y, r.w, r.h);
          }
          ctx.arc(node.x, node.y, 10, 0, 2 * Math.PI, false);
        } else {
          const r = (node.__r || 4.6) * 1.25 + 3;
          ctx.moveTo(node.x, node.y - r);
          ctx.lineTo(node.x + r, node.y);
          ctx.lineTo(node.x, node.y + r);
          ctx.lineTo(node.x - r, node.y);
          ctx.closePath();
        }
      } else {
        const r = (node.__r || 3.5) + 2;
        ctx.arc(node.x, node.y, r, 0, 2 * Math.PI, false);
      }
      ctx.fill();
    })
    .linkColor((l) => {
      if (isLinkHidden(l)) return "rgba(0,0,0,0)";
      // Loops are drawn manually as rings (see linkCanvasObject): hide the native
      // line from a node to itself, it would add a small artifact loop when curved.
      if (String(nid(l.source)) === String(nid(l.target))) return "rgba(0,0,0,0)";
      return l.__selected ? DANGER : l.__dim ? l.__dimColor : l.__color || themeLink();
    })
    .linkWidth((l) => {
      if (isLinkHidden(l)) return 0;
      const k = (state.settings.edgeWidth || 1) * (l.__widthK || 1);
      const weightK = state.settings.widthByWeight === false ? 1 : l.__weight || 1;
      if (l.__isMembership) return 0.8 * weightK * k;
      return (l.__selected || l.__hovered ? 3 : 1.2 * weightK) * k;
    })
    .linkDirectionalArrowLength((l) => {
      // Loops are drawn manually; undirected graphs have no arrows.
      if (String(nid(l.source)) === String(nid(l.target))) return 0;
      return state.directed ? 5 : 0;
    })
    .linkDirectionalArrowRelPos(0.9)
    .linkDirectionalArrowColor((l) =>
      isLinkHidden(l)
        ? "rgba(0,0,0,0)"
        : l.__selected
          ? DANGER
          : l.__dim
            ? l.__dimArrowColor
            : l.__arrowColor || "#7aa2f7"
    )
    .linkCanvasObjectMode(() => "after")
    .linkCanvasObject((l, ctx) => {
      if (isLinkHidden(l)) return;
      const a = l.source;
      const b = l.target;
      if (!a || !b || !isFinite(a.x) || !isFinite(b.x)) return;
      const loop = String(nid(a)) === String(nid(b));
      const theme = THEMES[state.settings.theme] || THEMES.dark;
      if (loop) {
        // force-graph does not draw loops (start === end): we draw the ring ourselves.
        // A single loop goes around the node, several as fan petals.
        const g = loopGeometry(l, a);
        const cx = a.x + g.dx;
        const cy = a.y + g.dy;
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, g.R, 0, 2 * Math.PI);
        const weightK = state.settings.widthByWeight === false ? 1 : l.__weight || 1;
        ctx.lineWidth = Math.max(1, (l.__widthK || 1) * (state.settings.edgeWidth || 1) * weightK);
        ctx.strokeStyle = l.__selected ? DANGER : l.__dim ? l.__dimColor : l.__color || theme.link;
        ctx.stroke();
        ctx.restore();
        const fs = Math.max(Number(state.settings.edgeLabelSize) || 11, Number(state.settings.weightLabelSize) || 10);
        const [lx, ly] = loopCaptionPos(l, g, cx, cy, fs);
        drawEdgeCaption(ctx, l, lx, ly);
        return;
      }
      const [lx, ly] = edgeCaptionPosition(l, a.x, a.y, b.x, b.y);
      drawEdgeCaption(ctx, l, lx, ly);
    })
    .onNodeClick(handlers.onNodeClick)
    .onNodeRightClick(handlers.onNodeRightClick)
    .onLinkClick((l, e) => {
      if (isLinkHidden(l)) {
        handlers.onBackgroundClick();
        return;
      }
      if (e && isPhantom2dLinkClick(e.clientX, e.clientY, l)) {
        handlers.onBackgroundClick();
        return;
      }
      handlers.onLinkClick(l, e);
    })
    .onLinkRightClick(handlers.onLinkRightClick)
    .onBackgroundClick(() => handlers.onBackgroundClick())
    .onNodeHover((n) => {
      graph2El.style.cursor = n ? "pointer" : "default";
      handlers.onNodeHover(n);
    })
    .onLinkHover((l) => {
      graph2El.style.cursor = l ? "pointer" : "default";
      handlers.onLinkHover(l);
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
          const center = Graph2.d3Force("center");
          if (center) center.strength(state.settings.physics ? state.settings.gravity : 0);
          Graph2.d3VelocityDecay(0.4);
          Graph2.d3ReheatSimulation();
        } catch {}
      }
    })
    .onNodeDragEnd(handlers.onNodeDragEnd2d)
    .enableNodeDrag(true)
    .warmupTicks(60)
    .cooldownTime(1200);
}
