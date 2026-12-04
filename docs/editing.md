# Working in the Browser

Everything about the GraphEye interface: editing, hotkeys, settings,
and visualization. The Python API, REST, and CLI are described in [api.md](api.md).

## Graph Data

- **Node label** — the `label` attribute. A new node has an empty label, in which case
  its id is shown everywhere; the "Reset" button in the Inspector returns to that
  state.
- **Color** — the `color` attribute (hex `#rrggbb` or a CSS name); without it, the
  group color set in the legend or in the "Graph" tab is used, and if that is not set —
  the default node color from the settings.
- **Position** — the `x`, `y` attributes (and `z` for 3D). Such a node appears at
  the given point and is pinned there (`fx`/`fy`/`fz`); physics does not move it.
  Dragging with the mouse overrides the position until the next `x`/`y`/`z` change
  in code. It also works with GraphML: `nx.read_graphml` reads `x`/`y` into attributes,
  so `grapheye --graph graph.graphml` preserves the file's layout.
- **Attributes** of nodes and edges are shown in the hover tooltip. In the Inspector they can be added, deleted, renamed, and edited; node service keys (`label`, `color`, `hyperedge`, `group`, `size`, `x/y/z`) and edge service keys (`label`, `weight`, `width`) are edited via dedicated fields.
- **Edge label** — the `label` attribute. In 2D and 3D it is rendered above the line,
  the weight next to it in parentheses: `label (weight)`.
- **Directed graphs** (`nx.DiGraph` and subclasses) are drawn with arrows
  in 2D and 3D and only allow directed connections: one-way and
  bidirectional. An undirected graph has only plain edges.

## Editing

| Action | How |
|---|---|
| Context menu | Right-click a node, an edge, or empty graph space. In 3D, RMB panning does not open the menu — only a short click without dragging |
| Add node | Right-click → "Create node" or `A`: enter an **id**, duplicates are forbidden |
| Create edge / hyperedge | Right-click → "Create edge" or `E`: node list (order can be changed, IDs edited, entries removed), label, weight, and connection type; 1 node — a loop or a hyperedge, 2 — an edge or a hyperedge, 3+ — a hyperedge. In a directed graph, → and ↔ are available for 2 nodes; in an undirected graph — only —. A hyperedge can be given an ID (empty — auto `hyper-<number>`: node count + 1, with `x` appended on collision); hyperedges with identical membership are allowed. Missing nodes are created automatically; OK is blocked if such a plain edge already exists |
| Create hyperedge from selection | select one or more nodes (Ctrl+click), then right-click → "Create hyperedge". The ID is generated automatically, identical membership is allowed, no dialog opens. Another hyperedge can be a member — this is how nested hyperedges are built |
| 3+ node templates | Right-click → "Create clique / star / cycle / chain" |
| Graph / Hypergraph view | "Graph"/"Hypergraph" button next to "2D"/"3D" |
| Loop, directed edges | for 2 nodes in a directed graph: "Create → edge", "Create ↔ edge"; in an undirected graph — "Create — edge"; for nodes — "Create loop" |
| Delete edges between nodes | select 2+ nodes, right-click → "Delete edges between nodes" |
| Rename | "Inspector": ID (unique, edges preserved) and label with a reset button |
| Node color | "Inspector" → color picker; "Reset" — back to the group color or the default color; the group color is changed in the "Groups" legend and in the "Graph" tab |
| Group, size | "Inspector" → "Group", "Size" (size can also be reset) |
| Delete | Right-click → "Delete" or `Del` / `Backspace` |
| Freeze node | drag a node and press the right mouse button, right-click → "Freeze" or `F` |
| Unfreeze node | Right-click → "Unfreeze" (also `F`) |
| Multi-select | Ctrl+click nodes or edges — toggle, Shift+click — add nodes, Ctrl+A — all nodes; Delete removes the whole selection in one edit |
| Box select | `Shift`+LMB drag — add nodes to the selection, `Ctrl`+drag — invert nodes in the box. Without a modifier, LMB on empty space pans (2D) or rotates the scene (3D) |
| Undo / redo | `Ctrl+Z` / `Ctrl+Y` (`Ctrl+Shift+Z`) or the "Undo"/"Redo" buttons |
| Reset view | "Reset camera" button in the zoom cluster at the bottom right |
| Shake | "Shake" button: enables physics in the settings and restarts the simulation. Also callable from Python: `POST /api/graph/shake`, or in-process via `app.state.hub.broadcast_shake()` |
| One-click layout | "Layout ▾": Circle / Grid / Hierarchy (BFS from the selected node, top-down) / By group (column order — from the configured group order) / Sphere / Spiral + Spring / Kamada-Kawai / Spectral / Shells (BFS rings) / Planar. In 2D, the server-side Spring/Kamada-Kawai/Spectral are computed in 2D; in 3D — in 3D. Hyperedge hubs are excluded from the computation: their position is the centroid of the effective members. The transition is smoothly animated (~0.6 s). The "Only selected" checkbox (hubs of selected members move along with them); "Positions to code" writes positions to `x`/`y`/`z`, "Reset positions" removes them (one undo) — after a server-side layout this lets local layouts move all nodes again |
| Group order and color | In the "Groups" legend (bottom right) and in the "Graph → Composition → Groups" tab: ↑/↓ arrows change the order, the color picker sets the group color. The order is used in the legend, the group list, and the "By group" layout; colors are stored in `localStorage` |
| 2D / 3D | The "2D" / "3D" button shows the current mode (starts in 2D; Esc — clear selection) |
| Export | "Export ▾": GraphML / GEXF / GML / JSON / CSV (ZIP with `nodes.csv` and `edges.csv`) — the whole graph; PNG — the current 2D or 3D view with background |

Hotkeys are bound to the physical key (`event.code`), so they
also work with non-Latin layouts: `A`, `E`, `F`, `Ctrl+Z`, `Ctrl+Y`, `Ctrl+A`.

In Jupyter (iframe), hotkeys only work when the graph has focus
(click it first), otherwise `Ctrl+Z` is intercepted by the notebook. For that case
the toolbar has "Undo"/"Redo" buttons.

## Sidebar

A panel with four tabs opens on the right; it can be hidden with the "Panel"
button or the close cross and opened again.

| Tab | Contents |
|---|---|
| Inspector | Parameters of the selected node(s) or edge(s). For a node: "Properties" block (editable ID with edges preserved, label with reset to id, "Hyperedge" toggle, group, color with reset to the group or default color, size with reset), degree, and an "Additional attributes" block with inline key/value editing, adding, and removal. For an edge: label, weight, width (with reset), multiedge key, node list, and the same additional attributes. Service keys are excluded from the extra list |
| Graph | Summary (nodes, edges, hyperedges, loops, isolates, density, average degree, type with convert buttons: → directed/undirected, → multigraph/simple — lossy conversions ask for confirmation and clear undo history; warnings), structure (degree and weight distributions with histograms, components, top-5 nodes and edges), and composition (groups with color, ↑/↓ order, and hover highlight; node and edge attribute schema) |
| Settings | Physics, view (including background, default node color, light and glow), hyperedges (area style), theme, and settings reset |
| Help | Hotkey list |

In a multigraph (`MultiGraph`/`MultiDiGraph`), re-creating an edge between the same
pair of nodes adds a parallel edge: they fan out, and
selection, attribute editing, and deletion target the specific `key`.

## Settings

The "Settings" tab:

| Group | Parameter | Range | Default |
|---|---|---|---|
| Physics | Repulsion (charge) | 0..100 (higher — stronger) | 45 |
| Physics | Gravity | 0..2 | 1 |
| Physics | Link distance | 30..150 | 65 |
| Physics | Physics | on/off | on |
| Physics | Continuous physics | on/off | on |
| View | Preset | Simple / Beauty | Simple |
| View → Nodes | Node radius | 0.5..2.5 | 1 |
| View → Nodes | Radius by degree | on/off | on |
| View → Nodes | Show nodes | on/off | on |
| View → Nodes → Node labels | Show labels | on/off | on |
| View → Nodes → Node labels | Label size | 1..32 px | 12 |
| View → Nodes → Node labels | Color | color | theme color |
| View → Nodes → Node labels | Outline size | 0..12 px | 1 |
| View → Nodes → Node labels | Outline color | color | contrasting theme color |
| View → Edges | Edge width | 0.5..10 | 1 |
| View → Edges | Width by weight | on/off | on |
| View → Edges | Show edges | on/off | on |
| View → Edges | Curved edges | on/off | on for directed, off for undirected |
| View → Edges | Only bidirectional (for curved) | on/off; directed graphs only (in undirected all non-fan edges stay straight) | on |
| View → Edges → Edge labels | Show labels | on/off | on |
| View → Edges → Edge labels | Label size | 1..32 px | 10 |
| View → Edges → Edge labels | Color | color | theme color |
| View → Edges → Edge labels | Outline size | 0..12 px | 1 |
| View → Edges → Edge labels | Outline color | color | contrasting theme color |
| View → Edges → Edge weights | Show weights | on/off | off |
| View → Edges → Edge weights | Label size | 1..32 px | 6 |
| View → Edges → Edge weights | Color | color | theme color |
| View → Edges → Edge weights | Outline size | 0..12 px | 1 |
| View → Edges → Edge weights | Outline color | color | contrasting theme color |
| View | Light | on/off | off (Simple) / on (Beauty) |
| View → Background | Background type | solid / gradient | gradient |
| View → Background | Gradient | radial / linear | radial |
| View → Node colors | Default color | theme color or explicit color | dark `#43f240`, light `#1219de` |
| View → Groups | Group palette | 8 colors | 8 default colors |
| "Groups" legend / Graph → Composition → Groups | Group color | arbitrary color | color from the palette |
| "Groups" legend / Graph → Composition → Groups | Group order | ↑/↓ | by name |
| View → Light and glow | Glow | on/off | off (Simple) / on (Beauty) |
| Hyperedges | Style | Blob / Polygon | Blob |
| Hyperedges | Area opacity | 0..1 | 0.3 |
| Theme | Theme | dark / light | dark |

Repulsion only acts within two link distances: isolated
nodes without links do not fly away from the graph.

The "Simple" preset turns light and glow off, "Beauty" turns both effects on.
A preset is a quick toggle for these two settings; manually changing light
or glow updates the selected preset.

The "↺" button next to a label, outline, or background color resets the explicit color:
the value is taken from the current theme again (dark or light).

Node color is picked by priority: the node's individual `color` → the explicit
group color from the legend or "Graph → Composition → Groups" → the group color from the palette
(in order of first appearance of groups in the data) → the "Default color" for nodes without
a group. The group palette — 8 colors in the "View → Groups" settings — also defines
the group colors in the legend and blobs.
Group colors, the palette, and the group order are display settings: they are stored
in the browser's `localStorage`, do not change graph attributes, and are not exported.
The "↺" button next to a group resets its color to the palette color. The
group order defines the columns of the "By group" layout.

Label colors and outlines are configured separately for nodes, edge labels, and
weights. Until a color is explicitly picked, it comes from the theme and follows it;
once picked, it is fixed. "Outline size" = 0 disables the outline. In 2D,
edge labels and weights scale with the graph just like node labels.

"Edge width" actually changes line thickness in 2D. In 3D,
`LineBasicMaterial.linewidth` is used, which is not supported by all WebGL platforms,
so an individual edge's width may stay at 1px there.

"Show nodes" hides spheres/diamonds and node labels, leaving edges; the
"Hypergraph" view blobs remain. "Show edges" hides all lines,
but leaves nodes and blobs. Node, edge, and weight label sizes are set by
separate sliders. For a bidirectional pair, labels are offset to opposite
sides and follow their own arcs. "Only bidirectional" bends only `u→v` and `v→u` pairs;
in an undirected graph the option is unavailable.

With physics off, nodes stay at their code positions (`x`/`y`/`z`), drag
positions, or the deterministic spiral and do not move; "Shake"
enables physics (the checkbox in settings) and restarts the simulation.
"Continuous physics" prevents
the engine from stopping on timeout, but once `alpha` decays below the threshold, ticks
still stop: otherwise `collide` would endlessly nudge nodes and the graph
would never settle. Any structural edit smoothly glides to the new
equilibrium and then freezes; dragging a node, "Shake", a layout, or
a physics settings change restarts the simulation with full forces.

Adding/removing elements does not reset the camera: 2D and 3D keep their own views
when switching, and new nodes appear next to their neighbors. The "Fit graph
to screen" button (Fit graph to screen) in the zoom cluster smoothly fits the graph on screen;
next to it is the "Reset camera" button (Reset camera).

Graph settings and positions (in 2D and 3D) are saved to the browser's `localStorage` and
restored when the page is reopened. Code positions (`x`/`y`/`z`) take
priority; drag positions are restored from `localStorage`,
and only nodes without a saved position are placed next
to neighbors or on the deterministic spiral.

## Hypergraphs

The "Hypergraph" view (the button next to the mode button shows the current "Graph / Hypergraph" view)
renders hyperedges as areas in 2D and in 3D, while plain edges
stay plain lines. Membership spokes are hidden in this view.

- Explicit hyperedges — `G.add_node("team", hyperedge=True)` + membership edges
  `G.add_edge("team", "alice")`.
- Groups — all nodes with the same non-empty `group` (2+ members). By
  default they are **not** drawn as areas in the hyper view, so they are not confused with
  hyperedges; the layer is enabled via the "Groups as areas" setting.

The area style is set in "Settings → Hyperedges → Style" (2D only;
in 3D areas are always flat polygons — cheap, while volumetric blobs would not be):

- **Blob** — an organic shape (metaballs over members and the MST skeleton,
  smoothed outline on canvas);
- **Polygon** — a filled polygon with vertices exactly at member node centers:
  convex hull of the members (1 node — a circle, 2 — a segment between centers).

The same style applies to explicit hyperedges and to "Groups as areas".
"Area opacity" sets the fill directly: 0 hides the areas, 1 is fully opaque
(outer nested areas stay half as transparent so nesting reads; dimmed areas
stay faint).

A hyperedge member can be another hyperedge, producing a nested
hypergraph. In the "Hypergraph" view, the parent area is built from all leaves of the
subtree and is drawn first (the blob style adds padding per level); child
areas lie inside it ("matryoshka"). The outer area is more transparent (and, in the
blob style, its contour is dashed). A hub→hub edge counts as membership and is hidden in the hyper view. In
a directed graph, the arc defines the nesting direction; in an undirected graph
the later-added hub is considered the parent. This is not a SuperHyperGraph in
the set-theoretic sense (vertices have no levels or types).

Layouts compute positions only over plain nodes, without hubs and membership spokes,
then place each hub at the centroid of its effective members (for
nested ones — all subtree leaves). This way areas do not stretch the graph, and hubs
animate to their final point together with the other nodes. With "Only
selected", a hub moves if itself or at least one of its members is selected.

Nodes outside sets are shown as dots. The hub and spokes are hidden. The hit area of a hidden hub is its label:
hovering highlights the hyperedge and its members, LMB selects it, RMB
opens the context menu. In the plain graph view, hubs look like diamond nodes
with links. Deleting a hub removes the hyperedge; members stay.

## Visualization

- Nodes — spheres with gradient shading and soft glow; in 2D — the same
  canvas style (disabled via the "Glow" setting).
- "Light" enables node highlights and soft shadows in 2D and lighting with contact
  shadows in 3D; when off, nodes become flat. This is a separate setting
  from "Glow".
- Edges — curved by default in a directed graph, straight in an undirected one
  (curvature is enabled via the "Curved edges" setting; for directed graphs
  only bidirectional pairs can be bent). In 3D — a gradient from the source node color
  to the target node color; in 2D the line is single-colored. Edge width is adjusted in the settings.
- Hovering a node highlights its neighbors, the rest of the graph dims.
  Hovering an edge leaves only the edge itself and its endpoints bright
  (arrows of dimmed edges fade too).
- The background is configured separately (solid or radial/linear gradient) and is
  identical for 2D and 3D; the theme only changes the UI.
- Labels have outlines for readability; in 3D they are equally visible at any distance.
- Node/edge appearance is animated in 3D, the selected node pulses; in 2D the selection
  is highlighted with a static ring and no appearance animation.

## Code Sync

Edits from the window apply instantly and are broadcast over SSE. Code changes
(e.g. `G.add_edge(...)` in a cell after `show(G)`) are noticed by the server itself:
while the editor is open, it re-checks the graph revision every 3 s and broadcasts it to
subscribers. In notebooks, `show()` additionally installs a `post_run_cell` hook,
so changes appear right after cell execution, without the three-second
delay (`show(..., instant_sync=False)` disables the hook). For manual
sync from anywhere, call `app.state.hub.broadcast()`.
Details — in [api.md](api.md#synchronization-model).
