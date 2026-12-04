import pickle

import networkx as nx
import pytest

import grapheye.cli as cli
from grapheye.cli import load_config, load_graph_file, resolve_options


def write_graph(tmp_path, graph, ext):
    path = tmp_path / f"graph.{ext}"
    if ext == "graphml":
        nx.write_graphml(graph, str(path))
    elif ext == "gexf":
        nx.write_gexf(graph, str(path))
    elif ext == "gml":
        nx.write_gml(graph, str(path))
    else:
        with open(str(path), "wb") as f:
            pickle.dump(graph, f)
    return str(path)


@pytest.mark.parametrize("ext", ["graphml", "gexf", "gpickle"])
def test_load_graph_file_roundtrip(tmp_path, ext):
    g = nx.Graph()
    g.add_nodes_from([("a", {"label": "A"}), ("b", {"label": "B"})])
    g.add_edge("a", "b", weight=3)
    loaded = load_graph_file(write_graph(tmp_path, g, ext), allow_pickle=(ext == "gpickle"))
    assert set(loaded.nodes) == {"a", "b"}
    assert loaded.nodes["a"]["label"] == "A"
    assert loaded.has_edge("a", "b")
    assert loaded["a"]["b"]["weight"] == 3


def test_load_graph_file_gml_roundtrip(tmp_path):
    g = nx.Graph()
    g.add_nodes_from(["a", "b"])
    g.add_edge("a", "b")
    loaded = load_graph_file(write_graph(tmp_path, g, "gml"))
    assert set(loaded.nodes) == {"a", "b"}
    assert loaded.has_edge("a", "b")


def test_load_graph_file_unsupported_format(tmp_path):
    path = tmp_path / "graph.xyz"
    path.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_graph_file(str(path))


def test_load_graph_file_missing_file():
    with pytest.raises(SystemExit):
        load_graph_file("no_such_file.graphml")


def test_load_graph_file_pickle_requires_opt_in(tmp_path):
    g = nx.Graph()
    g.add_node("a")
    path = write_graph(tmp_path, g, "gpickle")
    with pytest.raises(SystemExit):
        load_graph_file(path)


def test_load_graph_file_directed(tmp_path):
    path = tmp_path / "dig.graphml"
    g = nx.DiGraph()
    g.add_edge("a", "b")
    nx.write_graphml(g, str(path))
    loaded = load_graph_file(str(path))
    assert loaded.is_directed()


def test_load_config(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"host": "0.0.0.0", "port": 8123, "graph": "g.graphml", "open": true, "unknown": 1}', encoding="utf-8")
    assert load_config(str(p)) == {"host": "0.0.0.0", "port": 8123, "graph": "g.graphml", "open": True}


def test_load_config_bad_json(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{oops", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_config(str(p))


def test_load_config_not_object(tmp_path):
    p = tmp_path / "arr.json"
    p.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_config(str(p))


class FakeArgs:
    def __init__(self, host=None, port=None, graph=None, open=False):
        self.host = host
        self.port = port
        self.graph = graph
        self.open = open


def test_resolve_options_priority_cli_over_config_over_env():
    cfg = {"host": "2.2.2.2", "port": 2222, "graph": "b.graphml", "open": False}
    env = {"GRAPHEYE_HOST": "3.3.3.3", "GRAPHEYE_PORT": "3333"}
    r = resolve_options(FakeArgs(host="1.1.1.1", port=1111, graph="a.graphml", open=True), cfg, env)
    assert r == {
        "host": "1.1.1.1",
        "port": 1111,
        "graph": "a.graphml",
        "open": True,
        "token": None,
        "allow_pickle": False,
    }


def test_resolve_options_config_over_env():
    cfg = {"host": "2.2.2.2", "port": 2222, "graph": "b.graphml"}
    env = {"GRAPHEYE_HOST": "3.3.3.3", "GRAPHEYE_PORT": "3333"}
    r = resolve_options(FakeArgs(), cfg, env)
    assert r["host"] == "2.2.2.2" and r["port"] == 2222 and r["graph"] == "b.graphml" and r["open"] is False


def test_resolve_options_env_over_defaults():
    env = {"GRAPHEYE_HOST": "3.3.3.3", "GRAPHEYE_PORT": "3333"}
    r = resolve_options(FakeArgs(), {}, env)
    assert r["host"] == "3.3.3.3" and r["port"] == 3333


def test_resolve_options_defaults():
    r = resolve_options(FakeArgs(), {}, {})
    assert r == {
        "host": "127.0.0.1",
        "port": 8000,
        "graph": None,
        "open": False,
        "token": None,
        "allow_pickle": False,
    }


def test_resolve_options_env_graph_token_pickle():
    env = {"GRAPHEYE_GRAPH": "env.graphml", "GRAPHEYE_TOKEN": "secret", "GRAPHEYE_ALLOW_PICKLE": "1"}
    r = resolve_options(FakeArgs(), {}, env)
    assert r["graph"] == "env.graphml"
    assert r["token"] == "secret"
    assert r["allow_pickle"] is True


def test_resolve_options_no_open_wins():
    r = resolve_options(FakeArgs(open=False), {"open": True}, {})
    assert r["open"] is False


@pytest.mark.parametrize(
    ("argv", "log_level", "access_log"),
    [
        ([], "info", True),
        (["--quiet"], "warning", False),
        (["-q"], "warning", False),
    ],
)
def test_main_quiet_flag(monkeypatch, argv, log_level, access_log):
    captured = {}

    class FakeConfig:
        def __init__(self, app, **kwargs):
            captured.update(kwargs)

    class FakeServer:
        def __init__(self, config):
            self.config = config

        def run(self):
            return None

    monkeypatch.setattr("sys.argv", ["grapheye", *argv])
    monkeypatch.setattr(cli.uvicorn, "Config", FakeConfig)
    monkeypatch.setattr(cli.uvicorn, "Server", FakeServer)

    cli.main()

    assert captured["log_level"] == log_level
    assert captured["access_log"] is access_log
