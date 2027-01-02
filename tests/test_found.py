"""Mistakes that random programs have found, each as the smallest program that shows it: with both compilers, and as Python does it.
python tests/test_found.py"""
import os
import subprocess
import sys

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = {
    "abs(-2**63) goes into a list after something has been changed": ('''__fastpy_exact__ = True
@native
def f(a: list[int], n: int):
    a[0] = 7
    ys = [3] * 3
    ys[1] = abs(n - 1)
    ys.append(abs(n - 1))
    return ys, a
''', "f([1, 2], 1 - 2**63), f([1, 2], -4)"),
    "the lists in a new dict": ('''@native
def f(n: int):
    d: dict[str, list[int]] = {"a": [n], "b": [1, 2] * 2, "c": [x for x in range(n)], "d": []}
    e: dict[str, list[int]] = {str(k): [k, n] for k in range(3)}
    g: dict[str, dict[str, int]] = {"a": {"x": n}, "e": {}}
    for v in d.values():
        n += len(v)
    for w in e.values():
        n += w[0]
    return n + g["a"]["x"]
''', "f(3), f(0)"),
}

if __name__ == "__main__":
    good = count = 0
    for name, (src, call) in CASES.items():
        out = {}
        for mode, core in ("off", "1"), ("native", "1"), ("native", "0"):
            env = {**os.environ, "PYTHONPATH": top, "FASTPY_MODE": mode, "FASTPY_CORE": core}
            r = subprocess.run([sys.executable, "-W", "ignore", "-c", "import sys, types\nm = sys.modules['found'] = types.ModuleType('found')\nimport tempfile, os\np = os.path.join(tempfile.mkdtemp(), 'found.py')\n"
                                f"s = {'from fastpy import native' + chr(10) + src!r}\nopen(p, 'w').write(s)\nexec(compile(s, p, 'exec'), m.__dict__)\nprint(eval({call!r}, m.__dict__))"], capture_output=True, text=True, env=env)
            out[mode, core] = r.stdout or r.stderr[-300:]
        want = out.pop(("off", "1"))
        for k, v in out.items():
            count += 1
            good += v == want
            if v != want:
                print("FAILED", name, k, v, "instead of", want)
    print(f"test_found: {good} of {count} checks ok")
    sys.exit(good != count)
