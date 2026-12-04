import json
import sys
import types
import urllib.request

import networkx as nx
import pytest

from grapheye.notebook import _image_state, show, show_image, start_server


def test_start_server_serves_graph():
    g = nx.Graph()
    g.add_node("a", label="A")
    server, url = start_server(graph=g)
    try:
        with urllib.request.urlopen(url + "/api/graph", timeout=5) as r:
            data = json.loads(r.read())
        assert data["stats"] == {"nodes": 1, "edges": 0}
        assert data["nodes"][0]["label"] == "A"
    finally:
        server.should_exit = True


def test_start_server_picks_free_ports():
    g = nx.Graph()
    s1, url1 = start_server(graph=g)
    s2, url2 = start_server(graph=g)
    try:
        assert url1 != url2
        with urllib.request.urlopen(url1 + "/api/graph", timeout=5) as r1, urllib.request.urlopen(url2 + "/api/graph", timeout=5) as r2:
            assert r1.status == 200
            assert r2.status == 200
    finally:
        s1.should_exit = True
        s2.should_exit = True


def test_http_mutations_reflect_in_local_graph():
    g = nx.Graph()
    g.add_node("a", label="A")
    server, url = start_server(graph=g)
    try:
        req = urllib.request.Request(
            url + "/api/graph/nodes",
            data=json.dumps({"id": "b", "label": "B"}).encode(),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5):
            pass
        assert "b" in g.nodes
        assert g.nodes["b"]["label"] == "B"
    finally:
        server.should_exit = True


def test_show_displays_iframe(monkeypatch):
    captured = {}

    class FakeIFrame:
        def __init__(self, url, width, height):
            captured["url"] = url
            captured["width"] = width
            captured["height"] = height

    display_mod = types.ModuleType("IPython.display")
    display_mod.IFrame = FakeIFrame
    display_mod.display = lambda obj: captured.setdefault("obj", obj)

    ipython_mod = types.ModuleType("IPython")
    ipython_mod.display = display_mod
    monkeypatch.setitem(sys.modules, "IPython", ipython_mod)
    monkeypatch.setitem(sys.modules, "IPython.display", display_mod)

    server = show(nx.Graph(), height=400)
    try:
        assert captured["url"].startswith("http://127.0.0.1:")
        assert captured["width"] == "100%"
        assert captured["height"] == 400
        assert captured["obj"] is not None
    finally:
        server.should_exit = True


def test_image_state_merges_settings():
    state = _image_state(
        {"theme": "light", "showWeights": True, "curveLinks": True, "showLabels": False}
    )
    assert state == {
        "settings": {
            "theme": "light",
            "showWeights": True,
            "curveLinks": True,
            "curveLinksUserSet": True,
            "showLabels": False,
        }
    }
    assert _image_state({"theme": "dark"}) == {"settings": {"theme": "dark"}}
    assert _image_state({"preset": "beauty"}) == {
        "settings": {"preset": "beauty", "light": True, "bloom": True}
    }
    assert _image_state({"preset": "simple", "light": True}) == {
        "settings": {"preset": "simple", "light": True, "bloom": False}
    }
    assert _image_state(None) is None
    with pytest.raises(ValueError):
        _image_state({"theme": "blue"})
    with pytest.raises(ValueError):
        _image_state({"groupColors": {1, 2}})


@pytest.mark.ui
def test_show_image_returns_png(monkeypatch):
    captured = {}

    class FakeImage:
        def __init__(self, data=None, format=None, width=None, height=None, **kwargs):
            captured["data"] = data
            captured["format"] = format
            captured["width"] = width
            captured["height"] = height
            self.data = data

    display_mod = types.ModuleType("IPython.display")
    display_mod.Image = FakeImage

    ipython_mod = types.ModuleType("IPython")
    ipython_mod.display = display_mod
    monkeypatch.setitem(sys.modules, "IPython", ipython_mod)
    monkeypatch.setitem(sys.modules, "IPython.display", display_mod)

    g = nx.Graph()
    g.add_node("a", label="A")
    g.add_node("b", label="B")
    g.add_edge("a", "b")

    image = show_image(g, width=320, height=240, wait=0.2, scale=1)
    assert captured["data"].startswith(b"\x89PNG\r\n\x1a\n")
    assert captured["format"] == "png"
    assert captured["width"] == 320
    assert captured["height"] == 240
    assert image.data == captured["data"]


def test_show_registers_post_run_cell_hook(monkeypatch):
    from grapheye import notebook

    registered = []

    class FakeEvents:
        def register(self, name, callback):
            registered.append((name, callback))

    class FakeShell:
        events = FakeEvents()

    display_mod = types.ModuleType("IPython.display")
    display_mod.IFrame = lambda url, width, height: None
    display_mod.display = lambda obj: None
    ipython_mod = types.ModuleType("IPython")
    ipython_mod.display = display_mod
    ipython_mod.get_ipython = lambda: FakeShell()
    monkeypatch.setitem(sys.modules, "IPython", ipython_mod)
    monkeypatch.setitem(sys.modules, "IPython.display", display_mod)
    monkeypatch.setattr(notebook, "_instant_hook_registered", False)
    monkeypatch.setattr(notebook, "_instant_hubs", set())

    server = show(nx.Graph())
    try:
        assert any(name == "post_run_cell" for name, _ in registered)
        assert notebook._instant_hubs
    finally:
        server.should_exit = True


def test_show_with_custom_app(monkeypatch):
    from fastapi.testclient import TestClient

    from grapheye.app import create_app

    app = create_app(nx.Graph())

    display_mod = types.ModuleType("IPython.display")
    display_mod.IFrame = lambda url, width, height: None
    display_mod.display = lambda obj: None
    ipython_mod = types.ModuleType("IPython")
    ipython_mod.display = display_mod
    monkeypatch.setitem(sys.modules, "IPython", ipython_mod)
    monkeypatch.setitem(sys.modules, "IPython.display", display_mod)

    server = show(app=app)
    try:
        with TestClient(app) as client:
            r = client.post("/api/graph/nodes", json={"id": "x", "label": "X"})
            assert r.status_code == 200
        with urllib.request.urlopen(f"http://127.0.0.1:{server.config.port}/api/graph", timeout=5) as r:
            data = json.loads(r.read())
        assert any(n["id"] == "x" for n in data["nodes"])
    finally:
        server.should_exit = True
