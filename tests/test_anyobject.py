"""Parameters, variables and fields of type `object`: whatever is allowed on them gives what Python gives.  python tests/test_anyobject.py"""
import gc
import sys

from fastpy.core import driver

OPS = ["not x", "1 if x else 2", "x is y", "x is not None", "f'{x}'", "'%s' % x", "repr(x)", "str(x)", "(x, 1)", "[x]", "x if y is None else y", "bool(x)", "{1: x}", "{1: x}[1]", "[x][0]",
       "[x] == [y]", "x or y", "str(type(x))", "[x].index(y)", "[x, y].count(x)", "(x, 1)[0]", "(x, 1)[1]"]


class Odd:
    def __bool__(self): raise RuntimeError("no truth")
    def __eq__(self, o): return True
    def __hash__(self): return 1
    def __repr__(self): return "Odd"


class Never:
    def __eq__(self, o): raise KeyError("eq")
    __hash__ = None
    def __str__(self): return "never"
    def __repr__(self): return "Never"


VALUES = [None, 0, 1, True, 2**70, 0.0, float("nan"), "", "a", b"", [], [1], (), {}, {1: 2}, int, len, Odd(), Never()]
src = "".join(f"def f{k}(x: object, y: object):\n    z = {o}\n    return z\n" for k, o in enumerate(OPS))
ns = {}
exec(src, ns)
r = driver.load(src)
fast = r[1] if isinstance(r, tuple) else r


def call(f, *a):
    try:
        v = f(*a)
        return type(v).__name__.replace("nlist_O", "list"), repr(v), v is a[0], v is a[1]
    except Exception as e:
        return type(e).__name__, str(e)


bad = n = 0
for k, o in enumerate(OPS):
    f, g = fast[f"f{k}"], ns[f"f{k}"]
    assert f is not g
    for x in VALUES:
        for y in VALUES:
            n += 1
            a, b = call(f, x, y), call(g, x, y)
            if a != b and not (a[0] in ("AttributeError", "TypeError") and a[0] == b[0]):
                bad += 1
                if bad < 20:
                    print(o, repr(x), repr(y), "compiled", a, "Python", b)
del x, y
before = [sys.getrefcount(v) for v in VALUES[-3:]]
for _ in range(50):
    for k in range(len(OPS)):
        for v in VALUES[-3:]:
            call(fast[f"f{k}"], v, v)
del v
gc.collect()
if (after := [sys.getrefcount(v) for v in VALUES[-3:]]) != before:
    bad += 1
    print("reference counts", before, after)
print(f"test_anyobject: {n} calls,", f"{bad} WRONG" if bad else "all equal")
sys.exit(bad > 0)
