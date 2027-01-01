"""Ordinary lists and dicts that a compiled function gives to methods of its own lists, sets, dicts and strings: machine code does the work, and what was given stays as it was"""
import importlib.util
import os
import sys
import tempfile

os.environ["FASTPY_STRICT"] = "1"
SRC = '''
@native
def union(d: dict[int, int], xs: list[int]) -> list[int]:
    s = {3}.union(d, xs)
    s.update(xs)
    return [HERE, *sorted(s)]
@native
def keys(d: dict[str, list[int]], e: dict[str, str]) -> list[str]:
    s = {"z"}
    s.update(d)
    s.difference_update(e)
    return [str(HERE), *s]
@native
def extend(xs: list[int], ys: list[float]) -> list[float]:
    out = [0.5]
    out.extend(ys)
    k = [1]
    k.extend(xs)
    k.extend(xs)
    return [HERE * 1.0, *out, k[-1] * 1.0, len(k) * 1.0]
@native
def joined(ws: list[str]) -> str:
    return str(HERE) + ", ".join(ws)
@native
def updated(d: dict[str, int], e: dict[str, int]) -> dict[str, int]:
    r = {"here": HERE}
    r.update(d)
    r.update(e)
    return r
@native
def changed(d: dict[int, int], xs: list[int]) -> int:
    d.update({7: 7})
    xs.extend(xs)
    xs.append(len({0}.union(d)))
    return HERE
@native
def readers(xs: list[int], ws: list[str], k: int) -> list[str]:
    a = frozenset(xs)
    b = list(map(abs, xs))
    return [str(HERE + k), str(len(a)), str(sorted(a)), str(b), f"{xs}", f"{ws!r:>40}", "-".join(map(str, xs)), str(bool(xs)), str(sorted(frozenset(ws)))]
@native
def late(xs: list[int], k: int) -> list[int]:
    it = map(abs, xs)
    xs.append(k)
    return [HERE, *it]
@native
def once(s: set[int], t: set[int], n: int) -> int:
    s.symmetric_difference_update(t)
    return n * n + HERE
@native
def holds(m: list[list[int]], k: int) -> int:
    out: list[list[int]] = []
    out.extend(m)
    out[0].append(k)
    return len(out)
@native
def holds_dict(d: dict[str, list[int]], k: int) -> int:
    r: dict[str, list[int]] = {}
    r.update(d)
    r["a"].append(k)
    return len(r)
'''
CALLS = lambda EXACT: [("union", ({5: 1, 70: 2, 6: 3}, [9, 8, 70])), ("union", ({}, [])), ("keys", ({"a": [1], "b": [2], "c": []}, {"a": "", "x": ""})), ("extend", ([4, 5], [1.5, 2.5])), ("joined", (["a", "bc", "é"],)), ("readers", ([-5, 7, 7, 70, -1], ["b", "a", "b"], 9)), ("late", ([-1, 2], -3)),
         ("joined", ([],)),
         ("once", ({1, 2}, {2, 3}, 5)), *([("once", ({1, 2}, {2, 3}, 2**40))] if EXACT else []),
         ("updated", ({"a": 1, "b": 2}, {"b": 3, "c": 4})), ("changed", ({1: 2}, [3, 4])), ("holds", ([[1], [2]], 5)), ("holds_dict", ({"a": [1], "b": []}, 5))]
DEEP = {"holds", "holds_dict", "late"}               # an inner list goes into another one, or what reads a list lives on: these are still for Python


def load(exact):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(f"__fastpy_exact__ = {exact}\nimport sys\nfrom fastpy import native\nHERE = 1\n{SRC}")
    spec = importlib.util.spec_from_file_location(f"looks{exact}", f.name)
    spec.loader.exec_module(m := importlib.util.module_from_spec(spec))
    return m


failed = 0
exec(SRC.replace("@native", ""), plain := {"HERE": 1})
import fastpy.bridge as bridge  # noqa: E402
from fastpy import engine  # noqa: E402
go, ran = bridge.Bridge.go, set()


def watched(self, info, f, full):
    if f is not info.fn:
        ran.add(info.name)
    return go(self, info, f, full)


bridge.Bridge.go = watched
for exact in False, True:
    m = load(exact)
    ran.clear()
    for name, args in CALLS(exact):
        for _ in range(3):
            a, b = eval(repr(args)), eval(repr(args))
            x, y = getattr(m, name)(*a), plain[name](*b)
            if (list(x.items()) if hasattr(x, "items") else list(x) if hasattr(x, "append") else x) != (list(y.items()) if hasattr(y, "items") else y) or a != b:
                failed += 1
                print(f"FAILED {name} exact={exact}: {x}, {a} instead of {y}, {b}")
    if missing := {n for n, _ in CALLS(exact)} - DEEP - {n.rpartition(".")[2] for n in ran} - {i.name for i in engine.Unit.of(vars(m)).core.values() if i.bridge is None}:      # (without a bridge: called as they are)
        failed += 1
        print(f"FAILED: Python ran {missing} exact={exact}")
print("test_bridge_looks:", "FAILED" if failed else "ok")
sys.exit(failed > 0)
