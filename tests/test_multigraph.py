"""Мультиграфы: ключи рёбер в API, payload, undo и точечные правки."""

import networkx as nx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from grapheye.app import GraphStore, create_app


def _multi_client(directed: bool = False):
    graph = nx.MultiDiGraph() if directed else nx.MultiGraph()
    graph.add_nodes_from(["a", "b", "c"])
    return TestClient(create_app(graph)), graph


def _keys(payload):
    return [(link["source"], link["target"], link["key"]) for link in payload["links"]]


def test_payload_includes_edge_keys_and_multigraph_flag():
    graph = nx.MultiGraph()
    graph.add_edge("a", "b", weight=1)
    graph.add_edge("a", "b", weight=2)
    payload = GraphStore(graph).payload()

    assert payload["multigraph"] is True
    assert payload["stats"]["edges"] == 2
    assert payload["links"] == [
        {"source": "a", "target": "b", "key": "0", "attrs": {"weight": 1}},
        {"source": "a", "target": "b", "key": "1", "attrs": {"weight": 2}},
    ]


def test_parallel_edges_via_api_are_allowed():
    client, graph = _multi_client()
    first = client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    second = client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    assert first.status_code == 200 and second.status_code == 200
    assert graph.number_of_edges("a", "b") == 2
    assert _keys(second.json()) == [("a", "b", "0"), ("a", "b", "1")]


def test_explicit_edge_key_and_duplicate_key():
    client, graph = _multi_client()
    assert client.post("/api/graph/edges", json={"source": "a", "target": "b", "key": "x"}).status_code == 200
    assert client.post("/api/graph/edges", json={"source": "a", "target": "b", "key": "x"}).status_code == 409
    assert graph.number_of_edges("a", "b") == 1

    # Строковый вид совпадает с int-ключом из GraphML/networkx.
    graph.add_edge("a", "b", key=7)
    assert client.post("/api/graph/edges", json={"source": "a", "target": "b", "key": "7"}).status_code == 409


def test_update_and_delete_only_selected_parallel_edge():
    client, graph = _multi_client()
    client.post("/api/graph/edges", json={"source": "a", "target": "b", "weight": 1})
    client.post("/api/graph/edges", json={"source": "a", "target": "b", "weight": 2})

    updated = client.put(
        "/api/graph/edges",
        json={"source": "a", "target": "b", "key": "1", "attrs": {"weight": 9}},
    )
    assert updated.status_code == 200
    assert updated.json()["links"][0]["attrs"]["weight"] == 1
    assert updated.json()["links"][1]["attrs"]["weight"] == 9

    removed = client.request(
        "DELETE",
        "/api/graph/edges?source=a&target=b&key=0",
    )
    assert removed.status_code == 200
    assert _keys(removed.json()) == [("a", "b", "1")]
    assert graph.number_of_edges("a", "b") == 1


def test_ambiguous_parallel_edge_requires_key():
    graph = nx.MultiGraph()
    graph.add_edge("a", "b")
    graph.add_edge("a", "b")
    store = GraphStore(graph)
    with pytest.raises(HTTPException) as exc:
        store.remove_edge("a", "b")
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:
        store.update_edge("a", "b", {"weight": 3})
    assert exc.value.status_code == 409


def test_key_on_simple_graph_is_rejected_but_empty_key_is_ok():
    graph = nx.Graph()
    graph.add_nodes_from(["a", "b"])
    store = GraphStore(graph)
    store.add_edge("a", "b", key="")
    with pytest.raises(HTTPException) as exc:
        store.add_edge("a", "b", key="x")
    assert exc.value.status_code == 400


def test_undo_redo_preserves_parallel_keys():
    client, graph = _multi_client()
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})

    assert _keys(client.post("/api/graph/undo").json()) == [("a", "b", "0")]
    assert client.post("/api/graph/undo").json()["links"] == []
    assert _keys(client.post("/api/graph/redo").json()) == [("a", "b", "0")]
    assert _keys(client.post("/api/graph/redo").json()) == [("a", "b", "0"), ("a", "b", "1")]
    assert graph.number_of_edges("a", "b") == 2


def test_remove_node_undo_restores_all_parallel_edges():
    graph = nx.MultiGraph()
    graph.add_node("a")
    graph.add_node("b")
    graph.add_edge("a", "b", key="first", weight=1)
    graph.add_edge("a", "b", key="second", weight=2)
    store = GraphStore(graph)

    store.remove_node("a")
    assert graph.number_of_edges() == 0
    store.undo()

    assert graph.number_of_edges("a", "b") == 2
    assert graph["a"]["b"]["first"]["weight"] == 1
    assert graph["a"]["b"]["second"]["weight"] == 2


def test_bulk_add_and_delete_parallel_edges():
    client, graph = _multi_client()
    response = client.post(
        "/api/graph/edges/bulk",
        json={
            "edges": [
                {"source": "a", "target": "b"},
                {"source": "a", "target": "b"},
                {"source": "b", "target": "c", "key": "custom"},
            ]
        },
    )
    assert response.status_code == 200
    assert _keys(response.json()) == [
        ("a", "b", "0"),
        ("a", "b", "1"),
        ("b", "c", "custom"),
    ]

    removed = client.post(
        "/api/graph/edges/bulk-delete",
        json={"edges": [{"source": "a", "target": "b", "key": "0"}, {"source": "b", "target": "c"}]},
    )
    assert removed.status_code == 200
    assert _keys(removed.json()) == [("a", "b", "1")]
    assert graph.number_of_edges() == 1


def test_directed_parallel_edges_keep_direction():
    client, graph = _multi_client(directed=True)
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    client.post("/api/graph/edges", json={"source": "b", "target": "a"})

    assert graph.number_of_edges("a", "b") == 2
    assert graph.number_of_edges("b", "a") == 1
    removed = client.request("DELETE", "/api/graph/edges?source=b&target=a&key=0")
    assert removed.status_code == 200
    assert graph.has_edge("a", "b")
    assert not graph.has_edge("b", "a")


def test_fingerprint_changes_when_parallel_edge_is_added():
    graph = nx.MultiGraph()
    graph.add_edge("a", "b")
    store = GraphStore(graph)
    before = store.fingerprint()
    graph.add_edge("a", "b")
    assert store.fingerprint() != before


def test_stats_reports_multigraph_and_counts_parallel_edges():
    graph = nx.MultiGraph()
    graph.add_edge("a", "b")
    graph.add_edge("a", "b")
    stats = GraphStore(graph).stats()
    assert stats["multigraph"] is True
    assert stats["edges"] == 2
    assert stats["components"]["largest"] == 2


def test_bulk_remove_deduplicates_reversed_undirected_edges():
    graph = nx.Graph()
    graph.add_edge("a", "b", weight=3)
    store = GraphStore(graph)
    payload = store.remove_edges([("a", "b"), ("b", "a")])
    assert payload["links"] == []
    store.undo()
    assert graph.number_of_edges() == 1
    assert graph["a"]["b"]["weight"] == 3


def test_auto_key_avoids_string_collision_with_explicit_key():
    graph = nx.MultiGraph()
    graph.add_nodes_from(["a", "b"])
    store = GraphStore(graph)
    store.add_edge("a", "b", key="0")
    payload = store.add_edge("a", "b")
    assert [link["key"] for link in payload["links"]] == ["0", "1"]
    assert sorted(graph["a"]["b"], key=str) == sorted(["0", 1], key=str)

