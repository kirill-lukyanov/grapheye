"""Регрессионные тесты на исправления из код-ревью."""

import pickle

import networkx as nx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from grapheye.app import GraphStore, create_app
from grapheye.cli import _parse_open, _parse_port, load_graph_file, resolve_options


class _Args:
    def __init__(self, host=None, port=None, graph=None, open=False):
        self.host = host
        self.port = port
        self.graph = graph
        self.open = open


def test_color_rejects_arbitrary_words():
    store = GraphStore()
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.update_node("a", color="blahblah")
    assert exc.value.status_code == 400


def test_color_accepts_css_names_case_insensitive():
    store = GraphStore()
    store.add_node("a", "A")
    payload, changed = store.update_node("a", color="Tomato")
    assert changed is True
    assert payload["nodes"][0]["attrs"]["color"] == "Tomato"


def test_color_accepts_argb_hex():
    store = GraphStore()
    payload = store.add_node("a", "A", color="#ff000080")
    assert payload["nodes"][0]["attrs"]["color"] == "#ff000080"


def test_node_id_with_slash_rejected():
    store = GraphStore()
    with pytest.raises(HTTPException) as exc:
        store.add_node("a/b", "AB")
    assert exc.value.status_code == 400


def test_str_collision_between_int_and_str_rejected():
    g = nx.Graph()
    g.add_node(42, label="N")
    store = GraphStore(g)
    with pytest.raises(HTTPException) as exc:
        store.add_node("42", "Dup")
    assert exc.value.status_code == 409


def test_int_ids_resolve_and_undo_preserves_type():
    g = nx.Graph()
    g.add_node(42, label="A")
    g.add_node(43, label="B")
    store = GraphStore(g)
    store.add_edge("42", "43")
    assert g.has_edge(42, 43)
    store.remove_node("42")
    assert 42 not in g.nodes
    store.undo()
    assert 42 in g.nodes
    assert type([n for n in g.nodes if str(n) == "42"][0]) is int


def test_redo_empty_message():
    store = GraphStore()
    with pytest.raises(HTTPException) as exc:
        store.redo()
    assert exc.value.status_code == 409
    assert exc.value.detail == "Nothing to redo"


def test_history_limit_respected():
    store = GraphStore(history_limit=3)
    for i in range(5):
        store.add_node(f"n{i}", f"N{i}")
    assert len(store._undo) == 3


def test_delete_edge_via_query_params():
    client = TestClient(create_app(nx.Graph()))
    client.post("/api/graph/nodes", json={"id": "a", "label": "A"})
    client.post("/api/graph/nodes", json={"id": "b", "label": "B"})
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    r = client.request("DELETE", "/api/graph/edges?source=a&target=b")
    assert r.status_code == 200
    assert r.json()["links"] == []


def test_delete_edge_without_params_is_422():
    client = TestClient(create_app(nx.Graph()))
    assert client.request("DELETE", "/api/graph/edges").status_code == 422


def test_parse_port_rejects_garbage():
    with pytest.raises(SystemExit):
        _parse_port("oops", "env GRAPHEYE_PORT")
    with pytest.raises(SystemExit):
        _parse_port(99999, "CLI")


def test_parse_open_string_false_is_false():
    assert _parse_open("false") is False
    assert _parse_open("0") is False
    assert _parse_open("true") is True
    assert _parse_open(True) is True


def test_resolve_options_open_string_false():
    r = resolve_options(_Args(), {"open": "false"}, {})
    assert r["open"] is False


def test_resolve_options_env_bad_port_exits():
    with pytest.raises(SystemExit):
        resolve_options(_Args(), {}, {"GRAPHEYE_PORT": "nan"})


def test_load_graph_file_case_insensitive_ext(tmp_path):
    g = nx.Graph()
    g.add_nodes_from(["a", "b"])
    g.add_edge("a", "b")
    p = tmp_path / "G.GRAPHML"
    nx.write_graphml(g, str(p))
    loaded = load_graph_file(str(p))
    assert set(loaded.nodes) == {"a", "b"}


def test_load_graph_file_pickle_non_graph_rejected(tmp_path):
    p = tmp_path / "evil.gpickle"
    with open(str(p), "wb") as f:
        pickle.dump({"not": "a graph"}, f)
    with pytest.raises(SystemExit):
        load_graph_file(str(p), allow_pickle=True)
