"""Popular packages from PyPI doing real work, without annotations: interpreted against compiled.
    PYTHON benchmarks/popular_bench.py          with an interpreter that has them; build first:
    PYTHON -m fastpy.core build -j 4 stdlib rich networkx sqlalchemy fastapi starlette flask werkzeug click h11 packaging sqlparse jedi parso pydantic"""
import json
import math
import subprocess
import sys
import time


def cases():
    import io, random
    import click, h11, jedi, networkx as nx, packaging.version, pandas as pd, pyparsing as pp, sqlparse
    import fastapi, fastapi.testclient, flask, pydantic
    from click.testing import CliRunner
    from rich.console import Console
    from rich.table import Table
    from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table as T, create_engine, func, select
    rng = random.Random(1)
    g = nx.gnm_random_graph(150, 600, seed=1)
    meta = MetaData()
    a = T("a", meta, Column("id", Integer, primary_key=True), Column("n", String))
    b = T("b", meta, Column("id", Integer, primary_key=True), Column("a", ForeignKey("a.id")), Column("v", Integer))
    con = create_engine("sqlite://").connect()
    meta.create_all(con)
    con.execute(a.insert(), [{"n": f"x{i}"} for i in range(50)])
    con.execute(b.insert(), [{"a": i % 50 + 1, "v": i} for i in range(1000)])
    q = lambda k: select(a.c.n, func.sum(b.c.v)).join(b).where(b.c.v > k).group_by(a.c.n).order_by(a.c.n)

    def table():
        t = Table(title="t")
        for c in "abc":
            t.add_column(c)
        for i in range(40):
            t.add_row(str(i), f"[bold]{i * i}[/]", "text " * 4)
        Console(file=io.StringIO(), width=80, force_terminal=True).print(t)

    fl = flask.Flask("x")
    fl.route("/u/<int:n>")(lambda n: flask.jsonify(n=n, sq=n * n))
    fc = fl.test_client()
    fa = fastapi.FastAPI()

    class Item(pydantic.BaseModel):
        name: str
        n: int

    @fa.post("/i/{k}")
    async def item(k: int, it: Item):
        return {"k": k, "it": it}

    tc = fastapi.testclient.TestClient(fa)

    @click.command()
    @click.option("--n", type=int, default=1)
    @click.argument("name")
    def cli(n, name):
        click.echo(name * n)

    def http():
        c, s = h11.Connection(h11.CLIENT), h11.Connection(h11.SERVER)
        s.receive_data(c.send(h11.Request(method="GET", target="/x", headers=[("Host", "a"), *((f"x-{i}", "v") for i in range(20))])))
        return s.next_event()

    num = pp.Word(pp.nums)
    expr = pp.infix_notation(num, [(pp.one_of("* /"), 2, pp.OpAssoc.LEFT), (pp.one_of("+ -"), 2, pp.OpAssoc.LEFT)])
    vs = [f"{rng.randrange(9)}.{rng.randrange(30)}.{rng.randrange(9)}{rng.choice(['', 'rc1', '.post2', '.dev3'])}" for _ in range(300)]
    df = pd.DataFrame({"k": [i % 50 for i in range(2000)], "v": range(2000)})
    sql = "select a, b, sum(c) from t join (select * from u where x in (1,2,3)) v on t.i = v.i where a like 'x%' group by a, b order by 1;" * 3
    return {
        "rich table": table,
        "networkx pagerank": lambda: nx.algorithms.link_analysis.pagerank_alg._pagerank_python(g),
        "networkx dijkstra": lambda: dict(nx.all_pairs_dijkstra_path_length(g)),
        "networkx centrality": lambda: nx.betweenness_centrality(g),
        "sqlalchemy compile": lambda: str(q(5).compile()),
        "sqlalchemy query": lambda: con.execute(q(5)).all(),
        "flask request": lambda: fc.get("/u/7").json,
        "fastapi request": lambda: tc.post("/i/3", json={"name": "x", "n": 4}).json(),
        "click command": lambda: CliRunner().invoke(cli, ["--n", "3", "abc"]).output,
        "h11 request": http,
        "pyparsing": lambda: expr.parse_string("1+2*3-4/5+6*7"),
        "packaging versions": lambda: sorted(map(packaging.version.Version, vs)),
        "sqlparse format": lambda: sqlparse.format(sql, reindent=True, keyword_case="upper"),
        "jedi complete": lambda: len(jedi.Script("import json\njson.lo").complete()),
        "pandas apply": lambda: df.groupby("k").v.apply(lambda s: s.max() - s.min()).sum(),
    }


def one():
    r = {}
    for n, f in cases().items():
        f()
        t = time.perf_counter()
        f()
        k = max(1, int(0.02 / (time.perf_counter() - t)))
        best = 9e9
        end = time.perf_counter() + 1.2
        while time.perf_counter() < end:
            t = time.perf_counter()
            for _ in range(k):
                f()
            best = min(best, (time.perf_counter() - t) / k)
        r[n] = best
    print(json.dumps(r))


if __name__ == "__main__":
    if sys.argv[1:] == ["one"]:
        one()
    else:
        a, b = [json.loads(subprocess.run([sys.executable, *m, __file__, "one"], capture_output=True, text=True, check=True).stdout) for m in ([], ["-m", "fastpy.core", "run"])]
        for n in a:
            print(f"{n:16}{a[n] * 1000:9.2f} ms -> {b[n] * 1000:8.2f} ms  {a[n] / b[n]:.2f}x")
        print(f"geometric mean {math.exp(sum(math.log(a[n] / b[n]) for n in a) / len(a)):.2f}x")
