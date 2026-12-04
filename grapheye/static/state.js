export const STATE_KEY = "grapheye.state.v1";

/** The color of nodes without a group comes from the theme; an empty setting = theme color. */
export const DEFAULT_NODE_COLORS = {
  dark: "#43f240",
  light: "#1219de",
};

export function defaultNodeColor(theme = state.settings.theme) {
  return DEFAULT_NODE_COLORS[theme] || DEFAULT_NODE_COLORS.dark;
}

export const DEFAULT_NODE_COLOR = DEFAULT_NODE_COLORS.dark;

/** Default palette: colors are distributed across groups deterministically.
 * A specific group can be overridden in the "Graph" tab. */
export const DEFAULT_GROUP_PALETTE = [
  "#7aa2f7",
  "#9ece6a",
  "#f7768e",
  "#e0af68",
  "#bb9af7",
  "#7dcfff",
  "#2ac3de",
  "#ff9e64",
];

/** Edge curvature is set in physics and repeated in the 2D hit test:
 * the Bezier control point must match the one force-graph draws. */
export const LINK_CURVE_2D = 0.2;
export const LINK_CURVE_3D = 0.18;

export const DEFAULT_SETTINGS = {
  // Repulsion in intuitive 0..100 units (0 — no force).
  charge: 45,
  linkDistance: 65,
  gravity: 1,
  nodeSize: 1,
  sizeByDegree: true,
  edgeWidth: 1,
  widthByWeight: true,
  showLabels: true,
  nodeLabelSize: 12,
  // Empty string — color/outline from the theme; hex — explicit setting.
  nodeLabelColor: "",
  nodeLabelOutlineSize: 1,
  nodeLabelOutlineColor: "",
  showNodes: true,
  showEdges: true,
  // Groups as areas in the "Hypergraph" view: off by default so
  // clusters aren't confused with real hyperedges.
  showGroupsInHyper: false,
  // Hyperedge area style in the "Hypergraph" view: "blob" (organic spot)
  // or "polygon" (filled polygon through member nodes).
  hyperStyle: "blob",
  // Overall opacity multiplier for hyperedge areas (0 — invisible, 1 — opaque fill).
  hyperOpacity: 0.3,
  // SPEC: edge labels are enabled by default.
  showEdgeLabels: true,
  edgeLabelSize: 10,
  edgeLabelColor: "",
  edgeLabelOutlineSize: 1,
  edgeLabelOutlineColor: "",
  showWeights: false,
  weightLabelSize: 6,
  weightLabelColor: "",
  weightLabelOutlineSize: 1,
  weightLabelOutlineColor: "",
  // Simple — no light or glow; Beauty enables both effects.
  preset: "simple",
  bloom: false,
  light: false,
  theme: "dark",
  physics: true,
  // Per SPEC: True for a directed graph, False for an undirected one.
  // The exact value is set from the first payload (applyServerData).
  curveLinks: false,
  // The user explicitly toggled "Curved edges": we don't change the choice
  // automatically when the graph's directedness changes.
  curveLinksUserSet: false,
  curveBidirectional: true,
  continuousPhysics: true,
  viewMode: "hyper",
  bgMode: "gradient",
  bgGradient: "radial",
  // Empty string — default background colors for the current theme.
  bgColor1: "",
  bgColor2: "",
  // Empty string — default node color for the current theme.
  nodeColor: "",
  // Default group colors: each group gets a color based on the hash of its name.
  groupPalette: [...DEFAULT_GROUP_PALETTE],
  // group -> hex: explicit color overrides in the "Graph" tab.
  groupColors: {},
  // Explicit group order in the legend, "Graph → Composition" and the "By group" layout.
  // Empty array — groups are sorted by name.
  groupOrder: [],
};

export const state = {
  data: { nodes: [], links: [], stats: { nodes: 0, edges: 0 } },
  view3d: { nodes: [], links: [] },
  view2d: { nodes: [], links: [] },
  // The editor starts in 2D; 3D is enabled by the mode button.
  mode3d: false,
  selected: null,
  selNodes: new Set(),
  // key -> {source, target}: we support selecting multiple edges.
  selLinks: new Map(),
  hovered: null,
  // {key, source, target} of the edge under the cursor (for dimming "everything but incident").
  hoveredLink: null,
  lastClick: { id: null, t: 0 },
  toastTimer: null,
  shakeTimer: null,
  dragNode: null,
  pinOnDragEnd: null,
  pinRmbGuard: false,
  suppressNodeClick: false,
  pointer: { x: 0, y: 0 },
  contextTarget: null,
  // Graph position under the cursor at the moment the context menu opened.
  contextPos: null,
  contextOpenedAt: 0,
  settings: { ...DEFAULT_SETTINGS },
  // The view has been shown at least once: we no longer reset the camera/zoom
  // when switching 2D↔3D, so the editor doesn't "teleport" the user.
  viewReady: { "3d": false, "2d": false },
  savedPos: { pos3d: new Map(), pos2d: new Map() },
  appliedRevision: null,
  graphStats: null,
  hoveredGroup: null,
  sidebarTab: "inspector",
  lastMutationAt: 0,
  directed: false,
  multigraph: false,
  sseConnected: false,
  linkCounts3: new Map(),
  linkCounts2: new Map(),
};

let lastSaved = "";
let saveTimer = null;

export function saveState() {
  try {
    // localStorage is isolated per origin (including port), but one origin may
    // show different graphs (server restart). Positions are best-effort by id:
    // applyCodePos (x/y/z from code) always takes priority over saved ones.
    // Size cap: we don't write large graphs in full, to avoid hitting the 5MB quota.
    const nodes3 = state.view3d.nodes;
    const nodes2 = state.view2d.nodes;
    if (nodes3.length + nodes2.length > 5000) return;
    const payload = JSON.stringify({
      settings: state.settings,
      pos3d: nodes3.filter((n) => n.x !== undefined).slice(0, 5000).map((n) => [n.id, n.x, n.y, n.z || 0]),
      pos2d: nodes2.filter((n) => n.x !== undefined).slice(0, 5000).map((n) => [n.id, n.x, n.y]),
    });
    if (payload === lastSaved) return;
    localStorage.setItem(STATE_KEY, payload);
    lastSaved = payload;
  } catch {
    // QuotaExceededError and private mode — skip silently.
  }
}

/** Save state after a pause: drag/layout/settings don't write on every tick. */
export function scheduleSave(delay = 700) {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveState, delay);
}

export function loadState() {
  try {
    const raw = localStorage.getItem(STATE_KEY);
    if (!raw) return;
    const s = JSON.parse(raw);
    if (s.settings) {
      state.settings = { ...DEFAULT_SETTINGS, ...s.settings };
      // Before the flag existed the old default was True: a saved False is an explicit choice.
      if (!Object.prototype.hasOwnProperty.call(s.settings, "curveLinksUserSet")) {
        state.settings.curveLinksUserSet = s.settings.curveLinks === false;
      }
      state.settings.curveLinksUserSet = !!state.settings.curveLinksUserSet;
      // Migrate the old negative charge (-200..0) to 0..100.
      if (Number(state.settings.charge) < 0) {
        state.settings.charge = Math.round(Math.min(100, Math.max(0, -Number(state.settings.charge) / 2)));
      }
      state.settings.charge = Math.min(100, Math.max(0, Number(state.settings.charge) || 0));
      // Group palette: 8 slots. We migrate the old palette key and replace
      // invalid colors with the defaults.
      const savedPalette = Array.isArray(state.settings.palette)
        ? state.settings.palette
        : state.settings.groupPalette;
      const paletteSource = Array.isArray(savedPalette) ? savedPalette : [];
      state.settings.groupPalette = DEFAULT_GROUP_PALETTE.map((fallback, i) => {
        const color = paletteSource[i];
        return typeof color === "string" && /^#[0-9a-f]{6}$/i.test(color)
          ? color.toLowerCase()
          : fallback;
      });
      delete state.settings.palette;
      // Empty string = current theme color; otherwise expect hex from the picker.
      if (
        typeof state.settings.nodeColor !== "string" ||
        (state.settings.nodeColor && !/^#[0-9a-f]{6}$/i.test(state.settings.nodeColor))
      ) {
        state.settings.nodeColor = "";
      }
      const groupColors = state.settings.groupColors;
      state.settings.groupColors = {};
      if (groupColors && typeof groupColors === "object" && !Array.isArray(groupColors)) {
        for (const [name, color] of Object.entries(groupColors)) {
          if (typeof color === "string" && /^#[0-9a-f]{6}$/i.test(color)) {
            state.settings.groupColors[name] = color;
          }
        }
      }
      // Group order: non-empty strings only, no duplicates. Group names
      // are stored as-is (internal spaces are significant).
      const groupOrder = state.settings.groupOrder;
      state.settings.groupOrder = Array.isArray(groupOrder)
        ? [...new Set(groupOrder.filter((name) => typeof name === "string" && name.trim()))]
        : [];
      // Empty string = color/outline from the theme; otherwise expect hex from the picker.
      for (const key of ["nodeLabelColor", "edgeLabelColor", "weightLabelColor", "nodeLabelOutlineColor", "edgeLabelOutlineColor", "weightLabelOutlineColor"]) {
        const value = state.settings[key];
        if (typeof value !== "string" || (value && !/^#[0-9a-f]{6}$/i.test(value))) {
          state.settings[key] = DEFAULT_SETTINGS[key];
        }
      }
      for (const key of ["nodeLabelOutlineSize", "edgeLabelOutlineSize", "weightLabelOutlineSize"]) {
        const value = Number(state.settings[key]);
        state.settings[key] = Number.isFinite(value) ? Math.min(12, Math.max(0, value)) : DEFAULT_SETTINGS[key];
      }
      // Old settings without a background: colors come from the current theme.
      if (typeof state.settings.bgColor1 !== "string") state.settings.bgColor1 = "";
      if (typeof state.settings.bgColor2 !== "string") state.settings.bgColor2 = "";
      if (!state.settings.bgMode) state.settings.bgMode = DEFAULT_SETTINGS.bgMode;
      if (!state.settings.bgGradient) state.settings.bgGradient = DEFAULT_SETTINGS.bgGradient;
      // The old version didn't store the preset: restore it from light/glow.
      if (state.settings.preset !== "simple" && state.settings.preset !== "beauty") {
        state.settings.preset =
          state.settings.light !== false && state.settings.bloom !== false ? "beauty" : "simple";
      }
      // Hyperedge area style: only "blob" and "polygon" are valid.
      if (state.settings.hyperStyle !== "polygon" && state.settings.hyperStyle !== "blob") {
        state.settings.hyperStyle = DEFAULT_SETTINGS.hyperStyle;
      }
      // Hyperedge area opacity: clamp to 0..1, fall back to the default.
      const hyperOpacity = Number(state.settings.hyperOpacity);
      state.settings.hyperOpacity = Number.isFinite(hyperOpacity)
        ? Math.min(1, Math.max(0, hyperOpacity))
        : DEFAULT_SETTINGS.hyperOpacity;
    }
    if (Array.isArray(s.pos3d)) state.savedPos.pos3d = new Map(s.pos3d);
    if (Array.isArray(s.pos2d)) state.savedPos.pos2d = new Map(s.pos2d);
  } catch {}
}
