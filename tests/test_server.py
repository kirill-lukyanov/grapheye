import json
import urllib.error
import urllib.request

import pytest

BASE = "http://127.0.0.1:8123"


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {}


@pytest.mark.integration
def test_server_serves_demo_graph(server):
    st, data = req("GET", "/api/graph")
    assert st == 200
    assert data["stats"] == {"nodes": 14, "edges": 17}


@pytest.mark.integration
def test_server_mutations_over_http(server):
    st, data = req("POST", "/api/graph/nodes", {"id": "X", "label": "Тест"})
    assert st == 200 and any(n["id"] == "X" for n in data["nodes"])

    st, data = req("PUT", "/api/graph/nodes/X", {"label": "Renamed"})
    assert st == 200 and any(n["id"] == "X" and n["label"] == "Renamed" for n in data["nodes"])

    st, data = req("POST", "/api/graph/edges", {"source": "X", "target": "Obsidian"})
    assert st == 200 and len(data["links"]) == 18

    assert req("POST", "/api/graph/edges", {"source": "Obsidian", "target": "X"})[0] == 409

    st, data = req("DELETE", "/api/graph/edges", {"source": "X", "target": "Obsidian"})
    assert st == 200 and len(data["links"]) == 17

    st, data = req("DELETE", "/api/graph/nodes/X")
    assert st == 200 and all(n["id"] != "X" for n in data["nodes"])


@pytest.mark.integration
def test_server_serves_index_and_static(server):
    with urllib.request.urlopen(BASE + "/", timeout=5) as resp:
        assert "GraphEye" in resp.read().decode()
    with urllib.request.urlopen(BASE + "/static/app.js", timeout=5) as resp:
        assert resp.status == 200
