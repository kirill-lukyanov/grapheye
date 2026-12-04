"""Import a graph from uploaded file content.

Mirror of export_graph: only safe text formats are accepted.
Pickle (.gpickle/.pkl) is deliberately excluded — loading it executes code,
so it stays available only via CLI --graph with --allow-pickle.
"""

from __future__ import annotations

import io
import json

import networkx as nx

SUPPORTED_IMPORT_FORMATS = ("graphml", "gexf", "gml", "json")

# The whole file is held in memory, so cap a single import (10 MB of text).
MAX_IMPORT_CHARS = 10_000_000


def parse_graph(filename: str, content: str) -> nx.Graph:
    """Parse uploaded file text into a networkx graph (format by extension)."""
    low = (filename or "").lower()
    ext = low.rsplit(".", 1)[1] if "." in low else ""
    if ext not in SUPPORTED_IMPORT_FORMATS:
        supported = ", ".join("." + fmt for fmt in SUPPORTED_IMPORT_FORMATS)
        raise ValueError(f"Unsupported format: {filename!r} (supported: {supported})")
    try:
        if ext == "json":
            data = json.loads(content)
            edges = "links" if isinstance(data, dict) and "links" in data else "edges"
            return nx.node_link_graph(data, edges=edges)
        buf = io.BytesIO(content.encode("utf-8"))
        if ext == "graphml":
            return nx.read_graphml(buf)
        if ext == "gexf":
            return nx.read_gexf(buf)
        return nx.read_gml(buf)
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001 — malformed XML/GML/JSON from the user
        raise ValueError(f"Failed to parse {filename!r} as {ext}: {e}") from e
