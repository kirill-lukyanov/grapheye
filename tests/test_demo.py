import networkx as nx

from grapheye.demo import demo_graph


def test_demo_graph_shape():
    g = demo_graph()
    assert g.number_of_nodes() == 14
    assert g.number_of_edges() == 17


def test_demo_graph_attributes():
    g = demo_graph()
    assert all(g.nodes[n].get("label") for n in g.nodes)
    assert all(g.nodes[n].get("group") for n in g.nodes)


def test_demo_graph_is_connected():
    assert nx.is_connected(demo_graph())


def test_demo_graph_no_self_loops():
    g = demo_graph()
    assert all(u != v for u, v in g.edges)
