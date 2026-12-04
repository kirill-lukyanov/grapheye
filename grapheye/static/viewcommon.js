import { state, defaultNodeColor } from "./state.js";
import { esc, nid, linkKey, linkIdentity, edgeKeyOf, validColor, toHex, nodeColor, groupComparator, hexToRgb, hexToRgba, displayLabel } from "./utils.js";
import { THEMES, labelColor } from "./theme.js";

export function linkTooltip(l) {
  const source = l.source && typeof l.source === "object" ? displayLabel(l.source) : nid(l.source);
  const target = l.target && typeof l.target === "object" ? displayLabel(l.target) : nid(l.target);
  const attrs = l.attrs
    ? Object.entries(l.attrs)
        .map(([k, v]) => `<div class="tooltip-row">${esc(k)}: <b>${esc(v)}</b></div>`)
        .join("")
    : "";
  const kind = l.__isMembership ? '<div class="tooltip-row">hyperedge membership</div>' : "";
  const keyRow = state.multigraph ? `<div class="tooltip-row">key: <b>${esc(edgeKeyOf(l))}</b></div>` : "";
  return `<div class="tooltip"><div class="tooltip-title">${esc(source)} — ${esc(target)}</div>${keyRow}${attrs}${kind}</div>`;
}

export function nodeTooltip(n) {
  const attrs = n.attrs
    ? Object.entries(n.attrs)
        .filter(([k]) => k !== "hyperedge")
        .map(([k, v]) => `<div class="tooltip-row">${esc(k)}: <b>${esc(v)}</b></div>`)
        .join("")
    : "";
  const title = n.__isHyper ? `⟡ ${esc(displayLabel(n))}` : esc(displayLabel(n));
  const sub = n.__isHyper ? `<div class="tooltip-row">hyperedge · members: <b>${n.__memberCount || 0}</b></div>` : "";
  return `<div class="tooltip"><div class="tooltip-title">${title}</div>${attrs}${sub}<div class="tooltip-row">degree: <b>${n.degree}</b></div></div>`;
}

/** Is this a hyperedge node? The flag comes at the top level (payload.hyper),
 * duplicated in attrs.hyperedge for compatibility with GraphML files
 * (where boolean attributes may be the strings "true"/"1"). */
export function isHyperValue(v) {
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v === 1;
  if (typeof v === "string") return ["true", "1", "yes"].includes(v.trim().toLowerCase());
  return false;
}

export function isHyperNode(n) {
  if (!n) return false;
  if (n.hyper !== undefined) return !!n.hyper;
  return isHyperValue(n.attrs && n.attrs.hyperedge);
}

/** The "Hypergraph" view always uses area rendering: there is no separate
 * hub-vs-area toggle anymore (the Graph/Hypergraph toggle replaces it).
 * The area style (blob vs polygon) is set via settings.hyperStyle. */
export function isSpotMode() {
  return true;
}

/** Hyperedge area style: "blob" (organic spot) or "polygon" (filled polygon). */
export function hyperStyle() {
  return state.settings.hyperStyle === "polygon" ? "polygon" : "blob";
}

export function isPolygonMode() {
  return hyperStyle() === "polygon";
}

/** Overall opacity multiplier for hyperedge areas (0..1). */
export function hyperAreaOpacity() {
  const v = Number(state.settings.hyperOpacity);
  return Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 1;
}

/** Global "Hypergraph" view (otherwise the regular "Graph" view). */
export function isHyperView() {
  return state.settings.viewMode === "hyper";
}

/** Groups as automatic hyperedges: nodes with the same non-empty
 * group (hubs are excluded). By default only groups with 2+ members;
 * minMembers allows requesting single-member groups too. The order is set
 * by the groupOrder setting (see groupComparator). */
export function collectGroups(view, minMembers = 2) {
  const map = new Map();
  for (const n of view.nodes) {
    if (isHyperNode(n)) continue;
    const g = n.attrs && n.attrs.group;
    if (g === undefined || g === null || String(g).trim() === "") continue;
    const key = String(g);
    if (!map.has(key)) map.set(key, { group: key, members: [] });
    map.get(key).members.push(n);
  }
  const compare = groupComparator();
  return [...map.values()]
    .filter((e) => e.members.length >= minMembers)
    .sort((a, b) => compare(a.group, b.group))
    .map((e) => ({ ...e, color: nodeColor(e.group) }));
}

/** Whether the edge is hidden in the current mode. In the "Hypergraph" view
 * regular edges stay as regular lines; only membership spokes are hidden
 * (they are replaced by the blob). The "Show edges" setting hides all lines. */
export function isLinkHidden(l) {
  if (!l) return false;
  if (state.settings.showEdges === false) return true;
  if (state.settings.viewMode !== "hyper") return false;
  return !!l.__isMembership;
}

/** 3D line opacity with hidden edges always fully transparent.
 * Selected/hovered edges are opaque, dimmed ones are faint. */
export function linkOpacity3d(l) {
  if (isLinkHidden(l)) return 0;
  if (l.__selected || l.__hovered) return 1;
  if (l.__dim) return 0.08;
  return l.__opacity ?? 0.85;
}

/** Edge curvature: 0 — straight, 1 — curved. In "bidirectional only"
 * mode only u→v and v→u pairs are curved. For parallel edges
 * (MultiGraph) the curvature is set by a fan, otherwise they overlap and
 * look like a single edge. */
export function linkCurveK(l) {
  if (l.__fanCount > 1) return l.__fanK;
  if (!state.settings.curveLinks) return 0;
  // "Only bidirectional" matches directed u→v/v→u pairs only: in an undirected
  // graph no edge qualifies, so nothing bends (parallel edges still fan out).
  if (state.settings.curveBidirectional && (!state.directed || !l.__bidirected)) return 0;
  return 1;
}

/** Spread parallel edges as a fan around the chord. Indices are computed here
 * so 2D and 3D draw alike; the order comes from the payload (which is stable). */
export function assignParallelFan(view) {
  const groups = new Map();
  for (const l of view.links) {
    const s = String(nid(l.source));
    const t = String(nid(l.target));
    if (s === t) continue;
    const key = state.directed ? `${s}\u0000${t}` : s < t ? `${s}\u0000${t}` : `${t}\u0000${s}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(l);
  }
  for (const list of groups.values()) {
    const count = list.length;
    // In an undirected graph parallel links may be stored in opposite
    // directions (e.g. after a directed → undirected conversion): the same
    // fanK on opposite directions draws the same geometric curve, so the
    // lines would overlap and look like one. Order forward links first and
    // mirror reversed ones, so the geometric curves cover the full fan.
    let ordered = list;
    let flip = null;
    if (!state.directed && count > 1) {
      const fwd = [];
      const rev = [];
      for (const l of list) (String(nid(l.source)) < String(nid(l.target)) ? fwd : rev).push(l);
      if (rev.length) {
        ordered = [...fwd, ...rev];
        flip = (l) => String(nid(l.source)) > String(nid(l.target));
      }
    }
    ordered.forEach((l, index) => {
      l.__fanCount = count;
      l.__fanIndex = index;
      // The step is chosen so 2–5 parallel edges stay readable but the fan
      // does not fly too far from the straight line.
      const k = count > 1 ? (index - (count - 1) / 2) * 0.6 : 0;
      l.__fanK = flip && flip(l) ? -k : k;
    });
  }
}

/** Edge key for hover/selection: in a directed graph u→v and v→u are
 * different edges, in an undirected one they are the same; MultiGraph includes key. */
export function visualLinkKey(l) {
  return linkKey(l.source, l.target, state.directed, edgeKeyOf(l), state.multigraph);
}

/** Top direction of the loop fan (XY coordinates; -π/2 is up). */
export const LOOP_TOP = -Math.PI / 2;

/** Spread the loops of one node as a fan: each loop is a "petal" at its
 * own angle. Angles are computed here so 2D and 3D draw alike.
 * The order comes from the payload (which is stable), so the fan is not reshuffled
 * between redraws. */
export function assignLoopFan(view) {
  const loops = new Map();
  for (const l of view.links) {
    const s = String(nid(l.source));
    if (s !== String(nid(l.target))) continue;
    if (!loops.has(s)) loops.set(s, []);
    loops.get(s).push(l);
  }
  for (const list of loops.values()) {
    const n = list.length;
    // Up to 4 loops keep the fan above the node: the node label hangs below
    // and does not get in the way. Beyond that we spread them in a circle, otherwise the petals overlap.
    const upperStep = n > 1 ? 160 / (n - 1) : 0;
    const stepDeg = n > 1 && upperStep >= 44 ? Math.min(64, upperStep) : 360 / n;
    const step = (stepDeg * Math.PI) / 180;
    list.forEach((l, i) => {
      l.__loopIndex = i;
      l.__loopCount = n;
      l.__loopAngle = LOOP_TOP + (i - (n - 1) / 2) * step;
    });
  }
}

/** Loop geometry in graph coordinates: ring radius and the offset of its
 * center from the node. The ring goes inside the node (its lower part is hidden
 * under it), so the loop looks attached; multiple loops are spread
 * by the angles as a fan, a single one is a petal on top. */
export function loopGeometry(l, node) {
  const r = (node && node.__r) || 3.5;
  const angle = Number.isFinite(l.__loopAngle) ? l.__loopAngle : LOOP_TOP;
  const R = r * 0.62 + 2.6;
  // dist < r + R: the ring goes into the node by about a third of the radius.
  const dist = r + R * 0.5;
  return { R, angle, dx: Math.cos(angle) * dist, dy: Math.sin(angle) * dist };
}

/** Loop caption position — outside the ring in the direction of the petal. */
export function loopCaptionPos(l, g, cx, cy, size) {
  const angle = Number.isFinite(l.__loopAngle) ? l.__loopAngle : g.angle;
  const d = g.R + Math.max(4, (size || 10) * 0.7);
  return [cx + Math.cos(angle) * d, cy + Math.sin(angle) * d];
}

/** Node label: hyperedges get a ⟡ marker; an empty label → ID. */
export function hyperLabel(n) {
  return n.__isHyper ? `⟡ ${displayLabel(n)}` : displayLabel(n);
}

/** Collect the hyperedges of the view: for each hub its members
 * (non-hyper neighbors) and membership edges. Returns an array of
 * {hub, members, links}. */
export function collectHyperedges(view) {
  const byId = new Map(view.nodes.map((n) => [n.id, n]));
  const hubs = new Map();
  for (const n of view.nodes) {
    if (isHyperNode(n)) hubs.set(n.id, { hub: n, members: [], links: [] });
  }
  if (!hubs.size) return [];
  const seen = new Set();
  for (const l of view.links) {
    const s = nid(l.source);
    const t = nid(l.target);
    const hs = hubs.get(s);
    const ht = hubs.get(t);
    if (hs && !isHyperNode(byId.get(t))) {
      const m = byId.get(t);
      if (m && !seen.has(`${s}|${t}`)) {
        seen.add(`${s}|${t}`);
        hs.members.push(m);
        hs.links.push(l);
      }
    } else if (ht && !isHyperNode(byId.get(s))) {
      const m = byId.get(s);
      if (m && !seen.has(`${t}|${s}`)) {
        seen.add(`${t}|${s}`);
        ht.members.push(m);
        ht.links.push(l);
      }
    }
  }
  return [...hubs.values()];
}

/** Resolve hyperedge nesting: parent/children, subtree leaves,
 * depth and height. In a directed graph the parent is the source of a
 * hub→hub edge; in an undirected one the direction is not preserved, so
 * the parent is the hub added later (add_hyperedge creates a new hub
 * after its members). Cycles are cut off so the traversal does not loop forever. */
function collectHyperNesting(view) {
  const keyOf = (v) => String(nid(v));
  const byKey = new Map();
  const order = new Map();
  view.nodes.forEach((n, i) => {
    const key = String(n.id);
    if (!Number.isFinite(n.__order)) n.__order = i;
    byKey.set(key, n);
    // __order is fixed before the hub is sorted in buildView: it determines
    // the "later" parent in an undirected graph.
    order.set(key, n.__order);
  });
  const hubKeys = new Set();
  for (const [key, n] of byKey) if (isHyperNode(n)) hubKeys.add(key);

  const direct = new Map(); // hub -> Map<nodeKey, node>
  const addDirect = (hubKey, member) => {
    if (!direct.has(hubKey)) direct.set(hubKey, new Map());
    direct.get(hubKey).set(String(member.id), member);
  };
  const pairs = new Map(); // "a\0b" -> {a, b, dirs, undirected}
  for (const l of view.links) {
    l.__nestPair = null;
    l.__nestedParentKey = null;
  }
  for (const l of view.links) {
    const sk = keyOf(l.source);
    const tk = keyOf(l.target);
    if (sk === tk) continue;
    const sHub = hubKeys.has(sk);
    const tHub = hubKeys.has(tk);
    if (sHub && tHub) {
      const a = sk < tk ? sk : tk;
      const b = sk < tk ? tk : sk;
      const pk = `${a}\u0000${b}`;
      if (!pairs.has(pk)) pairs.set(pk, { a, b, dirs: new Set(), undirected: false });
      const pair = pairs.get(pk);
      if (state.directed) pair.dirs.add(`${sk}\u0000${tk}`);
      else pair.undirected = true;
      l.__nestPair = pk;
    } else if (sHub || tHub) {
      const hubKey = sHub ? sk : tk;
      const member = byKey.get(sHub ? tk : sk);
      if (member) addDirect(hubKey, member);
    }
  }

  const children = new Map(); // hub -> Map<childKey, hub>
  const parents = new Map(); // hub -> Set<parentKey>
  const addChild = (parentKey, childKey) => {
    const child = byKey.get(childKey);
    if (!child) return;
    if (!children.has(parentKey)) children.set(parentKey, new Map());
    children.get(parentKey).set(childKey, child);
    if (!parents.has(childKey)) parents.set(childKey, new Set());
    parents.get(childKey).add(parentKey);
    addDirect(parentKey, child);
  };
  const pairParent = new Map();
  for (const [pk, pair] of pairs) {
    let parentKey;
    let childKey;
    if (state.directed && !pair.undirected && pair.dirs.size === 1) {
      [parentKey, childKey] = [...pair.dirs][0].split("\u0000");
    } else {
      // Opposite arcs and an undirected graph: the later hub is the parent.
      const aOrder = order.get(pair.a) ?? -1;
      const bOrder = order.get(pair.b) ?? -1;
      if (aOrder === bOrder) continue;
      parentKey = aOrder > bOrder ? pair.a : pair.b;
      childKey = aOrder > bOrder ? pair.b : pair.a;
    }
    if (!parentKey || !childKey || parentKey === childKey) continue;
    pairParent.set(pk, parentKey);
    addChild(parentKey, childKey);
  }
  for (const l of view.links) {
    if (l.__nestPair) l.__nestedParentKey = pairParent.get(l.__nestPair) || null;
  }

  const effective = new Map(); // hub -> {leaves, height}
  const resolve = (hubKey, stack) => {
    if (effective.has(hubKey)) return effective.get(hubKey);
    if (stack.has(hubKey)) return { leaves: [], height: 0 };
    stack.add(hubKey);
    const leaves = [];
    const seen = new Set();
    const addLeaf = (node) => {
      const key = String(node.id);
      if (seen.has(key)) return;
      seen.add(key);
      leaves.push(node);
    };
    for (const member of (direct.get(hubKey) || new Map()).values()) {
      if (!hubKeys.has(String(member.id))) addLeaf(member);
    }
    let height = 0;
    for (const [childKey] of children.get(hubKey) || []) {
      const sub = resolve(childKey, stack);
      height = Math.max(height, sub.height + 1);
      for (const leaf of sub.leaves) addLeaf(leaf);
    }
    stack.delete(hubKey);
    const result = { leaves, height };
    effective.set(hubKey, result);
    return result;
  };
  for (const hubKey of hubKeys) resolve(hubKey, new Set());

  const depths = new Map();
  const depthOf = (hubKey, stack) => {
    if (depths.has(hubKey)) return depths.get(hubKey);
    if (stack.has(hubKey)) return 0;
    stack.add(hubKey);
    let depth = 0;
    for (const parentKey of parents.get(hubKey) || []) {
      depth = Math.max(depth, depthOf(parentKey, stack) + 1);
    }
    stack.delete(hubKey);
    depths.set(hubKey, depth);
    return depth;
  };
  for (const hubKey of hubKeys) depthOf(hubKey, new Set());

  return { byKey, hubKeys, direct, children, parents, effective, depths };
}

export function decorate(view) {
  assignLoopFan(view);
  assignParallelFan(view);
  const nesting = collectHyperNesting(view);
  const deg = new Map();
  const adj = new Map();
  // Map hub -> effective members (id) for hover highlighting.
  const hyperMembers = new Map();
  for (const l of view.links) {
    const s = nid(l.source);
    const t = nid(l.target);
    deg.set(s, (deg.get(s) || 0) + 1);
    deg.set(t, (deg.get(t) || 0) + 1);
    const sHyper = nesting.hubKeys.has(String(s));
    const tHyper = nesting.hubKeys.has(String(t));
    const nestedParent = l.__nestedParentKey || null;
    l.__isMembership = !!nestedParent || sHyper !== tHyper;
    l.__hyperId = nestedParent
      ? nesting.byKey.get(nestedParent)?.id ?? null
      : l.__isMembership
        ? sHyper
          ? s
          : t
        : null;
    if (state.hovered) {
      if (s !== t) {
        if (!adj.has(s)) adj.set(s, []);
        if (!adj.has(t)) adj.set(t, []);
        adj.get(s).push(t);
        adj.get(t).push(s);
      }
    }
  }
  // Effective members: leaves of all nested hyperedges.
  for (const hubKey of nesting.hubKeys) {
    const hub = nesting.byKey.get(hubKey);
    const eff = nesting.effective.get(hubKey);
    if (hub && eff) hyperMembers.set(hub.id, eff.leaves.map((m) => m.id));
  }
  const hoverSet = state.hovered ? new Set(adj.get(state.hovered) || []) : null;
  const hoverLink = state.hoveredLink;
  const hoverKey = hoverLink && hoverLink.key ? hoverLink.key : null;
  const hoverEnds = hoverKey ? new Set([String(hoverLink.source), String(hoverLink.target)]) : null;
  const byId = new Map(view.nodes.map((n) => [n.id, n]));
  if (hoverSet && state.hovered) {
    // Hovering a member highlights fellow members of the same hyperedges,
    // hovering a hub highlights all its members (members are already neighbors of the hub, but
    // fellow members have no edges between them — we add them explicitly).
    if (nesting.hubKeys.has(String(state.hovered))) {
      for (const m of hyperMembers.get(state.hovered) || []) hoverSet.add(m);
    } else {
      for (const [hub, members] of hyperMembers) {
        if (members.includes(state.hovered)) {
          hoverSet.add(hub);
          for (const m of members) hoverSet.add(m);
        }
      }
      // Fellow members by group (automatic hyperedges).
      const hoverNode = byId.get(state.hovered);
      const hg = hoverNode && hoverNode.attrs && hoverNode.attrs.group;
      if (hg !== undefined && hg !== null && String(hg).trim() !== "") {
        for (const n of view.nodes) {
          if (!isHyperNode(n) && n.attrs && String(n.attrs.group) === String(hg)) hoverSet.add(n.id);
        }
      }
    }
  }
  view.__hoverSet = hoverSet;
  const hoverGroup = state.hoveredGroup;
  const directedPairs = state.directed
    ? new Set(view.links.map((l) => `${nid(l.source)}\u0000${nid(l.target)}`))
    : null;
  const theme = THEMES[state.settings.theme] || THEMES.dark;
  for (const n of view.nodes) {
    const key = String(n.id);
    const c = n.attrs && n.attrs.color;
    const eff = nesting.effective.get(key);
    n.__isHyper = nesting.hubKeys.has(key);
    n.__color = validColor(c) ? toHex(c) || nodeColor(n.attrs && n.attrs.group) : nodeColor(n.attrs && n.attrs.group);
    // A hub does not scale with degree (= member count), otherwise
    // a large hyperedge turns into a giant diamond.
    const baseR = n.__isHyper
      ? 4.6
      : state.settings.sizeByDegree !== false
        ? Math.min(3.2 + Math.sqrt(deg.get(n.id) || 0) * 1.15, 9)
        : 5;
    const sizeK = Math.min(4, Math.max(0.3, Number(n.attrs && n.attrs.size) || 1));
    n.__sizeK = sizeK;
    n.__r = baseR * state.settings.nodeSize * sizeK;
    n.__memberCount = n.__isHyper && eff ? eff.leaves.length : 0;
    n.__members = n.__isHyper && eff ? eff.leaves : [];
    n.__nestDepth = n.__isHyper ? nesting.depths.get(key) || 0 : 0;
    n.__nestHeight = n.__isHyper && eff ? eff.height : 0;
    n.__hasNested = !!(n.__isHyper && nesting.children.get(key)?.size);
    // A nested child (a hyperedge inside another one): only the root of each
    // nesting tree raises its caption, otherwise stacked levels overlap.
    n.__nestedChild = !!(n.__isHyper && nesting.parents.get(key)?.size);
    n.__selected = state.selNodes.has(n.id);
    n.__dim = hoverGroup
      ? !(n.attrs && String(n.attrs.group) === hoverGroup)
      : hoverKey
        ? !hoverEnds.has(String(n.id))
        : !!(hoverSet && n.id !== state.hovered && !hoverSet.has(n.id));
    n.__labelColor = n.__selected ? theme.labelSel : labelColor("node");
  }
  // Outer blobs are drawn first, nested ones on top of them ("nesting doll").
  const hubs = [];
  const rest = [];
  for (const n of view.nodes) (n.__isHyper ? hubs : rest).push(n);
  if (hubs.length) {
    hubs.sort(
      (a, b) => a.__nestDepth - b.__nestDepth || a.__nestHeight - b.__nestHeight
    );
    view.nodes.splice(0, view.nodes.length, ...hubs, ...rest);
  }
  view.__groups = collectGroups(view);
  for (const l of view.links) {
    const src = byId.get(nid(l.source));
    const tgt = byId.get(nid(l.target));
    l.__srcRGB = src ? hexToRgb(src.__color) : hexToRgb(defaultNodeColor());
    l.__tgtRGB = tgt ? hexToRgb(tgt.__color) : l.__srcRGB;
    l.__tgtColor = tgt ? tgt.__color : null;
    l.__color = src ? hexToRgba(src.__color, 0.5) : theme.link;
    l.__dimColor = "rgba(" + l.__srcRGB.join(",") + ",0.07)";
    l.__dimArrowColor = "rgba(" + l.__srcRGB.join(",") + ",0.10)";
    l.__arrowColor = src ? src.__color : defaultNodeColor();
    const w = Number(l.attrs && l.attrs.weight) || 1;
    l.__weight = Math.min(5, Math.max(0.5, w));
    l.__widthK = Math.min(6, Math.max(0.2, Number(l.attrs && l.attrs.width) || 1));
    l.__opacity = Math.min(0.85 + (l.__weight - 1) * 0.1, 1);
    const key = visualLinkKey(l);
    l.__selKey = key;
    l.__selected = state.selLinks.has(key);
    l.__hovered = !!hoverKey && key === hoverKey;
    l.__bidirected = !!directedPairs && directedPairs.has(`${nid(l.target)}\u0000${nid(l.source)}`);
    l.__dim = hoverGroup
      ? !(
          (src && src.attrs && String(src.attrs.group) === hoverGroup) ||
          (tgt && tgt.attrs && String(tgt.attrs.group) === hoverGroup)
        )
      : hoverKey
        ? !l.__hovered
        : !!(hoverSet && nid(l.source) !== state.hovered && nid(l.target) !== state.hovered);
    // Keep the selected and hovered edge fully opaque (hidden edges stay invisible).
    if (l.__mat) {
      l.__mat.opacity = linkOpacity3d(l);
    }
  }
}

export function codePos(n) {
  const x = Number(n.attrs && n.attrs.x);
  const y = Number(n.attrs && n.attrs.y);
  if (!isFinite(x) || !isFinite(y)) return null;
  const z = Number(n.attrs && n.attrs.z);
  return [x, y, isFinite(z) ? z : 0];
}

export function applyCodePos(n) {
  const p = codePos(n);
  const key = p ? p.join(",") : "";
  if (p && n.__codePosKey !== key) {
    n.x = p[0];
    n.y = p[1];
    n.z = p[2];
    n.fx = p[0];
    n.fy = p[1];
    n.fz = p[2];
    n.__codePosKey = key;
  } else if (!p && n.__codePosKey) {
    n.__codePosKey = "";
    n.fx = undefined;
    n.fy = undefined;
    n.fz = undefined;
  }
}

export function placeFallback(n, i) {
  const a = i * 2.399963229728653;
  const r = Math.sqrt(i + 0.5) * Math.max(28, state.settings.linkDistance * 0.85);
  n.x = Math.cos(a) * r;
  n.y = Math.sin(a) * r;
  n.z = 0;
}

export function isPinned(n) {
  return n.fx !== undefined || n.fy !== undefined || n.fz !== undefined;
}

export function pinNode(n) {
  n.fx = n.x;
  n.fy = n.y;
  n.fz = n.z || 0;
}

export function unpinNode(n) {
  n.fx = undefined;
  n.fy = undefined;
  n.fz = undefined;
}

export function buildView(payload, prev, posMap) {
  const prevById = new Map((prev ? prev.nodes : []).map((n) => [n.id, n]));
  const prevByKey = new Map((prev ? prev.nodes : []).map((n) => [String(n.id), n]));
  const posByKey = new Map([...(posMap || new Map())].map(([id, p]) => [String(id), p]));
  const prevLinkKeys = new Map();
  for (const l of prev ? prev.links : []) {
    prevLinkKeys.set(linkIdentity(l, !!payload.directed, !!payload.multigraph), l);
  }
  // Place a new node next to its neighbors (or the graph centroid) rather than
  // on the global spiral from the origin: otherwise a late edit stretches the bbox and
  // the whole layout noticeably drifts out of frame.
  const neighbors = new Map();
  for (const l of payload.links) {
    const s = String(nid(l.source));
    const t = String(nid(l.target));
    if (s === t) continue;
    if (!neighbors.has(s)) neighbors.set(s, []);
    if (!neighbors.has(t)) neighbors.set(t, []);
    neighbors.get(s).push(t);
    neighbors.get(t).push(s);
  }
  const knownPos = (id) => {
    const old = prevById.get(id) || prevByKey.get(String(id));
    if (old && isFinite(old.x) && isFinite(old.y)) return [old.x, old.y, old.z || 0];
    const saved = posByKey.get(String(id));
    if (saved && isFinite(saved[0]) && isFinite(saved[1])) return [saved[0], saved[1], saved[2] || 0];
    return null;
  };
  const placeNearGraph = (id, index) => {
    let sx = 0;
    let sy = 0;
    let sz = 0;
    let n = 0;
    for (const other of neighbors.get(String(id)) || []) {
      const p = knownPos(other);
      if (p) {
        sx += p[0];
        sy += p[1];
        sz += p[2];
        n++;
      }
    }
    if (!n) {
      // No neighbors — at least near the center of the existing graph.
      for (const old of prevById.values()) {
        if (isFinite(old.x) && isFinite(old.y)) {
          sx += old.x;
          sy += old.y;
          sz += old.z || 0;
          n++;
        }
      }
    }
    if (!n) return null;
    const angle = index * 2.399963229728653;
    const r = Math.max(18, (Number(state.settings.linkDistance) || 65) * 0.35);
    return { x: sx / n + Math.cos(angle) * r, y: sy / n + Math.sin(angle) * r, z: sz / n };
  };
  const nodes = payload.nodes.map((n, i) => {
    const old = prevById.get(n.id);
    if (old) {
      old.label = n.label;
      old.attrs = n.attrs;
      old.degree = n.degree;
      // The hyperedge flag changes the node shape and the role of its edges — it must
      // be carried over too, otherwise 2D/3D keep the old visuals.
      old.hyper = n.hyper;
      old.__order = i;
      applyCodePos(old);
      if (old.x === undefined) {
        const saved = posMap.get(n.id);
        if (saved) Object.assign(old, { x: saved[0], y: saved[1], z: saved[2] });
      }
      if (old.x === undefined) {
        const near = placeNearGraph(n.id, i);
        if (near) Object.assign(old, near);
      }
      if (old.x === undefined) placeFallback(old, i);
      return old;
    }
    const node = Object.assign({}, n);
    node.__order = i;
    applyCodePos(node);
    if (node.x === undefined) {
      const saved = posMap.get(n.id);
      if (saved) Object.assign(node, { x: saved[0], y: saved[1], z: saved[2] });
    }
    if (node.x === undefined) {
      const near = placeNearGraph(n.id, i);
      if (near) Object.assign(node, near);
    }
    if (node.x === undefined) placeFallback(node, i);
    return node;
  });
  const links = payload.links.map((l) => {
    const old = prevLinkKeys.get(linkIdentity(l, !!payload.directed, !!payload.multigraph));
    if (old) {
      old.attrs = l.attrs;
      old.key = l.key;
      return old;
    }
    return { source: l.source, target: l.target, key: l.key ?? "", attrs: l.attrs };
  });
  // Hyperedge hubs first: in 2D their blobs are drawn under the member nodes.
  nodes.sort((a, b) => (isHyperNode(a) ? 0 : 1) - (isHyperNode(b) ? 0 : 1));
  return { nodes, links };
}

export function recomputeLinkCounts(view) {
  const counts = new Map();
  for (const l of view.links) {
    const s = nid(l.source);
    const t = nid(l.target);
    counts.set(s, (counts.get(s) || 0) + 1);
    counts.set(t, (counts.get(t) || 0) + 1);
  }
  return counts;
}

export function sameGraphStructure(a, b) {
  if (!a || !b || a.nodes.length !== b.nodes.length || a.links.length !== b.links.length) return false;
  const ids = new Map(a.nodes.map((n) => [n.id, !!n.hyper || isHyperValue(n.attrs && n.attrs.hyperedge)]));
  for (const n of b.nodes) {
    if (!ids.has(n.id)) return false;
    // A change of the hyperedge flag is also a structural change: a rebuild is needed
    // (re-sort hubs first to draw blobs under the nodes).
    if (ids.get(n.id) !== (!!n.hyper || isHyperValue(n.attrs && n.attrs.hyperedge))) return false;
  }
  const linkKey = (l) => linkIdentity(l, !!b.directed, !!b.multigraph);
  const keys = new Set(a.links.map(linkKey));
  for (const l of b.links) if (!keys.has(linkKey(l))) return false;
  return true;
}

export function bindAlphaKill(canvasEl, graph) {
  if (!canvasEl) return;
  canvasEl.addEventListener(
    "pointerup",
    () => {
      if (state.settings.physics && state.settings.continuousPhysics) return;
      graph.d3AlphaDecay(1);
      setTimeout(() => graph.d3AlphaDecay(0.0228), 60);
    },
    true
  );
}
