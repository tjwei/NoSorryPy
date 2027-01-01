"""A debugger, profiler or monitoring tool is switched on while compiled functions are running: from then on it is told what it is told when the
interpreter runs the program (rt_py.c, c_resume).  Random programs switch it on and off at random calls; events, results and reference counts are compared.

    python tests/test_watch.py [first seed] [programs]

What follows an exception that passes through a compiled function can only be reported by our own CPython (cpython/patches/0002): with another one, the programs raise nothing.
It also reports the return of a compiled function as that of a C function (patch 0003), which is left out then."""
import os
import random
import subprocess
import sys
import sysconfig
import tempfile

HEAD = '''
import sys
M, EV, N, REFS = sys.monitoring, [], [0], []
E = M.events
class Err(Exception): pass
class Ob:
    def __init__(self, k): self.k = k
    def m(self, x, y=1): return self.k + tick(x) * y
    def __enter__(self): return tick(self.k)
    def __exit__(self, *a): tick(0); return self.k % 2 == 0
    @property
    def p(self): return tock(self.k)
    @property
    def q(self): return tock(self.k) if self.k % 2 else bad(self.k)
    def __add__(self, x): return tock(self.k) if x != 1 else bad(x)
    def __iter__(self):
        if self.k % 2: bad(self.k)
        yield tock(self.k)
        yield self.k
O = [Ob(k) for k in range(4)]
class Pair(Ob):
    def __enter__(self): return O[self.k]
P = [Pair(k) for k in range(4)]
def mine(c): return c.co_filename == __file__ and c.co_name not in ("tick", "tock", "start", "stop", "once", "mine", "main") and c.co_name[:3] != "cb_"
def cb_trace(f, e, a):
    if not mine(f.f_code): return None
    EV.append((f.f_code.co_name, e, f.f_lineno, a[0].__name__ if e == "exception" else a if type(a) in (int, str) else type(a).__name__))
    return cb_trace
def cb_prof(f, e, a):
    if mine(f.f_code): EV.append((f.f_code.co_name, e, f.f_lineno, getattr(a, "__name__", None) if e[:2] == "c_" else a if type(a) is int else None))
def cb_mon(name):
    def cb_(code, *a):
        if name in ("RAISE", "RERAISE", "PY_UNWIND"): a = next(l for x, y, l in code.co_lines() if x <= a[0] < y), a[1]       # (the interpreter names the unit before the call, or its last one)
        if mine(code): EV.append((code.co_name, name, *(x if type(x) in (int, str) else getattr(x, "__name__", type(x).__name__) for x in a)))
    return cb_
def start(kind):
    if kind == 0:
        sys.settrace(cb_trace); f = sys._getframe(1)
        while f:
            if mine(f.f_code): f.f_trace = cb_trace
            f = f.f_back
    elif kind == 1: sys.setprofile(cb_prof)
    else:
        M.use_tool_id(3, "t"); s = 0
        for n in ("PY_START", "PY_RETURN", "PY_YIELD", "PY_RESUME", "PY_UNWIND", "LINE", "JUMP", "BRANCH_LEFT", "BRANCH_RIGHT", "CALL", "C_RETURN", "C_RAISE", "RAISE", "EXCEPTION_HANDLED", "RERAISE", "STOP_ITERATION"):
            if not OURS and n[:2] == "C_": continue
            if kind == 2 or n in ("RAISE", "EXCEPTION_HANDLED", "RERAISE", "PY_UNWIND"):
                M.register_callback(3, getattr(E, n), cb_mon(n)); s |= 0 if n[:2] == "C_" else getattr(E, n)
        M.set_events(3, s)
def stop():
    sys.settrace(None); sys.setprofile(None)
    if M.get_tool(3): M.set_events(3, 0); M.free_tool_id(3)
def tick(x):
    N[0] += 1
    if N[0] == ON: start(KIND)
    elif N[0] == OFF: stop()
    return x
def tock(x):                                        # (switched on in an attribute or operator, the function that uses it follows at its next call, round of a loop or exception)
    if not ON <= N[0] + 1 <= ON + 1: tick(x)
    return x
'''
TAIL = '''
def once(on, off, kind):
    global ON, OFF, KIND
    ON, OFF, KIND = on, off, kind; N[0] = 0; EV.clear()
    try: r = f0(3, O[1])
    except Err as e:
        r = ["raised"]; t = e.__traceback__
        while t: r.append((t.tb_frame.f_code.co_name, t.tb_lineno)); t = t.tb_next
    except RecursionError: r = "deep"
    finally: stop()
    t = e = None
    print(on, off, kind, r, N[0], [sys.getrefcount(o) for o in O])
    for e in EV: print("   ", *e)
    return N[0]
def main():
    n = once(-1, -1, 0)
    for on, off, kind in PLAN: once(1 + on % max(n, 1), 1 + on % max(n, 1) + off, kind)
main()
'''


class Gen:
    def __init__(self, seed, raising):
        self.r, self.raising, self.n = random.Random(seed), raising, 0

    def ex(self, d, i):
        r = self.r
        k = r.randrange(16) if d else r.randrange(4)
        e = lambda: self.ex(d - 1, i)
        if k < 2:
            return r.choice("abi")
        if k < 3:
            return str(r.randrange(300))
        if k < 6:
            return f"tick({r.choice('abi')})"
        if k < 8 and i < 3:
            j = r.randrange(i + 1, 4)
            return r.choice([f"f{j}({e()}, O[{r.randrange(4)}])", f"f{j}({e()}, o=O[{r.randrange(4)}])", f"f{j}(*[{e()}], **{{'o': O[2]}})", f"f{j}(*({e()}, o))"])
        if k == 8:
            return f"o.m({e()}, {e()})"
        if k == 9:
            return f"o.m({e()}, y={e()})"
        if k == 10:
            return f"len([{e()}, {e()}, *[{e()}]])"
        if k == 11:
            return f"sum([{e()} for i in range(2)])"
        if k == 12:
            return f"({e()} if {e()} > {e()} else {e()})"
        if k == 13:
            return f"(lambda b: {e()})({e()})"
        if k == 14:
            return r.choice(["o.p", "o.q", f"(o + {e()})", "sum(o)", f"max({e()}, {e()})", f"len({{{e()}: {e()}}})", f"len(f'{{{e()}}}{{{e()}}}')"])
        return f"({e()} {r.choice('+-')} {e()})"

    def body(self, d, i, loop, pad):
        r, out = self.r, []
        w = lambda s: out.append(pad + s)
        sub = lambda lp=loop: self.body(d - 1, i, lp, pad + "    ")
        for _ in range(r.randrange(1, 4)):
            k = r.randrange(13) if d else r.randrange(3)
            if k < 3:
                w(f"{r.choice('ab')} = {self.ex(2, i)}")
            elif k == 3:
                w(f"if {self.ex(1, i)} % 2:"), out.extend(sub())
                if r.random() < .5:
                    w("else:"), out.extend(sub())
            elif k in (4, 5):
                w(f"for i in {r.choice(['range(2)', 'range(3)', f'[{self.ex(1, i)}, 5]', 'gen(a)'])}:"), out.extend(sub(True))
            elif k in (6, 7):
                w("try:"), out.extend(sub())
                if r.random() < .7:
                    w(f"except {r.choice(['Err', 'Err as e', 'KeyError', '(KeyError, Err)', ''])}:".replace(" :", ":")), out.extend(sub())
                    if r.random() < .4:
                        w("finally:"), out.extend(sub(False))
                else:
                    w("finally:"), out.extend(sub(False))
            elif k == 8 and r.random() < .5:
                w(f"with O[{r.randrange(4)}], P[{r.randrange(4)}] as (a, b):"), out.extend(sub())
            elif k in (8, 9):
                w(f"with O[{r.randrange(4)}]{r.choice(['', ' as a', ' as b'])}{r.choice(['', ', O[1]'])}:"), out.extend(sub())
            elif k == 10 and self.raising:
                w(f"if tick(b) % 3 == {r.randrange(3)}: {r.choice(['raise Err(a)', 'raise Err', 'bad(b)', 'raise KeyError(1) from Err()'])}")
            elif k == 11 and loop:
                w(f"if tick(a) % 3 == 1: {r.choice(['break', 'continue'])}")
            else:
                w(f"if tick(i) == {r.randrange(4)}: return {self.ex(1, i)}")
        return out

    def program(self):
        r = self.r
        out = [f"OURS = {self.raising}", HEAD, "def bad(x):", "    tick(x)", "    raise Err(x)" if self.raising else "    return x", "def gen(n):", "    for k in range(n % 3): yield tick(k)"]
        for i in range(4):
            out += [f"def f{i}(a, o):", "    b = i = 0", *self.body(3 if i < 2 else 2, i, False, "    "), f"    return {self.ex(1, i)}"]
        plan = [(r.randrange(10**6), r.choice([1, 2, 5, 20, 10**6]), r.randrange(4)) for _ in range(12)]
        return "\n".join([*out, f"PLAN = {plan}", TAIL])


def run(path, compiled):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {**os.environ, "PYTHONPATH": root + ":" + os.environ.get("PYTHONPATH", ""), "FASTPY_MODE": "off", "PYTHONMALLOC": "debug", "FASTPY_STRICT": "1", "FASTPY_REPORT": "1"}
    p = subprocess.run([sys.executable, "-X", "faulthandler", *(["-m", "fastpy.core", "run"] if compiled else []), path], env=env, capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout, p.stderr


def main(first=0, count=8):
    ours = os.path.exists(os.path.join(sysconfig.get_path("include"), "fastpy.h"))
    d, bad, events, runs = tempfile.mkdtemp(), 0, 0, 0
    for seed in range(first, first + count):
        path = f"{d}/watch_{seed}.py"
        with open(path, "w") as f:
            f.write(Gen(seed, ours).program())
        a, b = run(path, False), run(path, True)
        events += a[1].count("\n    ")
        runs += a[1].count("\n") - a[1].count("\n    ")
        if a[:2] != b[:2] or "ran compiled" not in b[2]:
            bad += 1
            x, y = a[1].splitlines(), b[1].splitlines()
            k = next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            print(f"seed {seed}: {path}: exit {a[0]}/{b[0]}, line {k}\n  python {x[k - 2:k + 2]}\n  fastpy {y[k - 2:k + 2]}\n  {b[2][-700:] if b[0] != a[0] else ''}")
    print(f"watch: {count} programs, {runs} runs, {events} events told by Python; {bad} WRONG" + ("" if ours else "  (this CPython is not ours: without exceptions)"))
    return bad or events < 50 * count


if __name__ == "__main__":
    sys.exit(bool(main(*map(int, sys.argv[1:3]))))
