"""Object mode compiles quickly, and counts; what a run used often is optimised when it is loaded the next time (module.remember).

    python tests/test_often.py"""
import glob
import marshal
import os
import subprocess
import sys
import tempfile

here = os.path.dirname(os.path.abspath(__file__))
LIB = """def often(n):
    s = 0
    for i in range(n): s += i
    return s
def small(x): return x + 1
def calls(n): return [small(i) for i in range(n)][-1]
def rare(x):
    try: return [x, 1 // x]
    except ZeroDivisionError as e: return str(e)
def gen(n):
    for i in range(n): yield i
"""
MAIN = "import lib, sys\nn = int(sys.argv[1])\nprint(lib.often(n), lib.calls(n), lib.rare(0), lib.rare(2), sum(lib.gen(9)))\n"


def main():
    d = tempfile.mkdtemp()
    for name, text in ("lib.py", LIB), ("main.py", MAIN):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
    bad = []

    def run(n, cache="c", often="5000"):
        env = {**os.environ, "PYTHONPATH": os.path.dirname(here), "FASTPY_CACHE": f"{d}/{cache}", "FASTPY_OFTEN": often, "FASTPY_ONLY": "lib", "FASTPY_LEVEL": "0"}
        r = subprocess.run([sys.executable, "-m", "fastpy.core", "run", d + "/main.py", str(n)], env=env, capture_output=True, text=True)
        want = f"{n * (n - 1) // 2} {n} integer division or modulo by zero [2, 0] 36\n".replace("integer division or modulo by zero", str(zero()))
        if r.stdout != want or r.stderr:
            bad.append((n, cache, r.stdout, want, r.stderr[-500:]))
        state = {}
        for p in glob.glob(f"{d}/{cache}/??/*.[09]"):
            with open(p, "rb") as f:
                x = marshal.load(f)
            state[p[-1]] = x if p[-1] == "9" else x[4]
        return state

    def expect(what, got, want):
        if got != want:
            bad.append((what, got, want))
    # (position 0: often, 1: small, 2: calls ... ; the comprehension is a part of calls)
    expect("little used", run(100), {"0": []})
    expect("much used: noted, and to be compiled again", run(9000), {"9": [0, 1, 2]})
    expect("optimised now", run(100), {"0": [0, 1, 2], "9": [0, 1, 2]})
    expect("not again", run(9000), {"0": [0, 1, 2], "9": [0, 1, 2]})
    expect("switched off", run(9000, "off", "0"), {"0": []})
    run(100, "ro")
    for p, _, _ in os.walk(d + "/ro"):
        os.chmod(p, 0o555)
    expect("a cache that cannot be written", run(9000, "ro"), {"0": []})
    for p, _, _ in os.walk(d + "/ro"):
        os.chmod(p, 0o755)
    print("\n".join(map(str, bad)) or "test_often: 6 runs, all as expected")
    return bool(bad)


def zero():
    try:
        1 // 0
    except ZeroDivisionError as e:
        return e


if __name__ == "__main__":
    sys.exit(main())
