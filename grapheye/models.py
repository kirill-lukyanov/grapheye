"""Pydantic models for REST API requests and responses."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class NodeIn(BaseModel):
    id: str = ""
    label: str | None = None
    color: str | None = None
    hyperedge: bool | None = None


class NodeUpdate(BaseModel):
    """Body of PUT /nodes/{id}: only updatable fields, without the ignored id.

    attrs is a patch of arbitrary attributes: a null value removes the key.
    The service fields label/color/hyperedge are set through separate keys.
    """

    label: str | None = None
    color: str | None = None
    hyperedge: bool | None = None
    attrs: dict[str, Any] | None = None


class EdgeUpdate(BaseModel):
    """Body of PUT /api/graph/edges: edge attribute patch (null removes the key)."""

    source: str
    target: str
    key: str | None = None
    attrs: dict[str, Any] | None = None


class HyperedgeIn(BaseModel):
    """Body of POST /hyperedges: atomic hyperedge creation.

    A hyperedge is stored as a special node with hyperedge=True; membership
    is represented by ordinary hub->member edges (bipartite / extra-node).
    """

    id: str = ""
    label: str | None = None
    color: str | None = None
    weight: float | None = None
    members: list[str]


class EdgeIn(BaseModel):
    source: str
    target: str
    key: str | None = None
    weight: float | None = None
    attrs: dict[str, Any] | None = None


class EdgesBulkIn(BaseModel):
    """Body of POST /api/graph/edges/bulk: several edges in one edit."""

    edges: list[EdgeIn] = Field(default_factory=list)


class NodeBulkIn(BaseModel):
    ids: list[str]


class NodeBulkUpdate(BaseModel):
    """Body of POST /api/graph/nodes/bulk-update: same fields as NodeUpdate,
    applied to every listed node in one atomic edit (a single undo step).

    label=None keeps labels; label="" resets all labels (IDs are shown).
    color=None keeps; color="" removes explicit colors.
    hyperedge=None keeps; True/False sets or clears the flag for all.
    attrs is a patch: a None value removes the key from every node that has it.
    """

    ids: list[str]
    label: str | None = None
    color: str | None = None
    hyperedge: bool | None = None
    attrs: dict[str, Any] | None = None


class EdgeRef(BaseModel):
    """Edge selector for bulk operations."""

    source: str
    target: str
    key: str | None = None


class EdgeBulkUpdate(BaseModel):
    """Body of POST /api/graph/edges/bulk-update: attribute patch applied
    to every listed edge in one atomic edit (a single undo step)."""

    edges: list[EdgeRef] = Field(default_factory=list)
    attrs: dict[str, Any] | None = None


class RenameIn(BaseModel):
    """New node ID for POST /api/graph/nodes/{id}/rename."""

    id: str = ""


class LayoutIn(BaseModel):
    """Body of POST /api/graph/layout: compute a networkx layout and write it to x/y/z.

    dim is the dimensionality for layouts with 2D/3D variants (spring,
    kamada_kawai, spectral). Without dim the previous behavior is kept: 3D for
    them and 2D for shell/planar/circular/spiral/random.
    """

    name: str = "spring"
    scale: float | None = None
    seed: int | None = None
    nodes: list[str] | None = None
    dim: int | None = Field(default=None, ge=2, le=3)


class GraphImportIn(BaseModel):
    """Body of POST /api/graph/import: replace the graph from file content."""

    filename: str
    content: str
    convert: bool = False


class ConvertIn(BaseModel):
    """Body of POST /api/graph/convert: convert to another graph type.

    Unspecified flags keep the current type. At least one flag is required.
    """

    directed: bool | None = None
    multigraph: bool | None = None


class PositionsIn(BaseModel):
    """Body of POST /api/graph/positions: explicit positions {id: [x, y] | [x, y, z]}."""

    positions: dict[str, list[float]]


class ClearPositionsIn(BaseModel):
    """Body of DELETE /api/graph/positions: which nodes should lose x/y/z.

    Without nodes (or with null) positions are removed from all nodes.
    """

    nodes: list[str] | None = None


class NodeOut(BaseModel):
    id: str
    label: str
    attrs: dict[str, Any] = Field(default_factory=dict)
    hyper: bool = False
    degree: int


class LinkOut(BaseModel):
    source: str
    target: str
    key: str = ""
    attrs: dict[str, Any] = Field(default_factory=dict)


class StatsOut(BaseModel):
    nodes: int
    edges: int


class ComponentsOut(BaseModel):
    count: int
    largest: int
    sizes: list[int]


class GraphStatsOut(BaseModel):
    revision: str
    nodes: int
    edges: int
    directed: bool
    multigraph: bool
    hyper: bool
    nested: bool
    components: ComponentsOut


class GraphPayload(BaseModel):
    nodes: list[NodeOut]
    links: list[LinkOut]
    stats: StatsOut
    directed: bool
    multigraph: bool = False
    canUndo: bool
    canRedo: bool
    revision: str


class RevisionOut(BaseModel):
    revision: str
