import networkx as nx
from fastapi.testclient import TestClient

from grapheye import create_app
from grapheye.store import GraphStore


def test_convert_simple_to_multi_is_lossless():
    store = GraphStore(nx.Graph([(1, 2)]))
    payload = store.convert_to(multigraph=True)
    assert payload["multigraph"] is True
    assert payload["directed"] is False
    assert [(l["source"], l["target"]) for l in payload["links"]] == [("1", "2")]
    assert store.graph.is_multigraph()


def test_convert_multi_to_simple_keeps_first():
    g = nx.MultiGraph()
    g.add_edge("a", "b", key=0, weight=1)
    g.add_edge("a", "b", key=1, weight=2)
    store = GraphStore(g)
    payload = store.convert_to(multigraph=False)
    assert payload["multigraph"] is False
    assert len(payload["links"]) == 1
    assert payload["links"][0]["attrs"]["weight"] == 1
    assert payload["links"][0]["key"] == ""


def test_convert_undirected_to_directed_single_edge():
    g = nx.Graph()
    g.add_edge("a", "b", weight=3)
    store = GraphStore(g)
    payload = store.convert_to(directed=True)
    assert payload["directed"] is True
    assert len(payload["links"]) == 1
    assert payload["links"][0]["attrs"]["weight"] == 3


def test_convert_undirected_to_directed_orients_hub_first():
    g = nx.Graph()
    g.add_node("hub", hyperedge=True)
    g.add_edge("member", "hub")
    store = GraphStore(g)
    payload = store.convert_to(directed=True)
    assert payload["directed"] is True
    assert [(l["source"], l["target"]) for l in payload["links"]] == [("hub", "member")]


def test_convert_directed_to_undirected_merges_reciprocal():
    g = nx.DiGraph()
    g.add_edge("a", "b", weight=1)
    g.add_edge("b", "a", weight=9)
    store = GraphStore(g)
    payload = store.convert_to(directed=False)
    assert payload["directed"] is False
    assert len(payload["links"]) == 1
    assert payload["links"][0]["attrs"]["weight"] == 1


def test_convert_noop_writes_no_history():
    store = GraphStore(nx.Graph([(1, 2)]))
    assert store.convert_to()["canUndo"] is False
    payload = store.convert_to(directed=False, multigraph=False)
    assert payload["canUndo"] is False
    assert payload["revision"] == store.fingerprint()


def test_convert_clears_history_and_replaces_object():
    g = nx.Graph([(1, 2)])
    app = create_app(g)
    client = TestClient(app)
    assert client.post("/api/graph/nodes", json={"id": "x"}).json()["canUndo"] is True
    r = client.post("/api/graph/convert", json={"directed": True})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["directed"] is True
    assert data["canUndo"] is False
    assert app.state.graph is app.state.store.graph
    assert app.state.graph is not g
    assert isinstance(app.state.graph, nx.DiGraph)


def test_convert_endpoint_requires_a_flag():
    client = TestClient(create_app(nx.Graph()))
    r = client.post("/api/graph/convert", json={})
    assert r.status_code == 400


def test_convert_multigraph_toggle_via_api():
    client = TestClient(create_app(nx.Graph([("a", "b")])))
    r = client.post("/api/graph/convert", json={"multigraph": True})
    assert r.status_code == 200, r.text
    assert r.json()["multigraph"] is True
    r = client.post("/api/graph/convert", json={"multigraph": False})
    assert r.status_code == 200, r.text
    assert r.json()["multigraph"] is False


def test_import_convert_true_converts_type():
    import io

    directed = nx.DiGraph([("a", "b")])
    buf = io.BytesIO()
    nx.write_graphml(directed, buf)
    content = buf.getvalue().decode("utf-8")

    client = TestClient(create_app(nx.Graph()))
    r = client.post("/api/graph/import", json={"filename": "g.graphml", "content": content})
    assert r.status_code == 400
    r = client.post(
        "/api/graph/import", json={"filename": "g.graphml", "content": content, "convert": True}
    )
    assert r.status_code == 200, r.text
    assert r.json()["directed"] is False
