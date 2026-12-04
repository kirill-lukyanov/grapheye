import networkx as nx
import pytest

from grapheye.app import create_app
from grapheye.demo import demo_graph
from grapheye.notebook import start_server, stop_server


def _bind_base_url(request, url: str) -> None:
    """Тесты исторически используют модульный BASE; обновляем его на лету."""
    if hasattr(request.module, "BASE"):
        request.module.BASE = url


def _stop(server, page) -> None:
    """Остановить тестовый сервер без 5-секундного graceful shutdown.

    В браузере держится открытый SSE `/api/graph/events`; uvicorn ждёт его
    закрытия и join() выходит только по таймауту. Уводим страницу с приложения
    (SSE закрывается) и только затем останавливаем сервер.
    """
    try:
        page.goto("about:blank", wait_until="commit", timeout=2000)
    except Exception:  # noqa: BLE001 — страница могла быть уже закрыта
        pass
    stop_server(server)


@pytest.fixture
def server(request):
    server, url = start_server(app=create_app(demo_graph()))
    _bind_base_url(request, url)
    try:
        yield server
    finally:
        # UI-тесты держат SSE открытым в браузере: уводим уже созданную
        # страницу, чтобы не ждать graceful shutdown. Integration-тесты
        # браузера не используют — останавливаем сразу, без запуска Chromium.
        page = request.node.funcargs.get("page", None)
        if page is not None:
            _stop(server, page)
        else:
            stop_server(server)


@pytest.fixture
def directed_server(request, page):
    graph = nx.DiGraph()
    graph.add_nodes_from([("a", {"label": "A"}), ("b", {"label": "B"}), ("c", {"label": "C"})])
    graph.add_edges_from([("a", "b"), ("b", "c"), ("c", "a")])
    server, url = start_server(app=create_app(graph))
    try:
        yield url
    finally:
        _stop(server, page)


@pytest.fixture
def centered_server(request, page):
    """Граф ровно с размахом 400: старый resetView давал z=1000 и включал
    встроенный авто-фит 3d-force-graph на каждом изменении данных."""
    graph = nx.Graph()
    graph.add_node("left", label="Left", x=-200, y=0)
    graph.add_node("right", label="Right", x=200, y=0)
    graph.add_edge("left", "right")
    server, url = start_server(app=create_app(graph))
    _bind_base_url(request, url)
    try:
        yield url
    finally:
        _stop(server, page)


@pytest.fixture
def positions_server(request, page):
    graph = nx.Graph()
    graph.add_node("pinned", label="Pinned", x=100, y=-50, z=25)
    graph.add_node("loose", label="Loose")
    graph.add_edge("pinned", "loose")
    server, url = start_server(app=create_app(graph))
    try:
        yield url
    finally:
        _stop(server, page)


@pytest.fixture
def multigraph_server(request, page):
    graph = nx.MultiGraph()
    graph.add_nodes_from([("a", {"label": "A", "x": -80, "y": 0}), ("b", {"label": "B", "x": 80, "y": 0})])
    graph.add_edge("a", "b", key=0, weight=1)
    graph.add_edge("a", "b", key=1, weight=2)
    server, url = start_server(app=create_app(graph))
    _bind_base_url(request, url)
    try:
        yield url
    finally:
        _stop(server, page)
