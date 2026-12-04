import networkx as nx


def demo_graph() -> nx.Graph:
    g = nx.Graph()
    g.add_nodes_from(
        [
            ("Obsidian", {"label": "Obsidian", "group": "tool"}),
            ("Vault", {"label": "Vault", "group": "concept"}),
            ("Zettelkasten", {"label": "Zettelkasten", "group": "method"}),
            ("Notes", {"label": "Notes", "group": "concept"}),
            ("Markdown", {"label": "Markdown", "group": "tool"}),
            ("Links", {"label": "Links", "group": "concept"}),
            ("Backlinks", {"label": "Backlinks", "group": "concept"}),
            ("Graph View", {"label": "Graph View", "group": "feature"}),
            ("Physics", {"label": "Physics", "group": "feature"}),
            ("Force Layout", {"label": "Force Layout", "group": "feature"}),
            ("NetworkX", {"label": "NetworkX", "group": "tool"}),
            ("Python", {"label": "Python", "group": "tool"}),
            ("Graph Theory", {"label": "Graph Theory", "group": "concept"}),
            ("Editing", {"label": "Editing", "group": "feature"}),
        ]
    )
    g.add_edges_from(
        [
            ("Obsidian", "Vault"),
            ("Obsidian", "Zettelkasten"),
            ("Obsidian", "Markdown"),
            ("Obsidian", "Graph View"),
            ("Vault", "Notes"),
            ("Zettelkasten", "Notes"),
            ("Notes", "Links"),
            ("Notes", "Backlinks"),
            ("Links", "Backlinks"),
            ("Graph View", "Physics"),
            ("Physics", "Force Layout"),
            ("Force Layout", "NetworkX"),
            ("NetworkX", "Python"),
            ("NetworkX", "Graph Theory"),
            ("Graph Theory", "Physics"),
            ("Editing", "Graph View"),
            ("Editing", "Links"),
        ]
    )
    return g


def demo_hypergraph() -> nx.Graph:
    """Demo graph with hyperedges for testing the Blob/Star modes.

    A hyperedge is a node with hyperedge=True; membership is represented by hub->member edges.
    """
    g = demo_graph()
    g.add_node("team-core", label="Core", hyperedge=True, group="team")
    for m in ("Obsidian", "Notes", "Links", "Graph View", "Editing"):
        g.add_edge("team-core", m)
    g.add_node("team-research", label="Research", hyperedge=True, group="method")
    for m in ("Zettelkasten", "Notes", "Graph Theory", "NetworkX"):
        g.add_edge("team-research", m)
    return g
