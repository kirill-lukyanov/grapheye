import json
import math
import time
import urllib.parse
import urllib.request

import networkx as nx
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.ui

BASE = "http://127.0.0.1:8123"


def _stats():
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        return tuple(json.loads(r.read())["stats"].values())


def _ensure_mode(page, label):
    """Переключить 2D/3D, если тест требует другого режима."""
    button = page.locator("#btn-mode")
    if button.text_content().strip() != label:
        page.click("#btn-mode")
        expect(button).to_have_text(label)


def _open(page, node_id="Obsidian"):
    page.goto(BASE, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    # Приложение теперь стартует в 2D; старые тесты писались под 3D.
    _ensure_mode(page, "3D")
    _settle(page, node_id)


def _settle(page, node_id="Obsidian", timeout=15.0):
    start = time.monotonic()
    prev = None
    while time.monotonic() - start < timeout:
        pos = page.evaluate(
            """(id) => {
                const n = window.__graphEye.getView3d().nodes.find(x => x.id === id);
                return n && n.x !== undefined ? [n.x, n.y, n.z || 0] : null;
            }""",
            node_id,
        )
        if pos is not None:
            if prev is not None and all(abs(a - b) < 0.005 for a, b in zip(pos, prev)):
                return
            prev = pos
        time.sleep(0.05)
    raise TimeoutError(f"физика не устоялась ({node_id})")


def _freeze_nodes(page, ids):
    """Закрепить целевые узлы в обоих видах перед кликом по координатам."""
    page.evaluate(
        """(ids) => {
            const g = window.__graphEye;
            for (const view of [g.getView3d(), g.getView2d()]) {
                for (const n of view.nodes) {
                    if (ids.includes(n.id) && isFinite(n.x) && isFinite(n.y)) {
                        n.fx = n.x;
                        n.fy = n.y;
                        n.fz = n.z || 0;
                    }
                }
            }
        }""",
        ids,
    )
    page.wait_for_timeout(120)


def _node_xy(page, node_id):
    return page.evaluate(
        """(id) => {
            const g = window.__graphEye;
            const n = g.getView3d().nodes.find(x => x.id === id);
            if (!n || n.x === undefined) return null;
            const p = g.Graph3.graph2ScreenCoords(n.x, n.y, n.z || 0);
            return { x: p.x, y: p.y };
        }""",
        node_id,
    )


def _hide_overlays(page):
    page.evaluate(
        """() => {
            for (const s of ['.toolbar', '#brand', '#status', '#toast', '#canvas-dock', '#empty-state']) {
                const el = document.querySelector(s);
                if (el) el.style.display = 'none';
            }
            document.querySelector('#sidebar').classList.add('hidden');
            document.querySelector('#context-menu').classList.add('hidden');
            document.body.classList.remove('sidebar-open');
        }"""
    )


def _show_toolbar(page):
    page.evaluate("() => { document.querySelector('.toolbar').style.display = 'flex'; }")


def _open_context(page, x=320, y=260):
    """Открыть контекстное меню по пустому месту графа (меню действий)."""
    page.evaluate(
        """(p) => {
            const target = document.querySelector('#graph3d canvas') || document.querySelector('#graph3d');
            target.dispatchEvent(new MouseEvent('contextmenu', {
                bubbles: true, cancelable: true, button: 2, clientX: p.x, clientY: p.y,
            }));
        }""",
        {"x": x, "y": y},
    )
    expect(page.locator("#context-menu")).to_be_visible()


def _context_action(page, selector):
    _open_context(page)
    page.click(selector)


def test_ui_loads(page, server):
    page.goto(BASE, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView2d().nodes.length > 0", timeout=15000)
    n, e = _stats()
    expect(page.locator("#graph2d")).to_be_visible()
    expect(page.locator("#btn-sidebar")).to_be_visible()
    expect(page.locator("#sidebar")).to_be_visible()
    # Сброс камеры — только в кластере зума; в верхней панели дубля нет.
    expect(page.locator("#btn-view")).to_have_count(0)
    expect(page.locator("#btn-shake")).to_have_attribute("title", "Shake")
    # Новый дефолт: 2D, подписи показывают текущий выбор.
    expect(page.locator("#btn-mode")).to_have_text("2D")
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n}")
    expect(page.locator("#status")).to_contain_text(f"Edges: {e}")
    expect(page.locator("#status")).not_to_contain_text("mode")
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("3D")
    expect(page.locator("#graph3d canvas")).to_be_visible()
    expect(page.locator("#btn-viewmode")).to_be_enabled()
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")


def test_ui_canvas_chrome_zoom_and_legend(page, server):
    _open(page)

    def camera():
        return page.evaluate(
            """() => {
                const p = window.__graphEye.Graph3.camera().position;
                return [p.x, p.y, p.z];
            }"""
        )

    cam0 = camera()
    page.click("#canvas-zoom-in")
    page.wait_for_function(
        """(prev) => {
            const p = window.__graphEye.Graph3.camera().position;
            return Math.hypot(p.x - prev[0], p.y - prev[1], p.z - prev[2]) > 1;
        }""",
        arg=cam0,
        timeout=3000,
    )

    expect(page.locator("#group-legend")).to_be_visible()
    expect(page.locator("#group-legend .legend-row")).to_have_count(3)
    cam1 = camera()
    page.locator("#group-legend .legend-row").first.click()
    page.wait_for_function(
        """(prev) => {
            const p = window.__graphEye.Graph3.camera().position;
            return Math.hypot(p.x - prev[0], p.y - prev[1], p.z - prev[2]) > 1;
        }""",
        arg=cam1,
        timeout=3000,
    )
    expect(page.locator("#empty-state")).to_be_hidden()


def test_ui_add_node(page, server):
    _open(page)
    n0, _ = _stats()
    _context_action(page, "#ctx-add")
    expect(page.locator("#modal")).to_be_visible()
    page.fill("#modal-input", "UI-node")
    page.press("#modal-input", "Enter")
    expect(page.locator("#modal")).to_be_hidden()
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data = json.loads(r.read())
    node = next(n for n in data["nodes"] if n["id"] == "UI-node")
    assert node["label"] == ""


def test_ui_add_node_at_pointer_2d(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    page.click("#btn-mode")
    page.wait_for_timeout(600)
    _hide_overlays(page)
    box = page.locator("#graph2d").bounding_box()
    assert box
    px = box["x"] + box["width"] * 0.72
    py = box["y"] + box["height"] * 0.38
    page.mouse.click(px, py, button="right")
    expect(page.locator("#context-menu")).to_be_visible()
    page.click("#ctx-add")
    expect(page.locator("#modal")).to_be_visible()
    page.fill("#modal-input", "at-pointer")
    page.press("#modal-input", "Enter")
    page.wait_for_function(
        "() => window.__graphEye.getView2d().nodes.some((n) => n.id === 'at-pointer' && n.x !== undefined)",
        timeout=5000,
    )
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find((x) => x.id === 'at-pointer');
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            return { x: p.x, y: p.y };
        }"""
    )
    assert abs(pos["x"] - px) < 2 and abs(pos["y"] - py) < 2, (pos, px, py)


def test_ui_add_node_keyboard_remembers_pointer(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    page.click("#btn-mode")
    page.wait_for_timeout(600)
    _hide_overlays(page)
    box = page.locator("#graph2d").bounding_box()
    assert box
    px = box["x"] + box["width"] * 0.28
    py = box["y"] + box["height"] * 0.32
    page.mouse.move(px, py)
    page.keyboard.press("a")
    expect(page.locator("#modal")).to_be_visible()
    # Пока диалог открыт, мышь уходит с исходной точки — позиция не должна потеряться.
    page.mouse.move(box["x"] + box["width"] * 0.8, box["y"] + box["height"] * 0.8)
    page.fill("#modal-input", "keyboard-pointer")
    page.press("#modal-input", "Enter")
    page.wait_for_function(
        "() => window.__graphEye.getView2d().nodes.some((n) => n.id === 'keyboard-pointer' && n.x !== undefined)",
        timeout=5000,
    )
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find((x) => x.id === 'keyboard-pointer');
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            return { x: p.x, y: p.y };
        }"""
    )
    assert abs(pos["x"] - px) < 2 and abs(pos["y"] - py) < 2, (pos, px, py)


def test_ui_add_node_at_pointer_3d(page, centered_server):
    page.goto(centered_server, wait_until="load")
    page.wait_for_function(
        "window.__graphEye && window.__graphEye.getView3d().nodes.length === 2",
        timeout=15000,
    )
    _ensure_mode(page, "3D")
    page.wait_for_timeout(700)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    box = page.locator("#graph3d").bounding_box()
    assert box
    px = box["x"] + box["width"] * 0.3
    py = box["y"] + box["height"] * 0.3
    page.mouse.click(px, py, button="right")
    expect(page.locator("#context-menu")).to_be_visible()
    page.click("#ctx-add")
    expect(page.locator("#modal")).to_be_visible()
    page.fill("#modal-input", "at-pointer-3d")
    page.press("#modal-input", "Enter")
    page.wait_for_function(
        "() => window.__graphEye.getView3d().nodes.some((n) => n.id === 'at-pointer-3d' && n.x !== undefined)",
        timeout=5000,
    )
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView3d().nodes.find((x) => x.id === 'at-pointer-3d');
            const p = g.Graph3.graph2ScreenCoords(n.x, n.y, n.z || 0);
            return { x: p.x, y: p.y };
        }"""
    )
    assert abs(pos["x"] - px) < 2 and abs(pos["y"] - py) < 2, (pos, px, py)


def test_ui_connect_nodes(page, server):
    _open(page)
    _, e0 = _stats()
    _hide_overlays(page)
    _freeze_nodes(page, ["Python", "Zettelkasten"])
    p1 = _node_xy(page, "Python")
    p2 = _node_xy(page, "Zettelkasten")
    assert p1 and p2, "узлы не имеют координат"
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text("2 nodes selected — RMB: actions, F: freeze")
    _open_context(page)
    expect(page.locator("#ctx-edge-undir")).to_be_enabled()
    page.click("#ctx-edge-undir")
    expect(page.locator("#status")).to_contain_text(f"Edges: {e0 + 1}")
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data = json.loads(r.read())
    assert any({l["source"], l["target"]} == {"Python", "Zettelkasten"} for l in data["links"])


def test_ui_edge_dialog_validation(page, server):
    _open(page)
    _open_context(page)
    expect(page.locator("#ctx-edge")).to_be_visible()
    page.click("#ctx-edge")
    expect(page.locator("#edge-modal")).to_be_visible()
    expect(page.locator("#edge-ok")).to_be_disabled()
    page.click("#edge-cancel")
    _hide_overlays(page)
    _settle(page, "Python")
    p1 = _node_xy(page, "Python")
    assert p1
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.press("e")
    expect(page.locator("#edge-modal")).to_be_visible()
    expect(page.locator("#edge-type")).to_have_value("loop")
    expect(page.locator("#edge-ok")).to_be_enabled()
    page.click("#edge-cancel")
    p2 = _node_xy(page, "Zettelkasten")
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    page.keyboard.press("e")
    expect(page.locator("#edge-node-list .edge-item")).to_have_count(2)
    expect(page.locator("#edge-ok")).to_be_enabled()


def test_ui_loop_fan_geometry(page, server):
    _open(page)
    data = page.evaluate(
        """async () => {
            const m = await import('/static/viewcommon.js');
            const node = { id: 'loop-node', x: 100, y: 50, __r: 6 };
            const links = ['a', 'b', 'c'].map((label) => ({
                source: 'loop-node', target: 'loop-node', attrs: { label },
            }));
            m.assignLoopFan({ nodes: [node], links });
            return links.map((l) => ({
                angle: l.__loopAngle,
                count: l.__loopCount,
                g: m.loopGeometry(l, node),
            }));
        }"""
    )
    assert [x["count"] for x in data] == [3, 3, 3]
    angles = [x["angle"] for x in data]
    assert len({round(a, 6) for a in angles}) == 3
    # Веер симметричен относительно верхнего направления, все лепестки над узлом.
    assert abs(angles[0] + angles[2] - 2 * angles[1]) < 1e-9
    assert all(x["g"]["dy"] < 0 for x in data)
    centers = {(round(x["g"]["dx"], 6), round(x["g"]["dy"], 6)) for x in data}
    assert len(centers) == 3
    single = page.evaluate(
        """async () => {
            const m = await import('/static/viewcommon.js');
            const node = { id: 'loop-node', x: 0, y: 0, __r: 6 };
            const l = { source: 'loop-node', target: 'loop-node' };
            m.assignLoopFan({ nodes: [node], links: [l] });
            return m.loopGeometry(l, node);
        }"""
    )
    assert abs(single["dx"]) < 1e-9 and single["dy"] < 0


def test_ui_edge_label_from_dialog_and_inspector(page, server):
    _open(page)
    _hide_overlays(page)
    _freeze_nodes(page, ["Python", "Editing"])
    p1 = _node_xy(page, "Python")
    p2 = _node_xy(page, "Editing")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    page.keyboard.press("e")
    expect(page.locator("#edge-modal")).to_be_visible()
    expect(page.locator("#edge-type")).to_have_value("undirected")
    types = page.evaluate("() => [...document.querySelectorAll('#edge-type option')].filter(o => !o.hidden).map(o => o.value)")
    assert types == ["undirected", "hyper"], types
    page.fill("#edge-label", "uses")
    page.fill("#edge-weight", "3")
    page.click("#edge-ok")
    expect(page.locator("#edge-modal")).to_be_hidden()
    page.wait_for_function(
        """() => window.__graphEye.getData().links.some((l) =>
            { const s = String(l.source), t = String(l.target);
              return ((s === 'Python' && t === 'Editing') || (s === 'Editing' && t === 'Python'))
                && l.attrs && l.attrs.label === 'uses'; })""",
        timeout=5000,
    )
    _show_toolbar(page)
    page.evaluate("() => document.querySelector('#sidebar').classList.remove('hidden')")
    _select_link_3d(page, "Python", "Editing")
    expect(page.locator("#insp-edge-label")).to_have_value("uses")
    page.fill("#insp-edge-label", "connects")
    page.locator("#insp-edge-label").press("Tab")
    page.wait_for_function(
        """() => window.__graphEye.getData().links.some((l) =>
            { const s = String(l.source), t = String(l.target);
              return ((s === 'Python' && t === 'Editing') || (s === 'Editing' && t === 'Python'))
                && l.attrs && l.attrs.label === 'connects'; })""",
        timeout=5000,
    )


def test_ui_single_node_hyperedge_from_context(page, server):
    _open(page)
    _hide_overlays(page)
    _freeze_nodes(page, ["Python"])
    pt = _node_xy(page, "Python")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    _open_context(page)
    expect(page.locator("#ctx-hyper")).to_be_enabled()
    page.click("#ctx-hyper")
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            const hubs = g.getData().nodes.filter((n) => n.hyper);
            return hubs.length === 1 && g.getData().links.some((l) => {
                const s = String(l.source), t = String(l.target);
                return (s === 'Python' && t === hubs[0].id) || (t === 'Python' && s === hubs[0].id);
            });
        }""",
        timeout=5000,
    )


def test_ui_single_node_hyperedge_via_dialog(page, server):
    _open(page)
    _hide_overlays(page)
    _freeze_nodes(page, ["Python"])
    pt = _node_xy(page, "Python")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    page.keyboard.press("e")
    expect(page.locator("#edge-modal")).to_be_visible()
    types = page.evaluate("() => [...document.querySelectorAll('#edge-type option')].filter(o => !o.hidden).map(o => o.value)")
    assert types == ["loop", "hyper"], types
    page.select_option("#edge-type", "hyper")
    expect(page.locator("#edge-ok")).to_be_enabled()
    page.click("#edge-ok")
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            const links = g.getData().links.filter((l) => {
                const s = String(l.source), t = String(l.target);
                return s === 'Python' || t === 'Python';
            });
            const hubs = g.getData().nodes.filter((n) => n.hyper);
            return hubs.length === 1 && links.some((l) => {
                const s = String(l.source), t = String(l.target);
                return (s === 'Python' && t === hubs[0].id) || (t === 'Python' && s === hubs[0].id);
            });
        }""",
        timeout=5000,
    )


def test_ui_directed_graph_has_only_directed_edge_types(page, directed_server):
    page.goto(directed_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _ensure_mode(page, "3D")
    _settle(page, "a")
    _hide_overlays(page)
    _freeze_nodes(page, ["a", "b"])
    p1 = _node_xy(page, "a")
    p2 = _node_xy(page, "b")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    _open_context(page)
    expect(page.locator("#ctx-edge-dir")).to_be_visible()
    expect(page.locator("#ctx-edge-bi")).to_be_visible()
    expect(page.locator("#ctx-edge-undir")).to_be_hidden()
    page.keyboard.press("Escape")
    page.keyboard.press("e")
    expect(page.locator("#edge-type")).to_have_value("directed")
    types = page.evaluate("() => [...document.querySelectorAll('#edge-type option')].filter(o => !o.hidden).map(o => o.value)")
    assert types == ["directed", "bidirected", "hyper"], types


def test_ui_edge_dialog_edit_node_id(page, server):
    _open(page)
    _hide_overlays(page)
    p1 = _node_xy(page, "Python")
    p2 = _node_xy(page, "Zettelkasten")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    page.keyboard.press("e")
    expect(page.locator("#edge-node-list .edge-item")).to_have_count(2)

    # Дубликат внутри списка блокируется.
    page.click("[data-edge-edit='0']")
    expect(page.locator("[data-edge-edit-input]")).to_be_visible()
    page.fill("[data-edge-edit-input]", "Zettelkasten")
    page.click("[data-edge-edit-ok='0']")
    expect(page.locator("#toast")).to_contain_text("is already in the list")

    # Нормальное переименование элемента списка.
    page.fill("[data-edge-edit-input]", "Py-New")
    page.locator("[data-edge-edit-input]").press("Enter")
    expect(page.locator("#edge-node-list .edge-item").first).to_contain_text("Py-New")
    expect(page.locator("#edge-modal")).to_be_visible()


def test_ui_delete_selected_node(page, server):
    _open(page)
    n0, _ = _stats()
    _hide_overlays(page)
    p = _node_xy(page, "Markdown")
    assert p, "узел не имеет координат"
    page.mouse.click(p["x"], p["y"])
    _context_action(page, "#ctx-del")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 - 1}")
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data = json.loads(r.read())
    assert all(n["id"] != "Markdown" for n in data["nodes"])
    assert all("Markdown" not in (l["source"], l["target"]) for l in data["links"])


def test_ui_rename_node_in_inspector(page, server):
    _open(page)
    _hide_overlays(page)
    p = _node_xy(page, "Python")
    assert p, "узел не имеет координат"
    page.mouse.click(p["x"], p["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    expect(page.locator("#panel-inspector")).to_contain_text("Node")
    page.fill("#insp-label", "Py3")
    page.locator("#insp-label").press("Tab")
    page.wait_for_function(
        "() => window.__graphEye.getData().nodes.some(n => n.id === 'Python' && n.label === 'Py3')",
        timeout=5000,
    )
    page.click("[data-insp-label-reset]")
    page.wait_for_function(
        "() => window.__graphEye.getData().nodes.some(n => n.id === 'Python' && n.label === '')",
        timeout=5000,
    )


def test_ui_attribute_editor_add_edit_rename(page, server):
    """Дополнительные атрибуты: добавление, inline-правка, переименование."""
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Python")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    expect(page.locator("#panel-inspector")).to_contain_text("Additional attributes")

    page.fill(".attr-add [data-attr-key]", "score")
    page.select_option(".attr-add [data-attr-type]", "number")
    page.fill(".attr-add [data-attr-value]", "42")
    page.click(".attr-add [data-attr-add]")
    page.wait_for_function(
        "() => { const n = window.__graphEye.getData().nodes.find(x => x.id === 'Python'); return !!(n && n.attrs.score === 42); }",
        timeout=5000,
    )

    page.click("[data-attr-edit-value='score']")
    page.fill(".attrs-table .attr-inline-input", "7")
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => { const n = window.__graphEye.getData().nodes.find(x => x.id === 'Python'); return !!(n && n.attrs.score === 7); }",
        timeout=5000,
    )

    page.click("[data-attr-edit-key='score']")
    page.fill(".attrs-table .attr-inline-input", "rank")
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getData().nodes.find(x => x.id === 'Python');
            return !!(n && n.attrs.rank === 7 && !('score' in n.attrs));
        }""",
        timeout=5000,
    )

    # Служебный ключ не уходит в attrs: подсказка вместо «Не удалось сохранить».
    page.fill(".attr-add [data-attr-key]", "color")
    page.fill(".attr-add [data-attr-value]", "#ff0000")
    page.click(".attr-add [data-attr-add]")
    expect(page.locator("#toast")).to_contain_text('Color is set via the "Color" field')

    # JSON-тип сохраняет структуру, а не превращает значение в строку.
    page.fill(".attr-add [data-attr-key]", "meta")
    page.select_option(".attr-add [data-attr-type]", "json")
    page.fill(".attr-add [data-attr-value]", '{"ok": true}')
    page.click(".attr-add [data-attr-add]")
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getData().nodes.find(x => x.id === 'Python');
            return !!(n && n.attrs.meta && n.attrs.meta.ok === true);
        }""",
        timeout=5000,
    )


def test_ui_edge_attribute_editor(page, server):
    """Атрибуты ребра добавляются и удаляются из инспектора."""
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _select_link_3d(page, "Obsidian", "Vault")
    _show_toolbar(page)
    page.click("#btn-sidebar")
    page.click("#tab-inspector")
    expect(page.locator("#panel-inspector")).to_contain_text("Link")

    page.fill(".attr-add [data-attr-key]", "note")
    page.fill(".attr-add [data-attr-value]", "hello")
    page.click(".attr-add [data-attr-add]")
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            const s = g.getSelection().link;
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const l = g.getData().links.find(l =>
                (id(l.source) === s.source && id(l.target) === s.target) ||
                (id(l.source) === s.target && id(l.target) === s.source));
            return !!(l && l.attrs.note === 'hello');
        }""",
        timeout=5000,
    )

    page.click("[data-attr-del='note']")
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            const s = g.getSelection().link;
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const l = g.getData().links.find(l =>
                (id(l.source) === s.source && id(l.target) === s.target) ||
                (id(l.source) === s.target && id(l.target) === s.source));
            return !!(l && !('note' in l.attrs));
        }""",
        timeout=5000,
    )


def test_ui_rename_node_id(page, server):
    """ID узла меняется из инспектора; рёбра и выделение сохраняются."""
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Python")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    expect(page.locator("#panel-inspector")).to_contain_text("ID")

    page.fill("#insp-id", "py-renamed")
    page.click("[data-insp-id-save]")
    page.wait_for_function(
        "() => window.__graphEye.getData().nodes.some(n => n.id === 'py-renamed')",
        timeout=5000,
    )
    page.wait_for_function(
        "() => { const el = document.querySelector('#insp-id'); return !!(el && el.value === 'py-renamed'); }",
        timeout=5000,
    )
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const data = g.getData();
            const n = data.nodes.find(x => x.id === 'py-renamed');
            return {
                oldGone: !data.nodes.some(x => x.id === 'Python'),
                degree: n ? n.degree : 0,
                links: data.links.filter(l => l.source === 'py-renamed' || l.target === 'py-renamed').length,
                selected: [...g.getSelection().nodes],
            };
        }"""
    )
    assert state["oldGone"] is True, state
    assert state["degree"] > 0 and state["links"] > 0, state
    assert state["selected"] == ["py-renamed"], state

    # Занятый ID блокируется ещё на клиенте.
    page.fill("#insp-id", "Obsidian")
    page.click("[data-insp-id-save]")
    expect(page.locator("#toast")).to_contain_text('Node "Obsidian" already exists')


def test_ui_toggle_2d_3d(page, server):
    _open(page)
    expect(page.locator("#btn-mode")).to_have_text("3D")
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    expect(page.locator("#graph2d")).to_be_visible()
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("3D")
    expect(page.locator("#graph3d canvas")).to_be_visible()


def test_ui_canvas_follows_window_resize(page, server):
    """Canvas и аспект камеры обновляются при ресайзе окна, а не остаются
    в размере окна на момент загрузки."""
    _open(page)
    page.set_viewport_size({"width": 1100, "height": 650})
    page.wait_for_function(
        """() => {
            const canvas = document.querySelector('#graph3d canvas');
            const cam = window.__graphEye.Graph3.camera();
            return !!canvas
                && Math.abs(canvas.clientWidth - 1100) <= 1
                && Math.abs(canvas.clientHeight - 650) <= 1
                && Math.abs(cam.aspect - 1100 / 650) < 0.01;
        }""",
        timeout=5000,
    )
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.set_viewport_size({"width": 900, "height": 600})
    page.wait_for_function(
        """() => {
            const canvas = document.querySelector('#graph2d canvas:not(.hyper-overlay)');
            return !!canvas
                && Math.abs(canvas.clientWidth - 900) <= 1
                && Math.abs(canvas.clientHeight - 600) <= 1;
        }""",
        timeout=5000,
    )


def test_ui_drag_node_3d_freeze_rightclick(page, server):
    _open(page)
    _hide_overlays(page)
    pos0 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    pt = _node_xy(page, "Obsidian")
    assert pt and pos0
    page.mouse.move(pt["x"], pt["y"])
    page.mouse.down()
    page.mouse.move(pt["x"] + 80, pt["y"] + 50, steps=12)
    page.mouse.down(button="right")
    pos_pin = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y] : null;
        }"""
    )
    page.mouse.move(pt["x"] + 140, pt["y"] + 90, steps=6)
    page.wait_for_timeout(250)
    pos_after = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y] : null;
        }"""
    )
    page.mouse.up(button="right")
    page.mouse.up()
    page.wait_for_timeout(500)
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0, n.fx, n.fy, n.fz, !!n.__frozenRing] : null;
        }"""
    )
    assert state, "узел не найден"
    x, y, z, fx, fy, fz, ring = state
    assert pos_pin and pos_after
    assert all(abs(a - b) < 1 for a, b in zip(pos_pin, pos_after)), "узел должен отцепиться от мыши сразу после ПКМ"
    assert fx is not None and fy is not None and fz is not None, "узел не закреплён после ПКМ при перетаскивании"
    assert abs(fx - x) < 0.001 and abs(fy - y) < 0.001 and abs(fz - z) < 0.001, state
    assert ring, "нет индикатора заморозки в 3D"
    assert any(abs(a - b) > 5 for a, b in zip((x, y), pos0[:2])), "позиция узла не изменилась"


def test_ui_drag_node_2d_freeze_rightclick(page, server):
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    # 2D-вид стартует после паузы: даём симуляции/первому рендеру прогреться.
    page.wait_for_timeout(1500)
    _hide_overlays(page)
    pos0 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y] : null;
        }"""
    )
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find(x => x.id === 'Obsidian');
            if (!n || n.x === undefined) return null;
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            return { x: p.x, y: p.y };
        }"""
    )
    assert pos and pos0
    page.mouse.move(pos["x"], pos["y"])
    page.wait_for_timeout(120)
    page.mouse.down()
    page.mouse.move(pos["x"] + 70, pos["y"] + 45, steps=10)
    page.wait_for_function("() => window.__graphEye.getDrag() === 'Obsidian'", timeout=3000)
    page.wait_for_timeout(150)
    page.mouse.down(button="right")
    page.wait_for_timeout(100)
    pos_pin = page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y] : null;
        }"""
    )
    page.mouse.move(pos["x"] + 130, pos["y"] + 80, steps=6)
    page.wait_for_timeout(250)
    pos_after = page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y] : null;
        }"""
    )
    page.mouse.up(button="right")
    page.mouse.up()
    page.wait_for_timeout(400)
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.fx, n.fy] : null;
        }"""
    )
    assert state, "узел не найден"
    x, y, fx, fy = state
    assert pos_pin and pos_after
    assert all(abs(a - b) < 1 for a, b in zip(pos_pin, pos_after)), "узел 2D должен отцепиться от мыши сразу после ПКМ"
    assert fx is not None and fy is not None, "узел 2D не закреплён после ПКМ при перетаскивании"
    assert abs(fx - x) < 0.001 and abs(fy - y) < 0.001, state
    assert any(abs(a - b) > 5 for a, b in zip((x, y), pos0)), "позиция узла 2D не изменилась"


def test_ui_drag_node_3d_no_freeze(page, server):
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.move(pt["x"], pt["y"])
    page.mouse.down()
    page.mouse.move(pt["x"] + 60, pt["y"] + 40, steps=10)
    page.mouse.up()
    page.wait_for_timeout(400)
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.fx, n.fy, n.fz] : null;
        }"""
    )
    assert state is not None, "узел не найден"
    assert state[0] is None and state[1] is None and state[2] is None, "узел не должен закрепляться без ПКМ"


def test_ui_rightclick_unfreeze_node(page, server):
    _open(page)
    _hide_overlays(page)
    page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            n.fx = n.x; n.fy = n.y; n.fz = n.z || 0;
        }"""
    )
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"], button="right")
    page.wait_for_timeout(300)
    expect(page.locator("#ctx-freeze")).to_contain_text("Unfreeze")
    page.click("#ctx-freeze")
    page.wait_for_timeout(300)
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n3 = g.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n3 ? [n3.fx, n3.fy, n3.fz] : null;
        }"""
    )
    assert state is not None, "узел не найден"
    assert all(v is None for v in state), "узел 3D должен размораживаться по ПКМ"


def test_ui_rightclick_unfreeze_node_2d(page, server):
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.wait_for_timeout(1500)
    _hide_overlays(page)
    page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            n.fx = n.x; n.fy = n.y; n.fz = n.z || 0;
        }"""
    )
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find(x => x.id === 'Obsidian');
            if (!n || n.x === undefined) return null;
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            return { x: p.x, y: p.y };
        }"""
    )
    assert pos, "узел не имеет координат в 2D"
    page.mouse.click(pos["x"], pos["y"], button="right")
    page.wait_for_timeout(300)
    expect(page.locator("#ctx-freeze")).to_contain_text("Unfreeze")
    page.click("#ctx-freeze")
    page.wait_for_timeout(300)
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView2d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.fx, n.fy, n.fz] : null;
        }"""
    )
    assert state is not None, "узел не найден"
    assert all(v is None for v in state), "узел 2D должен размораживаться по ПКМ"


def test_ui_rightclick_does_not_delete_node(page, server):
    _open(page)
    _hide_overlays(page)
    n0, _ = _stats()
    pt = _node_xy(page, "Editing")
    assert pt
    page.mouse.click(pt["x"], pt["y"], button="right")
    page.wait_for_timeout(400)
    n1, _ = _stats()
    assert n1 == n0, "ПКМ не должен удалять узел"


def test_ui_rightdrag_pan_does_not_open_context_menu(page, server):
    """ПКМ-панорама камеры не должна открывать меню; короткий клик — должен."""
    _open(page)
    _hide_overlays(page)
    pt = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const screen = g.getView3d().nodes
                .filter(n => n.x !== undefined)
                .map(n => g.Graph3.graph2ScreenCoords(n.x, n.y, n.z || 0));
            let best = null;
            for (const [x, y] of [[120, 620], [120, 180], [900, 620], [900, 180], [640, 700]]) {
                const clear = Math.min(...screen.map(p => Math.hypot(p.x - x, p.y - y)));
                if (!best || clear > best.clear) best = { x, y, clear };
            }
            return best;
        }"""
    )
    assert pt and pt["clear"] > 40, pt

    page.mouse.move(pt["x"], pt["y"])
    page.mouse.down(button="right")
    page.mouse.move(pt["x"] + 90, pt["y"] + 35, steps=12)
    page.mouse.up(button="right")
    page.wait_for_timeout(250)
    expect(page.locator("#context-menu")).to_be_hidden()

    # Короткий ПКМ-клик по пустому месту по-прежнему открывает меню.
    page.mouse.click(pt["x"], pt["y"], button="right")
    page.wait_for_timeout(250)
    expect(page.locator("#context-menu")).to_be_visible()


def test_ui_2d_mode_selection(page, server):
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    expect(page.locator("#graph2d canvas:not(.hyper-overlay)")).to_be_visible()
    page.wait_for_timeout(800)
    _hide_overlays(page)
    _freeze_nodes(page, ["Obsidian"])
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find(x => x.id === 'Obsidian');
            if (!n || n.x === undefined) return null;
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            return { x: p.x, y: p.y };
        }"""
    )
    assert pos, "узел не имеет координат в 2D"
    page.mouse.click(pos["x"], pos["y"])
    expect(page.locator("#status")).to_contain_text('selected "Obsidian" — parameters in the Inspector')


def _expand_settings(page):
    """Секции настроек по умолчанию свёрнуты — раскрываем их для прямого доступа к контролам."""
    page.evaluate("() => document.querySelectorAll('#panel-settings .settings-group').forEach((g) => { g.open = true; })")


def _open_settings(page):
    if not page.locator("#sidebar").is_visible():
        _show_toolbar(page)
        page.click("#btn-sidebar")
    page.click("#tab-settings")
    expect(page.locator("#panel-settings")).to_be_visible()
    _expand_settings(page)


def _set_slider(page, sel, value):
    page.evaluate(
        """(args) => {
            const el = document.getElementById(args.sel);
            el.value = args.value;
            el.dispatchEvent(new Event('input'));
        }""",
        {"sel": sel, "value": value},
    )


def test_ui_external_update_sync(page, server):
    _open(page)
    n0, _ = _stats()
    req = urllib.request.Request(
        BASE + "/api/graph/nodes",
        data=json.dumps({"id": "external", "label": "Внешний"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5):
        pass
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")
    page.wait_for_function("() => !!window.__graphEye.getView3d().nodes.find(n => n.id === 'external')", timeout=5000)
    data = json.loads(urllib.request.urlopen(BASE + "/api/graph", timeout=5).read())
    assert any(n["id"] == "external" and n["label"] == "Внешний" for n in data["nodes"])


def test_ui_selection_does_not_move_graph(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    pos0 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    expect(page.locator("#status")).to_contain_text('selected "Obsidian" — parameters in the Inspector')
    _settle(page)
    pos1 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    assert pos0 and pos1
    assert all(abs(a - b) < 0.5 for a, b in zip(pos0, pos1))


def _all_pos_3d(page):
    return page.evaluate(
        """() => Object.fromEntries(
            window.__graphEye.getView3d().nodes.map((n) => [n.id, [n.x, n.y, n.z || 0]])
        )"""
    )


def _max_move(a, b):
    common = [k for k in a if k in b]
    assert common
    return max(max(abs(x - y) for x, y in zip(a[k], b[k])) for k in common)


def test_ui_structure_change_keeps_positions(page, server):
    """Структурное изменение при включённой физике не телепортирует узлы:
    warmup (60 синхронных тиков) работает только на первой отрисовке,
    дальше layout плавно доводится симуляцией."""
    _open(page)
    pos0 = _all_pos_3d(page)
    req = urllib.request.Request(
        BASE + "/api/graph/nodes",
        data=json.dumps({"id": "anchor", "label": "Anchor"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5):
        pass
    # wait_for_function опрашивается по RAF — срабатывает через ~кадр после refresh:
    # телепорт (если он есть) уже применён синхронно внутри graphData,
    # а честное физическое движение за пару кадров — единицы.
    page.wait_for_function("() => window.__graphEye.getView3d().nodes.some(n => n.id === 'anchor')", timeout=8000)
    assert _max_move(pos0, _all_pos_3d(page)) < 10, "узлы телепортировало при добавлении узла"
    pos1 = _all_pos_3d(page)
    req = urllib.request.Request(
        BASE + "/api/graph/nodes/anchor",
        method="DELETE",
    )
    with urllib.request.urlopen(req, timeout=5):
        pass
    page.wait_for_function("() => !window.__graphEye.getView3d().nodes.some(n => n.id === 'anchor')", timeout=8000)
    assert _max_move(pos1, _all_pos_3d(page)) < 10, "узлы телепортировало при удалении узла"


def test_ui_visual_settings_do_not_move_graph(page, server):
    """Визуальные настройки (тема/подписи/размер/свечение) не должны
    перезапускать симуляцию: узлы стоят как вкопанные."""
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    page.wait_for_timeout(600)
    pos0 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    assert pos0
    _open_settings(page)
    page.select_option("#set-theme", "light")
    page.uncheck("#set-labels")
    _set_slider(page, "set-node-size", 2.5)
    page.uncheck("#set-bloom")
    page.select_option("#set-theme", "dark")
    page.check("#set-labels")
    page.check("#set-bloom")
    page.click("#sidebar-close")
    page.wait_for_timeout(1200)
    pos1 = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    assert pos1
    assert all(abs(a - b) < 0.01 for a, b in zip(pos0, pos1)), (pos0, pos1)


def test_ui_physics_slider_does_not_reheat_on_input(page, server):
    """Драг слайдера физики не дёргает симуляцию на каждый тик input:
    силы применяются живьём, а reheat — один раз после отпускания (change)."""
    _open(page)
    _open_settings(page)
    page.evaluate(
        """() => {
            const g = window.__graphEye;
            window.__reheatCount = 0;
            for (const inst of [g.Graph3, g.Graph2]) {
              const orig = inst.d3ReheatSimulation.bind(inst);
              inst.d3ReheatSimulation = () => { window.__reheatCount++; return orig(); };
            }
        }"""
    )
    for v in (40, 55, 70):
        _set_slider(page, "set-charge", v)
        page.wait_for_timeout(60)
    page.wait_for_timeout(150)
    assert page.evaluate("() => window.__reheatCount") == 0
    assert page.evaluate("() => window.__graphEye.getSettings().charge") == 70


def _link_point(page, source, target, t=0.5):
    return page.evaluate(
        """(args) => {
            const g = window.__graphEye;
            const find = (id) => {
                const n = g.getView3d().nodes.find(x => x.id === id);
                return n && n.x !== undefined ? n : null;
            };
            const a = find(args.source);
            const b = find(args.target);
            if (!a || !b) return null;
            const sx = a.x, sy = a.y, sz = a.z || 0;
            const ex = b.x, ey = b.y, ez = b.z || 0;
            const dx = ex - sx, dy = ey - sy;
            const len = Math.hypot(dx, dy) || 1;
            // control point = mid + cross(vLine * curvature, Z)
            const nx = dy / len, ny = -dx / len;
            const idv = (v) => (v && typeof v === 'object' ? v.id : v);
            const link = g.getView3d().links.find((l) =>
                (idv(l.source) === args.source && idv(l.target) === args.target) ||
                (idv(l.source) === args.target && idv(l.target) === args.source)
            );
            const curveFn = g.Graph3.linkCurvature();
            const curve = typeof curveFn === 'function' ? curveFn(link) : curveFn;
            // Контрольная точка кубической/квадратичной кривой 3d-force-graph
            // смещена от середины на len * curvature; точка на t считается ниже.
            const off = len * curve;
            const cx = (sx + ex) / 2 + nx * off;
            const cy = (sy + ey) / 2 + ny * off;
            const cz = (sz + ez) / 2;
            const t = args.t;
            const px = (1 - t) * (1 - t) * sx + 2 * t * (1 - t) * cx + t * t * ex;
            const py = (1 - t) * (1 - t) * sy + 2 * t * (1 - t) * cy + t * t * ey;
            const pz = (1 - t) * (1 - t) * sz + 2 * t * (1 - t) * cz + t * t * ez;
            const p = g.Graph3.graph2ScreenCoords(px, py, pz);
            return { x: p.x, y: p.y };
        }""",
        {"source": source, "target": target, "t": t},
    )


def _clear_link_point_3d(page, exclude=()):
    """Середина ребра в 3D, максимально удалённая от узлов (для Ctrl+клика)."""
    return page.evaluate(
        """(exclude) => {
            const g = window.__graphEye;
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const nodes = g.getView3d().nodes.filter(n => n.x !== undefined);
            const screen = (n) => g.Graph3.graph2ScreenCoords(n.x, n.y, n.z || 0);
            const excluded = new Set(exclude.map(([a, b]) => [a, b].sort().join('|')));
            let best = null;
            for (const l of g.getView3d().links) {
                const s = id(l.source), t = id(l.target);
                if (excluded.has([s, t].sort().join('|'))) continue;
                const a = nodes.find(n => n.id === s);
                const b = nodes.find(n => n.id === t);
                if (!a || !b) continue;
                const pa = screen(a), pb = screen(b);
                if (Math.hypot(pb.x - pa.x, pb.y - pa.y) < 40) continue;
                const curveFn = g.Graph3.linkCurvature();
                const curve = typeof curveFn === 'function' ? curveFn(l) : curveFn;
                const dx = b.x - a.x, dy = b.y - a.y;
                const len = Math.hypot(dx, dy) || 1;
                const off = len * curve;
                const cx = (a.x + b.x) / 2 + (dy / len) * off;
                const cy = (a.y + b.y) / 2 + (-dx / len) * off;
                const p = g.Graph3.graph2ScreenCoords(
                    (a.x + 2 * cx + b.x) / 4,
                    (a.y + 2 * cy + b.y) / 4,
                    ((a.z || 0) + (b.z || 0)) / 2
                );
                let clear = Infinity;
                for (const n of nodes) {
                    const pn = screen(n);
                    clear = Math.min(clear, Math.hypot(p.x - pn.x, p.y - pn.y));
                }
                if (!best || clear > best.clear) best = { source: s, target: t, x: p.x, y: p.y, clear };
            }
            return best;
        }""",
        list(exclude),
    )


def _select_link_3d(page, source, target):
    for t in (0.5, 0.3, 0.7, 0.45, 0.55, 0.35, 0.65):
        pt = _link_point(page, source, target, t)
        if not pt:
            continue
        page.mouse.click(pt["x"], pt["y"])
        ok = page.evaluate(
            """(ids) => {
                const g = window.__graphEye;
                const l = g.getView3d().links.find(l => {
                    const s = typeof l.source === 'object' ? l.source.id : l.source;
                    const t = typeof l.target === 'object' ? l.target.id : l.target;
                    return (s === ids.s && t === ids.t) || (s === ids.t && t === ids.s);
                });
                return !!(l && l.__selected);
            }""",
            {"s": source, "t": target},
        )
        if ok:
            return
    raise AssertionError(f"не удалось выбрать связь {source}–{target}")


def test_ui_select_node_3d(page, server):
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    expect(page.locator("#status")).to_contain_text('selected "Obsidian" — parameters in the Inspector')
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView3d().nodes.find(x => x.id === 'Obsidian');
            const n2 = g.getView2d().nodes.find(x => x.id === 'Obsidian');
            return { ring: !!n.__ring, sel3d: n.__selected, sel2d: !!n2 && n2.__selected };
        }"""
    )
    assert state["ring"] and state["sel3d"] and state["sel2d"], state


def test_ui_select_isolated_node_3d_highlight(page, server):
    """Изолированный узел при выделении в 3D получает яркое кольцо-подсветку."""
    _open(page)
    req = urllib.request.Request(
        BASE + "/api/graph/nodes",
        data=json.dumps({"id": "isohl", "label": "IsoHl"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5):
        pass
    page.wait_for_function("() => window.__graphEye.getView3d().nodes.some(n => n.id === 'isohl')", timeout=8000)
    page.wait_for_timeout(800)
    _hide_overlays(page)
    pt = _node_xy(page, "isohl")
    assert pt, "изолированный узел не имеет координат"
    page.mouse.click(pt["x"], pt["y"])
    expect(page.locator("#status")).to_contain_text('selected "IsoHl" — parameters in the Inspector')
    # Пользовательский цвет не задан — узел красится дефолтом тёмной темы.
    assert page.evaluate("() => window.__graphEye.getSettings().nodeColor") == ""
    default_color = "43f240"
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'isohl');
            return n && n.__ring
              ? { ring: true, op: n.__ring.material.opacity, sel: !!n.__selected,
                  // BackSide = 1: кольцо не перекрывает сам узел (иначе выбеливает его)
                  side: n.__ring.material.side,
                  ucolor: n.__sphereMat.uniforms.uColor.value.getHexString() }
              : { ring: false, op: 0, sel: !!n.__selected, side: null, ucolor: null };
        }"""
    )
    assert state["ring"] and state["sel"], state
    assert state["op"] >= 0.4, state
    assert state["side"] == 1, state
    assert state["ucolor"] == default_color, state
    # Обод одинаковой толщины независимо от степени узла
    # (кольцо одно на выделение — замеряем по очереди)
    rims = {}
    rims["iso"] = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'isohl');
            return n && n.__ring ? n.__ring.geometry.parameters.radius - n.__r : null;
        }"""
    )
    pt = _node_xy(page, "Obsidian")
    page.mouse.click(pt["x"], pt["y"])
    expect(page.locator("#status")).to_contain_text('selected "Obsidian" — parameters in the Inspector')
    rims["conn"] = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n && n.__ring ? n.__ring.geometry.parameters.radius - n.__r : null;
        }"""
    )
    assert rims["iso"] is not None and rims["conn"] is not None, rims
    assert abs(rims["iso"] - 2.5) < 1e-6 and abs(rims["conn"] - 2.5) < 1e-6, rims


def test_ui_select_link_3d(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _select_link_3d(page, "Obsidian", "Vault")
    expect(page.locator("#status")).to_contain_text("edge selected — RMB: actions, Delete: delete")
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const l = g.getView3d().links.find(l => {
                const s = typeof l.source === 'object' ? l.source.id : l.source;
                const t = typeof l.target === 'object' ? l.target.id : l.target;
                return (s === 'Obsidian' && t === 'Vault') || (s === 'Vault' && t === 'Obsidian');
            });
            const vc = l && l.__colors ? [l.__colors[0], l.__colors[1], l.__colors[2]] : null;
            return { sel: !!l && l.__selected, vc };
        }"""
    )
    assert state["sel"], state
    assert state["vc"], state
    assert all(abs(c - e) < 0.01 for c, e in zip(state["vc"], (247 / 255, 118 / 255, 142 / 255))), state


def test_ui_deselect_with_escape(page, server):
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    expect(page.locator("#status")).to_contain_text('selected "Obsidian" — parameters in the Inspector')
    page.keyboard.press("Escape")
    expect(page.locator("#status")).not_to_contain_text("selected")
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return { ring: !!n.__ring, sel: n.__selected };
        }"""
    )
    assert not state["ring"] and not state["sel"], state


def test_ui_delete_selected_edge(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _select_link_3d(page, "Obsidian", "Vault")
    expect(page.locator("#status")).to_contain_text("edge selected — RMB: actions, Delete: delete")
    _context_action(page, "#ctx-del")
    expect(page.locator("#status")).not_to_contain_text("edge selected — RMB: actions, Delete: delete")
    data = json.loads(urllib.request.urlopen(BASE + "/api/graph", timeout=5).read())
    assert all({l["source"], l["target"]} != {"Obsidian", "Vault"} for l in data["links"])


def test_ui_multiselect_edges_and_bulk_delete(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _select_link_3d(page, "Obsidian", "Vault")
    second = _clear_link_point_3d(page, exclude=(("Obsidian", "Vault"),))
    assert second and second["clear"] > 30, second
    page.keyboard.down("Control")
    page.mouse.click(second["x"], second["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text("2 edges selected — Delete: delete")
    sel = page.evaluate("() => window.__graphEye.getSelection()")
    assert len(sel["links"]) == 2, sel
    pairs = ({"s": "Obsidian", "t": "Vault"}, {"s": second["source"], "t": second["target"]})
    for ids in pairs:
        assert page.evaluate(
            """(ids) => {
                const g = window.__graphEye;
                const l = g.getView3d().links.find(l => {
                    const s = typeof l.source === 'object' ? l.source.id : l.source;
                    const t = typeof l.target === 'object' ? l.target.id : l.target;
                    return (s === ids.s && t === ids.t) || (s === ids.t && t === ids.s);
                });
                return !!(l && l.__selected);
            }""",
            ids,
        )
    e0 = _stats()[1]
    page.keyboard.press("Delete")
    expect(page.locator("#status")).to_contain_text(f"Edges: {e0 - 2}")
    data = json.loads(urllib.request.urlopen(BASE + "/api/graph", timeout=5).read())
    for pair in ({"Obsidian", "Vault"}, {second["source"], second["target"]}):
        assert all({l["source"], l["target"]} != pair for l in data["links"])


def test_ui_edge_width_applies_in_2d(page, server):
    """Ширина ребра из инспектора сразу меняет linkWidth в 2D."""
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _select_link_3d(page, "Obsidian", "Vault")
    _show_toolbar(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.wait_for_timeout(600)
    page.click("#btn-sidebar")
    page.click("#tab-inspector")
    expect(page.locator("#panel-inspector")).to_contain_text("Link")

    def accessor():
        return page.evaluate(
            """() => {
                const g = window.__graphEye;
                const s = g.getSelection().link;
                const id = (x) => (x && typeof x === 'object' ? x.id : x);
                const l = g.getView2d().links.find(l =>
                    (id(l.source) === s.source && id(l.target) === s.target) ||
                    (id(l.source) === s.target && id(l.target) === s.source));
                return l ? g.Graph2.linkWidth()(l) : null;
            }"""
        )

    before = accessor()
    assert before is not None
    page.fill("#insp-width", "3")
    page.locator("#insp-width").press("Tab")
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            const s = g.getSelection().link;
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const l = g.getData().links.find(l =>
                (id(l.source) === s.source && id(l.target) === s.target) ||
                (id(l.source) === s.target && id(l.target) === s.source));
            return !!(l && l.attrs.width === 3);
        }""",
        timeout=5000,
    )
    after = accessor()
    assert after > before, (before, after)


def test_ui_undo_redo(page, server):
    _open(page)
    n0, _ = _stats()
    _context_action(page, "#ctx-add")
    page.fill("#modal-input", "Undo-узел")
    page.press("#modal-input", "Enter")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")
    page.keyboard.press("Control+z")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0}")
    page.keyboard.press("Control+y")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")
    page.keyboard.press("Control+z")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0}")
    page.keyboard.press("Control+Shift+z")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")


def test_ui_undo_redo_buttons(page, server):
    _open(page)
    n0, _ = _stats()
    _context_action(page, "#ctx-add")
    page.fill("#modal-input", "Btn-узел")
    page.press("#modal-input", "Enter")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")
    page.click("#btn-undo")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0}")
    page.click("#btn-redo")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")


def test_ui_directed_arrows(page, directed_server):
    page.goto(directed_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _ensure_mode(page, "3D")
    _settle(page, "a")
    assert page.evaluate("() => window.__graphEye.getData().directed") is True
    assert (
        page.evaluate(
            "() => { const l = window.__graphEye.getView3d().links[0]; return window.__graphEye.Graph3.linkDirectionalArrowLength()(l); }"
        )
        == 5
    )
    has_arrows = page.evaluate("() => window.__graphEye.getView3d().links.every(l => !!l.__arrowObj)")
    assert has_arrows, "нет объектов стрелок в 3D"
    page.click("#btn-mode")
    page.wait_for_function("() => window.__graphEye.getView2d().links.length > 0", timeout=5000)
    assert (
        page.evaluate(
            "() => { const l = window.__graphEye.getView2d().links[0]; return window.__graphEye.Graph2.linkDirectionalArrowLength()(l); }"
        )
        == 5
    )


def test_ui_directed_reverse_links_are_distinct(page, directed_server):
    """u→v и v→u в ориентированном графе — разные объекты, а не один общий.

    Иначе после удаления одной стрелки вторая удаляется «не тем» концом
    и сервер отвечает «ребро не найдено».
    """
    page.goto(directed_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _ensure_mode(page, "3D")
    req = urllib.request.Request(
        directed_server + "/api/graph/edges",
        data=json.dumps({"source": "b", "target": "a"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()
    page.wait_for_function("() => window.__graphEye.getView3d().links.length === 4", timeout=10000)
    res = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const id = (v) => (v && typeof v === 'object' ? v.id : v);
            const links = g.getView3d().links;
            const ab = links.find(l => id(l.source) === 'a' && id(l.target) === 'b');
            const ba = links.find(l => id(l.source) === 'b' && id(l.target) === 'a');
            return {
                same: ab === ba,
                ab: ab ? [id(ab.source), id(ab.target)] : null,
                ba: ba ? [id(ba.source), id(ba.target)] : null,
            };
        }"""
    )
    assert res["ab"] == ["a", "b"] and res["ba"] == ["b", "a"], res
    assert res["same"] is False, "u→v и v→u не должны быть одним объектом"


def test_ui_bidirected_delete_each_arrow(page, directed_server):
    """Обе стрелки двунаправленного ребра удаляются по очереди."""
    page.goto(directed_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _ensure_mode(page, "3D")
    req = urllib.request.Request(
        directed_server + "/api/graph/edges",
        data=json.dumps({"source": "b", "target": "a"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()
    page.wait_for_function("() => window.__graphEye.getView3d().links.length === 4", timeout=10000)
    _open_settings(page)
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _settle(page, "a")

    _select_link_3d(page, "a", "b")
    _context_action(page, "#ctx-del")
    page.wait_for_function("() => window.__graphEye.getView3d().links.length === 3", timeout=5000)

    _select_link_3d(page, "a", "b")
    _context_action(page, "#ctx-del")
    page.wait_for_function("() => window.__graphEye.getView3d().links.length === 2", timeout=5000)
    data = json.loads(urllib.request.urlopen(directed_server + "/api/graph", timeout=5).read())
    assert all({l["source"], l["target"]} != {"a", "b"} for l in data["links"])


def test_ui_code_positions(page, positions_server):
    page.goto(positions_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _ensure_mode(page, "3D")
    _settle(page, "pinned")
    st = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const p3 = g.getView3d().nodes.find(x => x.id === 'pinned');
            const p2 = g.getView2d().nodes.find(x => x.id === 'pinned');
            const l3 = g.getView3d().nodes.find(x => x.id === 'loose');
            return {
                settings: g.getSettings().physics,
                p3: p3 ? [p3.x, p3.y, p3.z || 0, p3.fx, p3.fy, p3.fz] : null,
                p2: p2 ? [p2.x, p2.y, p2.fx, p2.fy] : null,
                loose: l3 && l3.x !== undefined ? [l3.x, l3.y, l3.z || 0] : null,
            };
        }"""
    )
    assert st["settings"] is True, "физика должна быть включена по умолчанию"
    assert st["p3"] and st["p3"][0:3] == [100, -50, 25], st
    assert st["p3"][3:6] == [100, -50, 25], "узел должен быть закреплён (fx/fy/fz)"
    assert st["p2"] and st["p2"][0:2] == [100, -50] and st["p2"][2:4] == [100, -50], st
    assert st["loose"], "узел без позиции должен получить раскладку"


def test_ui_settings_theme(page, server):
    _open(page)
    _open_settings(page)
    page.select_option("#set-theme", "light")
    bg = page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()")
    assert bg == "#f5f7fa"
    assert page.evaluate("() => window.__graphEye.getSettings().theme") == "light"
    page.click("#sidebar-close")
    expect(page.locator("#sidebar")).to_be_hidden()


def test_ui_settings_search_and_accordion(page, server):
    _open(page)
    _open_settings(page)
    page.evaluate("() => document.querySelectorAll('#panel-settings .settings-group').forEach((g) => { g.open = false; })")
    expect(page.locator("#set-labels")).to_be_hidden()

    page.fill("#settings-search", "label")
    expect(page.locator("#set-labels")).to_be_visible()
    expect(page.locator("#set-charge")).to_be_hidden()
    expect(page.locator("#settings-empty")).to_be_hidden()

    page.fill("#settings-search", "no-such-setting")
    expect(page.locator("#settings-empty")).to_be_visible()

    page.click("#settings-search-clear")
    expect(page.locator("#settings-empty")).to_be_hidden()
    expect(page.locator("#set-labels")).to_be_hidden()


def test_ui_settings_physics(page, server):
    _open(page)
    _open_settings(page)
    _set_slider(page, "set-charge", 75)
    _set_slider(page, "set-link-dist", 120)
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["charge"] == 75 and st["linkDistance"] == 120
    assert st["gravity"] == 1 and st["nodeSize"] == 1
    assert st["physics"] is True, "физика должна быть включена по умолчанию"
    page.check("#set-physics")
    assert page.evaluate("() => window.__graphEye.getSettings().physics") is True
    page.uncheck("#set-physics")
    assert page.evaluate("() => window.__graphEye.getSettings().physics") is False


def test_ui_shake_enables_physics(page, server):
    """«Встряхнуть» включает физику в настройках, а не только разово греет."""
    _open(page)
    _open_settings(page)
    page.uncheck("#set-physics")
    assert page.evaluate("() => window.__graphEye.getSettings().physics") is False
    page.click("#btn-shake")
    expect(page.locator("#set-physics")).to_be_checked()
    assert page.evaluate("() => window.__graphEye.getSettings().physics") is True


def test_ui_charge_distance_is_limited(page, server):
    """Отталкивание действует только в радиусе 2 длин рёбер: у изолированных
    узлов нет forceLink, и без distanceMax они улетали бы от графа."""
    _open(page)
    _open_settings(page)

    def charge_distance_max():
        return page.evaluate(
            """() => {
                const g = window.__graphEye;
                return [g.Graph3, g.Graph2].map((inst) => inst.d3Force('charge').distanceMax());
            }"""
        )

    base = page.evaluate("() => window.__graphEye.getSettings().linkDistance")
    dist = charge_distance_max()
    assert all(abs(d - base * 2) < 1e-6 for d in dist), dist

    _set_slider(page, "set-link-dist", 120)
    dist = charge_distance_max()
    assert all(abs(d - 240) < 1e-6 for d in dist), dist


def test_ui_settings_continuous_physics(page, server):
    _open(page)
    _open_settings(page)
    assert page.evaluate("() => window.__graphEye.getSettings().continuousPhysics") is True
    page.uncheck("#set-continuous")
    assert page.evaluate("() => window.__graphEye.getSettings().continuousPhysics") is False
    assert page.evaluate("() => window.__graphEye.Graph3.d3AlphaDecay()") == 0.0228
    assert page.evaluate("() => window.__graphEye.Graph2.d3AlphaDecay()") == 0.0228
    assert page.evaluate("() => window.__graphEye.Graph3.cooldownTime()") == 1200
    assert page.evaluate("() => window.__graphEye.Graph2.cooldownTime()") == 1200
    page.check("#set-continuous")
    assert page.evaluate("() => window.__graphEye.getSettings().continuousPhysics") is True
    # Постоянная физика: движок не останавливается по таймауту, alpha затухает
    # как обычно, а после порога alphaMin тики прекращаются — иначе collide
    # бесконечно микродвигал бы устоявшийся граф.
    assert page.evaluate("() => Number.isFinite(window.__graphEye.Graph3.cooldownTime())") is False
    assert page.evaluate("() => Number.isFinite(window.__graphEye.Graph2.cooldownTime())") is False
    assert page.evaluate("() => window.__graphEye.Graph3.d3AlphaMin()") > 0
    assert page.evaluate("() => window.__graphEye.Graph2.d3AlphaMin()") > 0


def test_ui_settings_curve(page, server):
    _open(page)
    _open_settings(page)
    # Демо-граф неориентированный: по SPEC рёбра прямые по умолчанию.
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is False
    curve = """() => {
        const g = window.__graphEye;
        const l = g.getView3d().links[0];
        const v3 = g.Graph3.linkCurvature();
        const v2 = g.Graph2.linkCurvature();
        return [typeof v3 === 'function' ? v3(l) : v3, typeof v2 === 'function' ? v2(l) : v2];
    }"""
    assert page.evaluate(curve) == [0, 0]
    page.check("#set-curve")
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is True
    # «Только двунаправленные» включено по умолчанию и для неориентированного
    # графа гасит изгиб: выключаем, чтобы гнулись все рёбра.
    page.evaluate("() => { document.getElementById('set-curve-bi').disabled = false; }")
    page.uncheck("#set-curve-bi")
    assert page.evaluate(curve) == [0.18, 0.2]
    page.uncheck("#set-curve")
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is False
    assert page.evaluate(curve) == [0, 0]


def test_ui_curve_choice_persists_and_resets(page, server):
    """Ручной выбор кривизны сохраняется, а сброс возвращает значение по типу графа."""
    _open(page)
    _open_settings(page)
    page.check("#set-curve")
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is True
    page.wait_for_timeout(900)
    page.reload(wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is True
    _open_settings(page)
    page.click("#settings-reset")
    # Демо-граф неориентированный: после сброса рёбра прямые.
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is False


def test_ui_bidirectional_curve_option_directed(page, directed_server):
    page.goto(directed_server, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getData().nodes.length > 0")
    page.wait_for_timeout(400)
    _ensure_mode(page, "3D")
    page.click("#btn-mode")
    page.click("#tab-settings")
    _expand_settings(page)
    # В ориентированном графе изогнутые рёбра включены по умолчанию.
    assert page.evaluate("() => window.__graphEye.getSettings().curveLinks") is True
    page.check("#set-curve")
    assert not page.locator("#set-curve-bi").is_disabled()
    page.check("#set-curve-bi")

    curve = """() => {
        const g = window.__graphEye;
        const f = g.Graph2.linkCurvature();
        const l = g.getView2d().links.find(x => {
            const id = (v) => (v && typeof v === 'object' ? v.id : v);
            return id(x.source) !== id(x.target);
        });
        return typeof f === 'function' ? f(l) : f;
    }"""
    # В цикле a→b→c→a нет пар u→v и v→u: все рёбра остаются прямыми.
    assert page.evaluate(curve) == 0
    page.uncheck("#set-curve-bi")
    assert page.evaluate(curve) == 0.2


def test_ui_collide_force_matches_node_size(page, server):
    """Сила коллизий есть в обоих режимах, радиус = визуальный __r + зазор."""
    _open(page)
    st = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const out = {};
            for (const [name, inst, view] of [["3d", g.Graph3, g.getView3d()], ["2d", g.Graph2, g.getView2d()]]) {
              const c = inst.d3Force('collide');
              if (!c) { out[name] = null; continue; }
              out[name] = view.nodes.slice(0, 4).map((n) => [n.__r, c.radius()(n)]);
            }
            return out;
        }"""
    )
    for mode in ("3d", "2d"):
        assert st[mode], f"нет collide-силы в режиме {mode}"
        for node_r, coll_r in st[mode]:
            assert abs(coll_r - (node_r + 3)) < 1e-9, (mode, node_r, coll_r)


def _link_mid_deviation_3d(page):
    return page.evaluate(
        """() => {
            const g = window.__graphEye;
            let best = 0;
            for (const l of g.getView3d().links) {
              if (!l.__positions || l.__positions.length <= 6) continue;
              const p = l.__positions, n = p.length / 3, mid = n >> 1;
              const sx = p[0], sy = p[1], ex = p[(n - 1) * 3], ey = p[(n - 1) * 3 + 1];
              const dx = ex - sx, dy = ey - sy, len = Math.hypot(dx, dy);
              if (len < 20) continue;
              const dev = Math.abs((p[mid * 3] - sx) * dy - (p[mid * 3 + 1] - sy) * dx) / len;
              if (dev > best) best = dev;
            }
            return best;
        }"""
    )


def test_ui_curve_3d_applies_without_nudge(page, server):
    """Тоггл «Изогнутые рёбра» в 3D применяется сразу, без подталкивания графа."""
    _open(page)
    _open_settings(page)
    page.uncheck("#set-continuous")
    page.click("#sidebar-close")
    _settle(page)
    # В неориентированном графе по умолчанию рёбра прямые.
    assert _link_mid_deviation_3d(page) < 0.01
    _open_settings(page)
    page.check("#set-curve")
    # «Только двунаправленные» включено по умолчанию и для неориентированного
    # графа гасит изгиб: выключаем, чтобы гнулись все рёбра.
    page.evaluate("() => { document.getElementById('set-curve-bi').disabled = false; }")
    page.uncheck("#set-curve-bi")
    page.click("#sidebar-close")
    page.wait_for_timeout(400)
    assert _link_mid_deviation_3d(page) > 0.5
    _open_settings(page)
    page.uncheck("#set-curve")
    page.click("#sidebar-close")
    page.wait_for_timeout(400)
    assert _link_mid_deviation_3d(page) < 0.01


def test_ui_settings_labels(page, server):
    _open(page)
    _open_settings(page)
    page.uncheck("#set-labels")
    assert page.evaluate("() => window.__graphEye.getSettings().showLabels") is False


def test_ui_edge_labels_enabled_by_default(page, server):
    """SPEC: подписи рёбер включены по умолчанию."""
    _open(page)
    _open_settings(page)
    assert page.evaluate("() => window.__graphEye.getSettings().showEdgeLabels") is True
    expect(page.locator("#set-edge-labels")).to_be_checked()
    page.uncheck("#set-edge-labels")
    assert page.evaluate("() => window.__graphEye.getSettings().showEdgeLabels") is False
    page.check("#set-edge-labels")
    assert page.evaluate("() => window.__graphEye.getSettings().showEdgeLabels") is True


def test_ui_settings_label_color_and_outline(page, server):
    _post_json("/api/graph/edges", {"source": "Vault", "target": "Physics", "weight": 2, "attrs": {"label": "L"}})
    _open(page)
    _open_settings(page)
    page.check("#set-weights")
    page.evaluate(
        """() => {
            const set = (id, value) => {
                const el = document.getElementById(id);
                el.value = value;
                el.dispatchEvent(new Event('input', { bubbles: true }));
            };
            set('set-node-label-color', '#ff0000');
            set('set-node-label-outline-size', '5');
            set('set-node-label-outline-color', '#00ff00');
            set('set-edge-label-color', '#112233');
            set('set-edge-label-outline-size', '2');
            set('set-edge-label-outline-color', '#445566');
            set('set-weight-color', '#778899');
            set('set-weight-outline-size', '1.5');
            set('set-weight-outline-color', '#aabbcc');
        }"""
    )
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["nodeLabelColor"] == "#ff0000"
    assert st["nodeLabelOutlineSize"] == 5
    assert st["nodeLabelOutlineColor"] == "#00ff00"
    assert st["edgeLabelColor"] == "#112233"
    assert st["edgeLabelOutlineSize"] == 2
    assert st["edgeLabelOutlineColor"] == "#445566"
    assert st["weightLabelColor"] == "#778899"
    assert st["weightLabelOutlineSize"] == 1.5
    assert st["weightLabelOutlineColor"] == "#aabbcc"
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n && n.__labelColor === '#ff0000' && n.__labelOutlineColor === '#00ff00' && n.__labelOutlineSize === 5;
        }""",
        timeout=5000,
    )
    page.wait_for_function(
        """() => {
            const l = window.__graphEye.getView3d().links.find(x => x.attrs && x.attrs.label === 'L');
            return l && l.__weightSig && l.__weightSig.includes('#112233') && l.__weightSig.includes('#778899');
        }""",
        timeout=5000,
    )


def test_ui_settings_color_reset(page, server):
    _open(page)
    _open_settings(page)
    page.evaluate(
        """() => {
            const set = (id, value) => {
                const el = document.getElementById(id);
                el.value = value;
                el.dispatchEvent(new Event('input', { bubbles: true }));
            };
            set('set-node-label-color', '#ff0000');
            set('set-bg-color1', '#123456');
        }"""
    )
    assert page.evaluate("() => window.__graphEye.getSettings().nodeLabelColor") == "#ff0000"
    assert page.evaluate("() => window.__graphEye.getSettings().bgColor1") == "#123456"
    page.click('[data-color-reset="nodeLabelColor"]')
    page.click('[data-color-reset="bgColor1"]')
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["nodeLabelColor"] == ""
    assert st["bgColor1"] == ""
    assert page.evaluate("() => document.getElementById('set-node-label-color').value") == "#ffffff"
    assert page.evaluate("() => document.getElementById('set-bg-color1').value") == "#1b2133"


def test_ui_settings_persistence(page, server):
    _open(page)
    _open_settings(page)
    _set_slider(page, "set-charge", 60)
    page.select_option("#set-theme", "light")
    # scheduleSave после смены темы пишет localStorage через ~700 мс.
    page.wait_for_timeout(1000)
    node_pos = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    page.reload(wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView3d().nodes.length > 0", timeout=15000)
    _settle(page)
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["charge"] == 60 and st["theme"] == "light"
    new_pos = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n ? [n.x, n.y, n.z || 0] : null;
        }"""
    )
    assert node_pos and new_pos
    assert all(abs(a - b) < 80 for a, b in zip(node_pos, new_pos))


def test_ui_node_color(page, server):
    _open(page)
    _hide_overlays(page)
    p = _node_xy(page, "Obsidian")
    assert p, "узел не имеет координат"
    page.mouse.click(p["x"], p["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    page.evaluate(
        """() => {
            const el = document.querySelector('[data-insp-color]');
            el.value = '#ff0000';
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }"""
    )
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Obsidian');
            return n && n.__color === '#ff0000' && n.__sphereMat && n.__sphereMat.uniforms.uColor.value.getHexString() === 'ff0000';
        }""",
        timeout=5000,
    )
    page.click("[data-insp-color-reset]")
    page.wait_for_function(
        "() => !('color' in window.__graphEye.getData().nodes.find(n => n.id === 'Obsidian').attrs)",
        timeout=5000,
    )


def test_ui_hover_highlight(page, server):
    _open(page)
    _hide_overlays(page)
    p = _node_xy(page, "Obsidian")
    assert p
    page.mouse.move(p["x"], p["y"])
    page.wait_for_timeout(400)
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const ob = g.getView3d().nodes.find(x => x.id === 'Obsidian');
            const zn = g.getView3d().nodes.find(x => x.id === 'Zettelkasten');
            const far = g.getView3d().nodes.find(x => x.id === 'Physics');
            return {
                obDim: !!(ob && ob.__dim),
                neighborDim: !!(zn && zn.__dim),
                farDim: !!(far && far.__dim),
                obOpacity: ob ? ob.__sphereMat.opacity : null,
                farOpacity: far ? far.__sphereMat.opacity : null,
                obAlpha: ob ? ob.__sphereMat.uniforms.uOpacity.value : null,
                farAlpha: far ? far.__sphereMat.uniforms.uOpacity.value : null,
                farDepthWrite: far ? far.__sphereMat.depthWrite : null,
            };
        }"""
    )
    assert not state["obDim"] and not state["neighborDim"], state
    assert state["farDim"], state
    assert state["obOpacity"] == 1, state
    assert state["farOpacity"] == 0.15, state
    # Шейдер использует uOpacity, а не material.opacity.
    assert state["obAlpha"] == 1, state
    assert state["farAlpha"] == 0.15, state
    assert state["farDepthWrite"] is False, state
    page.mouse.move(5, 5)
    page.wait_for_timeout(300)
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const far = g.getView3d().nodes.find(x => x.id === 'Physics');
            return {
                dim: !!(far && far.__dim),
                opacity: far ? far.__sphereMat.opacity : null,
                alpha: far ? far.__sphereMat.uniforms.uOpacity.value : null,
                depthWrite: far ? far.__sphereMat.depthWrite : null,
            };
        }"""
    )
    assert not state["dim"] and state["opacity"] == 1, state
    assert state["alpha"] == 1 and state["depthWrite"] is True, state


def test_ui_node_labels_do_not_fade_with_distance(page, server):
    """В 3D подписи не затухают при удалении камеры."""
    _open(page)
    page.mouse.move(5, 5)
    page.evaluate("() => window.__graphEye.Graph3.cameraPosition({ x: 3000, y: 3000, z: 3000 })")
    page.wait_for_timeout(500)
    opacities = page.evaluate(
        """() => window.__graphEye.getView3d().nodes
            .filter((n) => n.__label)
            .map((n) => n.__label.material.opacity)"""
    )
    assert opacities, "нет подписей узлов"
    assert all(value == 1 for value in opacities), opacities


def test_ui_hover_node_edge_2d(page, server):
    """В 2D ховер срабатывает у края большого узла, а не только в центре."""
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.wait_for_timeout(800)
    _hide_overlays(page)
    _freeze_nodes(page, ["Obsidian", "Physics"])
    pt = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const n = g.getView2d().nodes.find(x => x.id === 'Obsidian');
            if (!n || n.x === undefined) return null;
            const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
            const zoom = g.Graph2.zoom();
            // точка в (__r - 1) от центра: вне старой зоны (радиус 4),
            // внутри новой (__r + 2); для Obsidian __r ~ 5.5
            return { x: p.x + (n.__r - 1) * zoom, y: p.y, r: n.__r, zoom };
        }"""
    )
    assert pt and pt["r"] > 5, pt
    page.mouse.move(pt["x"], pt["y"])
    page.wait_for_timeout(400)
    state = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const far = g.getView2d().nodes.find(x => x.id === 'Physics');
            return { farDim: !!(far && far.__dim) };
        }"""
    )
    assert state["farDim"], state
    page.mouse.move(5, 5)
    page.wait_for_timeout(300)
    assert page.evaluate(
        """() => {
            const g = window.__graphEye;
            const far = g.getView2d().nodes.find(x => x.id === 'Physics');
            return !(far && far.__dim);
        }"""
    )


def test_ui_settings_light(page, server):
    _open(page)
    _open_settings(page)
    # Пресет Simple по умолчанию: свет и свечение выключены.
    assert page.evaluate("() => window.__graphEye.getSettings().light") is False
    assert page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes[0];
            return !!(n && n.__sphereMat && n.__sphereMat.uniforms.uLight.value === 0 && !n.__shadow.visible);
        }"""
    )
    page.check("#set-light")
    assert page.evaluate("() => window.__graphEye.getSettings().light") is True
    assert page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes[0];
            return !!(n && n.__sphereMat && n.__sphereMat.uniforms.uLight.value === 1 && n.__shadow.visible);
        }"""
    )
    page.uncheck("#set-light")
    assert page.evaluate("() => window.__graphEye.getSettings().light") is False
    page.click("#settings-reset")
    assert page.evaluate("() => window.__graphEye.getSettings().light") is False


def test_ui_settings_bloom(page, server):
    _open(page)
    _open_settings(page)
    assert page.evaluate("() => window.__graphEye.getSettings().bloom") is False
    page.check("#set-bloom")
    assert page.evaluate("() => window.__graphEye.getSettings().bloom") is True
    page.uncheck("#set-bloom")
    assert page.evaluate("() => window.__graphEye.getSettings().bloom") is False
    page.click("#sidebar-close")


def test_ui_settings_preset(page, server):
    _open(page)
    _open_settings(page)
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["preset"] == "simple"
    assert st["light"] is False and st["bloom"] is False
    page.select_option("#set-preset", "beauty")
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["preset"] == "beauty"
    assert st["light"] is True and st["bloom"] is True
    page.select_option("#set-preset", "simple")
    st = page.evaluate("() => window.__graphEye.getSettings()")
    assert st["preset"] == "simple"
    assert st["light"] is False and st["bloom"] is False


def test_ui_graph_tab_summary_and_selection(page, server):
    _open(page)
    _show_toolbar(page)
    page.click("#tab-graph")
    expect(page.locator("#panel-graph")).to_be_visible()
    expect(page.locator("#panel-graph")).to_contain_text("Summary")
    expect(page.locator("#panel-graph")).to_contain_text("Components")
    expect(page.locator("#panel-graph")).not_to_contain_text("computing…", timeout=5000)
    page.locator("#panel-graph [data-graph-node]").first.click()
    assert page.evaluate("window.__graphEye.getSelection().nodes.length") == 1


def test_ui_graph_tab_weight_histogram(page, server):
    _open(page)
    _post_json("/api/graph/edges", {"source": "Python", "target": "Editing", "weight": 2})
    _post_json("/api/graph/edges", {"source": "Python", "target": "Graph Theory", "weight": 5})
    _post_json("/api/graph/edges", {"source": "Editing", "target": "NetworkX", "weight": 9})
    page.wait_for_function(
        "() => window.__graphEye.getData().links.filter((l) => l.attrs && l.attrs.weight !== undefined).length >= 3",
        timeout=5000,
    )
    _show_toolbar(page)
    page.click("#tab-graph")
    hist = page.locator("#panel-graph .graph-hist[aria-label='Weight histogram']")
    expect(hist).to_be_visible()
    assert (
        page.evaluate("() => document.querySelectorAll(\"#panel-graph .graph-hist[aria-label='Weight histogram'] .graph-bar\").length") > 0
    )
    first_title = hist.locator(".graph-bar").first.get_attribute("title")
    assert first_title and first_title.startswith("weight "), first_title


def test_ui_export_png_and_json(page, server, tmp_path):
    _open(page)
    _show_toolbar(page)
    with page.expect_download() as dl:
        page.click("#btn-export")
        page.click("[data-export='json']")
    assert dl.value.suggested_filename == "graph.json"

    with page.expect_download() as dl2:
        page.click("#btn-export")
        page.click("[data-export='png']")
    assert dl2.value.suggested_filename == "graph-3d.png"
    target = tmp_path / "graph.png"
    dl2.value.save_as(str(target))
    assert target.stat().st_size > 1000


def test_ui_import_replaces_graph(page, server, tmp_path):
    _open(page)
    _show_toolbar(page)
    g = nx.Graph()
    g.add_nodes_from([("imp-a", {"label": "ImpA"}), ("imp-b", {"label": "ImpB"})])
    g.add_edge("imp-a", "imp-b")
    path = tmp_path / "import.graphml"
    nx.write_graphml(g, str(path))
    page.locator("#import-file").set_input_files(str(path))
    page.wait_for_function("() => window.__graphEye.getData().nodes.some(n => n.id === 'imp-a')", timeout=10000)
    assert page.evaluate("() => window.__graphEye.getData().nodes.length") == 2
    expect(page.locator("#toast")).to_contain_text("Import: 2 nodes, 1 edges")


def test_ui_show_nodes_and_bidirectional_curve_option(page, server):
    _open(page)
    _open_settings(page)
    # В неориентированном графе изогнутые рёбра выключены по умолчанию.
    expect(page.locator("#set-curve-bi-row")).to_be_hidden()
    page.check("#set-curve")
    expect(page.locator("#set-curve-bi-row")).to_be_visible()
    assert page.locator("#set-curve-bi").is_disabled()  # демо-граф неориентированный
    page.uncheck("#set-curve")
    expect(page.locator("#set-curve-bi-row")).to_be_hidden()

    assert page.evaluate("window.__graphEye.getSettings().showNodes") is True
    page.uncheck("#set-show-nodes")
    assert page.evaluate("window.__graphEye.getSettings().showNodes") is False
    page.check("#set-show-nodes")
    page.uncheck("#set-curve")


def test_ui_sidebar_tabs_and_inspector(page, server):
    _open(page)
    expect(page.locator("#sidebar")).to_be_visible()
    expect(page.locator("#panel-inspector")).to_be_visible()
    _hide_overlays(page)
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    expect(page.locator("#panel-inspector")).to_contain_text("Node")
    page.fill("#insp-label", "Obsidian-inspector")
    page.locator("#insp-label").press("Tab")
    page.wait_for_function(
        "() => window.__graphEye.getData().nodes.some(n => n.label === 'Obsidian-inspector')",
        timeout=5000,
    )
    page.click("#tab-settings")
    expect(page.locator("#panel-settings")).to_be_visible()
    page.click("#tab-help")
    expect(page.locator("#panel-help")).to_contain_text("Keyboard shortcuts")


def test_ui_context_menu_on_node(page, server):
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Obsidian")
    assert pt
    page.mouse.click(pt["x"], pt["y"], button="right")
    expect(page.locator("#context-menu")).to_be_visible()
    expect(page.locator("#ctx-loop")).to_be_visible()
    expect(page.locator("#ctx-freeze")).to_be_visible()
    expect(page.locator("#ctx-edge")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(page.locator("#context-menu")).to_be_hidden()


def test_ui_hotkeys_work_in_russian_layout(page, server):
    _open(page)
    page.evaluate("() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ф', code: 'KeyA', bubbles: true, cancelable: true }))")
    expect(page.locator("#modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#modal")).to_be_hidden()


def test_ui_settings_edge_width_background_and_weights(page, server):
    _open(page)
    _open_settings(page)
    page.evaluate(
        """() => {
            const el = document.getElementById('set-edge-width');
            el.value = '2.5';
            el.dispatchEvent(new Event('input'));
            el.dispatchEvent(new Event('change'));
        }"""
    )
    assert page.evaluate("() => window.__graphEye.getSettings().edgeWidth") == 2.5
    page.check("#set-weights")
    assert page.evaluate("() => window.__graphEye.getSettings().showWeights") is True
    page.select_option("#set-bg-mode", "solid")
    assert page.evaluate("() => window.__graphEye.getSettings().bgMode") == "solid"
    assert page.locator("#set-bg-gradient-row").is_hidden()
    page.select_option("#set-bg-mode", "gradient")
    page.select_option("#set-bg-gradient", "linear")
    assert page.evaluate("() => window.__graphEye.getSettings().bgGradient") == "linear"
    assert page.locator("#set-node-color").count() == 1


def test_ui_default_node_color(page, server):
    _post_json("/api/graph/nodes", {"id": "no-group", "label": "Без группы"})
    _open(page)
    _open_settings(page)
    target = "#00ff00"
    page.evaluate(
        """(color) => {
            const el = document.getElementById('set-node-color');
            el.value = color;
            el.dispatchEvent(new Event('input', { bubbles: true }));
        }""",
        target,
    )
    assert page.evaluate("() => window.__graphEye.getSettings().nodeColor") == target
    page.wait_for_function(
        "(color) => { const n = window.__graphEye.getView3d().nodes.find(n => n.id === 'no-group'); return n && n.__color === color; }",
        arg=target,
        timeout=5000,
    )


def test_ui_spectral_layout_is_flat_in_2d(page, server):
    """В 2D спектральная раскладка считается в 2D и не прячет структуру в Z."""
    _open(page)
    _ensure_mode(page, "2D")
    _show_toolbar(page)
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="spectral"]')
    page.wait_for_function(
        "() => window.__graphEye.getView2d().nodes.every((n) => n.__codePosKey)",
        timeout=20000,
    )
    data = page.evaluate(
        """() => {
            const v = window.__graphEye.getView2d();
            const plain = v.nodes.filter((n) => !n.__isHyper);
            const ys = plain.map((n) => n.y);
            return {
                zs: plain.map((n) => Math.abs(n.z || 0)),
                ySpread: Math.max(...ys) - Math.min(...ys),
            };
        }"""
    )
    assert max(data["zs"]) == 0
    assert data["ySpread"] > 1


def test_ui_hierarchy_is_top_down_in_2d(page, server):
    """Корень иерархии в 2D сверху, слои уходят вниз (canvas Y растёт вниз)."""
    _open(page)
    _show_toolbar(page)
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="hierarchy"]')
    page.wait_for_timeout(900)
    data = page.evaluate(
        """() => {
            const v = window.__graphEye.getView2d();
            const plain = v.nodes.filter((n) => !n.__isHyper);
            const byId = new Map(plain.map((n) => [n.id, n]));
            const deg = new Map(plain.map((n) => [n.id, 0]));
            for (const l of v.links) {
                const s = String(l.source && typeof l.source === "object" ? l.source.id : l.source);
                const t = String(l.target && typeof l.target === "object" ? l.target.id : l.target);
                if (!deg.has(s) || !deg.has(t) || s === t) continue;
                deg.set(s, deg.get(s) + 1);
                deg.set(t, deg.get(t) + 1);
            }
            const minY = Math.min(...plain.map((n) => n.y));
            const roots = plain.filter((n) => Math.abs(n.y - minY) < 1e-6);
            const root = roots.length === 1 ? roots[0] : null;
            const maxDeg = Math.max(...deg.values());
            const neighbors = root
                ? v.links
                    .map((l) => {
                        const s = String(l.source && typeof l.source === "object" ? l.source.id : l.source);
                        const t = String(l.target && typeof l.target === "object" ? l.target.id : l.target);
                        return s === root.id ? t : t === root.id ? s : null;
                    })
                    .filter((id) => id && byId.has(id))
                : [];
            return {
                roots: roots.length,
                rootDegree: root ? deg.get(root.id) : null,
                maxDegree: maxDeg,
                rootY: root ? root.y : null,
                minNeighborY: neighbors.length ? Math.min(...neighbors.map((id) => byId.get(id).y)) : null,
                levels: new Set(plain.map((n) => Math.round(n.y))).size,
            };
        }"""
    )
    assert data["roots"] == 1
    assert data["rootDegree"] == data["maxDegree"]
    assert data["minNeighborY"] is not None and data["minNeighborY"] > data["rootY"]
    assert data["levels"] >= 3


def test_ui_group_order_and_legend_color(page, server):
    """Порядок групп меняется из «Граф → Состав», цвет — из легенды."""
    _open(page)
    _show_toolbar(page)
    page.click("#tab-graph")
    panel_names = page.evaluate(
        "() => [...document.querySelectorAll('#panel-graph [data-graph-group]')].map((el) => el.dataset.graphGroup)"
    )
    legend_names = page.evaluate("() => [...document.querySelectorAll('#group-legend .legend-row')].map((el) => el.dataset.legendGroup)")
    assert panel_names and legend_names
    group = legend_names[0]
    assert group in panel_names
    panel_index = panel_names.index(group)
    assert panel_index + 1 < len(panel_names)
    next_group = panel_names[panel_index + 1]
    page.locator(f'#panel-graph [data-graph-group="{group}"] [data-group-move="1"]').click()
    order = page.evaluate("() => window.__graphEye.getSettings().groupOrder")
    assert order.index(group) == panel_index + 1
    new_legend = page.evaluate("() => [...document.querySelectorAll('#group-legend .legend-row')].map((el) => el.dataset.legendGroup)")
    if next_group in new_legend:
        assert new_legend.index(group) == new_legend.index(next_group) + 1

    target = "#123456"
    page.evaluate(
        """(args) => {
            const el = document.querySelector(args.sel);
            el.focus();
            el.value = args.color;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }""",
        {"sel": f'#group-legend [data-legend-group="{group}"] [data-legend-color]', "color": target},
    )
    assert page.evaluate("(name) => window.__graphEye.getSettings().groupColors[name]", group) == target

    # Порядок групп задаёт и колонки раскладки «По группам».
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="byGroup"]')
    page.wait_for_timeout(900)
    x_means = page.evaluate(
        """() => {
            const sums = new Map();
            for (const n of window.__graphEye.getView3d().nodes) {
                if (n.__isHyper) continue;
                const name = n.attrs && n.attrs.group;
                if (!name) continue;
                const entry = sums.get(String(name)) || { sum: 0, count: 0 };
                entry.sum += n.x;
                entry.count += 1;
                sums.set(String(name), entry);
            }
            return Object.fromEntries([...sums].map(([name, e]) => [name, e.sum / e.count]));
        }"""
    )
    assert x_means[next_group] < x_means[group]


def test_ui_graph_tab_group_color(page, server):
    _open(page)
    _show_toolbar(page)
    page.click("#tab-graph")
    group_input = page.locator("#panel-graph [data-group-color]").first
    expect(group_input).to_be_visible()
    name = group_input.get_attribute("data-group-color")
    target = "#123456"
    page.evaluate(
        """(args) => {
            const el = document.querySelector(args.sel);
            el.value = args.color;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }""",
        {"sel": f'#panel-graph [data-group-color="{name}"]', "color": target},
    )
    assert page.evaluate("(name) => window.__graphEye.getSettings().groupColors[name]", name) == target
    colors = page.evaluate(
        """(name) => window.__graphEye.getView3d().nodes
            .filter(n => n.attrs && String(n.attrs.group) === name && !n.attrs.color)
            .map(n => n.__color)""",
        name,
    )
    assert colors and all(c.lower() == target for c in colors)
    page.click(f'#panel-graph [data-group-color-reset="{name}"]')
    assert page.evaluate("(name) => window.__graphEye.getSettings().groupColors[name]", name) is None


def test_ui_group_palette_settings(page, server):
    """Палитра из 8 цветов задаёт цвета групп по умолчанию."""
    _open(page)
    _open_settings(page)
    expect(page.locator("#set-group-palette input[type='color']")).to_have_count(8)
    assert page.evaluate("() => window.__graphEye.getSettings().groupPalette.length") == 8
    target = "#123456"
    page.evaluate(
        """(color) => {
            const inputs = [...document.querySelectorAll('#set-group-palette input[type="color"]')];
            // Фокус внутри сетки не даёт syncSettingsUi пересоздать input
            // между событиями (иначе остальные dispatch уйдут в detached DOM).
            inputs[0].focus();
            for (const el of inputs) {
                el.value = color;
                el.dispatchEvent(new Event('input', { bubbles: true }));
            }
        }""",
        target,
    )
    page.wait_for_function(
        "(color) => window.__graphEye.getSettings().groupPalette.every((c) => c === color)",
        arg=target,
        timeout=5000,
    )
    result = page.evaluate(
        """(color) => {
            const v = window.__graphEye.getView2d();
            const grouped = v.nodes.filter(
                (n) => n.attrs && String(n.attrs.group || '').trim() && !n.attrs.color
            );
            return {
                total: grouped.length,
                wrong: grouped.filter((n) => n.__color !== color).length,
            };
        }""",
        target,
    )
    assert result["total"] >= 1
    assert result["wrong"] == 0


def test_ui_multiselect_and_bulk_delete(page, server):
    _open(page)
    _hide_overlays(page)
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data = json.loads(r.read())
    n0 = len(data["nodes"])
    ids = ["Obsidian", "Vault"]
    assert all(any(n["id"] == node_id for n in data["nodes"]) for node_id in ids)
    _freeze_nodes(page, ids)
    p1 = _node_xy(page, ids[0])
    p2 = _node_xy(page, ids[1])
    assert p1 and p2, "узлы не имеют координат"
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text("2 nodes selected — RMB: actions, F: freeze")
    sel = page.evaluate(
        """() => {
            const g = window.__graphEye;
            return {
                sel: g.getSelection().nodes,
                flags: g.getView3d().nodes.filter(n => n.__selected).map(n => n.id),
            };
        }"""
    )
    assert set(sel["sel"]) == set(ids), sel
    assert set(sel["flags"]) == set(ids), sel
    page.keyboard.down("Control")
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text('selected "')
    assert page.evaluate("() => window.__graphEye.getSelection().nodes") == [ids[1]]
    page.keyboard.down("Control")
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text("2 nodes selected — RMB: actions, F: freeze")
    _context_action(page, "#ctx-del")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 - 2}")
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data2 = json.loads(r.read())
    assert all(n["id"] not in ids for n in data2["nodes"])
    page.keyboard.press("Control+z")
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0}")
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        data3 = json.loads(r.read())
    assert all(any(n["id"] == i for n in data3["nodes"]) for i in ids)


def test_ui_ctrl_a_select_all(page, server):
    _open(page)
    _hide_overlays(page)
    n0, _ = _stats()
    page.keyboard.press("Control+a")
    expect(page.locator("#status")).to_contain_text(f"{n0} nodes selected — RMB: actions, F: freeze")
    page.keyboard.press("Escape")
    expect(page.locator("#status")).not_to_contain_text("selected")


def _pointerup(page, selector):
    page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0 }));
        }""",
        selector,
    )


def test_ui_toolbar_works_via_pointerup_only(page, server):
    """В webview VS Code click-события до кнопок не доходят — кнопки должны
    срабатывать от pointerup."""
    _open(page)
    n0, _ = _stats()
    _open_context(page)
    _pointerup(page, "#ctx-add")
    expect(page.locator("#modal")).to_be_visible()
    page.fill("#modal-input", "Pointer-узел")
    page.press("#modal-input", "Enter")
    expect(page.locator("#modal")).to_be_hidden()
    expect(page.locator("#status")).to_contain_text(f"Nodes: {n0 + 1}")

    _pointerup(page, "#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")

    _pointerup(page, "#sidebar-close")
    expect(page.locator("#sidebar")).to_be_hidden()
    _pointerup(page, "#btn-sidebar")
    expect(page.locator("#sidebar")).to_be_visible()


def test_ui_checkboxes_work_via_pointerup_only(page, server):
    _open(page)
    _open_settings(page)
    _pointerup(page, "#set-bloom")
    assert page.evaluate("() => window.__graphEye.getSettings().bloom") is True
    assert page.evaluate("() => document.getElementById('set-bloom').checked") is True
    _pointerup(page, "#set-bloom")
    assert page.evaluate("() => window.__graphEye.getSettings().bloom") is False


def test_ui_no_double_activation_on_click_after_pointerup(page, server):
    """После pointerup следующий синтезированный click не должен повторять действие."""
    _open(page)
    _pointerup(page, "#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.wait_for_timeout(400)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("3D")


def _post_json(path, payload):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_ui_hyper_toggle_and_create(page, server):
    _open(page)
    # Выделяем участников заранее: после создания гиперребра layout двигается.
    _hide_overlays(page)
    _freeze_nodes(page, ["Python", "Zettelkasten"])
    p1 = _node_xy(page, "Python")
    p2 = _node_xy(page, "Zettelkasten")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    expect(page.locator("#status")).to_contain_text("2 nodes selected — RMB: actions, F: freeze")
    _show_toolbar(page)
    # По умолчанию — гиперграф; кнопка показывает текущий вид.
    expect(page.locator("#btn-viewmode")).to_be_visible()
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    assert page.evaluate("() => window.__graphEye.getSettings().viewMode") == "hyper"
    # Кнопка вида доступна и в 3D — уходим в 2D (области видны только там).
    expect(page.locator("#btn-viewmode")).to_be_enabled()
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    page.wait_for_timeout(800)
    expect(page.locator("#btn-viewmode")).to_be_enabled()
    # Переключение в обычный граф и обратно: группы видны в статусе.
    page.click("#btn-viewmode")
    expect(page.locator("#btn-viewmode")).to_have_text("Graph")
    assert page.evaluate("() => window.__graphEye.getSettings().viewMode") == "graph"
    page.click("#btn-viewmode")
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    assert page.evaluate("() => window.__graphEye.getSettings().viewMode") == "hyper"
    expect(page.locator("#status")).to_contain_text("Groups:")
    # Замораживаем layout: иначе узлы дрейфуют между замером координат и кликом.
    _open_settings(page)
    page.uncheck("#set-physics")
    expect(page.locator("#set-hyper-mode")).to_have_count(0)
    page.click("#sidebar-close")
    # Создание через API видно в статусе.
    _post_json("/api/graph/hyperedges", {"id": "ui-team", "label": "UI-team", "members": ["Obsidian", "Vault"]})
    expect(page.locator("#status")).to_contain_text("Hyperedges: 1")
    page.wait_for_timeout(300)
    # Создание гиперребра из уже выделенных узлов (выделение сделано в 3D):
    # авто-ID, без диалога.
    _hide_overlays(page)
    _open_context(page)
    expect(page.locator("#ctx-hyper")).to_be_enabled()
    page.click("#ctx-hyper")
    expect(page.locator("#edge-modal")).to_be_hidden()
    expect(page.locator("#status")).to_contain_text("Hyperedges: 2")
    # По умолчанию группы в гипер-виде не рисуются областями.
    assert (
        page.evaluate(
            "() => { const c = document.querySelector('#graph2d canvas.hyper-overlay');"
            " return c ? getComputedStyle(c).display : 'missing'; }"
        )
        == "none"
    )
    # Включаем «Группы как области» — подложка групповых пятен появляется.
    _open_settings(page)
    expect(page.locator("#set-show-groups")).not_to_be_checked()
    page.check("#set-show-groups")
    page.click("#sidebar-close")
    page.wait_for_timeout(200)
    assert (
        page.evaluate(
            "() => { const c = document.querySelector('#graph2d canvas.hyper-overlay');"
            " return c ? getComputedStyle(c).display : 'missing'; }"
        )
        == "block"
    )
    assert (
        page.evaluate(
            """() => {
                const v = window.__graphEye.getView2d();
                const m = new Map();
                for (const n of v.nodes) {
                    const g = n.attrs && n.attrs.group;
                    if (g) m.set(g, (m.get(g) || 0) + 1);
                }
                return [...m.values()].filter((c) => c >= 2).length;
            }"""
        )
        >= 1
    )
    # Возврат к обычному виду.
    _show_toolbar(page)
    page.click("#btn-viewmode")
    expect(page.locator("#btn-viewmode")).to_have_text("Graph")
    assert page.evaluate("() => window.__graphEye.getSettings().viewMode") == "graph"
    # Вид сохраняется при переходе в 3D; кнопка доступна всегда.
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("3D")
    expect(page.locator("#btn-viewmode")).to_have_text("Graph")
    expect(page.locator("#btn-viewmode")).to_be_enabled()
    assert page.evaluate("() => window.__graphEye.getSettings().viewMode") == "graph"


def test_ui_nested_hyperedge_blobs_nest(page, server):
    """Вложенное гиперребро: пятно родителя охватывает листья ребёнка,
    внешний контур рисуется первым, а ребро хаб→хаб считается членством."""
    _open(page)
    _post_json(
        "/api/graph/hyperedges",
        {"id": "nest-h1", "members": ["Python", "Zettelkasten"]},
    )
    _post_json(
        "/api/graph/hyperedges",
        {"id": "nest-h2", "members": ["nest-h1", "Obsidian"]},
    )
    page.wait_for_function(
        "() => window.__graphEye.getView2d().nodes.some((n) => n.id === 'nest-h2')",
        timeout=10000,
    )
    page.wait_for_timeout(300)
    data = page.evaluate(
        """() => {
            const v = window.__graphEye.getView2d();
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const byId = (nodeId) => v.nodes.find((n) => n.id === nodeId);
            const h1 = byId('nest-h1');
            const h2 = byId('nest-h2');
            const nested = v.links.find((l) =>
                (id(l.source) === 'nest-h2' && id(l.target) === 'nest-h1') ||
                (id(l.source) === 'nest-h1' && id(l.target) === 'nest-h2')
            );
            return {
                h1Depth: h1.__nestDepth,
                h2Depth: h2.__nestDepth,
                h2Height: h2.__nestHeight,
                h1HasNested: h1.__hasNested,
                h2HasNested: h2.__hasNested,
                h1Members: (h1.__members || []).map((n) => n.id).sort(),
                h2Members: (h2.__members || []).map((n) => n.id).sort(),
                order: v.nodes.filter((n) => n.__isHyper).map((n) => n.id),
                membership: !!nested.__isMembership,
                parent: nested.__nestedParentKey,
            };
        }"""
    )
    assert data["h1Depth"] == 1
    assert data["h2Depth"] == 0
    assert data["h2Height"] == 1
    assert data["h1HasNested"] is False
    assert data["h2HasNested"] is True
    assert data["h1Members"] == ["Python", "Zettelkasten"]
    assert data["h2Members"] == ["Obsidian", "Python", "Zettelkasten"]
    assert data["order"].index("nest-h2") < data["order"].index("nest-h1")
    assert data["membership"] is True
    assert data["parent"] == "nest-h2"


def test_ui_hyper_label_is_clickable(page, server):
    """В гипер-виде невидимый хаб выбирается кликом по своей подписи."""
    _open(page)
    _post_json(
        "/api/graph/hyperedges",
        {"id": "label-h1", "members": ["Python", "Zettelkasten"]},
    )
    _post_json(
        "/api/graph/hyperedges",
        {"id": "label-h2", "members": ["label-h1", "Obsidian"]},
    )
    page.wait_for_function(
        "() => window.__graphEye.getView2d().nodes.some((n) => n.id === 'label-h2')",
        timeout=10000,
    )
    # 3D -> 2D; гипер-вид включён по умолчанию.
    page.click("#btn-mode")
    page.wait_for_timeout(500)
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    _hide_overlays(page)
    # Фиксируем узлы и вписываем граф, чтобы подпись не уехала между
    # вычислением координат и кликом.
    page.evaluate(
        """() => {
            const g = window.__graphEye;
            for (const n of g.getView2d().nodes) {
                if (isFinite(n.x) && isFinite(n.y)) { n.fx = n.x; n.fy = n.y; n.fz = n.z || 0; }
            }
            g.Graph2.zoomToFit(0, 60);
        }"""
    )
    page.wait_for_timeout(1200)
    pos = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const h = g.getView2d().nodes.find((n) => n.id === 'label-h2');
            const members = (h.__members || []).filter((m) => isFinite(m.x) && isFinite(m.y));
            const R = Math.max(16, ...members.map((m) => m.__r || 3.5)) + 30 + 18 * (h.__nestHeight || 0);
            let x = h.x;
            let y = h.y;
            if (h.__hasNested && members.length) {
                const minY = Math.min(...members.map((m) => m.y));
                const top = members.filter((m) => m.y <= minY + R * 0.15);
                x = top.reduce((s, m) => s + m.x, 0) / top.length;
                y = minY - R * 0.55 - 10;
            }
            const p = g.Graph2.graph2ScreenCoords(x, y);
            return { x: p.x, y: p.y };
        }"""
    )
    page.mouse.click(pos["x"], pos["y"])
    page.wait_for_timeout(300)
    selected = page.evaluate("() => window.__graphEye.getSelection().nodes")
    assert "label-h2" in selected
    # Наведение на подпись подсвечивает гиперребро и его участников.
    page.mouse.move(5, 5)
    page.wait_for_timeout(150)
    page.mouse.move(pos["x"], pos["y"])
    page.wait_for_timeout(300)
    assert page.evaluate(
        """() => {
            const v = window.__graphEye.getView2d();
            const n = v.nodes.find((x) => x.id === 'Vault');
            return !!n && n.__dim;
        }"""
    )


def _edge_cloud_border_point(page):
    """Точка на границе облачка с максимальным зазором от узлов (2D, гипер-вид)."""
    return page.evaluate(
        """() => {
            const g = window.__graphEye;
            const v = g.getView2d();
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const byId = new Map(v.nodes.map((n) => [n.id, n]));
            const zoom = g.Graph2.zoom();
            const screen = (n) => g.Graph2.graph2ScreenCoords(n.x, n.y);
            const cands = [];
            for (const l of v.links) {
                if (l.__isMembership) continue;
                const a = byId.get(id(l.source));
                const b = byId.get(id(l.target));
                if (!a || !b || a.x === undefined || b.x === undefined) continue;
                const pa = screen(a);
                const pb = screen(b);
                const len = Math.hypot(pb.x - pa.x, pb.y - pa.y);
                if (len < 60) continue;
                const R = (Math.max(a.__r || 3.5, b.__r || 3.5) + 12) * zoom;
                const rt = 0.54 * R;
                const mx = (pa.x + pb.x) / 2;
                const my = (pa.y + pb.y) / 2;
                const dx = pb.x - pa.x;
                const dy = pb.y - pa.y;
                const d = Math.hypot(dx, dy) || 1;
                for (const s of [1, -1]) {
                    const px = mx + (-dy / d) * rt * s;
                    const py = my + (dx / d) * rt * s;
                    let clear = Infinity;
                    for (const n of v.nodes) {
                        if (n.x === undefined) continue;
                        const pn = screen(n);
                        const dd = Math.hypot(px - pn.x, py - pn.y);
                        if (dd < clear) clear = dd;
                    }
                    cands.push({ x: px, y: py, clear });
                }
            }
            if (!cands.length) return null;
            cands.sort((p, q) => q.clear - p.clear);
            // Зона попадания узла ~ (r+2)*zoom (< 12px): нужен зазор с запасом.
            return cands[0].clear >= 16 ? { x: cands[0].x, y: cands[0].y } : null;
        }"""
    )


def test_ui_hyperedge_toggle_updates_inspector_and_3d(page, server):
    """Переключение «Гиперребро» сразу меняет инспектор и форму узла в 3D."""
    _open(page)
    _hide_overlays(page)
    pt = _node_xy(page, "Python")
    assert pt
    page.mouse.click(pt["x"], pt["y"])
    _show_toolbar(page)
    page.click("#btn-sidebar")
    expect(page.locator("#panel-inspector")).to_contain_text("Node")
    page.check("[data-insp-hyper]")
    page.wait_for_function(
        "() => { const n = window.__graphEye.getData().nodes.find(x => x.id === 'Python'); return !!(n && n.hyper); }",
        timeout=5000,
    )
    expect(page.locator("#panel-inspector")).to_contain_text("Hyperedge")
    state = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find(x => x.id === 'Python');
            return n ? { hyper: !!n.__isHyper, octa: !!(n.__hyperMesh && n.__hyperMesh.isMesh) } : null;
        }"""
    )
    assert state and state["hyper"] and state["octa"], state


def test_ui_hyperedge_custom_id_via_dialog(page, server):
    _open(page)
    _hide_overlays(page)
    p1 = _node_xy(page, "Python")
    p2 = _node_xy(page, "Editing")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    page.keyboard.press("e")
    expect(page.locator("#edge-modal")).to_be_visible()
    page.select_option("#edge-type", "hyper")
    expect(page.locator("#edge-hyper-id-row")).to_be_visible()

    page.fill("#edge-hyper-id", "Obsidian")
    expect(page.locator("#edge-ok")).to_be_disabled()
    expect(page.locator("#edge-hint")).to_contain_text("already exists")

    page.fill("#edge-hyper-id", "team-ui")
    expect(page.locator("#edge-ok")).to_be_enabled()
    page.click("#edge-ok")
    page.wait_for_function(
        "() => window.__graphEye.getData().nodes.some(n => n.id === 'team-ui' && n.hyper)",
        timeout=5000,
    )
    expect(page.locator("#edge-modal")).to_be_hidden()


def test_ui_hyper_normal_edge_click(page, server):
    """В гипер-виде обычные рёбра остаются обычными линиями и выбираются кликом."""
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    # Гипер-вид включён по умолчанию.
    expect(page.locator("#btn-viewmode")).to_have_text("Hypergraph")
    _show_toolbar(page)
    _open_settings(page)
    page.click("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    _settle(page)
    page.wait_for_timeout(300)
    pt = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const v = g.getView2d();
            const a = v.nodes.find(n => n.id === 'Obsidian');
            const b = v.nodes.find(n => n.id === 'Zettelkasten');
            if (!a || !b) return null;
            const link = v.links.find((l) => {
                const id = (x) => (x && typeof x === 'object' ? x.id : x);
                return [id(l.source), id(l.target)].sort().join('|') === ['Obsidian', 'Zettelkasten'].sort().join('|');
            });
            const p1 = g.Graph2.graph2ScreenCoords(a.x, a.y);
            const p2 = g.Graph2.graph2ScreenCoords(b.x, b.y);
            const dx = p2.x - p1.x, dy = p2.y - p1.y;
            const len = Math.hypot(dx, dy) || 1;
            const curveFn = g.Graph2.linkCurvature();
            const curve = link ? (typeof curveFn === 'function' ? curveFn(link) : curveFn) : 0;
            const angle = Math.atan2(dy, dx);
            const off = len * curve;
            const cx = (p1.x + p2.x) / 2 + off * Math.cos(angle - Math.PI / 2);
            const cy = (p1.y + p2.y) / 2 + off * Math.sin(angle - Math.PI / 2);
            return { x: 0.25 * p1.x + 0.5 * cx + 0.25 * p2.x, y: 0.25 * p1.y + 0.5 * cy + 0.25 * p2.y };
        }"""
    )
    assert pt
    page.mouse.move(pt["x"], pt["y"])
    page.wait_for_timeout(300)
    page.mouse.click(pt["x"], pt["y"])
    page.wait_for_function("() => window.__graphEye.getSelection().links.length === 1", timeout=5000)


def test_ui_curved_edge_click_2d(page, server):
    """Изогнутое ребро в 2D выбирается кликом по самой кривой, а не по хорде."""
    _open(page)
    page.click("#btn-mode")
    expect(page.locator("#btn-mode")).to_have_text("2D")
    _open_settings(page)
    page.check("#set-curve")
    page.uncheck("#set-physics")
    page.click("#sidebar-close")
    _hide_overlays(page)
    # force-graph пересобирает shadow-canvas для хит-теста с задержкой ~800 мс.
    page.wait_for_timeout(1000)
    page.evaluate("() => window.__graphEye.Graph2.zoomToFit(0, 60)")
    page.wait_for_timeout(1000)
    pt = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const v = g.getView2d();
            const id = (x) => (x && typeof x === 'object' ? x.id : x);
            const find = (nodeId) => v.nodes.find(n => n.id === nodeId);
            const curveFn = g.Graph2.linkCurvature();
            let best = null;
            for (const l of v.links) {
                const s = id(l.source), t = id(l.target);
                if (s === t) continue;
                const a = find(s), b = find(t);
                if (!a || !b || a.x === undefined || b.x === undefined) continue;
                const pa = g.Graph2.graph2ScreenCoords(a.x, a.y);
                const pb = g.Graph2.graph2ScreenCoords(b.x, b.y);
                const dx = pb.x - pa.x, dy = pb.y - pa.y;
                const len = Math.hypot(dx, dy);
                if (len < 120) continue;
                // Та же контрольная точка, что у force-graph: середина +
                // перпендикуляр на len * curvature.
                const angle = Math.atan2(dy, dx);
                const curve = typeof curveFn === 'function' ? curveFn(l) : curveFn;
                const off = len * curve;
                const cx = (pa.x + pb.x) / 2 + off * Math.cos(angle - Math.PI / 2);
                const cy = (pa.y + pb.y) / 2 + off * Math.sin(angle - Math.PI / 2);
                const x = 0.25 * pa.x + 0.5 * cx + 0.25 * pb.x;
                const y = 0.25 * pa.y + 0.5 * cy + 0.25 * pb.y;
                let clear = Infinity;
                for (const n of v.nodes) {
                    if (n.x === undefined) continue;
                    const p = g.Graph2.graph2ScreenCoords(n.x, n.y);
                    clear = Math.min(clear, Math.hypot(x - p.x, y - p.y));
                }
                if (!best || clear > best.clear) best = { x, y, clear, source: s, target: t };
            }
            return best && best.clear > 18 ? best : null;
        }"""
    )
    assert pt, "не найдено подходящее изогнутое ребро"
    page.mouse.move(pt["x"], pt["y"])
    page.wait_for_timeout(150)
    page.mouse.click(pt["x"], pt["y"])
    page.wait_for_function("() => window.__graphEye.getSelection().links.length === 1", timeout=5000)
    expect(page.locator("#status")).to_contain_text("edge selected — RMB: actions, Delete: delete")


def test_ui_layout_menu_dimension_badges(page, server):
    """В меню раскладок у каждого пункта указан предпочтительный режим."""
    page.goto(BASE, wait_until="load")
    page.wait_for_function("window.__graphEye && window.__graphEye.getView2d()", timeout=15000)
    _show_toolbar(page)
    page.click("#btn-layout")
    expect(page.locator("#layout-menu")).to_be_visible()
    badges = page.evaluate(
        """() => Object.fromEntries(
            [...document.querySelectorAll('#layout-menu button[data-layout]')]
                .map((btn) => [btn.dataset.layout, btn.querySelector('.layout-dim')?.textContent])
        )"""
    )
    assert badges == {
        "circle": "2D",
        "grid": "2D",
        "hierarchy": "2D",
        "byGroup": "2D",
        "sphere": "3D",
        "spiral": "2D",
        "spring": "3D",
        "kamada_kawai": "3D",
        "spectral": "3D",
        "shell": "2D",
        "planar": "2D",
    }


def test_ui_spiral_layout_matches_networkx(page, server):
    """«Спираль» в редакторе — та же архимедова спираль, что nx.spiral_layout."""
    _open(page)
    positions = page.evaluate(
        """async () => {
            const m = await import('/static/layouts.js');
            const ids = Array.from({ length: 36 }, (_, i) => `spiral_${String(i).padStart(2, '0')}`);
            const nodes = ids.map((id) => ({ id }));
            const links = ids.slice(1).map((id, i) => ({ source: ids[i], target: id }));
            const pos = m.computeLocalLayout('spiral', nodes, links, { linkDistance: 65 });
            return Object.fromEntries([...pos].map(([id, p]) => [id, p]));
        }"""
    )
    expected_raw = nx.spiral_layout(nx.path_graph(36), scale=280)
    expected = {f"spiral_{i:02d}": expected_raw[i] for i in range(36)}

    def normalize(points):
        lim = max(max(abs(float(p[0])), abs(float(p[1]))) for p in points.values())
        return {key: (float(p[0]) / lim, float(p[1]) / lim) for key, p in points.items()}

    actual = normalize(positions)
    want = normalize(expected)
    error = max(math.hypot(actual[key][0] - want[key][0], actual[key][1] - want[key][1]) for key in want)
    assert error < 1e-6, error


def test_ui_layout_menu_circle(page, server):
    """Меню «Раскладка»: круг одним кликом, физика выключается."""
    _open(page)
    _show_toolbar(page)
    # Тест идёт последним в файле: чистим гиперрёбра от предыдущих тестов
    # (хабы после раскладки дотягиваются в центроид и не лежат на окружности).
    with urllib.request.urlopen(BASE + "/api/graph", timeout=10) as r:
        hubs = [n["id"] for n in json.loads(r.read())["nodes"] if n.get("hyper")]
    for hid in hubs:
        req = urllib.request.Request(BASE + f"/api/graph/nodes/{urllib.parse.quote(hid)}", method="DELETE")
        urllib.request.urlopen(req, timeout=10).read()
    if hubs:
        _settle(page)
    expect(page.locator("#btn-layout")).to_be_visible()
    expect(page.locator("#layout-menu")).to_be_hidden()
    page.click("#btn-layout")
    expect(page.locator("#layout-menu")).to_be_visible()
    page.click('#layout-menu button[data-layout="circle"]')
    expect(page.locator("#layout-menu")).to_be_hidden()
    _wait_circle(page)
    assert page.evaluate("() => window.__graphEye.getSettings().physics") is False
    radii = page.evaluate(
        """() => {
            const v = window.__graphEye.getView3d();
            const plain = v.nodes.filter((n) => !n.__isHyper);
            let sx = 0, sy = 0;
            for (const n of plain) { sx += n.x; sy += n.y; }
            const cx = sx / plain.length, cy = sy / plain.length;
            return plain.map((n) => Math.hypot(n.x - cx, n.y - cy));
        }"""
    )
    assert len(radii) > 3
    spread = max(radii) - min(radii)
    assert spread < max(radii) * 0.05 + 1e-6


def _circle_radii_js():
    return """() => {
        const v = window.__graphEye.getView3d();
        const plain = v.nodes.filter((n) => !n.__isHyper);
        let sx = 0, sy = 0;
        for (const n of plain) { sx += n.x; sy += n.y; }
        const cx = sx / plain.length, cy = sy / plain.length;
        return plain.map((n) => Math.hypot(n.x - cx, n.y - cy));
    }"""


def _wait_circle(page, timeout=15000):
    """Дождаться конца circle-tween: _settle смотрит только на Obsidian и
    возвращается раньше времени (до старта или в середине анимации 600 мс),
    отсюда флаки. Ждём прямо целевое состояние — малый разброс радиусов."""
    page.wait_for_function(
        """() => {
            const g = window.__graphEye;
            if (!g) return false;
            const v = g.getView3d();
            if (!v || !v.nodes || v.nodes.length < 4) return false;
            const plain = v.nodes.filter((n) => !n.__isHyper);
            if (plain.length < 4) return false;
            let sx = 0, sy = 0;
            for (const n of plain) {
                if (!isFinite(n.x) || !isFinite(n.y)) return false;
                sx += n.x; sy += n.y;
            }
            const cx = sx / plain.length, cy = sy / plain.length;
            let mn = Infinity, mx = -Infinity;
            for (const n of plain) {
                const r = Math.hypot(n.x - cx, n.y - cy);
                if (r < mn) mn = r;
                if (r > mx) mx = r;
            }
            return (mx - mn) < mx * 0.05 + 1e-6;
        }""",
        timeout=timeout,
    )
    # Дать последнему кадру tween отрисоваться и синкнуть 3D-меши.
    page.wait_for_timeout(200)


def _hyper_layout_js(hub_id):
    return """(hubId) => {
        const v = window.__graphEye.getView3d();
        const plain = v.nodes.filter((n) => !n.__isHyper);
        let sx = 0, sy = 0;
        for (const n of plain) { sx += n.x; sy += n.y; }
        const cx = sx / plain.length, cy = sy / plain.length;
        const radii = plain.map((n) => Math.hypot(n.x - cx, n.y - cy));
        const hub = v.nodes.find((n) => n.id === hubId);
        const members = (hub && hub.__members ? hub.__members : []).filter(
            (m) => isFinite(m.x) && isFinite(m.y)
        );
        const mx = members.reduce((s, m) => s + m.x, 0) / (members.length || 1);
        const my = members.reduce((s, m) => s + m.y, 0) / (members.length || 1);
        return {
            spread: Math.max(...radii) - Math.min(...radii),
            maxRadius: Math.max(...radii),
            hub: hub ? [hub.x, hub.y] : null,
            centroid: [mx, my],
            codeKey: hub ? hub.__codePosKey : null,
            members: members.length,
        };
    }"""


def test_ui_local_layout_excludes_hyper_hubs_and_centers_them(page, server):
    """Локальная раскладка считает круг без хаба и ставит хаб в центроид."""
    _open(page)
    _show_toolbar(page)
    hub_id = "layout-hub"
    _post_json(
        "/api/graph/hyperedges",
        {"id": hub_id, "members": ["Obsidian", "Vault", "Python"]},
    )
    page.wait_for_function(
        """(id) => {
            const h = window.__graphEye.getView3d().nodes.find((n) => n.id === id);
            return !!(h && h.__isHyper && (h.__members || []).length === 3);
        }""",
        arg=hub_id,
        timeout=10000,
    )
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="circle"]')
    _settle(page)
    data = page.evaluate(_hyper_layout_js(hub_id), hub_id)
    assert data["members"] == 3
    assert data["spread"] < data["maxRadius"] * 0.05 + 1e-6
    assert abs(data["hub"][0] - data["centroid"][0]) < 1e-6
    assert abs(data["hub"][1] - data["centroid"][1]) < 1e-6


def test_ui_server_layout_puts_hyper_hub_at_member_centroid(page, server):
    """Серверная раскладка не перезаписывает центроид хаба позицией networkx."""
    _open(page)
    _show_toolbar(page)
    hub_id = "server-hub"
    _post_json(
        "/api/graph/hyperedges",
        {"id": hub_id, "members": ["Obsidian", "Vault", "Python"]},
    )
    page.wait_for_function(
        """(id) => {
            const h = window.__graphEye.getView3d().nodes.find((n) => n.id === id);
            return !!(h && h.__isHyper && (h.__members || []).length === 3);
        }""",
        arg=hub_id,
        timeout=10000,
    )
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="shell"]')
    page.wait_for_function(
        """(id) => {
            const h = window.__graphEye.getView3d().nodes.find((n) => n.id === id);
            return !!(h && h.__codePosKey && isFinite(h.x) && isFinite(h.y));
        }""",
        arg=hub_id,
        timeout=15000,
    )
    page.wait_for_timeout(200)
    data = page.evaluate(_hyper_layout_js(hub_id), hub_id)
    assert data["members"] == 3
    assert data["codeKey"]
    assert abs(data["hub"][0] - data["centroid"][0]) < 1e-6
    assert abs(data["hub"][1] - data["centroid"][1]) < 1e-6


def test_ui_only_selected_layout_moves_hyper_hub_with_members(page, server):
    """«Только выделенные» добавляет к целям хабы выбранных участников."""
    _open(page)
    _hide_overlays(page)
    _freeze_nodes(page, ["Obsidian", "Vault", "Python"])
    p1 = _node_xy(page, "Obsidian")
    p2 = _node_xy(page, "Vault")
    assert p1 and p2
    page.mouse.click(p1["x"], p1["y"])
    page.keyboard.down("Control")
    page.mouse.click(p2["x"], p2["y"])
    page.keyboard.up("Control")
    assert set(page.evaluate("() => window.__graphEye.getSelection().nodes")) == {"Obsidian", "Vault"}

    hub_id = "selected-hub"
    _post_json(
        "/api/graph/hyperedges",
        {"id": hub_id, "members": ["Obsidian", "Vault", "Python"]},
    )
    page.wait_for_function(
        """(id) => {
            const h = window.__graphEye.getView3d().nodes.find((n) => n.id === id);
            return !!(h && h.__isHyper && (h.__members || []).length === 3);
        }""",
        arg=hub_id,
        timeout=10000,
    )
    python_before = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find((x) => x.id === 'Python');
            return [n.x, n.y];
        }"""
    )
    _show_toolbar(page)
    page.click("#btn-layout")
    page.check("#layout-only-selected")
    page.click('#layout-menu button[data-layout="circle"]')
    _settle(page)
    data = page.evaluate(_hyper_layout_js(hub_id), hub_id)
    assert data["members"] == 3
    assert abs(data["hub"][0] - data["centroid"][0]) < 1e-6
    assert abs(data["hub"][1] - data["centroid"][1]) < 1e-6
    python_after = page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find((x) => x.id === 'Python');
            return [n.x, n.y];
        }"""
    )
    assert abs(python_after[0] - python_before[0]) < 1
    assert abs(python_after[1] - python_before[1]) < 1


def test_ui_layout_moves_frozen_nodes(page, server):
    """Раскладка сдвигает и замороженные (fx/fy/fz) узлы: пины снимаются,
    а 3D-меши синкаются (симуляция тёплая на время tween)."""
    _open(page)
    _show_toolbar(page)
    # Замораживаем всё вручную (как ПКМ при перетаскивании) в обоих видах.
    page.evaluate(
        """() => {
            const g = window.__graphEye;
            for (const v of [g.getView3d(), g.getView2d()])
                for (const n of v.nodes) { n.fx = n.x; n.fy = n.y; n.fz = n.z || 0; }
        }"""
    )
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="circle"]')
    expect(page.locator("#layout-menu")).to_be_hidden()
    _wait_circle(page)
    radii = page.evaluate(_circle_radii_js())
    assert len(radii) > 3
    spread = max(radii) - min(radii)
    assert spread < max(radii) * 0.05 + 1e-6
    # Именно видимые меши, а не только данные: без тиков симуляции
    # __group.position замирает и картинка в 3D не двигается.
    synced = page.evaluate(
        """() => {
            const v = window.__graphEye.getView3d();
            return v.nodes.every(
                (n) =>
                    Math.abs(n.__group.position.x - n.x) < 2 &&
                    Math.abs(n.__group.position.y - n.y) < 2
            );
        }"""
    )
    assert synced


def test_ui_clear_positions_unlocks_local_layout(page, server):
    """«Сбросить позиции» убирает x/y/z: узлы, закреплённые серверной
    раскладкой, снова участвуют в локальной."""
    payload = json.dumps({"positions": {"Obsidian": [500, 500, 0]}}).encode()
    req = urllib.request.Request(
        BASE + "/api/graph/positions",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=10).read()
    _open(page)
    _show_toolbar(page)
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find((x) => x.id === "Obsidian");
            return n && n.__codePosKey && n.fx !== undefined;
        }""",
        timeout=10000,
    )
    page.click("#btn-layout")
    page.click("#btn-clear-pos")
    expect(page.locator("#layout-menu")).to_be_hidden()
    page.wait_for_function(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find((x) => x.id === "Obsidian");
            return n && !n.__codePosKey && n.fx === undefined &&
                n.attrs.x === undefined && n.attrs.y === undefined && n.attrs.z === undefined;
        }""",
        timeout=10000,
    )
    # Без очистки этот узел остался бы на (500, 500) и выбился из круга.
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="circle"]')
    expect(page.locator("#layout-menu")).to_be_hidden()
    _wait_circle(page)
    radii = page.evaluate(_circle_radii_js())
    assert len(radii) > 3
    spread = max(radii) - min(radii)
    assert spread < max(radii) * 0.05 + 1e-6


def test_ui_layout_animates_with_reduced_motion(page, server):
    """Системный reduce-motion не отключает анимацию раскладки: она
    запускается явным действием пользователя."""
    page.emulate_media(reduced_motion="reduce")
    _open(page)
    _show_toolbar(page)
    page.evaluate(
        """() => {
            const n = window.__graphEye.getView3d().nodes.find((x) => x.id === "Obsidian");
            window.__motionStart = [n.x, n.y];
            window.__motion = [];
            window.__motionTimer = setInterval(() => {
                const cur = window.__graphEye.getView3d().nodes.find((x) => x.id === "Obsidian");
                window.__motion.push([cur.x, cur.y]);
            }, 30);
        }"""
    )
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="grid"]')
    page.wait_for_timeout(900)
    data = page.evaluate("() => { clearInterval(window.__motionTimer); return [window.__motionStart, window.__motion]; }")
    start, samples = data
    end = samples[-1]
    assert math.hypot(end[0] - start[0], end[1] - start[1]) > 5
    intermediate = [p for p in samples if math.hypot(p[0] - start[0], p[1] - start[1]) > 1 and math.hypot(p[0] - end[0], p[1] - end[1]) > 1]
    assert len(intermediate) >= 3


def test_ui_server_layout_animates_pinned_node(page, server):
    """Серверная раскладка не телепортирует: меш совпадает с данными на
    каждом кадре, а узел с x/y/z из кода тоже плавно переезжает."""
    payload = json.dumps({"positions": {"Obsidian": [500, 500, 0]}}).encode()
    req = urllib.request.Request(
        BASE + "/api/graph/positions",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=10).read()
    _open(page)
    _show_toolbar(page)
    page.evaluate(
        """() => {
            window.__layoutSamples = [];
            window.__layoutSampler = setInterval(() => {
                const n = window.__graphEye.getView3d().nodes.find((x) => x.id === "Obsidian");
                if (!n || !n.__group) return;
                const p = n.__group.position;
                window.__layoutSamples.push([n.x, n.y, p.x, p.y]);
            }, 30);
        }"""
    )
    page.click("#btn-layout")
    page.click('#layout-menu button[data-layout="spring"]')
    page.wait_for_timeout(4500)
    samples = page.evaluate("() => { clearInterval(window.__layoutSampler); return window.__layoutSamples; }")
    assert len(samples) > 20
    # Меш не должен уезжать к финалу раньше данных (телепорт).
    assert max(math.hypot(x - mx, y - my) for x, y, mx, my in samples) < 5
    # Узел с кодом-позицией тоже анимируется, а не прыгает из (500, 500)
    # сразу в финал: должны быть промежуточные кадры.
    final_x, final_y = samples[-1][0], samples[-1][1]
    intermediate = [s for s in samples if math.hypot(s[0] - 500, s[1] - 500) > 1 and math.hypot(s[0] - final_x, s[1] - final_y) > 1]
    assert len(intermediate) >= 3


def _open_centered(page, url):
    page.goto(url, wait_until="load")
    page.wait_for_function(
        "window.__graphEye && window.__graphEye.getView3d().nodes.length > 0",
        timeout=15000,
    )
    _ensure_mode(page, "3D")
    page.wait_for_timeout(700)


def _camera_3d(page):
    return page.evaluate(
        """() => {
            const g = window.__graphEye;
            const c = g.Graph3.camera();
            const t = g.Graph3.controls().target;
            return { x: c.position.x, y: c.position.y, z: c.position.z,
                     tx: t.x, ty: t.y, tz: t.z };
        }"""
    )


def _zoom_2d(page):
    return page.evaluate(
        """() => ({ k: window.__graphEye.Graph2.zoom(),
                    c: window.__graphEye.Graph2.centerAt() })"""
    )


def _assert_close(a, b, tol=1e-6):
    assert abs(a - b) <= tol, (a, b)


def test_ui_camera_stable_on_structural_edits(page, centered_server):
    """graphData() не должен сам двигать камеру 3D (авто-фит библиотеки)."""
    _open_centered(page, centered_server)
    before = _camera_3d(page)

    page.request.post(centered_server + "/api/graph/nodes", data={"id": "extra", "label": "Extra"})
    page.wait_for_function("window.__graphEye.getView3d().nodes.length === 3", timeout=5000)
    page.wait_for_timeout(400)
    after_add = _camera_3d(page)
    for key in ("x", "y", "z", "tx", "ty", "tz"):
        _assert_close(after_add[key], before[key])

    page.request.delete(centered_server + "/api/graph/nodes/extra")
    page.wait_for_function("window.__graphEye.getView3d().nodes.length === 2", timeout=5000)
    page.wait_for_timeout(400)
    after_del = _camera_3d(page)
    for key in ("x", "y", "z", "tx", "ty", "tz"):
        _assert_close(after_del[key], before[key])

    # Переключение 2D→3D не сбрасывает камеру, которую пользователь уже видел.
    page.click("#btn-mode")
    page.wait_for_timeout(250)
    page.click("#btn-mode")
    page.wait_for_timeout(250)
    after_toggle = _camera_3d(page)
    for key in ("x", "y", "z", "tx", "ty", "tz"):
        _assert_close(after_toggle[key], before[key])


def test_ui_2d_zoom_stable_on_structural_edits(page, centered_server):
    """graphData() не должен менять зум/центр 2D (авто-зум библиотеки)."""
    _open_centered(page, centered_server)
    page.click("#btn-mode")
    page.wait_for_timeout(400)
    before = _zoom_2d(page)

    page.request.post(centered_server + "/api/graph/nodes", data={"id": "extra", "label": "Extra"})
    page.wait_for_function("window.__graphEye.getView2d().nodes.length === 3", timeout=5000)
    page.wait_for_timeout(400)
    after_add = _zoom_2d(page)
    _assert_close(after_add["k"], before["k"], 1e-6)
    _assert_close(after_add["c"]["x"], before["c"]["x"], 1e-6)
    _assert_close(after_add["c"]["y"], before["c"]["y"], 1e-6)

    page.request.delete(centered_server + "/api/graph/nodes/extra")
    page.wait_for_function("window.__graphEye.getView2d().nodes.length === 2", timeout=5000)
    page.wait_for_timeout(400)
    after_del = _zoom_2d(page)
    _assert_close(after_del["k"], before["k"], 1e-6)
    _assert_close(after_del["c"]["x"], before["c"]["x"], 1e-6)
    _assert_close(after_del["c"]["y"], before["c"]["y"], 1e-6)


def test_ui_smooth_zoom_2d(page, server):
    _open(page)
    page.click("#btn-mode")
    page.wait_for_timeout(700)
    box = page.locator("#graph2d").bounding_box()
    assert box
    px = box["x"] + box["width"] * 0.6
    py = box["y"] + box["height"] * 0.4
    page.mouse.move(px, py)
    state = """(pt) => {
        const g = window.__graphEye;
        const r = document.querySelector('#graph2d').getBoundingClientRect();
        const gp = g.Graph2.screen2GraphCoords(pt.x - r.left, pt.y - r.top);
        return { k: g.Graph2.zoom(), gx: gp.x, gy: gp.y };
    }"""
    before = page.evaluate(state, {"x": px, "y": py})
    page.mouse.wheel(0, -500)
    first = page.evaluate(state, {"x": px, "y": py})
    page.wait_for_timeout(500)
    after = page.evaluate(state, {"x": px, "y": py})
    # Зум идёт кадрами, а не скачком: сразу после колеса масштаб ещё не финальный.
    assert after["k"] > first["k"] > before["k"], (before, first, after)
    # Точка графа под курсором остаётся на месте.
    assert abs(after["gx"] - before["gx"]) < 0.6
    assert abs(after["gy"] - before["gy"]) < 0.6
    # Обратное колесо так же плавно уменьшает масштаб.
    page.mouse.wheel(0, 500)
    page.wait_for_timeout(500)
    back = page.evaluate(state, {"x": px, "y": py})
    assert back["k"] < after["k"]


def _positions_3d(page):
    return page.evaluate(
        """() => Object.fromEntries(
            window.__graphEye.getView3d().nodes
                .filter(n => isFinite(n.x) && isFinite(n.y))
                .map(n => [n.id, [n.x, n.y, n.z || 0]])
        )"""
    )


def _max_shift(before, after):
    return max(
        (sum((after[node_id][i] - pos[i]) ** 2 for i in range(3)) ** 0.5 for node_id, pos in before.items() if node_id in after),
        default=0,
    )


def test_ui_structural_edit_settles_gently(page, server):
    """Правка структуры не «телепортирует» узлы, но и не замораживает физику."""
    _open(page)
    before = _positions_3d(page)

    page.request.post(BASE + "/api/graph/nodes", data={"id": "stable-probe", "label": "Probe"})
    page.wait_for_function(
        "(n) => window.__graphEye.getView3d().nodes.length === n",
        arg=len(before) + 1,
        timeout=5000,
    )
    page.wait_for_timeout(600)
    after_add = _positions_3d(page)
    shift = _max_shift(before, after_add)
    assert 0 < shift < 15, shift

    page.request.delete(BASE + "/api/graph/nodes/stable-probe")
    page.wait_for_function(
        "(n) => window.__graphEye.getView3d().nodes.length === n",
        arg=len(before),
        timeout=5000,
    )
    page.wait_for_timeout(600)
    after_del = _positions_3d(page)
    shift = _max_shift(before, after_del)
    assert 0 <= shift < 15, shift


def test_ui_multigraph_parallel_edges_have_distinct_keys(page, multigraph_server):
    _open(page, "a")
    page.wait_for_function("() => window.__graphEye.getView3d().links.length === 2", timeout=10000)
    assert page.evaluate("() => window.__graphEye.getData().links.map((l) => l.key)") == ["0", "1"]
    fans = page.evaluate(
        """() => window.__graphEye.getView2d().links.map((l) => ({
            key: l.key, count: l.__fanCount, k: l.__fanK,
        }))"""
    )
    assert [f["key"] for f in fans] == ["0", "1"]
    assert all(f["count"] == 2 for f in fans)
    assert fans[0]["k"] != fans[1]["k"]

    _show_toolbar(page)
    page.click("#tab-graph")
    page.click('#panel-graph [data-graph-link][data-key="1"]')
    sel = page.evaluate("() => window.__graphEye.getSelection().link")
    assert sel["source"] == "a" and sel["target"] == "b" and sel["key"] == "1"

    page.click("#tab-inspector")
    expect(page.locator("#panel-inspector")).to_contain_text("Key:")
    page.fill("#insp-weight", "7")
    page.press("#insp-weight", "Tab")
    page.wait_for_function(
        """() => window.__graphEye.getData().links.some(
            (l) => l.key === '1' && l.attrs && l.attrs.weight === 7
        )""",
        timeout=5000,
    )
    assert page.evaluate("""() => window.__graphEye.getData().links.find((l) => l.key === '0').attrs.weight""") == 1

    page.click("#tab-graph")
    page.keyboard.press("Delete")
    page.wait_for_function("() => window.__graphEye.getData().links.length === 1", timeout=5000)
    remaining = page.evaluate("() => window.__graphEye.getData().links[0]")
    assert remaining["key"] == "0" and remaining["attrs"]["weight"] == 1


def test_ui_undirected_only_bidirectional_keeps_edges_straight(page, server):
    """Only-bidirectional must not bend undirected edges (no directed pairs)."""
    _open(page)
    _open_settings(page)
    page.check("#set-curve")
    expect(page.locator("#set-curve-bi")).to_be_disabled()
    page.click("#sidebar-close")
    _hide_overlays(page)
    curves = page.evaluate(
        """() => {
            const g = window.__graphEye;
            const curveFn = g.Graph2.linkCurvature();
            const out = [];
            for (const l of g.getView2d().links) {
                const s = String(l.source.id ?? l.source);
                const t = String(l.target.id ?? l.target);
                if (s === t) continue;
                out.push(typeof curveFn === "function" ? curveFn(l) : curveFn);
            }
            return out;
        }"""
    )
    assert curves, "expected links in the demo graph"
    assert all(c == 0 for c in curves)


def test_ui_directed_to_undirected_multi_fan_no_overlap(page):
    """After directed → undirected conversion, parallel edges must not overlap.

    Converted reciprocal edges keep opposite stored directions; without
    direction-aware fanning they draw the same geometric curve and look
    like a single edge.
    """
    from grapheye.app import create_app
    from grapheye.notebook import start_server, stop_server

    g = nx.MultiDiGraph()
    g.add_node("a")
    g.add_node("b")
    g.add_edge("a", "b")
    g.add_edge("a", "b")
    g.add_edge("b", "a")
    srv, url = start_server(app=create_app(g))
    try:
        page.goto(url, wait_until="load")
        page.wait_for_function("() => !!window.__graphEye", timeout=15000)
        page.wait_for_timeout(1000)
        page.request.post(url + "/api/graph/convert", data={"directed": False})
        page.wait_for_function("() => window.__graphEye.getData().directed === false", timeout=10000)
        page.wait_for_timeout(500)
        curves = page.evaluate(
            """() => {
                const outs = [];
                for (const l of window.__graphEye.getView2d().links) {
                    const s = String(l.source.id ?? l.source);
                    const t = String(l.target.id ?? l.target);
                    // Geometric curvature in a canonical frame: a stored
                    // reversed link draws the mirrored curve.
                    outs.push(s > t ? -(l.__fanK || 0) : (l.__fanK || 0));
                }
                return outs;
            }"""
        )
        assert len(curves) == 3
        assert len({round(c, 9) for c in curves}) == 3
    finally:
        try:
            page.goto("about:blank", wait_until="commit", timeout=2000)
        except Exception:  # noqa: BLE001 — the page may already be closed
            pass
        stop_server(srv)
