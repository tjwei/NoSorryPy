"""The same file loaded several times: each module has variables of its own, though the source, and what the compiler knows of it, is shared.

python tests/test_twins.py"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = '''\
from fastpy import native
__fastpy_exact__ = True
_node = None
NAME = 'none'
@native
def getnode(k):
    global _node
    if _node is not None:
        return _node
    _node = k
    if _node is not None:
        return _node, NAME
    assert False, _node
@native
def add(k):
    global _node
    _node = _node + k
    return _node
'''
USE = '''\
a=load("a"); b=load("b")
print(a.getnode(1),a._node,b._node); print(b.getnode(2),a._node,b._node)
a._node=None; print(a.getnode(3),a._node,b._node); print(a.add(5),b.add(6),a._node,b._node)
c=load("c"); print(c.getnode(9),c.add(1),a._node,b._node,c._node); b._node=None; print(b.getnode(8),b.add(1), a.add(1))
'''


def play(path):
    def load(name):
        s = importlib.util.spec_from_file_location("twin", path)
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        m.NAME = name
        return m
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(USE, {"load": load})
    return out.getvalue()


def main():
    got = {}
    with tempfile.TemporaryDirectory() as d:
        for way, text in ("python", SRC.replace("from fastpy import native", "native = lambda f: f")), ("exact", SRC), ("default", SRC.replace("__fastpy_exact__ = True\n", "")):
            path = os.path.join(d, f"{way}.py")
            with open(path, "w") as f:
                f.write(text)
            got[way] = play(path)
        from fastpy import engine
        n = sum(len(u.core) for u in engine.Unit.units.values() if u.exact)
    bad = [w for w in got if got[w] != got["python"]] + ["not compiled"] * (n != 6)
    for w in bad:
        print("FAILED", w, got["python"], got.get(w))
    print(f"test_twins: {'FAILED' if bad else 'all passed'} ({n} functions compiled)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
