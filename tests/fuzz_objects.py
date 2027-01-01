"""Differential fuzzing of objects: small methods (expanded in place), borrowed references, short-lived objects kept in
registers, aliasing, and methods that replace or drop the object being used.  fuzz_objects.py <first seed> <count>
Each generated module runs under CPython (FASTPY_MODE=off) and compiled; answers must agree and nothing may leak."""
import os, random, resource, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))

HEAD = '''from __future__ import annotations
import gc, sys
from fastpy import native

@native
class V:
    x: int
    y: float
    def __init__(self, x: int, y: float):
        self.x = x
        self.y = y
%(vm)s
@native
class W(V):
    def kind(self) -> int:
        return 2
%(wm)s
@native
class N:
    val: int
    v: V
    next: N | None
    kids: list[N]
    nums: list[int]
    tag: str
    pair: tuple[int, float]
    def __init__(self, val: int, v: V, next: N | None):
        self.val = val
        self.v = v
        self.next = next
        self.kids = []
        self.nums = [val, val + 1, 7]
        self.tag = "n%%d" %% val
        self.pair = (val, 0.5)
    def __getitem__(self, i):
        if isinstance(i, tuple):
            return self.nums[i[0]] + i[1]
        else:
            return self.nums[i]
    def __setitem__(self, i: int, x: int):
        self.nums[i] = x
%(nm)s
@native
class M(N):
    def size(self) -> int:
        return len(self.kids) + 100
%(mm)s
'''
VM = ['''    def kind(self) -> int:
        return 1
''', '''    def add(self, o: V) -> V:
        return V(self.x + o.x, self.y + o.y)
''', '''    def __add__(self, o: V) -> V:
        o.me()
        return V(self.x - o.x, self.y - o.y)
''', '''    def scale(self, k: int) -> V:
        if k > 3:
            return self
        return V(self.x * k %% 1009, self.y * k)
''', '''    def me(self):
        return self
''', '''    def dot(self, o: V) -> int:
        o.me()
        return (self.x * o.x + o.kind()) %% 10007
''', '''    def norm(self) -> V:
        d = self.scale(2)
        e = d.add(self)
        return e + d
''', '''    def bump(self, k: int) -> int:
        old = self.x
        self.x = (self.x + k) %% 1000
        return old
''', '''    def chk(self, k: int) -> int:
        if k < 6:
            return self.x + k
        raise ValueError
''', '''    def small(self, k: int) -> float | None:
        a = self.scale(k)
        if a.x < 5:
            return None
        else:
            return a.y - k
''']
NM = ['''    def size(self) -> int:
        return len(self.kids)
''', '''    def getv(self) -> V:
        return self.v
''', '''    def setv(self, v: V):
        self.v = v
''', '''    def take(self, k: int) -> V:
        old = self.v
        self.v = V(k, 1.5)
        return old
''', '''    def fresh(self, k: int) -> V:
        self.v = V(k, 2.5)
        return self.v
''', '''    def cut(self) -> int:
        self.next = None
        self.kids = []
        return self.val
''', '''    def follow(self) -> N:
        return self if self.next is None else self.next
''', '''    def link(self, o: N) -> N:
        self.next = N(o.val + 1, o.v, None)
        return self.next
''', '''    def push(self, o: V) -> int:
        self.kids.append(N(o.x, o, None))
        return len(self.kids)
''', '''    def popv(self) -> V:
        return self.kids.pop().v if self.kids else self.v
''', '''    def renum(self, k: int) -> int:
        old = self.nums
        self.nums = [k, k + 1, k + 2]
        self.tag = "r%%d" %% k
        return old[0] + self.nums[1]
''', '''    def sw(self, o: N):
        self.v, o.v = o.v, self.v
''', '''    def need(self, k: int) -> int:
        if k == 5:
            raise KeyError(k)
        self.val = k
        self.pair = (k, self.v.y)
        return self.pair[0]
''']


class G:
    def __init__(self, r): self.r = r; self.vs = []; self.ns = ["a", "b"]; self.nv = 0
    def v(self, d=0):
        r = self.r; c = r.random()
        if d > 3 or c < .22: return r.choice(self.vs) if self.vs and r.random() < .6 else f"{r.choice(self.ns)}.v"
        if c < .32: return f"{r.choice(['V', 'V', 'W'])}({self.i(d+1)}, {self.f(d+1)})"
        if c < .62: return f"{self.v(d+1)}{r.choice(['.add(%s)' % self.v(d+1), '.scale(%s)' % self.i(d+2), '.norm()', '.me()'])}"
        if c < .72: return f"({self.v(d+1)} + {self.v(d+1)})"
        return f"{self.n(d+1)}{r.choice(['.v', '.getv()', '.take(%s)' % self.i(d+2), '.fresh(%s)' % self.i(d+2), '.popv()'])}"
    def n(self, d=0):
        r = self.r; c = r.random()
        if d > 2 or c < .6: return r.choice(self.ns)
        if c < .75: return f"{self.n(d+1)}.follow()"
        if c < .85: return f"{self.n(d+1)}.link({self.n(d+1)})"
        if c < .93: return f"{r.choice(['N', 'M'])}({self.i(d+1)}, {self.v(d+1)}, {r.choice(['None', self.n(d+1)])})"
        return f"{r.choice(self.ns)}.kids[{r.choice(['0', '-1', 'k'])}]"
    def i(self, d=0):
        r = self.r; c = r.random()
        if d > 3 or c < .3: return r.choice(["k", "k", str(r.randint(0, 6)), "acc % 7"])
        if c < .45: return f"{self.v(d+1)}{r.choice(['.x', '.x', '.kind()'])}"
        if c < .6: return f"{self.v(d+1)}{r.choice(['.dot(%s)' % self.v(d+1), '.bump(%s)' % self.i(d+2), '.chk(%s)' % self.i(d+2)])}"
        if c < .8: return f"{self.n(d+1)}{r.choice(['.val', '.size()', '.cut()', '.pair[0]', '.nums[1]', '[1]', '[2, %s]' % self.i(d+2), '.renum(%s)' % self.i(d+2), '.need(%s)' % self.i(d+2), '.push(%s)' % self.v(d+2)])}"
        return f"({self.i(d+1)} {r.choice('+-')} {self.i(d+1)}) % 101"
    def f(self, d=0): return self.r.choice(["0.5", f"{self.v(d+1)}.y", f"{self.n(d+1)}.pair[1]", "float(k)"])
    def st(self, ind, d=0):
        r = self.r; c = r.random(); p = "    " * ind
        if c < .25:
            if self.vs and r.random() < .5: return f"{p}{r.choice(self.vs)} = {self.v()}\n"
            e = self.v(); q = f"v{self.nv}"; self.nv += 1
            if d == 0: self.vs.append(q)
            return f"{p}{q} = {e}\n"
        if c < .45: return f"{p}acc = (acc * 3 + {self.i()}) % 100003\n"
        if c < .52: return f"{p}{self.n()}.{r.choice(['setv(%s)' % self.v(), 'sw(%s)' % self.n(), 'cut()', 'renum(%s)' % self.i(), 'push(%s)' % self.v()])}\n"
        if c < .6: return f"{p}{self.n(1)}.{r.choice(['v = ' + self.v(), 'next = ' + self.n(), 'val = ' + self.i(), 'v.x += ' + self.i()])}\n"
        if c < .65: return f"{p}{r.choice(self.ns)}[{r.choice(['0', '1', '-1'])}] {r.choice(['=', '+='])} {self.i()}\n"
        if c < .72: return f"{p}s = s + \"<%d|%s>\" % ({self.i()}, {self.n()}.tag)\n"
        if c < .77: return f"{p}s = f\"{{{self.n()}.tag}}é{{acc}}\"\n"
        if c < .82: return f"{p}t = {self.v()}.small({self.i(2)})\n{p}if t is not None and t > 1.0:\n{p}    acc += 1\n"
        if d > 1: return f"{p}acc += 1\n"
        if c < .9: return f"{p}if {self.i()} > {self.i()}:\n{self.st(ind+1, d+1)}{p}else:\n{self.st(ind+1, d+1)}"
        if c < .96: return f"{p}for i{d} in range({r.randint(1, 4)}):\n{self.st(ind+1, d+1)}{self.st(ind+1, d+1)}"
        return f"{p}for o{d} in {r.choice(self.ns)}.kids:\n{p}    acc += o{d}.v.dot({r.choice(self.ns)}.v) + o{d}.follow().size()\n"


def gen(seed):
    r = random.Random(seed); m = {}
    pick = lambda l, k: "".join(r.sample(l, k)).replace("%%", "%")
    out = [HEAD % dict(vm=pick(VM, len(VM)), nm=pick(NM, len(NM)), wm=pick(VM[1:], r.choice([0, 0, 2])), mm=pick(NM[1:], r.choice([0, 0, 2])))]
    for i in range(8):
        g = G(r); body = "".join(g.st(1) for _ in range(r.randint(3, 8)))
        out.append(f"@native\ndef f{i}(a: N, b: N, k: int):\n    acc = 0\n    s = \"\"\n{body}    return acc, s{''.join(', %s.x, %s.y' % (q, q) for q in g.vs[:4])}\n")
    return "\n".join(out) + '''
def dump(n, d=0):
    if n is None or d > 3: return None
    return (type(n).__name__, n.val, type(n.v).__name__, n.v.x, repr(n.v.y), n.tag, list(n.nums), n.pair, [dump(q, d + 1) for q in n.kids[:3]], dump(n.next, d + 1))
def mk(c):
    v = V(3, 0.5); a = N(1, v, None); b = (M if c & 1 else N)(2, W(4, 1.25) if c & 2 else v, a if c & 4 else None)
    if c & 8: a.next = b
    if c & 16: a.push(v); b.push(b.v)
    return a, (a if c & 32 else b)
FNS = [f0, f1, f2, f3, f4, f5, f6, f7]
def once(f, c):
    a, b = mk(c)
    try: r = repr(f(a, b, c % 7))
    except Exception as e: r = type(e).__name__
    r = r, dump(a), dump(b)
    a.next = b.next = None; a.kids = []; b.kids = []
    return r
def refs(): gc.collect(); return sys.getallocatedblocks()
if __name__ == "__main__":
    for i, f in enumerate(FNS):
        for c in range(64): print(i, c, once(f, c))
    from fastpy import MODE
    if MODE != "off":
        from fastpy import engine
        for u in engine.Unit.units.values():
            for q in u.fns.values():
                if q.bad: print("BAD", q.name, q.bad, file=sys.stderr)
        for i, f in enumerate(FNS):
            refs()
            for _ in range(5):                           # as many garbage cycles as below, so that the free lists are at their peak
                for c in range(64): once(f, c)
            x = refs()
            for _ in range(4):
                for c in range(64): once(f, c)
            y = refs()
            if y - x > 60: print("LEAK", i, y - x, file=sys.stderr)
'''


def main(start, count):
    d = tempfile.mkdtemp(); calls = bad = exc = 0
    for seed in range(start, start + count):
        p = f"{d}/fo{seed}.py"; open(p, "w").write(gen(seed))
        env = {**os.environ, "PYTHONPATH": os.path.dirname(H), "FASTPY_CACHE": d + "/c", "PYTHONMALLOC": "debug"}
        cap = lambda: resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
        try: a, b = [subprocess.run([sys.executable, "-X", "faulthandler", p], env={**env, "FASTPY_MODE": m}, capture_output=True, text=True, timeout=25, preexec_fn=cap) for m in ("off", "native")]
        except subprocess.TimeoutExpired as e: print(f"TIMEOUT seed={seed} {p}"); return 1
        if a.returncode: print("generator error", p, a.stderr[-300:]); return 1
        x, y = a.stdout.splitlines(), b.stdout.splitlines(); calls += len(x); exc += sum("Error'" in q for q in x)
        diff = [(q, w) for q, w in zip(x, y) if q != w]
        if b.returncode or diff or b.stderr.strip():
            bad += 1; print(f"MISMATCH seed={seed} exit={b.returncode} {p}\n  cpython {diff[0][0][:300] if diff else ''}\n  fastpy  {diff[0][1][:300] if diff else ''}\n  {b.stderr.strip()[-500:]}")
            if bad > 2: return 1
    print(f"ok: {calls} calls, {exc} raised" if not bad else f"{bad} modules differ")
    return bad


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
