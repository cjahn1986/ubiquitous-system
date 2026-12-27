"""Phase 3: graph exports and the bridge to the repo's scripts/patterns.py and scripts/analogy.py."""
import json
import xml.etree.ElementTree as ET

import pytest

from synoptic import bridge, fixtures, gateway


@pytest.fixture
def web(conn, src):
    st = fixtures.build_study(conn, src, actor="tester")
    w = fixtures.add_entity_web(conn, src, actor="tester")
    return st, w


def label_of(g, name):
    return next(n for n, a in g.nodes.items() if a["label"] == name)


def test_entity_graph_counts(conn, web):
    g = bridge.build_graph(conn, "entities")
    exp = fixtures.WEB_EXPECTED
    assert len(g.nodes) == exp["nodes"] and len(g.edges) == exp["edges"]
    assert [g.nodes[n]["label"] for n in g.isolated] == exp["isolated"]
    m = label_of(g, "Mandrake")
    neigh = {g.nodes[v if u == m else u]["label"] for u, v in g.edges if m in (u, v)}
    assert neigh == exp["mandrake_neighbours"]


def test_question_scope_and_other_graphs(conn, web):
    st, _ = web
    q = st["question"]
    ents = bridge.build_graph(conn, "entities", q)
    assert [a["label"] for a in ents.nodes.values()] == ["Mandrake"] and not ents.edges
    claims = bridge.build_graph(conn, "claims", q)
    assert len(claims.nodes) == 5 and len(claims.edges) == 3
    srcs = bridge.build_graph(conn, "sources", q)
    led, pha = f"D{st['docs']['ledger']}", f"D{st['docs']['pharmacology']}"
    assert set(srcs.nodes) == {led, pha, f"D{st['docs']['note']}"}
    assert srcs.edges == {(led, pha): {"weight": 2, "supports": 1, "contradicts": 1, "qualifies": 0, "duplicates": 0}}
    with pytest.raises(gateway.GatewayError, match="no question"):
        bridge.build_graph(conn, "entities", 99)
    with pytest.raises(gateway.GatewayError):
        bridge.build_graph(conn, "words")


def test_edgelist_format_is_what_patterns_py_reads(conn, web):
    g = bridge.build_graph(conn, "entities")
    text = bridge.render(g, "edgelist")
    legend = {l.split(" = ")[0][2:] for l in text.splitlines() if l.startswith("# E")}
    assert legend == set(g.nodes)
    edges = [l.split() for l in text.splitlines() if l and not l.startswith("#")]
    assert len(edges) == len(g.edges)
    for u, v, w in edges:
        assert u in legend and v in legend and int(w) >= 1
    assert "# E1 = Mandrake (organism)" in text


def test_json_and_graphml_parse(conn, web):
    g = bridge.build_graph(conn, "claims")
    data = json.loads(bridge.render(g, "json"))
    assert len(data["nodes"]) == len(g.nodes) and len(data["links"]) == len(g.edges)
    nx = pytest.importorskip("networkx")
    try:
        G = nx.node_link_graph(data, edges="links")  # networkx >= 3.4
    except TypeError:
        G = nx.node_link_graph(data)  # older networkx reads "links" by default
    assert G.number_of_nodes() == len(g.nodes) and G.number_of_edges() == len(g.edges)
    root = ET.fromstring(bridge.render(g, "graphml"))
    ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
    assert len(root.findall(".//g:node", ns)) == len(g.nodes)
    assert len(root.findall(".//g:edge", ns)) == len(g.edges)
    with pytest.raises(gateway.GatewayError):
        bridge.render(g, "dot")


def test_analogy_spec_uses_non_neighbours_and_labels_proxies(conn, web):
    spec = bridge.analogy_spec(conn, "Mandrake")
    assert {c["name"] for c in spec["candidates"]} == fixtures.WEB_EXPECTED["analogy_candidates"]
    assert spec["_synoptic"]["excluded_neighbours"] == 4
    assert "NOT an OpenAlex score" in spec["_synoptic"]["proxies"]
    assert all(0 <= c["oa_score"] <= 1 and c["oa_level"] in (1, 3) for c in spec["candidates"])
    poppy = next(c for c in spec["candidates"] if c["name"] == "Poppy")
    assert poppy["oa_level"] == 1 and poppy["sources"] == 1  # same type (organism), one document
    both = bridge.analogy_spec(conn, "1", include_neighbours=True, prop="sleep without pain")
    assert len(both["candidates"]) == 8 and both["prop"] == "sleep without pain"
    with pytest.raises(gateway.GatewayError, match="no entity"):
        bridge.analogy_spec(conn, "Unicorn")


def _run_or_skip(fn, *a, **k):
    try:
        return fn(*a, **k)
    except bridge.BridgeUnavailable as e:
        pytest.skip(str(e))


def test_patterns_network_runs_with_caution(conn, web):
    out = _run_or_skip(bridge.run_patterns, conn, "network")
    assert "CAUTION: only 8 nodes" in out and "VERDICT" in out


def test_patterns_powerlaw_runs_with_caution(conn, web):
    out = _run_or_skip(bridge.run_patterns, conn, "powerlaw")
    assert "CAUTION: only 8 degree values" in out and "VERDICT" in out


def test_analogy_runs(conn, web):
    out = _run_or_skip(bridge.run_analogy, bridge.analogy_spec(conn, "Mandrake"))
    assert "Theodoric" in out and "NOT true" in out and "Proxies:" in out


def test_empty_graph_needs_no_script(conn, web):
    st, _ = web
    out = bridge.run_patterns(conn, "network", of="entities", question=st["question"])
    assert "no edges" in out


def test_missing_scripts_are_reported(conn, web, tmp_path, monkeypatch):
    monkeypatch.setenv("SYNOPTIC_SCRIPTS", str(tmp_path / "nowhere"))
    with pytest.raises(bridge.BridgeUnavailable, match="SYNOPTIC_SCRIPTS"):
        bridge.run_patterns(conn, "network")


def test_script_failure_is_a_bridge_error(conn, web, tmp_path, monkeypatch):
    (tmp_path / "patterns.py").write_text("import sys\nsys.exit('boom')\n")
    monkeypatch.setenv("SYNOPTIC_SCRIPTS", str(tmp_path))
    with pytest.raises(bridge.BridgeError, match="boom"):
        bridge.run_patterns(conn, "network")
    (tmp_path / "patterns.py").write_text("import networkx_that_does_not_exist\n")
    with pytest.raises(bridge.BridgeUnavailable, match="pip install"):
        bridge.run_patterns(conn, "network")
