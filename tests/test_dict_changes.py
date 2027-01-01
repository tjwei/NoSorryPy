"""A loop over a dict that takes out keys and puts in others: Python goes on for as many items as there were at first, and then says that the keys have changed.  The same items have to come, and the
same exception, with the GIL and without.   python tests/test_dict_changes.py"""
import importlib.util
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = """
@native
def ss(n: int, m: int) -> list[str]:
    d: dict[str, str] = {}
    for i in range(n): d[str(i)] = ""
    out: list[str] = []
    for k in d:
        out.append(k)
        if len(out) % m == 0 and len(out) < 300:
            del d[k]
            d["x" + k] = ""
    return out
@native
def si(n: int, m: int) -> list[str]:
    d: dict[str, int] = {}
    for i in range(n): d[str(i)] = 1
    out: list[str] = []
    for k in d:
        out.append(k)
        if len(out) % m == 0 and len(out) < 300:
            del d[k]
            d["x" + k] = 1
    return out
@native
def ii(n: int, m: int) -> list[int]:
    d: dict[int, int] = {}
    for i in range(n): d[i] = 1
    out: list[int] = []
    for k in d:
        out.append(k)
        if len(out) % m == 0 and len(out) < 300:
            del d[k]
            d[k + 1000] = 1
    return out
@native
def il(n: int, m: int) -> list[int]:
    d: dict[int, list[int]] = {}
    for i in range(n): d[i] = [1]
    out: list[int] = []
    for k, v in d.items():
        out.append(k)
        if len(out) % m == 0 and len(out) < 300:
            del d[k]
            d[k + 1000] = [2]
    return out
@native
def given(d: dict[str, int], m: int) -> list[str]:
    out: list[str] = []
    for k, v in d.items():
        out.append(k)
        if len(out) % m == 0 and len(out) < 300:
            del d[k]
            d["y" + k] = v
    return out
"""


def outcome(f, *a):
    try:
        return list(f(*a))
    except RuntimeError as e:
        return repr(e)


def main():
    plain, bad, calls, raised = {}, 0, 0, 0
    exec(SRC.replace("@native", ""), plain)
    with open(path := os.path.join(tempfile.mkdtemp(), "changes.py"), "w") as f:
        f.write("from fastpy import native\n" + SRC)
    spec = importlib.util.spec_from_file_location("dict_changes", path)
    spec.loader.exec_module(m := importlib.util.module_from_spec(spec))
    from fastpy.core.runtime import runtime
    for name in "ss", "si", "ii", "il", "given":
        for n in range(60):
            for q in 1, 2, 3, 5, 100:
                make = (lambda: {str(i): i for i in range(n)}) if name == "given" else lambda: n
                x, y = make(), make()
                want, got = outcome(plain[name], x, q), outcome(getattr(m, name), y, q)
                calls += 1
                raised += type(want) is str
                if got != want or repr(x) != repr(y):
                    bad += 1
                    if bad < 9:
                        print(f"FAILED {name}({n}, {q}): {got} instead of {want}")
    free = os.environ.get("FASTPY_FREE")
    if not bad and raised < 500 or free == "always" and runtime().gil_count() < 1000:
        bad += 1
        print("FAILED: it has not tested enough", raised, runtime().gil_count())
    print(f"test_dict_changes: {'FAILED' if bad else 'ok'}, {calls} calls, {raised} raised, FASTPY_FREE={free}")
    return bad


if __name__ == "__main__":
    r = main()
    if "FASTPY_FREE" not in os.environ:
        r += subprocess.run([sys.executable, __file__], env={**os.environ, "FASTPY_FREE": "always"}).returncode
    sys.exit(bool(r))
