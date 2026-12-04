import { state, DEFAULT_GROUP_PALETTE, defaultNodeColor } from "./state.js";
import { collectGroups, hyperAreaOpacity } from "./viewcommon.js";
import { THEMES, bgColors, labelColor, labelOutlineColor, labelOutlineSize } from "./theme.js";
import { validColor, toHex, bindActivate, esc, displayLabel, groupComparator } from "./utils.js";
import {
  toastEl,
  statusEl,
  emptyState,
  groupLegend,
  groupLegendCount,
  groupLegendList,
  btnMode,
  btnViewMode,
  btnUndo,
  btnRedo,
  modal,
  modalTitle,
  modalInput,
  modalOk,
  modalCancel,
  modalColorRow,
  modalColor,
  modalColorClear,
  setChargeEl,
  setChargeV,
  setLinkEl,
  setLinkV,
  setGravEl,
  setGravV,
  setSizeEl,
  setSizeV,
  setSizeDegreeEl,
  setEdgeWidthEl,
  setEdgeWidthV,
  setWidthByWeightEl,
  setLabelsEl,
  setNodeLabelSizeEl,
  setNodeLabelSizeV,
  setNodeLabelColorEl,
  setNodeLabelOutlineSizeEl,
  setNodeLabelOutlineSizeV,
  setNodeLabelOutlineColorEl,
  setShowNodesEl,
  setShowEdgesEl,
  setShowGroupsEl,
  setGroupPaletteEl,
  setEdgeLabelsEl,
  setEdgeLabelSizeEl,
  setEdgeLabelSizeV,
  setEdgeLabelColorEl,
  setEdgeLabelOutlineSizeEl,
  setEdgeLabelOutlineSizeV,
  setEdgeLabelOutlineColorEl,
  setWeightsEl,
  setWeightSizeEl,
  setWeightSizeV,
  setWeightColorEl,
  setWeightOutlineSizeEl,
  setWeightOutlineSizeV,
  setWeightOutlineColorEl,
  setPresetEl,
  setLightEl,
  setBloomEl,
  setBgModeEl,
  setBgGradientEl,
  setBgGradientRow,
  setBgColor1El,
  setBgColor2El,
  setNodeColorEl,
  setHyperStyleEl,
  setHyperOpacityEl,
  setHyperOpacityV,
  setThemeEl,
  setPhysicsEl,
  setCurveEl,
  setCurveBiEl,
  setCurveBiRow,
  setContinuousEl,
} from "./dom.js";

export function toast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.add("show");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2600);
}

/** Fills the range track up to the current value (CSS variable --range-fill). */
function paintRange(el) {
  const min = Number(el.min) || 0;
  const max = Number(el.max);
  if (!Number.isFinite(max) || max <= min) return;
  const value = Number(el.value);
  const pct = Math.min(100, Math.max(0, ((value - min) / (max - min)) * 100));
  el.style.setProperty("--range-fill", `${pct}%`);
}

function paintRanges() {
  document.querySelectorAll('.settings-row input[type="range"]').forEach(paintRange);
}

document.querySelectorAll('.settings-row input[type="range"]').forEach((el) => {
  paintRange(el);
  el.addEventListener("input", () => paintRange(el));
});

let activeFinish = null;

export function ask(title, placeholder, initial) {
  if (activeFinish) activeFinish(null);
  return new Promise((resolve) => {
    const returnFocus = document.activeElement;
    modalTitle.textContent = title;
    modalInput.placeholder = placeholder;
    modalInput.value = initial;
    modalColorRow.classList.add("hidden");
    modal.classList.remove("hidden");
    modalInput.focus();
    modalInput.select();
    let done = false;
    const finish = (val) => {
      if (done) return;
      done = true;
      if (activeFinish === finish) activeFinish = null;
      modal.classList.add("hidden");
      modalInput.blur();
      // Restore focus after keyup: otherwise the Enter that closed the modal
      // activates the newly focused button and opens it again.
      const target = returnFocus;
      setTimeout(() => {
        if (target && target.isConnected) target.focus();
      }, 50);
      resolve(val);
    };
    activeFinish = finish;
    bindActivate(modalOk, () => finish(modalInput.value.trim() || null));
    bindActivate(modalCancel, () => finish(null));
    modalInput.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        e.stopPropagation();
        finish(modalInput.value.trim() || null);
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        finish(null);
      }
    };
  });
}

export function askEdit(initialLabel, currentColor) {
  if (activeFinish) activeFinish(null);
  return new Promise((resolve) => {
    const returnFocus = document.activeElement;
    modalTitle.textContent = "Edit node";
    modalInput.placeholder = "Node name";
    modalInput.value = initialLabel;
    modalColor.value = validColor(currentColor) ? toHex(currentColor) || "#7aa2f7" : "#7aa2f7";
    modalColor.disabled = false;
    let colorChanged = false;
    let colorCleared = false;
    modalColor.oninput = () => {
      colorChanged = true;
      colorCleared = false;
    };
    bindActivate(modalColorClear, () => {
      colorCleared = !colorCleared;
      colorChanged = false;
      modalColor.disabled = colorCleared;
    });
    modalColorRow.classList.remove("hidden");
    modal.classList.remove("hidden");
    modalInput.focus();
    modalInput.select();
    let done = false;
    const finish = (val) => {
      if (done) return;
      done = true;
      if (activeFinish === finish) activeFinish = null;
      modalColorRow.classList.add("hidden");
      modal.classList.add("hidden");
      modalInput.blur();
      const target = returnFocus;
      setTimeout(() => {
        if (target && target.isConnected) target.focus();
      }, 50);
      resolve(val);
    };
    activeFinish = finish;
    const value = () => ({
      label: modalInput.value.trim() || null,
      color: colorCleared ? "" : colorChanged ? modalColor.value : null,
    });
    bindActivate(modalOk, () => finish(value()));
    bindActivate(modalCancel, () => finish(null));
    modalInput.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        e.stopPropagation();
        finish(value());
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        finish(null);
      }
    };
  });
}

let lastLegendKey = "";

function renderGroupLegend(groups) {
  if (!groupLegend) return;
  const compare = groupComparator();
  const sorted = [...groups].sort((a, b) => compare(a.group, b.group));
  const key = sorted.map((g) => `${g.group}\u0000${g.color}\u0000${g.members.length}`).join("\u0001");
  groupLegend.classList.toggle("hidden", sorted.length === 0);
  groupLegendCount.textContent = String(sorted.length);
  if (key === lastLegendKey) return;
  // While the native color picker is open, don't rebuild rows: otherwise the input
  // disappears from the DOM and the picker closes on the first input event.
  const active = document.activeElement;
  if (active && active.matches('input[type="color"]') && groupLegendList.contains(active)) {
    return;
  }
  lastLegendKey = key;
  groupLegendList.innerHTML = sorted
    .map(
      (g, i) =>
        `<div class="legend-row" data-legend-group="${esc(g.group)}" role="button" tabindex="0" title="Click — fit group ${esc(g.group)} to the screen"><input type="color" class="legend-color" data-legend-color="${esc(g.group)}" value="${esc(g.color)}" title="Color of group ${esc(g.group)}" aria-label="Color of group ${esc(g.group)}"><span class="legend-name">${esc(g.group)}</span><span class="legend-count">${g.members.length}</span><span class="legend-move"><button type="button" class="legend-move-btn" data-group-move="-1" data-group-move-name="${esc(g.group)}" title="Move group up" aria-label="Move group ${esc(g.group)} up"${i === 0 ? " disabled" : ""}>↑</button><button type="button" class="legend-move-btn" data-group-move="1" data-group-move-name="${esc(g.group)}" title="Move group down" aria-label="Move group ${esc(g.group)} down"${i === sorted.length - 1 ? " disabled" : ""}>↓</button></span></div>`
    )
    .join("");
}

export function updateStatus() {
  const hyperCount = state.data.nodes.filter((n) => n.hyper).length;
  const groups = collectGroups(state.data);
  let hint = "";
  if (state.selNodes.size === 1) {
    const n = state.data.nodes.find((x) => x.id === state.selNodes.values().next().value);
    hint = n ? `selected "${esc(displayLabel(n))}" — parameters in the Inspector` : "";
  } else if (state.selNodes.size > 1) {
    hint = `${state.selNodes.size} nodes selected — RMB: actions, F: freeze`;
  } else if (state.selLinks.size === 1) {
    hint = "edge selected — RMB: actions, Delete: delete";
  } else if (state.selLinks.size > 1) {
    hint = `${state.selLinks.size} edges selected — Delete: delete`;
  }
  if (!state.data.nodes.length) hint = "";
  const chips = [
    `<span class="status-chip status-chip--nodes">Nodes: <b>${state.data.stats.nodes}</b></span>`,
    `<span class="status-chip status-chip--edges">Edges: <b>${state.data.stats.edges}</b></span>`,
  ];
  if (hyperCount) chips.push(`<span class="status-chip status-chip--hyper">Hyperedges: <b>${hyperCount}</b></span>`);
  if (groups.length) chips.push(`<span class="status-chip status-chip--groups">Groups: <b>${groups.length}</b></span>`);
  statusEl.innerHTML = chips.join("") + (hint ? `<span class="status-hint">${hint}</span>` : "");
  emptyState.classList.toggle("hidden", state.data.nodes.length > 0);
  renderGroupLegend(groups);
  // The mode button shows the current view, not the action.
  btnMode.textContent = state.mode3d ? "3D" : "2D";
  btnMode.title = state.mode3d
    ? "Currently 3D. Click to switch to 2D"
    : "Currently 2D. Click to switch to 3D";
  btnMode.classList.toggle("active", state.mode3d);
  const hyperView = state.settings.viewMode === "hyper";
  // The view button also shows the current choice.
  btnViewMode.textContent = hyperView ? "Hypergraph" : "Graph";
  btnViewMode.disabled = false;
  btnViewMode.title = hyperView
    ? "Currently: Hypergraph (membership spokes hidden, sets shown as areas). Click to return to the regular graph"
    : "Currently: Graph. Click to show as a hypergraph (membership spokes hidden, sets shown as areas)";
  btnViewMode.classList.toggle("active", hyperView);
  btnViewMode.setAttribute("aria-pressed", String(hyperView));
  btnUndo.disabled = !state.data.canUndo;
  btnRedo.disabled = !state.data.canRedo;
}

let groupPaletteSignature = "";
function syncGroupPaletteUi() {
  if (!setGroupPaletteEl) return;
  const palette =
    Array.isArray(state.settings.groupPalette) && state.settings.groupPalette.length
      ? state.settings.groupPalette
      : DEFAULT_GROUP_PALETTE;
  const sig = palette.join(",");
  if (sig === groupPaletteSignature) return;
  // While the native picker is open, don't rebuild the input: that would close it.
  const active = document.activeElement;
  if (active && setGroupPaletteEl.contains(active)) {
    groupPaletteSignature = sig;
    return;
  }
  groupPaletteSignature = sig;
  setGroupPaletteEl.innerHTML = palette
    .map(
      (color, i) =>
        `<input type="color" data-palette-index="${i}" value="${esc(color)}" aria-label="Color of group ${i + 1}">`
    )
    .join("");
}

export function syncSettingsUi() {
  setChargeEl.value = state.settings.charge;
  setChargeV.textContent = state.settings.charge;
  setLinkEl.value = state.settings.linkDistance;
  setLinkV.textContent = state.settings.linkDistance;
  setGravEl.value = state.settings.gravity;
  setGravV.textContent = state.settings.gravity.toFixed(2);
  setSizeEl.value = state.settings.nodeSize;
  setSizeV.textContent = state.settings.nodeSize.toFixed(1);
  setSizeDegreeEl.checked = state.settings.sizeByDegree !== false;
  setEdgeWidthEl.value = state.settings.edgeWidth;
  setEdgeWidthV.textContent = state.settings.edgeWidth.toFixed(1);
  setWidthByWeightEl.checked = state.settings.widthByWeight !== false;
  setLabelsEl.checked = state.settings.showLabels;
  setNodeLabelSizeEl.value = state.settings.nodeLabelSize;
  setNodeLabelSizeV.textContent = state.settings.nodeLabelSize;
  const theme = THEMES[state.settings.theme] || THEMES.dark;
  setNodeLabelColorEl.value = toHex(labelColor("node")) || theme.label;
  setNodeLabelOutlineSizeEl.value = labelOutlineSize("node");
  setNodeLabelOutlineSizeV.textContent = labelOutlineSize("node").toFixed(1);
  setNodeLabelOutlineColorEl.value = labelOutlineColor("node");
  setShowNodesEl.checked = state.settings.showNodes !== false;
  setShowEdgesEl.checked = state.settings.showEdges !== false;
  setShowGroupsEl.checked = !!state.settings.showGroupsInHyper;
  setEdgeLabelsEl.checked = state.settings.showEdgeLabels !== false;
  setEdgeLabelSizeEl.value = state.settings.edgeLabelSize;
  setEdgeLabelSizeV.textContent = state.settings.edgeLabelSize;
  setEdgeLabelColorEl.value = toHex(labelColor("edge")) || theme.label;
  setEdgeLabelOutlineSizeEl.value = labelOutlineSize("edge");
  setEdgeLabelOutlineSizeV.textContent = labelOutlineSize("edge").toFixed(1);
  setEdgeLabelOutlineColorEl.value = labelOutlineColor("edge");
  setWeightsEl.checked = !!state.settings.showWeights;
  setWeightSizeEl.value = state.settings.weightLabelSize;
  setWeightSizeV.textContent = state.settings.weightLabelSize;
  setWeightColorEl.value = toHex(labelColor("weight")) || theme.label;
  setWeightOutlineSizeEl.value = labelOutlineSize("weight");
  setWeightOutlineSizeV.textContent = labelOutlineSize("weight").toFixed(1);
  setWeightOutlineColorEl.value = labelOutlineColor("weight");
  setPresetEl.value =
    state.settings.preset === "beauty"
      ? "beauty"
      : state.settings.preset === "simple"
        ? "simple"
        : state.settings.light !== false && state.settings.bloom !== false
          ? "beauty"
          : "simple";
  setLightEl.checked = state.settings.light !== false;
  setBloomEl.checked = state.settings.bloom !== false;
  setBgModeEl.value = state.settings.bgMode || "gradient";
  setBgGradientEl.value = state.settings.bgGradient || "radial";
  setBgGradientRow.classList.toggle("hidden", (state.settings.bgMode || "gradient") !== "gradient");
  const bg = bgColors();
  setBgColor1El.value = bg.a;
  setBgColor2El.value = bg.b;
  setThemeEl.value = state.settings.theme;
  setPhysicsEl.checked = state.settings.physics;
  setCurveEl.checked = state.settings.curveLinks;
  setCurveBiEl.checked = !!state.settings.curveBidirectional;
  setCurveBiRow.classList.toggle("hidden", !state.settings.curveLinks);
  setCurveBiEl.disabled = !state.settings.curveLinks || !state.directed;
  setCurveBiEl.title = state.directed
    ? "Bend only u→v and v→u edge pairs"
    : "Only available for directed graphs";
  setContinuousEl.checked = state.settings.continuousPhysics;
  setNodeColorEl.value =
    (validColor(state.settings.nodeColor) && toHex(state.settings.nodeColor)) || defaultNodeColor();
  setHyperStyleEl.value = state.settings.hyperStyle === "polygon" ? "polygon" : "blob";
  setHyperOpacityEl.value = hyperAreaOpacity();
  setHyperOpacityV.textContent = hyperAreaOpacity();
  syncGroupPaletteUi();
  paintRanges();
}
