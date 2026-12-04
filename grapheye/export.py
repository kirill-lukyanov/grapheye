"""Export the graph to file formats.

GraphML/GEXF/GML/JSON/CSV are server-side formats; PNG is captured on the
client from the active canvas. Attributes not supported by a format are
converted to a string (JSON representation for lists/dicts) so export never
fails on arbitrary networkx data.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from typing import Any

import networkx as nx

from .serialization import jsonable

MEDIA_TYPES = {
    "graphml": "application/graphml+xml",
    "gexf": "application/gexf+xml",
    "gml": "application/gml",
    "json": "application/json",
    "csv": "application/zip",
}

FILENAMES = {
    "graphml": "graph.graphml",
    "gexf": "graph.gexf",
    "gml": "graph.gml",
    "json": "graph.json",
    "csv": "graph-csv.zip",
}

SUPPORTED_FORMATS = tuple(MEDIA_TYPES)


def _text_value(value: Any) -> Any:
    """Value for GraphML/GEXF: simple types as is, everything else as a JSON string."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(jsonable(value), ensure_ascii=False)


def _gml_key(key: Any, used: set[str]) -> str:
    """GML only allows simple attribute identifiers."""
    base = re.sub(r"[^0-9A-Za-z_]", "_", str(key))
    # id/source/target are reserved GML names; shift user-defined ones.
    if not base or base[0].isdigit() or base in {"id", "source", "target"}:
        base = f"g_{base}"
    candidate = base
    n = 2
    while candidate in used:
        candidate = f"{base}_{n}"
        n += 1
    used.add(candidate)
    return candidate


def _sanitized_graph(graph: nx.Graph, *, gml: bool = False) -> nx.Graph:
    """Copy of the graph with attributes suitable for XML/GML writers."""
    h = graph.copy()
    for _, data in h.nodes(data=True):
        items = list(data.items())
        data.clear()
        used: set[str] = set()
        for key, value in items:
            if gml:
                if isinstance(value, bool):
                    value = "true" if value else "false"
                data[_gml_key(key, used)] = _text_value(value)
            else:
                data[str(key)] = _text_value(value)
    for _, _, data in h.edges(data=True):
        items = list(data.items())
        data.clear()
        used = set()
        for key, value in items:
            if gml:
                if isinstance(value, bool):
                    value = "true" if value else "false"
                data[_gml_key(key, used)] = _text_value(value)
            else:
                data[str(key)] = _text_value(value)
    return h


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        return json.dumps(jsonable(value), ensure_ascii=False)
    return str(value)


def _csv_files(graph: nx.Graph) -> tuple[str, str]:
    node_key_map: dict[str, Any] = {}
    for _, data in graph.nodes(data=True):
        for key in data:
            node_key_map.setdefault(str(key), key)
    node_keys = sorted(key for key in node_key_map if key != "label")
    nodes = io.StringIO()
    writer = csv.writer(nodes)
    writer.writerow(["id", "label", *node_keys])
    for node, data in graph.nodes(data=True):
        row = [str(node), _csv_value(data.get("label", node))]
        row.extend(_csv_value(data.get(node_key_map[key])) for key in node_keys)
        writer.writerow(row)

    multi = graph.is_multigraph()
    edge_key_map: dict[str, Any] = {}
    for *_, data in graph.edges(data=True):
        for key in data:
            edge_key_map.setdefault(str(key), key)
    edge_keys = sorted(edge_key_map)
    edges = io.StringIO()
    writer = csv.writer(edges)
    writer.writerow(["source", "target", *(("key",) if multi else ()), *edge_keys])
    if multi:
        rows = ((u, v, key, data) for u, v, key, data in graph.edges(keys=True, data=True))
    else:
        rows = ((u, v, None, data) for u, v, data in graph.edges(data=True))
    for source, target, key, data in rows:
        row = [str(source), str(target)]
        if multi:
            row.append(str(key))
        row.extend(_csv_value(data.get(edge_key_map[k])) for k in edge_keys)
        writer.writerow(row)
    return nodes.getvalue(), edges.getvalue()


def _csv_zip(graph: nx.Graph) -> bytes:
    nodes_csv, edges_csv = _csv_files(graph)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        # BOM helps Excel open non-ASCII text without manually setting the encoding.
        archive.writestr("nodes.csv", nodes_csv.encode("utf-8-sig"))
        archive.writestr("edges.csv", edges_csv.encode("utf-8-sig"))
    return buf.getvalue()


def export_graph(graph: nx.Graph, fmt: str) -> tuple[bytes, str, str]:
    """Serialize the graph: (content, media_type, filename)."""
    fmt = fmt.lower()
    if fmt == "graphml":
        buf = io.BytesIO()
        nx.write_graphml(_sanitized_graph(graph), buf, encoding="utf-8")
        data = buf.getvalue()
    elif fmt == "gexf":
        buf = io.BytesIO()
        nx.write_gexf(_sanitized_graph(graph), buf, encoding="utf-8")
        data = buf.getvalue()
    elif fmt == "gml":
        buf = io.BytesIO()
        nx.write_gml(_sanitized_graph(graph, gml=True), buf)
        data = buf.getvalue()
    elif fmt == "json":
        payload = nx.node_link_data(graph, edges="links")
        data = json.dumps(jsonable(payload), ensure_ascii=False, indent=2).encode("utf-8")
    elif fmt == "csv":
        data = _csv_zip(graph)
    else:
        raise ValueError(f"Unsupported export format: {fmt}")
    return data, MEDIA_TYPES[fmt], FILENAMES[fmt]
