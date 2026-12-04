import math

import networkx as nx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from grapheye.app import GraphStore, create_app


@pytest.fixture
def store():
    g = nx.Graph()
    g.add_edges_from([("a", "b"), ("b", "c"), ("c", "a")])
    return GraphStore(g)


def _attrs(store, node_id):
    return next(n for n in store.payload()["nodes"] if n["id"] == node_id)["attrs"]


def test_set_positions_writes_xyz_and_undo_redo(store):
    store.set_positions({"a": [10, 20], "b": [30, 40, 50]})
    assert _attrs(store, "a")["x"] == 10
    assert _attrs(store, "a")["z"] == 0
    assert _attrs(store, "b")["z"] == 50
    store.undo()
    assert "x" not in _attrs(store, "a")
    assert "x" not in _attrs(store, "b")
    store.redo()
    assert _attrs(store, "a")["x"] == 10


def test_set_positions_errors(store):
    with pytest.raises(HTTPException) as exc:
        store.set_positions({})
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.set_positions({"ghost": [0, 0]})
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        store.set_positions({"a": [float("inf"), 0]})
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.set_positions({"a": [1]})
    assert exc.value.status_code == 400
    # Ничего не записалось после ошибок.
    assert "x" not in _attrs(store, "a")


def test_clear_positions_removes_xyz_and_undo(store):
    store.set_positions({"a": [10, 20, 30], "b": [40, 50]})
    payload = store.clear_positions()
    assert payload["stats"]["nodes"] == 3
    for node in ("a", "b", "c"):
        assert not ({"x", "y", "z"} & set(_attrs(store, node)))
    store.undo()
    assert _attrs(store, "a")["x"] == 10
    assert _attrs(store, "b")["z"] == 0
    store.redo()
    assert "x" not in _attrs(store, "a")


def test_clear_positions_subset_and_errors(store):
    store.set_positions({"a": [1, 2], "b": [3, 4]})
    store.clear_positions(["a"])
    assert "x" not in _attrs(store, "a")
    assert _attrs(store, "b")["x"] == 3
    with pytest.raises(HTTPException) as exc:
        store.clear_positions([])
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.clear_positions(["ghost"])
    assert exc.value.status_code == 404
    # Узел без позиций — no-op без лишней записи в истории.
    store.clear_positions(["c"])
    store.undo()
    assert _attrs(store, "a")["x"] == 1
    assert _attrs(store, "b")["x"] == 3


def test_apply_layout_excludes_hyper_hubs_and_centers_them():
    """Хабы не влияют на networkx-раскладку и получают центроид участников."""
    g = nx.Graph()
    g.add_nodes_from(["a", "b", "c"])
    g.add_node("team", hyperedge=True)
    g.add_edges_from([("team", "a"), ("team", "b"), ("team", "c")])

    store = GraphStore(g)
    by_id = {n["id"]: n["attrs"] for n in store.apply_layout("circular")["nodes"]}

    # Раскладка не-хабов совпадает с раскладкой графа без хаба.
    plain = g.copy()
    plain.remove_node("team")
    reference = GraphStore(plain)
    ref_by_id = {n["id"]: n["attrs"] for n in reference.apply_layout("circular")["nodes"]}
    for node in ("a", "b", "c"):
        assert by_id[node]["x"] == pytest.approx(ref_by_id[node]["x"])
        assert by_id[node]["y"] == pytest.approx(ref_by_id[node]["y"])

    cx = sum(by_id[node]["x"] for node in ("a", "b", "c")) / 3
    cy = sum(by_id[node]["y"] for node in ("a", "b", "c")) / 3
    assert by_id["team"]["x"] == pytest.approx(cx)
    assert by_id["team"]["y"] == pytest.approx(cy)
    assert by_id["team"]["z"] == 0

    store.undo()
    assert all("x" not in _attrs(store, node) for node in ("a", "b", "c", "team"))


def test_apply_layout_nested_hyper_hub_centroid_uses_all_leaves():
    """Центроид родителя — по листьям всего поддерева, а не по прямому ребру."""
    g = nx.Graph()
    g.add_nodes_from(["a", "b"])
    g.add_node("child", hyperedge=True)
    g.add_edges_from([("child", "a"), ("child", "b")])
    g.add_node("c")
    g.add_node("parent", hyperedge=True)  # добавлен позже -> родитель в Graph
    g.add_edges_from([("parent", "child"), ("parent", "c")])

    store = GraphStore(g)
    by_id = {n["id"]: n["attrs"] for n in store.apply_layout("circular")["nodes"]}

    child_x = (by_id["a"]["x"] + by_id["b"]["x"]) / 2
    child_y = (by_id["a"]["y"] + by_id["b"]["y"]) / 2
    assert by_id["child"]["x"] == pytest.approx(child_x)
    assert by_id["child"]["y"] == pytest.approx(child_y)

    parent_x = (by_id["a"]["x"] + by_id["b"]["x"] + by_id["c"]["x"]) / 3
    parent_y = (by_id["a"]["y"] + by_id["b"]["y"] + by_id["c"]["y"]) / 3
    assert by_id["parent"]["x"] == pytest.approx(parent_x)
    assert by_id["parent"]["y"] == pytest.approx(parent_y)


def test_apply_layout_subset_moves_selected_hyper_hub_only():
    """nodes ограничивает запись; выбранный хаб получает центроид старых позиций."""
    g = nx.Graph()
    g.add_nodes_from([("a", {"x": 0, "y": 0}), ("b", {"x": 10, "y": 20})])
    g.add_node("hub", hyperedge=True)
    g.add_edges_from([("hub", "a"), ("hub", "b")])

    store = GraphStore(g)
    store.apply_layout("spring", nodes=["hub"])
    assert _attrs(store, "hub")["x"] == pytest.approx(5)
    assert _attrs(store, "hub")["y"] == pytest.approx(10)
    # Невыделенные узлы не переписываются.
    assert _attrs(store, "a") == {"x": 0, "y": 0}
    assert _attrs(store, "b") == {"x": 10, "y": 20}


def test_apply_layout_circular_sets_xyz_and_undo(store):
    payload = store.apply_layout("circular")
    by_id = {n["id"]: n["attrs"] for n in payload["nodes"]}
    assert all(({"x", "y", "z"} <= set(by_id[n])) for n in ("a", "b", "c"))
    # Круг: радиусы от центра почти равны.
    cx = sum(by_id[n]["x"] for n in ("a", "b", "c")) / 3
    cy = sum(by_id[n]["y"] for n in ("a", "b", "c")) / 3
    import math

    radii = [math.hypot(by_id[n]["x"] - cx, by_id[n]["y"] - cy) for n in ("a", "b", "c")]
    assert max(radii) - min(radii) < max(radii) * 0.05 + 1e-6
    store.undo()
    assert all("x" not in _attrs(store, n) for n in ("a", "b", "c"))
    store.redo()
    assert "x" in _attrs(store, "a")


def test_apply_layout_subset_writes_only_selected():
    g = nx.Graph()
    g.add_edges_from([("a", "b"), ("b", "c")])
    store = GraphStore(g)
    store.apply_layout("spring", nodes=["a"])
    assert "x" in _attrs(store, "a")
    assert "x" not in _attrs(store, "b")
    assert "x" not in _attrs(store, "c")
    store.undo()
    assert "x" not in _attrs(store, "a")


def test_apply_layout_errors(store):
    with pytest.raises(HTTPException) as exc:
        store.apply_layout("nope")
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.apply_layout("spring", scale=-5)
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.apply_layout("spring", nodes=[])
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        store.apply_layout("spring", nodes=["ghost"])
    assert exc.value.status_code == 404
    # K5 непланарен.
    k5 = GraphStore(nx.complete_graph(5))
    with pytest.raises(HTTPException) as exc:
        k5.apply_layout("planar")
    assert exc.value.status_code == 400


def test_apply_layout_empty_graph():
    store = GraphStore(nx.Graph())
    assert store.apply_layout("spring")["stats"] == {"nodes": 0, "edges": 0}


def test_shell_layout_uses_bfs_shells():
    """«Оболочки» — концентрические BFS-слои, а не один общий круг."""
    store = GraphStore(nx.path_graph(5))
    by_id = {n["id"]: n["attrs"] for n in store.apply_layout("shell")["nodes"]}
    radii = sorted({round(math.hypot(by_id[str(i)]["x"], by_id[str(i)]["y"]), 3) for i in range(5)})
    # 1 — центр (0), затем кольца 75, 150, 225 при scale=300.
    assert radii == [0.0, 75.0, 150.0, 225.0]


def test_layout_dim_two_writes_flat_positions():
    """dim=2 у spectral не прячет структуру в Z."""
    store = GraphStore(nx.path_graph(6))
    by_id = {n["id"]: n["attrs"] for n in store.apply_layout("spectral", dim=2)["nodes"]}
    assert all(by_id[str(i)]["z"] == 0 for i in range(6))
    xs = {round(by_id[str(i)]["x"], 3) for i in range(6)}
    assert len(xs) > 2


def test_layout_api_dim_validation():
    g = nx.path_graph(5)
    client = TestClient(create_app(g))
    r = client.post("/api/graph/layout", json={"name": "spectral", "dim": 2})
    assert r.status_code == 200
    assert all(n["attrs"]["z"] == 0 for n in r.json()["nodes"] if not n.get("hyper"))
    assert client.post("/api/graph/layout", json={"name": "shell", "dim": 3}).status_code == 400
    assert client.post("/api/graph/layout", json={"name": "spectral", "dim": 4}).status_code == 422


def test_layout_and_positions_api():
    g = nx.Graph()
    g.add_edges_from([("a", "b"), ("b", "c")])
    client = TestClient(create_app(g))
    r = client.post("/api/graph/layout", json={"name": "spring"})
    assert r.status_code == 200
    by_id = {n["id"]: n["attrs"] for n in r.json()["nodes"]}
    assert all(({"x", "y", "z"} <= set(by_id[n])) for n in ("a", "b", "c"))
    assert g.nodes["a"]["x"] == by_id["a"]["x"]

    r = client.post("/api/graph/positions", json={"positions": {"a": [1, 2, 3]}})
    assert r.status_code == 200
    assert g.nodes["a"]["x"] == 1 and g.nodes["a"]["z"] == 3

    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    assert g.nodes["a"]["x"] != 1

    assert client.post("/api/graph/layout", json={"name": "nope"}).status_code == 400
    assert client.post("/api/graph/positions", json={"positions": {}}).status_code == 400
    assert client.post("/api/graph/positions", json={"positions": {"ghost": [0, 0]}}).status_code == 404

    # Подмножество через API.
    g2 = nx.Graph()
    g2.add_edges_from([("a", "b"), ("b", "c")])
    client2 = TestClient(create_app(g2))
    r = client2.post("/api/graph/layout", json={"name": "spring", "nodes": ["a"]})
    assert r.status_code == 200
    assert "x" in g2.nodes["a"]
    assert "x" not in g2.nodes["b"]


def test_clear_positions_api():
    g = nx.Graph()
    g.add_edges_from([("a", "b"), ("b", "c")])
    client = TestClient(create_app(g))
    assert client.post("/api/graph/layout", json={"name": "spring"}).status_code == 200
    assert "x" in g.nodes["a"]

    r = client.request("DELETE", "/api/graph/positions", json={"nodes": ["a"]})
    assert r.status_code == 200
    assert "x" not in g.nodes["a"]
    assert "x" in g.nodes["b"]

    r = client.delete("/api/graph/positions")
    assert r.status_code == 200
    assert all("x" not in g.nodes[n] for n in ("a", "b", "c"))

    assert client.request("DELETE", "/api/graph/positions", json={"nodes": ["ghost"]}).status_code == 404
    assert client.request("DELETE", "/api/graph/positions", json={"nodes": []}).status_code == 400

    # Undo возвращает последнюю очистку (все узлы).
    assert client.post("/api/graph/undo").status_code == 200
    assert "x" in g.nodes["b"]
    assert "x" not in g.nodes["a"]


def test_layout_static_and_markup():
    from grapheye.demo import demo_graph

    client = TestClient(create_app(demo_graph()))
    r = client.get("/static/layouts.js")
    assert r.status_code == 200
    assert "computeLocalLayout" in r.text
    assert "export async function clearPositions" in client.get("/static/controller.js").text
    html = client.get("/").text
    assert "btn-layout" in html
    assert "layout-menu" in html
    assert "btn-clear-pos" in html
    assert 'id="btn-view"' not in html
    assert 'id="btn-shake"' in html
    assert 'title="Shake"' in html
