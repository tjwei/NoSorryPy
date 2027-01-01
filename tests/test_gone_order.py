"""When a function ends, its variables give up their objects from the last to the first.  A __del__ shows it.  Here: programs without any annotation (python -m fastpy.core run)."""
import os
import subprocess
import sys
import tempfile

PROGRAM = '''
gone = []
class D:
    def __init__(self, n): self.n = n
    def __del__(self): gone.append(self.n)
def two():
    a = D("a"); b = D("b"); c = D("c")
    return 1
def again():
    a = D("a"); b = D("b"); a = D("a2")
def given(p, q):
    r = D("r")
def loop():
    for i in range(2):
        x = D(i); y = D(i + 10)
def early(k):
    a = D("a"); b = D("b")
    if k:
        return a.n
    c = D("c")
def fails():
    a = D("a"); b = D("b")
    raise ValueError
def taken():
    xs = [D("0")]; d = xs[0]; xs.pop(); x = D("x")
    return 1
def cells():
    a = D("a"); b = D("b"); c = D("c")
    f = lambda: b.n
    return f()
def steps():
    a = D("a"); b = D("b")
    yield a.n
    c = D("c")
    yield c.n
def deleted():
    a = D("a"); b = D("b"); c = D("c")
    del b
for f, a in ((two, ()), (again, ()), (loop, ()), (early, (1,)), (early, (0,)), (taken, ()), (fails, ()), (cells, ()), (deleted, ()), (lambda: list(steps()), ()), (lambda: next(steps()), ())):
    gone.clear()
    try:
        f(*a)
    except ValueError:
        pass
    print(f.__name__, a, gone)
gone.clear()
given(D("p"), D("q"))
print("given", gone)
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "order.py")
        with open(path, "w") as f:
            f.write(PROGRAM)
        out = []
        for cmd, env in ([path], {"FASTPY": "0"}), (["-m", "fastpy.core", "run", path], {"FASTPY_REPORT": "1"}):
            p = subprocess.run([sys.executable, *cmd], capture_output=True, text=True, env={**os.environ, **env})
            assert not p.returncode, p.stderr[-2000:]
            out.append(p.stdout.splitlines())
        bad = [(x, y) for x, y in zip(*out, strict=True) if x != y]
        for x, y in bad:
            print(f"Python {x}\nfastpy {y}")
        if "functions compiled" not in p.stderr:
            bad.append(1)
            print("nothing was compiled:", p.stderr)
    print("test_gone_order:", "failed" if bad else f"{len(out[0])} functions ok")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
