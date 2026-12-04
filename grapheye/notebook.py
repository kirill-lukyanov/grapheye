from __future__ import annotations

import errno
import json
import socket
import threading
import time
import urllib.request
import weakref
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import uvicorn

from .app import create_app

# Live hubs from show(): after each cell we check their revisions. WeakSet
# so stopped servers are not kept alive by the hook.
_instant_hubs: weakref.WeakSet = weakref.WeakSet()
_instant_hook_registered = False


def _flush_instant_sync(*_args: Any, **_kwargs: Any) -> None:
    """post_run_cell: broadcast changes made in the cell that just ran."""
    for hub in list(_instant_hubs):
        try:
            hub.broadcast_if_changed()
        except Exception:  # noqa: BLE001 — the hook must not break cell execution
            pass


def _register_instant_sync(app: Any) -> None:
    """Subscribe the app hub to post_run_cell once per IPython session."""
    global _instant_hook_registered
    hub = getattr(getattr(app, "state", None), "hub", None)
    if hub is None:
        return
    _instant_hubs.add(hub)
    if _instant_hook_registered:
        return
    try:
        from IPython import get_ipython

        shell = get_ipython()
        if shell is None:
            return
        shell.events.register("post_run_cell", _flush_instant_sync)
        _instant_hook_registered = True
    except Exception:  # noqa: BLE001 — outside IPython there is simply no hook
        pass


# Hide the editor UI while taking the snapshot: a notebook only needs the image.
_IMAGE_CSS = """
.toolbar, #brand, #status, #toast, #canvas-dock, #sidebar,
#context-menu, #empty-state, .scene-nav-info, .scene-tooltip {
  display: none !important;
}
"""

# Wait until physics stops moving nodes noticeably: otherwise fit is computed
# for one layout while the snapshot is taken of another (lots of empty space).
_SETTLE_JS = """
({ mode, timeout }) => new Promise((resolve) => {
  const g = window.__graphEye;
  const view = mode === "3d" ? g.getView3d() : g.getView2d();
  const started = performance.now();
  let prev = null;
  let stable = 0;
  const tick = () => {
    const cur = view.nodes
      .filter((n) => isFinite(n.x) && isFinite(n.y))
      .map((n) => [n.x, n.y, n.z || 0]);
    if (prev && cur.length === prev.length) {
      let max = 0;
      for (let i = 0; i < cur.length; i++) {
        max = Math.max(
          max,
          Math.abs(cur[i][0] - prev[i][0]),
          Math.abs(cur[i][1] - prev[i][1]),
          Math.abs(cur[i][2] - prev[i][2])
        );
      }
      stable = max < 0.5 ? stable + 1 : 0;
    } else {
      stable = 0;
    }
    prev = cur;
    if (stable >= 6 || performance.now() - started > timeout) resolve();
    else requestAnimationFrame(tick);
  };
  tick();
})
"""

# Fit to the real bbox of the rendered graph: in 2D by the canvas alpha
# pixels (including labels and arrows), in 3D by the Box3 of node groups
# (including label sprites and glow).
_FIT_JS = """
async ({ mode, pad }) => {
  const g = window.__graphEye;
  const is3d = mode === "3d";
  const graph = is3d ? g.Graph3 : g.Graph2;
  const view = is3d ? g.getView3d() : g.getView2d();
  const nodes = view.nodes.filter((n) => isFinite(n.x) && isFinite(n.y));
  if (!nodes.length) return null;
  const raf = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));

  const screenBox2d = () => {
    const host = document.getElementById("graph2d");
    const canvas = host && [...host.querySelectorAll("canvas")].find((c) => !c.classList.contains("hyper-overlay"));
    if (!canvas) return null;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const { width: w, height: h } = canvas;
    const data = ctx.getImageData(0, 0, w, h).data;
    let x0 = w, x1 = -1, y0 = h, y1 = -1;
    for (let y = 0; y < h; y++) {
      const row = y * w * 4;
      for (let x = 0; x < w; x++) {
        if (data[row + x * 4 + 3] > 8) {
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
    if (x1 < 0) return null;
    const sx = innerWidth / w, sy = innerHeight / h;
    return { x0: x0 * sx, x1: (x1 + 1) * sx, y0: y0 * sy, y1: (y1 + 1) * sy };
  };

  const screenBox3d = () => {
    const pts = [];
    for (const n of nodes) {
      if (n.__group && window.THREE) {
        const box = new THREE.Box3().setFromObject(n.__group);
        for (const x of [box.min.x, box.max.x])
          for (const y of [box.min.y, box.max.y])
            for (const z of [box.min.z, box.max.z])
              pts.push(graph.graph2ScreenCoords(x, y, z));
      } else {
        pts.push(graph.graph2ScreenCoords(n.x, n.y, n.z || 0));
      }
    }
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
  };

  const centerWorld = () => {
    if (!is3d) return null;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (const n of nodes) {
      const box = n.__group && window.THREE ? new THREE.Box3().setFromObject(n.__group) : null;
      if (box) {
        x0 = Math.min(x0, box.min.x); x1 = Math.max(x1, box.max.x);
        y0 = Math.min(y0, box.min.y); y1 = Math.max(y1, box.max.y);
        z0 = Math.min(z0, box.min.z); z1 = Math.max(z1, box.max.z);
      } else {
        x0 = Math.min(x0, n.x); x1 = Math.max(x1, n.x);
        y0 = Math.min(y0, n.y); y1 = Math.max(y1, n.y);
        z0 = Math.min(z0, n.z || 0); z1 = Math.max(z1, n.z || 0);
      }
    }
    return { x: (x0 + x1) / 2, y: (y0 + y1) / 2, z: (z0 + z1) / 2 };
  };

  const fitOnce = async () => {
    if (is3d) {
      const c = centerWorld();
      const cam = graph.camera();
      const old = (graph.controls && graph.controls().target) || { x: 0, y: 0, z: 0 };
      const dx = cam.position.x - old.x, dy = cam.position.y - old.y, dz = cam.position.z - old.z;
      graph.cameraPosition({ x: c.x + dx, y: c.y + dy, z: c.z + dz }, c, 0);
    } else {
      const b = screenBox2d();
      if (!b) return;
      const c = graph.screen2GraphCoords((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2);
      graph.centerAt(c.x, c.y, 0);
    }
    await raf(); await raf();
    const b = is3d ? screenBox3d() : screenBox2d();
    if (!b) return;
    const bw = Math.max(1, b.x1 - b.x0), bh = Math.max(1, b.y1 - b.y0);
    const k = Math.min(6, Math.max(0.2, Math.min((innerWidth - 2 * pad) / bw, (innerHeight - 2 * pad) / bh)));
    if (is3d) {
      const cam = graph.camera();
      const t = graph.controls().target;
      const dx = cam.position.x - t.x, dy = cam.position.y - t.y, dz = cam.position.z - t.z;
      const d = Math.hypot(dx, dy, dz) || 1;
      const nd = d / k;
      graph.cameraPosition(
        { x: t.x + (dx * nd) / d, y: t.y + (dy * nd) / d, z: t.z + (dz * nd) / d },
        { x: t.x, y: t.y, z: t.z },
        0
      );
    } else {
      graph.zoom(graph.zoom() * k, 0);
    }
    await raf(); await raf();
  };

  await fitOnce();
  await fitOnce();
  return is3d ? screenBox3d() : screenBox2d();
}
"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_ready(url: str, server_thread: threading.Thread, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError(f"Server failed to start (thread terminated): {url}")
        try:
            # The root is available even when a token is enabled (the page is
            # served while the API is protected by a cookie/header).
            with urllib.request.urlopen(url + "/", timeout=0.5):
                return
        except Exception as e:  # noqa: BLE001 — readiness polling
            last_exc = e
            time.sleep(0.05)
    raise TimeoutError(f"Server did not start within {timeout} s: {url} (last error: {last_exc})")


def stop_server(server, timeout: float = 5.0) -> None:
    """Stop a server started by start_server/show and join its thread.

    Open SSE streams are closed first, so stopping works with open
    browser tabs (otherwise uvicorn's graceful shutdown would wait for
    the never-ending event streams).
    """
    app = getattr(getattr(server, "config", None), "app", None)
    hub = getattr(getattr(app, "state", None), "hub", None)
    if hub is not None:
        try:
            hub.shutdown()
        except Exception:  # noqa: BLE001 — shutdown must not break stopping
            pass
    server.should_exit = True
    thread = getattr(server, "_thread", None)
    if thread is not None:
        thread.join(timeout)


def _apply_layout(graph, app, layout: str | None, dim: int | None = None) -> None:
    if layout is None:
        return
    from .store import GraphStore

    if app is not None:
        store = getattr(app.state, "store", None)
        if store is None:
            raise ValueError("layout requires an app created via grapheye.create_app()")
    elif graph is not None:
        store = GraphStore(graph)
    else:
        raise ValueError("layout requires graph or app")
    store.apply_layout(layout, dim=dim)


def start_server(graph=None, app=None, port: int = 0, log_level: str = "warning"):
    """Start a GraphEye server in a background thread.

    Unlike uvicorn.run(), this works inside a notebook where asyncio.run()
    is unavailable because an event loop is already running (ipykernel >= 6).

    Returns (server, url). To stop: server.should_exit = True
    or grapheye.stop_server(server).
    port=0 picks a free port automatically.
    """
    app = app if app is not None else create_app(graph)
    if port:
        chosen = port
    else:
        chosen = _free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=chosen,
        log_level=log_level,
        access_log=False,
        # Backstop: stop() must not hang on lingering SSE connections.
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    exc_box: dict = {}

    def _run() -> None:
        try:
            server.run()
        except BaseException as e:  # noqa: BLE001 — передаём ошибку в _wait_ready
            exc_box["exc"] = e
            raise

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{chosen}"
    try:
        _wait_ready(url, thread)
    except Exception:
        server.should_exit = True
        thread.join(5)
        exc = exc_box.get("exc")
        if exc is not None:
            raise RuntimeError(f"Server failed to start at {url}: {exc!r}") from exc
        raise
    # Check for EADDRINUSE: uvicorn swallows the error into the log and the thread dies.
    if not thread.is_alive():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", chosen))
        except OSError as e:
            if e.errno in (errno.EADDRINUSE, 10048):
                raise RuntimeError(f"Port {chosen} is already in use") from e
        raise RuntimeError(f"Server failed to start at {url}")
    server._thread = thread  # type: ignore[attr-defined]
    return server, url


def show(
    graph=None,
    app=None,
    port: int = 0,
    width: str = "100%",
    height: int = 600,
    layout: str | None = None,
    instant_sync: bool = True,
):
    """Start GraphEye and open it right inside a notebook cell.

    show(G) — a networkx graph; show(app=my_fastapi_app) — a ready app.
    layout — networkx layout name (spring/circular/kamada_kawai/spectral/
    shell/spiral/random/planar): computed immediately and written to x/y/z.
    instant_sync — broadcast graph changes after each cell without waiting
    for the three-second comparison (can be disabled for very large graphs).
    Returns the uvicorn server: server.should_exit = True to stop it.
    """
    try:
        from IPython.display import IFrame, display
    except ImportError as e:
        raise RuntimeError("show() requires IPython: run it inside a Jupyter Notebook") from e

    _apply_layout(graph, app, layout)
    server, url = start_server(graph=graph, app=app, port=port)
    if instant_sync:
        _register_instant_sync(getattr(server.config, "app", app))
    iframe_url = url
    token = getattr(getattr(app, "state", None), "token", None) if app is not None else None
    if token:
        iframe_url += "/?token=" + quote(str(token))
    display(IFrame(iframe_url, width=width, height=height))
    return server


def _image_state(settings: Mapping[str, Any] | None) -> dict | None:
    """localStorage state for show_image: editor settings."""
    values = dict(settings or {})
    theme = values.get("theme")
    if theme is not None and theme not in ("dark", "light"):
        raise ValueError("settings['theme'] must be 'dark' or 'light'")
    preset = values.get("preset")
    if preset in ("simple", "beauty"):
        # As in the editor: the preset sets light and glow unless passed explicitly.
        values.setdefault("light", preset == "beauty")
        values.setdefault("bloom", preset == "beauty")
    if "curveLinks" in values and "curveLinksUserSet" not in values:
        # Otherwise loadState treats an explicit choice as an old setting and
        # overwrites it with the value for the graph type.
        values["curveLinksUserSet"] = True
    if not values:
        return None
    try:
        json.dumps(values, ensure_ascii=False)
    except (TypeError, ValueError) as e:
        raise ValueError("settings must be JSON-serializable") from e
    return {"settings": values}


def _capture_png(
    url: str,
    *,
    width: int,
    height: int,
    mode: str,
    init_script: str | None,
    wait: float,
    settle: float,
    scale: float,
    fit: bool,
    expected_nodes: int | None,
    timeout: float = 30.0,
) -> bytes:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError(
            'show_image() requires playwright: pip install "grapheye[image]" && python -m playwright install chromium'
        ) from e

    result: dict[str, Any] = {}

    def worker() -> None:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(
                        viewport={"width": width, "height": height},
                        device_scale_factor=scale,
                    )
                    if init_script:
                        context.add_init_script(init_script)
                    page = context.new_page()
                    page.goto(url, wait_until="load")
                    if expected_nodes is None:
                        page.wait_for_function("() => !!window.__graphEye", timeout=15000)
                    else:
                        page.wait_for_function(
                            "(n) => !!window.__graphEye && window.__graphEye.getData().nodes.length === n",
                            arg=expected_nodes,
                            timeout=15000,
                        )
                    if mode == "3d":
                        page.click("#btn-mode")
                        page.wait_for_function(
                            "() => document.querySelector('#btn-mode')?.textContent.trim() === '3D'",
                            timeout=5000,
                        )
                    page.wait_for_function(
                        "(mode) => {"
                        "  const g = window.__graphEye;"
                        "  const v = mode === '3d' ? g.getView3d() : g.getView2d();"
                        "  return v.nodes.length === 0 || v.nodes.every((n) => isFinite(n.x) && isFinite(n.y));"
                        "}",
                        arg=mode,
                        timeout=5000,
                    )
                    if settle > 0:
                        page.evaluate(_SETTLE_JS, {"mode": mode, "timeout": int(settle * 1000)})
                    if fit:
                        pad = max(20, min(48, round(min(width, height) * 0.04)))
                        page.evaluate(_FIT_JS, {"mode": mode, "pad": pad})
                    page.add_style_tag(content=_IMAGE_CSS)
                    page.evaluate("() => document.fonts && document.fonts.ready")
                    page.evaluate("() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                    page.wait_for_timeout(int(wait * 1000))
                    result["png"] = page.screenshot()
                finally:
                    browser.close()
        except Exception as e:  # noqa: BLE001 — the error is passed to the calling thread
            result["error"] = e

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError(f"Playwright did not finish the snapshot within {timeout:.0f} s")
    error = result.get("error")
    if error is not None:
        message = str(error)
        if "Executable doesn't exist" in message or "playwright install" in message:
            raise RuntimeError("Chromium for Playwright was not found. Install it: python -m playwright install chromium") from error
        raise RuntimeError(f"Failed to capture PNG: {message}") from error
    png = result.get("png")
    if not png:
        raise RuntimeError("Playwright returned no PNG")
    return png


def show_image(
    graph=None,
    app=None,
    port: int = 0,
    width: int = 1000,
    height: int = 700,
    mode: str = "2d",
    layout: str | None = None,
    settings: Mapping[str, Any] | None = None,
    wait: float = 0.15,
    settle: float = 1.0,
    scale: float = 1.0,
    fit: bool = True,
):
    """Show the graph as a static image in a notebook cell.

    Starts GraphEye in a background thread, captures a PNG via headless
    Chromium (Playwright) without the editor UI, and stops the server.

    mode — "2d" or "3d"; layout — a networkx layout, as in show().
    settings — editor settings dict from state.settings (theme, labels,
    weights, sizes, colors, background, physics, etc.). wait — pause before
    the snapshot, settle — maximum wait for physics to stop, scale — devicePixelRatio,
    fit — fit the graph into the frame before the snapshot.

    Returns an IPython.display.Image. In Jupyter it renders as the cell result;
    there is no need to call display() again.

    Requires playwright and Chromium:
        pip install "grapheye[image]"
        python -m playwright install chromium
    """
    mode = str(mode).lower()
    if mode not in ("2d", "3d"):
        raise ValueError("mode must be '2d' or '3d'")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width and height must be positive")
    if scale <= 0:
        raise ValueError("scale must be positive")

    try:
        from IPython.display import Image
    except ImportError as e:
        raise RuntimeError("show_image() requires IPython: run it inside a Jupyter Notebook") from e

    app = app if app is not None else create_app(graph)
    # For a static image the dimensionality is known: in 2D do not hide the
    # spring/kamada_kawai/spectral structure in Z. Other layouts are always 2D.
    layout_dim = (3 if mode == "3d" else 2) if layout in ("spring", "kamada_kawai", "spectral") else None
    _apply_layout(graph, app, layout, dim=layout_dim)
    server, url = start_server(app=app, port=port)
    try:
        page_url = url + "/"
        token = getattr(getattr(app, "state", None), "token", None)
        if token:
            page_url += "?token=" + quote(str(token))
        graph_obj = getattr(getattr(app, "state", None), "graph", None)
        expected_nodes = len(graph_obj.nodes) if graph_obj is not None else None
        state = _image_state(settings)
        init_script = None
        if state is not None:
            init_script = "localStorage.setItem('grapheye.state.v1', JSON.stringify(" + json.dumps(state, ensure_ascii=False) + "));"
        png = _capture_png(
            page_url,
            width=int(width),
            height=int(height),
            mode=mode,
            init_script=init_script,
            wait=wait,
            settle=settle,
            scale=scale,
            fit=bool(fit),
            expected_nodes=expected_nodes,
        )
    finally:
        stop_server(server)

    return Image(data=png, format="png", width=int(width), height=int(height))
