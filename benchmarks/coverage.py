"""Which functions of ordinary Python can `exact` compile when every parameter is just an object, and what stops the others?
It is a measure of the syntax, not of speed: without other types a function gains little.

    python benchmarks/coverage.py [modules]      (default: a sample of the standard library)"""
import ast
import collections
import contextlib
import copy
import importlib
import io
import os
import re
import sys
import time
import types
import warnings

sys.path.insert(0, __file__.rsplit("/", 2)[0])
from fastpy.core import driver

SAMPLE = """argparse ast base64 bisect calendar cmd code codecs colorsys configparser contextlib copy csv dataclasses difflib dis
email.message email.header email.utils enum filecmp fileinput fnmatch fractions functools getopt gettext glob gzip hashlib heapq hmac html.parser http.client http.cookies imaplib inspect ipaddress
json.decoder json.encoder linecache locale logging mailbox mimetypes numbers operator optparse os pathlib pickle pickletools platform plistlib poplib posixpath pprint profile pstats queue
quopri random re reprlib sched selectors shelve shlex shutil smtplib socket socketserver statistics string subprocess symtable tarfile tempfile textwrap threading timeit tokenize trace traceback
types typing unittest.case unittest.mock urllib.parse urllib.request uuid warnings wave weakref xml.dom.minidom xml.etree.ElementTree zipfile""".split()
only = collections.Counter()
DETAIL = os.environ.get("DETAIL")


def functions(tree):
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield n.name, n
        elif isinstance(n, ast.ClassDef):
            for f in n.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield f"{n.name}.{f.name}", f


def plain(f):
    f = copy.deepcopy(f)
    a = f.args
    a.args, a.posonlyargs = a.posonlyargs + a.args, []      # (that their names cannot be used by a caller is a matter of the entry only)
    for x in a.args + a.kwonlyargs:
        x.annotation = ast.Name("object", ast.Load())
    for x in (a.vararg, a.kwarg):
        if x:
            x.annotation = None
    f.returns, f.decorator_list = None, []
    return f


def reasons(q, f, body, values):
    if isinstance(f, ast.AsyncFunctionDef):
        return ["async def"]
    g, name, methods = plain(f), q, None
    if "." in q:                                     # a method of an ordinary class
        name = q.replace(".", "-") + "-1"
        methods = {name: (g, q, {"__class__": types.CellType(object)} if any(isinstance(n, ast.Name) and n.id in ("super", "__class__") for n in ast.walk(g)) else {})}
        t = ast.Module(list(body), [])
    else:
        t = ast.Module([g if s is f else s for s in body], [])
    ast.fix_missing_locations(g)
    try:
        funcs, diags, _ = driver.build(t, "x.py", optimize=False, soft=True, exact=True, values=values, chosen={name}, classes=set(), methods=methods)
    except Exception as e:
        return [f"CRASH {type(e).__name__}: {str(e)[:60]}"]
    return [] if funcs is not None else [d.message if DETAIL else re.sub(r"line \d+: ", "", re.sub(r"'[^']*'", "'…'", d.message)) for d in diags if d.severity == "error"] or ["?"]


def main(names):
    total = done = 0
    why, first, t = collections.Counter(), {}, time.time()
    for name in names:
        with contextlib.redirect_stdout(io.StringIO()):
            m = importlib.import_module(name)
        tree, n, k = ast.parse(open(m.__file__).read()), 0, 0
        for q, f in functions(tree):
            r = set(reasons(q, f, tree.body, m.__dict__))
            n, k = n + 1, k + (not r)
            for x in r:
                why[x] += 1
                first.setdefault(x, []).append(f"{name}.{q}")
            if len(r) == 1:
                only[min(r)] += 1
        total, done = total + n, done + k
        if len(names) < 9:
            print(f"{name}: {k} of {n}")
    print(f"{done} of {total} functions ({100 * done / total:.1f}%), {time.time() - t:.0f} s\n\nfunctions  the only reason")
    for x, c in why.most_common(400 if DETAIL else 60):
        print(f"{c:6} {only[x]:6}   {x[:130]}   ({', '.join(first[x][:2])})")


if __name__ == "__main__":
    warnings.simplefilter("ignore")
    main(sys.argv[1:] or SAMPLE)
