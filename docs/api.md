# GraphEye — Library Documentation

GraphEye is interactive in-browser visualization of [networkx](https://networkx.org) graphs.
The passed `networkx.Graph` remains the single source of truth: edits from the browser
mutate it directly, while code changes are picked up by the window automatically.

- Rendering: WebGL, [3d-force-graph](https://github.com/vasturiano/3d-force-graph) / force-graph (2D), d3-force engine
- Server: FastAPI + uvicorn
- Modes: 2D / 3D, physics simulation, mouse-based graph editing
- Version: 0.1.0, Python ≥ 3.10

---

## Contents

1. [Installation](#installation)
2. [Quick start](#quick-start)
3. [Python API](#python-api)
   - [create_app](#create_appgraph)
   - [GraphStore](#graphstore)
   - [demo_graph](#demo_graph)
   - [Running in Jupyter: show, show_image and start_server](#running-in-jupyter-show-show_image-and-start_server)
4. [Payload format](#payload-format)
5. [REST API](#rest-api)
6. [CLI](#cli)
7. [Synchronization model](#synchronization-model)
8. [Undo / Redo](#undo--redo)
9. [Limitations](#limitations)

---

## Installation

```bash
pip install grapheye
# for static PNGs in notebooks via Playwright:
pip install "grapheye[image]"
python -m playwright install chromium
```

Dependencies: `fastapi>=0.110`, `uvicorn>=0.29`, `networkx>=3.0`, `numpy>=1.24`, `scipy>=1.10`.

No internet needed: JS libraries (three.js 0.160.0, three-spritetext 1.8.0,
3d-force-graph 1.73.2, force-graph 1.51.4 — MIT; d3-quadtree/d3-dispatch/d3-timer
3.0.1 and d3-force 3.0.0 — ISC, only `forceCollide` is needed) are vendored in
`grapheye/static/vendor/` and served by the server itself (attribution in
`vendor/NOTICE.md`).

---

## Quick start

```bash
grapheye
# open http://127.0.0.1:8000
```

Starts with an empty graph (canvas). Your own graph — from a file:

```bash
grapheye --graph graph.graphml   # .graphml / .gexf / .gml / .gpickle / .pkl
```

---

## Python API

Public package interface (`grapheye/__init__.py`):

```python
from grapheye import GraphStore, create_app, demo_graph, demo_hypergraph
from grapheye import show, show_image, start_server, stop_server
```

### create_app(graph)

```python
create_app(
    graph: nx.Graph | None = None,
    *,
    history_limit: int = 100,
    token: str | None = None,
    title: str = "GraphEye",
) -> fastapi.FastAPI
```

Creates a ready-to-use FastAPI app: REST API over the passed graph, static files
(`/static`), and the root page `/`. If no graph is passed, an empty `nx.Graph()` is created.

The graph is **not copied** — the app works with the passed object.
`history_limit` sets the undo/redo history size. `token` enables `/api/*` checks
(`X-GraphEye-Token` header, `Authorization: Bearer`, or a cookie
set when opening `/?token=...`). After creation, `app.state.store`,
`app.state.hub`, and `app.state.graph` are available.

```python
import networkx as nx
import uvicorn
from grapheye import create_app

G = nx.Graph()
G.add_node("alice", label="Alice", group="person", color="#f7768e")
G.add_node("bob", label="Bob", group="person")
G.add_edge("alice", "bob", weight=3)

uvicorn.run(create_app(G), host="127.0.0.1", port=8000)
# browser edits mutate G
```

Internally, `create_app` creates a `GraphStore(graph)` and registers endpoints
(see [REST API](#rest-api)). After every edit from the window, the new graph revision
is broadcast to all SSE subscribers (`GET /api/graph/events`).

### GraphStore

The `grapheye.store.GraphStore` class (re-exported as `grapheye.GraphStore`) — a wrapper around a networkx graph: validated mutations,
undo/redo, and serialization to a frontend payload.

```python
from grapheye import GraphStore

store = GraphStore(G)          # pass G or create empty: GraphStore()
store.add_node("a", "Alice")   # -> payload
store.payload()                # -> dict for the frontend
```

The graph type is preserved: pass `nx.MultiGraph()`/`nx.MultiDiGraph()` to
enable parallel edges and `key`s.

| Method | Signature | Description |
|---|---|---|
| `add_node` | `(node_id: str, label: str \| None, color: str \| None = None, hyperedge: bool \| None = None) -> dict` | Add a node. An empty `id` is auto-generated (`node-1`, `node-2`, ...). `label=None` → empty label (UI shows the id). `color` — hex (`#rgb`, `#rrggbb`, `#rrggbbaa`) or one of the 148 CSS names. `hyperedge=True` — create a hyperedge hub node. `409` if a node with that id (or `str(id)`, e.g. int `42` vs `"42"`) already exists; `400` — invalid color or an id containing `/`, `\`, or longer than 200 chars |
| `rename_node` | `(node_id: str, label: str \| None) -> dict` | Library alias for changing the label (in REST, `PUT /api/graph/nodes/{id}` does the same). `404` if the node is missing; `label=None` keeps the old label |
| `rename_node_id` | `(node_id: str, new_id: str) -> (dict, bool)` | Change a node ID, preserving attributes, edges, and hyperedge membership (a single undo-history entry). For int/float keys the type is preserved if the new ID converts to it without changing its string form; otherwise the key becomes a string. Returns `(payload, changed)`: `changed=False` for the same ID. `400` — empty/invalid ID; `404` — node missing; `409` — ID taken |
| `update_node` | `(node_id: str, label: str \| None = None, color: str \| None = None, hyperedge: bool \| None = None, attrs: dict \| None = None) -> (dict, bool)` | Change the label, color, hyperedge flag, and/or attributes in one operation (a single undo-history entry). `label=None` — keep the label; `color=None` — keep the color; `color=""` — remove the color (fall back to the group or default color). `hyperedge=True/False` — make the node a hyperedge / clear the flag (`None` — keep). `attrs` — patch for arbitrary attributes: `null` removes a key; `label`/`color`/`hyperedge` are set via dedicated fields. Returns `(payload, changed)`: `changed=False` if nothing changed. `404` — node missing; `400` — invalid color or a service key in `attrs` |
| `remove_node` | `(node_id: str) -> dict` | Remove a node with its incident edges (for `DiGraph` — both incoming and outgoing). `404` if the node is missing. Undo restores the node, its attributes, and all edges |
| `remove_nodes` | `(ids: list[str]) -> dict` | Remove several nodes in one operation (a single undo-history entry). `400` — empty list; `404` — if any node is missing (nothing is removed). Undo restores all nodes, their attributes, and edges |
| `add_edge` | `(source: str, target: str, weight: float \| None = None, attrs: dict \| None = None, key: str \| None = None) -> dict` | Add an edge (loops allowed). The edge label is the plain attribute `attrs.label`. In `MultiGraph`/`MultiDiGraph` parallel edges are allowed; `key` sets the key explicitly, otherwise networkx picks the first free one (`0`, `1`, ...). `404` — node not found; `409` — an edge with that key already exists (for a simple graph — the edge already exists); `400` — non-empty key for a simple graph |
| `add_edges` | `(edges: list[tuple]) -> dict` | Add several edges in one edit (a single undo step). Item: `(source, target)`, `(source, target, weight)`, `(source, target, weight, attrs)`, or `(source, target, weight, attrs, key)`. Validation errors — same as `add_edge`; all or nothing |
| `add_hyperedge` | `(members: list[str], hub_id: str = "", label: str \| None = None, color: str \| None = None, weight: float \| None = None) -> dict` | Create a hyperedge in one atomic edit (a single undo step): a `hyperedge=True` hub + hub→member membership edges. At least one member is required (`400` for an empty list), all must exist (`404`); duplicate IDs are collapsed. Hyperedges with identical membership are allowed. A member may be another hyperedge — producing a nested hypergraph (not a SuperHyperGraph in the set-theoretic sense). Removing the hub with a plain `remove_node` drops the hyperedge; members stay |
| `remove_edge` | `(source: str, target: str, key: str \| None = None) -> dict` | Remove an edge. For undirected graphs endpoint order does not matter; for directed graphs — only the exact direction. In a multigraph, `key` selects a parallel edge; without a key and with several edges — `409`. `404` if the edge is missing |
| `remove_edges` | `(edges: list[tuple]) -> dict` | Remove several edges in one operation (a single undo step). Item: `(source, target)` or `(source, target, key)`. `400` — empty list; `404` — if any edge is missing (nothing is removed) |
| `update_edge` | `(source: str, target: str, attrs: dict \| None = None, key: str \| None = None) -> (dict, bool)` | Change edge attributes (one undo entry). `key` selects a parallel edge in a multigraph. `attrs` — patch: `null` removes a key. `404` — edge missing; `409` — key omitted while the pair has several edges. Returns `(payload, changed)` |
| `set_positions` | `(positions: dict[str, list[float]]) -> dict` | Write explicit positions `{id: [x, y] \| [x, y, z]}` into `x`/`y`/`z` attributes in one operation (a single undo entry). `404` — node not found; `400` — empty or non-finite coordinates |
| `clear_positions` | `(nodes: list[str] \| None = None) -> dict` | Remove `x`/`y`/`z` from all nodes or only `nodes` (a single undo entry). If there are no positions — a no-op without a history entry. `404` — node not found; `400` — empty `nodes` list |
| `apply_layout` | `(name: str, scale: float \| None = None, seed: int \| None = None, nodes: list[str] \| None = None, dim: int \| None = None) -> dict` | Compute a networkx layout (`spring/circular/kamada_kawai/spectral/shell/spiral/random/planar`, default scale 300, default seed 0) and write it to `x`/`y`/`z` in one operation. `dim` (2 or 3) sets the dimensionality for `spring`/`kamada_kawai`/`spectral`; without it they are computed in 3D, while `shell`/`planar` and the rest are 2D. `shell` builds concentric BFS shells from the most connected node. Hyperedge hubs (`hyperedge=True`) are excluded from the networkx computation: they get the centroid of their effective members (leaves of nested hyperedges). `nodes` — write only for a subset (computed over the whole graph without hyperedge hubs); to recompute a hub, include it in `nodes`. `400` — unknown name, bad scale/dimensionality, a heavy layout on >2000 nodes without hyperedges, a non-planar graph for `planar`, or a broken environment without numpy/scipy |
| `convert_to` | `(directed: bool \| None = None, multigraph: bool \| None = None) -> dict` | Convert the store to another graph type. Unspecified flags keep the current type (no-op without a history entry). Policies: undirected → directed keeps one directed edge per edge (membership oriented hub-first); directed → undirected merges reciprocal pairs (first kept); simple → multigraph is lossless; multigraph → simple merges parallel edges (first-inserted kept). The graph object is replaced (re-read `store.graph` / `app.state.graph`); undo/redo history is cleared |
| `undo` | `() -> dict` | Undo the last edit from the window. `409` if there is nothing to undo or the graph was changed externally |
| `redo` | `() -> dict` | Redo an undone edit. `409` if there is nothing to redo |
| `payload` | `() -> dict` | Serialize the graph for the frontend (see [Payload format](#payload-format)) |
| `fingerprint` | `() -> str` | SHA-256 hash of the graph structure (nodes, edges, attributes) — the "revision" |
| `stats` | `() -> dict` | Compact summary: `revision`, `nodes`, `edges`, `directed`, `multigraph`, `hyper`, `nested`, and connectivity components (`count`, `largest`, `sizes`; for `DiGraph` — weak). Cached by revision |
| `export` | `(fmt: str) -> (bytes, str, str)` | Export under the store lock: `(content, media_type, file name)`. Formats: `graphml`, `gexf`, `gml`, `json`, `csv` (ZIP with `nodes.csv` + `edges.csv`) |

Properties:

- `store.graph` — the networkx graph itself (the same object passed to the constructor);
- history is limited to 100 entries (`_history_limit`).

All errors are `fastapi.HTTPException` with a status code and an English `detail`.
Edits made via `GraphStore` methods are recorded in the undo history; changes
made directly to `store.graph` (or your `G` object) are not.

### demo_graph

```python
demo_graph() -> nx.Graph
```

A connected demo graph with 14 nodes (Obsidian, Zettelkasten, Notes, ...) with
`label` and `group` attributes, no loops.

```python
demo_hypergraph() -> nx.Graph
```

The same demo graph plus two hyperedges (`hyperedge=True`): `Core` ("Core", 5 members)
and `Research` ("Research", 4 members) — for checking the Blob/Star modes.

### Running in Jupyter: show, show_image and start_server

`uvicorn.run(...)` inside a notebook fails with
`RuntimeError: asyncio.run() cannot be called from a running event loop` — the ipykernel
kernel already runs its own event loop. For notebooks the server is started in a background thread.

```python
from grapheye import show
import networkx as nx

G = nx.Graph()
G.add_edge("alice", "bob")
G.add_edge("alice", "carol")

show(G)                                    # iframe with the graph right in the cell
# show(G, height=700)                      # iframe height
# show(app=create_app(G))                  # ready-made app
# server = show(G); server.should_exit = True   # stop
# show_image(G)                            # static PNG without the UI
```

#### show

```python
show(graph=None, app=None, port: int = 0, width: str = "100%", height: int = 600, layout: str | None = None, instant_sync: bool = True) -> uvicorn.Server
```

Starts the server and displays an `IPython.display.IFrame` in the cell. Returns
the uvicorn server: stop via `server.should_exit = True` or
`grapheye.stop_server(server)`.
`layout` — a networkx layout name (`spring/circular/kamada_kawai/spectral/shell/spiral/random/planar`):
computed immediately via `GraphStore.apply_layout` and written to `x`/`y`/`z`.
Hyperedge hubs are excluded from the computation — they get the member centroid.
If `app` is passed, `app.state.store` is used.
`instant_sync` enables the IPython `post_run_cell` hook: after every cell,
graph changes are broadcast immediately, without waiting for the three-second check. For
very large graphs where an extra `fingerprint` per cell is noticeable,
pass `instant_sync=False`.

`port=0` (default) — a free port is picked, several graphs can be opened
at once.

#### show_image

```python
show_image(
    graph=None,
    app=None,
    port: int = 0,
    width: int = 1000,
    height: int = 700,
    mode: str = "2d",
    layout: str | None = None,
    settings: dict | None = None,
    wait: float = 0.15,
    settle: float = 1.0,
    scale: float = 1.0,
    fit: bool = True,
) -> IPython.display.Image
```

Starts GraphEye in a background thread, captures a PNG via headless Chromium
(Playwright) hiding the editor UI, and stops the server. Returns
`IPython.display.Image` — in Jupyter it renders as the cell result,
so leaving `show_image(G)` as the last expression is enough.

- `mode` — `"2d"` or `"3d"`;
- `layout` — the same networkx layout as in `show`; for `spring`/`kamada_kawai`/`spectral` the dimensionality follows `mode` (2D or 3D) so the structure does not hide in Z in 2D;
- `settings` — editor settings dict (keys as in
  `window.__graphEye.getSettings()`): `theme`, `showLabels`, `showEdgeLabels`,
  `showWeights`, `nodeSize`, `edgeWidth`, `nodeColor`, `edgeLabelSize`,
  `curveLinks`, `curveBidirectional`, `physics`, `continuousPhysics`,
  `preset`, `light`, `bloom`, `viewMode`, `bgMode`, `bgGradient`,
  `bgColor1`, `bgColor2`, `groupPalette`, `groupColors`, etc.
  `preset="beauty"` enables `light`/`bloom` unless explicitly set;
- `settle` — max seconds to wait while physics keeps moving nodes
  (`0` — don't wait; faster, but the camera may fit before the layout settles);
- `scale` — the screenshot `devicePixelRatio` (1 — faster, 2 — retina);
- `fit` — fit the graph into the frame by the real bbox of the rendered content
  (nodes, labels, arrows) with a small margin.

Requires Playwright and Chromium:

```bash
pip install "grapheye[image]"
python -m playwright install chromium
```

```python
from grapheye import show_image

show_image(G)
# show_image(G, mode="3d", layout="spring", width=1200, height=800)
show_image(
    G,
    settings={
        "theme": "light",
        "showWeights": True,
        "nodeSize": 1.4,
        "edgeWidth": 1.5,
        "bgMode": "solid",
        "bgColor1": "#10141c",
    },
)
```

#### start_server

```python
start_server(graph=None, app=None, port: int = 0, log_level: str = "warning") -> (uvicorn.Server, str)
```

Same as `show` but without the iframe. Returns the `(server, url)` tuple.
If `app` is not passed, it is created via `create_app(graph)`.
`stop_server(server, timeout=5.0)` stops the server and waits for the thread to finish.

---

## Payload format

`store.payload()` and all mutating endpoints return the same dict:

```json
{
  "nodes": [
    {
      "id": "alice",
      "label": "Alice",
      "attrs": {"group": "person"},
      "hyper": false,
      "degree": 2
    }
  ],
  "links": [
    {"source": "alice", "target": "bob", "key": "", "attrs": {"weight": 3}}
  ],
  "stats": {"nodes": 2, "edges": 1},
  "directed": false,
  "multigraph": false,
  "canUndo": false,
  "canRedo": false,
  "revision": "f3a9...c1b2"
}
```

- Node `id`s are stringified (int identifiers become strings);
- `label` — the `label` attribute value or `""` (the UI shows `id` when the label is empty);
- `attrs` — all node attributes except `label` (and all edge attributes); non-JSON-serializable
  values are coerced to `str`. The `color` attribute sets the node color
  (hex or CSS name); without it the UI uses the group color or the
  default color. The
  `hyperedge: true` attribute marks a hyperedge hub node (duplicated by the `hyper` flag);
- `hyper` — `true` for hyperedge hub nodes (membership — via edges to members);
- edge `key` — the string form of the networkx key. For a simple graph
  always `""`; for `MultiGraph`/`MultiDiGraph` the key together with the endpoints
  uniquely identifies a parallel edge;
- `directed` — `True` for `nx.DiGraph` and subclasses (the frontend draws arrows);
- `multigraph` — `True` for `nx.MultiGraph`/`MultiDiGraph`; the frontend fans
  parallel edges out and addresses them by `key`;
- `revision` — SHA-256 hash of the graph structure (`fingerprint()`); for
  directed graphs edge endpoint order is significant, for undirected graphs it is not;
  parallel-edge keys are included in the hash;
- `canUndo` / `canRedo` — whether there is anything to undo/redo in the current window.

---

## REST API

All mutating methods return the updated payload (see above). Errors are JSON
`{"detail": "..."}` with the matching status code.

| Method | Path | Body | Description |
|---|---|---|---|
| GET | `/api/graph` | — | Whole graph (payload) |
| GET | `/api/graph/events` | — | SSE stream: `event: revision` with `{"revision": ...}` on every edit and right after connecting; the queue coalesces revisions |
| GET | `/api/graph/revision` | — | `{"revision": "..."}` — current revision |
| GET | `/api/graph/stats` | — | Graph type (`directed`, `multigraph`, `hyper`, `nested`) and connectivity components (`count`, `largest`, `sizes`) |
| GET | `/api/graph/export?format=...` | — | Graph export: `graphml`, `gexf`, `gml`, `json`, `csv` (ZIP with `nodes.csv` and `edges.csv`). Responds with a file and `Content-Disposition` |
| POST | `/api/graph/import` | `{filename, content, convert?}` | Replace the graph from a file (`.graphml/.gexf/.gml/.json`; file content as text). The undo/redo history is cleared. `convert: true` converts a mismatched type to the current one instead of `400` |
| POST | `/api/graph/nodes` | `{id?, label?, color?, hyperedge?}` | Add a node; an empty id is generated; `hyperedge: true` — a hyperedge hub node |
| PUT | `/api/graph/nodes/{node_id}` | `{label?, color?, hyperedge?, attrs?}` | Change the label, color, and/or attributes; `color: ""` removes the color; `attrs` — patch, `null` removes a key; `hyperedge: true/false` — set/clear the hyperedge flag |
| POST | `/api/graph/nodes/{node_id}/rename` | `{id: "new_id"}` | Change a node ID: edges, attributes, and membership are preserved; the operation is undoable. `400` — empty/invalid ID, `409` — ID taken |
| POST | `/api/graph/hyperedges` | `{id?, label?, color?, weight?, members: [...]}` | Create a hyperedge from members (at least 1) in one edit; `weight` is written to the hub and membership edges. Removing the hub via `DELETE /nodes/{id}` drops the hyperedge; members stay |
| DELETE | `/api/graph/nodes/{node_id}` | — | Remove a node with its incident edges |
| POST | `/api/graph/nodes/bulk-delete` | `{ids: [...]}` | Remove several nodes in one edit (a single undo-history entry) |
| POST | `/api/graph/edges` | `{source, target, key?, weight?, attrs?}` | Add an edge (including a loop with `source == target`); in a multigraph `key` sets the key, otherwise picked automatically |
| POST | `/api/graph/edges/bulk` | `{edges: [{source, target, key?, weight?, attrs?}, ...]}` | Add several edges in one edit (a single undo step) |
| POST | `/api/graph/layout` | `{name, scale?, seed?, nodes?, dim?}` | Compute a networkx layout over the graph without hyperedge hubs and write it to `x`/`y`/`z` (a single undo entry); `dim=2/3` for `spring`/`kamada_kawai`/`spectral`, `shell` — BFS shells; hubs get the centroid of effective members |
| POST | `/api/graph/positions` | `{positions: {id: [x, y] \| [x, y, z]}}` | Write explicit positions to `x`/`y`/`z` (a single undo entry) |
| POST | `/api/graph/convert` | `{directed?, multigraph?}` | Convert to another graph type (at least one flag required); clears undo/redo history and replaces `app.state.graph` — re-read it afterwards |
| DELETE | `/api/graph/positions` | `{nodes?: [...]}` or no body | Remove `x`/`y`/`z` from the given nodes (without `nodes` — from all; a single undo entry) |
| PUT | `/api/graph/edges` | `{source, target, key?, attrs}` | Change edge attributes; `key` selects a parallel edge, `attrs` — patch, `null` removes a key |
| POST | `/api/graph/edges/bulk-delete` | `{edges: [{source, target, key?}, ...]}` | Remove several edges in one edit (a single undo step) |
| DELETE | `/api/graph/edges` | `{source, target, key?}` or `?source=&target=&key=` | Remove an edge (query params — for clients/proxies without a DELETE body) |
| POST | `/api/graph/undo` | — | Undo the last edit from the window |
| POST | `/api/graph/redo` | — | Redo an undone edit |
| POST | `/api/graph/shake` | — | Ask all open browsers to run "Shake" (unpin + physics on + restart). No graph change, no history entry; returns the current revision |

Status codes:

- `404` — node/edge not found;
- `400` — invalid color; invalid id (`/`, `\`, >200 chars); non-empty `key` for a simple graph;
- `409` — node or edge already exists (including a `str(id)` collision, e.g. int `42` vs `"42"`, or a duplicate multiedge key); an operation on a parallel edge without `key` is ambiguous; nothing to undo/redo; undo
  is impossible because the graph was changed externally;
- `401` — token missing or invalid (only when the app was created with `token=...` / started with `--token`);
- `422` — `DELETE /edges` has no `source`/`target` in either body or query.

---

## Export and import

`GET /api/graph/export?format=...` serializes the **whole** graph from `store.graph`
(not the currently visible view) under the store lock:

| `format` | File | Notes |
|---|---|---|
| `graphml` | `graph.graphml` | Universal exchange; list/dict attributes are stored as JSON strings |
| `gexf` | `graph.gexf` | Handy for Gephi |
| `gml` | `graph.gml` | Plain text; GML-invalid attribute names get the `g_` prefix |
| `json` | `graph.json` | `nx.node_link_data`: `nodes`, `links`, `directed`, `multigraph`, `graph` |
| `csv` | `graph-csv.zip` | Two files: `nodes.csv` (`id`, `label`, attributes) and `edges.csv` (`source`, `target`, `key` in multigraphs, attributes); UTF-8 with BOM |

PNG is exported on the client via the "Export ▾ → PNG" button: the active
view (2D or 3D) is captured with the background. The 2D canvas is composited with the background into a separate canvas,
the 3D renderer is created with `preserveDrawingBuffer`.

### Import

The `Import` button left of `Export` opens a file picker (`.graphml`, `.gexf`,
`.gml`, `.json`). `POST /api/graph/import` with `{filename, content}` (file
content as text) fully **replaces** the graph in the same object (`app.state.graph`
and your `G` stay valid) and broadcasts the new revision to SSE subscribers.

- The undo/redo history is cleared on import and on type conversion — replacing the whole graph or its type cannot
  be expressed as granular operations;
- types must match: a directed/multigraph graph only imports into the same kind
  (`400` otherwise — create the server with `nx.DiGraph`/`nx.MultiGraph`, convert the
  current graph first, or import with `convert: true`);
- file limit — 10 MB (`413`); pickle (`.gpickle`/`.pkl`) via the browser is
  forbidden because it executes code (CLI only, with `--allow-pickle`).

---

## CLI

```
grapheye [--config FILE] [--host HOST] [--port PORT] [--graph FILE] [--open] [--quiet]
```

| Flag | Default | Description |
|---|---|---|
| `--config` | — | JSON settings file `{host, port, graph, open, token, allow_pickle}` |
| `--host` | `127.0.0.1` | Interface address |
| `--port` | `8000` | Port |
| `--graph` | empty graph | `.graphml` / `.gexf` / `.gml` / `.gpickle` / `.pkl` file |
| `--open` / `--no-open` | off | Open/do not open the browser (overrides the config) |
| `--token` | — | Token for `/api/*` (also `GRAPHEYE_TOKEN`) |
| `--allow-pickle` | off | Allow loading `.gpickle`/`.pkl` |
| `-q`, `--quiet` | off | Suppress uvicorn logs: access log and INFO-level messages |
| `--version` | — | Show the version |

Settings priority: **CLI > JSON config > environment variables > defaults**.

Environment variables: `GRAPHEYE_HOST`, `GRAPHEYE_PORT`, `GRAPHEYE_GRAPH`,
`GRAPHEYE_OPEN`, `GRAPHEYE_TOKEN`, `GRAPHEYE_ALLOW_PICKLE`.

```bash
grapheye --host 0.0.0.0 --port 9000 --graph graph.graphml --open
GRAPHEYE_HOST=0.0.0.0 GRAPHEYE_PORT=9000 grapheye
grapheye --config grapheye.json
grapheye --quiet
```

Example `grapheye.json`:

```json
{"host": "0.0.0.0", "port": 9000, "graph": "graph.graphml", "open": true, "token": "secret"}
```

Helper functions in `grapheye.cli`: `load_config(path) -> dict` (reads and
filters the JSON config), `resolve_options(args, cfg, env) -> dict` (priority
CLI > config > env > defaults), `load_graph_file(path, allow_pickle=False) -> nx.Graph` (by extension;
`sys.exit` on an unsupported format).

---

## Synchronization model

- The server keeps the passed networkx graph **as the single source of truth** —
  no copies.
- Edits from the browser window mutate the graph directly (via the REST API).
- Window edits arrive instantly over SSE (`GET /api/graph/events`,
  heartbeat `: ping` every 15 s).
- While there are SSE subscribers, the server itself re-checks the `fingerprint` every 3 s and, if
  the graph changed outside the API (e.g. `G.add_edge(...)` in a cell after
  `show(G)`), broadcasts the new revision. This picks up code changes without
  client-side polling.
- In Jupyter, `show(..., instant_sync=True)` additionally registers a
  `post_run_cell` hook: right after cell execution the server re-checks the revision and
  broadcasts it if the graph changed. This removes the three-second delay; without
  changes there are no extra SSE events. For manual sync from anywhere
  you can still call `app.state.hub.broadcast()`.
- On SSE disconnect the client reconnects with backoff and, until the connection
  recovers, polls `/api/graph/revision` every 3 s.
- On server shutdown open SSE streams are closed first, so Ctrl+C stops the server
  even with open browser tabs (plus a bounded graceful-shutdown timeout as a backstop).
- A revision (`fingerprint`) is a SHA-256 hash of the sorted nodes/edges with attributes:
  stable for equivalent graphs, changed by any edit, including a label
  or attribute change.
- Code positions are set via node attributes `x`, `y` (and `z` for 3D) — they
  arrive in the payload `attrs` and pin the node (`fx`/`fy`/`fz`) on the frontend;
  drag positions and settings are stored in `localStorage`.
  Physics is enabled by default (with continuous simulation); nodes without
  code positions get their layout from the simulation.

---

## Undo / Redo

Edits made via `GraphStore` / REST API are recorded in history
(by default up to 100 entries, configurable via `GraphStore(graph, history_limit=N)`). Each entry is an "operation / inverse operation" pair:

| Edit | Undo operation |
|---|---|
| add node | `remove_node` |
| rename | `rename` (old label) |
| change label/color | `update_node` (old label and color) |
| remove node | `restore_nodes` (node + attributes + all incident edges, including incoming edges for `DiGraph`) |
| remove several nodes | `restore_nodes` (all nodes + attributes + edges) |
| add edge | `remove_edge` |
| create hyperedge | `remove_node` (of the hub; redo — `add_hyperedge`) |
| remove edge | `add_edge` (with original attributes) |
| write positions / layout | `set_positions` (old `x`/`y`/`z`) |

Rules:

- a new edit clears the redo stack;
- `undo`/`redo` on an empty stack — `409`;
- type conversion (`convert_to` / `POST /convert`) and import clear the history — they are not undoable;
- if the graph was changed externally (outside history) and the inverse operation is impossible —
  `409` "Cannot undo: graph changed externally"; the history entry is
  not lost in that case;
- code edits (`G.add_edge(...)`) do not enter history.

---

## Limitations

- Works fully offline: three.js 0.160.0, three-spritetext 1.8.0,
  3d-force-graph 1.73.2, force-graph 1.51.4 (MIT) and d3-quadtree/d3-dispatch/d3-timer
  3.0.1 + d3-force 3.0.0 (ISC, only `forceCollide`) are vendored in
  `grapheye/static/vendor/` (attribution in `vendor/NOTICE.md`).
  Node glow is cheap sprite/canvas gradients (the "Glow" setting),
  there is no fullscreen bloom post-processing.
- The collision force (`forceCollide`) keeps nodes from overlapping:
  radius = visual node radius + 3px gap.
- Repulsion (`forceManyBody`) is limited to two link distances
  (`distanceMax`): isolated nodes without links do not fly away from the graph.
- Loading `.gpickle`/`.pkl` executes pickle and therefore trusts the file as code.
  It is forbidden by default; use `--allow-pickle` (CLI) or
  `load_graph_file(path, allow_pickle=True)` only for your own files.
- Loops (self-loops) are supported (`source == target`); a duplicate loop in a simple graph is `409`.
- A non-empty label is not required: a new node may have an empty `label`, the UI shows `id`.
- Undo/redo covers only edits from the browser window, not code changes.
- Nodes with identical `str(id)` (e.g. int `42` and string `"42"`) conflict:
  the API works with strings, creating a duplicate gives `409`; int ids resolve to
  original keys and keep their type on undo.
- Multigraphs (`MultiGraph`/`MultiDiGraph`) are supported: parallel edges
  are distinguished by `key`, fan out in the UI, and are selected/removed
  individually. The API passes keys as strings; in a simple graph `key=""`.
- Code positions (`x`/`y`/`z` via `set_positions`/`apply_layout`) are stored in the graph itself and included in exports; without writing to the graph (simulation, dragging), the layout is recomputed on reload.
