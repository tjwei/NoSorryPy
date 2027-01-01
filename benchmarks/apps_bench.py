"""Real libraries doing real work, without annotations: interpreted against compiled.
    python3 benchmarks/apps_bench.py            compares both (build first: python3 -m fastpy.core build -j 4 stdlib ...)"""
import json
import math
import subprocess
import sys
import time


def cases():
    import argparse, ast, difflib, html.parser, inspect, json.decoder, json.scanner, json.encoder, pickle, random, textwrap, tokenize, io, xml.dom.minidom, configparser, csv, statistics, fractions
    import bs4, html5lib, jinja2, markdown, mpmath, yaml
    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import PythonLexer
    from yt_dlp import jsinterp, aes
    text = inspect.getsource(textwrap)
    md = "# T\n\nSome *text* with `code` and [link](x).\n\n* a\n* b\n\n    block\n\n" * 40
    tpl = jinja2.Template("<table>{% for r in rows %}<tr>{% for c in r %}<td>{{ c|e }}</td>{% endfor %}</tr>{% endfor %}</table>")
    page = tpl.render(rows=[["<a>", i, i * 2] for i in range(60)])
    data = {"a": [{"b": i, "c": [str(i), None, 1.5]} for i in range(150)]}
    ym, js = yaml.dump(data), json.dumps(data)
    scan = json.JSONDecoder()
    scan.parse_string, scan.parse_object = json.decoder.py_scanstring, json.decoder.JSONObject
    scan.scan_once = json.scanner.py_make_scanner(scan)
    tree = ast.parse(text)
    blk = list(range(256))
    return {
        "markdown": lambda: markdown.markdown(md),
        "jinja2 compile": lambda: jinja2.Environment().compile("{% for r in rows %}{{ r.a|upper }}{% if r.b %}x{% endif %}{% endfor %}" * 8),
        "pygments": lambda: highlight(text, PythonLexer(), HtmlFormatter()),
        "html5lib": lambda: html5lib.parse(page),
        "bs4": lambda: str(bs4.BeautifulSoup(page, "html.parser")),
        "yaml load": lambda: yaml.load(ym, yaml.SafeLoader),
        "json (pure)": lambda: scan.decode(js),
        "tokenize": lambda: list(tokenize.generate_tokens(io.StringIO(text).readline)),
        "ast.unparse": lambda: ast.unparse(tree),
        "difflib": lambda: list(difflib.unified_diff(text.splitlines()[:150], text.upper().splitlines()[:75] + text.splitlines()[60:150])),
        "pickle (pure)": lambda: pickle._loads(pickle._dumps(data)),
        "mpmath": lambda: mpmath.quad(mpmath.sin, [0, 1]),
        "fractions": lambda: sum(fractions.Fraction(1, i) for i in range(1, 300)),
        "statistics": lambda: statistics.stdev([i * 0.5 for i in range(3000)]),
        "js interpreter": lambda: jsinterp.JSInterpreter("function f(n){var t=0;for(var i=0;i<n;i++){t=(t*31+i)%1000003}return t}").call_function("f", 60),
        "aes": lambda: aes.aes_cbc_decrypt(blk, blk[:16], blk[:16]),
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
