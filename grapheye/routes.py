"""GraphEye REST routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from .events import RevisionHub
from .importing import MAX_IMPORT_CHARS, parse_graph
from .models import (
    ClearPositionsIn,
    ConvertIn,
    EdgeBulkUpdate,
    EdgeIn,
    EdgesBulkIn,
    EdgeUpdate,
    GraphImportIn,
    GraphPayload,
    GraphStatsOut,
    HyperedgeIn,
    LayoutIn,
    NodeBulkIn,
    NodeBulkUpdate,
    NodeIn,
    NodeUpdate,
    PositionsIn,
    RenameIn,
    RevisionOut,
)
from .store import GraphStore


def create_router(store: GraphStore, hub: RevisionHub, app=None) -> APIRouter:
    router = APIRouter(tags=["graph"])

    def publish(payload: dict) -> dict:
        hub.broadcast(payload.get("revision"))
        return payload

    @router.get("/api/graph", response_model=GraphPayload, summary="Full graph")
    def get_graph() -> dict:
        return store.payload()

    @router.get("/api/graph/events", summary="SSE stream of revisions")
    async def graph_events() -> StreamingResponse:
        return StreamingResponse(
            hub.event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.get("/api/graph/revision", response_model=RevisionOut, summary="Current graph revision")
    def get_revision() -> dict:
        return {"revision": store.fingerprint()}

    @router.get("/api/graph/stats", response_model=GraphStatsOut, summary="Graph type and connected components")
    def get_stats() -> dict:
        return store.stats()

    @router.get("/api/graph/export", summary="Export the graph")
    def export_graph(
        fmt: Literal["graphml", "gexf", "gml", "json", "csv"] = Query(alias="format"),
    ) -> Response:
        data, media_type, filename = store.export(fmt)
        return Response(
            content=data,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @router.post("/api/graph/import", response_model=GraphPayload, summary="Replace the graph from a file")
    def import_graph(body: GraphImportIn) -> dict:
        if len(body.content) > MAX_IMPORT_CHARS:
            raise HTTPException(status_code=413, detail="File is too large (limit 10 MB)")
        try:
            graph = parse_graph(body.filename, body.content)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return publish(store.replace_graph(graph, convert=body.convert))

    @router.post("/api/graph/nodes", response_model=GraphPayload, summary="Add a node")
    def add_node(body: NodeIn) -> dict:
        return publish(store.add_node(body.id, body.label, body.color, body.hyperedge))

    @router.put("/api/graph/nodes/{node_id}", response_model=GraphPayload, summary="Update a node")
    def update_node(node_id: str, body: NodeUpdate) -> dict:
        payload, changed = store.update_node(node_id, body.label, body.color, body.hyperedge, body.attrs)
        if changed:
            hub.broadcast(payload.get("revision"))
        return payload

    @router.post("/api/graph/hyperedges", response_model=GraphPayload, summary="Create a hyperedge")
    def add_hyperedge(body: HyperedgeIn) -> dict:
        return publish(store.add_hyperedge(body.members, body.id, body.label, body.color, body.weight))

    @router.post("/api/graph/nodes/{node_id}/rename", response_model=GraphPayload, summary="Rename a node ID")
    def rename_node_id(node_id: str, body: RenameIn) -> dict:
        payload, changed = store.rename_node_id(node_id, body.id)
        if changed:
            hub.broadcast(payload.get("revision"))
        return payload

    @router.delete("/api/graph/nodes/{node_id}", response_model=GraphPayload, summary="Delete a node")
    def delete_node(node_id: str) -> dict:
        return publish(store.remove_node(node_id))

    @router.post("/api/graph/nodes/bulk-delete", response_model=GraphPayload, summary="Delete several nodes")
    def bulk_delete_nodes(body: NodeBulkIn) -> dict:
        return publish(store.remove_nodes(body.ids))

    @router.post("/api/graph/nodes/bulk-update", response_model=GraphPayload, summary="Update several nodes in one edit")
    def bulk_update_nodes(body: NodeBulkUpdate) -> dict:
        payload, changed = store.update_nodes(body.ids, body.label, body.color, body.hyperedge, body.attrs)
        if changed:
            hub.broadcast(payload.get("revision"))
        return payload

    @router.post("/api/graph/edges", response_model=GraphPayload, summary="Add an edge")
    def add_edge(body: EdgeIn) -> dict:
        return publish(store.add_edge(body.source, body.target, body.weight, body.attrs, body.key))

    @router.post("/api/graph/edges/bulk", response_model=GraphPayload, summary="Add several edges in one edit")
    def add_edges(body: EdgesBulkIn) -> dict:
        return publish(
            store.add_edges(
                [(edge.source, edge.target, edge.weight, edge.attrs, edge.key) for edge in body.edges]
            )
        )

    @router.post("/api/graph/edges/bulk-delete", response_model=GraphPayload, summary="Delete several edges in one edit")
    def bulk_delete_edges(body: EdgesBulkIn) -> dict:
        return publish(store.remove_edges([(edge.source, edge.target, edge.key) for edge in body.edges]))

    @router.put("/api/graph/edges", response_model=GraphPayload, summary="Update edge attributes")
    def update_edge(body: EdgeUpdate) -> dict:
        payload, changed = store.update_edge(body.source, body.target, body.attrs, body.key)
        if changed:
            hub.broadcast(payload.get("revision"))
        return payload

    @router.post("/api/graph/edges/bulk-update", response_model=GraphPayload, summary="Update several edges in one edit")
    def bulk_update_edges(body: EdgeBulkUpdate) -> dict:
        payload, changed = store.update_edges(
            [(edge.source, edge.target, edge.key) for edge in body.edges], body.attrs
        )
        if changed:
            hub.broadcast(payload.get("revision"))
        return payload

    @router.delete("/api/graph/edges", response_model=GraphPayload, summary="Delete an edge")
    def remove_edge(
        body: EdgeIn | None = None,
        source: str | None = Query(default=None),
        target: str | None = Query(default=None),
        key: str | None = Query(default=None),
    ) -> dict:
        # Support both a JSON body (frontend, tests) and query parameters
        # (proxies, curl, clients without a body on DELETE): ?source=a&target=b&key=0
        src = body.source if body is not None else source
        tgt = body.target if body is not None else target
        edge_key = body.key if body is not None and body.key is not None else key
        if not src or not tgt:
            raise HTTPException(status_code=422, detail="Both source and target are required (in body or query)")
        return publish(store.remove_edge(src, tgt, edge_key))

    @router.post("/api/graph/convert", response_model=GraphPayload, summary="Convert to another graph type")
    def convert_graph(body: ConvertIn) -> dict:
        if body.directed is None and body.multigraph is None:
            raise HTTPException(
                status_code=400, detail="Nothing to convert: specify directed and/or multigraph"
            )
        payload = publish(store.convert_to(body.directed, body.multigraph))
        if app is not None:
            app.state.graph = store.graph
        return payload

    @router.post("/api/graph/shake", response_model=RevisionOut, summary="Shake all clients")
    def shake_clients() -> dict:
        hub.broadcast_shake()
        return {"revision": store.fingerprint()}

    @router.post("/api/graph/undo", response_model=GraphPayload, summary="Undo the last edit")
    def undo() -> dict:
        return publish(store.undo())

    @router.post("/api/graph/redo", response_model=GraphPayload, summary="Redo an undone edit")
    def redo() -> dict:
        return publish(store.redo())

    @router.post("/api/graph/layout", response_model=GraphPayload, summary="Compute a networkx layout")
    def apply_layout(body: LayoutIn) -> dict:
        return publish(store.apply_layout(body.name, body.scale, body.seed, body.nodes, body.dim))

    @router.post("/api/graph/positions", response_model=GraphPayload, summary="Write explicit positions")
    def set_positions(body: PositionsIn) -> dict:
        return publish(store.set_positions(body.positions))

    @router.delete("/api/graph/positions", response_model=GraphPayload, summary="Delete x/y/z positions")
    def clear_positions(body: ClearPositionsIn | None = None) -> dict:
        return publish(store.clear_positions(body.nodes if body is not None else None))

    return router
