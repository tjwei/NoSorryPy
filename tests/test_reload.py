"""The file of a module is changed: what is compiled must still be what the module says that is in use (fastpy/engine.py, _source_of)"""
import importlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True
TEXT = """from fastpy import native
{more}
@native
def f(n: int) -> int:
    s = 0
    for i in range(n):
        s += {k}
    return s

@native
def g(n: int) -> int:
    return n + {k}

@native
class A:
    x: int
    def __init__(self, x: int):
        self.x = x
    def add(self) -> int:
        return self.x + {k}
"""


def main():
    from fastpy.engine import Unit
    n = 0

    def same(got, want, what):
        nonlocal n
        n += 1
        assert got == want, f"{what}: {got}, not {want}"
    with tempfile.TemporaryDirectory() as d:
        sys.path.insert(0, d)

        def write(k, more=""):
            with open(os.path.join(d, "reload_me.py"), "w") as f:
                f.write(TEXT.format(k=k, more=more))
        for exact in "", "__fastpy_exact__ = True":
            write(1, exact)
            import reload_me as m
            importlib.reload(m)
            same((m.f(5), m.A(3).add()), (5, 4), "first")
            old = m.g                                # not compiled yet
            write(2, exact)
            same(old(1), 2, "changed before the first call")
            importlib.reload(m)
            same((m.f(5), old(1), m.g(1), m.A(3).add()), (10, 2, 3, 5), "loaded again")
            write(3, exact + "\n# other lines\n")
            importlib.reload(m)
            f = m.f
            same(f(5), 15, "other lines")
            write(4, exact + "\n# other lines\n")
            for u in list(Unit.units.values()):
                u.invalidate()
            same((f(5), m.g(1), m.A(3).add()), (15, 4, 6), "compiled again after a change")
        text = "from fastpy import native\n@native\ndef get(x: object) -> int:\n    match x:\n        case [y]:\n            return f(y)\n    return 0\nLOG = []\ndef f(x):\n    LOG.append(x)\n    return x\n"
        two = []
        for name in "same_one", "same_two":          # two modules with the same text have variables of their own
            with open(os.path.join(d, name + ".py"), "w") as f:
                f.write(text)
            two.append(importlib.import_module(name))
        two[0].get([1]), two[1].get([2]), two[0].get([3])
        same([m.LOG for m in two], [[1, 3], [2]], "two modules with the same text")
        sys.path.remove(d)
    print(f"test_reload: {n} checks ok")


if __name__ == "__main__":
    main()
