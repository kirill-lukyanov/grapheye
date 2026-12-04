import io
import json
import zipfile

import networkx as nx
import pytest
from fastapi.testclient import TestClient

from grapheye.app import create_app
from grapheye.demo import demo_graph


@pytest.fixture
def client():
    return TestClient(create_app(demo_graph()))


def test_get_graph_shape(client):
    r = client.get("/api/graph")
    assert r.status_code == 200
    data = r.json()
    assert set(data) == {"nodes", "links", "stats", "revision", "directed", "multigraph", "canUndo", "canRedo"}
    assert data["directed"] is False
    assert data["stats"] == {"nodes": 14, "edges": 17}
    assert len(data["nodes"]) == 14
    assert len(data["links"]) == 17
    assert {"id", "label", "attrs", "degree"} <= set(data["nodes"][0])


def test_node_crud(client):
    r = client.post("/api/graph/nodes", json={"id": "x1", "label": "X1"})
    assert r.status_code == 200
    assert any(n["id"] == "x1" and n["label"] == "X1" for n in r.json()["nodes"])

    assert client.post("/api/graph/nodes", json={"id": "x1", "label": "dup"}).status_code == 409

    r = client.put("/api/graph/nodes/x1", json={"label": "Renamed"})
    assert r.status_code == 200
    assert next(n for n in r.json()["nodes"] if n["id"] == "x1")["label"] == "Renamed"

    assert client.put("/api/graph/nodes/ghost", json={"label": "X"}).status_code == 404

    r = client.delete("/api/graph/nodes/x1")
    assert r.status_code == 200
    assert all(n["id"] != "x1" for n in r.json()["nodes"])

    assert client.delete("/api/graph/nodes/x1").status_code == 404


def test_rename_node_id_api(client):
    assert client.post("/api/graph/nodes", json={"id": "old", "label": "Old"}).status_code == 200
    assert client.post("/api/graph/nodes", json={"id": "other"}).status_code == 200
    assert client.post("/api/graph/edges", json={"source": "old", "target": "other"}).status_code == 200

    r = client.post("/api/graph/nodes/old/rename", json={"id": "new"})
    assert r.status_code == 200
    data = r.json()
    assert any(n["id"] == "new" and n["label"] == "Old" for n in data["nodes"])
    assert all(n["id"] != "old" for n in data["nodes"])
    assert any({l["source"], l["target"]} == {"new", "other"} for l in data["links"])

    assert client.post("/api/graph/nodes/new/rename", json={"id": "other"}).status_code == 409
    assert client.post("/api/graph/nodes/new/rename", json={"id": " "}).status_code == 400
    assert client.post("/api/graph/nodes/ghost/rename", json={"id": "x"}).status_code == 404

    assert client.post("/api/graph/undo").status_code == 200
    data = client.get("/api/graph").json()
    assert any(n["id"] == "old" for n in data["nodes"])
    assert all(n["id"] != "new" for n in data["nodes"])


def test_auto_node_id_generation(client):
    r = client.post("/api/graph/nodes", json={"id": "", "label": "Auto"})
    assert r.status_code == 200
    ids = [n["id"] for n in r.json()["nodes"]]
    assert any(i.startswith("node-") for i in ids)


def test_node_color_crud(client):
    r = client.post("/api/graph/nodes", json={"id": "cx", "label": "CX", "color": "#ff0000"})
    assert r.status_code == 200
    node = next(n for n in r.json()["nodes"] if n["id"] == "cx")
    assert node["attrs"]["color"] == "#ff0000"

    r = client.put("/api/graph/nodes/cx", json={"color": "#00ff00"})
    assert r.status_code == 200
    node = next(n for n in r.json()["nodes"] if n["id"] == "cx")
    assert node["attrs"]["color"] == "#00ff00"
    assert node["label"] == "CX"

    r = client.put("/api/graph/nodes/cx", json={"label": "Renamed", "color": "tomato"})
    assert r.status_code == 200
    node = next(n for n in r.json()["nodes"] if n["id"] == "cx")
    assert node["label"] == "Renamed"
    assert node["attrs"]["color"] == "tomato"

    r = client.put("/api/graph/nodes/cx", json={"color": ""})
    node = next(n for n in r.json()["nodes"] if n["id"] == "cx")
    assert "color" not in node["attrs"]

    assert client.put("/api/graph/nodes/cx", json={"color": "ошибка"}).status_code == 400
    assert client.put("/api/graph/nodes/ghost", json={"color": "#ff0000"}).status_code == 404


def test_node_color_undo_via_api(client):
    client.post("/api/graph/nodes", json={"id": "uc", "label": "UC", "color": "#ff0000"})
    r = client.put("/api/graph/nodes/uc", json={"color": "#00ff00"})
    assert r.status_code == 200
    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    node = next(n for n in r.json()["nodes"] if n["id"] == "uc")
    assert node["attrs"]["color"] == "#ff0000"


def test_node_attrs_patch_and_undo(client):
    client.post("/api/graph/nodes", json={"id": "xa", "label": "XA"})
    r = client.put("/api/graph/nodes/xa", json={"attrs": {"group": "team", "rank": 3}})
    assert r.status_code == 200
    node = next(n for n in r.json()["nodes"] if n["id"] == "xa")
    assert node["attrs"]["group"] == "team"
    assert node["attrs"]["rank"] == 3

    r = client.put("/api/graph/nodes/xa", json={"attrs": {"group": None}})
    node = next(n for n in r.json()["nodes"] if n["id"] == "xa")
    assert "group" not in node["attrs"]
    assert node["attrs"]["rank"] == 3

    r = client.post("/api/graph/undo")
    node = next(n for n in r.json()["nodes"] if n["id"] == "xa")
    assert node["attrs"]["group"] == "team"

    assert client.put("/api/graph/nodes/xa", json={"attrs": {"label": "nope"}}).status_code == 400


def test_bulk_delete_edges_one_undo(client):
    client.post("/api/graph/nodes", json={"id": "bd1", "label": "BD1"})
    client.post("/api/graph/nodes", json={"id": "bd2", "label": "BD2"})
    client.post("/api/graph/edges", json={"source": "bd1", "target": "Obsidian"})
    client.post("/api/graph/edges", json={"source": "bd2", "target": "Obsidian"})
    e0 = client.get("/api/graph").json()["stats"]["edges"]
    r = client.post(
        "/api/graph/edges/bulk-delete",
        json={"edges": [{"source": "bd1", "target": "Obsidian"}, {"source": "bd2", "target": "Obsidian"}]},
    )
    assert r.status_code == 200
    assert r.json()["stats"]["edges"] == e0 - 2
    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    assert r.json()["stats"]["edges"] == e0
    restored = {frozenset((l["source"], l["target"])) for l in r.json()["links"]}
    assert frozenset(("bd1", "Obsidian")) in restored
    assert frozenset(("bd2", "Obsidian")) in restored


def test_edge_attrs_patch_and_undo(client):
    client.post("/api/graph/nodes", json={"id": "e1", "label": "E1"})
    client.post("/api/graph/edges", json={"source": "e1", "target": "Obsidian"})
    r = client.put("/api/graph/edges", json={"source": "e1", "target": "Obsidian", "attrs": {"weight": 7}})
    assert r.status_code == 200
    link = next(
        l for l in r.json()["links"] if {l["source"], l["target"]} == {"e1", "Obsidian"}
    )
    assert link["attrs"]["weight"] == 7

    r = client.post("/api/graph/undo")
    link = next(
        l for l in r.json()["links"] if {l["source"], l["target"]} == {"e1", "Obsidian"}
    )
    assert "weight" not in link["attrs"]

    assert client.put("/api/graph/edges", json={"source": "e1", "target": "ghost", "attrs": {"weight": 1}}).status_code == 404


def test_edge_crud(client):
    client.post("/api/graph/nodes", json={"id": "x1", "label": "X1"})

    r = client.post("/api/graph/edges", json={"source": "x1", "target": "Obsidian"})
    assert r.status_code == 200
    assert len(r.json()["links"]) == 18

    assert client.post("/api/graph/edges", json={"source": "Obsidian", "target": "x1"}).status_code == 409
    assert client.post("/api/graph/edges", json={"source": "x1", "target": "ghost"}).status_code == 404
    r = client.post("/api/graph/edges", json={"source": "x1", "target": "x1"})
    assert r.status_code == 200
    assert any(link["source"] == "x1" and link["target"] == "x1" for link in r.json()["links"])

    r = client.request("DELETE", "/api/graph/edges", json={"source": "x1", "target": "Obsidian"})
    assert r.status_code == 200
    assert len(r.json()["links"]) == 18

    assert client.request("DELETE", "/api/graph/edges", json={"source": "Obsidian", "target": "x1"}).status_code == 404


def test_deleting_node_removes_incident_edges(client):
    client.post("/api/graph/nodes", json={"id": "x1", "label": "X1"})
    client.post("/api/graph/edges", json={"source": "x1", "target": "Obsidian"})
    r = client.delete("/api/graph/nodes/x1")
    assert all("x1" not in (l["source"], l["target"]) for l in r.json()["links"])


def test_bulk_delete_nodes(client):
    client.post("/api/graph/nodes", json={"id": "b1", "label": "B1"})
    client.post("/api/graph/nodes", json={"id": "b2", "label": "B2"})
    client.post("/api/graph/edges", json={"source": "b1", "target": "b2"})
    r = client.post("/api/graph/nodes/bulk-delete", json={"ids": ["b1", "b2"]})
    assert r.status_code == 200
    assert all(n["id"] not in ("b1", "b2") for n in r.json()["nodes"])
    assert r.json()["stats"]["edges"] == 17

    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    assert {n["id"] for n in r.json()["nodes"]} >= {"b1", "b2"}
    assert any({l["source"], l["target"]} == {"b1", "b2"} for l in r.json()["links"])


def test_bulk_delete_errors(client):
    client.post("/api/graph/nodes", json={"id": "b1", "label": "B1"})
    r = client.post("/api/graph/nodes/bulk-delete", json={"ids": ["b1", "ghost"]})
    assert r.status_code == 404
    assert any(n["id"] == "b1" for n in client.get("/api/graph").json()["nodes"])
    assert client.post("/api/graph/nodes/bulk-delete", json={"ids": []}).status_code == 400


def test_attributes_are_returned(client):
    client.post("/api/graph/nodes", json={"id": "x1", "label": "X1"})
    client.post("/api/graph/edges", json={"source": "x1", "target": "Obsidian"})
    data = client.get("/api/graph").json()
    node = next(n for n in data["nodes"] if n["id"] == "x1")
    assert node["degree"] == 1


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "GraphEye" in r.text
    assert r.headers["content-type"].startswith("text/html")


def test_health_endpoint(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_static_assets_served(client):
    for path in (
        "/static/app.js",
        "/static/style.css",
        "/static/favicon.svg",
        "/static/logo_dark.svg",
        "/static/logo_light.svg",
        "/favicon.ico",
        "/static/vendor/three.min.js",
        "/static/vendor/three-spritetext.min.js",
        "/static/vendor/3d-force-graph.min.js",
        "/static/vendor/force-graph.min.js",
        "/static/vendor/d3/d3-quadtree.min.js",
        "/static/vendor/d3/d3-dispatch.min.js",
        "/static/vendor/d3/d3-timer.min.js",
        "/static/vendor/d3/d3-force.min.js",
    ):
        r = client.get(path)
        assert r.status_code == 200, path


def test_index_uses_local_vendor_no_cdn(client):
    html = client.get("/").text
    assert "/static/vendor/three.min.js" in html
    assert "/static/vendor/3d-force-graph.min.js" in html
    assert "/static/vendor/force-graph.min.js" in html
    assert "unpkg.com" not in html
    assert "esm.sh" not in html
    assert "jsdelivr" not in html.lower()


def test_unknown_route_returns_404(client):
    assert client.get("/api/nowhere").status_code == 404


def test_revision_endpoint(client):
    r = client.get("/api/graph/revision")
    assert r.status_code == 200
    assert isinstance(r.json()["revision"], str)
    rev1 = r.json()["revision"]
    r = client.post("/api/graph/nodes", json={"id": "revtest", "label": "R"})
    assert r.status_code == 200
    assert r.json()["revision"] != rev1


def test_payload_contains_revision(client):
    data = client.get("/api/graph").json()
    assert isinstance(data.get("revision"), str) and len(data["revision"]) == 64


def test_undo_redo_endpoints(client):
    r = client.post("/api/graph/nodes", json={"id": "ux", "label": "UX"})
    assert r.status_code == 200
    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    assert all(n["id"] != "ux" for n in r.json()["nodes"])
    r = client.post("/api/graph/redo")
    assert r.status_code == 200
    assert any(n["id"] == "ux" for n in r.json()["nodes"])
    assert client.post("/api/graph/redo").status_code == 409


def test_directed_payload_flag():
    g = nx.DiGraph()
    g.add_edge("a", "b")
    client = TestClient(create_app(g))
    assert client.get("/api/graph").json()["directed"] is True


def test_mutations_reflect_in_passed_graph():
    g = nx.Graph()
    client = TestClient(create_app(g))
    client.post("/api/graph/nodes", json={"id": "a", "label": "A"})
    client.post("/api/graph/nodes", json={"id": "b", "label": "B"})
    client.post("/api/graph/edges", json={"source": "a", "target": "b"})
    assert set(g.nodes) == {"a", "b"}
    assert g.has_edge("a", "b")


def test_events_stream_sends_revision():
    import urllib.request

    from grapheye.notebook import start_server

    server, url = start_server(app=create_app(demo_graph()))
    try:
        with urllib.request.urlopen(url + "/api/graph/events", timeout=10) as r:
            assert r.status == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            chunk = r.read1(4096)
            assert b"event: revision" in chunk
            assert b'"revision"' in chunk
    finally:
        server.should_exit = True


def test_events_stream_broadcasts_on_mutation():
    import json
    import threading
    import time
    import urllib.request

    from grapheye.notebook import start_server

    server, url = start_server(app=create_app(demo_graph()))
    try:
        chunks = []

        def read_stream():
            r = urllib.request.urlopen(url + "/api/graph/events", timeout=10)
            chunks.append(r.read1(4096))
            chunks.append(r.read1(4096))
            r.close()

        t = threading.Thread(target=read_stream)
        t.start()
        deadline = time.time() + 5
        while not chunks and time.time() < deadline:
            time.sleep(0.05)
        assert chunks, "поток событий не начал слать события"
        req = urllib.request.Request(
            url + "/api/graph/nodes",
            data=json.dumps({"id": "sse1", "label": "SSE"}).encode(),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        assert urllib.request.urlopen(req, timeout=5).status == 200
        t.join(timeout=10)
        assert len(chunks) == 2
        assert all(b"event: revision" in c for c in chunks)
        assert chunks[0] != chunks[1]
    finally:
        server.should_exit = True

def test_hyperedge_crud_via_api(client):
    client.post("/api/graph/nodes", json={"id": "m1", "label": "M1"})
    client.post("/api/graph/nodes", json={"id": "m2", "label": "M2"})
    client.post("/api/graph/nodes", json={"id": "m3", "label": "M3"})
    r = client.post("/api/graph/hyperedges", json={"id": "team", "label": "Team", "members": ["m1", "m2", "m3"]})
    assert r.status_code == 200
    data = r.json()
    hub = next(n for n in data["nodes"] if n["id"] == "team")
    assert hub["hyper"] is True
    assert hub["attrs"].get("hyperedge") is True
    # hub deletion lifts the hyperedge, members stay
    r = client.delete("/api/graph/nodes/team")
    assert r.status_code == 200
    assert {n["id"] for n in r.json()["nodes"]} >= {"m1", "m2", "m3"}
    assert all("team" not in (l["source"], l["target"]) for l in r.json()["links"])
    r = client.post("/api/graph/undo")
    assert r.status_code == 200
    assert any(n["id"] == "team" and n["hyper"] for n in r.json()["nodes"])


def test_hyperedge_api_errors(client):
    client.post("/api/graph/nodes", json={"id": "e1", "label": "E1"})
    solo = client.post("/api/graph/hyperedges", json={"members": ["e1"]})
    assert solo.status_code == 200
    assert any(n["hyper"] for n in solo.json()["nodes"])
    assert client.post("/api/graph/hyperedges", json={"members": []}).status_code == 400
    assert client.post("/api/graph/hyperedges", json={"members": ["e1", "ghost"]}).status_code == 404
    r = client.post("/api/graph/nodes", json={"id": "hh", "label": "HH", "hyperedge": True})
    assert r.status_code == 200
    assert next(n for n in r.json()["nodes"] if n["id"] == "hh")["hyper"] is True
    r = client.put("/api/graph/nodes/hh", json={"hyperedge": False})
    assert r.status_code == 200
    assert next(n for n in r.json()["nodes"] if n["id"] == "hh")["hyper"] is False


def test_nested_hyperedge_via_api(client):
    for node_id in ("m1", "m2", "m3"):
        client.post("/api/graph/nodes", json={"id": node_id})
    assert client.post("/api/graph/hyperedges", json={"id": "h1", "members": ["m1", "m2"]}).status_code == 200
    r = client.post("/api/graph/hyperedges", json={"id": "h2", "members": ["h1", "m3"]})
    assert r.status_code == 200
    assert any(
        {link["source"], link["target"]} == {"h1", "h2"} for link in r.json()["links"]
    )
    stats = client.get("/api/graph/stats").json()
    assert stats["hyper"] is True
    assert stats["nested"] is True


def test_graph_stats(client):
    data = client.get("/api/graph/stats").json()
    assert data["nodes"] == 14
    assert data["edges"] == 17
    assert data["directed"] is False
    assert data["multigraph"] is False
    assert data["hyper"] is False
    assert data["nested"] is False
    assert data["components"]["count"] >= 1
    assert data["components"]["largest"] >= 1
    assert sum(data["components"]["sizes"]) == data["nodes"]
    # повторный вызов отдаёт тот же кэш
    assert client.get("/api/graph/stats").json() == data


def test_graph_stats_directed_weak_components():
    graph = nx.DiGraph()
    graph.add_edges_from([("a", "b"), ("c", "d")])
    data = TestClient(create_app(graph)).get("/api/graph/stats").json()
    assert data["directed"] is True
    assert data["components"] == {"count": 2, "largest": 2, "sizes": [2, 2]}


def test_graph_export_formats(client):
    headers = client.get("/api/graph/export?format=graphml")
    assert headers.status_code == 200
    assert "graph.graphml" in headers.headers["content-disposition"]
    graphml = nx.read_graphml(io.BytesIO(headers.content))
    assert graphml.number_of_nodes() == 14

    gexf = client.get("/api/graph/export?format=gexf")
    assert gexf.status_code == 200
    assert nx.read_gexf(io.BytesIO(gexf.content)).number_of_nodes() == 14

    gml = client.get("/api/graph/export?format=gml")
    assert gml.status_code == 200
    assert nx.read_gml(io.BytesIO(gml.content)).number_of_nodes() == 14

    payload = json.loads(client.get("/api/graph/export?format=json").content)
    assert {"nodes", "links", "directed", "multigraph", "graph"} <= set(payload)
    assert len(payload["nodes"]) == 14

    csv_zip = client.get("/api/graph/export?format=csv")
    assert csv_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(csv_zip.content)) as archive:
        assert set(archive.namelist()) == {"nodes.csv", "edges.csv"}
        nodes_csv = archive.read("nodes.csv").decode("utf-8-sig")
        edges_csv = archive.read("edges.csv").decode("utf-8-sig")
    assert nodes_csv.startswith("id,label")
    assert edges_csv.startswith("source,target")
    assert len(nodes_csv.strip().splitlines()) == 15
    assert len(edges_csv.strip().splitlines()) == 18

    assert client.get("/api/graph/export?format=bad").status_code == 422
