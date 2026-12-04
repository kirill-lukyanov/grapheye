import asyncio
import json
import threading
import time
import urllib.request

import networkx as nx
import pytest

from grapheye.app import create_app
from grapheye.demo import demo_graph
from grapheye.events import RevisionHub
from grapheye.notebook import start_server, stop_server
from grapheye.store import GraphStore


def _revision(event: str) -> str:
    data = next(line for line in event.splitlines() if line.startswith("data: "))
    return json.loads(data[len("data: ") :])["revision"]


def test_watcher_broadcasts_external_mutation():
    """Правка напрямую в graph (как G.add_node() из ноутбука) доходит до SSE."""
    store = GraphStore(nx.Graph())
    hub = RevisionHub(store, watch_interval=0.01)
    before = store.fingerprint()

    async def scenario():
        stream = hub.event_stream()
        initial = await stream.__anext__()
        store.graph.add_node("from-code", label="Code")
        changed = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return initial, changed

    initial, changed = asyncio.run(scenario())
    assert _revision(initial) == before
    assert _revision(changed) == store.fingerprint()
    assert _revision(initial) != _revision(changed)


def test_broadcast_if_changed_skips_unchanged_graph():
    store = GraphStore(nx.Graph())
    hub = RevisionHub(store, watch_interval=60)

    async def scenario():
        stream = hub.event_stream()
        initial = await stream.__anext__()
        assert hub.broadcast_if_changed() is False
        store.graph.add_node("x", label="X")
        assert hub.broadcast_if_changed() is True
        changed = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return initial, changed

    initial, changed = asyncio.run(scenario())
    assert _revision(initial) != _revision(changed)


def test_broadcast_if_changed_without_subscribers_is_noop():
    store = GraphStore(nx.Graph())
    hub = RevisionHub(store, watch_interval=60)
    store.graph.add_node("x")
    assert hub.broadcast_if_changed() is False


def test_shutdown_closes_event_stream():
    """hub.shutdown() ends open SSE streams so the server can stop with open tabs."""
    store = GraphStore(nx.Graph())
    hub = RevisionHub(store, watch_interval=60)

    async def scenario():
        stream = hub.event_stream()
        await stream.__anext__()  # initial revision
        hub.shutdown()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=2)

    asyncio.run(scenario())


def test_broadcast_shake_reaches_stream():
    """hub.broadcast_shake() delivers an `event: shake` to SSE subscribers."""
    store = GraphStore(nx.Graph())
    hub = RevisionHub(store, watch_interval=60)

    async def scenario():
        stream = hub.event_stream()
        initial = await stream.__anext__()
        assert initial.startswith("event: revision")
        hub.broadcast_shake()
        shake = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return shake

    assert asyncio.run(scenario()).startswith("event: shake")


def test_shake_endpoint_notifies_stream():
    """POST /api/graph/shake reaches an open browser stream without graph edits."""
    from fastapi.testclient import TestClient

    app = create_app(demo_graph())
    hub = app.state.hub
    received = []

    def consume():
        async def scenario():
            stream = hub.event_stream()
            received.append(await stream.__anext__())  # initial revision
            received.append(await asyncio.wait_for(stream.__anext__(), timeout=10))
            await stream.aclose()

        asyncio.run(scenario())

    t = threading.Thread(target=consume, daemon=True)
    t.start()
    time.sleep(0.5)  # let the subscriber register
    try:
        client = TestClient(app)
        before = client.get("/api/graph/revision").json()["revision"]
        r = client.post("/api/graph/shake")
        assert r.status_code == 200, r.text
        assert r.json()["revision"] == before
        t.join(timeout=15)
        assert len(received) == 2
        assert received[1].startswith("event: shake")
    finally:
        hub.shutdown()


def test_lifespan_shutdown_runs_without_subscribers():
    from fastapi.testclient import TestClient

    app = create_app(nx.Graph())
    with TestClient(app):
        pass


def test_stop_server_with_open_sse_connection():
    """stop_server() ends even with an open SSE tab (no manual close needed)."""
    server, url = start_server(app=create_app(demo_graph()))
    r = urllib.request.urlopen(url + "/api/graph/events", timeout=10)
    try:
        assert r.read1(4096), "event stream sent nothing"
        t0 = time.monotonic()
        stop_server(server, timeout=10)
        assert time.monotonic() - t0 < 8
        assert not server._thread.is_alive()
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001 — the server side already went away
            pass
        server.should_exit = True


def test_flush_instant_sync_tolerates_broken_hub(monkeypatch):
    from grapheye import notebook

    class GoodHub:
        def __init__(self):
            self.calls = 0

        def broadcast_if_changed(self):
            self.calls += 1

    class BrokenHub:
        def broadcast_if_changed(self):
            raise RuntimeError("boom")

    good = GoodHub()
    monkeypatch.setattr(notebook, "_instant_hubs", {good, BrokenHub()})
    notebook._flush_instant_sync()
    assert good.calls == 1


def test_events_stream_sees_external_graph_mutation():
    """Полный путь: мутация переданного G -> watcher -> SSE-событие."""
    g = demo_graph()
    app = create_app(g)
    app.state.hub._watch_interval = 0.05
    server, url = start_server(app=app)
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
        g.add_node("from-code", label="Code")
        t.join(timeout=10)
        assert len(chunks) == 2
        assert all(b"event: revision" in c for c in chunks)
        assert chunks[0] != chunks[1]
    finally:
        server.should_exit = True
