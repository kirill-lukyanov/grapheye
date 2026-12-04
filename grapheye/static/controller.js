import { state, scheduleSave, defaultNodeColor } from "./state.js";
import { sameLinkIds, nid, edgeKeyOf, DANGER, esc, validColor, toHex, nodeColor, displayLabel, distToSeg, groupComparator, sortGroupNames } from "./utils.js";
import { THEMES, applyTheme, applyBackground, labelColor } from "./theme.js";
import {
  decorate,
  buildView,
  applyCodePos,
  isPinned,
  pinNode,
  unpinNode,
  recomputeLinkCounts,
  sameGraphStructure,
  isHyperView,
  isLinkHidden,
  linkOpacity3d,
  hyperLabel,
  visualLinkKey,
  loopGeometry,
} from "./viewcommon.js";
import {
  get3d,
  recolorLink,
  setGlowEnabled,
  applyNodeSizes3d,
  setLabelSprite,
  releaseControls,
  applyHyperMode3d,
  applyEdgeWidth3d,
  refreshLinkCurves3d,
  refreshLinkWeightSprite,
  applyLighting3d,
  applyNodeVisibility3d,
  setActive3d,
  disposeNode3d,
  disposeLink3d,
} from "./graph3d.js";
import {
  get2d,
  redraw2d,
  refresh2dShadow,
  isPhantom2dNodeClick,
  isPhantom2dLinkClick,
  setActive2d,
  nodeAt2d,
  hold2dRedraw,
  breakAutoZoom2d,
  cancelSmoothZoom2d,
} from "./graph2d.js";
import { computeLocalLayout } from "./layouts.js";
import { applyPhysics, killSim, applyCurve, setPhysicsForces, scheduleReheat, refreshCollide, softenTransition, applyContinuousPhysics } from "./physics.js";
import { request } from "./api.js";
import { toast, ask, updateStatus, syncSettingsUi } from "./ui.js";
import {
  graph3El,
  graph2El,
  btnMode,
  contextMenu,
  ctxAdd,
  ctxEdge,
  ctxNodeActions,
  ctxLoop,
  ctxFreeze,
  ctxTwoActions,
  ctxEdgeDir,
  ctxEdgeBi,
  ctxEdgeUndir,
  ctxHyper,
  ctxDelEdges,
  ctxTripleActions,
  ctxClique,
  ctxStar,
  ctxCycle,
  ctxChain,
  ctxDel,
  panelInspector,
  panelGraph,
  modal,
  edgeModal,
  edgeNodeList,
  edgeNodeInput,
  edgeNodeOptions,
  edgeNodeAdd,
  edgeTypeEl,
  edgeLabelEl,
  edgeWeightEl,
  edgeHyperIdRow,
  edgeHyperIdEl,
  edgeHint,
  edgeCancel,
  edgeOk,
  selectionBox,
} from "./dom.js";

const arrowLengthForLink = (l) =>
  String(nid(l.source)) === String(nid(l.target)) || !state.directed ? 0 : 5;

function applyLinkSelection() {
  state.selected = state.selLinks.size ? state.selLinks.values().next().value : null;
}

export function isLinkSelected(l) {
  return state.selLinks.has(visualLinkKey(l));
}

export function selectLink(sel) {
  state.selNodes = new Set();
  state.selLinks = new Map([
    [visualLinkKey(sel), { source: nid(sel.source), target: nid(sel.target), key: edgeKeyOf(sel) }],
  ]);
  applyLinkSelection();
  applySelectionVisuals();
  updateStatus();
}

export function toggleLinkSelection(sel) {
  state.selNodes = new Set();
  const key = visualLinkKey(sel);
  if (state.selLinks.has(key)) state.selLinks.delete(key);
  else state.selLinks.set(key, { source: nid(sel.source), target: nid(sel.target), key: edgeKeyOf(sel) });
  applyLinkSelection();
  applySelectionVisuals();
  updateStatus();
}

export function selectNode(id) {
  state.selected = null;
  state.selLinks = new Map();
  state.selNodes = new Set([id]);
  applySelectionVisuals();
  updateStatus();
}

export function toggleNodeSelection(id) {
  state.selected = null;
  state.selLinks = new Map();
  if (state.selNodes.has(id)) state.selNodes.delete(id);
  else state.selNodes.add(id);
  applySelectionVisuals();
  updateStatus();
}

export function addNodeToSelection(id) {
  state.selected = null;
  state.selLinks = new Map();
  state.selNodes.add(id);
  applySelectionVisuals();
  updateStatus();
}

export function selectAllNodes() {
  state.selected = null;
  state.selLinks = new Map();
  state.selNodes = new Set(state.data.nodes.map((n) => n.id));
  applySelectionVisuals();
  updateStatus();
}

export function clearSelection() {
  if (!state.selected && !state.selNodes.size && !state.selLinks.size) return;
  state.selected = null;
  state.selNodes = new Set();
  state.selLinks = new Map();
  applySelectionVisuals();
  updateStatus();
}

// -- Context menu and freezing ---------------------------------------

function viewsNode(id) {
  return [state.view3d, state.view2d]
    .map((view) => view.nodes.find((n) => n.id === id))
    .filter(Boolean);
}

/** Node in the active view: freezing may have been enabled in 2D or 3D only. */
function activeViewNode(id) {
  const view = state.mode3d ? state.view3d : state.view2d;
  return view.nodes.find((n) => n.id === id) || viewsNode(id)[0];
}

function selectedViewNodes() {
  return [...state.selNodes].map(activeViewNode).filter(Boolean);
}

function reheatBoth() {
  if (!state.settings.physics) return;
  // After structural edits softenTransition() damps center and velocities;
  // on an explicit reheat we restore the forces to their normal state.
  setPhysicsForces(true);
  get3d().d3ReheatSimulation();
  get2d().d3ReheatSimulation();
}

/** Freeze/unfreeze a single node in all views. */
export function togglePinNode(id) {
  const nodes = viewsNode(id);
  if (!nodes.length) return;
  const primary = activeViewNode(id);
  const unpinning = isPinned(primary);
  let skipped = 0;
  for (const n of nodes) {
    if (unpinning) {
      if (n.__codePosKey) {
        skipped++;
        continue;
      }
      unpinNode(n);
    } else {
      pinNode(n);
    }
  }
  applySelectionVisuals();
  redraw2d();
  reheatBoth();
  scheduleSave();
  const label = displayLabel(primary);
  if (unpinning) {
    if (skipped) toast(`Node "${label}": position is set in code — remove x/y/z to unfreeze`);
    else toast(`Node "${label}" unfrozen`);
  } else {
    toast(`Node "${label}" frozen`);
  }
}

/** Freeze/unfreeze the selection (or the node under the cursor if empty). */
export function togglePinSelection() {
  const ids = state.selNodes.size ? [...state.selNodes] : state.hovered ? [state.hovered] : [];
  if (!ids.length) {
    toast("Select a node or hover over one");
    return;
  }
  const primaries = ids.map(activeViewNode).filter(Boolean);
  if (!primaries.length) {
    toast("Select a node");
    return;
  }
  const unpinning = primaries.every(isPinned);
  let skipped = 0;
  for (const id of ids) {
    for (const n of viewsNode(id)) {
      if (unpinning) {
        if (n.__codePosKey) {
          skipped++;
          continue;
        }
        unpinNode(n);
      } else {
        pinNode(n);
      }
    }
  }
  applySelectionVisuals();
  redraw2d();
  reheatBoth();
  scheduleSave();
  const count = ids.length;
  if (unpinning) {
    if (skipped) toast(`Unfrozen nodes: ${count} (skipped code positions: ${skipped})`);
    else toast(`Unfrozen nodes: ${count}`);
  } else {
    toast(`Frozen nodes: ${count}`);
  }
}

export function isContextMenuOpen() {
  return !!contextMenu && !contextMenu.classList.contains("hidden");
}

export function updateContextMenu() {
  if (!contextMenu) return;
  const target = state.contextTarget;
  const nSel = state.selNodes.size;
  const selNodes = selectedViewNodes();
  const allPinned = selNodes.length > 0 && selNodes.every(isPinned);
  const hasNode = target && target.type === "node";
  const hasLink = target && target.type === "link";

  ctxAdd.disabled = false;
  // "Create edge" is shown only on empty space with no selection:
  // with selected nodes, the E key does the same.
  const nothingSelected = !hasNode && !hasLink && !nSel && !state.selLinks.size;
  ctxEdge.classList.toggle("hidden", !nothingSelected);
  ctxEdge.disabled = !nothingSelected;
  ctxNodeActions.classList.toggle("hidden", nSel < 1);
  ctxTwoActions.classList.toggle("hidden", nSel !== 2);
  ctxTripleActions.classList.toggle("hidden", nSel < 3);
  ctxDelEdges.classList.toggle("hidden", nSel < 2);
  ctxDelEdges.disabled = nSel < 2;
  ctxDel.disabled = !hasNode && !hasLink && !nSel && !state.selLinks.size;

  ctxLoop.disabled = nSel < 1;
  ctxHyper.disabled = nSel < 1;
  // In a directed graph — only directed links; in an undirected one —
  // only a plain edge.
  ctxEdgeDir.classList.toggle("hidden", !state.directed);
  ctxEdgeBi.classList.toggle("hidden", !state.directed);
  ctxEdgeUndir.classList.toggle("hidden", state.directed);
  let freezeText;
  if (nSel >= 1) {
    freezeText = allPinned ? "Unfreeze selected" : "Freeze selected";
  } else if (hasNode) {
    const node = activeViewNode(target.node.id);
    freezeText = node && isPinned(node) ? "Unfreeze" : "Freeze";
  } else {
    freezeText = "Freeze";
  }
  ctxFreeze.innerHTML = `${freezeText} <kbd>F</kbd>`;
}

/** Graph coordinates under a screen point in the active view. In 2D — the inverse
 * d3-zoom transform; in 3D — the camera ray through the point and the focus plane
 * (orbit center), because a screen point defines a whole ray. */
function graphPosAt(clientX, clientY) {
  if (state.mode3d) {
    const g = get3d();
    const cam = g && g.camera();
    if (!cam || typeof THREE === "undefined") return null;
    const rect = graph3El.getBoundingClientRect();
    const w = Math.max(1, rect.width);
    const h = Math.max(1, rect.height);
    const ndc = new THREE.Vector2(
      ((clientX - rect.left) / w) * 2 - 1,
      -(((clientY - rect.top) / h) * 2 - 1)
    );
    const controls = g.controls && g.controls();
    const target = controls && controls.target ? controls.target : new THREE.Vector3(0, 0, 0);
    const normal = new THREE.Vector3();
    cam.getWorldDirection(normal);
    const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal, target);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, cam);
    const hit = new THREE.Vector3();
    if (!ray.ray.intersectPlane(plane, hit)) return null;
    if (!isFinite(hit.x) || !isFinite(hit.y) || !isFinite(hit.z)) return null;
    return [hit.x, hit.y, hit.z];
  }
  const g = get2d();
  if (!g) return null;
  const rect = graph2El.getBoundingClientRect();
  const p = g.screen2GraphCoords(clientX - rect.left, clientY - rect.top);
  if (!p || !isFinite(p.x) || !isFinite(p.y)) return null;
  return [p.x, p.y, 0];
}

export function openContextMenu(target, x = state.pointer.x, y = state.pointer.y) {
  state.contextTarget = target || { type: "background" };
  state.contextPos = graphPosAt(x, y);
  state.contextOpenedAt = performance.now();
  if (target && target.type === "node") {
    if (!state.selNodes.has(target.node.id)) selectNode(target.node.id);
  } else if (target && target.type === "link") {
    selectLink(target.link);
  }
  updateContextMenu();
  contextMenu.classList.remove("hidden");
  // After showing, measure the real size and clamp to the window edges.
  const rect = contextMenu.getBoundingClientRect();
  const px = Math.max(8, Math.min(x, innerWidth - rect.width - 8));
  const py = Math.max(8, Math.min(y, innerHeight - rect.height - 8));
  contextMenu.style.left = `${px}px`;
  contextMenu.style.top = `${py}px`;
  const first = contextMenu.querySelector("button:not([disabled]):not([hidden])");
  if (first) first.focus({ preventScroll: true });
}

export function closeContextMenu() {
  if (!contextMenu) return;
  contextMenu.classList.add("hidden");
  state.contextTarget = null;
  state.contextPos = null;
}

export function runContextAction(action) {
  const target = state.contextTarget;
  const ids = [...state.selNodes];
  const pos = state.contextPos;
  closeContextMenu();
  if (action === "add") addNode(pos);
  else if (action === "edge") openEdgeDialog({ ids });
  else if (action === "loop") createLoops(ids);
  else if (action === "delete") deleteSelection();
  else if (action === "edge-dir") createEdgeBetween(ids, "directed");
  else if (action === "edge-bi") createEdgeBetween(ids, "bidirected");
  else if (action === "edge-undir") createEdgeBetween(ids, "undirected");
  else if (action === "hyper") addHyperedgeFromSelection();
  else if (action === "del-edges") deleteEdgesBetweenSelection();
  else if (action === "clique") createPattern("clique", ids);
  else if (action === "star") createPattern("star", ids);
  else if (action === "cycle") createPattern("cycle", ids);
  else if (action === "chain") createPattern("chain", ids);
  else if (action === "freeze") {
    if (state.selNodes.size) togglePinSelection();
    else if (target && target.type === "node") togglePinNode(target.node.id);
    else togglePinSelection();
  }
}

let hoverFrame = null;

function flushHover() {
  hoverFrame = null;
  decorate(state.view3d);
  decorate(state.view2d);
  applySelectionVisuals();
}

export function setHover(id) {
  if (id === null) {
    // onNodeHover(null) also fires when moving onto a link: don't reset link hover.
    if (state.hovered === null) return;
    state.hovered = null;
    if (!hoverFrame) hoverFrame = requestAnimationFrame(flushHover);
    return;
  }
  if (state.hovered === id && !state.hoveredLink) return;
  state.hovered = id;
  state.hoveredLink = null;
  // Mousemove can fire dozens of times per second: recompute the highlight
  // at most once per frame.
  if (!hoverFrame) hoverFrame = requestAnimationFrame(flushHover);
}

/** Link hover: everything dims except the link itself and its endpoints.
 * Hidden edges (showEdges=false, hyper membership) never catch hover. */
export function setHoverLink(l) {
  if (l && isLinkHidden(l)) l = null;
  const next = l
    ? { key: visualLinkKey(l), source: nid(l.source), target: nid(l.target), edgeKey: edgeKeyOf(l) }
    : null;
  const same = (!next && !state.hoveredLink) || (next && state.hoveredLink && next.key === state.hoveredLink.key);
  if (same && !state.hovered) return;
  state.hoveredLink = next;
  state.hovered = null;
  if (!hoverFrame) hoverFrame = requestAnimationFrame(flushHover);
}

/** E key: open the create-edge dialog with the current selection. */
export async function linkSelectedNodes() {
  openEdgeDialog({ ids: [...state.selNodes] });
}

export function handleNodeClick(n, e) {
  if (state.suppressNodeClick) {
    state.suppressNodeClick = false;
    return;
  }
  if (!state.mode3d && e && isPhantom2dNodeClick(e.clientX, e.clientY, n)) {
    clearSelection();
    return;
  }
  const now = Date.now();
  const multi = !!(e && (e.ctrlKey || e.metaKey));
  const add = !!(e && e.shiftKey);
  if (!multi && !add) {
    state.lastClick = { id: n.id, t: now };
    selectNode(n.id);
    return;
  }
  state.lastClick = { id: null, t: 0 };
  if (multi) toggleNodeSelection(n.id);
  else addNodeToSelection(n.id);
}

export function handleNodeRightClick(n) {
  openContextMenu({ type: "node", node: n });
}

export function handleLinkRightClick(l) {
  if (l && isLinkHidden(l)) return;
  openContextMenu({ type: "link", link: l });
}

export async function addNode(at = null) {
  // Capture the position before opening the dialog: while it is open the mouse
  // moves over buttons/inputs and state.pointer no longer points at the graph.
  const pos = at || graphPosAt(state.pointer.x, state.pointer.y);
  const id = (await ask("New node", "Node ID", ""))?.trim();
  if (!id) return;
  if (state.data.nodes.some((n) => String(n.id) === id)) {
    toast(`Node "${id}" already exists`);
    return;
  }
  try {
    const payload = await request("POST", "/api/graph/nodes", { id, label: "" });
    if (pos) {
      state.savedPos.pos2d.set(id, [pos[0], pos[1], 0]);
      state.savedPos.pos3d.set(id, [pos[0], pos[1], pos[2] || 0]);
    }
    try {
      applyServerData(payload);
    } finally {
      state.savedPos.pos2d.delete(id);
      state.savedPos.pos3d.delete(id);
    }
  } catch (e) {
    console.error("addNode failed:", e);
  }
}

/** Add any missing nodes (the edge dialog creates them automatically). */
async function ensureNodes(ids) {
  const existing = new Set(state.data.nodes.map((n) => String(n.id)));
  const missing = [...new Set(ids.map(String))].filter((id) => id && !existing.has(id));
  for (const id of missing) {
    applyServerData(await request("POST", "/api/graph/nodes", { id, label: "" }));
  }
  return missing;
}

export async function deleteNode(id) {
  try {
    applyServerData(await request("DELETE", `/api/graph/nodes/${encodeURIComponent(id)}`));
  } catch (e) {
    console.error("deleteNode failed:", e);
  }
}

export async function deleteNodes(ids) {
  try {
    applyServerData(await request("POST", "/api/graph/nodes/bulk-delete", { ids }));
  } catch (e) {
    console.error("deleteNodes failed:", e);
  }
}

export async function addEdge(source, target) {
  try {
    applyServerData(await request("POST", "/api/graph/edges", { source, target }));
  } catch (e) {
    console.error("addEdge failed:", e);
  }
}

export async function deleteLink(l) {
  try {
    const source = nid(l.source);
    const target = nid(l.target);
    // Query params instead of a body: some proxies strip the body on DELETE.
    let q = `?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}`;
    if (state.multigraph) q += `&key=${encodeURIComponent(edgeKeyOf(l))}`;
    applyServerData(await request("DELETE", `/api/graph/edges${q}`));
  } catch (e) {
    console.error("deleteLink failed:", e);
  }
}

export async function deleteLinks(links) {
  try {
    applyServerData(await request("POST", "/api/graph/edges/bulk-delete", { edges: links }));
  } catch (e) {
    console.error("deleteLinks failed:", e);
  }
}

// -- Creating edges, loops and patterns ----------------------------------

function edgeExists(idA, idB) {
  return state.data.links.some((l) => {
    const s = String(nid(l.source));
    const t = String(nid(l.target));
    if (state.directed) return s === idA && t === idB;
    return (s === idA && t === idB) || (s === idB && t === idA);
  });
}

function visualPairExists(idA, idB) {
  return edgeExists(idA, idB) || edgeExists(idB, idA);
}

function edgeSpec(a, b, weight, label) {
  const attrs = {};
  const text = String(label ?? "").trim();
  if (text) attrs.label = text;
  return Object.keys(attrs).length ? { source: a, target: b, weight, attrs } : { source: a, target: b, weight };
}

function specsForPair(a, b, type, weight, label) {
  if (type === "loop" || a === b) return [edgeSpec(a, a, weight, label)];
  if (!state.directed) return [edgeSpec(a, b, weight, label)];
  if (type === "bidirected" || type === "undirected") {
    return [edgeSpec(a, b, weight, label), edgeSpec(b, a, weight, label)];
  }
  return [edgeSpec(a, b, weight, label)];
}

async function postEdges(specs) {
  if (!specs.length) return;
  if (specs.length === 1) {
    applyServerData(await request("POST", "/api/graph/edges", specs[0]));
  } else {
    applyServerData(await request("POST", "/api/graph/edges/bulk", { edges: specs }));
  }
}

export async function createEdgeBetween(ids, type, weight) {
  const list = [...new Set(ids.map(String))];
  if (list.length !== 2) {
    toast("An edge needs exactly 2 nodes");
    return;
  }
  if (list[0] === list[1]) type = "loop";
  // In a multigraph parallel edges are allowed: don't block an existing pair.
  if (!state.multigraph) {
    if (type !== "loop") {
      if (type === "directed" ? edgeExists(list[0], list[1]) : visualPairExists(list[0], list[1])) {
        toast("Such an edge already exists");
        return;
      }
    } else if (edgeExists(list[0], list[0])) {
      toast("Such a loop already exists");
      return;
    }
  }
  try {
    await postEdges(specsForPair(list[0], list[1], type, weight));
  } catch (e) {
    console.error("createEdgeBetween failed:", e);
  }
}

export async function createLoops(ids) {
  const list = [...new Set(ids.map(String))];
  if (!list.length) {
    toast("Select a node");
    return;
  }
  const specs = (state.multigraph ? list : list.filter((id) => !edgeExists(id, id))).map((id) =>
    edgeSpec(id, id, undefined)
  );
  if (!specs.length) {
    toast("Loops already exist");
    return;
  }
  try {
    await postEdges(specs);
    toast(`Created loops: ${specs.length}`);
  } catch (e) {
    console.error("createLoops failed:", e);
  }
}

const PATTERN_TITLES = { clique: "Clique", star: "Star", cycle: "Cycle", chain: "Chain" };

export async function createPattern(kind, ids) {
  const list = [...new Set(ids.map(String))];
  if (list.length < 3) {
    toast("Select 3+ nodes");
    return;
  }
  const pairs = [];
  if (kind === "clique") {
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) pairs.push([list[i], list[j], "undirected"]);
    }
  } else if (kind === "star") {
    for (let i = 1; i < list.length; i++) pairs.push([list[0], list[i], "undirected"]);
  } else if (kind === "cycle") {
    for (let i = 0; i < list.length; i++) pairs.push([list[i], list[(i + 1) % list.length], state.directed ? "directed" : "undirected"]);
  } else if (kind === "chain") {
    for (let i = 0; i + 1 < list.length; i++) pairs.push([list[i], list[i + 1], state.directed ? "directed" : "undirected"]);
  }
  const specs = [];
  for (const [a, b, type] of pairs) {
    if (state.multigraph || (!visualPairExists(a, b) && a !== b)) specs.push(...specsForPair(a, b, type, undefined));
  }
  if (!specs.length) {
    toast("Such edges already exist");
    return;
  }
  try {
    await postEdges(specs);
    toast(`${PATTERN_TITLES[kind] || "Pattern"}: added ${specs.length} edges`);
  } catch (e) {
    console.error("createPattern failed:", e);
  }
}

export async function deleteEdgesBetweenSelection() {
  const ids = new Set([...state.selNodes].map(String));
  if (ids.size < 2) {
    toast("Select 2+ nodes");
    return;
  }
  const links = state.data.links.filter(
    (l) => ids.has(String(nid(l.source))) && ids.has(String(nid(l.target)))
  );
  const hubs = new Set();
  for (const n of state.data.nodes) {
    if (!n.hyper) continue;
    const members = state.data.links
      .filter((l) => String(nid(l.source)) === String(n.id) || String(nid(l.target)) === String(n.id))
      .map((l) => (String(nid(l.source)) === String(n.id) ? String(nid(l.target)) : String(nid(l.source))));
    if (members.length && members.every((m) => ids.has(m))) hubs.add(String(n.id));
  }
  if (!links.length && !hubs.size) {
    toast("No edges between the selected nodes");
    return;
  }
  try {
    if (links.length) {
      applyServerData(
        await request("POST", "/api/graph/edges/bulk-delete", {
          edges: links.map((l) => ({
            source: nid(l.source),
            target: nid(l.target),
            key: edgeKeyOf(l),
          })),
        })
      );
    }
    if (hubs.size) {
      applyServerData(await request("POST", "/api/graph/nodes/bulk-delete", { ids: [...hubs] }));
    }
    toast(`Deleted edges: ${links.length}${hubs.size ? `, hyperedges: ${hubs.size}` : ""}`);
  } catch (e) {
    console.error("deleteEdgesBetweenSelection failed:", e);
  }
}

// -- Create edge/hyperedge dialog ----------------------------------

let edgeDialogIds = [];
let edgeDialogEditIndex = null;
let edgeDialogBusy = false;

function edgeDialogDuplicate() {
  // In a multigraph even a fully matching pair is a new parallel edge.
  if (state.multigraph) return false;
  const ids = edgeDialogIds;
  // Hyperedges with the same members are allowed — check plain links only.
  if (edgeTypeEl.value === "hyper") return false;
  if (ids.length === 1) return edgeExists(ids[0], ids[0]);
  if (ids.length === 2) {
    return edgeTypeEl.value === "directed"
      ? edgeExists(ids[0], ids[1])
      : visualPairExists(ids[0], ids[1]);
  }
  return false;
}

function renderEdgeDialog() {
  const byId = new Map(state.data.nodes.map((n) => [String(n.id), n]));
  edgeNodeList.innerHTML = edgeDialogIds
    .map((id, i) => {
      if (edgeDialogEditIndex === i) {
        return `<div class="edge-item editing" data-edge-id="${esc(id)}">
          <span class="edge-num">${i + 1}</span>
          <input class="edge-edit-input" type="text" data-edge-edit-input="${i}" value="${esc(id)}" spellcheck="false" aria-label="Node ID">
          <button type="button" data-edge-edit-ok="${i}" title="Done">OK</button>
          <button type="button" data-edge-edit-cancel="${i}" title="Cancel">×</button>
        </div>`;
      }
      const n = byId.get(id);
      const name = n ? displayLabel(n) : id;
      const idText = n && name !== id ? `<span class="muted">${esc(id)}</span>` : '<span class="muted">will be created</span>';
      return `<div class="edge-item${n ? "" : " missing"}" data-edge-id="${esc(id)}">
        <span class="edge-num">${i + 1}</span>
        <span class="edge-name">${esc(name)}</span>${idText}
        <button type="button" data-edge-edit="${i}" title="Edit ID">✎</button>
        <button type="button" data-edge-up="${i}" title="Up" ${i === 0 ? "disabled" : ""}>↑</button>
        <button type="button" data-edge-down="${i}" title="Down" ${i === edgeDialogIds.length - 1 ? "disabled" : ""}>↓</button>
        <button type="button" data-edge-remove="${i}" title="Remove">×</button>
      </div>`;
    })
    .join("");

  edgeNodeOptions.innerHTML = state.data.nodes
    .map((n) => `<option value="${esc(n.id)}">${esc(displayLabel(n))}</option>`)
    .join("");

  const count = edgeDialogIds.length;
  const allowed =
    count === 1
      ? ["loop", "hyper"]
      : count === 2
        ? state.directed
          ? ["directed", "bidirected", "hyper"]
          : ["undirected", "hyper"]
        : ["hyper"];
  const wanted = allowed.includes(edgeTypeEl.value) ? edgeTypeEl.value : allowed[0];
  edgeTypeEl.value = wanted;
  edgeTypeEl.disabled = count === 0 || count >= 3;
  const isHyper = wanted === "hyper" || count >= 3;
  edgeHyperIdRow.classList.toggle("hidden", !isHyper);
  for (const opt of edgeTypeEl.options) {
    opt.hidden = !allowed.includes(opt.value);
  }
  edgeModal.querySelector("h3").textContent = isHyper
    ? "Create hyperedge"
    : count === 1
      ? "Create loop"
      : "Create edge";

  let hint = "";
  let ok = count >= 1;
  if (count && edgeDialogDuplicate()) {
    hint = count >= 3 || edgeTypeEl.value === "hyper" ? "Such a hyperedge already exists" : count === 1 ? "Such a loop already exists" : "Such an edge already exists";
    ok = false;
  }
  const hyperId = isHyper ? edgeHyperIdEl.value.trim() : "";
  if (hyperId) {
    if (edgeDialogIds.includes(hyperId)) {
      hint = `ID "${hyperId}" is already in the members list`;
      ok = false;
    } else if (state.data.nodes.some((n) => String(n.id) === hyperId)) {
      hint = `Node "${hyperId}" already exists`;
      ok = false;
    } else if (/[\\/]/.test(hyperId)) {
      hint = "ID cannot contain / or \\";
      ok = false;
    } else if (hyperId.length > 200) {
      hint = "ID is too long (maximum 200 characters)";
      ok = false;
    }
  }
  edgeHint.textContent = hint;
  edgeOk.disabled = !ok || edgeDialogBusy;
}

export function openEdgeDialog({ ids = [], type } = {}) {
  edgeDialogIds = [...new Set(ids.map(String))].slice(0, 64);
  edgeDialogEditIndex = null;
  edgeDialogBusy = false;
  if (type) edgeTypeEl.value = type;
  else if (edgeDialogIds.length === 2) edgeTypeEl.value = state.directed ? "directed" : "undirected";
  else if (edgeDialogIds.length === 1) edgeTypeEl.value = "loop";
  edgeLabelEl.value = "";
  edgeWeightEl.value = "1";
  edgeHyperIdEl.value = "";
  renderEdgeDialog();
  edgeModal.classList.remove("hidden");
  edgeNodeInput.value = "";
  edgeNodeInput.focus();
  setTimeout(() => edgeNodeInput.focus(), 30);
}

function closeEdgeDialog() {
  if (edgeModal.classList.contains("hidden")) return;
  edgeModal.classList.add("hidden");
  edgeDialogIds = [];
  edgeDialogEditIndex = null;
  edgeDialogBusy = false;
}

function addEdgeDialogNode() {
  const id = edgeNodeInput.value.trim();
  if (!id) return;
  edgeNodeInput.value = "";
  if (edgeDialogIds.includes(id)) {
    toast(`Node "${id}" is already in the list`);
    return;
  }
  edgeDialogIds.push(id);
  renderEdgeDialog();
  edgeNodeInput.focus();
}

function commitEdgeDialogEdit() {
  const input = edgeNodeList.querySelector("[data-edge-edit-input]");
  if (!input) return;
  const i = Number(input.dataset.edgeEditInput);
  const next = input.value.trim();
  if (!next) {
    toast("Specify a node ID");
    input.focus();
    return;
  }
  if (edgeDialogIds.some((id, j) => j !== i && id === next)) {
    toast(`Node "${next}" is already in the list`);
    input.focus();
    return;
  }
  edgeDialogIds[i] = next;
  edgeDialogEditIndex = null;
  renderEdgeDialog();
}

async function submitEdgeDialog() {
  if (edgeDialogBusy || edgeOk.disabled) return;
  const ids = [...edgeDialogIds];
  const weightRaw = edgeWeightEl.value.trim();
  const weight = weightRaw === "" ? undefined : Number(weightRaw);
  if (weight !== undefined && !Number.isFinite(weight)) {
    edgeHint.textContent = "Weight must be a number";
    return;
  }
  const type = edgeTypeEl.value;
  const label = edgeLabelEl.value.trim();
  const hyperId = type === "hyper" ? edgeHyperIdEl.value.trim() : "";
  edgeDialogBusy = true;
  edgeOk.disabled = true;
  try {
    await ensureNodes(ids);
    if (type === "hyper" || ids.length >= 3) {
      applyServerData(
        await request("POST", "/api/graph/hyperedges", { id: hyperId, label, members: ids, weight })
      );
      toast(`Hyperedge: ${ids.length} members`);
    } else if (ids.length === 2) {
      await postEdges(specsForPair(ids[0], ids[1], type, weight, label));
    } else if (ids.length === 1) {
      await postEdges(specsForPair(ids[0], ids[0], "loop", weight, label));
    }
    closeEdgeDialog();
  } catch (e) {
    console.error("submitEdgeDialog failed:", e);
    edgeDialogBusy = false;
    renderEdgeDialog();
  }
}

export function bindEdgeDialog() {
  if (!edgeModal) return;
  edgeNodeAdd.addEventListener("click", addEdgeDialogNode);
  edgeNodeInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addEdgeDialogNode();
    }
  });
  edgeNodeList.addEventListener("click", (e) => {
    const edit = e.target.closest("[data-edge-edit]");
    const editOk = e.target.closest("[data-edge-edit-ok]");
    const editCancel = e.target.closest("[data-edge-edit-cancel]");
    const up = e.target.closest("[data-edge-up]");
    const down = e.target.closest("[data-edge-down]");
    const del = e.target.closest("[data-edge-remove]");
    if (edit) {
      edgeDialogEditIndex = Number(edit.dataset.edgeEdit);
      renderEdgeDialog();
      const input = edgeNodeList.querySelector("[data-edge-edit-input]");
      if (input) {
        input.focus();
        input.select();
      }
    } else if (editOk) {
      commitEdgeDialogEdit();
    } else if (editCancel) {
      edgeDialogEditIndex = null;
      renderEdgeDialog();
    } else if (up) {
      const i = Number(up.dataset.edgeUp);
      [edgeDialogIds[i - 1], edgeDialogIds[i]] = [edgeDialogIds[i], edgeDialogIds[i - 1]];
    } else if (down) {
      const i = Number(down.dataset.edgeDown);
      [edgeDialogIds[i + 1], edgeDialogIds[i]] = [edgeDialogIds[i], edgeDialogIds[i + 1]];
    } else if (del) {
      edgeDialogIds.splice(Number(del.dataset.edgeRemove), 1);
    } else {
      return;
    }
    renderEdgeDialog();
  });
  edgeNodeList.addEventListener("keydown", (e) => {
    if (!e.target.matches("[data-edge-edit-input]")) return;
    if (e.key === "Enter") {
      e.preventDefault();
      e.stopPropagation();
      commitEdgeDialogEdit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      edgeDialogEditIndex = null;
      renderEdgeDialog();
    }
  });
  edgeTypeEl.addEventListener("change", renderEdgeDialog);
  edgeLabelEl.addEventListener("input", renderEdgeDialog);
  edgeWeightEl.addEventListener("input", renderEdgeDialog);
  edgeHyperIdEl.addEventListener("input", renderEdgeDialog);
  edgeCancel.addEventListener("click", closeEdgeDialog);
  edgeOk.addEventListener("click", submitEdgeDialog);
  edgeModal.addEventListener("pointerdown", (e) => {
    if (e.target === edgeModal) closeEdgeDialog();
  });
  window.addEventListener("keydown", (e) => {
    if (edgeModal.classList.contains("hidden")) return;
    // The ask() dialog for editing a node ID may be open above the edge dialog.
    if (!modal.classList.contains("hidden")) return;
    if (e.target && e.target.closest && e.target.closest("#modal")) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeEdgeDialog();
    }
  });
}

export function deleteSelection() {
  if (state.selNodes.size) {
    const ids = [...state.selNodes];
    state.selNodes = new Set();
    state.selected = null;
    state.selLinks = new Map();
    deleteNodes(ids);
  } else if (state.selLinks.size) {
    const links = [...state.selLinks.values()];
    state.selLinks = new Map();
    state.selected = null;
    deleteLinks(links);
  } else if (state.selected) {
    deleteLink(state.selected);
    state.selected = null;
  }
}

// -- Inspector ----------------------------------------------------------

function fmtAttr(value) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

// Managed keys live in dedicated Inspector fields. They are absent from the
// "additional" attributes — otherwise you get duplicates and errors like
// "cannot save color" or "cannot delete color".
const NODE_MANAGED_KEYS = new Set(["label", "color", "hyperedge", "group", "size", "x", "y", "z"]);
const EDGE_MANAGED_KEYS = new Set(["label", "weight", "width"]);

function managedKeys(kind) {
  return kind === "node" ? NODE_MANAGED_KEYS : EDGE_MANAGED_KEYS;
}

function managedAttrHint(kind, key) {
  const hints =
    kind === "node"
      ? {
          label: "Label is set via the \"Label\" field",
          color: "Color is set via the \"Color\" field",
          hyperedge: "Hyperedge is set by the checkbox",
          group: "Group is set via the \"Group\" field",
          size: "Size is set via the \"Size\" field",
          x: "Position is set by the layout or code",
          y: "Position is set by the layout or code",
          z: "Position is set by the layout or code",
        }
      : {
          label: "Label is set via the \"Label\" field",
          weight: "Weight is set via the \"Weight\" field",
          width: "Width is set via the \"Width\" field",
        };
  return hints[key] || `Attribute "${key}" is set by a dedicated field`;
}

function customAttrs(attrs, kind) {
  const managed = managedKeys(kind);
  return Object.entries(attrs || {})
    .filter(([k]) => !managed.has(k))
    .sort(([a], [b]) => a.localeCompare(b));
}

function attrType(value) {
  if (typeof value === "number") return "number";
  if (typeof value === "boolean") return "boolean";
  if (value && typeof value === "object") return "json";
  return "string";
}

function formatAttrInput(value) {
  if (value && typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return value === null || value === undefined ? "" : String(value);
}

/** Parse a value by the selected type. The string type leaves "123" alone:
 * the existing type is kept until the user deletes and re-adds the
 * attribute with a different type. */
function parseAttrValue(text, type) {
  if (type === "number") {
    const n = Number(text);
    if (!text.trim() || !Number.isFinite(n)) throw new Error("A number is expected");
    return n;
  }
  if (type === "boolean") {
    const s = text.trim().toLowerCase();
    if (["true", "1", "yes", "\u0434\u0430"].includes(s)) return true;
    if (["false", "0", "no", "\u043D\u0435\u0442"].includes(s)) return false;
    throw new Error("Expected true/false");
  }
  if (type === "json") {
    try {
      return JSON.parse(text);
    } catch {
      throw new Error("Invalid JSON");
    }
  }
  if (type === "auto") {
    const s = text.trim();
    if (s === "true") return true;
    if (s === "false") return false;
    if (/^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)) return Number(s);
    if ((s.startsWith("{") && s.endsWith("}")) || (s.startsWith("[") && s.endsWith("]"))) {
      try {
        return JSON.parse(s);
      } catch {}
    }
  }
  return text;
}

function attrsTable(attrs, kind) {
  const rows = customAttrs(attrs, kind);
  if (!rows.length) return '<p class="inspector-empty">No additional attributes</p>';
  return `<table class="attrs-table" data-attr-kind="${kind}"><tbody>${rows
    .map(
      ([k, v]) =>
        `<tr>
          <td><button type="button" class="attr-cell-btn" data-attr-edit-key="${esc(k)}" title="Edit key">${esc(k)}</button></td>
          <td><button type="button" class="attr-cell-btn" data-attr-edit-value="${esc(k)}" data-attr-value-type="${attrType(v)}" title="Edit value">${esc(fmtAttr(v))}</button></td>
          <td class="attr-del-cell"><button type="button" data-attr-del="${esc(k)}" data-attr-kind="${kind}" title="Delete attribute">×</button></td>
        </tr>`
    )
    .join("")}</tbody></table>`;
}

function attrForm(kind, owner, bulk = false) {
  return `<div class="attr-add" data-attr-kind="${kind}" data-attr-owner="${esc(owner || "")}"${bulk ? ' data-attr-bulk="1"' : ""}>
    <input type="text" data-attr-key placeholder="key" spellcheck="false">
    <select data-attr-type aria-label="Value type">
      <option value="auto">auto</option>
      <option value="string">string</option>
      <option value="number">number</option>
      <option value="boolean">bool</option>
      <option value="json">JSON</option>
    </select>
    <input type="text" data-attr-value placeholder="value" spellcheck="false">
    <button type="button" data-attr-add>Add</button>
  </div>`;
}

/** Uniformity helper for bulk editing: strict for primitives, JSON for objects. */
function uniformOf(values) {
  if (!values.length) return { uniform: true, value: undefined };
  const first = values[0];
  const norm = (v) => (v && typeof v === "object" ? JSON.stringify(v) : String(v === undefined || v === null ? "" : v));
  const key = norm(first);
  const uniform = values.every((v) => {
    if (v && typeof v === "object" && first && typeof first === "object") {
      try {
        return JSON.stringify(v) === JSON.stringify(first);
      } catch {
        return false;
      }
    }
    return norm(v) === key;
  });
  return { uniform, value: first };
}

/** Union of custom attributes across several nodes/edges for bulk editing. */
function bulkAttrUnion(list, kind) {
  const managed = managedKeys(kind);
  const map = new Map();
  for (const attrs of list) {
    for (const [k, v] of Object.entries(attrs || {})) {
      if (managed.has(k)) continue;
      let entry = map.get(k);
      if (!entry) {
        entry = { key: k, count: 0, values: [] };
        map.set(k, entry);
      }
      entry.count += 1;
      entry.values.push(v);
    }
  }
  return [...map.values()]
    .map((entry) => {
      const { uniform, value } = uniformOf(entry.values);
      return { key: entry.key, count: entry.count, uniform, value };
    })
    .sort((a, b) => a.key.localeCompare(b.key));
}

function multiAttrsTable(list, kind, total) {
  const rows = bulkAttrUnion(list, kind);
  if (!rows.length) return '<p class="inspector-empty">No additional attributes</p>';
  return `<table class="attrs-table" data-attr-kind="${kind}" data-attr-bulk="1"><tbody>${rows
    .map(({ key, count, uniform, value }) => {
      const shown = count < total ? `${uniform ? fmtAttr(value) : "‹mixed›"} · ${count}/${total}` : uniform ? fmtAttr(value) : "‹mixed›";
      const title = count < total ? `Present in ${count} of ${total} — editing sets it for all` : uniform ? "Same in all — editing sets it for all" : "Different values — editing sets one value for all";
      return `<tr>
          <td><button type="button" class="attr-cell-btn" data-attr-edit-key="${esc(key)}" title="Rename in all">${esc(key)}</button> <span class="muted" title="${esc(title)}">${count < total ? `${count}/${total}` : ""}</span></td>
          <td><button type="button" class="attr-cell-btn" data-attr-edit-value="${esc(key)}" data-attr-value-type="${uniform ? attrType(value) : "auto"}" title="${esc(title)}">${esc(shown)}</button></td>
          <td class="attr-del-cell"><button type="button" data-attr-del="${esc(key)}" data-attr-kind="${kind}" title="Delete from all">×</button></td>
        </tr>`;
    })
    .join("")}</tbody></table>`;
}

function multiNodeInspectorHtml(nodes) {
  const groups = [...new Set(nodes.map((n) => (n.attrs && n.attrs.group !== undefined && n.attrs.group !== null ? String(n.attrs.group) : "")).filter(Boolean))];
  const groupVals = nodes.map((n) => (n.attrs && n.attrs.group !== undefined && n.attrs.group !== null ? String(n.attrs.group) : ""));
  const groupCommon = uniformOf(groupVals);
  const colorVals = nodes.map((n) => (n.attrs ? n.attrs.color ?? null : null));
  const colorCommon = uniformOf(colorVals);
  const firstAttrs = nodes[0].attrs || {};
  const firstEffective = (validColor(firstAttrs.color) ? toHex(firstAttrs.color) : toHex(nodeColor(firstAttrs.group))) || defaultNodeColor();
  const colorInput = colorCommon.uniform && colorCommon.value && validColor(colorCommon.value) ? toHex(colorCommon.value) || firstEffective : firstEffective;
  const colorTitle = colorCommon.uniform ? "Color of all selected nodes" : "Mixed colors — picking a color applies it to all selected nodes";
  const sizeVals = nodes.map((n) => {
    const s = n.attrs ? n.attrs.size : undefined;
    return s === undefined || s === null ? 1 : Number(s) || 1;
  });
  const sizeCommon = uniformOf(sizeVals);
  const hyperCount = nodes.filter((n) => n.hyper).length;
  const hyperVal = hyperCount === nodes.length ? "true" : hyperCount === 0 ? "false" : "";
  return `
    <div class="inspector-title"><span>Selected nodes</span><span class="muted">${nodes.length}</span></div>
    <section class="inspector-card">
      <div class="inspector-subtitle">Bulk edit — applies to all</div>
      <div class="inspector-field">
        <label for="multi-node-group">Group</label>
        <input id="multi-node-group" type="text" value="${groupCommon.uniform ? esc(groupCommon.value) : ""}" placeholder="${groupCommon.uniform ? "no group" : "mixed"}" data-multi-node-group spellcheck="false">
        <button type="button" data-multi-node-group-clear title="Remove the group from all selected nodes">Clear</button>
      </div>
      <div class="inspector-field">
        <label for="multi-node-color">Color</label>
        <input id="multi-node-color" type="color" value="${colorInput}" data-multi-node-color title="${esc(colorTitle)}">
        <button type="button" data-multi-node-color-clear title="Revert all to group or default colors">Reset</button>
      </div>
      <div class="inspector-field">
        <label for="multi-node-size">Size</label>
        <input id="multi-node-size" type="number" min="0.3" max="4" step="0.1" value="${sizeCommon.uniform ? esc(String(sizeCommon.value)) : ""}" placeholder="${sizeCommon.uniform ? "1" : "mixed"}" data-multi-node-size>
        <button type="button" data-multi-node-size-clear title="Revert all to the default size">Reset</button>
      </div>
      <div class="inspector-field">
        <label for="multi-node-hyper">Hyperedge</label>
        <select data-multi-node-hyper title="Set the hyperedge flag for all selected nodes">
          <option value=""${hyperVal === "" ? " selected" : ""}>— mixed —</option>
          <option value="true"${hyperVal === "true" ? " selected" : ""}>Hyperedge</option>
          <option value="false"${hyperVal === "false" ? " selected" : ""}>Regular node</option>
        </select>
      </div>
      <div class="inspector-meta">
        Groups: <b>${groups.length ? groups.map(esc).join(", ") : "—"}</b><br>
        Total degree: <b>${nodes.reduce((s, n) => s + (n.degree || 0), 0)}</b>
      </div>
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Additional attributes</div>
      ${multiAttrsTable(nodes.map((n) => n.attrs), "node", nodes.length)}
      ${attrForm("node", "__bulk__", true)}
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Selection</div>
      <div class="selection-list">
        ${nodes
          .map(
            (n) =>
              `<div class="selection-item"><span>${esc(displayLabel(n))}</span><span class="muted">${esc(n.id)} · degree ${n.degree}</span></div>`
          )
          .join("")}
      </div>
    </section>
  `;
}

function multiLinkInspectorHtml(links) {
  const byId = new Map(state.data.nodes.map((n) => [n.id, n]));
  const label = (id) => (byId.get(id) ? displayLabel(byId.get(id)) : id);
  const labelVals = links.map((l) => (l.attrs && l.attrs.label !== undefined && l.attrs.label !== null ? l.attrs.label : ""));
  const labelCommon = uniformOf(labelVals);
  const weightVals = links.map((l) => (l.attrs && l.attrs.weight !== undefined && l.attrs.weight !== null ? l.attrs.weight : ""));
  const weightCommon = uniformOf(weightVals);
  const widthVals = links.map((l) => {
    const w = l.attrs ? l.attrs.width : undefined;
    return w === undefined || w === null ? 1 : w;
  });
  const widthCommon = uniformOf(widthVals);
  return `
    <div class="inspector-title"><span>Selected links</span><span class="muted">${links.length}</span></div>
    <section class="inspector-card">
      <div class="inspector-subtitle">Bulk edit — applies to all</div>
      <div class="inspector-field">
        <label for="multi-edge-label">Label</label>
        <input id="multi-edge-label" type="text" value="${labelCommon.uniform ? esc(String(labelCommon.value)) : ""}" placeholder="${labelCommon.uniform ? "no label" : "mixed"}" data-multi-edge-label spellcheck="false">
        <button type="button" data-multi-edge-label-clear title="Remove labels from all selected links">Clear</button>
      </div>
      <div class="inspector-field">
        <label for="multi-edge-weight">Weight</label>
        <input id="multi-edge-weight" type="text" inputmode="decimal" value="${weightCommon.uniform ? esc(String(weightCommon.value)) : ""}" placeholder="${weightCommon.uniform ? "1" : "mixed"}" data-multi-edge-weight spellcheck="false">
        <button type="button" data-multi-edge-weight-clear title="Remove weights from all selected links">Clear</button>
      </div>
      <div class="inspector-field">
        <label for="multi-edge-width">Width</label>
        <input id="multi-edge-width" type="number" min="0.2" max="6" step="0.1" value="${widthCommon.uniform ? esc(String(widthCommon.value)) : ""}" placeholder="${widthCommon.uniform ? "1" : "mixed"}" data-multi-edge-width>
        <button type="button" data-multi-edge-width-clear title="Revert all to width by weight">Reset</button>
      </div>
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Additional attributes</div>
      ${multiAttrsTable(links.map((l) => l.attrs), "edge", links.length)}
      ${attrForm("edge", "__bulk__", true)}
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Selection</div>
      <div class="selection-list">
        ${links
          .map(
            (l) =>
              `<div class="selection-item"><span>${esc(label(l.source))} — ${esc(label(l.target))}${state.multigraph ? ` · key ${esc(edgeKeyOf(l))}` : ""}</span><span class="muted">weight ${esc(fmtAttr(l.attrs && l.attrs.weight))}</span></div>`
          )
          .join("")}
      </div>
    </section>
  `;
}

function nodeInspectorHtml(n) {
  const attrs = n.attrs || {};
  const color = validColor(attrs.color) ? toHex(attrs.color) : toHex(nodeColor(attrs.group)) || defaultNodeColor();
  const group = attrs.group === undefined || attrs.group === null ? "" : String(attrs.group);
  const size = attrs.size === undefined || attrs.size === null ? 1 : Number(attrs.size) || 1;
  return `
    <div class="inspector-title"><span>${n.hyper ? "Hyperedge" : "Node"}</span><span class="muted">${esc(n.id)}</span></div>
    <section class="inspector-card">
      <div class="inspector-subtitle">Properties</div>
      <div class="inspector-field">
        <label for="insp-id">ID</label>
        <input id="insp-id" type="text" value="${esc(n.id)}" data-insp-id="${esc(n.id)}" spellcheck="false">
        <button type="button" data-insp-id-save="${esc(n.id)}" title="Save new ID (must be unique)">Save</button>
      </div>
      <div class="inspector-field">
        <label for="insp-label">Label</label>
        <input id="insp-label" type="text" value="${esc(n.label || "")}" placeholder="${esc(n.id)}" data-insp-label="${esc(n.id)}">
        <button type="button" data-insp-label-reset="${esc(n.id)}" title="Reset label — the ID will be shown">Reset</button>
      </div>
      <div class="inspector-field">
        <label>Hyperedge</label>
        <label class="check"><input type="checkbox" data-insp-hyper="${esc(n.id)}" ${n.hyper ? "checked" : ""}></label>
      </div>
      <div class="inspector-field">
        <label for="insp-group">Group</label>
        <input id="insp-group" type="text" value="${esc(group)}" data-insp-group="${esc(n.id)}" placeholder="no group">
      </div>
      <div class="inspector-field">
        <label for="insp-color">Color</label>
        <input id="insp-color" type="color" value="${color}" data-insp-color="${esc(n.id)}">
        <button type="button" data-insp-color-reset="${esc(n.id)}" title="Revert to the group color or the default color">Reset</button>
      </div>
      <div class="inspector-field">
        <label for="insp-size">Size</label>
        <input id="insp-size" type="number" min="0.3" max="4" step="0.1" value="${size}" data-insp-size="${esc(n.id)}">
        <button type="button" data-insp-size-reset="${esc(n.id)}" title="Revert to the default size">Reset</button>
      </div>
      <div class="inspector-meta">
        Degree: <b>${n.degree}</b>
      </div>
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Additional attributes</div>
      ${attrsTable(attrs, "node")}
      ${attrForm("node", n.id)}
    </section>
  `;
}

function linkInspectorHtml(l) {
  const byId = new Map(state.data.nodes.map((n) => [n.id, n]));
  const src = byId.get(l.source);
  const tgt = byId.get(l.target);
  const label = l.attrs && l.attrs.label !== undefined ? l.attrs.label : "";
  const weight = l.attrs && l.attrs.weight !== undefined ? l.attrs.weight : "";
  const width = l.attrs && l.attrs.width !== undefined ? l.attrs.width : 1;
  const ends = [src ? displayLabel(src) : l.source, tgt ? displayLabel(tgt) : l.target];
  return `
    <div class="inspector-title"><span>Link</span><span class="muted">${esc(l.source)} — ${esc(l.target)}</span></div>
    <section class="inspector-card">
      <div class="inspector-subtitle">Properties</div>
      <div class="inspector-meta">
        Nodes: <b>${ends.map(esc).join(" — ")}</b>${state.multigraph ? `<br>Key: <b>${esc(edgeKeyOf(l))}</b>` : ""}
      </div>
      <div class="inspector-field">
        <label for="insp-edge-label">Label</label>
        <input id="insp-edge-label" type="text" value="${esc(label)}" data-insp-edge-label="1" placeholder="no label">
      </div>
      <div class="inspector-field">
        <label for="insp-weight">Weight</label>
        <input id="insp-weight" type="text" inputmode="decimal" value="${esc(weight)}" data-insp-weight="1" placeholder="1">
      </div>
      <div class="inspector-field">
        <label for="insp-width">Width</label>
        <input id="insp-width" type="number" min="0.2" max="6" step="0.1" value="${esc(width)}" data-insp-width="1" title="In 3D line thickness is limited by WebGL — width is visible in 2D">
        <button type="button" data-insp-width-reset title="Revert to width by weight">Reset</button>
      </div>
    </section>
    <section class="inspector-card">
      <div class="inspector-subtitle">Additional attributes</div>
      ${attrsTable(l.attrs, "edge")}
      ${attrForm("edge", `${l.source}\u0000${l.target}\u0000${edgeKeyOf(l)}`)}
    </section>
  `;
}

let lastInspectorKey = "";

function inspectorKey() {
  const nodes = [...state.selNodes].sort().join("\u0000");
  const links = [...state.selLinks.keys()].sort().join("\u0000");
  const groupColors = Object.entries(state.settings.groupColors || {})
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([name, color]) => `${name}=${color}`)
    .join("\u0000");
  const groupPalette = (state.settings.groupPalette || []).join(",");
  return `${nodes}|${links}|${state.appliedRevision || ""}|${state.settings.theme}|${state.settings.nodeColor}|${groupPalette}|${groupColors}`;
}

export function renderInspector(force = false) {
  if (!panelInspector) return;
  const active = document.activeElement;
  if (!force && active && panelInspector.contains(active) && active.matches && active.matches("input, select, textarea")) return;
  const key = inspectorKey();
  if (!force && key === lastInspectorKey) return;
  lastInspectorKey = key;
  const nodes = [...state.selNodes]
    .map((id) => state.data.nodes.find((n) => n.id === id))
    .filter(Boolean);
  let html;
  if (nodes.length === 1) html = nodeInspectorHtml(nodes[0]);
  else if (nodes.length > 1) html = multiNodeInspectorHtml(nodes);
  else if (state.selLinks.size === 1) {
    const selected = state.selLinks.values().next().value;
    const link = findSelectedLink(selected);
    html = link ? linkInspectorHtml(link) : '<p class="inspector-empty">Link not found.</p>';
  } else if (state.selLinks.size > 1) {
    const links = [...state.selLinks.values()]
      .map((sel) => findSelectedLink(sel))
      .filter(Boolean);
    html = links.length ? multiLinkInspectorHtml(links) : '<p class="inspector-empty">Links not found.</p>';
  } else {
    html = `
      <div class="inspector-empty">
        Nothing selected.<br><br>
        Select a node, several nodes (Ctrl+click) or a link to see its parameters.
        Right-click opens the actions menu.
      </div>`;
  }
  panelInspector.innerHTML = html;
}

// -- "Graph" tab ------------------------------------------------------

function fmtGraphNum(value) {
  if (!Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  return Number.isInteger(n) ? String(n) : String(Math.round(n * 100) / 100);
}

function median(sorted) {
  if (!sorted.length) return 0;
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function degreeHistogram(values, bins = 8) {
  if (!values.length) return [];
  const lo = values[0];
  const hi = values[values.length - 1];
  if (lo === hi) return [{ lo, hi, count: values.length }];
  const step = (hi - lo) / bins;
  const counts = new Array(bins).fill(0);
  for (const value of values) {
    let i = Math.floor((value - lo) / step);
    if (i >= bins) i = bins - 1;
    if (i < 0) i = 0;
    counts[i]++;
  }
  return counts.map((count, i) => ({
    lo: lo + step * i,
    hi: i === bins - 1 ? hi : lo + step * (i + 1),
    count,
  }));
}

function attrTypeName(value) {
  if (value === null || value === undefined) return "null";
  if (Array.isArray(value)) return "list";
  if (typeof value === "number") return Number.isInteger(value) ? "int" : "number";
  if (typeof value === "object") return "dict";
  if (typeof value === "string") return "str";
  if (typeof value === "boolean") return "bool";
  return typeof value;
}

function attrSchema(items) {
  const map = new Map();
  for (const attrs of items) {
    if (!attrs) continue;
    for (const [key, value] of Object.entries(attrs)) {
      let entry = map.get(key);
      if (!entry) {
        entry = { key, count: 0, types: new Set() };
        map.set(key, entry);
      }
      entry.count++;
      entry.types.add(attrTypeName(value));
    }
  }
  return [...map.values()]
    .map((entry) => ({ key: entry.key, count: entry.count, types: [...entry.types].sort() }))
    .sort((a, b) => a.key.localeCompare(b.key, "ru"));
}

function currentGraphStats() {
  const stats = state.graphStats;
  if (!stats) return null;
  // Before the first payload load there is no revision yet — show the stats,
  // otherwise ensureGraphStats would loop on repeated requests.
  if (!state.appliedRevision) return stats;
  return stats.revision === state.appliedRevision ? stats : null;
}

let graphStatsPromise = null;

function ensureGraphStats() {
  if (currentGraphStats()) return Promise.resolve();
  if (graphStatsPromise) return graphStatsPromise;
  graphStatsPromise = request("GET", "/api/graph/stats")
    .then((stats) => {
      state.graphStats = stats;
    })
    .catch((e) => console.error("graph stats failed:", e))
    .finally(() => {
      graphStatsPromise = null;
      if (state.sidebarTab === "graph") renderGraphPanel(true);
    });
  return graphStatsPromise;
}

function graphMetrics() {
  const nodes = state.data.nodes || [];
  const links = state.data.links || [];
  const loops = links.filter((l) => String(nid(l.source)) === String(nid(l.target)));
  const degrees = nodes.map((n) => Number(n.degree) || 0).sort((a, b) => a - b);
  const groupsMap = new Map();
  const compareGroups = groupComparator();
  for (const n of nodes) {
    if (n.hyper) continue;
    const raw = n.attrs && n.attrs.group;
    if (raw === undefined || raw === null || String(raw).trim() === "") continue;
    const name = String(raw);
    if (!groupsMap.has(name)) {
      const custom = validColor(state.settings.groupColors && state.settings.groupColors[name]);
      groupsMap.set(name, {
        name,
        count: 0,
        color: toHex(nodeColor(name)) || defaultNodeColor(),
        custom,
      });
    }
    groupsMap.get(name).count++;
  }
  const weights = [];
  const badWeights = [];
  for (const l of links) {
    const raw = l.attrs && l.attrs.weight;
    if (raw === undefined || raw === null || raw === "") continue;
    const value = Number(raw);
    if (Number.isFinite(value) && value >= 0) weights.push(value);
    else badWeights.push(l);
  }
  const labelCounts = new Map();
  for (const n of nodes) {
    const key = String(n.label || n.id);
    labelCounts.set(key, (labelCounts.get(key) || 0) + 1);
  }
  const noLabel = nodes.filter((n) => !n.label || String(n.label).trim() === "");
  const emptyHubs = nodes.filter((n) => n.hyper && (Number(n.degree) || 0) === 0);
  const dupNodes = nodes.filter((n) => (labelCounts.get(String(n.label || n.id)) || 0) > 1);
  const warnings = [];
  if (noLabel.length) warnings.push({ kind: "labels", label: "empty labels", count: noLabel.length });
  if (emptyHubs.length) warnings.push({ kind: "hyper", label: "hyper hub without members", count: emptyHubs.length });
  if (dupNodes.length) warnings.push({ kind: "dup", label: "duplicate labels", count: dupNodes.length });
  if (badWeights.length) warnings.push({ kind: "weights", label: "invalid weight", count: badWeights.length });

  const sortedDegrees = degrees;
  const hist = degreeHistogram(sortedDegrees);
  const weightHist = degreeHistogram(weights.slice().sort((a, b) => a - b));
  const nodeAttrs = attrSchema(nodes.map((n) => n.attrs));
  // label is stored outside attrs, but it is still a node attribute for the schema.
  const labeled = nodes.filter((n) => n.label && String(n.label).trim() !== "").length;
  if (labeled) nodeAttrs.unshift({ key: "label", count: labeled, types: ["str"] });
  const edgeAttrs = attrSchema(links.map((l) => l.attrs));
  const topNodes = nodes
    .slice()
    .sort((a, b) => (Number(b.degree) || 0) - (Number(a.degree) || 0))
    .slice(0, 5);
  const topLinks = links
    .map((l) => {
      const raw = l.attrs && l.attrs.weight;
      const value = raw === undefined || raw === null || raw === "" ? null : Number(raw);
      return { link: l, weight: Number.isFinite(value) && value >= 0 ? value : null };
    })
    .filter((entry) => entry.weight !== null)
    .sort((a, b) => b.weight - a.weight)
    .slice(0, 5)
    .map((entry) => entry.link);

  return {
    nodes,
    links,
    loops,
    isolated: nodes.filter((n) => (Number(n.degree) || 0) === 0).length,
    hyper: nodes.filter((n) => n.hyper).length,
    degrees,
    degreeMin: degrees.length ? degrees[0] : 0,
    degreeMax: degrees.length ? degrees[degrees.length - 1] : 0,
    degreeMedian: median(degrees),
    histogram: hist,
    weightHistogram: weightHist,
    weights,
    badWeights,
    noWeight: links.length - weights.length - badWeights.length,
    groups: [...groupsMap.values()].sort((a, b) => compareGroups(a.name, b.name)),
    warnings,
    noLabel,
    emptyHubs,
    dupNodes,
    topNodes,
    topLinks,
    nodeAttrs,
    edgeAttrs,
  };
}

function graphStat(value, label) {
  return `<div class="graph-stat"><b>${esc(value)}</b><span>${esc(label)}</span></div>`;
}

function graphPanelHtml(m) {
  const stats = currentGraphStats();
  const components = stats ? stats.components : null;
  const edgeNoLoops = m.links.length - m.loops.length;
  const n = m.nodes.length;
  const density = n < 2 ? 0 : (state.directed ? edgeNoLoops : 2 * edgeNoLoops) / (n * (n - 1));
  const avgDegree = n ? (2 * edgeNoLoops) / n : 0;
  const type = stats
    ? (stats.multigraph
        ? stats.directed
          ? "directed multigraph"
          : "multigraph"
        : stats.directed
          ? "directed"
          : "undirected") +
      (stats.hyper ? ` · ${stats.nested ? "nested hypergraph" : "hypergraph"}` : "")
    : (state.directed ? "directed" : "undirected") + (m.hyper ? " · hypergraph" : "");

  const isDir = stats ? !!stats.directed : !!state.directed;
  const isMulti = stats ? !!stats.multigraph : !!state.multigraph;
  const warnTotal = m.warnings.reduce((sum, w) => sum + w.count, 0);
  const warnChips = m.warnings
    .map(
      (w) =>
        `<button type="button" class="warn-chip" data-graph-warn="${esc(w.kind)}" title="Select problem elements">${esc(w.label)} · ${w.count}</button>`
    )
    .join("");
  const warnLine = m.warnings.length
    ? `Issues: <b>${warnTotal}</b> ${warnChips}`
    : 'Issues: <b>0</b> <span class="graph-ok">none found</span>';

  const histMax = Math.max(1, ...m.histogram.map((b) => b.count));
  const histBars = m.histogram
    .map(
      (b) =>
        `<span class="graph-bar" style="height:${Math.max(3, Math.round((b.count / histMax) * 100))}%" title="${esc(fmtGraphNum(b.lo))}–${esc(fmtGraphNum(b.hi))}: ${b.count}"></span>`
    )
    .join("");

  const wsum = m.weights.reduce((a, b) => a + b, 0);
  const wavg = m.weights.length ? wsum / m.weights.length : 0;
  const wmin = m.weights.reduce((a, b) => Math.min(a, b), Infinity);
  const wmax = m.weights.reduce((a, b) => Math.max(a, b), -Infinity);
  const weightLine = m.weights.length
    ? `Weights: Σ <b>${fmtGraphNum(wsum)}</b> · avg <b>${fmtGraphNum(wavg)}</b> · min <b>${fmtGraphNum(wmin)}</b> · max <b>${fmtGraphNum(wmax)}</b> · no weight: <b>${m.noWeight}</b>`
    : `Weights: <span class="muted">none</span> · no weight: <b>${m.noWeight}</b>`;
  const weightHistMax = Math.max(1, ...m.weightHistogram.map((b) => b.count));
  const weightHistBars = m.weightHistogram
    .map(
      (b) =>
        `<span class="graph-bar" style="height:${Math.max(3, Math.round((b.count / weightHistMax) * 100))}%" title="weight ${esc(fmtGraphNum(b.lo))}–${esc(fmtGraphNum(b.hi))}: ${b.count}"></span>`
    )
    .join("");

  const compTitle = state.directed ? "Components (weak)" : "Components";
  const compLine = components
    ? `${compTitle}: <b>${components.count}</b> · largest: <b>${components.largest}</b> (${n ? Math.round((components.largest / n) * 100) : 0}%)` +
      (components.sizes.length > 1
        ? ` · sizes: ${components.sizes.slice(0, 6).map(fmtGraphNum).join(", ")}${components.sizes.length > 6 ? "…" : ""}`
        : "")
    : `${compTitle}: <span class="muted">computing…</span>`;

  const byId = new Map(m.nodes.map((node) => [node.id, node]));
  const nodeLabel = (id) => {
    const node = byId.get(String(id));
    return node ? displayLabel(node) : String(id);
  };
  const topNodeRows = m.topNodes.length
    ? m.topNodes
        .map(
          (node) =>
            `<button type="button" class="graph-row" data-graph-node="${esc(node.id)}"><span>${esc(displayLabel(node))}</span><span class="muted">${esc(node.id)} · ${Number(node.degree) || 0}</span></button>`
        )
        .join("")
    : '<p class="inspector-empty">No nodes</p>';
  const topLinkRows = m.topLinks.length
    ? m.topLinks
        .map((l) => {
          const source = String(nid(l.source));
          const target = String(nid(l.target));
          const weight = l.attrs && l.attrs.weight !== undefined ? l.attrs.weight : "—";
          const key = edgeKeyOf(l);
          const keyText = state.multigraph ? ` · key ${esc(key)}` : "";
          return `<button type="button" class="graph-row" data-graph-link data-source="${esc(source)}" data-target="${esc(target)}" data-key="${esc(key)}"><span>${esc(nodeLabel(source))} — ${esc(nodeLabel(target))}</span><span class="muted">${esc(weight)}${keyText}</span></button>`;
        })
        .join("")
    : '<p class="inspector-empty">No weights</p>';
  const groupRows = m.groups.length
    ? m.groups
        .map(
          (g, i) =>
            `<div class="graph-row graph-group" data-graph-group="${esc(g.name)}" title="Hover to highlight the group"><input type="color" class="graph-color" data-group-color="${esc(g.name)}" value="${esc(g.color)}" title="Group color: ${esc(g.name)}" aria-label="Group color: ${esc(g.name)}"><span class="graph-group-name">${esc(g.name)}</span><span class="muted">${g.count}</span><span class="graph-order"><button type="button" class="graph-order-btn" data-group-move="-1" data-group-move-name="${esc(g.name)}" title="Move group up" aria-label="Move group ${esc(g.name)} up"${i === 0 ? " disabled" : ""}>↑</button><button type="button" class="graph-order-btn" data-group-move="1" data-group-move-name="${esc(g.name)}" title="Move group down" aria-label="Move group ${esc(g.name)} down"${i === m.groups.length - 1 ? " disabled" : ""}>↓</button></span>${g.custom ? `<button type="button" class="graph-color-reset" data-group-color-reset="${esc(g.name)}" title="Reset group color">↺</button>` : ""}</div>`
        )
        .join("")
    : '<p class="inspector-empty">No groups</p>';

  const attrTable = (rows, total) =>
    rows.length
      ? `<table class="graph-attr"><thead><tr><th>key</th><th>type</th><th>filled</th></tr></thead><tbody>${rows
          .map(
            (row) =>
              `<tr><td>${esc(row.key)}</td><td class="muted">${esc(row.types.join(" · "))}</td><td>${total ? Math.round((row.count / total) * 100) : 0}% <span class="muted">(${row.count}/${total})</span></td></tr>`
          )
          .join("")}</tbody></table>`
      : '<p class="inspector-empty">No attributes</p>';

  return `
    <div class="inspector-title"><span>Graph</span><span class="muted">${n} nodes · ${m.links.length} edges</span></div>

    <section class="graph-section">
      <div class="graph-section-title">Summary</div>
      <div class="graph-grid">
        ${graphStat(n, "nodes")}
        ${graphStat(m.links.length, "edges")}
        ${graphStat(m.hyper, "hyperedges")}
        ${graphStat(m.loops.length, "loops")}
        ${graphStat(m.isolated, "isolated")}
        ${graphStat(m.groups.length, "groups")}
      </div>
      <div class="graph-line">Density: <b>${density.toFixed(3)}</b> · average degree: <b>${avgDegree.toFixed(2)}</b></div>
      <div class="graph-line">Type: <b>${esc(type)}</b> <button type="button" class="convert-btn" data-convert="directed" data-value="${isDir ? "false" : "true"}" title="${isDir ? "Convert to an undirected graph (reciprocal edges merge)" : "Convert to a directed graph (one directed edge per edge)"}">${isDir ? "→ undirected" : "→ directed"}</button> <button type="button" class="convert-btn" data-convert="multigraph" data-value="${isMulti ? "false" : "true"}" title="${isMulti ? "Convert to a simple graph (parallel edges merge)" : "Convert to a multigraph (lossless)"}">${isMulti ? "→ simple" : "→ multi"}</button></div>
      <div class="graph-warn">${warnLine}</div>
    </section>

    <section class="graph-section">
      <div class="graph-section-title">Structure</div>
      <div class="graph-line">Degrees: min <b>${fmtGraphNum(m.degreeMin)}</b> · median <b>${fmtGraphNum(m.degreeMedian)}</b> · max <b>${fmtGraphNum(m.degreeMax)}</b></div>
      <div class="graph-hist" aria-label="Degree histogram">${histBars}</div>
      <div class="graph-line">${weightLine}</div>
      ${weightHistBars ? `<div class="graph-hist" aria-label="Weight histogram">${weightHistBars}</div>` : ""}
      <div class="graph-line">${compLine}</div>
      <div class="graph-subtitle">Top by degree</div>
      <div class="graph-list">${topNodeRows}</div>
      <div class="graph-subtitle">Top by weight</div>
      <div class="graph-list">${topLinkRows}</div>
    </section>

    <section class="graph-section">
      <div class="graph-section-title">Composition</div>
      <div class="graph-subtitle">Groups</div>
      <div class="graph-list">${groupRows}</div>
      <div class="graph-subtitle">Node attributes</div>
      ${attrTable(m.nodeAttrs, n)}
      <div class="graph-subtitle">Edge attributes</div>
      ${attrTable(m.edgeAttrs, m.links.length)}
    </section>
  `;
}

export function renderGraphPanel(force = false) {
  if (!panelGraph) return;
  if (!force && state.sidebarTab !== "graph") return;
  const scrollHost = panelGraph.parentElement;
  const scrollTop = scrollHost ? scrollHost.scrollTop : 0;
  panelGraph.innerHTML = graphPanelHtml(graphMetrics());
  if (scrollHost) scrollHost.scrollTop = scrollTop;
  ensureGraphStats();
}

export function setGroupHover(group) {
  const next = group || null;
  if (state.hoveredGroup === next) return;
  state.hoveredGroup = next;
  decorate(state.view3d);
  decorate(state.view2d);
  applySelectionVisuals();
  redraw2d();
}

function selectWarning(kind) {
  const m = graphMetrics();
  if (kind === "weights") {
    state.selNodes = new Set();
    state.selLinks = new Map(
      m.badWeights.map((l) => [
        visualLinkKey(l),
        { source: nid(l.source), target: nid(l.target), key: edgeKeyOf(l) },
      ])
    );
    state.selected = state.selLinks.size ? state.selLinks.values().next().value : null;
  } else {
    const nodes = kind === "labels" ? m.noLabel : kind === "hyper" ? m.emptyHubs : m.dupNodes;
    state.selNodes = new Set(nodes.map((node) => node.id));
    state.selLinks = new Map();
    state.selected = null;
  }
  applySelectionVisuals();
  updateStatus();
}

/** All groups of the current graph (including singletons): the order must be
 * shared by the legend and the "Graph" tab, even if the legend hides some. */
function allGroupNames() {
  const names = new Set();
  for (const n of state.data.nodes || []) {
    if (n.hyper) continue;
    const raw = n.attrs && n.attrs.group;
    if (raw === undefined || raw === null || String(raw).trim() === "") continue;
    names.add(String(raw));
  }
  return [...names];
}

/** Move a group by delta positions (−1 — up, +1 — down) and save the
 * order in settings. visibleNames limits neighbors to groups that are
 * actually visible in the panel: the legend hides singleton groups, while
 * "Graph → Composition" shows all. The order is shared by the legend, the
 * "Graph" tab and the "By group" layout. */
export function moveGroup(name, delta, visibleNames = null) {
  const ordered = sortGroupNames(allGroupNames());
  const visible = Array.isArray(visibleNames) && visibleNames.length
    ? new Set(visibleNames.map(String))
    : null;
  const indices = ordered
    .map((group, i) => (visible && !visible.has(group) ? -1 : i))
    .filter((i) => i >= 0);
  const vi = indices.findIndex((i) => ordered[i] === String(name));
  const ti = vi + Math.sign(Number(delta) || 0);
  if (vi < 0 || ti < 0 || ti >= indices.length || ti === vi) return;
  const i = indices[vi];
  const j = indices[ti];
  [ordered[i], ordered[j]] = [ordered[j], ordered[i]];
  applySettings({ groupOrder: ordered });
  updateStatus();
  renderGraphPanel(true);
}

/** Convert the graph to another type (directed/multigraph) with confirmation. */
export async function convertGraphType(kind, value) {
  const to = value === true || value === "true";
  const links = state.data.links || [];
  let detail = "";
  if (kind === "directed") {
    if (to) {
      detail = "Each undirected edge becomes one directed edge; hub membership is oriented hub → member.";
    } else {
      const seen = new Set();
      let merged = 0;
      for (const l of links) {
        const a = String(nid(l.source));
        const b = String(nid(l.target));
        const k = a < b ? `${a}\u0000${b}` : `${b}\u0000${a}`;
        if (seen.has(k)) merged++;
        else seen.add(k);
      }
      detail =
        "Reciprocal edges merge into one (first kept); direction is lost." +
        (merged ? ` About ${merged} edge(s) will merge.` : "");
    }
  } else if (kind === "multigraph") {
    if (to) {
      detail = "Lossless: parallel edges become available, nothing is dropped.";
    } else {
      const seen = new Set();
      let dropped = 0;
      for (const l of links) {
        const a = String(nid(l.source));
        const b = String(nid(l.target));
        const k = state.directed ? `${a}\u0000${b}` : a < b ? `${a}\u0000${b}` : `${b}\u0000${a}`;
        if (seen.has(k)) dropped++;
        else seen.add(k);
      }
      detail =
        "Parallel edges merge into one (first kept)." +
        (dropped ? ` ${dropped} edge(s) will be dropped.` : " No parallel edges to merge.");
    }
  } else {
    return;
  }
  const target = kind === "directed" ? (to ? "a directed graph" : "an undirected graph") : to ? "a multigraph" : "a simple graph";
  if (!window.confirm(`Convert the graph to ${target}?\n${detail}\nUndo history will be cleared.`)) return;
  try {
    applyServerData(await request("POST", "/api/graph/convert", { [kind]: to }));
  } catch (e) {
    console.error("convert failed:", e);
  }
}

export function bindGraphPanel() {
  if (!panelGraph || panelGraph.dataset.bound) return;
  panelGraph.dataset.bound = "1";
  panelGraph.addEventListener("click", (e) => {
    const convertBtn = e.target.closest("[data-convert]");
    if (convertBtn) {
      convertGraphType(convertBtn.dataset.convert, convertBtn.dataset.value);
      return;
    }
    const moveBtn = e.target.closest("[data-group-move]");
    if (moveBtn) {
      moveGroup(moveBtn.dataset.groupMoveName, Number(moveBtn.dataset.groupMove));
      return;
    }
    const resetBtn = e.target.closest("[data-group-color-reset]");
    if (resetBtn) {
      const name = resetBtn.dataset.groupColorReset;
      const groupColors = { ...(state.settings.groupColors || {}) };
      delete groupColors[name];
      setGroupHover(null);
      applySettings({ groupColors });
      updateStatus();
      renderGraphPanel(true);
      return;
    }
    const nodeBtn = e.target.closest("[data-graph-node]");
    if (nodeBtn) {
      selectNode(nodeBtn.dataset.graphNode);
      return;
    }
    const linkBtn = e.target.closest("[data-graph-link]");
    if (linkBtn) {
      selectLink({ source: linkBtn.dataset.source, target: linkBtn.dataset.target, key: linkBtn.dataset.key });
      return;
    }
    const warnBtn = e.target.closest("[data-graph-warn]");
    if (warnBtn) selectWarning(warnBtn.dataset.graphWarn);
  });
  // Group color: apply on input (live recolor), but don't rebuild the
  // panel while the native picker is open — otherwise it closes.
  panelGraph.addEventListener("input", (e) => {
    const input = e.target.closest("[data-group-color]");
    if (!input) return;
    const groupColors = { ...(state.settings.groupColors || {}), [input.dataset.groupColor]: input.value };
    applySettings({ groupColors });
  });
  panelGraph.addEventListener("change", (e) => {
    const input = e.target.closest("[data-group-color]");
    if (!input) return;
    const groupColors = { ...(state.settings.groupColors || {}), [input.dataset.groupColor]: input.value };
    applySettings({ groupColors });
    updateStatus();
    renderGraphPanel(true);
  });
  panelGraph.addEventListener("pointerover", (e) => {
    const row = e.target.closest("[data-graph-group]");
    if (row) setGroupHover(row.dataset.graphGroup);
  });
  panelGraph.addEventListener("pointerout", (e) => {
    const row = e.target.closest("[data-graph-group]");
    if (row && !row.contains(e.relatedTarget)) setGroupHover(null);
  });
  panelGraph.addEventListener("pointerleave", () => setGroupHover(null));
}

export async function updateNodeFields(id, patch) {
  try {
    applyServerData(await request("PUT", `/api/graph/nodes/${encodeURIComponent(id)}`, patch));
    // applyServerData does not re-render the Inspector while focus is inside the
    // panel (to avoid interrupting input). After saving, update the fields by force:
    // otherwise hyperedge/attributes look "stuck" until focus leaves.
    renderInspector(true);
  } catch (e) {
    console.error("updateNodeFields failed:", e);
    if (e instanceof TypeError) toast("Server unavailable");
  }
}

/** Rename a node ID: the server migrates edges/attributes, the client — position,
 * selection and saved coordinates. */
export async function renameNodeId(oldId, newId) {
  const oldStr = String(oldId);
  const next = String(newId ?? "").trim();
  if (!next) {
    toast("Node ID cannot be empty");
    renderInspector(true);
    return;
  }
  if (next === oldStr) {
    renderInspector(true);
    return;
  }
  if (/[\\/]/.test(next)) {
    toast("ID cannot contain / or \\");
    renderInspector(true);
    return;
  }
  if (state.data.nodes.some((n) => String(n.id) === next)) {
    toast(`Node "${next}" already exists`);
    renderInspector(true);
    return;
  }

  const prev3 = state.view3d.nodes.find((n) => String(n.id) === oldStr);
  const prev2 = state.view2d.nodes.find((n) => String(n.id) === oldStr);
  const prevSelNodes = new Set(state.selNodes);
  const prevSelLinks = [...state.selLinks.values()];
  state.hovered = null;
  state.hoveredLink = null;

  try {
    applyServerData(await request("POST", `/api/graph/nodes/${encodeURIComponent(oldStr)}/rename`, { id: next }));
  } catch (e) {
    console.error("renameNodeId failed:", e);
    renderInspector(true);
    return;
  }

  // buildView saw the new id as a new node — carry over the local position.
  for (const [view, prev] of [
    [state.view3d, prev3],
    [state.view2d, prev2],
  ]) {
    const node = view.nodes.find((n) => String(n.id) === next);
    if (!node || !prev || prev.x === undefined) continue;
    node.x = prev.x;
    node.y = prev.y;
    node.z = prev.z;
    if (prev.fx !== undefined || prev.fy !== undefined || prev.fz !== undefined) {
      node.fx = prev.fx;
      node.fy = prev.fy;
      node.fz = prev.fz;
    }
    node.__codePosKey = prev.__codePosKey;
    // With physics off the mesh won't move on its own until the next tick.
    if (node.__threeObj) node.__threeObj.position.set(node.x, node.y || 0, node.z || 0);
  }
  for (const map of [state.savedPos.pos3d, state.savedPos.pos2d]) {
    if (map.has(oldStr)) {
      map.set(next, map.get(oldStr));
      map.delete(oldStr);
    }
  }

  state.selNodes = new Set(
    [...prevSelNodes]
      .map((id) => (String(id) === oldStr ? next : id))
      .filter((id) => state.data.nodes.some((n) => String(n.id) === String(id)))
  );
  if (prevSelLinks.length) {
    state.selLinks = new Map(
      prevSelLinks.map((sel) => {
        const patched = {
          source: String(sel.source) === oldStr ? next : sel.source,
          target: String(sel.target) === oldStr ? next : sel.target,
          key: sel.key ?? "",
        };
        return [visualLinkKey(patched), patched];
      })
    );
    state.selected = state.selLinks.size ? state.selLinks.values().next().value : null;
  }
  applySelectionVisuals();
  redraw2d();
  renderInspector(true);
}

export async function updateEdgeAttrs(source, target, attrs, key = "") {
  try {
    applyServerData(await request("PUT", "/api/graph/edges", { source, target, key, attrs }));
    renderInspector(true);
  } catch (e) {
    console.error("updateEdgeAttrs failed:", e);
    if (e instanceof TypeError) toast("Server unavailable");
  }
}

function selectedNodesList() {
  return [...state.selNodes]
    .map((id) => state.data.nodes.find((n) => String(n.id) === String(id)))
    .filter(Boolean);
}

function selectedLinksList() {
  return [...state.selLinks.values()]
    .map((sel) => findSelectedLink(sel))
    .filter(Boolean);
}

export async function updateNodesBulk(patch) {
  const ids = selectedNodesList().map((n) => n.id);
  if (!ids.length) return;
  try {
    applyServerData(await request("POST", "/api/graph/nodes/bulk-update", { ids, ...patch }));
    renderInspector(true);
  } catch (e) {
    console.error("updateNodesBulk failed:", e);
    if (e instanceof TypeError) toast("Server unavailable");
  }
}

export async function updateEdgesBulk(attrs) {
  const links = selectedLinksList();
  if (!links.length) return;
  const edges = links.map((l) => ({ source: String(nid(l.source)), target: String(nid(l.target)), key: state.multigraph ? String(edgeKeyOf(l)) : "" }));
  try {
    applyServerData(await request("POST", "/api/graph/edges/bulk-update", { edges, attrs }));
    renderInspector(true);
  } catch (e) {
    console.error("updateEdgesBulk failed:", e);
    if (e instanceof TypeError) toast("Server unavailable");
  }
}

function bulkAttrsPresent(kind, key) {
  const list = kind === "node" ? selectedNodesList().map((n) => n.attrs) : selectedLinksList().map((l) => l.attrs);
  return list.some((attrs) => attrs && Object.prototype.hasOwnProperty.call(attrs, key));
}

function bulkAttrsValue(kind, key) {
  const list = kind === "node" ? selectedNodesList().map((n) => n.attrs) : selectedLinksList().map((l) => l.attrs);
  for (const attrs of list) {
    if (attrs && Object.prototype.hasOwnProperty.call(attrs, key)) return attrs[key];
  }
  return undefined;
}

function selectedNodeId() {
  return state.selNodes.size === 1 ? [...state.selNodes][0] : null;
}

function selectedEdgeEnds() {
  return state.selected
    ? { source: state.selected.source, target: state.selected.target, key: state.selected.key ?? "" }
    : null;
}

/** Attributes of the current single selection (networkx object, no copy). */
function currentAttrs(kind) {
  if (kind === "node") {
    const id = selectedNodeId();
    const n = id == null ? null : state.data.nodes.find((x) => String(x.id) === String(id));
    return n ? n.attrs || {} : null;
  }
  const ends = selectedEdgeEnds();
  const link = findSelectedLink(ends);
  return link ? link.attrs || {} : null;
}

/** Find a link by the selected ends: exact orientation first (important for
 * a directed pair u→v / v→u), then any — for undirected ones. */
function findSelectedLink(ends) {
  if (!ends) return null;
  const source = String(nid(ends.source));
  const target = String(nid(ends.target));
  const key = state.multigraph ? String(ends.key ?? "") : "";
  const keyMatches = (l) => !state.multigraph || edgeKeyOf(l) === key;
  return (
    state.data.links.find(
      (l) =>
        String(nid(l.source)) === source && String(nid(l.target)) === target && keyMatches(l)
    ) ||
    state.data.links.find((l) => sameLinkIds(ends, l) && keyMatches(l)) ||
    null
  );
}

function saveAttrsPatch(kind, patch) {
  if (kind === "node") {
    const id = selectedNodeId();
    if (id != null) updateNodeFields(id, { attrs: patch });
    return;
  }
  const ends = selectedEdgeEnds();
  if (ends) updateEdgeAttrs(ends.source, ends.target, patch, ends.key);
}

function saveBulkAttrsPatch(kind, patch) {
  if (kind === "node") {
    if (state.selNodes.size > 1) updateNodesBulk({ attrs: patch });
    else saveAttrsPatch(kind, patch);
    return;
  }
  if (state.selLinks.size > 1) updateEdgesBulk(patch);
  else saveAttrsPatch(kind, patch);
}

/** Inline editing of an attribute key or value. */
function beginAttrEdit(btn, field) {
  const table = btn.closest("table[data-attr-kind]");
  if (!table) return;
  const kind = table.dataset.attrKind;
  const key = field === "key" ? btn.dataset.attrEditKey : btn.dataset.attrEditValue;
  const attrs = currentAttrs(kind);
  if (!attrs || !Object.prototype.hasOwnProperty.call(attrs, key)) return;
  const value = attrs[key];
  const input = document.createElement("input");
  input.type = "text";
  input.className = "attr-inline-input";
  input.value = field === "key" ? key : formatAttrInput(value);
  input.dataset.attrEditField = field;
  input.dataset.attrKey = key;
  input.dataset.attrType = field === "value" ? attrType(value) : "";
  btn.replaceWith(input);
  input.focus();
  input.select();

  let finished = false;
  const cancel = () => {
    if (finished) return;
    finished = true;
    renderInspector(true);
  };
  const commit = () => {
    if (finished) return;
    finished = true;
    if (field === "key") {
      const newKey = input.value.trim();
      if (!newKey) {
        toast("Specify an attribute name");
        renderInspector(true);
        return;
      }
      if (managedKeys(kind).has(newKey)) {
        toast(managedAttrHint(kind, newKey));
        renderInspector(true);
        return;
      }
      if (newKey !== key && Object.prototype.hasOwnProperty.call(attrs, newKey)) {
        toast(`Attribute "${newKey}" already exists`);
        renderInspector(true);
        return;
      }
      if (newKey === key) {
        renderInspector(true);
        return;
      }
      // Rename in a single patch: delete the old key and write the new one.
      saveAttrsPatch(kind, { [key]: null, [newKey]: value });
      return;
    }
    let parsed;
    try {
      parsed = parseAttrValue(input.value, input.dataset.attrType || "string");
    } catch (e) {
      toast(e.message);
      renderInspector(true);
      return;
    }
    saveAttrsPatch(kind, { [key]: parsed });
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      cancel();
    }
  });
  input.addEventListener("blur", commit);
}

/** Inline editing of an attribute key or value across a multi-selection.
 * Key rename applies to every item that has it; value edit sets one value
 * for all selected items (including those missing the key). */
function beginBulkAttrEdit(btn, field, kind) {
  const key = field === "key" ? btn.dataset.attrEditKey : btn.dataset.attrEditValue;
  if (!key) return;
  if (!bulkAttrsPresent(kind, key)) {
    renderInspector(true);
    return;
  }
  const value = bulkAttrsValue(kind, key);
  const input = document.createElement("input");
  input.type = "text";
  input.className = "attr-inline-input";
  input.value = field === "key" ? key : formatAttrInput(value);
  if (field === "value") {
    // Show the common value, or an empty "mixed" prompt when values differ.
    const list = kind === "node" ? selectedNodesList().map((n) => n.attrs) : selectedLinksList().map((l) => l.attrs);
    const rows = bulkAttrUnion(list, kind);
    const row = rows.find((r) => r.key === key);
    if (!row || !row.uniform) {
      input.value = "";
      input.placeholder = "mixed — new value for all";
    } else {
      input.value = formatAttrInput(row.value);
    }
    input.dataset.attrType = row && row.uniform ? attrType(row.value) : btn.dataset.attrValueType || "auto";
  }
  input.dataset.attrEditField = field;
  input.dataset.attrKey = key;
  btn.replaceWith(input);
  input.focus();
  input.select();

  let finished = false;
  const cancel = () => {
    if (finished) return;
    finished = true;
    renderInspector(true);
  };
  const commit = () => {
    if (finished) return;
    finished = true;
    if (field === "key") {
      const newKey = input.value.trim();
      if (!newKey) {
        toast("Specify an attribute name");
        renderInspector(true);
        return;
      }
      if (managedKeys(kind).has(newKey)) {
        toast(managedAttrHint(kind, newKey));
        renderInspector(true);
        return;
      }
      if (newKey === key) {
        renderInspector(true);
        return;
      }
      if (bulkAttrsPresent(kind, newKey)) {
        toast(`Attribute "${newKey}" already exists in the selection`);
        renderInspector(true);
        return;
      }
      const list = kind === "node" ? selectedNodesList().map((n) => n.attrs) : selectedLinksList().map((l) => l.attrs);
      const present = list.filter((attrs) => attrs && Object.prototype.hasOwnProperty.call(attrs, key)).map((attrs) => attrs[key]);
      if (!uniformOf(present).uniform) {
        toast("Values differ — set a single value first, then rename");
        renderInspector(true);
        return;
      }
      saveBulkAttrsPatch(kind, { [key]: null, [newKey]: value });
      return;
    }
    let parsed;
    try {
      parsed = parseAttrValue(input.value, input.dataset.attrType || "auto");
    } catch (e) {
      toast(e.message);
      renderInspector(true);
      return;
    }
    saveBulkAttrsPatch(kind, { [key]: parsed });
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      cancel();
    }
  });
  input.addEventListener("blur", commit);
}

/** Delegated handlers for Inspector fields. */
export function bindInspector() {
  if (!panelInspector) return;
  panelInspector.addEventListener("change", (e) => {
    const el = e.target;
    if (el.matches("[data-insp-label]")) {
      updateNodeFields(el.dataset.inspLabel, { label: el.value.trim() });
    } else if (el.matches("[data-insp-color]")) {
      updateNodeFields(el.dataset.inspColor, { color: el.value });
    } else if (el.matches("[data-insp-group]")) {
      const value = el.value.trim();
      updateNodeFields(el.dataset.inspGroup, { attrs: { group: value || null } });
    } else if (el.matches("[data-insp-hyper]")) {
      updateNodeFields(el.dataset.inspHyper, { hyperedge: el.checked });
    } else if (el.matches("[data-insp-size]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Size must be a number");
        renderInspector(true);
        return;
      }
      updateNodeFields(el.dataset.inspSize, { attrs: { size: raw ? num : null } });
    } else if (el.matches("[data-insp-edge-label]")) {
      const link = selectedEdgeEnds();
      if (link) updateEdgeAttrs(link.source, link.target, { label: el.value.trim() || null }, link.key);
    } else if (el.matches("[data-insp-weight]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Weight must be a number");
        renderInspector(true);
        return;
      }
      const link = selectedEdgeEnds();
      if (link) updateEdgeAttrs(link.source, link.target, { weight: raw ? num : null }, link.key);
    } else if (el.matches("[data-insp-width]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Width must be a number");
        renderInspector(true);
        return;
      }
      const link = selectedEdgeEnds();
      if (link) updateEdgeAttrs(link.source, link.target, { width: raw ? num : null }, link.key);
    } else if (el.matches("[data-multi-node-group]")) {
      const value = el.value.trim();
      updateNodesBulk({ attrs: { group: value || null } });
    } else if (el.matches("[data-multi-node-color]")) {
      updateNodesBulk({ color: el.value });
    } else if (el.matches("[data-multi-node-size]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Size must be a number");
        renderInspector(true);
        return;
      }
      updateNodesBulk({ attrs: { size: raw ? num : null } });
    } else if (el.matches("[data-multi-node-hyper]")) {
      if (el.value === "true") updateNodesBulk({ hyperedge: true });
      else if (el.value === "false") updateNodesBulk({ hyperedge: false });
    } else if (el.matches("[data-multi-edge-label]")) {
      updateEdgesBulk({ label: el.value.trim() || null });
    } else if (el.matches("[data-multi-edge-weight]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Weight must be a number");
        renderInspector(true);
        return;
      }
      updateEdgesBulk({ weight: raw ? num : null });
    } else if (el.matches("[data-multi-edge-width]")) {
      const raw = el.value.trim();
      const num = Number(raw);
      if (raw && !Number.isFinite(num)) {
        toast("Width must be a number");
        renderInspector(true);
        return;
      }
      updateEdgesBulk({ width: raw ? num : null });
    }
  });
  panelInspector.addEventListener("click", (e) => {
    const idBtn = e.target.closest("[data-insp-id-save]");
    if (idBtn) {
      const field = idBtn.closest(".inspector-field");
      const input = field && field.querySelector("[data-insp-id]");
      if (input) renameNodeId(idBtn.dataset.inspIdSave, input.value);
      return;
    }
    const colorBtn = e.target.closest("[data-insp-color-reset]");
    if (colorBtn) {
      updateNodeFields(colorBtn.dataset.inspColorReset, { color: "" });
      return;
    }
    const labelBtn = e.target.closest("[data-insp-label-reset]");
    if (labelBtn) {
      updateNodeFields(labelBtn.dataset.inspLabelReset, { label: "" });
      return;
    }
    const sizeBtn = e.target.closest("[data-insp-size-reset]");
    if (sizeBtn) {
      updateNodeFields(sizeBtn.dataset.inspSizeReset, { attrs: { size: null } });
      return;
    }
    const widthBtn = e.target.closest("[data-insp-width-reset]");
    if (widthBtn) {
      const link = selectedEdgeEnds();
      if (link) updateEdgeAttrs(link.source, link.target, { width: null }, link.key);
      return;
    }
    const multiGroupClear = e.target.closest("[data-multi-node-group-clear]");
    if (multiGroupClear) {
      updateNodesBulk({ attrs: { group: null } });
      return;
    }
    const multiColorClear = e.target.closest("[data-multi-node-color-clear]");
    if (multiColorClear) {
      updateNodesBulk({ color: "" });
      return;
    }
    const multiSizeClear = e.target.closest("[data-multi-node-size-clear]");
    if (multiSizeClear) {
      updateNodesBulk({ attrs: { size: null } });
      return;
    }
    const multiLabelClear = e.target.closest("[data-multi-edge-label-clear]");
    if (multiLabelClear) {
      updateEdgesBulk({ label: null });
      return;
    }
    const multiWeightClear = e.target.closest("[data-multi-edge-weight-clear]");
    if (multiWeightClear) {
      updateEdgesBulk({ weight: null });
      return;
    }
    const multiWidthClear = e.target.closest("[data-multi-edge-width-clear]");
    if (multiWidthClear) {
      updateEdgesBulk({ width: null });
      return;
    }
    const keyBtn = e.target.closest("[data-attr-edit-key]");
    if (keyBtn) {
      const table = keyBtn.closest("table[data-attr-kind]");
      if (table && table.hasAttribute("data-attr-bulk")) beginBulkAttrEdit(keyBtn, "key", table.dataset.attrKind);
      else beginAttrEdit(keyBtn, "key");
      return;
    }
    const valueBtn = e.target.closest("[data-attr-edit-value]");
    if (valueBtn) {
      const table = valueBtn.closest("table[data-attr-kind]");
      if (table && table.hasAttribute("data-attr-bulk")) beginBulkAttrEdit(valueBtn, "value", table.dataset.attrKind);
      else beginAttrEdit(valueBtn, "value");
      return;
    }
    const addBtn = e.target.closest("[data-attr-add]");
    if (addBtn) {
      const form = addBtn.closest(".attr-add");
      const kind = form.dataset.attrKind;
      const isBulk = form.hasAttribute("data-attr-bulk");
      const key = form.querySelector("[data-attr-key]").value.trim();
      const type = form.querySelector("[data-attr-type]").value;
      const raw = form.querySelector("[data-attr-value]").value;
      if (!key) {
        toast("Specify an attribute name");
        return;
      }
      if (managedKeys(kind).has(key)) {
        toast(managedAttrHint(kind, key));
        return;
      }
      if (isBulk) {
        if (bulkAttrsPresent(kind, key)) {
          toast(`Attribute "${key}" already exists — edit it in the table`);
          return;
        }
      } else {
        const attrs = currentAttrs(kind);
        if (attrs && Object.prototype.hasOwnProperty.call(attrs, key)) {
          toast(`Attribute "${key}" already exists — edit it in the table`);
          return;
        }
      }
      let value;
      try {
        value = parseAttrValue(raw, type);
      } catch (err) {
        toast(err.message);
        return;
      }
      if (isBulk) saveBulkAttrsPatch(kind, { [key]: value });
      else saveAttrsPatch(kind, { [key]: value });
      return;
    }
    const delBtn = e.target.closest("[data-attr-del]");
    if (delBtn) {
      const key = delBtn.dataset.attrDel;
      const table = delBtn.closest("table[data-attr-kind]");
      const isBulk = table && table.hasAttribute("data-attr-bulk");
      if (isBulk) {
        saveBulkAttrsPatch(delBtn.dataset.attrKind, { [key]: null });
        return;
      }
      if (delBtn.dataset.attrKind === "node") {
        if (state.selNodes.size > 1) updateNodesBulk({ attrs: { [key]: null } });
        else {
          const id = selectedNodeId();
          if (id) updateNodeFields(id, { attrs: { [key]: null } });
        }
      } else {
        if (state.selLinks.size > 1) updateEdgesBulk({ [key]: null });
        else {
          const ends = selectedEdgeEnds();
          if (ends) updateEdgeAttrs(ends.source, ends.target, { [key]: null }, ends.key);
        }
      }
    }
  });
  panelInspector.addEventListener("keydown", (e) => {
    const el = e.target;
    if (!el.matches || !el.matches("[data-insp-id]")) return;
    if (e.key === "Enter") {
      e.preventDefault();
      renameNodeId(el.dataset.inspId, el.value);
    } else if (e.key === "Escape") {
      e.preventDefault();
      renderInspector(true);
    }
  });
}

/** Create a hyperedge from the current selection: the ID is automatic, identical
 * members are allowed, no dialog needed. */
export async function addHyperedgeFromSelection() {
  const ids = [...state.selNodes].filter((id) => state.data.nodes.some((x) => x.id === id));
  if (!ids.length) {
    toast("Select one or more nodes");
    return;
  }
  try {
    applyServerData(await request("POST", "/api/graph/hyperedges", { members: ids }));
    toast(`Hyperedge: ${ids.length} members`);
  } catch (e) {
    console.error("addHyperedgeFromSelection failed:", e);
  }
}

/** Toggle between "Graph / Hypergraph" views: a strict alternative —
 * in hypergraph view membership spokes are hidden and hyperedges (explicit + groups)
 * are shown as areas; in normal view — a classic node-link. */
export function setViewMode(mode) {
  if (mode !== "hyper" && mode !== "graph") return;
  applySettings({ viewMode: mode });
}

export function toggleViewMode() {
  setViewMode(isHyperView() ? "graph" : "hyper");
  toast(isHyperView() ? "View: Hypergraph" : "View: Graph");
}

const CAM_EPS = 1e-4;

/** Micro-shift of the camera/zoom that breaks the libraries' built-in auto-fit.
 * 3d-force-graph adjusts the camera while x === 0 && y === 0 && z === lastSetCameraZ;
 * force-graph (2D) — while zoom() === lastSetZoom. After the first trigger the
 * condition still holds, so without this guard the camera moves on every edit. */
function freezeLibraryAutoFit() {
  try {
    const g3 = get3d();
    const cam = g3 && g3.camera();
    if (cam && cam.position.x === 0 && cam.position.y === 0) {
      const target = g3.controls()?.target || { x: 0, y: 0, z: 0 };
      g3.cameraPosition({ x: CAM_EPS, y: CAM_EPS, z: cam.position.z }, target, 0);
    }
  } catch {
    // library not initialized yet — skip
  }
  try {
    breakAutoZoom2d();
  } catch {
    // see above
  }
}

function prefersReducedMotion() {
  return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function frameNodes(ns, dur) {
  if (!ns.length) return;
  if (state.mode3d) {
    const xs = ns.map((n) => n.x);
    const ys = ns.map((n) => n.y);
    const zs = ns.map((n) => n.z || 0);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const cz = (Math.min(...zs) + Math.max(...zs)) / 2;
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), Math.max(...zs) - Math.min(...zs), 60);
    const dist = span * 2.4 + 40;
    // Don't leave x/y exactly zero — otherwise 3d-force-graph re-enables
    // its auto-fit on the next graphData().
    get3d().cameraPosition(
      { x: cx || CAM_EPS, y: cy || CAM_EPS, z: cz + dist },
      { x: cx, y: cy, z: cz },
      dur
    );
  } else {
    const xs = ns.map((n) => n.x);
    const ys = ns.map((n) => n.y);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const w = Math.max(...xs) - Math.min(...xs);
    const h = Math.max(...ys) - Math.min(...ys);
    // Container size, not window size: with the sidebar open or in an iframe the
    // window is wider than the graph, and the old calculation gave a wrong scale.
    const vw = graph2El.clientWidth || innerWidth;
    const vh = graph2El.clientHeight || innerHeight;
    const scale = Math.min((vw - 140) / (w + 140), (vh - 140) / (h + 140), 2.2);
    cancelSmoothZoom2d();
    hold2dRedraw(dur + 80);
    get2d().centerAt(cx, cy, dur);
    get2d().zoom(scale, dur);
  }
}

export function resetView({ animate = true } = {}) {
  const view = state.mode3d ? state.view3d : state.view2d;
  const ns = view.nodes.filter((n) => n.x !== undefined);
  if (!ns.length) return;
  const dur = animate && !prefersReducedMotion() ? 450 : 0;
  frameNodes(ns, dur);
  state.viewReady[state.mode3d ? "3d" : "2d"] = true;
}

/** Fit the whole graph, keeping the current camera angle in 3D. */
export function fitView({ animate = true } = {}) {
  const dur = animate && !prefersReducedMotion() ? 450 : 0;
  if (state.mode3d) {
    const g = get3d();
    if (g && typeof g.zoomToFit === "function") {
      g.zoomToFit(dur, 60);
      state.viewReady["3d"] = true;
      return;
    }
  }
  resetView({ animate });
}

/** Fit the nodes of one group into the screen. */
export function fitGroup(group, { animate = true } = {}) {
  const view = state.mode3d ? state.view3d : state.view2d;
  const key = String(group);
  const ns = view.nodes.filter(
    (n) => n.x !== undefined && !n.hyper && n.attrs && String(n.attrs.group) === key
  );
  if (!ns.length) return;
  const dur = animate && !prefersReducedMotion() ? 450 : 0;
  frameNodes(ns, dur);
  state.viewReady[state.mode3d ? "3d" : "2d"] = true;
}

/** Zoom the current view in/out. scale > 1 — zoom in. */
export function zoomBy(scale) {
  if (!Number.isFinite(scale) || scale <= 0) return;
  const dur = prefersReducedMotion() ? 0 : 180;
  if (state.mode3d) {
    const g = get3d();
    const cam = g && typeof g.camera === "function" ? g.camera() : null;
    if (!cam) return;
    const target = (g.controls && g.controls()?.target) || { x: 0, y: 0, z: 0 };
    const dx = cam.position.x - target.x;
    const dy = cam.position.y - target.y;
    const dz = cam.position.z - target.z;
    const k = 1 / scale;
    g.cameraPosition(
      { x: target.x + dx * k, y: target.y + dy * k, z: target.z + dz * k },
      target,
      dur
    );
  } else {
    const g = get2d();
    if (!g || typeof g.zoom !== "function") return;
    const k = g.zoom();
    if (typeof k !== "number" || !(k > 0)) return;
    cancelSmoothZoom2d();
    hold2dRedraw(dur + 80);
    g.zoom(k * scale, dur);
  }
}

/** Apply the current mode to the DOM and 2D/3D view visibility. */
function applyActiveMode() {
  graph3El.style.visibility = state.mode3d ? "visible" : "hidden";
  graph2El.style.visibility = state.mode3d ? "hidden" : "visible";
  setActive3d(state.mode3d);
  setActive2d(!state.mode3d);
}

/** Initial mode: the app starts in 2D. */
export function initMode() {
  applyActiveMode();
}

export function toggleMode() {
  state.mode3d = !state.mode3d;
  applyActiveMode();
  updateStatus();
  // A view that has already been shown keeps its camera/zoom. On first show
  // (e.g. switching to 3D after starting in 2D) — fit once.
  if (!state.viewReady[state.mode3d ? "3d" : "2d"]) {
    resetView({ animate: false });
  }
  refresh2dShadow();
}

export function shake() {
  for (const view of [state.view3d, state.view2d]) {
    for (const n of view.nodes) {
      if (!n.__codePosKey) unpinNode(n);
    }
  }
  // "Shake" always enables physics: applySettings updates the checkbox
  // in Settings and restarts the simulation with full forces.
  applySettings({ physics: true });
  refresh2dShadow();
}

// -- One-click layouts -------------------------------------------
// While a tween is running, don't apply server responses: the server layout has
// already written the final x/y/z, and a payload arriving over SSE would pin the
// nodes (fx/fy/fz) to the final positions — 3D meshes would teleport, skipping
// the animation.
let layoutAnimating = false;
let refreshDeferred = false;

export const LOCAL_LAYOUT_NAMES = new Set(["circle", "grid", "hierarchy", "byGroup", "sphere", "spiral"]);
export const SERVER_LAYOUT_NAMES = new Set(["spring", "kamada_kawai", "spectral", "shell", "planar"]);
// Server layouts that have full 2D and 3D variants.
// In 2D mode compute 2D, otherwise spectral gives a "line" due to Z projection.
const SERVER_3D_LAYOUTS = new Set(["spring", "kamada_kawai", "spectral"]);

const LAYOUT_TITLES = {
  circle: "Circle",
  grid: "Grid",
  hierarchy: "Hierarchy",
  byGroup: "By group",
  sphere: "Sphere",
  spiral: "Spiral",
  spring: "Spring",
  kamada_kawai: "Kamada-Kawai",
  spectral: "Spectral",
  shell: "Shells",
  planar: "Planar",
};

const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function tweenViews(plans, duration = 600) {
  const starts = plans.map(({ nodes, targets }) => ({
    nodes,
    items: nodes
      .filter((n) => targets.has(n.id) && isFinite(n.x) && isFinite(n.y))
      .map((n) => ({ n, sx: n.x, sy: n.y, sz: n.z || 0, t: targets.get(n.id) })),
  }));
  if (!starts.some((p) => p.items.length)) return Promise.resolve();
  // The layout is started by an explicit user action, so don't disable it
  // for prefers-reduced-motion: on Windows with animations off the browser
  // reports reduce, and the transition would look like a teleport.
  return new Promise((resolve) => {
    const t0 = performance.now();
    const frame = (now) => {
      const k = Math.min((now - t0) / duration, 1);
      const e = easeInOut(k);
      for (const p of starts) {
        for (const it of p.items) {
          it.n.x = it.sx + (it.t[0] - it.sx) * e;
          it.n.y = it.sy + (it.t[1] - it.sy) * e;
          it.n.z = it.sz + ((it.t[2] || 0) - it.sz) * e;
          // Zero the velocities so a stopped simulation doesn't drag the node.
          it.n.vx = 0;
          it.n.vy = 0;
          it.n.vz = 0;
          // 3D meshes sync on simulation ticks; duplicate manually so the
          // animation doesn't depend on whether the engine managed to tick.
          if (it.n.__group) it.n.__group.position.set(it.n.x, it.n.y, it.n.z);
        }
      }
      redraw2d();
      if (k < 1) requestAnimationFrame(frame);
      else resolve();
    };
    requestAnimationFrame(frame);
  });
}

// Hyperedge hubs are derived from their members: with "Only selected"
// add hubs that have at least one selected effective member to the selection.
// Otherwise the label/blob would stay in the old place while the members move.
function expandSelectionWithHubs(...views) {
  const sel = new Set(state.selNodes);
  for (const view of views) {
    for (const n of view.nodes) {
      if (!n.__isHyper) continue;
      if ((n.__members || []).some((m) => m && sel.has(m.id))) sel.add(n.id);
    }
  }
  return sel;
}

// Place hyperedge hubs at the centroid of their effective members BEFORE the tween:
// targets already holds the new positions of some nodes; for the rest take the current
// view coordinates. Like regular nodes, hubs animate to the final point instead of
// jumping there after the animation.
function addHubCentroids(targets, nodes, selected, skipped) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  for (const hub of nodes) {
    if (!hub.__isHyper || (skipped && skipped.has(hub.id))) continue;
    if (selected && !selected.has(hub.id)) continue;
    const members = (hub.__members || [])
      .map((m) => byId.get(m.id) || m)
      .filter((m) => m && !m.__isHyper);
    if (!members.length) continue;
    let sx = 0;
    let sy = 0;
    let sz = 0;
    let count = 0;
    for (const m of members) {
      const t = targets.get(m.id);
      if (t) {
        sx += t[0];
        sy += t[1];
        sz += t[2] || 0;
        count++;
      } else if (isFinite(m.x) && isFinite(m.y)) {
        sx += m.x;
        sy += m.y;
        sz += m.z || 0;
        count++;
      }
    }
    if (count) targets.set(hub.id, [sx / count, sy / count, sz / count]);
  }
}

function layoutTargets(name, nodes, links, opts) {
  // Project the sphere as a circle in flat 2D view — otherwise z is lost.
  if (name === "sphere" && opts.flat) return computeLocalLayout("circle", nodes, links, opts);
  return computeLocalLayout(name, nodes, links, opts);
}

/** Lay out nodes by a rule: locally or via the networkx server.
 * onlySelected — move only selected nodes (the rest stay put). */
export async function applyLayout(name, { onlySelected = false } = {}) {
  const all3 = state.view3d.nodes;
  const all2 = state.view2d.nodes;
  if (!all3.length) {
    toast("Graph is empty — nothing to lay out");
    return;
  }
  const sel = onlySelected ? expandSelectionWithHubs(state.view3d, state.view2d) : null;
  const targets3 = all3.filter((n) => !sel || sel.has(n.id));
  const targets2 = all2.filter((n) => !sel || sel.has(n.id));
  if (sel && !targets3.length) {
    toast("Nothing is selected — turn off \"Only selected\" or select nodes");
    return;
  }
  const rootId = state.selNodes.size === 1 ? [...state.selNodes][0] : undefined;
  const opts = {
    linkDistance: state.settings.linkDistance,
    rootId,
    groupOrder: state.settings.groupOrder,
  };
  const isServer = SERVER_LAYOUT_NAMES.has(name);
  // Turn physics off BEFORE moving, otherwise the simulation fights the tween.
  if (state.settings.physics) applySettings({ physics: false });
  else killSim();

  // Pin-by-drag (fx/fy/fz without x/y/z in code) would pull nodes back during
  // the tween — remove it from the nodes being moved (like "Shake").
  // Nodes with x/y/z from code (__codePosKey) have to be skipped: a live simulation
  // would return them to the code positions anyway — warn with a toast.
  const skippedCode = new Set();
  for (const view of [state.view3d, state.view2d]) {
    for (const n of view.nodes) {
      if (sel && !sel.has(n.id)) continue;
      // A local layout cannot override x/y/z from code — skip such nodes.
      // A server layout overwrites positions, so move those too.
      if (n.__codePosKey && !isServer) skippedCode.add(n.id);
      else unpinNode(n);
    }
  }
  const dropSkipped = (map) => {
    for (const id of skippedCode) map.delete(id);
    return map;
  };
  // The skip warning is relevant only for local layouts:
  // a server layout overwrites x/y/z for everyone and sets them via the payload at the end.
  let skippedNote = "";
  // Keep the simulation warm during the tween: 3D links update on ticks
  // (meshes are also synced manually in tweenViews). With physics off there are no
  // forces and no drift; afterwards we park it again.
  const heatForTween = () => {
    // killSim() before the layout sets alphaDecay = 1 for 80 ms; if we reheat
    // immediately, alpha drops to zero in one tick and 3D meshes won't
    // keep up with the tween. Restore the normal decay.
    applyContinuousPhysics();
    get3d().d3ReheatSimulation();
    get2d().d3ReheatSimulation();
  };

  let serverPayload = null;
  layoutAnimating = true;
  try {
    if (LOCAL_LAYOUT_NAMES.has(name)) {
      skippedNote = skippedCode.size
        ? ` · ${skippedCode.size} with x/y/z from code skipped (remove x/y/z in code to move them too)`
        : "";
      // Hyperedge hubs don't participate in geometry: the layout is computed
      // only from plain nodes, then hubs are placed at the centroid of their
      // effective members (nested ones — over all leaves of the subtree).
      const plain3 = targets3.filter((n) => !n.__isHyper);
      const plain2 = targets2.filter((n) => !n.__isHyper);
      const plainIds3 = new Set(plain3.map((n) => n.id));
      const plainIds2 = new Set(plain2.map((n) => n.id));
      const sub3 = state.view3d.links.filter((l) => plainIds3.has(nid(l.source)) && plainIds3.has(nid(l.target)));
      const sub2 = state.view2d.links.filter((l) => plainIds2.has(nid(l.source)) && plainIds2.has(nid(l.target)));
      const map3 = dropSkipped(layoutTargets(name, plain3, sub3, opts));
      const map2 = dropSkipped(layoutTargets(name, plain2, sub2, { ...opts, flat: true }));
      addHubCentroids(map3, all3, sel, skippedCode);
      addHubCentroids(map2, all2, sel, skippedCode);
      heatForTween();
      await tweenViews(
        [
          { nodes: all3, targets: map3 },
          { nodes: all2, targets: map2 },
        ],
        600
      );
      killSim();
    } else if (SERVER_LAYOUT_NAMES.has(name)) {
      toast(`Computing "${LAYOUT_TITLES[name] || name}" on the server…`);
      const body = { name };
      if (sel) body.nodes = [...sel];
      // The active view sets the dimension: in 2D we don't want to lose structure
      // hidden in Z (especially for spectral).
      if (SERVER_3D_LAYOUTS.has(name)) body.dim = state.mode3d ? 3 : 2;
      const payload = await request("POST", "/api/graph/layout", body);
      // The server already computed non-hubs on the graph without membership spokes and
      // wrote member centroids to the hubs. Positions in x/y/z (pinned via applyCodePos):
      // animate from current to new instead of jumping.
      const dest = dropSkipped(
        new Map(
          payload.nodes
            .filter((p) => !sel || sel.has(p.id))
            .map((p) => [p.id, [Number(p.attrs.x) || 0, Number(p.attrs.y) || 0, Number(p.attrs.z) || 0]])
        )
      );
      heatForTween();
      await tweenViews(
        [
          { nodes: all3, targets: dest },
          { nodes: all2, targets: dest },
        ],
        600
      );
      killSim();
      serverPayload = payload;
    } else {
      toast(`Unknown layout: ${name}`);
      return;
    }
  } catch (e) {
    console.error("applyLayout failed:", e);
    return;
  } finally {
    layoutAnimating = false;
  }
  // Apply pins and final x/y/z after the animation: if the payload were applied
  // earlier, fx/fy/fz would pull 3D meshes to the final spot and the motion would teleport.
  if (serverPayload) applyServerData(serverPayload);
  if (refreshDeferred) {
    refreshDeferred = false;
    refresh().catch((e) => console.error("post-layout refresh failed:", e));
  }
  refreshLinkCurves3d();
  refresh2dShadow();
  scheduleSave();
  toast(`Layout "${LAYOUT_TITLES[name] || name}"${sel ? " (selected)" : ""} — physics off${skippedNote}`);
}

/** Write the current positions of the active view into the graph's x/y/z (Python). */
export async function savePositionsToCode() {
  const view = state.mode3d ? state.view3d : state.view2d;
  if (!view.nodes.length) {
    toast("Graph is empty — nothing to save");
    return;
  }
  const positions = {};
  for (const n of view.nodes) {
    if (!isFinite(n.x) || !isFinite(n.y)) continue;
    positions[n.id] = [n.x, n.y, n.z || 0];
  }
  try {
    applyServerData(await request("POST", "/api/graph/positions", { positions }));
    toast(`Positions saved to code (${Object.keys(positions).length})`);
  } catch (e) {
    console.error("savePositions failed:", e);
  }
}

/** Remove x/y/z from the graph (all nodes or selected ones) so local layouts
 * can move nodes again after server ones: applyServerData clears
 * __codePosKey and pins, while the current view coordinates stay in place. */
export async function clearPositions({ onlySelected = false } = {}) {
  const sel = onlySelected ? new Set(state.selNodes) : null;
  if (sel && !sel.size) {
    toast("Nothing is selected — turn off \"Only selected\" or select nodes");
    return;
  }
  const targets = state.view3d.nodes.filter((n) => !sel || sel.has(n.id));
  const hasPos = (n) =>
    !!n.attrs && ["x", "y", "z"].some((k) => n.attrs[k] !== undefined && n.attrs[k] !== null);
  const count = targets.filter(hasPos).length;
  if (!count) {
    toast(sel ? "Selected nodes have no x/y/z positions" : "Nodes have no x/y/z positions");
    return;
  }
  try {
    const body = sel ? { nodes: [...sel] } : undefined;
    applyServerData(await request("DELETE", "/api/graph/positions", body));
    toast(`x/y/z positions deleted (${count})${sel ? " — selected only" : ""}`);
  } catch (e) {
    console.error("clearPositions failed:", e);
  }
}

const PHYSICS_KEYS = ["charge", "linkDistance", "gravity", "physics", "continuousPhysics"];
const VISUAL_KEYS = [
  "nodeSize",
  "sizeByDegree",
  "edgeWidth",
  "widthByWeight",
  "showLabels",
  "nodeLabelSize",
  "nodeLabelColor",
  "nodeLabelOutlineSize",
  "nodeLabelOutlineColor",
  "showNodes",
  "showEdges",
  "showGroupsInHyper",
  "hyperStyle",
  "hyperOpacity",
  "showEdgeLabels",
  "edgeLabelSize",
  "edgeLabelColor",
  "edgeLabelOutlineSize",
  "edgeLabelOutlineColor",
  "showWeights",
  "weightLabelSize",
  "weightLabelColor",
  "weightLabelOutlineSize",
  "weightLabelOutlineColor",
  "curveBidirectional",
  "light",
  "theme",
  "bloom",
  "viewMode",
  "nodeColor",
  "groupPalette",
  "groupColors",
  "groupOrder",
  "bgMode",
  "bgGradient",
  "bgColor1",
  "bgColor2",
];
const BG_KEYS = ["theme", "bgMode", "bgGradient", "bgColor1", "bgColor2"];

const hasAny = (patch, keys) => keys.some((k) => patch[k] !== undefined);

/** Show/hide nodes, keeping edges and hyperedge shells. */
function applyNodeVisibility() {
  applyNodeVisibility3d();
  const show = state.settings.showNodes !== false;
  get2d().enableNodeDrag(show);
  redraw2d();
}

export function applySettings(patch) {
  let next = patch;
  if (patch.curveLinksUserSet === false) {
    // Settings reset: curvature returns to the value based on graph type.
    next = { ...patch, curveLinks: !!state.directed };
  } else if (patch.curveLinks !== undefined && patch.curveLinksUserSet === undefined) {
    // The user toggled the checkbox manually: remember the choice.
    next = { ...patch, curveLinksUserSet: true };
  }
  state.settings = { ...state.settings, ...next };
  if (hasAny(next, PHYSICS_KEYS)) {
    applyPhysics();
  }
  if (next.bloom !== undefined) {
    setGlowEnabled(state.settings.bloom);
  }
  if (next.theme !== undefined) applyTheme(get3d());
  else if (hasAny(next, BG_KEYS)) applyBackground(get3d());
  if (next.curveLinks !== undefined || next.curveBidirectional !== undefined) applyCurve();
  if (next.edgeWidth !== undefined || next.widthByWeight !== undefined) applyEdgeWidth3d();
  if (next.showNodes !== undefined) applyNodeVisibility();
  if (hasAny(next, VISUAL_KEYS)) {
    refreshVisuals();
  }
  syncSettingsUi();
  scheduleSave();
}

/** Lightweight settings apply without reheat/render/saveState —
 * for each slider tick (input): forces and visuals update live,
 * the simulation is not restarted, the graph doesn't jitter. */
export function previewSettings(patch) {
  state.settings = { ...state.settings, ...patch };
  if (hasAny(patch, PHYSICS_KEYS)) {
    setPhysicsForces(state.settings.physics);
  }
  if (patch.curveLinks !== undefined || patch.curveBidirectional !== undefined) applyCurve();
  if (patch.theme !== undefined) applyTheme(get3d());
  else if (hasAny(patch, BG_KEYS)) applyBackground(get3d());
  if (patch.edgeWidth !== undefined || patch.widthByWeight !== undefined) applyEdgeWidth3d();
  if (patch.showNodes !== undefined) applyNodeVisibility();
  if (hasAny(patch, VISUAL_KEYS)) {
    refreshVisuals();
  }
  syncSettingsUi();
}

/** Commit settings after dragging a slider (change):
 * deferred reheat for physics + save. */
export function commitSettings(patch) {
  previewSettings(patch);
  if (hasAny(patch, PHYSICS_KEYS)) {
    scheduleReheat();
  }
  scheduleSave();
}

export function applySelectionVisuals() {
  const theme = THEMES[state.settings.theme] || THEMES.dark;
  for (const n of state.view3d.nodes) {
    n.__selected = state.selNodes.has(n.id);
    const dimmed = !!n.__dim && !n.__selected;
    if (n.__sphereMat) {
      n.__sphereMat.uniforms.uColor.value.set(n.__color);
      // The custom shader doesn't use material.opacity — alpha is set by
      // a separate uniform, otherwise 3D nodes don't dim on hover.
      n.__sphereMat.uniforms.uOpacity.value = dimmed ? 0.15 : 1;
      if (dimmed !== n.__matTransparent) {
        n.__sphereMat.transparent = dimmed;
        // A translucent node must not write depth: otherwise it occludes
        // the nodes behind it while staying almost invisible.
        n.__sphereMat.depthWrite = !dimmed;
        n.__sphereMat.needsUpdate = true;
        n.__matTransparent = dimmed;
      }
      n.__sphereMat.opacity = dimmed ? 0.15 : 1;
    }
    if (n.__glowMat) {
      n.__glowMat.opacity = !state.settings.bloom || dimmed ? 0 : 0.55;
      n.__glowMat.color.set(n.__color);
    }
    if (n.__glow) n.__glow.visible = state.settings.bloom !== false;
    if (state.settings.showLabels) {
      if (n.__group && !n.__label) setLabelSprite(n, hyperLabel(n), n.__selected ? theme.labelSel : labelColor("node"));
      if (n.__label) {
        n.__label.visible = true;
        setLabelSprite(n, hyperLabel(n), n.__selected ? theme.labelSel : labelColor("node"));
        n.__labelOpacity = dimmed ? 0.12 : 1;
      }
    } else if (n.__label) {
      n.__label.visible = false;
    }
    if (n.__group) {
      // No selection halo for hubs hidden in the Hypergraph view (like in 2D,
      // selection is shown by the brighter area fill and the caption color).
      // A stale halo from the Graph view is removed when switching views.
      const wantRing = n.__selected && !(n.__isHyper && isHyperView());
      if (wantRing && !n.__ring) {
        // A ring of the same thickness (2.5) for all nodes: the selection effect
        // doesn't depend on node size/degree.
        const ring = new THREE.Mesh(
          new THREE.SphereGeometry((n.__r || 3.5) + 2.5, 32, 32),
          // BackSide: only the back hemisphere is visible — a halo around the silhouette.
          // A solid sphere in front would cover the node itself and whiten it
          // (the effect strength would depend on the node color).
          new THREE.MeshBasicMaterial({ color: 0xffe6a3, transparent: true, opacity: 0.5, depthWrite: false, side: THREE.BackSide })
        );
        n.__ring = ring;
        n.__ringSizeK = 1;
        n.__group.add(ring);
      } else if (!wantRing && n.__ring) {
        n.__group.remove(n.__ring);
        n.__ring.geometry.dispose();
        n.__ring.material.dispose();
        n.__ring = null;
      }
      // No pin indicator for hubs hidden in the Hypergraph view (like in 2D
      // there is none) — a stale torus from the Graph view is removed on switch.
      const wantFrozen = isPinned(n) && !(n.__isHyper && isHyperView());
      if (wantFrozen && !n.__frozenRing) {
        const frozenRing = new THREE.Mesh(
          new THREE.TorusGeometry((n.__r || 3.5) + 2.6, 0.55, 8, 48),
          new THREE.MeshBasicMaterial({ color: 0x7dcfff, transparent: true, opacity: 0.85, depthWrite: false })
        );
        n.__frozenRing = frozenRing;
        n.__group.add(frozenRing);
      } else if (!wantFrozen && n.__frozenRing) {
        n.__group.remove(n.__frozenRing);
        n.__frozenRing.geometry.dispose();
        n.__frozenRing.material.dispose();
        n.__frozenRing = null;
      }
    }
  }
  for (const l of state.view3d.links) {
    l.__selected = isLinkSelected(l);
    recolorLink(l);
    if (l.__mat) {
      if (!l.__born) l.__mat.opacity = linkOpacity3d(l);
    }
    if (l.__arrowObj && l.__arrowObj.material && l.__arrowObj.material.color) {
      const hidden = isLinkHidden(l);
      l.__arrowObj.material.color.set(
        hidden ? "#000000" : l.__selected ? DANGER : l.__dim ? "#20242e" : l.__tgtColor || l.__arrowColor || "#7aa2f7"
      );
      if (l.__arrowObj.material) {
        l.__arrowObj.material.transparent = true;
        l.__arrowObj.material.opacity = hidden ? 0 : l.__dim ? 0.12 : 1;
      }
    }
    refreshLinkWeightSprite(l);
  }
  for (const n of state.view2d.nodes) {
    n.__selected = state.selNodes.has(n.id);
    n.__labelColor = n.__selected ? theme.labelSel : labelColor("node");
  }
  for (const l of state.view2d.links) l.__selected = isLinkSelected(l);
  // redraw2d() respects hold2dRedraw(): it doesn't cut the view-reset animation short.
  redraw2d();
  if (isContextMenuOpen()) updateContextMenu();
  renderInspector();
}

function updateViewsInPlace(payload) {
  const byId = new Map(payload.nodes.map((n) => [n.id, n]));
  const linkByKey = new Map(
    payload.links.map((l) => [
      linkIdentity(l.source, l.target, !!payload.directed, l.key, !!payload.multigraph),
      l,
    ])
  );
  for (const view of [state.view3d, state.view2d]) {
    for (const n of view.nodes) {
      const p = byId.get(n.id);
      if (!p) continue;
      n.label = p.label;
      n.hyper = p.hyper;
      n.attrs = p.attrs;
      n.degree = p.degree;
      applyCodePos(n);
      if (n.__group && n.__label && n.__labelText !== hyperLabel(n)) setLabelSprite(n, hyperLabel(n), n.__labelColor);
    }
    // Edge attributes (label/weight/width and custom ones) are part of the
    // "soft" update too: otherwise width/weight stay stale until a rebuild.
    for (const l of view.links) {
      const p = linkByKey.get(
        linkIdentity(
          l.source,
          l.target,
          !!payload.directed,
          edgeKeyOf(l),
          !!payload.multigraph
        )
      );
      if (p) l.attrs = p.attrs;
    }
  }
}

function linkIdentity(source, target, directed, key = "", multi = false) {
  const s = String(nid(source));
  const t = String(nid(target));
  const base = directed ? `${s}\u0000${t}` : s < t ? `${s}\u0000${t}` : `${t}\u0000${s}`;
  return multi ? `${base}\u0000${String(key ?? "")}` : base;
}

function disposeRemoved3d(prev, payload) {
  if (!prev) return;
  const nextNodes = new Set(payload.nodes.map((n) => n.id));
  for (const node of prev.nodes) {
    if (!nextNodes.has(node.id)) disposeNode3d(node);
  }
  const nextLinks = new Set(
    payload.links.map((l) =>
      linkIdentity(l.source, l.target, !!payload.directed, l.key, !!payload.multigraph)
    )
  );
  for (const link of prev.links) {
    if (
      !nextLinks.has(
        linkIdentity(
          link.source,
          link.target,
          !!payload.directed,
          edgeKeyOf(link),
          !!payload.multigraph
        )
      )
    ) {
      disposeLink3d(link);
    }
  }
}

function refreshHyperChanged3d(prevData, nodes) {
  const prevHyper = new Map((prevData && prevData.nodes ? prevData.nodes : []).map((n) => [n.id, !!n.hyper]));
  for (const n of nodes) {
    if (!prevHyper.has(n.id) || prevHyper.get(n.id) === !!n.hyper) continue;
    // 3D-force-graph caches the node object in __threeObj and doesn't call
    // nodeThreeObject again. When hyperedge changes, the shape must be recreated:
    // remove the old object from the scene and reset the library binding.
    const obj = n.__threeObj;
    if (obj && obj.parent) obj.parent.remove(obj);
    disposeNode3d(n);
    delete n.__threeObj;
  }
}

export function applyServerData(payload) {
  // During the layout tween the server payload already contains the final x/y/z.
  // Don't apply it immediately, otherwise applyCodePos pins nodes to the final spot.
  // After the animation applyLayout applies its own payload, and deferred external
  // edits are pulled in by refresh().
  if (layoutAnimating) {
    refreshDeferred = true;
    return;
  }
  if (payload.revision && payload.revision === state.appliedRevision && state.data.nodes.length) return;
  const prevData = state.data;
  const prevView3d = state.view3d;
  const firstFill = !prevData.nodes.length;
  const revisionChanged = !!payload.revision && payload.revision !== state.appliedRevision;
  if (payload.multigraph !== undefined) state.multigraph = !!payload.multigraph;
  state.data = payload;
  if (payload.revision) state.appliedRevision = payload.revision;
  if (revisionChanged) state.graphStats = null;
  if (state.selLinks.size) {
    const valid = new Set(payload.links.map((l) => visualLinkKey(l)));
    for (const key of [...state.selLinks.keys()]) if (!valid.has(key)) state.selLinks.delete(key);
    applyLinkSelection();
  }
  const directedChanged = payload.directed !== undefined && payload.directed !== state.directed;
  if (directedChanged) {
    state.directed = payload.directed;
    get3d().linkDirectionalArrowLength(arrowLengthForLink);
    get2d().linkDirectionalArrowLength(arrowLengthForLink);
  }
  // SPEC: in a directed graph edges are curved by default, in an
  // undirected one — straight. Don't override an explicit user choice.
  const autoCurve =
    (firstFill || directedChanged) &&
    !state.settings.curveLinksUserSet &&
    payload.directed !== undefined &&
    state.settings.curveLinks !== !!payload.directed;
  if (autoCurve) {
    state.settings.curveLinks = !!payload.directed;
    if (!firstFill) applyCurve();
  }
  if (directedChanged || autoCurve) syncSettingsUi();
  const structural = !sameGraphStructure(prevData, payload);
  if (!structural && state.data.nodes.length) {
    updateViewsInPlace(payload);
    decorate(state.view3d);
    decorate(state.view2d);
    refreshCollide();
    applyNodeSizes3d();
    applyEdgeWidth3d();
    get3d().linkDirectionalArrowLength(arrowLengthForLink);
    get2d().linkDirectionalArrowLength(arrowLengthForLink);
    applySelectionVisuals();
    // Edge width/color in 2D are recomputed in accessors, but a frame must be
    // requested explicitly: with settled physics there may be no ticks.
    redraw2d();
    updateStatus();
    if (state.sidebarTab === "graph") renderGraphPanel();
    return;
  }
  disposeRemoved3d(prevView3d, payload);
  state.view3d = buildView(payload, state.view3d, state.savedPos.pos3d);
  state.view2d = buildView(payload, state.view2d, state.savedPos.pos2d);
  refreshHyperChanged3d(prevData, state.view3d.nodes);
  if (state.selNodes.size) {
    const existing = new Set(state.data.nodes.map((n) => n.id));
    for (const id of [...state.selNodes]) if (!existing.has(id)) state.selNodes.delete(id);
  }
  const prevIds = new Set(prevData.nodes.map((n) => n.id));
  const kept = payload.nodes.reduce((sum, n) => sum + (prevIds.has(n.id) ? 1 : 0), 0);
  // A full graph replacement (e.g. show(g) from a notebook) must lay out
  // again. A regular edit (added/removed a node or edge) — no: otherwise
  // alpha = 1 from graphData() jerks all nodes.
  const mostlyNew = payload.nodes.length > 0 && kept / payload.nodes.length < 0.5;
  render({ freeze: !firstFill && !mostlyNew });
  refresh2dShadow();
  // Camera reset — only on the first fill of the view. If the user already
  // deleted all nodes and adds a new one, the view stays put.
  if (!prevData.nodes.length && state.data.nodes.length && !state.viewReady[state.mode3d ? "3d" : "2d"]) {
    resetView({ animate: false });
  }
  if (state.sidebarTab === "graph") renderGraphPanel();
}

export function render({ freeze = false } = {}) {
  // Before graphData(): the libraries adjust camera/zoom when data updates
  // if their internal lastSet* match the current values. The micro-shift disables that.
  freezeLibraryAutoFit();
  decorate(state.view3d);
  decorate(state.view2d);
  refreshCollide();
  state.linkCounts3 = recomputeLinkCounts(state.view3d);
  state.linkCounts2 = recomputeLinkCounts(state.view2d);
  get3d().graphData(state.view3d);
  get2d().graphData(state.view2d);
  // Warmup (60 synchronous ticks) is only needed for the first render.
  // On every subsequent graphData() it would teleport all nodes:
  // the engine restarts and instantly runs 60 ticks. After that the simulation
  // smoothly brings the layout to the new equilibrium on its own.
  get3d().warmupTicks(0);
  get2d().warmupTicks(0);
  applySelectionVisuals();
  applyLighting3d();
  applyHyperMode3d();
  applyEdgeWidth3d();
  applyNodeVisibility3d();
  updateStatus();
  if (!state.settings.physics) killSim();
  else if (freeze) softenTransition();
}

/** Refresh only the visuals (colors, sizes, labels, theme, glow) —
 * without graphData() and without restarting the simulation. Nodes don't move. */
export function refreshVisuals() {
  decorate(state.view3d);
  decorate(state.view2d);
  refreshCollide();
  applyNodeSizes3d();
  applyEdgeWidth3d();
  applySelectionVisuals();
  applyLighting3d();
  applyHyperMode3d();
  applyNodeVisibility3d();
  if (state.settings.showWeights || state.settings.showEdgeLabels !== false) refreshLinkCurves3d();
  updateStatus();
  redraw2d();
}

let refreshPromise = null;
let refreshQueued = false;

export function refresh() {
  // Single-flight: SSE and polling may arrive at the same time; don't spawn
  // parallel GETs and don't apply responses out of order.
  if (refreshPromise) {
    refreshQueued = true;
    return refreshPromise;
  }
  refreshPromise = (async () => {
    do {
      refreshQueued = false;
      const started = performance.now();
      const payload = await request("GET", "/api/graph");
      // While the GET was in flight the user may have made a mutation: its response
      // is already applied, and the stale GET must not roll the picture back.
      if (state.lastMutationAt > started) {
        refreshQueued = true;
        continue;
      }
      applyServerData(payload);
    } while (refreshQueued);
  })().finally(() => {
    refreshPromise = null;
  });
  return refreshPromise;
}

export async function undo() {
  try {
    applyServerData(await request("POST", "/api/graph/undo"));
  } catch (e) {
    console.error("undo failed:", e);
  }
}

export async function redo() {
  try {
    applyServerData(await request("POST", "/api/graph/redo"));
  } catch (e) {
    console.error("redo failed:", e);
  }
}

// -- Selection box (Shift/Ctrl — like in Windows Explorer) -------------

function nodeAt3d(clientX, clientY) {
  const graph = get3d();
  if (!graph || state.settings.showNodes === false) return null;
  const cam = graph.camera();
  const h = graph3El.clientHeight || innerHeight;
  const tanFov = Math.tan(((cam.fov || 50) * Math.PI) / 360);
  const camPos = cam.position;
  let best = null;
  let bestD = Infinity;
  for (const n of state.view3d.nodes) {
    if (!isFinite(n.x) || !isFinite(n.y)) continue;
    const p = graph.graph2ScreenCoords(n.x, n.y, n.z || 0);
    const dist = camPos.distanceTo({ x: n.x, y: n.y, z: n.z || 0 });
    const rpx = Math.max(20, ((n.__r || 3.5) * (h / 2)) / Math.max(1, dist * tanFov)) + 8;
    const d = Math.hypot(clientX - p.x, clientY - p.y) - rpx;
    if (d <= 0 && d < bestD) {
      bestD = d;
      best = n;
    }
  }
  return best;
}

function linkAt2d(clientX, clientY) {
  for (const l of state.view2d.links) {
    if (!isLinkHidden(l) && !isPhantom2dLinkClick(clientX, clientY, l)) return l;
  }
  return null;
}

function linkAt3d(clientX, clientY) {
  const graph = get3d();
  if (!graph) return null;
  for (const l of state.view3d.links) {
    if (isLinkHidden(l)) continue;
    const s = l.source && typeof l.source === "object" ? l.source : state.view3d.nodes.find((n) => n.id === nid(l.source));
    const t = l.target && typeof l.target === "object" ? l.target : state.view3d.nodes.find((n) => n.id === nid(l.target));
    if (!s || !t || !isFinite(s.x) || !isFinite(t.x)) continue;
    const a = graph.graph2ScreenCoords(s.x, s.y, s.z || 0);
    if (String(nid(l.source)) === String(nid(l.target))) {
      const cam = graph.camera();
      const h = graph3El.clientHeight || innerHeight;
      const tanFov = Math.tan(((cam.fov || 50) * Math.PI) / 360);
      const g = loopGeometry(l, s);
      const c = graph.graph2ScreenCoords(s.x + g.dx, s.y + g.dy, s.z || 0);
      const dist = cam.position.distanceTo({ x: s.x, y: s.y, z: s.z || 0 });
      const rpx = g.R * (h / 2) / Math.max(1, dist * tanFov);
      const d = Math.hypot(clientX - c.x, clientY - c.y);
      if (Math.abs(d - rpx) <= Math.max(9, rpx * 0.4)) return l;
      continue;
    }
    const b = graph.graph2ScreenCoords(t.x, t.y, t.z || 0);
    if (distToSeg(clientX, clientY, a.x, a.y, b.x, b.y) <= 9) return l;
  }
  return null;
}

function screenPoint(n) {
  if (state.mode3d) return get3d().graph2ScreenCoords(n.x, n.y, n.z || 0);
  return get2d().graph2ScreenCoords(n.x, n.y);
}

export function bindSelectionBox() {
  let start = null;

  const onMove = (e) => {
    if (!start) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    if (!start.moved && Math.hypot(dx, dy) < 4) return;
    start.moved = true;
    const left = Math.min(start.x, e.clientX);
    const top = Math.min(start.y, e.clientY);
    selectionBox.style.left = `${left}px`;
    selectionBox.style.top = `${top}px`;
    selectionBox.style.width = `${Math.abs(dx)}px`;
    selectionBox.style.height = `${Math.abs(dy)}px`;
    selectionBox.classList.remove("hidden");
  };

  const cleanup = () => {
    window.removeEventListener("pointermove", onMove, true);
    window.removeEventListener("pointerup", onUp, true);
    window.removeEventListener("pointercancel", onUp, true);
    selectionBox.classList.add("hidden");
    start = null;
  };

  const onUp = (e) => {
    if (!start) return;
    const s = start;
    const moved = s.moved;
    cleanup();
    if (!moved) {
      if (!s.shift && !s.ctrl) {
        setHover(null);
        clearSelection();
      }
      return;
    }
    const x1 = Math.min(s.x, e.clientX);
    const x2 = Math.max(s.x, e.clientX);
    const y1 = Math.min(s.y, e.clientY);
    const y2 = Math.max(s.y, e.clientY);
    const found = new Set();
    const view = state.mode3d ? state.view3d : state.view2d;
    for (const n of view.nodes) {
      if (!isFinite(n.x) || !isFinite(n.y)) continue;
      const p = screenPoint(n);
      if (p.x >= x1 && p.x <= x2 && p.y >= y1 && p.y <= y2) found.add(n.id);
    }
    state.selLinks = new Map();
    state.selected = null;
    if (s.ctrl) {
      for (const id of found) {
        if (state.selNodes.has(id)) state.selNodes.delete(id);
        else state.selNodes.add(id);
      }
    } else if (s.shift) {
      for (const id of found) state.selNodes.add(id);
    } else {
      state.selNodes = found;
    }
    applySelectionVisuals();
    updateStatus();
    e.preventDefault();
    e.stopPropagation();
  };

  const onDown = (e) => {
    if (e.button !== 0 || start) return;
    if (!e.target.closest("#graph3d, #graph2d")) return;
    if (isContextMenuOpen()) closeContextMenu();
    if (!modal.classList.contains("hidden") || !edgeModal.classList.contains("hidden")) return;
    // Without Shift/Ctrl, LMB on empty space stays panning (2D)
    // and rotating (3D). The selection box requires a modifier.
    const shift = e.shiftKey;
    const ctrl = e.ctrlKey || e.metaKey;
    if (!shift && !ctrl) return;
    const node = state.mode3d ? nodeAt3d(e.clientX, e.clientY) : nodeAt2d(e.clientX, e.clientY);
    if (node) return;
    const link = state.mode3d ? linkAt3d(e.clientX, e.clientY) : linkAt2d(e.clientX, e.clientY);
    if (link) return;
    start = { x: e.clientX, y: e.clientY, shift, ctrl, moved: false };
    // Suppress panning/rotating while the box is being dragged.
    e.preventDefault();
    e.stopPropagation();
    window.addEventListener("pointermove", onMove, true);
    window.addEventListener("pointerup", onUp, true);
    window.addEventListener("pointercancel", onUp, true);
  };

  graph3El.addEventListener("pointerdown", onDown, true);
  graph2El.addEventListener("pointerdown", onDown, true);
}

export function buildHandlers() {
  return {
    onNodeClick: handleNodeClick,
    onNodeRightClick: handleNodeRightClick,
    onLinkClick: (l, e) => {
      // Hidden edges ("Hypergraph" view) are not clickable — the click goes to the background.
      // Exception: 2D clouds of plain edges are selected via
      // onEdgeCloudClick (a click strictly on the cloud border).
      if (isLinkHidden(l)) {
        clearSelection();
        return;
      }
      if (e && (e.ctrlKey || e.metaKey)) toggleLinkSelection(l);
      else selectLink(l);
    },
    onEdgeCloudClick: (l) => selectLink(l),
    onLinkRightClick: (l) => handleLinkRightClick(l),
    onLinkHover: (l) => setHoverLink(l),
    onBackgroundClick: () => {
      setHover(null);
      clearSelection();
    },
    onNodeHover: (n) => setHover(n ? n.id : null),
    onNodeDragEnd3d: (n) => {
      state.dragNode = null;
      if (state.pinOnDragEnd === n) {
        state.pinOnDragEnd = null;
        pinNode(n);
      }
      if (!state.settings.physics) killSim();
      releaseControls();
      scheduleSave();
    },
    onNodeDragEnd2d: (n) => {
      state.dragNode = null;
      if (state.pinOnDragEnd === n) {
        state.pinOnDragEnd = null;
        pinNode(n);
      }
      refresh2dShadow();
      scheduleSave();
    },
  };
}
