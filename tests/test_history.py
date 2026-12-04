"""Тесты истории изменений, bulk-операций и ревизий."""

import networkx as nx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from grapheye.app import GraphStore, create_app
from grapheye.demo import demo_graph


def test_directed_undo_restores_incoming_edges():
    graph = nx.DiGraph()
    graph.add_edges_from([("a", "b"), ("c", "a"), ("a", "d"), ("e", "a")])
    store = GraphStore(graph)

    store.remove_node("a")
    assert not graph.has_node("a")

    store.undo()
    assert graph.has_node("a")
    assert set(graph.edges) == {("a", "b"), ("c", "a"), ("a", "d"), ("e", "a")}


def test_directed_bulk_undo_restores_incoming_edges():
    graph = nx.DiGraph()
    graph.add_edges_from([("a", "b"), ("c", "a"), ("b", "c")])
    store = GraphStore(graph)

    store.remove_nodes(["a", "c"])
    store.undo()
    assert set(graph.edges) == {("a", "b"), ("c", "a"), ("b", "c")}


def test_undo_failure_keeps_history_and_returns_409():
    graph = nx.Graph()
    graph.add_node("a", label="A")
    store = GraphStore(graph)
    store.update_node("a", label="B")
    graph.remove_node("a")  # внешняя правка

    with pytest.raises(HTTPException) as exc:
        store.undo()
    assert exc.value.status_code == 409
    assert len(store._undo) == 1
    assert len(store._redo) == 0

    with pytest.raises(HTTPException) as second:
        store.undo()
    assert second.value.status_code == 409


def test_bulk_edges_are_one_undo_step():
    graph = nx.Graph()
    graph.add_nodes_from(["a", "b", "c", "d"])
    store = GraphStore(graph)

    store.add_edges([("a", "b"), ("b", "c"), ("c", "d")])
    assert graph.number_of_edges() == 3
    assert len(store._undo) == 1

    store.undo()
    assert graph.number_of_edges() == 0
    store.redo()
    assert graph.number_of_edges() == 3


def test_bulk_edges_endpoint():
    client = TestClient(create_app(nx.Graph()))
    for node in ("a", "b", "c"):
        assert client.post("/api/graph/nodes", json={"id": node, "label": node}).status_code == 200

    response = client.post(
        "/api/graph/edges/bulk",
        json={"edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "c"}]},
    )
    assert response.status_code == 200
    assert len(response.json()["links"]) == 2

    assert client.post("/api/graph/undo").json()["links"] == []
    assert client.post("/api/graph/redo").json()["stats"]["edges"] == 2


def test_app_exposes_store_and_history_limit():
    app = create_app(demo_graph(), history_limit=2)
    assert isinstance(app.state.store, GraphStore)
    assert app.state.graph is app.state.store.graph

    client = TestClient(app)
    for index in range(3):
        client.post("/api/graph/nodes", json={"id": f"n{index}", "label": str(index)})
    assert len(app.state.store._undo) == 2


def test_openapi_contains_response_models():
    client = TestClient(create_app(nx.Graph()))
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    assert "GraphPayload" in schemas
    assert "NodeOut" in schemas
    assert "LinkOut" in schemas


def test_token_protects_api_and_sets_cookie():
    app = create_app(nx.Graph(), token="secret")
    client = TestClient(app)
    assert client.get("/api/graph").status_code == 401
    assert client.get("/api/graph", headers={"X-GraphEye-Token": "wrong"}).status_code == 401
    assert client.get("/api/graph", headers={"Authorization": "Bearer secret"}).status_code == 200

    redirect = client.get("/?token=secret", follow_redirects=False)
    assert redirect.status_code == 303
    assert client.get("/api/graph").status_code == 200


def test_fingerprint_ignores_nested_dict_insertion_order():
    first = nx.Graph()
    first.add_node("a", meta={"x": 1, "y": [2, 3]})
    second = nx.Graph()
    second.add_node("a", meta={"y": [2, 3], "x": 1})
    assert GraphStore(first).fingerprint() == GraphStore(second).fingerprint()


def test_payload_recursively_sanitizes_attributes():
    graph = nx.Graph()
    graph.add_node("a", meta={"tags": {"b", "a"}, "when": object()})
    payload = GraphStore(graph).payload()
    attrs = payload["nodes"][0]["attrs"]["meta"]
    assert attrs["tags"] == ["a", "b"]
    assert isinstance(attrs["when"], str)


def test_events_revision_uses_single_fingerprint(monkeypatch):
    """broadcast получает ревизию из payload и не считает fingerprint повторно."""
    import grapheye.store as store_module

    calls = {"count": 0}
    original = store_module.fingerprint

    def counted(graph):
        calls["count"] += 1
        return original(graph)

    monkeypatch.setattr(store_module, "fingerprint", counted)
    app = create_app(nx.Graph())
    client = TestClient(app)
    client.post("/api/graph/nodes", json={"id": "a", "label": "A"})
    assert calls["count"] == 1
