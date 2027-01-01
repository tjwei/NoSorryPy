"""networkx algorithms, printed with rich."""
import networkx as nx
from rich.console import Console
from rich.markdown import Markdown
from rich.progress import track
from rich.syntax import Syntax
from rich.table import Table
from rich.tree import Tree

g = nx.gnm_random_graph(400, 1600, seed=3)
for i, (a, b) in enumerate(g.edges):
    g[a][b]["weight"] = i * 7919 % 101 + 1
c = Console(width=100, force_terminal=True, color_system="truecolor", legacy_windows=False)
t = Table(title="graph 圖")
for h in "algorithm", "result":
    t.add_column(h, style="cyan" if h == "result" else None)
pr = nx.pagerank(g)
rows = {
    "pagerank": ", ".join(f"{n}:{v:.6f}" for n, v in sorted(pr.items(), key=lambda x: (-x[1], x[0]))[:5]),
    "dijkstra": sum(nx.single_source_dijkstra_path_length(g, 0).values()),
    "betweenness": f"{sum(nx.betweenness_centrality(g, k=60, seed=1).values()):.9f}",
    "spanning tree": sum(d["weight"] for *_, d in nx.minimum_spanning_edges(g, data=True)),
    "clustering": f"{nx.average_clustering(g):.9f}",
    "triangles": sum(nx.triangles(g).values()),
    "communities": [len(x) for x in nx.community.greedy_modularity_communities(g)],
    "max flow": nx.maximum_flow_value(nx.DiGraph(g), 0, 399, capacity="weight"),
    "coloring": max(nx.greedy_color(g).values()),
    "matching": len(nx.max_weight_matching(nx.path_graph(60))),
    "isomorphic": nx.is_isomorphic(nx.petersen_graph(), nx.generalized_petersen_graph(5, 2)),
}
for k, v in rows.items():
    t.add_row(k, str(v))
c.print(t)
c.print(Markdown("# Title\n\n* one **bold**\n* two `code`\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n> quote"))
c.print(Syntax("def f(x: int) -> str:\n    return f'{x!r:>10}'  # comment", "python", line_numbers=True))
tree = Tree("root")
for n, ch in nx.bfs_successors(nx.balanced_tree(2, 3), 0):
    tree.add(f"[bold]{n}[/] -> {ch}")
c.print(tree, {"a": [1, 2, {"b": None}], "c": (1.5, "x")})
print(sum(track(range(10), console=Console(quiet=True))))
