"""Tuples in variables, taken apart (core/apart.py), where some come from another function: values and reference counts as in Python"""
from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy import native
__fastpy_exact__ = True
T = "tuple[object, float | None, object] | None"
@native
def f0(n: int, x: float, o: object) -> tuple[object, float | None, object] | None:
    if n < 0:
        return None
    t: float | None = x
    return (o, t, o)
def make(tail, ret):
    return f'''@native
def f(n: int, x: float, o: object) -> {ret}:
    a: {T} = None
    b: {T} = (o, x, None)
    c: {T} = None
    try:
        c, b = a, c
    except (TypeError, ValueError):
        a = a
    a = f0(n - 1, x + 1.0, o)
    b, c = a, b
{tail}
'''
tails = {"none": ("    return None", "object"), "second": ("    return -1.0 if b is None else 7.0", "float"), "item": ("    if b is None:\n        return None\n    return b[0]", "object"), "whole": ("    return b", T)}
def main():
    import tempfile
    import types
    from fastpy import engine
    base, bad = open(__file__).read().split("def make(")[0], 0
    with tempfile.TemporaryDirectory() as d:
        for k, (t, r) in tails.items():
            p, src, res = os.path.join(d, f"apx_{k}.py"), base.replace("__file__", repr(__file__)) + make(t, r), []
            with open(p, "w") as f:
                f.write(src)
            for native_ in True, False:
                m = types.ModuleType(f"apx_{k}{native_}")
                m.__file__ = p
                sys.modules[m.__name__] = m
                exec(compile(src if native_ else src.replace("@native", ""), p, "exec"), m.__dict__)
                o = object()
                before, v = sys.getrefcount(o), [m.f(3, 1.0, o), m.f(0, 1.0, o)]
                s = repr(v).replace(hex(id(o)), "O")
                del v
                res.append((s, sys.getrefcount(o) - before))
                if native_ and any(i.bad for i in engine.Unit.of(m.__dict__).fns.values()):
                    bad += 1
                    print(k, "was not compiled")
            if res[0] != res[1]:
                bad += 1
                print(f"{k}: compiled {res[0]}, Python {res[1]}")
    print(f"test_apart: {'FAILED' if bad else 'all passed'}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
