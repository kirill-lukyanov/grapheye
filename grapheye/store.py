"""GraphStore: networkx graph mutations, history and payload serialization."""

from __future__ import annotations

import math
import threading
from collections import deque
from collections.abc import Hashable
from copy import deepcopy
from typing import Any

import networkx as nx
from fastapi import HTTPException

from .export import export_graph
from .history import (
    AddEdgeOp,
    AddEdgesOp,
    AddHyperedgeOp,
    AddNodeOp,
    NodeSnapshot,
    RemoveEdgeOp,
    RemoveEdgesOp,
    RemoveNodeOp,
    RemoveNodesOp,
    RenameNodeOp,
    ReplaceEdgeAttrsOp,
    ReplaceEdgesAttrsOp,
    ReplaceNodeAttrsOp,
    ReplaceNodesAttrsOp,
    RestoreNodesOp,
    SetPositionsOp,
    UndoConflict,
    incident_edges,
)
from .serialization import fingerprint, jsonable
from .validation import (
    is_hyper_attrs,
    normalize_color,
    normalize_hyperedge,
    validate_new_id,
)

# Sentinels for attribute patching (None is a valid value, but here it means
# removing the key, so "missing" and "remove" are distinguished explicitly).
_MISSING = object()
_REMOVE = object()


class GraphStore:
    """Wrapper around a networkx graph: validated mutations, undo/redo, payload.

    The API works with string IDs (frontend/URL), while networkx itself accepts
    any hashable (for example int). For compatibility, incoming string IDs are
    resolved to the original keys (_resolve); new string IDs must not collide
    in str-space with existing ones.
    """

    SUPPORTED_LAYOUTS = (
        "spring",
        "circular",
        "kamada_kawai",
        "spectral",
        "shell",
        "spiral",
        "random",
        "planar",
    )

    def __init__(self, graph: nx.Graph | None = None, history_limit: int = 100) -> None:
        self.graph = graph if graph is not None else nx.Graph()
        self._undo: list[tuple[Any, Any]] = []
        self._redo: list[tuple[Any, Any]] = []
        self._history_limit = max(1, int(history_limit))
        self._lock = threading.RLock()
        self._str_index: dict[str, Hashable] = {}
        self._stats_cache: tuple[str, dict] | None = None

    # -- id helpers ------------------------------------------------------
    def _rebuild_str_index(self) -> None:
        index: dict[str, Hashable] = {}
        ambiguous: set[str] = set()
        for node in self.graph.nodes:
            text = str(node)
            if text in index:
                ambiguous.add(text)
            else:
                index[text] = node
        for text in ambiguous:
            index.pop(text, None)
        self._str_index = index

    def _invalidate_index(self) -> None:
        self._str_index = {}

    def _resolve(self, node_id: str) -> Hashable:
        g = self.graph
        if node_id in g:
            return node_id
        cached = self._str_index.get(node_id)
        if cached is not None and cached in g:
            return cached
        # The index may be stale after a direct graph edit. Iterate only on a
        # miss and rebuild the cache immediately.
        for node in g.nodes:
            if str(node) == node_id:
                self._rebuild_str_index()
                return node
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")

    def _str_collision(self, node_id: str) -> bool:
        if node_id in self.graph:
            return True
        return any(str(node) == node_id for node in self.graph.nodes)

    def _str_collision_excluding(self, node_id: str, exclude: Hashable) -> bool:
        """String ID collision, excluding the node being renamed."""
        for node in self.graph.nodes:
            if node != exclude and str(node) == node_id:
                return True
        return False

    @staticmethod
    def _rename_key(old: Hashable, new_id: str) -> Hashable:
        """Preserve the key type (int/float) when possible, otherwise use a string."""
        if isinstance(old, bool):
            return new_id
        if isinstance(old, int):
            try:
                candidate = int(new_id)
            except ValueError:
                return new_id
            return candidate if str(candidate) == new_id else new_id
        if isinstance(old, float):
            try:
                candidate = float(new_id)
            except ValueError:
                return new_id
            return candidate if str(candidate) == new_id else new_id
        return new_id

    # -- history ---------------------------------------------------------
    def _record(self, undo_op: Any, redo_op: Any) -> None:
        self._undo.append((undo_op, redo_op))
        if len(self._undo) > self._history_limit:
            self._undo.pop(0)
        self._redo.clear()

    def _undo_redo(self, stack: list, target: list, empty_detail: str, error_detail: str) -> dict:
        if not stack:
            raise HTTPException(status_code=409, detail=empty_detail)
        apply_op, inverse_op = stack[-1]
        try:
            apply_op.apply(self.graph)
        except (UndoConflict, KeyError, nx.NetworkXError) as exc:
            # Do NOT remove the entry: the user can fix the external edit and
            # retry undo/redo. History is never lost.
            raise HTTPException(status_code=409, detail=error_detail) from exc
        stack.pop()
        target.append((inverse_op, apply_op))
        self._invalidate_index()
        return self.payload()

    def undo(self) -> dict:
        with self._lock:
            return self._undo_redo(
                self._undo,
                self._redo,
                "Nothing to undo",
                "Cannot undo: the graph was changed externally",
            )

    def redo(self) -> dict:
        with self._lock:
            return self._undo_redo(
                self._redo,
                self._undo,
                "Nothing to redo",
                "Cannot redo: the graph was changed externally",
            )

    def payload(self) -> dict:
        with self._lock:
            g = self.graph
            multi = g.is_multigraph()
            nodes = [
                {
                    "id": str(node),
                    "label": str(g.nodes[node].get("label") or ""),
                    "attrs": {k: jsonable(v) for k, v in g.nodes[node].items() if k != "label"},
                    "hyper": is_hyper_attrs(g.nodes[node]),
                    "degree": int(g.degree(node)),
                }
                for node in g.nodes
            ]
            if multi:
                links = [
                    {
                        "source": str(u),
                        "target": str(v),
                        "key": str(key),
                        "attrs": {k: jsonable(val) for k, val in data.items()},
                    }
                    for u, v, key, data in g.edges(keys=True, data=True)
                ]
            else:
                links = [
                    {
                        "source": str(u),
                        "target": str(v),
                        "key": "",
                        "attrs": {k: jsonable(val) for k, val in data.items()},
                    }
                    for u, v, data in g.edges(data=True)
                ]
            return {
                "nodes": nodes,
                "links": links,
                "stats": {"nodes": g.number_of_nodes(), "edges": g.number_of_edges()},
                "directed": g.is_directed(),
                "multigraph": multi,
                "canUndo": len(self._undo) > 0,
                "canRedo": len(self._redo) > 0,
                "revision": fingerprint(g),
            }

    def fingerprint(self) -> str:
        with self._lock:
            return fingerprint(self.graph)

    def stats(self) -> dict:
        """Compact structure summary: graph type and connected components.

        The result is cached by revision: components are computed only when
        the graph changes. For directed graphs these are weakly connected components.
        """
        with self._lock:
            g = self.graph
            rev = fingerprint(g)
            if self._stats_cache is not None and self._stats_cache[0] == rev:
                return deepcopy(self._stats_cache[1])
            if g.is_directed():
                sizes = [len(c) for c in nx.weakly_connected_components(g)]
            else:
                sizes = [len(c) for c in nx.connected_components(g)]
            sizes.sort(reverse=True)
            hyper_nodes = {n for n in g.nodes if is_hyper_attrs(g.nodes[n])}
            edge_pairs = ((u, v) for u, v in g.edges(keys=False)) if g.is_multigraph() else g.edges
            result = {
                "revision": rev,
                "nodes": g.number_of_nodes(),
                "edges": g.number_of_edges(),
                "directed": g.is_directed(),
                "multigraph": g.is_multigraph(),
                "hyper": bool(hyper_nodes),
                # An edge between two hubs is a nested hyperedge.
                "nested": any(u in hyper_nodes and v in hyper_nodes for u, v in edge_pairs),
                "components": {
                    "count": len(sizes),
                    "largest": sizes[0] if sizes else 0,
                    "sizes": sizes,
                },
            }
            self._stats_cache = (rev, result)
            return deepcopy(result)

    def export(self, fmt: str) -> tuple[bytes, str, str]:
        """Export the graph under lock: (data, media_type, filename)."""
        with self._lock:
            return export_graph(self.graph, fmt)

    def replace_graph(self, graph: nx.Graph, convert: bool = False) -> dict:
        """Replace the whole graph in place (import from a file).

        Object identity is preserved: code holding `store.graph` (or the
        original `G`) keeps working. Undo/redo history is cleared — a full
        replacement cannot be expressed as granular operations.
        With `convert=True`, a type mismatch (directed/multigraph) converts
        the incoming graph to the current type instead of raising 400.
        """
        with self._lock:
            g = self.graph
            if (graph.is_directed(), graph.is_multigraph()) != (g.is_directed(), g.is_multigraph()):
                if convert:
                    graph = self.convert_graph(graph, g.is_directed(), g.is_multigraph())
                else:
                    raise HTTPException(
                        status_code=400,
                        detail="Imported graph type (directed/multigraph) does not match "
                        "the current graph: start the server with a graph of the same type "
                        "or import with convert=true",
                    )
            g.clear()
            g.graph.update(graph.graph)
            g.add_nodes_from(graph.nodes(data=True))
            if g.is_multigraph():
                g.add_edges_from(
                    (u, v, key, data) for u, v, key, data in graph.edges(keys=True, data=True)
                )
            else:
                g.add_edges_from(graph.edges(data=True))
            self._undo.clear()
            self._redo.clear()
            self._invalidate_index()
            self._stats_cache = None
            return self.payload()

    @staticmethod
    def _target_class(directed: bool, multigraph: bool) -> type:
        if directed:
            return nx.MultiDiGraph if multigraph else nx.DiGraph
        return nx.MultiGraph if multigraph else nx.Graph

    @classmethod
    def convert_graph(cls, source: nx.Graph, directed: bool, multigraph: bool) -> nx.Graph:
        """Build a new graph of the target type with copied nodes, edges and attributes.

        Explicit conversion policies (no silent magic):
        - undirected -> directed: each edge becomes a single directed edge.
          Membership edges are oriented hub-first (hub-hub edges from the
          later-added hub, preserving nesting); other edges keep stored order.
        - directed -> undirected: reciprocal pairs merge into one edge (first kept).
        - simple -> multigraph: lossless, keys are assigned automatically.
        - multigraph -> simple: parallel edges merge into one (first-inserted kept).
        """
        directed = bool(directed)
        multigraph = bool(multigraph)
        result = cls._target_class(directed, multigraph)()
        result.graph.update(source.graph)
        result.add_nodes_from((n, dict(data)) for n, data in source.nodes(data=True))
        if source.is_multigraph():
            raw = [(u, v, k, dict(d)) for u, v, k, d in source.edges(keys=True, data=True)]
        else:
            raw = [(u, v, None, dict(d)) for u, v, d in source.edges(data=True)]
        order = {node: i for i, node in enumerate(source.nodes)}
        hubs = {n for n, d in source.nodes(data=True) if is_hyper_attrs(d)}

        def orient(u, v):
            if u in hubs and v not in hubs:
                return u, v
            if v in hubs and u not in hubs:
                return v, u
            if u in hubs and v in hubs:
                return (u, v) if order[u] >= order[v] else (v, u)
            return u, v

        pairs = (
            [(*orient(u, v), k, d) for u, v, k, d in raw]
            if (not source.is_directed() and directed)
            else [(u, v, k, d) for u, v, k, d in raw]
        )
        seen: set = set()
        for u, v, k, d in pairs:
            if multigraph:
                existing = result.get_edge_data(u, v, default={})
                if k is None or k in existing or any(str(x) == str(k) for x in existing):
                    taken = {str(x) for x in existing}
                    fresh = 0
                    while fresh in existing or str(fresh) in taken:
                        fresh += 1
                    k = fresh
                result.add_edge(u, v, k, **d)
            else:
                marker = (u, v) if directed else frozenset((u, v))
                if marker in seen:
                    continue
                seen.add(marker)
                result.add_edge(u, v, **d)
        return result

    def convert_to(self, directed: bool | None = None, multigraph: bool | None = None) -> dict:
        """Convert the store to another graph type (directed/multigraph).

        Unspecified flags keep the current type; a no-op returns the payload
        without a history entry. Otherwise the graph object is replaced (read
        back `store.graph` / `app.state.graph` afterwards) and undo/redo
        history is cleared. See `convert_graph` for merge policies.
        """
        with self._lock:
            g = self.graph
            new_directed = g.is_directed() if directed is None else bool(directed)
            new_multigraph = g.is_multigraph() if multigraph is None else bool(multigraph)
            if (new_directed, new_multigraph) == (g.is_directed(), g.is_multigraph()):
                return self.payload()
            self.graph = self.convert_graph(g, new_directed, new_multigraph)
            self._undo.clear()
            self._redo.clear()
            self._invalidate_index()
            self._stats_cache = None
            return self.payload()

    # -- node mutations --------------------------------------------------
    def add_node(
        self,
        node_id: str,
        label: str | None,
        color: str | None = None,
        hyperedge: bool | None = None,
    ) -> dict:
        with self._lock:
            g = self.graph
            if node_id:
                validate_new_id(node_id)
                if self._str_collision(node_id):
                    raise HTTPException(status_code=409, detail=f"Node '{node_id}' already exists")
            else:
                node_id = f"node-{g.number_of_nodes() + 1}"
                while self._str_collision(node_id):
                    node_id += "x"
            # An empty label is not stored in attributes: the UI falls back to the ID.
            final_label = (label or "").strip()
            final_color = normalize_color(color)
            final_hyper = bool(normalize_hyperedge(hyperedge))
            attrs: dict[str, Any] = {}
            if final_label:
                attrs["label"] = final_label
            if final_color:
                attrs["color"] = final_color
            if final_hyper:
                attrs["hyperedge"] = True
            AddNodeOp(node_id, attrs).apply(g)
            self._record(RemoveNodeOp(node_id), AddNodeOp(node_id, attrs))
            self._invalidate_index()
            return self.payload()

    def rename_node(self, node_id: str, label: str | None) -> dict:
        """Library API (in REST it is covered by PUT update_node)."""
        with self._lock:
            g = self.graph
            key = self._resolve(node_id)
            old_label = str(g.nodes[key].get("label", key))
            new_label = label or old_label
            if new_label == old_label:
                return self.payload()
            old_op = ReplaceNodeAttrsOp(key, ("label",), {"label": old_label})
            new_op = ReplaceNodeAttrsOp(key, ("label",), {"label": new_label})
            new_op.apply(g)
            self._record(old_op, new_op)
            return self.payload()

    _RESERVED_NODE_KEYS = frozenset({"label", "color", "hyperedge"})

    def update_node(
        self,
        node_id: str,
        label: str | None = None,
        color: str | None = None,
        hyperedge: bool | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> tuple[dict, bool]:
        """Update the label, color, hyperedge flag and/or node attributes.

        label=None keeps the label; color=None keeps the color,
        color="" removes the color (falls back to the group or default color).
        hyperedge=None keeps the flag; True/False sets or clears it.
        attrs=None leaves attributes untouched; a None value removes the key.
        Returns (payload, changed).
        """
        with self._lock:
            g = self.graph
            key = self._resolve(node_id)
            old_label = str(g.nodes[key].get("label", key))
            # label="" resets the label (UI shows the ID), label=None leaves it.
            new_label = old_label if label is None else label.strip()
            old_color = g.nodes[key].get("color")
            new_color = normalize_color(color) if color is not None else old_color
            old_hyper = is_hyper_attrs(g.nodes[key])
            new_hyper_value = normalize_hyperedge(hyperedge)
            new_hyper = old_hyper if new_hyper_value is None else new_hyper_value

            # key -> new value; _REMOVE means the key should be removed.
            changes: dict[str, Any] = {}
            if new_label != old_label:
                changes["label"] = new_label if new_label else _REMOVE
            if new_color != old_color:
                changes["color"] = new_color if new_color is not None else _REMOVE
            if new_hyper != old_hyper:
                changes["hyperedge"] = True if new_hyper else _REMOVE
            for attr_key, value in (attrs or {}).items():
                if attr_key in self._RESERVED_NODE_KEYS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Attribute {attr_key!r} is set through a separate request field",
                    )
                current = g.nodes[key].get(attr_key, _MISSING)
                if value is None:
                    if current is not _MISSING:
                        changes[attr_key] = _REMOVE
                elif current is _MISSING or current != value:
                    changes[attr_key] = value
            if not changes:
                return self.payload(), False

            keys = tuple(changes)
            old_attrs = {k: g.nodes[key][k] for k in keys if k in g.nodes[key]}
            new_attrs = {k: v for k, v in changes.items() if v is not _REMOVE}
            old_op = ReplaceNodeAttrsOp(key, keys, old_attrs)
            new_op = ReplaceNodeAttrsOp(key, keys, new_attrs)
            new_op.apply(g)
            self._record(old_op, new_op)
            return self.payload(), True

    def update_nodes(
        self,
        ids: list[str],
        label: str | None = None,
        color: str | None = None,
        hyperedge: bool | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> tuple[dict, bool]:
        """Update several nodes in one atomic edit (a single undo step).

        Field semantics match update_node: None keeps the value, "" resets
        label/color, hyperedge None keeps the flag. attrs is a patch applied
        to every node (None removes the key where present). Nodes without
        any change are skipped; if none changes, returns (payload, False).
        """
        with self._lock:
            g = self.graph
            if not ids:
                raise HTTPException(status_code=400, detail="Node list is empty")
            unique_ids = list(dict.fromkeys(ids))
            resolved: list[Hashable] = []
            missing: list[str] = []
            for raw in unique_ids:
                try:
                    resolved.append(self._resolve(raw))
                except HTTPException:
                    missing.append(raw)
            if missing:
                raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
            seen: set[Hashable] = set()
            uniq: list[Hashable] = []
            for key in resolved:
                if key not in seen:
                    seen.add(key)
                    uniq.append(key)
            if label is not None:
                label = label.strip()
            new_color = normalize_color(color) if color is not None else _MISSING
            new_hyper_value = normalize_hyperedge(hyperedge)
            for attr_key in attrs or {}:
                if attr_key in self._RESERVED_NODE_KEYS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Attribute {attr_key!r} is set through a separate request field",
                    )
            old_items: list[tuple[Hashable, tuple[str, ...], dict[str, Any]]] = []
            new_items: list[tuple[Hashable, tuple[str, ...], dict[str, Any]]] = []
            for key in uniq:
                old_label = str(g.nodes[key].get("label", key))
                new_label = old_label if label is None else label
                old_color = g.nodes[key].get("color")
                norm_color = old_color if new_color is _MISSING else new_color
                old_hyper = is_hyper_attrs(g.nodes[key])
                new_hyper = old_hyper if new_hyper_value is None else new_hyper_value
                changes: dict[str, Any] = {}
                if new_label != old_label:
                    changes["label"] = new_label if new_label else _REMOVE
                if norm_color != old_color:
                    changes["color"] = norm_color if norm_color is not None else _REMOVE
                if new_hyper != old_hyper:
                    changes["hyperedge"] = True if new_hyper else _REMOVE
                for attr_key, value in (attrs or {}).items():
                    current = g.nodes[key].get(attr_key, _MISSING)
                    if value is None:
                        if current is not _MISSING:
                            changes[attr_key] = _REMOVE
                    elif current is _MISSING or current != value:
                        changes[attr_key] = value
                if not changes:
                    continue
                keys = tuple(changes)
                old_attrs = {k: g.nodes[key][k] for k in keys if k in g.nodes[key]}
                new_attrs = {k: v for k, v in changes.items() if v is not _REMOVE}
                old_items.append((key, keys, old_attrs))
                new_items.append((key, keys, new_attrs))
            if not new_items:
                return self.payload(), False
            old_op = ReplaceNodesAttrsOp(tuple(old_items))
            new_op = ReplaceNodesAttrsOp(tuple(new_items))
            new_op.apply(g)
            self._record(old_op, new_op)
            return self.payload(), True

    def rename_node_id(self, node_id: str, new_id: str) -> tuple[dict, bool]:
        """Change the node ID while preserving attributes, edges and hyperedge membership.

        For int/float the key type is preserved if the new ID converts to it
        without changing its string representation; otherwise the key becomes a string.
        """
        with self._lock:
            g = self.graph
            old_key = self._resolve(node_id)
            target = str(new_id or "").strip()
            if not target:
                raise HTTPException(status_code=400, detail="Node ID cannot be empty")
            validate_new_id(target)
            new_key = self._rename_key(old_key, target)
            if new_key == old_key:
                return self.payload(), False
            if new_key in g or self._str_collision_excluding(target, old_key):
                raise HTTPException(status_code=409, detail=f"Node '{target}' already exists")
            forward = RenameNodeOp(old_key, new_key)
            backward = RenameNodeOp(new_key, old_key)
            forward.apply(g)
            self._record(backward, forward)
            self._invalidate_index()
            return self.payload(), True

    def add_hyperedge(
        self,
        members: list[str],
        hub_id: str = "",
        label: str | None = None,
        color: str | None = None,
        weight: float | None = None,
    ) -> dict:
        """Create a hyperedge in one atomic edit (a single undo step).

        The hub is a special node with hyperedge=True; membership is
        represented by hub->member edges. Deleting the hub with a regular
        DELETE keeps the members (removes the hyperedge). A member can be
        another hyperedge, which yields a nested hypergraph (not a
        set-theoretic SuperHyperGraph).
        """
        with self._lock:
            g = self.graph
            if not members:
                raise HTTPException(status_code=400, detail="A hyperedge requires at least one member")
            unique_raw = list(dict.fromkeys(members))
            resolved: list[Hashable] = []
            missing: list[str] = []
            for raw in unique_raw:
                try:
                    resolved.append(self._resolve(raw))
                except HTTPException:
                    missing.append(raw)
            if missing:
                raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
            seen: set[Hashable] = set()
            uniq: list[Hashable] = []
            for key in resolved:
                if key not in seen:
                    seen.add(key)
                    uniq.append(key)
            if not uniq:
                raise HTTPException(status_code=400, detail="A hyperedge requires at least one member")
            if hub_id:
                validate_new_id(hub_id)
                if self._str_collision(hub_id):
                    raise HTTPException(status_code=409, detail=f"Node '{hub_id}' already exists")
            else:
                hub_id = f"hyper-{g.number_of_nodes() + 1}"
                while self._str_collision(hub_id):
                    hub_id += "x"
            final_label = (label or "").strip()
            final_color = normalize_color(color)
            hub_attrs: dict[str, Any] = {"hyperedge": True}
            if final_label:
                hub_attrs["label"] = final_label
            if final_color:
                hub_attrs["color"] = final_color
            member_attrs: dict[str, Any] = {}
            if weight is not None:
                hub_attrs["weight"] = weight
                member_attrs["weight"] = weight
            member_pairs = tuple((key, dict(member_attrs)) for key in uniq)
            new_op = AddHyperedgeOp(hub_id, hub_attrs, member_pairs)
            new_op.apply(g)
            self._record(RemoveNodeOp(hub_id), new_op)
            self._invalidate_index()
            return self.payload()

    def remove_node(self, node_id: str) -> dict:
        with self._lock:
            g = self.graph
            key = self._resolve(node_id)
            snapshot = NodeSnapshot(key, dict(g.nodes[key]), tuple(incident_edges(g, key)))
            RemoveNodeOp(key).apply(g)
            self._record(RestoreNodesOp((snapshot,)), RemoveNodeOp(key))
            self._invalidate_index()
            return self.payload()

    def remove_nodes(self, ids: list[str]) -> dict:
        """Delete several nodes in one operation (a single undo history entry).

        Undo restores all nodes, their attributes and incident edges,
        including incoming edges for directed graphs.
        """
        with self._lock:
            g = self.graph
            if not ids:
                raise HTTPException(status_code=400, detail="Node list is empty")
            unique_ids = list(dict.fromkeys(ids))
            resolved: list[Hashable] = []
            missing: list[str] = []
            for raw in unique_ids:
                try:
                    resolved.append(self._resolve(raw))
                except HTTPException:
                    missing.append(raw)
            if missing:
                raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
            seen: set[Hashable] = set()
            uniq_resolved: list[Hashable] = []
            for key in resolved:
                if key not in seen:
                    seen.add(key)
                    uniq_resolved.append(key)
            snapshots = tuple(
                NodeSnapshot(key, dict(g.nodes[key]), tuple(incident_edges(g, key)))
                for key in uniq_resolved
            )
            RemoveNodesOp(tuple(uniq_resolved)).apply(g)
            self._record(RestoreNodesOp(snapshots), RemoveNodesOp(tuple(uniq_resolved)))
            self._invalidate_index()
            return self.payload()

    # -- edge mutations --------------------------------------------------
    def _resolve_edge_ends(self, source: str, target: str) -> tuple[Hashable, Hashable]:
        try:
            src = self._resolve(source)
        except HTTPException as exc:
            raise HTTPException(status_code=404, detail=f"Node '{source}' not found") from exc
        try:
            tgt = self._resolve(target)
        except HTTPException as exc:
            raise HTTPException(status_code=404, detail=f"Node '{target}' not found") from exc
        # Loops (source == target) are a legal networkx edge and a UI scenario
        # ("Create loop"). In a simple graph duplicates are rejected by has_edge.
        return src, tgt

    def _edge_key_for(self, source: Hashable, target: Hashable, key: Any) -> Hashable | None:
        """Resolve the key of an existing edge.

        In a simple graph the key is not needed (and a non-empty key is an
        error). In a multigraph the key is looked up first as is, then by its
        string representation (the frontend sends strings). If key is omitted
        and the pair has several edges, the operation is ambiguous.
        """
        g = self.graph
        if not g.is_multigraph():
            if key not in (None, ""):
                raise HTTPException(status_code=400, detail="Edge keys are only supported for multigraphs")
            return None
        edges = g[source][target]
        if key is not None:
            if key in edges:
                return key
            for candidate in edges:
                if str(candidate) == str(key):
                    return candidate
            return _MISSING
        keys = list(edges)
        if len(keys) == 1:
            return keys[0]
        if not keys:
            return _MISSING
        raise HTTPException(status_code=409, detail="The edge has several keys — specify key")

    @staticmethod
    def _edge_marker(g: nx.Graph, source: Hashable, target: Hashable, key: Hashable | None):
        """Edge identity for deduplicating bulk operations."""
        if g.is_directed():
            return source, target, key
        return frozenset((source, target)), key

    def _new_edge_key(
        self,
        source: Hashable,
        target: Hashable,
        key: Any,
        reserved: set[tuple[Hashable, Hashable, Hashable | None]] | None = None,
    ) -> Hashable | None:
        """Choose a key for a new edge and check for a duplicate."""
        g = self.graph
        if not g.is_multigraph():
            if key not in (None, ""):
                raise HTTPException(status_code=400, detail="Edge keys are only supported for multigraphs")
            if g.has_edge(source, target):
                raise HTTPException(status_code=409, detail="Such an edge already exists")
            return None
        edges = g.get_edge_data(source, target) or {}
        pair = (source, target) if g.is_directed() else frozenset((source, target))
        pending = {
            candidate
            for su, sv, candidate in (reserved or ())
            if candidate is not None
            and ((su, sv) if g.is_directed() else frozenset((su, sv))) == pair
        }
        if key is not None:
            if key in edges or key in pending or any(
                str(candidate) == str(key) for candidate in (*edges, *pending)
            ):
                raise HTTPException(status_code=409, detail="An edge with this key already exists")
            return key
        # networkx picks the first free non-negative int; repeat that to know
        # the key in advance for undo and a stable payload. Skip string twins
        # too: the API distinguishes keys by str(key).
        used_strings = {str(candidate) for candidate in (*edges, *pending)}
        candidate = 0
        while candidate in edges or candidate in pending or str(candidate) in used_strings:
            candidate += 1
        return candidate

    @staticmethod
    def _edge_data(g: nx.Graph, source: Hashable, target: Hashable, key: Hashable | None) -> dict:
        if g.is_multigraph() and key is not None:
            return g[source][target][key]
        return g.edges[source, target]

    def add_edge(
        self,
        source: str,
        target: str,
        weight: float | None = None,
        attrs: dict[str, Any] | None = None,
        key: Any = None,
    ) -> dict:
        with self._lock:
            g = self.graph
            src, tgt = self._resolve_edge_ends(source, target)
            edge_key = self._new_edge_key(src, tgt, key)
            data: dict[str, Any] = dict(attrs or {})
            if weight is not None:
                data["weight"] = weight
            new_op = AddEdgeOp(src, tgt, data, edge_key)
            new_op.apply(g)
            self._record(RemoveEdgeOp(src, tgt, edge_key), new_op)
            return self.payload()

    def add_edges(self, edges: list[tuple]) -> dict:
        """Add several edges in one edit (a single undo step).

        A list item is ``(source, target)``, ``(source, target, weight)``,
        ``(source, target, weight, attrs)`` or
        ``(source, target, weight, attrs, key)``.
        """
        with self._lock:
            g = self.graph
            if not edges:
                raise HTTPException(status_code=400, detail="Edge list is empty")
            resolved: list[tuple[Hashable, Hashable, dict[str, Any], Hashable | None]] = []
            seen: set[tuple] = set()
            reserved: set[tuple[Hashable, Hashable, Hashable | None]] = set()
            for edge in edges:
                source, target = edge[0], edge[1]
                weight = edge[2] if len(edge) > 2 else None
                extra = edge[3] if len(edge) > 3 else None
                key = edge[4] if len(edge) > 4 else None
                src, tgt = self._resolve_edge_ends(source, target)
                edge_key = self._new_edge_key(src, tgt, key, reserved)
                marker = self._edge_marker(g, src, tgt, edge_key)
                if marker in seen:
                    raise HTTPException(status_code=409, detail=f"Edge {source!r}—{target!r} already exists")
                seen.add(marker)
                reserved.add((src, tgt, edge_key))
                data: dict[str, Any] = dict(extra or {})
                if weight is not None:
                    data["weight"] = weight
                resolved.append((src, tgt, data, edge_key))
            new_op = AddEdgesOp(tuple(resolved))
            new_op.apply(g)
            self._record(
                RemoveEdgesOp(tuple((src, tgt, key) for src, tgt, _data, key in resolved)),
                new_op,
            )
            return self.payload()

    def remove_edge(self, source: str, target: str, key: Any = None) -> dict:
        with self._lock:
            g = self.graph
            found = self._find_edge(source, target, key)
            if found is None:
                raise HTTPException(status_code=404, detail="Edge not found")
            su, sv, edge_key = found
            attrs = dict(self._edge_data(g, su, sv, edge_key))
            RemoveEdgeOp(su, sv, edge_key).apply(g)
            self._record(AddEdgeOp(su, sv, attrs, edge_key), RemoveEdgeOp(su, sv, edge_key))
            return self.payload()

    def _find_edge(self, source: str, target: str, key: Any = None) -> tuple[Hashable, Hashable, Hashable | None] | None:
        """Find an existing edge by endpoints and (for a multigraph) key."""
        g = self.graph
        candidates: list[tuple[Hashable, Hashable]] = []
        try:
            ru = self._resolve(source)
            rv = self._resolve(target)
            if g.has_edge(ru, rv):
                candidates.append((ru, rv))
        except HTTPException:
            pass
        if not g.is_directed():
            try:
                ru = self._resolve(target)
                rv = self._resolve(source)
                if g.has_edge(ru, rv):
                    candidates.append((ru, rv))
            except HTTPException:
                pass
        for su, sv in candidates:
            edge_key = self._edge_key_for(su, sv, key)
            if edge_key is not _MISSING:
                return su, sv, edge_key
        return None

    def remove_edges(self, edges: list[tuple]) -> dict:
        """Delete several edges in one operation (a single undo step).

        An item is ``(source, target)`` or ``(source, target, key)``.
        """
        with self._lock:
            g = self.graph
            if not edges:
                raise HTTPException(status_code=400, detail="Edge list is empty")
            resolved: list[tuple[Hashable, Hashable, Hashable | None, dict[str, Any]]] = []
            seen: set[tuple] = set()
            for edge in edges:
                source, target = edge[0], edge[1]
                key = edge[2] if len(edge) > 2 else None
                found = self._find_edge(source, target, key)
                if found is None:
                    raise HTTPException(status_code=404, detail=f"Edge {source!r}—{target!r} not found")
                su, sv, edge_key = found
                marker = self._edge_marker(g, su, sv, edge_key)
                if marker in seen:
                    continue
                seen.add(marker)
                resolved.append((su, sv, edge_key, dict(self._edge_data(g, su, sv, edge_key))))
            pairs = tuple((su, sv, edge_key) for su, sv, edge_key, _attrs in resolved)
            RemoveEdgesOp(pairs).apply(g)
            self._record(
                AddEdgesOp(tuple((su, sv, attrs, edge_key) for su, sv, edge_key, attrs in resolved)),
                RemoveEdgesOp(pairs),
            )
            return self.payload()

    def update_edge(
        self,
        source: str,
        target: str,
        attrs: dict[str, Any] | None = None,
        key: Any = None,
    ) -> tuple[dict, bool]:
        """Update attributes of an existing edge (a single undo step).

        attrs is a patch: a None value removes the key. An empty patch is a no-op.
        """
        with self._lock:
            g = self.graph
            found = self._find_edge(source, target, key)
            if found is None:
                raise HTTPException(status_code=404, detail="Edge not found")
            su, sv, edge_key = found
            if not attrs:
                return self.payload(), False
            data = self._edge_data(g, su, sv, edge_key)
            changes: dict[str, Any] = {}
            for attr_key, value in attrs.items():
                current = data.get(attr_key, _MISSING)
                if value is None:
                    if current is not _MISSING:
                        changes[attr_key] = _REMOVE
                elif current is _MISSING or current != value:
                    changes[attr_key] = value
            if not changes:
                return self.payload(), False
            keys = tuple(changes)
            old_attrs = {k: data[k] for k in keys if k in data}
            new_attrs = {k: v for k, v in changes.items() if v is not _REMOVE}
            old_op = ReplaceEdgeAttrsOp(su, sv, keys, old_attrs, edge_key)
            new_op = ReplaceEdgeAttrsOp(su, sv, keys, new_attrs, edge_key)
            new_op.apply(g)
            self._record(old_op, new_op)
            return self.payload(), True

    def update_edges(
        self,
        edges: list[tuple],
        attrs: dict[str, Any] | None = None,
    ) -> tuple[dict, bool]:
        """Update several edges in one atomic edit (a single undo step).

        An item is ``(source, target)`` or ``(source, target, key)``.
        attrs is a patch applied to every edge (None removes the key where
        present). Edges without any change are skipped.
        """
        with self._lock:
            g = self.graph
            if not edges:
                raise HTTPException(status_code=400, detail="Edge list is empty")
            if not attrs:
                return self.payload(), False
            old_items: list[tuple[Hashable, Hashable, tuple[str, ...], dict[str, Any], Hashable | None]] = []
            new_items: list[tuple[Hashable, Hashable, tuple[str, ...], dict[str, Any], Hashable | None]] = []
            seen: set[tuple] = set()
            missing: list[str] = []
            for edge in edges:
                source, target = edge[0], edge[1]
                key = edge[2] if len(edge) > 2 else None
                found = self._find_edge(source, target, key)
                if found is None:
                    missing.append(f"{source!r}—{target!r}")
                    continue
                su, sv, edge_key = found
                marker = self._edge_marker(g, su, sv, edge_key)
                if marker in seen:
                    continue
                seen.add(marker)
                data = self._edge_data(g, su, sv, edge_key)
                changes: dict[str, Any] = {}
                for attr_key, value in attrs.items():
                    current = data.get(attr_key, _MISSING)
                    if value is None:
                        if current is not _MISSING:
                            changes[attr_key] = _REMOVE
                    elif current is _MISSING or current != value:
                        changes[attr_key] = value
                if not changes:
                    continue
                keys = tuple(changes)
                old_attrs = {k: data[k] for k in keys if k in data}
                new_attrs = {k: v for k, v in changes.items() if v is not _REMOVE}
                old_items.append((su, sv, keys, old_attrs, edge_key))
                new_items.append((su, sv, keys, new_attrs, edge_key))
            if missing:
                raise HTTPException(status_code=404, detail=f"Edges not found: {', '.join(missing)}")
            if not new_items:
                return self.payload(), False
            old_op = ReplaceEdgesAttrsOp(tuple(old_items))
            new_op = ReplaceEdgesAttrsOp(tuple(new_items))
            new_op.apply(g)
            self._record(old_op, new_op)
            return self.payload(), True

    # -- layouts / positions --------------------------------------------
    @staticmethod
    def _hyper_leaf_members(g: nx.Graph, hubs: set[Hashable]) -> dict[Hashable, set[Hashable]]:
        """Effective non-hub members of each hyperedge.

        Mirrors collectHyperNesting in the frontend: an edge between two hubs
        defines nesting (in a directed graph by direction, otherwise the hub
        added later is considered the parent), so the parent centroid includes
        leaves of the whole subtree, not just direct neighbors.
        """
        if not hubs:
            return {}
        order = {node: i for i, node in enumerate(g.nodes)}
        direct: dict[Hashable, set[Hashable]] = {hub: set() for hub in hubs}
        pairs: dict[tuple[Hashable, Hashable], dict] = {}
        edges = ((u, v) for u, v, _key in g.edges(keys=True)) if g.is_multigraph() else g.edges()
        for u, v in edges:
            if u == v:
                continue
            u_hyper = u in hubs
            v_hyper = v in hubs
            if u_hyper and v_hyper:
                # The pair is stored in insertion order to avoid comparing
                # Hashables of different types directly.
                a, b = (u, v) if order[u] <= order[v] else (v, u)
                pair = pairs.setdefault((a, b), {"arcs": set(), "undirected": False})
                if g.is_directed():
                    pair["arcs"].add((u, v))
                else:
                    pair["undirected"] = True
            elif u_hyper:
                direct[u].add(v)
            elif v_hyper:
                direct[v].add(u)

        children: dict[Hashable, set[Hashable]] = {hub: set() for hub in hubs}
        for (a, b), pair in pairs.items():
            if g.is_directed() and not pair["undirected"] and len(pair["arcs"]) == 1:
                parent, child = next(iter(pair["arcs"]))
            else:
                # Opposite arcs and an undirected graph: the later hub is the
                # parent (same as in the frontend).
                parent, child = (a, b) if order[a] > order[b] else (b, a)
            if parent != child:
                children.setdefault(parent, set()).add(child)

        resolved: dict[Hashable, set[Hashable]] = {}

        def resolve(hub: Hashable, stack: set[Hashable]) -> set[Hashable]:
            if hub in resolved:
                return resolved[hub]
            if hub in stack:
                return set()
            stack.add(hub)
            leaves = set(direct.get(hub, ()))
            for child in children.get(hub, ()):
                leaves |= resolve(child, stack)
            stack.remove(hub)
            resolved[hub] = leaves
            return leaves

        for hub in hubs:
            resolve(hub, set())
        return resolved

    @staticmethod
    def _snapshot_xyz(g: nx.Graph, keys: list[Hashable]) -> dict:
        snap: dict = {}
        for key in keys:
            snap[key] = {k: g.nodes[key][k] for k in ("x", "y", "z") if k in g.nodes[key]}
        return snap

    def set_positions(self, positions: dict[str, list[float] | tuple]) -> dict:
        """Write explicit positions into x/y/z attributes (a single undo step).

        positions: {str_id: [x, y] | [x, y, z]}. Coordinates must be finite numbers.
        """
        with self._lock:
            g = self.graph
            if not positions:
                raise HTTPException(status_code=400, detail="Position list is empty")
            resolved: dict[Hashable, list[float]] = {}
            missing: list[str] = []
            invalid: list[str] = []
            for raw_id, coords in positions.items():
                try:
                    key = self._resolve(raw_id)
                except HTTPException:
                    missing.append(raw_id)
                    continue
                try:
                    vals = [float(v) for v in coords]
                except (TypeError, ValueError):
                    invalid.append(raw_id)
                    continue
                if len(vals) not in (2, 3) or not all(math.isfinite(v) for v in vals):
                    invalid.append(raw_id)
                    continue
                resolved[key] = vals
            if missing:
                raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
            if invalid:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid coordinates for: {', '.join(invalid)} "
                    "(expected [x, y] or [x, y, z] with finite numbers)",
                )
            if not resolved:
                raise HTTPException(status_code=400, detail="Position list is empty")
            keys = list(resolved)
            old = self._snapshot_xyz(g, keys)
            new: dict = {}
            for key, vals in resolved.items():
                new[key] = {"x": vals[0], "y": vals[1], "z": vals[2] if len(vals) > 2 else 0}
            SetPositionsOp(new).apply(g)
            self._record(SetPositionsOp(old), SetPositionsOp(new))
            return self.payload()

    def clear_positions(self, nodes: list[str] | None = None) -> dict:
        """Delete x/y/z from nodes (all or the specified ones) — a single undo step.

        Server-side layouts and set_positions write positions into graph
        attributes, so the frontend treats nodes as code-pinned (__codePosKey)
        and local layouts skip them. Clearing removes this restriction; an
        empty position list does not create an extra history entry.
        """
        with self._lock:
            g = self.graph
            if nodes is not None:
                if not nodes:
                    raise HTTPException(status_code=400, detail="Node list is empty")
                selected: list[Hashable] = []
                missing: list[str] = []
                seen: set[Hashable] = set()
                for raw in nodes:
                    try:
                        key = self._resolve(raw)
                    except HTTPException:
                        missing.append(raw)
                        continue
                    if key not in seen:
                        seen.add(key)
                        selected.append(key)
                if missing:
                    raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
                keys = selected
            else:
                keys = list(g.nodes)
            with_pos = [key for key in keys if any(k in g.nodes[key] for k in ("x", "y", "z"))]
            if not with_pos:
                return self.payload()
            old = self._snapshot_xyz(g, with_pos)
            new = {key: {} for key in with_pos}
            SetPositionsOp(new).apply(g)
            self._record(SetPositionsOp(old), SetPositionsOp(new))
            return self.payload()

    @staticmethod
    def _shell_layers(g: nx.Graph) -> list[list[Hashable]]:
        """BFS layers for "Shells": the center is the most connected node of the component.

        Edge direction is ignored (as in the local hierarchy): a layer is the
        distance along undirected adjacency. Nodes of the same depth from
        different components end up in the same shell. This gives shell_layout
        meaningful concentric rings instead of one large circle.
        """
        if g.number_of_nodes() == 0:
            return []
        undirected = g.to_undirected(as_view=True) if g.is_directed() else g
        order = {node: i for i, node in enumerate(g.nodes)}
        roots = sorted(g.nodes, key=lambda node: (-int(g.degree(node)), order[node]))
        visited: set[Hashable] = set()
        layers: list[list[Hashable]] = []
        for root in roots:
            if root in visited:
                continue
            visited.add(root)
            queue = deque([(root, 0)])
            while queue:
                node, depth = queue.popleft()
                if depth == len(layers):
                    layers.append([])
                layers[depth].append(node)
                for neighbor in undirected.neighbors(node):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append((neighbor, depth + 1))
        return layers

    def _compute_layout(
        self,
        name: str,
        scale: float,
        seed: int,
        work: nx.Graph,
        dim: int | None = None,
    ) -> dict:
        supports_3d = name in ("spring", "kamada_kawai", "spectral")
        if dim is None:
            layout_dim = 3 if supports_3d else 2
        else:
            try:
                layout_dim = int(dim)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="Invalid layout dimensionality (must be 2 or 3)") from exc
            if layout_dim not in (2, 3):
                raise HTTPException(status_code=400, detail="Invalid layout dimensionality (must be 2 or 3)")
            if not supports_3d and layout_dim != 2:
                raise HTTPException(
                    status_code=400,
                    detail=f"Layout {name!r} only supports 2D",
                )
        if name == "spring":
            return nx.spring_layout(work, dim=layout_dim, scale=scale, seed=seed)
        if name == "circular":
            return nx.circular_layout(work, dim=2, scale=scale)
        if name == "kamada_kawai":
            return nx.kamada_kawai_layout(work, dim=layout_dim, scale=scale)
        if name == "spectral":
            return nx.spectral_layout(work, dim=layout_dim, scale=scale)
        if name == "shell":
            return nx.shell_layout(work, nlist=self._shell_layers(work), dim=2, scale=scale)
        if name == "spiral":
            return nx.spiral_layout(work, scale=scale)
        if name == "random":
            pos = nx.random_layout(work, center=(0, 0), seed=seed)
            # random_layout returns [0,1) — stretch to [-scale, scale].
            return {node: ((point - 0.5) * 2 * scale) for node, point in pos.items()}
        if name == "planar":
            return nx.planar_layout(work, scale=scale)
        raise HTTPException(status_code=400, detail=f"Unknown layout: {name!r}")

    def apply_layout(
        self,
        name: str,
        scale: float | None = None,
        seed: int | None = None,
        nodes: list[str] | None = None,
        dim: int | None = None,
    ) -> dict:
        """Compute a networkx layout and write it to x/y/z (a single undo step).

        scale is the half-size of the area (300 by default for the graph viewport),
        seed is for determinism (0 by default where supported).
        nodes restricts writing to a subset of IDs (computed on the graph
        without hubs for context, written only for the selected ones).
        dim is 2 or 3 for spring/kamada_kawai/spectral; shell/planar and
        the rest are always 2D. Without dim the historical behavior applies
        (3D for spring/kamada_kawai/spectral).

        Hyperhubs (hyperedge=True) do not participate in the networkx
        computation: membership spokes must not stretch the layout. Their
        position is the centroid of effective members (leaves of nested
        hyperedges). Hubs are written if they are in nodes; the frontend adds
        the hubs of selected members there.

        The computation runs on a copy of the graph outside the lock so a long
        layout does not block GET /api/graph and edits from other tabs.
        """
        if name not in self.SUPPORTED_LAYOUTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown layout: {name!r} (available: {', '.join(self.SUPPORTED_LAYOUTS)})",
            )
        sc = 300.0 if scale is None else float(scale)
        if not math.isfinite(sc) or sc <= 0 or sc > 100000:
            raise HTTPException(status_code=400, detail="Invalid scale (must be 0 < scale <= 100000)")
        sd = 0 if seed is None else int(seed)

        with self._lock:
            g = self.graph
            if g.number_of_nodes() == 0:
                return self.payload()
            hubs = {node for node in g.nodes if is_hyper_attrs(g.nodes[node])}
            layout_nodes = [node for node in g.nodes if node not in hubs]
            if name in ("kamada_kawai", "spectral") and len(layout_nodes) > 2000:
                raise HTTPException(
                    status_code=400,
                    detail=f"Layout {name!r} is too heavy for a graph with >2000 nodes without hyperedges",
                )
            selected: list[Hashable] | None = None
            if nodes is not None:
                if not nodes:
                    raise HTTPException(status_code=400, detail="Node list is empty")
                selected = []
                missing: list[str] = []
                seen: set[Hashable] = set()
                for raw in nodes:
                    try:
                        key = self._resolve(raw)
                    except HTTPException:
                        missing.append(raw)
                        continue
                    if key not in seen:
                        seen.add(key)
                        selected.append(key)
                if missing:
                    raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing)}")
            keys = list(g.nodes) if selected is None else list(selected)
            # The layout is computed on the graph without hubs: their positions
            # are derived from members, and membership spokes must not affect geometry.
            work = g.copy()
            work.remove_nodes_from(hubs)

        try:
            pos = self._compute_layout(name, sc, sd, work, dim) if work.number_of_nodes() else {}
        except ImportError as exc:
            raise HTTPException(status_code=400, detail=f"Layout {name!r} requires numpy/scipy: {exc}") from exc
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 — planar on a non-planar graph, etc.
            raise HTTPException(status_code=400, detail=f"Failed to compute layout {name!r}: {exc}") from exc

        with self._lock:
            g = self.graph
            if selected is not None:
                missing_keys = [str(key) for key in keys if key not in g]
                if missing_keys:
                    raise HTTPException(status_code=404, detail=f"Nodes not found: {', '.join(missing_keys)}")
            # The structure could have changed while the layout was computed:
            # take hubs and members from the current graph.
            hubs = {node for node in g.nodes if is_hyper_attrs(g.nodes[node])}
            members = self._hyper_leaf_members(g, hubs)
            selected_set = set(selected) if selected is not None else None
            new: dict = {}
            final_pos: dict[Hashable, list[float]] = {}
            for node in keys:
                if node not in g or node in hubs:
                    continue
                point = pos.get(node)
                if point is None:
                    continue
                vals = [float(value) for value in point]
                final_pos[node] = vals
                new[node] = {"x": vals[0], "y": vals[1], "z": vals[2] if len(vals) > 2 else 0}

            # Hubs go to the centroid of effective members. For unselected
            # members use their current positions: with "only selected"
            # they stay in place even if networkx would compute otherwise.
            for hub in hubs:
                if selected_set is not None and hub not in selected_set:
                    continue
                leaves = members.get(hub, ())
                sx = sy = sz = 0.0
                count = 0
                for leaf in leaves:
                    coords = final_pos.get(leaf)
                    if coords is None:
                        data = g.nodes[leaf] if leaf in g else {}
                        try:
                            lx = float(data["x"])
                            ly = float(data["y"])
                        except (KeyError, TypeError, ValueError):
                            continue
                        if not (math.isfinite(lx) and math.isfinite(ly)):
                            continue
                        try:
                            lz = float(data.get("z", 0))
                        except (TypeError, ValueError):
                            lz = 0.0
                        if not math.isfinite(lz):
                            lz = 0.0
                        coords = [lx, ly, lz]
                    sx += coords[0]
                    sy += coords[1]
                    sz += coords[2] if len(coords) > 2 else 0
                    count += 1
                if count:
                    new[hub] = {"x": sx / count, "y": sy / count, "z": sz / count}

            if not new:
                return self.payload()
            old = self._snapshot_xyz(g, list(new))
            SetPositionsOp(new).apply(g)
            self._record(SetPositionsOp(old), SetPositionsOp(new))
            return self.payload()
