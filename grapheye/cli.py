from __future__ import annotations

import argparse
import json
import os
import pickle
import socket
import sys
import threading
from urllib.parse import quote

import networkx as nx
import uvicorn

from .app import create_app
from .version import __version__

CONFIG_KEYS = {"host", "port", "graph", "open", "token", "allow_pickle"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def load_config(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"Failed to read config {path}: {e}")
    if not isinstance(cfg, dict):
        sys.exit(f"Config must be a JSON object: {path}")
    return {k: v for k, v in cfg.items() if k in CONFIG_KEYS}


def _parse_port(value, source: str) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        sys.exit(f"Invalid port ({source}): {value!r} — expected an integer 1..65535")
    if not 1 <= port <= 65535:
        sys.exit(f"Invalid port ({source}): {value!r} — expected an integer 1..65535")
    return port


def _parse_open(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "y")
    return False


def resolve_options(args, cfg: dict | None = None, env: dict | None = None) -> dict:
    cfg = cfg or {}
    env = env or {}

    if args.host is not None:
        host = args.host
    elif cfg.get("host"):
        host = cfg["host"]
    elif env.get("GRAPHEYE_HOST"):
        host = env["GRAPHEYE_HOST"]
    else:
        host = "127.0.0.1"

    if args.port is not None:
        port = _parse_port(args.port, "CLI")
    elif cfg.get("port") is not None:
        port = _parse_port(cfg["port"], "config")
    elif env.get("GRAPHEYE_PORT"):
        port = _parse_port(env["GRAPHEYE_PORT"], "env GRAPHEYE_PORT")
    else:
        port = 8000

    graph = args.graph or cfg.get("graph") or env.get("GRAPHEYE_GRAPH")

    cli_open = getattr(args, "open", None)
    if cli_open is not None:
        open_browser = bool(cli_open)
    elif "open" in cfg:
        open_browser = _parse_open(cfg.get("open"))
    elif env.get("GRAPHEYE_OPEN") is not None:
        open_browser = _parse_open(env.get("GRAPHEYE_OPEN"))
    else:
        open_browser = False

    token = getattr(args, "token", None) or cfg.get("token") or env.get("GRAPHEYE_TOKEN") or None
    allow_pickle = bool(
        getattr(args, "allow_pickle", False)
        or _parse_open(cfg.get("allow_pickle", False))
        or _parse_open(env.get("GRAPHEYE_ALLOW_PICKLE", False))
    )

    return {
        "host": host,
        "port": port,
        "graph": graph,
        "open": open_browser,
        "token": str(token) if token else None,
        "allow_pickle": allow_pickle,
    }


def _read_graph(path: str, allow_pickle: bool):
    if not os.path.isfile(path):
        sys.exit(f"Graph file not found: {path}")
    low = path.lower()
    try:
        if low.endswith(".graphml"):
            return nx.read_graphml(path)
        if low.endswith(".gexf"):
            return nx.read_gexf(path)
        if low.endswith(".gml"):
            return nx.read_gml(path)
        if low.endswith((".gpickle", ".pkl")):
            if not allow_pickle:
                sys.exit(
                    f"File {path}: loading pickle executes code. "
                    "For trusted files, run with --allow-pickle."
                )
            with open(path, "rb") as f:
                obj = pickle.load(f)
            if not isinstance(obj, nx.Graph):
                sys.exit(f"File {path}: expected a networkx graph, got {type(obj).__name__}")
            return obj
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 — format/encoding/pickle
        sys.exit(f"Failed to read graph {path}: {e}")
    sys.exit(f"Unsupported format: {path} (supported: .graphml/.gexf/.gml/.gpickle/.pkl)")


def load_graph_file(path: str, allow_pickle: bool = False):
    """Load a graph from a file; on error, exit the CLI with a clear message."""
    return _read_graph(path, allow_pickle)


def _is_loopback(host: str) -> bool:
    return host in LOOPBACK_HOSTS


def _browser_host(host: str) -> str:
    if host in ("0.0.0.0", "*"):
        return "127.0.0.1"
    if host in ("::", "[::]"):
        return "[::1]"
    return host


def _probe_host(host: str) -> str:
    if host in ("0.0.0.0", "*"):
        return "127.0.0.1"
    if host in ("::", "[::]"):
        return "::1"
    return host


def _open_browser_when_ready(host: str, port: int, url: str) -> None:
    probe = _probe_host(host)
    try:
        with socket.create_connection((probe, port), timeout=0.5):
            pass
    except OSError:
        return
    import webbrowser

    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(prog="grapheye", description="Visualize networkx graphs in the browser")
    parser.add_argument("--config", help="JSON settings file: {host, port, graph, open, token, allow_pickle}")
    parser.add_argument("--host", help="interface address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, help="port (default 8000)")
    parser.add_argument("--graph", help="path to a .graphml/.gexf/.gml/.gpickle file instead of starting with an empty graph")
    parser.add_argument("--token", help="access token for /api/* (or GRAPHEYE_TOKEN)")
    parser.add_argument("--allow-pickle", action="store_true", help="allow loading .gpickle/.pkl")
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress uvicorn logs (access log and INFO)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    open_group = parser.add_mutually_exclusive_group()
    open_group.add_argument("--open", dest="open", action="store_true", default=None, help="open the browser automatically")
    open_group.add_argument("--no-open", dest="open", action="store_false", help="do not open the browser")
    args = parser.parse_args()

    cfg = load_config(args.config) if args.config else {}
    opts = resolve_options(args, cfg, os.environ)

    graph = load_graph_file(opts["graph"], opts["allow_pickle"]) if opts["graph"] else nx.Graph()

    if not opts["token"] and not _is_loopback(opts["host"]):
        print(
            "WARNING: the server is listening on a non-loopback address without a token. "
            "Anyone on the network will be able to read and modify the graph. Use --token.",
            file=sys.stderr,
        )

    if opts["open"]:
        host = _browser_host(opts["host"])
        url = f"http://{host}:{opts['port']}/"
        if opts["token"]:
            url += "?token=" + quote(opts["token"])
        threading.Timer(1.5, _open_browser_when_ready, args=(opts["host"], opts["port"], url)).start()

    app = create_app(graph, token=opts["token"])
    config = uvicorn.Config(
        app,
        host=opts["host"],
        port=opts["port"],
        log_level="warning" if args.quiet else "info",
        access_log=not args.quiet,
        # Backstop: never wait longer than this for lingering connections.
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    # Serve in a worker thread: signals stay with the main thread, so Ctrl+C
    # first closes the never-ending SSE streams and only then stops uvicorn.
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while thread.is_alive():
            thread.join(timeout=0.5)
    except KeyboardInterrupt:
        app.state.hub.shutdown()
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    main()
