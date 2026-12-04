"""Serialization of graph attributes and revision computation."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import networkx as nx


def jsonable(value: Any, _seen: set[int] | None = None) -> Any:
    """Convert a value to a JSON-compatible form without losing nesting.

    Strings/numbers/bool/None stay as is; dict/list/tuple/set are processed
    recursively. Unsupported objects become a string. Cyclic references are
    cut off with a string representation.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    seen = _seen if _seen is not None else set()
    marker = id(value)
    if marker in seen:
        return str(value)
    seen.add(marker)
    try:
        if isinstance(value, dict):
            return {str(k): jsonable(v, seen) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [jsonable(v, seen) for v in value]
        if isinstance(value, (set, frozenset)):
            return sorted((jsonable(v, seen) for v in value), key=repr)
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            return str(value)
        return value
    finally:
        seen.discard(marker)


def _canonical(value: Any, _seen: set[int] | None = None) -> Any:
    """Deterministic representation for the fingerprint.

    Unlike payload, unknown objects are replaced by their type name rather
    than str(obj) with a memory address: otherwise the revision would change
    on every call.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    seen = _seen if _seen is not None else set()
    marker = id(value)
    if marker in seen:
        return {"__cycle__": type(value).__name__}
    seen.add(marker)
    try:
        if isinstance(value, dict):
            return {str(k): _canonical(v, seen) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_canonical(v, seen) for v in value]
        if isinstance(value, (set, frozenset)):
            return sorted((_canonical(v, seen) for v in value), key=repr)
        return {"__type__": type(value).__name__}
    finally:
        seen.discard(marker)


def _stable(value: Any) -> tuple[str, str]:
    """Canonical representation of a value for the fingerprint."""
    try:
        encoded = json.dumps(
            _canonical(value),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError):
        return ("type", type(value).__name__)
    return ("json", encoded)


def fingerprint(graph: nx.Graph) -> str:
    """SHA-256 of the graph structure: nodes, edges, attributes, directionality."""
    nodes = []
    for node in graph.nodes:
        attrs = tuple(sorted((str(k), _stable(v)) for k, v in graph.nodes[node].items()))
        nodes.append(
            (
                str(node),
                type(node).__name__,
                str(graph.nodes[node].get("label", node)),
                attrs,
            )
        )
    edges = []
    multi = graph.is_multigraph()
    if multi:
        edge_rows = ((u, v, k, d) for u, v, k, d in graph.edges(keys=True, data=True))
    else:
        edge_rows = ((u, v, None, d) for u, v, d in graph.edges(data=True))
    for u, v, edge_key, data in edge_rows:
        if graph.is_directed():
            ends = (str(u), str(v))
        else:
            ends = tuple(sorted((str(u), str(v))))
        attrs = tuple(sorted((str(k), _stable(val)) for k, val in data.items()))
        if multi:
            edges.append((ends, (str(edge_key), type(edge_key).__name__), attrs))
        else:
            edges.append((ends, attrs))
    payload = {
        "directed": graph.is_directed(),
        "multi": graph.is_multigraph(),
        "nodes": sorted(nodes),
        "edges": sorted(edges),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
