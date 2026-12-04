"""Typed undo/redo commands.

Each command can apply itself to a networkx graph. Validation runs before
the mutation so a failed operation never leaves the graph partially
modified.
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass, field
from typing import Any, Protocol

import networkx as nx


class UndoConflict(Exception):
    """The inverse operation cannot be applied: the graph was changed externally."""


_MISSING = object()


class Op(Protocol):
    def apply(self, graph: nx.Graph) -> None: ...


def _edge_key(graph: nx.Graph, source: Hashable, target: Hashable, key: Hashable | None) -> Hashable | None:
    """Resolve an edge key: None for a simple graph, key for a multigraph.

    ``None`` is only valid when the pair has exactly one edge; otherwise the
    operation is ambiguous and should be rejected rather than removing or
    modifying a random edge.
    """
    if not graph.is_multigraph():
        return None
    keys = list(graph[source][target])
    if key is None:
        if len(keys) != 1:
            raise UndoConflict("the edge has several keys — the operation is ambiguous")
        return keys[0]
    if key not in graph[source][target]:
        raise UndoConflict(f"edge with key {key!r} not found")
    return key


def incident_edges(
    graph: nx.Graph, node: Hashable
) -> list[tuple[Hashable, Hashable, Hashable | None, dict]]:
    """All edges incident to a node, including incoming edges for a DiGraph.

    For a DiGraph, ``g.edges(node)`` returns only outgoing edges, so incoming
    ones must be collected separately. The multiedge key is preserved so undo
    can restore each parallel edge individually.
    """
    multi = graph.is_multigraph()
    if graph.is_directed():
        if multi:
            rows = list(graph.in_edges(node, keys=True, data=True)) + list(
                graph.out_edges(node, keys=True, data=True)
            )
        else:
            rows = list(graph.in_edges(node, data=True)) + list(graph.out_edges(node, data=True))
    elif multi:
        rows = list(graph.edges(node, keys=True, data=True))
    else:
        rows = list(graph.edges(node, data=True))

    seen: set[tuple[Hashable, Hashable, Hashable | None]] = set()
    result: list[tuple[Hashable, Hashable, Hashable | None, dict]] = []
    for row in rows:
        if multi:
            u, v, key, data = row
        else:
            u, v, data = row
            key = None
        marker = (u, v, key)
        if marker in seen:
            continue
        seen.add(marker)
        result.append((u, v, key, dict(data)))
    return result


def _add_edge(graph: nx.Graph, source: Hashable, target: Hashable, attrs: dict[str, Any], key: Hashable | None) -> None:
    """Add an edge without confusing the multigraph service ``key`` with the key attribute."""
    data = dict(attrs)
    explicit_key = data.pop("key", _MISSING)
    if graph.is_multigraph():
        if key is None:
            used = set(graph.get_edge_data(source, target) or ())
            key = 0
            while key in used:
                key += 1
        graph.add_edge(source, target, key=key)
        edge_data = graph[source][target][key]
    else:
        graph.add_edge(source, target)
        edge_data = graph.edges[source, target]
    edge_data.update(data)
    if explicit_key is not _MISSING:
        edge_data["key"] = explicit_key


@dataclass(frozen=True)
class AddNodeOp:
    node: Hashable
    attrs: dict[str, Any] = field(default_factory=dict)

    def apply(self, graph: nx.Graph) -> None:
        if self.node in graph:
            raise UndoConflict(f"node {self.node!r} already exists")
        graph.add_node(self.node, **dict(self.attrs))


@dataclass(frozen=True)
class RemoveNodeOp:
    node: Hashable

    def apply(self, graph: nx.Graph) -> None:
        if self.node not in graph:
            raise UndoConflict(f"node {self.node!r} not found")
        graph.remove_node(self.node)


@dataclass(frozen=True)
class RemoveNodesOp:
    nodes: tuple[Hashable, ...]

    def apply(self, graph: nx.Graph) -> None:
        for node in self.nodes:
            if node in graph:
                graph.remove_node(node)


@dataclass(frozen=True)
class RenameNodeOp:
    """Rename a node key while preserving attributes, edges and the graph type."""

    old: Hashable
    new: Hashable

    def apply(self, graph: nx.Graph) -> None:
        if self.old not in graph:
            raise UndoConflict(f"node {self.old!r} not found")
        if self.old == self.new:
            return
        if self.new in graph:
            raise UndoConflict(f"node {self.new!r} already exists")
        nx.relabel_nodes(graph, {self.old: self.new}, copy=False)


@dataclass(frozen=True)
class ReplaceNodeAttrsOp:
    node: Hashable
    keys: tuple[str, ...]
    attrs: dict[str, Any] = field(default_factory=dict)

    def apply(self, graph: nx.Graph) -> None:
        if self.node not in graph:
            raise UndoConflict(f"node {self.node!r} not found")
        data = graph.nodes[self.node]
        for key in self.keys:
            data.pop(key, None)
        data.update(dict(self.attrs))


@dataclass(frozen=True)
class ReplaceEdgeAttrsOp:
    source: Hashable
    target: Hashable
    keys: tuple[str, ...]
    attrs: dict[str, Any] = field(default_factory=dict)
    key: Hashable | None = None

    def apply(self, graph: nx.Graph) -> None:
        if not graph.has_edge(self.source, self.target):
            raise UndoConflict("edge not found")
        key = _edge_key(graph, self.source, self.target, self.key)
        data = graph[self.source][self.target][key] if key is not None else graph.edges[self.source, self.target]
        for key_name in self.keys:
            data.pop(key_name, None)
        data.update(dict(self.attrs))


@dataclass(frozen=True)
class AddEdgeOp:
    source: Hashable
    target: Hashable
    attrs: dict[str, Any] = field(default_factory=dict)
    key: Hashable | None = None

    def apply(self, graph: nx.Graph) -> None:
        if self.source not in graph or self.target not in graph:
            raise UndoConflict("one of the edge endpoints was not found")
        _add_edge(graph, self.source, self.target, self.attrs, self.key)


@dataclass(frozen=True)
class RemoveEdgeOp:
    source: Hashable
    target: Hashable
    key: Hashable | None = None

    def apply(self, graph: nx.Graph) -> None:
        if not graph.has_edge(self.source, self.target):
            raise UndoConflict("edge not found")
        key = _edge_key(graph, self.source, self.target, self.key)
        if key is not None:
            graph.remove_edge(self.source, self.target, key=key)
        else:
            graph.remove_edge(self.source, self.target)


@dataclass(frozen=True)
class AddEdgesOp:
    edges: tuple[tuple[Hashable, Hashable, dict[str, Any], Hashable | None], ...]

    def apply(self, graph: nx.Graph) -> None:
        for source, target, _attrs, _key in self.edges:
            if source not in graph or target not in graph:
                raise UndoConflict("one of the edge endpoints was not found")
        for source, target, attrs, key in self.edges:
            _add_edge(graph, source, target, attrs, key)


@dataclass(frozen=True)
class RemoveEdgesOp:
    edges: tuple[tuple[Hashable, Hashable, Hashable | None], ...]

    def apply(self, graph: nx.Graph) -> None:
        for source, target, key in self.edges:
            if not graph.has_edge(source, target):
                continue
            if graph.is_multigraph() and key is not None:
                if key in graph[source][target]:
                    graph.remove_edge(source, target, key=key)
            else:
                graph.remove_edge(source, target)


@dataclass(frozen=True)
class AddHyperedgeOp:
    hub: Hashable
    attrs: dict[str, Any]
    members: tuple[tuple[Hashable, dict[str, Any]], ...]

    def apply(self, graph: nx.Graph) -> None:
        if self.hub in graph:
            raise UndoConflict(f"node {self.hub!r} already exists")
        for member, _attrs in self.members:
            if member not in graph:
                raise UndoConflict(f"member {member!r} not found")
        graph.add_node(self.hub, **dict(self.attrs))
        for member, attrs in self.members:
            _add_edge(graph, self.hub, member, attrs, None)


@dataclass(frozen=True)
class ReplaceNodesAttrsOp:
    """Atomic bulk update of several nodes (a single undo step).

    items: ((node, keys, new_attrs), ...) — same semantics as
    ReplaceNodeAttrsOp per node: keys are removed, then new_attrs are set.
    """

    items: tuple[tuple[Hashable, tuple[str, ...], dict[str, Any]], ...]

    def apply(self, graph: nx.Graph) -> None:
        for node, _keys, _attrs in self.items:
            if node not in graph:
                raise UndoConflict(f"node {node!r} not found")
        for node, keys, attrs in self.items:
            data = graph.nodes[node]
            for key in keys:
                data.pop(key, None)
            data.update(dict(attrs))


@dataclass(frozen=True)
class ReplaceEdgesAttrsOp:
    """Atomic bulk update of several edges (a single undo step)."""

    items: tuple[tuple[Hashable, Hashable, tuple[str, ...], dict[str, Any], Hashable | None], ...]

    def apply(self, graph: nx.Graph) -> None:
        for source, target, _keys, _attrs, _key in self.items:
            if not graph.has_edge(source, target):
                raise UndoConflict("edge not found")
        for source, target, keys, attrs, key in self.items:
            resolved = _edge_key(graph, source, target, key)
            data = graph[source][target][resolved] if resolved is not None else graph.edges[source, target]
            for key_name in keys:
                data.pop(key_name, None)
            data.update(dict(attrs))


@dataclass(frozen=True)
class NodeSnapshot:
    node: Hashable
    attrs: dict[str, Any]
    edges: tuple[tuple[Hashable, Hashable, Hashable | None, dict[str, Any]], ...]


@dataclass(frozen=True)
class RestoreNodesOp:
    items: tuple[NodeSnapshot, ...]

    def apply(self, graph: nx.Graph) -> None:
        restored = {item.node for item in self.items}
        for item in self.items:
            for source, target, _key, _attrs in item.edges:
                if source not in graph and source not in restored:
                    raise UndoConflict(f"node {source!r} not found")
                if target not in graph and target not in restored:
                    raise UndoConflict(f"node {target!r} not found")
        for item in self.items:
            graph.add_node(item.node, **dict(item.attrs))
        for item in self.items:
            for source, target, key, attrs in item.edges:
                # Do not overwrite an edge that already exists with different attributes.
                if graph.is_multigraph() and key is not None:
                    if key not in (graph.get_edge_data(source, target) or {}):
                        _add_edge(graph, source, target, attrs, key)
                elif not graph.has_edge(source, target):
                    _add_edge(graph, source, target, attrs, None)


@dataclass(frozen=True)
class SetPositionsOp:
    snapshot: dict[Hashable, dict[str, float]]

    def apply(self, graph: nx.Graph) -> None:
        for node, attrs in self.snapshot.items():
            if node not in graph:
                # Positions are non-structural: skip a node deleted externally.
                continue
            data = graph.nodes[node]
            for key in ("x", "y", "z"):
                data.pop(key, None)
            for key, value in dict(attrs).items():
                if key in ("x", "y", "z"):
                    data[key] = value
