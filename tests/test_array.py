"""array(typecode, numbers): the bytes are written at once if all fit, and Python does the rest.  The same in plain Python, in the default mode and in exact mode.

python tests/test_array.py"""
import itertools
import os
import sys
import tempfile
import types
import warnings

os.environ.setdefault("PYTHONMALLOC", "debug")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.simplefilter("ignore", RuntimeWarning)
CODES = "bBhHiIlLqQfd"
FILLS = {"int": ["0", "1", "-1", "127", "128", "255", "256", "32768", "65535", "65536", "4294967295", "9223372036854775807", "-9223372036854775807"], "float": ["0.0", "-0.0", "1.5", "1e300", "0.1"]}
SRC = "from array import array\n"
NAMES = []
for c in CODES:
    for t in "int", "float":
        SRC += f"@native\ndef given_{t}_{c}(x: list[{t}]):\n    return array('{c}', [v for v in x])\n@native\ndef typed_{t}_{c}(x: list[{t}]):\n    y: list[{t}] = [v for v in x]\n    return array('{c}', y)\n"
        for k, v in enumerate(FILLS[t]):
            SRC += f"@native\ndef fill_{t}_{c}_{k}(n: int):\n    return array('{c}', [{v}] * n)\n"
            NAMES.append(f"fill_{t}_{c}_{k}")
SRC += '''
@native
def swapped(n: int):
    return array('B', n * [7])
@native
def written():
    return array('h', [1, 2, 3])
@native
def two(n: int):
    return array('i', [1, 2] * n)
@native
def mixed(n: int):
    return array('d', [1, 2.5] * n)
@native
def flags(n: int):
    return array('b', [True, False] * n)
@native
def words(n: int):
    return array('i', ["a"] * n)
@native
def huge(n: int):
    return array('Q', [18446744073709551615] * n)
@native
def objects(n: object):
    return array('B', [3] * n)
@native
def none():
    return array('i')
@native
def raw(b: bytes):
    return array('H', b)
@native
def star(x: list[int]):
    return array('i', *[x])
@native
def changed(n: int) -> int:
    a = array('B', [0] * n)
    b = array('B', [0] * n)
    for i in range(n):
        a[i] = i % 256
    a.append(9)
    return sum(a) * 1000 + sum(b) + len(a)
'''


class Times:
    def __rmul__(self, x):
        return x * 3


class Odd:
    def __rmul__(self, x):
        return (300, 1)


D = tempfile.TemporaryDirectory()


def load(way):
    m = sys.modules["a_" + way] = types.ModuleType("a_" + way)
    src = f"from __future__ import annotations\n__fastpy_exact__ = {way == 'exact'}\n" + ("native = lambda f: f\n" if way == "python" else "from fastpy import native\n") + SRC
    m.__file__ = os.path.join(D.name, f"a_{way}.py")
    with open(m.__file__, "w") as f:
        f.write(src)
    exec(compile(src, m.__file__, "exec"), m.__dict__)
    return m


def ask(m, name, *a):
    try:
        r = getattr(m, name)(*a)
    except Exception as e:
        return type(e).__name__, str(e)
    return (type(r).__name__, getattr(r, "typecode", None), repr(r))


def main():
    ms, bad, n = {w: load(w) for w in ("python", "default", "exact")}, 0, 0
    calls = [(f, k) for f in NAMES for k in (0, 1, 5, -2)]
    ints = [[], [0], [1, 2, 3], [127, -128], [255, 0], [128], [256], [-1], [32767, -32768], [65535], [65536], [2**31 - 1, -2**31], [2**31], [2**32 - 1], [2**32], [2**63 - 1], [-2**63], [2**53 + 1], list(range(100)), [5] * 40 + [70000]]
    floats = [[], [0.0], [1.5, -2.25, 1e300, 1e-320, -0.0], [float("inf"), float("-inf")], [float("nan")], [0.1] * 33]
    for c, how in itertools.product(CODES, ("given", "typed")):
        calls += [(f"{how}_int_{c}", x) for x in ints] + [(f"{how}_float_{c}", x) for x in floats]
    calls += [(f, k) for f in ("swapped", "two", "mixed", "flags", "words", "huge", "changed", "objects") for k in (0, 1, 7, 300)] + [("objects", x) for x in (True, 2.5, None, "a", Times(), Odd())]
    calls += [("written",), ("none",), ("raw", b"abcd"), ("raw", b"abc"), ("star", [1, 2])]
    for c in calls:
        want = ask(ms["python"], *c)
        for w in "default", "exact":
            n += 1
            for _ in range(2):
                got = ask(ms[w], *c)
                if got != want:
                    bad += 1
                    print(f"FAILED {w} {c[0]}{str(c[1:])[:80]}\n  python {str(want)[:200]}\n  here   {str(got)[:200]}")
                    break
    from fastpy import engine
    for w in "default", "exact":
        fs = engine.Unit.of(ms[w].__dict__).fns
        left = {i.name: str(i.bad)[:150] for i in fs.values() if i.bad}
        if len(fs) < 270 or set(left) - {"star"}:
            bad += 1
            print("FAILED: not compiled in", w, len(fs), dict(list(left.items())[:9]))
    print(f"test_array: {'FAILED' if bad else 'all passed'} ({n} calls)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
