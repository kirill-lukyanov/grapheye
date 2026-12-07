# GraphEye

<p align="center"><img src="https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/grapheye/static/logo_light.svg" alt="Logo" width="200"></p>

Interactive [networkx](https://networkx.org) graph visualization in the browser: physics, mouse editing, 2D/3D modes.

The passed `networkx` graph remains the single source of truth: edits from the browser mutate the object directly, while code changes are picked up by the window automatically.

- Rendering: WebGL ([3d-force-graph](https://github.com/vasturiano/3d-force-graph) / force-graph 2D), d3-force engine
- Server: FastAPI + uvicorn
- Modes: 2D / 3D, physics simulation, mouse-based graph editing
- Fully offline: JS libraries are vendored in `grapheye/static/vendor/`

## Contents

- [Description](#description)
- [Demo](#demo)
  - [Graph types](#graph-types)
  - [Layouts](#layouts)
  - [Reactivity](#reactivity)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Documentation](#documentation)
- [License](#license)

## Description

GraphEye is a browser-based editor and viewer for networkx graphs:

- viewing and editing: nodes, edges, hyperedges, attributes, groups;
- directed / undirected graphs, multigraphs, hypergraphs (including nested ones);
- networkx layouts (spring, circular, kamada-kawai, spectral, shell, spiral, planar, and more) + local layouts (circle, grid, hierarchy, by group, sphere);
- two-way sync between code and window: SSE + graph revision check;
- undo / redo, export (GraphML, GEXF, GML, JSON, CSV, PNG), import;
- run as a CLI server or directly from Jupyter (`show`, `show_image`).

## Demo

### Graph types

Undirected / directed, graph / multigraph:

![Graph types: plain, directed, multigraph](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/graph-types.png)

See example: [`demo/directed-multigraph.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/directed-multigraph.ipynb).

Graph / hypergraph / nested hypergraph:

![Hypergraphs: plain view, hypergraph, nested hypergraph](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/hypergraphs.png)

See example: [`demo/hypergraphs.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/hypergraphs.ipynb).

A hyperedge is a node with `hyperedge=True`; links to members are plain edges from the hub. A member can itself be another hyper-hub — that is how nested hypergraphs are built. In the "Hypergraph" view areas are drawn as blob / polygon; in the "Graph" view hubs look like diamonds with links.

### Layouts

![Layouts: circle, hierarchy](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/circle_hierarchy.png)

![Layouts: group, grid](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/group_grid.png)

![Layouts: spectral, shells](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/spectral_shells.png)

![Layouts: sphere, spiral](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/sphere_spiral.png)

![Layouts: spring, kamada-kawai](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/spring_kamada-kawai.png)

![Layouts: planar](https://raw.githubusercontent.com/kirill-lukyanov/grapheye/main/assets/layouts/planar.png)

Full gallery: [`demo/layouts.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/layouts.ipynb) (circle, grid, hierarchy, by group, sphere, spiral, spring, kamada-kawai, spectral, shells, planar).

A layout is computed via networkx and written into node `x`/`y`/`z` attributes — i.e. stored in the graph itself. Hyperedge hubs are excluded from the computation: they get the centroid of their members.

### Reactivity

Edits from the window apply instantly. Code changes (`G.add_edge(...)` in a neighboring cell) are noticed by the server itself: while the editor is open, the graph revision is re-checked every 3 s and broadcast to SSE subscribers, and in Jupyter `show()` additionally installs a `post_run_cell` hook — changes appear right after cell execution.

[Watch the reactivity demo (video)](https://github.com/user-attachments/assets/5a6d6911-7da7-4d1a-a3db-20ddc1771f2b)

[Watch the reactivity demo (video)](https://github.com/user-attachments/assets/6832439b-cf88-4416-98d5-6b0d6fa77980)

See example: [`demo/reactivity.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/reactivity.ipynb).

## Installation

Requires Python ≥ 3.10.

```bash
pip install grapheye
```

For static PNGs in notebooks (via Playwright):

```bash
pip install "grapheye[image]"
python -m playwright install chromium
```

From source:

```bash
pip install -e .
```

Dependencies: `fastapi>=0.110`, `uvicorn>=0.29`, `networkx>=3.0`, `numpy>=1.24`, `scipy>=1.10`.

## Quick start

CLI — empty graph:

```bash
grapheye
# open http://127.0.0.1:8000
```

CLI — your own graph from a file:

```bash
grapheye --graph graph.graphml   # .graphml / .gexf / .gml / .gpickle / .pkl
```

Python — embed into your app:

```python
import networkx as nx
import uvicorn
from grapheye import create_app

G = nx.Graph()
G.add_node("alice", label="Alice", group="person")
G.add_node("bob", label="Bob", group="person")
G.add_edge("alice", "bob", weight=3)

uvicorn.run(create_app(G), host="127.0.0.1", port=8000)
# browser edits mutate G
```

Jupyter — graph right in a cell:

```python
from grapheye import show
import networkx as nx

G = nx.karate_club_graph()
show(G)  # iframe with the editor; stop with: server.should_exit = True
```

## Documentation

- [`docs/api.md`](https://github.com/kirill-lukyanov/grapheye/blob/main/docs/api.md) — Python API (`create_app`, `GraphStore`, `show`/`show_image`/`start_server`), payload format, REST API, CLI, synchronization model, undo/redo, limitations.
- [`docs/editing.md`](https://github.com/kirill-lukyanov/grapheye/blob/main/docs/editing.md) — working in the browser: editing, hotkeys, sidebar (Inspector / Graph / Settings / Help), view and physics settings, hypergraphs, code sync.
- Examples:
  - [`demo/directed-multigraph.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/directed-multigraph.ipynb) — directed graphs and multigraphs.
  - [`demo/hypergraphs.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/hypergraphs.ipynb) — hypergraphs and nesting.
  - [`demo/layouts.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/layouts.ipynb) — layout gallery.
  - [`demo/reactivity.ipynb`](https://github.com/kirill-lukyanov/grapheye/blob/main/demo/reactivity.ipynb) — "code ↔ window" reactivity.

## License

MIT, see [LICENSE](https://github.com/kirill-lukyanov/grapheye/blob/main/LICENSE).
