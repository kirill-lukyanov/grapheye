import networkx as nx
import pytest
from fastapi import HTTPException

from grapheye.app import GraphStore


@pytest.fixture
def store():
    return GraphStore()


def test_empty_graph_payload(store):
    payload = store.payload()
    assert payload["nodes"] == [] and payload["links"] == []
    assert payload["stats"] == {"nodes": 0, "edges": 0}
    assert isinstance(payload["revision"], str)


def test_add_node_with_id_and_label(store):
    payload = store.add_node("a", "Узел A")
    assert payload["nodes"] == [{"id": "a", "label": "Узел A", "attrs": {}, "hyper": False, "degree": 0}]
    assert payload["stats"] == {"nodes": 1, "edges": 0}


def test_add_node_label_defaults_to_empty(store):
    payload = store.add_node("a", None)
    assert payload["nodes"][0]["label"] == ""
    # Пустая метка не должна попадать в атрибуты networkx.
    assert "label" not in store.graph.nodes["a"]


def test_update_node_empty_label_removes_attr(store):
    store.add_node("a", "A")
    store.update_node("a", label="")
    assert "label" not in store.graph.nodes["a"]
    assert store.payload()["nodes"][0]["label"] == ""


def test_add_node_duplicate_raises_409(store):
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.add_node("a", "B")
    assert exc.value.status_code == 409


def test_add_node_auto_id(store):
    p1 = store.add_node("", None)
    p2 = store.add_node("", None)
    id1, id2 = p1["nodes"][-1]["id"], p2["nodes"][-1]["id"]
    assert id1 != id2
    assert id1.startswith("node-")


def test_auto_id_avoids_collision(store):
    store.add_node("node-2", "занят")
    payload = store.add_node("", None)
    assert payload["nodes"][-1]["id"] == "node-2x"


def test_rename_node(store):
    store.add_node("a", "A")
    payload = store.rename_node("a", "B")
    assert next(n for n in payload["nodes"] if n["id"] == "a")["label"] == "B"


def test_rename_node_missing_raises_404(store):
    with pytest.raises(HTTPException) as exc:
        store.rename_node("nope", "X")
    assert exc.value.status_code == 404


def test_rename_node_id_preserves_edges_attrs_and_history(store):
    store.add_node("a", "A", color="#ff0000")
    store.add_node("b", "B")
    store.add_edge("a", "b", weight=3)
    payload, changed = store.rename_node_id("a", "alpha")
    assert changed is True
    assert "alpha" in store.graph and "a" not in store.graph
    assert store.graph.nodes["alpha"]["label"] == "A"
    assert store.graph.nodes["alpha"]["color"] == "#ff0000"
    assert store.graph.has_edge("alpha", "b")
    assert store.graph.edges["alpha", "b"]["weight"] == 3
    assert any(n["id"] == "alpha" for n in payload["nodes"])
    assert all(n["id"] != "a" for n in payload["nodes"])

    store.undo()
    assert "a" in store.graph and "alpha" not in store.graph
    assert store.graph.has_edge("a", "b")
    store.redo()
    assert "alpha" in store.graph and "a" not in store.graph
    assert store.graph.has_edge("alpha", "b")


def test_rename_node_id_preserves_numeric_type_when_possible(store):
    store.graph.add_node(5, label="five")
    store.rename_node_id("5", "6")
    assert 6 in store.graph and "6" not in store.graph
    # Нечисловое ID превращает ключ в строку, а не теряет узел.
    store.rename_node_id("6", "six")
    assert "six" in store.graph and 6 not in store.graph


def test_rename_node_id_duplicate_raises_409(store):
    store.add_node("a", None)
    store.add_node("b", None)
    with pytest.raises(HTTPException) as exc:
        store.rename_node_id("a", "b")
    assert exc.value.status_code == 409


def test_rename_node_id_empty_raises_400(store):
    store.add_node("a", None)
    with pytest.raises(HTTPException) as exc:
        store.rename_node_id("a", "   ")
    assert exc.value.status_code == 400


def test_update_node_sets_color(store):
    store.add_node("a", "A")
    payload, changed = store.update_node("a", color="#ff0000")
    assert changed is True
    assert next(n for n in payload["nodes"] if n["id"] == "a")["attrs"]["color"] == "#ff0000"
    assert store.graph.nodes["a"]["color"] == "#ff0000"


def test_update_node_named_color(store):
    store.add_node("a", "A")
    payload, _ = store.update_node("a", color="tomato")
    assert next(n for n in payload["nodes"] if n["id"] == "a")["attrs"]["color"] == "tomato"


def test_update_node_invalid_color_raises_400(store):
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.update_node("a", color="not-a-color")
    assert exc.value.status_code == 400


def test_update_node_empty_color_removes(store):
    store.add_node("a", "A", color="#ff0000")
    payload, _ = store.update_node("a", color="")
    assert "color" not in next(n for n in payload["nodes"] if n["id"] == "a")["attrs"]
    assert "color" not in store.graph.nodes["a"]


def test_update_node_missing_raises_404(store):
    with pytest.raises(HTTPException) as exc:
        store.update_node("ghost", color="#ff0000")
    assert exc.value.status_code == 404


def test_update_node_label_only_keeps_color(store):
    store.add_node("a", "A", color="#ff0000")
    store.update_node("a", "B")
    assert store.graph.nodes["a"]["label"] == "B"
    assert store.graph.nodes["a"]["color"] == "#ff0000"


def test_update_node_unchanged_reports_no_change(store):
    store.add_node("a", "A", color="#ff0000")
    _, changed = store.update_node("a", "A", color="#ff0000")
    assert changed is False


def test_add_node_with_color(store):
    payload = store.add_node("a", "A", color="#00ff00")
    assert next(n for n in payload["nodes"] if n["id"] == "a")["attrs"]["color"] == "#00ff00"


def test_add_node_invalid_color_raises_400(store):
    with pytest.raises(HTTPException) as exc:
        store.add_node("a", "A", color="not-a-color")
    assert exc.value.status_code == 400


def test_undo_update_node_restores_label_and_color(store):
    store.add_node("a", "A", color="#ff0000")
    store.update_node("a", "B", color="#00ff00")
    payload = store.undo()
    node = next(n for n in payload["nodes"] if n["id"] == "a")
    assert node["label"] == "A"
    assert node["attrs"]["color"] == "#ff0000"
    store.redo()
    assert store.graph.nodes["a"]["label"] == "B"
    assert store.graph.nodes["a"]["color"] == "#00ff00"


def test_undo_remove_node_restores_color():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("a", "A", color="#123456")
    store.remove_node("a")
    store.undo()
    assert g.nodes["a"]["color"] == "#123456"


def test_undo_add_node_with_color(store):
    store.add_node("a", "A", color="#ff0000")
    store.undo()
    assert set(store.graph.nodes) == set()
    store.redo()
    assert store.graph.nodes["a"]["color"] == "#ff0000"


def test_remove_node(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    payload = store.remove_node("a")
    assert [n["id"] for n in payload["nodes"]] == ["b"]
    assert all("a" not in (l["source"], l["target"]) for l in payload["links"])


def test_remove_node_missing_raises_404(store):
    with pytest.raises(HTTPException) as exc:
        store.remove_node("nope")
    assert exc.value.status_code == 404


def test_remove_nodes_bulk(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_node("c", "C")
    store.add_edge("a", "b")
    store.add_edge("a", "c")
    payload = store.remove_nodes(["a", "b"])
    assert [n["id"] for n in payload["nodes"]] == ["c"]
    assert payload["links"] == []
    assert payload["stats"] == {"nodes": 1, "edges": 0}


def test_remove_nodes_dedups_ids(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.remove_nodes(["a", "a"])
    assert [n["id"] for n in payload["nodes"]] == ["b"]


def test_remove_nodes_empty_raises_400(store):
    with pytest.raises(HTTPException) as exc:
        store.remove_nodes([])
    assert exc.value.status_code == 400


def test_remove_nodes_missing_raises_404_and_removes_nothing(store):
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.remove_nodes(["a", "ghost"])
    assert exc.value.status_code == 404
    assert set(store.graph.nodes) == {"a"}


def test_undo_remove_nodes_restores_all_in_one_step(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_node("c", "C")
    store.add_edge("a", "b")
    store.add_edge("a", "c")
    store.graph.edges["a", "b"]["weight"] = 3
    store.remove_nodes(["a", "b"])
    payload = store.undo()
    assert set(store.graph.nodes) == {"a", "b", "c"}
    assert store.graph.has_edge("a", "b") and store.graph.has_edge("a", "c")
    assert store.graph.edges["a", "b"]["weight"] == 3
    assert payload["stats"] == {"nodes": 3, "edges": 2}
    store.redo()
    assert set(store.graph.nodes) == {"c"}


def test_undo_remove_nodes_restores_edge_between_removed_nodes_once(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    store.remove_nodes(["a", "b"])
    store.undo()
    assert store.graph.number_of_edges() == 1


def test_add_edge(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.add_edge("a", "b")
    assert payload["links"] == [{"source": "a", "target": "b", "key": "", "attrs": {}}]
    assert payload["stats"] == {"nodes": 2, "edges": 1}


def test_add_edge_with_weight_and_attrs(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.add_edge("a", "b", weight=2.5, attrs={"label": "related"})
    link = next(l for l in payload["links"] if {l["source"], l["target"]} == {"a", "b"})
    assert link["attrs"] == {"label": "related", "weight": 2.5}


def test_add_edge_missing_node_raises_404(store):
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.add_edge("a", "ghost")
    assert exc.value.status_code == 404


def test_add_self_loop(store):
    store.add_node("a", "A")
    payload = store.add_edge("a", "a")
    assert any(link["source"] == "a" and link["target"] == "a" for link in payload["links"])
    assert payload["stats"]["edges"] == 1
    # Повторная петля — конфликт.
    with pytest.raises(HTTPException) as exc:
        store.add_edge("a", "a")
    assert exc.value.status_code == 409


def test_add_duplicate_edge_raises_409(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    with pytest.raises(HTTPException) as exc:
        store.add_edge("b", "a")
    assert exc.value.status_code == 409


def test_remove_edge_both_orders(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    payload = store.remove_edge("b", "a")
    assert payload["links"] == []


def test_remove_edge_missing_raises_404(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    with pytest.raises(HTTPException) as exc:
        store.remove_edge("a", "b")
    assert exc.value.status_code == 404


def test_degree_in_payload(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_node("c", "C")
    store.add_edge("a", "b")
    store.add_edge("a", "c")
    degrees = {n["id"]: n["degree"] for n in store.payload()["nodes"]}
    assert degrees == {"a": 2, "b": 1, "c": 1}


def test_attrs_exclude_label_and_are_jsonable(store):
    store.graph.add_node("a", label="A", count=3, obj=object())
    node = store.payload()["nodes"][0]
    assert node["attrs"]["count"] == 3
    assert isinstance(node["attrs"]["obj"], str)
    assert "label" not in node["attrs"]


def test_int_node_ids_are_stringified(store):
    store.graph.add_node(42, label="Forty-two")
    node = store.payload()["nodes"][0]
    assert node["id"] == "42"
    assert node["label"] == "Forty-two"


def test_directed_edge_removal_requires_exact_order():
    store = GraphStore(nx.DiGraph())
    store.add_node("a", None)
    store.add_node("b", None)
    store.add_edge("a", "b")
    with pytest.raises(HTTPException) as exc:
        store.remove_edge("b", "a")
    assert exc.value.status_code == 404
    assert store.remove_edge("a", "b")["links"] == []


def test_single_source_of_truth():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    assert store.graph is g
    assert set(g.nodes) == {"a", "b"}
    assert g.has_edge("a", "b")
    assert g.nodes["a"]["label"] == "A"
    store.remove_node("a")
    assert set(g.nodes) == {"b"}
    assert not g.has_edge("a", "b")


def test_user_graph_is_not_copied():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("x", "X")
    assert "x" in g.nodes


def test_fingerprint_stable_for_equivalent_graphs():
    g1 = nx.Graph()
    g1.add_nodes_from([("a", {"label": "A"}), ("b", {"label": "B"})])
    g1.add_edge("a", "b", weight=1)
    g2 = nx.Graph()
    g2.add_nodes_from([("b", {"label": "B"}), ("a", {"label": "A"})])
    g2.add_edge("b", "a", weight=1)
    assert GraphStore(g1).fingerprint() == GraphStore(g2).fingerprint()


def test_fingerprint_changes_on_mutation():
    g = nx.Graph()
    g.add_node("a", label="A")
    store = GraphStore(g)
    before = store.fingerprint()
    g.add_node("b", label="B")
    assert store.fingerprint() != before
    g.add_edge("a", "b")
    assert store.fingerprint() != before


def test_fingerprint_changes_on_label_change():
    g = nx.Graph()
    g.add_node("a", label="A")
    store = GraphStore(g)
    before = store.fingerprint()
    g.nodes["a"]["label"] = "Renamed"
    assert store.fingerprint() != before


def test_fingerprint_directed_respects_edge_order():
    g1 = nx.DiGraph()
    g1.add_edge("a", "b")
    g2 = nx.DiGraph()
    g2.add_edge("b", "a")
    assert GraphStore(g1).fingerprint() != GraphStore(g2).fingerprint()


def test_payload_contains_revision(store):
    store.add_node("a", "A")
    payload = store.payload()
    assert isinstance(payload["revision"], str) and len(payload["revision"]) == 64


def test_fingerprint_stable_for_nonserializable_attrs():
    g = nx.Graph()
    g.add_node("a", label="A", obj=object())
    store = GraphStore(g)
    assert store.fingerprint() == store.fingerprint()


def test_payload_directed_flag():
    assert GraphStore(nx.Graph()).payload()["directed"] is False
    assert GraphStore(nx.DiGraph()).payload()["directed"] is True


def test_payload_undo_flags(store):
    assert store.payload()["canUndo"] is False and store.payload()["canRedo"] is False
    store.add_node("a", "A")
    assert store.payload()["canUndo"] is True
    store.undo()
    assert store.payload()["canUndo"] is False and store.payload()["canRedo"] is True
    store.redo()
    assert store.payload()["canUndo"] is True and store.payload()["canRedo"] is False


def test_undo_add_node(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.undo()
    assert [n["id"] for n in payload["nodes"]] == ["a"]
    payload = store.redo()
    assert {n["id"] for n in payload["nodes"]} == {"a", "b"}


def test_undo_rename(store):
    store.add_node("a", "A")
    store.rename_node("a", "B")
    payload = store.undo()
    assert next(n for n in payload["nodes"] if n["id"] == "a")["label"] == "A"
    assert next(n for n in store.redo()["nodes"] if n["id"] == "a")["label"] == "B"


def test_undo_remove_node_restores_edges_and_attrs():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    g.edges["a", "b"]["weight"] = 3
    store.remove_node("a")
    payload = store.undo()
    assert set(g.nodes) == {"a", "b"}
    assert g.nodes["a"]["label"] == "A"
    assert g.has_edge("a", "b")
    assert g.edges["a", "b"]["weight"] == 3
    assert payload["stats"] == {"nodes": 2, "edges": 1}


def test_undo_add_edge(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    payload = store.undo()
    assert payload["links"] == []
    assert store.redo()["links"] == [{"source": "a", "target": "b", "key": "", "attrs": {}}]


def test_edge_attrs_in_payload():
    g = nx.Graph()
    g.add_edge("a", "b", weight=3)
    payload = GraphStore(g).payload()
    assert payload["links"] == [{"source": "a", "target": "b", "key": "", "attrs": {"weight": 3}}]


def test_undo_remove_edge_restores_attrs():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    g.edges["a", "b"]["weight"] = 7
    store.remove_edge("a", "b")
    store.undo()
    assert g.has_edge("a", "b")
    assert g.edges["a", "b"]["weight"] == 7


def test_undo_empty_raises(store):
    with pytest.raises(HTTPException) as exc:
        store.undo()
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:
        store.redo()
    assert exc.value.status_code == 409


def test_new_edit_clears_redo(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.undo()
    store.add_node("c", "C")
    with pytest.raises(HTTPException) as exc:
        store.redo()
    assert exc.value.status_code == 409


def test_undo_multiple_steps(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    store.undo()
    store.undo()
    store.undo()
    assert set(store.graph.nodes) == set()
    store.redo()
    store.redo()
    store.redo()
    assert set(store.graph.nodes) == {"a", "b"}
    assert store.graph.has_edge("a", "b")


def test_undo_after_external_change_raises_409():
    g = nx.Graph()
    store = GraphStore(g)
    store.add_node("a", "A")
    g.remove_node("a")
    with pytest.raises(HTTPException) as exc:
        store.undo()
    assert exc.value.status_code == 409


def test_undo_directed_graph():
    store = GraphStore(nx.DiGraph())
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_edge("a", "b")
    store.undo()
    assert not store.graph.has_edge("a", "b")
    store.redo()
    assert store.graph.has_edge("a", "b")
    assert store.graph.is_directed()


def test_add_node_with_hyperedge_flag(store):
    payload = store.add_node("h", "H", hyperedge=True)
    node = next(n for n in payload["nodes"] if n["id"] == "h")
    assert node["hyper"] is True
    assert store.graph.nodes["h"]["hyperedge"] is True


def test_payload_hyper_flag_defaults_false(store):
    store.add_node("a", "A")
    assert store.payload()["nodes"][0]["hyper"] is False


def test_update_node_hyper_toggle(store):
    store.add_node("a", "A")
    payload, changed = store.update_node("a", hyperedge=True)
    assert changed is True
    assert next(n for n in payload["nodes"] if n["id"] == "a")["hyper"] is True
    payload, changed = store.update_node("a", hyperedge=False)
    assert changed is True
    assert next(n for n in payload["nodes"] if n["id"] == "a")["hyper"] is False
    _, changed = store.update_node("a", hyperedge=False)
    assert changed is False


def test_add_hyperedge_creates_hub_and_links(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_node("c", "C")
    payload = store.add_hyperedge(["a", "b", "c"], hub_id="team", label="Team")
    hub = next(n for n in payload["nodes"] if n["id"] == "team")
    assert hub["hyper"] is True
    assert hub["label"] == "Team"
    assert payload["stats"] == {"nodes": 4, "edges": 3}
    assert store.graph.has_edge("team", "a")


def test_add_hyperedge_with_weight(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.add_hyperedge(["a", "b"], hub_id="team", weight=4)
    hub = next(n for n in payload["nodes"] if n["id"] == "team")
    assert hub["attrs"]["weight"] == 4
    for link in payload["links"]:
        if "team" in (link["source"], link["target"]):
            assert link["attrs"]["weight"] == 4


def test_add_hyperedge_auto_id_and_undo_redo_single_step(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    payload = store.add_hyperedge(["a", "b"])
    hub_id = next(n["id"] for n in payload["nodes"] if n["hyper"])
    assert hub_id.startswith("hyper-")
    payload = store.undo()
    assert all(not n["hyper"] for n in payload["nodes"])
    assert payload["stats"] == {"nodes": 2, "edges": 0}
    payload = store.redo()
    assert any(n["hyper"] for n in payload["nodes"])
    assert payload["stats"]["edges"] == 2


def test_add_hyperedge_requires_at_least_one_member(store):
    store.add_node("a", "A")
    payload = store.add_hyperedge(["a"], hub_id="solo")
    assert next(n for n in payload["nodes"] if n["id"] == "solo")["hyper"] is True
    assert payload["stats"] == {"nodes": 2, "edges": 1}
    # Повторяющиеся ID схлопываются в одного участника.
    payload = store.add_hyperedge(["a", "a"], hub_id="dup")
    assert payload["stats"] == {"nodes": 3, "edges": 2}
    with pytest.raises(HTTPException) as exc:
        store.add_hyperedge([])
    assert exc.value.status_code == 400


def test_add_hyperedge_missing_member_raises_404_and_creates_nothing(store):
    store.add_node("a", "A")
    with pytest.raises(HTTPException) as exc:
        store.add_hyperedge(["a", "ghost"])
    assert exc.value.status_code == 404
    assert set(store.graph.nodes) == {"a"}


def test_add_hyperedge_allows_nested_hyperedge(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_node("c", "C")
    store.add_hyperedge(["a", "b"], hub_id="h1")
    payload = store.add_hyperedge(["h1", "c"], hub_id="h2")
    assert store.graph.has_edge("h2", "h1")
    assert store.graph.has_edge("h2", "c")
    h2 = next(n for n in payload["nodes"] if n["id"] == "h2")
    assert h2["hyper"] is True
    assert store.stats()["nested"] is True


def test_remove_hyperedge_hub_keeps_members(store):
    store.add_node("a", "A")
    store.add_node("b", "B")
    store.add_hyperedge(["a", "b"], hub_id="h")
    payload = store.remove_node("h")
    assert {n["id"] for n in payload["nodes"]} == {"a", "b"}
    assert payload["links"] == []
    store.undo()
    assert set(store.graph.nodes) == {"a", "b", "h"}
    assert store.graph.has_edge("h", "a")
