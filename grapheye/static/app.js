import { state, DEFAULT_SETTINGS, loadState, saveState } from "./state.js";
import { pinNode, bindAlphaKill } from "./viewcommon.js";
import { displayLabel } from "./utils.js";
import { init3d, get3d, setUp3d, animTick, setActive3d } from "./graph3d.js";
import { init2d, get2d, setUp2d, redraw2d, setActive2d } from "./graph2d.js";
import { setPhysicsForces, applyCurve, initCollide, applyContinuousPhysics } from "./physics.js";
import { applyTheme } from "./theme.js";
import { toast, syncSettingsUi, updateStatus } from "./ui.js";
import "./settingsui.js";
import { connectEvents, pollRevision } from "./api.js";
import { bindActivate, bindCheckbox } from "./utils.js";
import {
  applySettings,
  previewSettings,
  commitSettings,
  applySelectionVisuals,
  buildHandlers,
  addNode,
  openEdgeDialog,
  addHyperedgeFromSelection,
  toggleViewMode,
  deleteSelection,
  resetView,
  fitView,
  fitGroup,
  zoomBy,
  toggleMode,
  initMode,
  shake,
  undo,
  redo,
  refresh,
  clearSelection,
  selectAllNodes,
  applyLayout,
  savePositionsToCode,
  clearPositions,
  togglePinSelection,
  openContextMenu,
  closeContextMenu,
  runContextAction,
  isContextMenuOpen,
  bindInspector,
  bindEdgeDialog,
  bindSelectionBox,
  bindGraphPanel,
  renderInspector,
  renderGraphPanel,
  setGroupHover,
  moveGroup,
} from "./controller.js";
import { exportGraph } from "./exportclient.js";
import { importGraphFile } from "./importclient.js";
import {
  graph3El,
  graph2El,
  btnMode,
  btnViewMode,
  btnShake,
  btnLayout,
  layoutMenu,
  layoutOnlySelected,
  btnExport,
  exportMenu,
  btnImport,
  importFile,
  btnSavePos,
  btnClearPos,
  btnUndo,
  btnRedo,
  btnSidebar,
  emptyAdd,
  groupLegend,
  groupLegendToggle,
  groupLegendList,
  zoomInBtn,
  zoomOutBtn,
  zoomFitBtn,
  zoomResetBtn,
  modal,
  edgeModal,
  contextMenu,
  ctxAdd,
  ctxEdge,
  ctxLoop,
  ctxFreeze,
  ctxEdgeDir,
  ctxEdgeBi,
  ctxEdgeUndir,
  ctxHyper,
  ctxDelEdges,
  ctxClique,
  ctxStar,
  ctxCycle,
  ctxChain,
  ctxDel,
  sidebarEl,
  sidebarClose,
  tabInspector,
  tabGraph,
  tabSettings,
  tabHelp,
  panelInspector,
  panelGraph,
  panelSettings,
  panelHelp,
  settingsReset,
  setChargeEl,
  setLinkEl,
  setGravEl,
  setSizeEl,
  setSizeDegreeEl,
  setEdgeWidthEl,
  setWidthByWeightEl,
  setLabelsEl,
  setNodeLabelSizeEl,
  setNodeLabelColorEl,
  setNodeLabelOutlineSizeEl,
  setNodeLabelOutlineColorEl,
  setShowNodesEl,
  setShowEdgesEl,
  setShowGroupsEl,
  setGroupPaletteEl,
  setEdgeLabelsEl,
  setEdgeLabelSizeEl,
  setEdgeLabelColorEl,
  setEdgeLabelOutlineSizeEl,
  setEdgeLabelOutlineColorEl,
  setWeightsEl,
  setWeightSizeEl,
  setWeightColorEl,
  setWeightOutlineSizeEl,
  setWeightOutlineColorEl,
  colorResetEls,
  setPresetEl,
  setLightEl,
  setBloomEl,
  setBgModeEl,
  setBgGradientEl,
  setBgColor1El,
  setBgColor2El,
  setNodeColorEl,
  setHyperStyleEl,
  setHyperOpacityEl,
  setThemeEl,
  setPhysicsEl,
  setCurveEl,
  setCurveBiEl,
  setContinuousEl,
} from "./dom.js";

function trapFocus(event, container) {
  const focusables = [...container.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'
  )].filter((el) => el.offsetParent !== null);
  if (!focusables.length) return false;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
    return true;
  }
  if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
    return true;
  }
  if (!container.contains(document.activeElement)) {
    event.preventDefault();
    first.focus();
    return true;
  }
  return false;
}

// -- Sidebar -------------------------------------------------------------

let sidebarTab = "inspector";
const TAB_BUTTONS = { inspector: tabInspector, graph: tabGraph, settings: tabSettings, help: tabHelp };
const TAB_PANELS = {
  inspector: panelInspector,
  graph: panelGraph,
  settings: panelSettings,
  help: panelHelp,
};

function setSidebarTab(name) {
  if (!TAB_BUTTONS[name]) name = "inspector";
  const prev = state.sidebarTab;
  sidebarTab = name;
  state.sidebarTab = name;
  if (prev === "graph" && name !== "graph") setGroupHover(null);
  for (const [key, btn] of Object.entries(TAB_BUTTONS)) {
    const active = key === name;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  }
  for (const [key, panel] of Object.entries(TAB_PANELS)) {
    panel.classList.toggle("hidden", key !== name);
  }
  if (name === "inspector") renderInspector(true);
  else if (name === "graph") renderGraphPanel(true);
}

function setSidebarOpen(open) {
  const on = !!open;
  sidebarEl.classList.toggle("hidden", !on);
  document.body.classList.toggle("sidebar-open", on);
  btnSidebar.classList.toggle("active", on);
  btnSidebar.setAttribute("aria-pressed", String(on));
  if (on) setSidebarTab(sidebarTab);
}

function openSidebar(tab) {
  if (tab) setSidebarTab(tab);
  setSidebarOpen(true);
}

function closeSidebar() {
  setSidebarOpen(false);
}

// In 3D, right-click pans the camera. If the cursor moved, it was a drag, not a click:
// in that case we don't open the context menu.
const RMB_DRAG_THRESHOLD = 5;
let rmbStart = null;
let rmbMoved = false;

function resetRmbTracking() {
  rmbStart = null;
  rmbMoved = false;
}

function endNodeDrag() {
  if (state.mode3d) {
    const c3 = graph3El.querySelector("canvas");
    if (c3) c3.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 0 }));
  } else {
    const c2 = graph2El.querySelector("canvas");
    if (c2) c2.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, view: window }));
  }
}

function onGraphPointerDown(ev) {
  if (ev.button === 2) {
    rmbStart = { x: ev.clientX, y: ev.clientY };
    rmbMoved = false;
  }
  if (ev.button !== 2 || !state.dragNode) return;
  ev.preventDefault();
  ev.stopPropagation();
  state.pinOnDragEnd = state.dragNode;
  state.pinRmbGuard = true;
  state.suppressNodeClick = true;
  setTimeout(() => {
    state.suppressNodeClick = false;
  }, 2500);
  pinNode(state.dragNode);
  applySelectionVisuals();
  redraw2d();
  toast(`Node "${displayLabel(state.dragNode)}" frozen`);
  endNodeDrag();
}

function onGraphPointerUp(ev) {
  if (ev.button !== 2 || !state.pinRmbGuard) return;
  ev.preventDefault();
  ev.stopPropagation();
  state.pinRmbGuard = false;
}

function bridgePointerCancel() {
  const canvas = graph3El.querySelector("canvas");
  if (!canvas) return;
  canvas.addEventListener(
    "pointercancel",
    (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      canvas.dispatchEvent(
        new PointerEvent("pointerup", {
          bubbles: true,
          button: ev.button,
          pointerType: ev.pointerType,
          pointerId: ev.pointerId,
          clientX: ev.clientX,
          clientY: ev.clientY,
        })
      );
    },
    true
  );
}

bindActivate(btnMode, toggleMode);
bindActivate(btnViewMode, toggleViewMode);
bindActivate(btnShake, shake);
bindActivate(btnLayout, () => {
  exportMenu.classList.add("hidden");
  layoutMenu.classList.toggle("hidden");
});
layoutMenu.querySelectorAll("button[data-layout]").forEach((b) =>
  bindActivate(b, () => {
    layoutMenu.classList.add("hidden");
    applyLayout(b.dataset.layout, { onlySelected: !!layoutOnlySelected.checked });
  })
);
bindActivate(btnSavePos, () => {
  layoutMenu.classList.add("hidden");
  savePositionsToCode();
});
bindActivate(btnClearPos, () => {
  layoutMenu.classList.add("hidden");
  clearPositions({ onlySelected: !!layoutOnlySelected.checked });
});
bindActivate(btnExport, () => {
  layoutMenu.classList.add("hidden");
  exportMenu.classList.toggle("hidden");
});
bindActivate(btnImport, () => {
  layoutMenu.classList.add("hidden");
  exportMenu.classList.add("hidden");
  importFile.click();
});
importFile.addEventListener("change", () => {
  const picked = (importFile.files && importFile.files[0]) || null;
  importFile.value = "";
  if (picked) importGraphFile(picked);
});
exportMenu.querySelectorAll("[data-export]").forEach((btn) =>
  bindActivate(btn, () => {
    exportMenu.classList.add("hidden");
    exportGraph(btn.dataset.export);
  })
);
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest(".menu-wrap")) {
    layoutMenu.classList.add("hidden");
    exportMenu.classList.add("hidden");
  }
  if (e.button === 2) {
    // Right-click did not start on the graph — don't carry tracking over from the previous gesture.
    if (!e.target.closest("#graph3d, #graph2d")) resetRmbTracking();
    return;
  }
  if (!contextMenu.classList.contains("hidden") && !e.target.closest("#context-menu")) closeContextMenu();
});
bindActivate(btnUndo, undo);
bindActivate(btnRedo, redo);

bindActivate(btnSidebar, () => setSidebarOpen(sidebarEl.classList.contains("hidden")));
bindActivate(sidebarClose, closeSidebar);

bindActivate(zoomInBtn, () => zoomBy(1.25));
bindActivate(zoomOutBtn, () => zoomBy(0.8));
bindActivate(zoomFitBtn, () => fitView());
bindActivate(zoomResetBtn, () => resetView());
bindActivate(emptyAdd, () => addNode());
bindActivate(groupLegendToggle, () => {
  const collapsed = groupLegend.classList.toggle("collapsed");
  groupLegendToggle.setAttribute("aria-expanded", String(!collapsed));
});
groupLegendList.addEventListener("pointerover", (e) => {
  const row = e.target.closest("[data-legend-group]");
  if (row) setGroupHover(row.dataset.legendGroup);
});
groupLegendList.addEventListener("pointerout", (e) => {
  const row = e.target.closest("[data-legend-group]");
  if (row && !(e.relatedTarget instanceof Node && row.contains(e.relatedTarget))) setGroupHover(null);
});
groupLegendList.addEventListener("pointerleave", () => setGroupHover(null));
groupLegendList.addEventListener("click", (e) => {
  const moveBtn = e.target.closest("[data-group-move]");
  if (moveBtn) {
    const visible = [...groupLegendList.querySelectorAll("[data-legend-group]")].map(
      (row) => row.dataset.legendGroup
    );
    moveGroup(moveBtn.dataset.groupMoveName, Number(moveBtn.dataset.groupMove), visible);
    return;
  }
  if (e.target.closest("[data-legend-color]")) return;
  const row = e.target.closest("[data-legend-group]");
  if (row) fitGroup(row.dataset.legendGroup);
});
groupLegendList.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const row = e.target.closest("[data-legend-group]");
  if (!row || e.target.closest("input, button")) return;
  e.preventDefault();
  fitGroup(row.dataset.legendGroup);
});
groupLegendList.addEventListener("input", (e) => {
  const input = e.target.closest("[data-legend-color]");
  if (!input) return;
  const groupColors = { ...(state.settings.groupColors || {}), [input.dataset.legendColor]: input.value };
  applySettings({ groupColors });
});
groupLegendList.addEventListener("change", (e) => {
  const input = e.target.closest("[data-legend-color]");
  if (!input) return;
  const groupColors = { ...(state.settings.groupColors || {}), [input.dataset.legendColor]: input.value };
  applySettings({ groupColors });
  // Blur the picker: while it sits inside the legend, renderGroupLegend
  // deliberately doesn't rebuild rows and doesn't close the native picker.
  input.blur();
  updateStatus();
  renderGraphPanel(true);
});
bindActivate(tabInspector, () => setSidebarTab("inspector"));
bindActivate(tabGraph, () => setSidebarTab("graph"));
bindActivate(tabSettings, () => setSidebarTab("settings"));
bindActivate(tabHelp, () => setSidebarTab("help"));

bindActivate(ctxAdd, () => runContextAction("add"));
bindActivate(ctxEdge, () => runContextAction("edge"));
bindActivate(ctxLoop, () => runContextAction("loop"));
bindActivate(ctxFreeze, () => runContextAction("freeze"));
bindActivate(ctxEdgeDir, () => runContextAction("edge-dir"));
bindActivate(ctxEdgeBi, () => runContextAction("edge-bi"));
bindActivate(ctxEdgeUndir, () => runContextAction("edge-undir"));
bindActivate(ctxHyper, () => runContextAction("hyper"));
bindActivate(ctxDelEdges, () => runContextAction("del-edges"));
bindActivate(ctxClique, () => runContextAction("clique"));
bindActivate(ctxStar, () => runContextAction("star"));
bindActivate(ctxCycle, () => runContextAction("cycle"));
bindActivate(ctxChain, () => runContextAction("chain"));
bindActivate(ctxDel, () => runContextAction("delete"));
bindInspector();
bindGraphPanel();
bindEdgeDialog();
bindSelectionBox();

bindActivate(settingsReset, () => applySettings({ ...DEFAULT_SETTINGS }));
setChargeEl.addEventListener("input", () => previewSettings({ charge: Number(setChargeEl.value) }));
setChargeEl.addEventListener("change", () => commitSettings({ charge: Number(setChargeEl.value) }));
setLinkEl.addEventListener("input", () => previewSettings({ linkDistance: Number(setLinkEl.value) }));
setLinkEl.addEventListener("change", () => commitSettings({ linkDistance: Number(setLinkEl.value) }));
setGravEl.addEventListener("input", () => previewSettings({ gravity: Number(setGravEl.value) }));
setGravEl.addEventListener("change", () => commitSettings({ gravity: Number(setGravEl.value) }));
setSizeEl.addEventListener("input", () => previewSettings({ nodeSize: Number(setSizeEl.value) }));
setSizeEl.addEventListener("change", () => commitSettings({ nodeSize: Number(setSizeEl.value) }));
bindCheckbox(setSizeDegreeEl, (v) => applySettings({ sizeByDegree: v }));
setEdgeWidthEl.addEventListener("input", () => previewSettings({ edgeWidth: Number(setEdgeWidthEl.value) }));
setEdgeWidthEl.addEventListener("change", () => commitSettings({ edgeWidth: Number(setEdgeWidthEl.value) }));
bindCheckbox(setWidthByWeightEl, (v) => applySettings({ widthByWeight: v }));
bindCheckbox(setLabelsEl, (v) => applySettings({ showLabels: v }));
setNodeLabelSizeEl.addEventListener("input", () => previewSettings({ nodeLabelSize: Number(setNodeLabelSizeEl.value) }));
setNodeLabelSizeEl.addEventListener("change", () => commitSettings({ nodeLabelSize: Number(setNodeLabelSizeEl.value) }));
setNodeLabelColorEl.addEventListener("input", () => applySettings({ nodeLabelColor: setNodeLabelColorEl.value }));
setNodeLabelOutlineSizeEl.addEventListener("input", () => previewSettings({ nodeLabelOutlineSize: Number(setNodeLabelOutlineSizeEl.value) }));
setNodeLabelOutlineSizeEl.addEventListener("change", () => commitSettings({ nodeLabelOutlineSize: Number(setNodeLabelOutlineSizeEl.value) }));
setNodeLabelOutlineColorEl.addEventListener("input", () => applySettings({ nodeLabelOutlineColor: setNodeLabelOutlineColorEl.value }));
bindCheckbox(setShowNodesEl, (v) => applySettings({ showNodes: v }));
bindCheckbox(setShowEdgesEl, (v) => applySettings({ showEdges: v }));
bindCheckbox(setShowGroupsEl, (v) => applySettings({ showGroupsInHyper: v }));
setGroupPaletteEl.addEventListener("input", (e) => {
  const input = e.target.closest("[data-palette-index]");
  if (!input) return;
  const palette = [...(state.settings.groupPalette || [])];
  palette[Number(input.dataset.paletteIndex)] = input.value;
  applySettings({ groupPalette: palette });
});
bindCheckbox(setEdgeLabelsEl, (v) => applySettings({ showEdgeLabels: v }));
setEdgeLabelSizeEl.addEventListener("input", () => previewSettings({ edgeLabelSize: Number(setEdgeLabelSizeEl.value) }));
setEdgeLabelSizeEl.addEventListener("change", () => commitSettings({ edgeLabelSize: Number(setEdgeLabelSizeEl.value) }));
setEdgeLabelColorEl.addEventListener("input", () => applySettings({ edgeLabelColor: setEdgeLabelColorEl.value }));
setEdgeLabelOutlineSizeEl.addEventListener("input", () => previewSettings({ edgeLabelOutlineSize: Number(setEdgeLabelOutlineSizeEl.value) }));
setEdgeLabelOutlineSizeEl.addEventListener("change", () => commitSettings({ edgeLabelOutlineSize: Number(setEdgeLabelOutlineSizeEl.value) }));
setEdgeLabelOutlineColorEl.addEventListener("input", () => applySettings({ edgeLabelOutlineColor: setEdgeLabelOutlineColorEl.value }));
bindCheckbox(setWeightsEl, (v) => applySettings({ showWeights: v }));
setWeightSizeEl.addEventListener("input", () => previewSettings({ weightLabelSize: Number(setWeightSizeEl.value) }));
setWeightSizeEl.addEventListener("change", () => commitSettings({ weightLabelSize: Number(setWeightSizeEl.value) }));
setWeightColorEl.addEventListener("input", () => applySettings({ weightLabelColor: setWeightColorEl.value }));
setWeightOutlineSizeEl.addEventListener("input", () => previewSettings({ weightLabelOutlineSize: Number(setWeightOutlineSizeEl.value) }));
setWeightOutlineSizeEl.addEventListener("change", () => commitSettings({ weightLabelOutlineSize: Number(setWeightOutlineSizeEl.value) }));
setWeightOutlineColorEl.addEventListener("input", () => applySettings({ weightLabelOutlineColor: setWeightOutlineColorEl.value }));
function presetFor(light, bloom) {
  return light !== false && bloom !== false ? "beauty" : "simple";
}

setPresetEl.addEventListener("change", () => {
  const preset = setPresetEl.value === "beauty" ? "beauty" : "simple";
  const on = preset === "beauty";
  applySettings({ preset, light: on, bloom: on });
});
bindCheckbox(setLightEl, (v) =>
  applySettings({ light: v, preset: presetFor(v, state.settings.bloom !== false) })
);
bindCheckbox(setBloomEl, (v) =>
  applySettings({ bloom: v, preset: presetFor(state.settings.light !== false, v) })
);
for (const el of colorResetEls) {
  bindActivate(el, () => applySettings({ [el.dataset.colorReset]: "" }));
}
setBgModeEl.addEventListener("change", () => applySettings({ bgMode: setBgModeEl.value }));
setBgGradientEl.addEventListener("change", () => applySettings({ bgGradient: setBgGradientEl.value }));
setBgColor1El.addEventListener("input", () => applySettings({ bgColor1: setBgColor1El.value }));
setBgColor2El.addEventListener("input", () => applySettings({ bgColor2: setBgColor2El.value }));
setNodeColorEl.addEventListener("input", () => applySettings({ nodeColor: setNodeColorEl.value }));
setHyperStyleEl.addEventListener("change", () => applySettings({ hyperStyle: setHyperStyleEl.value }));
setHyperOpacityEl.addEventListener("input", () => previewSettings({ hyperOpacity: Number(setHyperOpacityEl.value) }));
setHyperOpacityEl.addEventListener("change", () => commitSettings({ hyperOpacity: Number(setHyperOpacityEl.value) }));
setThemeEl.addEventListener("change", () => applySettings({ theme: setThemeEl.value }));
bindCheckbox(setPhysicsEl, (v) => applySettings({ physics: v }));
bindCheckbox(setCurveEl, (v) => applySettings({ curveLinks: v }));
bindCheckbox(setCurveBiEl, (v) => applySettings({ curveBidirectional: v }));
bindCheckbox(setContinuousEl, (v) => applySettings({ continuousPhysics: v }));

function isTypingTarget(el) {
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

// e.code is the physical key, so keyboard shortcuts also work with a non-Latin
// layout (e.key would be the localized letter there). We keep e.key as a fallback.
function keyCode(e) {
  return e.code || e.key;
}

window.addEventListener("pointermove", (e) => {
  state.pointer = { x: e.clientX, y: e.clientY };
  if (!rmbStart || rmbMoved || !(e.buttons & 2)) return;
  if (Math.hypot(e.clientX - rmbStart.x, e.clientY - rmbStart.y) <= RMB_DRAG_THRESHOLD) return;
  rmbMoved = true;
  // On some platforms contextmenu opens already on mousedown:
  // if the menu is already visible, the start of a pan closes it.
  if (isContextMenuOpen()) closeContextMenu();
});

document.addEventListener("contextmenu", (e) => {
  if (!e.target.closest("#graph3d, #graph2d")) return;
  e.preventDefault();
  state.pointer = { x: e.clientX, y: e.clientY };
  // Right-click was dragged — that was a camera pan, not a click.
  const wasPan = rmbMoved;
  rmbMoved = false;
  if (wasPan) {
    // The library may have opened a node/edge menu on release.
    if (isContextMenuOpen()) closeContextMenu();
    return;
  }
  // The library may have already opened a node/edge menu — don't override it.
  if (isContextMenuOpen()) {
    if (performance.now() - state.contextOpenedAt < 1000) return;
    closeContextMenu();
  }
  openContextMenu({ type: "background" }, e.clientX, e.clientY);
});

window.addEventListener("blur", () => {
  closeContextMenu();
  resetRmbTracking();
});

window.addEventListener("keydown", (e) => {
  if (!modal.classList.contains("hidden")) {
    if (e.key === "Tab") trapFocus(e, modal);
    return;
  }
  if (!edgeModal.classList.contains("hidden")) {
    if (e.key === "Tab") trapFocus(e, edgeModal);
    return;
  }
  const typing = isTypingTarget(document.activeElement);
  const code = keyCode(e);
  const ctrl = e.ctrlKey || e.metaKey;

  if (isContextMenuOpen()) {
    if (e.key === "Escape") {
      closeContextMenu();
      e.preventDefault();
      return;
    }
  }

  if (typing) return;

  if (e.key === "Delete" || e.key === "Backspace") {
    deleteSelection();
    e.preventDefault();
    return;
  }
  if ((code === "Escape" || e.key === "Escape") && !ctrl) {
    if (isContextMenuOpen()) closeContextMenu();
    else if (!layoutMenu.classList.contains("hidden")) layoutMenu.classList.add("hidden");
    else if (!exportMenu.classList.contains("hidden")) exportMenu.classList.add("hidden");
    else clearSelection();
    e.preventDefault();
    return;
  }
  if (ctrl && code === "KeyA") {
    e.preventDefault();
    selectAllNodes();
    return;
  }
  if (ctrl && code === "KeyZ") {
    e.preventDefault();
    if (e.shiftKey) redo();
    else undo();
    return;
  }
  if (ctrl && code === "KeyY") {
    e.preventDefault();
    redo();
    return;
  }
  if (ctrl || e.altKey) return;
  if (code === "KeyA") {
    e.preventDefault();
    if (isContextMenuOpen()) closeContextMenu();
    addNode();
  } else if (code === "KeyE") {
    e.preventDefault();
    if (isContextMenuOpen()) closeContextMenu();
    openEdgeDialog({ ids: [...state.selNodes] });
  } else if (code === "KeyF") {
    e.preventDefault();
    if (isContextMenuOpen()) closeContextMenu();
    togglePinSelection();
  }
});

loadState();
// Start in 2D; the mode button switches to 3D.
syncSettingsUi();
setSidebarTab("inspector");
setSidebarOpen(true);
if (!window.THREE || !window.ForceGraph3D || !window.ForceGraph) {
  const el = document.getElementById("status");
  if (el) el.textContent = "Failed to load local 3D libraries (/static/vendor/) — please reinstall GraphEye.";
  toast("Failed to load 3D libraries");
  throw new Error("Vendor libs missing: THREE/ForceGraph3D/ForceGraph");
}
init3d(graph3El);
init2d(graph2El);
initCollide();
const handlers = buildHandlers();
setUp3d(handlers);
setUp2d(handlers);
// Initial mode is 2D: the 3D view stays paused until toggled.
initMode();
setPhysicsForces(state.settings.physics);
applyContinuousPhysics();
applyTheme(get3d());
applyCurve();
bindAlphaKill(graph3El.querySelector("canvas"), get3d());
bindAlphaKill(graph2El.querySelector("canvas"), get2d());
graph3El.addEventListener("pointerdown", onGraphPointerDown, true);
graph2El.addEventListener("pointerdown", onGraphPointerDown, true);
graph3El.addEventListener("pointerup", onGraphPointerUp, true);
graph2El.addEventListener("pointerup", onGraphPointerUp, true);
graph3El.addEventListener("mousedown", onGraphPointerDown, true);
graph2El.addEventListener("mousedown", onGraphPointerDown, true);
graph3El.addEventListener("mouseup", onGraphPointerUp, true);
graph2El.addEventListener("mouseup", onGraphPointerUp, true);
bridgePointerCancel();
refresh().catch((e) => {
  console.error("initial refresh failed:", e);
  toast("Failed to load the graph — is the server running?");
});
connectEvents(refresh, shake);
setInterval(() => pollRevision(refresh), 3000);
setInterval(() => {
  if (!document.hidden) saveState();
}, 5000);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    setActive3d(false);
    setActive2d(false);
  } else {
    setActive3d(state.mode3d);
    setActive2d(!state.mode3d);
  }
});
window.addEventListener("beforeunload", saveState);
requestAnimationFrame(animTick);

window.__graphEye = {
  Graph3: get3d(),
  Graph2: get2d(),
  getData: () => state.data,
  getView3d: () => state.view3d,
  getView2d: () => state.view2d,
  getSettings: () => state.settings,
  getSelection: () => ({ nodes: [...state.selNodes], link: state.selected, links: [...state.selLinks.values()] }),
  getDrag: () => state.dragNode && state.dragNode.id,
};
