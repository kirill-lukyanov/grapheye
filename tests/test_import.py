import io
import json

import networkx as nx
import pytest
from fastapi.testclient import TestClient

from grapheye import create_app
from grapheye.importing import MAX_IMPORT_CHARS


def sample_graph() -> nx.Graph:
    g = nx.Graph()
    g.add_node("a", label="A", color="red")
    g.add_node("b", label="B")
    g.add_edge("a", "b", weight=2)
    return g


def file_content(g: nx.Graph, ext: str) -> str:
    if ext == "json":
        return json.dumps(nx.node_link_data(g, edges="links"))
    buf = io.BytesIO()
    if ext == "graphml":
        nx.write_graphml(g, buf)
    elif ext == "gexf":
        nx.write_gexf(g, buf)
    elif ext == "gml":
        nx.write_gml(g, buf)
    else:  # pragma: no cover — guarded by the caller
        raise ValueError(ext)
    return buf.getvalue().decode("utf-8")


def import_graph(client: TestClient, filename: str, content: str):
    return client.post("/api/graph/import", json={"filename": filename, "content": content})


@pytest.mark.parametrize("ext", ["graphml", "gexf", "gml", "json"])
def test_import_replaces_graph(ext):
    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, f"g.{ext}", file_content(sample_graph(), ext))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["stats"] == {"nodes": 2, "edges": 1}
    assert {n["id"] for n in data["nodes"]} == {"a", "b"}
    assert [(link["source"], link["target"]) for link in data["links"]] == [("a", "b")]
    assert data["links"][0]["attrs"]["weight"] == 2


def test_import_clears_history():
    client = TestClient(create_app(nx.Graph()))
    assert client.post("/api/graph/nodes", json={"id": "old"}).json()["canUndo"] is True
    r = import_graph(client, "g.graphml", file_content(sample_graph(), "graphml"))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["canUndo"] is False
    assert data["canRedo"] is False
    assert {n["id"] for n in data["nodes"]} == {"a", "b"}


def test_import_keeps_graph_object_identity():
    g = nx.Graph()
    app = create_app(g)
    client = TestClient(app)
    r = import_graph(client, "g.graphml", file_content(sample_graph(), "graphml"))
    assert r.status_code == 200, r.text
    assert app.state.graph is g
    assert set(g.nodes) == {"a", "b"}


def test_import_unsupported_extension():
    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, "g.pkl", "junk")
    assert r.status_code == 400
    assert "Unsupported format" in r.json()["detail"]


def test_import_missing_extension():
    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, "graph", "<graphml></graphml>")
    assert r.status_code == 400


def test_import_malformed_content():
    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, "g.graphml", "not xml at all")
    assert r.status_code == 400
    r = import_graph(client, "g.json", "{oops")
    assert r.status_code == 400


def test_import_too_large():
    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, "g.graphml", "x" * (MAX_IMPORT_CHARS + 1))
    assert r.status_code == 413


def test_import_type_mismatch():
    directed = nx.DiGraph()
    directed.add_edge("a", "b")
    buf = io.BytesIO()
    nx.write_graphml(directed, buf)
    content = buf.getvalue().decode("utf-8")

    client = TestClient(create_app(nx.Graph()))
    r = import_graph(client, "g.graphml", content)
    assert r.status_code == 400
    assert "does not match" in r.json()["detail"]

    multi = nx.MultiGraph()
    multi.add_edge("a", "b", key=0)
    multi.add_edge("a", "b", key=1)
    buf = io.BytesIO()
    nx.write_graphml(multi, buf)
    r = import_graph(client, "g.graphml", buf.getvalue().decode("utf-8"))
    assert r.status_code == 400


def test_import_matching_directed_multigraph():
    multi = nx.MultiDiGraph()
    multi.add_edge("a", "b", key=0, weight=1)
    multi.add_edge("a", "b", key=1, weight=2)
    buf = io.BytesIO()
    nx.write_graphml(multi, buf)
    client = TestClient(create_app(nx.MultiDiGraph()))
    r = import_graph(client, "g.graphml", buf.getvalue().decode("utf-8"))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["directed"] is True
    assert data["multigraph"] is True
    assert sorted(link["key"] for link in data["links"]) == ["0", "1"]
