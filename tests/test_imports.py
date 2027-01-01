"""`import` inside of functions, in the default and the exact mode, against Python.  python tests/test_imports.py"""
import os
import subprocess
import sys
import tempfile

HEAD = "from __future__ import annotations\nfrom fastpy import native\nimport sys, builtins\n"
BODY = '''
import textwrap
@native
def one(x: object) -> object:
    import json
    return json.dumps(x)
@native
def dotted(p: object) -> object:
    import os.path
    import xml.dom.minidom as md, os.path as q
    return os.path.basename(p), q.basename(p), md.__name__, os.__name__
@native
def names(x: object) -> object:
    from collections import OrderedDict, deque as dq
    from os import path                       # (a module below the module)
    return list(dq(x, 2)), OrderedDict, path.sep
@native
def hidden(s: str) -> object:                 # hides the one of the module
    before = 1
    if s == "x":
        import textwrap
    return textwrap.indent(s, "-")
@native
def optional(n: int) -> int:
    t = 0
    for i in range(n):
        try:
            import no_such_module_at_all as m
            t += m.x
        except ImportError as e:
            t += len(str(e))
        try:
            from json import nothing_like_it
        except ImportError:
            t += 1000
    return t
@native
def big(n: int) -> int:                       # Python goes on after the import
    import math
    from operator import add
    t = 1
    for i in range(n):
        t = t * 3
        if i == n - 1:
            t = add(t, math.floor(2.5))
    return t
@native
def rel(x: int) -> object:
    from . import nothing
    return nothing
@native
def gen(n: int) -> object:
    from itertools import count
    for i in count(n):
        if i > n + 3: return
        yield i
@native
class C:
    a: int
    def __init__(self, a: int) -> None: self.a = a
    def m(self) -> object:
        import string
        return string.digits[self.a]
def text(f, *a):
    try:
        r = f(*a)
        return r if type(r) in (int, str, tuple, list) else list(r)
    except Exception as e: return type(e).__name__, str(e), [t.tb_lineno for t in tbs(e.__traceback__)][-1:]
def tbs(t):
    while t:
        if t.tb_frame.f_code.co_filename == __file__: yield t
        t = t.tb_next
def main():
    print(one([1, {"a": 2}]), dotted("/a/b.c"), names("abc"), text(hidden, "x"), text(hidden, "y"), optional(2), text(big, 60), text(big, 5), text(rel, 1), text(gen, 4), C(3).m())
    calls = []
    old = builtins.__import__
    def mine(*a, **k):
        calls.append((a[0], a[1] is globals(), a[3:], k)); return old(*a, **k)
    builtins.__import__ = mine
    try: one(1), dotted("/x/y"), names("ab")
    finally: builtins.__import__ = old
    print([(a, b, c) for a, b, c, _ in calls if a in ("json", "os.path", "xml.dom.minidom", "collections", "os") and b])
    for _ in range(3): gone = sys.modules.pop("json"); one(2); print(sys.modules["json"] is gone)
    r = [sys.getrefcount(sys.modules[m]) for m in ("json", "os", "collections")]
    for _ in range(100): one(1), names("a"), dotted("/a")
    print([abs(a - b) < 5 for a, b in zip(r, [sys.getrefcount(sys.modules[m]) for m in ("json", "os", "collections")])])
main()
'''


def main():
    root, bad, answers = os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 0, {}
    with tempfile.TemporaryDirectory() as d:
        for name, head in (("python", HEAD.replace("import native", "native_off").replace("from fastpy native_off", "native = lambda f: f")), ("default", HEAD), ("exact", HEAD + "__fastpy_exact__ = True\n")):
            p = f"{d}/prog.py"
            with open(p, "w") as f:
                f.write(head + "\n" * (4 - head.count("\n")) + BODY + ("" if name == "python" else '''
from fastpy import engine
u = engine.Unit.of(globals())
print("compiled", sorted(getattr(f, "__qualname__", "?") for f in u.core), file=sys.stderr)
'''))
            r = subprocess.run([sys.executable, p], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": root + ":" + os.environ.get("PYTHONPATH", "")}, timeout=200)
            answers[name] = r.stdout if name != "default" else r.stdout.replace("('OverflowError', 'value does not fit the native int type', [50])", str(3**60 + 2))        # (what that mode is allowed to do)
            if r.returncode or answers[name] != answers["python"] or name != "python" and r.stderr.count("'") < 18:
                bad += 1
                print(f"{name}: exit {r.returncode}\n{r.stdout}\n{r.stderr[-1500:]}\npython:\n{answers['python']}")
    print("test_imports: all passed" if not bad else "test_imports: FAILED")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
