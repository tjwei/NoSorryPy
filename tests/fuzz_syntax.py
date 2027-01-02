"""Differential fuzzing of nested functions, captured variables, parameter kinds, match, yield in expressions, generator expressions.
Usage: python tests/fuzz_syntax.py <first seed> <count>"""
import os, random, resource, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))


class Scope:
    def __init__(self, up=None, gen=False):
        self.up, self.gen = up, gen
        self.ints, self.funs, self.gens, self.lists = [], [], [], []     # visible names
        self.nl = set()
        self.loop = 0
        self.level = up.level + 1 if up else 0


class G:
    def __init__(self, r):
        self.r, self.n = r, 0

    def new(self, k):
        self.n += 1
        # now and then the same name in several scopes
        return f"{k}{self.r.randint(1, 4)}" if k == "p" and self.r.random() < .3 else f"{k}{self.n}"

    def vis(self, s, what):
        out = []
        while s:
            out += getattr(s, what)
            s = s.up
        return out

    def q(self, s, d=0):
        """An expression inside a lambda or comprehension: no yield of the function around it."""
        old, s.gen = s.gen, False
        try: return self.i(s, d)
        finally: s.gen = old

    def i(self, s, d=0):
        r = self.r; c = r.random(); vs = self.vis(s, "ints")
        if d > 2 or c < .25: return str(r.randint(0, 9))
        if c < .5 and vs: return r.choice(vs)
        if c < .62: return f"(({self.i(s, d+1)} {r.choice('+-*')} {self.i(s, d+1)}) % 1009)"
        if c < .74:
            fs = self.vis(s, "funs")
            if fs: return self.call(s, r.choice(fs), d)
        if c < .78: return f"(lambda q, w={self.i(s, d+1)}: (q * 3 + w + {self.q(s, d+2)}) % 1009)({self.i(s, d+1)})"
        if c < .82: return f"sum(q + {self.q(s, d+2)} for q in range({r.randint(0, 4)}))"
        if c < .86: return f"({self.i(s, d+1)} if {self.b(s, d+1)} else {self.i(s, d+1)})"
        if c < .9 and s.gen: return "num((yield %s))" % self.i(s, d+1)
        if c < .93:
            ls = self.vis(s, "lists")
            if ls: return f"num({r.choice(ls)}, {self.i(s, d+1)})"
        if c < .96:
            gs = self.vis(s, "gens")
            if gs: return f"next({r.choice(gs)}, {self.i(s, d+1)})"
        if d: return str(r.randint(0, 9))
        return f"max([{self.i(s, d+1)}, {self.i(s, d+1)}], key=lambda q: (q * {self.q(s, d+2)}) % 7)"

    def b(self, s, d=0):
        r = self.r; c = r.random()
        if c < .15: return f"({self.b(s, d+1)} {r.choice(['and', 'or'])} {self.b(s, d+1)})" if d < 3 else "True"
        if c < .25: return f"({self.i(s, d+1)} < {self.i(s, d+1)} <= {self.i(s, d+1)})"
        return f"({self.i(s, d+1)} {r.choice(['<', '>', '==', '!='])} {self.i(s, d+1)})"

    def call(self, s, f, d):
        r = self.r; nm, sig = f; a, k = [], []
        for kind, p, dflt in sig:
            if kind == "pos":
                if dflt and r.random() < .4: break
                if p and r.random() < .15:
                    k.append(f"{p}={self.i(s, d+1)}")
                    break
                a.append(self.i(s, d+1))
        # later positional ones without a default still have to be given
        given = len(a) + len(k)
        for j, (kind, p, dflt) in enumerate(sig):
            if kind == "pos" and j >= given and not dflt and p: k.append(f"{p}={self.i(s, d+1)}")
            if kind == "kw" and (not dflt or r.random() < .5): k.append(f"{p}={self.i(s, d+1)}")
        n = sum(x[0] == "pos" for x in sig)
        if any(x[0] == "*" for x in sig) and len(a) == n and not k:
            a += [self.i(s, d+1) for _ in range(r.randint(0, 2))]
            if r.random() < .3: a.append(f"*(5, {self.i(s, d+1)})" if r.random() < .5 else f"*list(range({r.randint(0, 3)}))")
        if any(x[0] == "**" for x in sig):
            if r.random() < .4: k.append(f"zz{r.randint(0, 3)}={self.i(s, d+1)}")
            if r.random() < .3: k.append(f"**{{'yy': {self.i(s, d+1)}}}")
        return f"num({nm}({', '.join(a + k)}))"

    def func(self, s, ind, d, gen=False):
        r = self.r; p = "    " * ind; nm = self.new("g" if gen else "f"); q = Scope(s, gen); sig, txt = [], []
        npos = r.randint(0, 3); dflt = False; slash = r.randint(1, npos) if npos and r.random() < .15 else 0
        seen = set()
        for j in range(npos):
            a = self.new("p")
            while a in seen: a = self.new("p")
            seen.add(a); q.ints.append(a); dflt = dflt or r.random() < .3
            ann = ": int" if r.random() < .5 else ""
            txt.append(a + ann + (f"={r.randint(0, 9) if r.random() < .7 else self.i(s, 2)}" if dflt else ""))
            sig.append(("pos", None if j < slash else a, dflt))
            if j + 1 == slash: txt.append("/")
        star = r.random()
        if star < .25: txt.append("*rest"); sig.append(("*", None, 0))
        if star < .4:
            if star >= .25: txt.append("*")
            for _ in range(r.randint(0 if star < .25 else 1, 2)):
                a = self.new("k"); q.ints.append(a); e = r.random() < .6
                txt.append(a + (f"={r.randint(0, 9)}" if e else "")); sig.append(("kw", a, e))
        kw = r.random() < .15
        if kw: txt.append("**kw"); sig.append(("**", None, 0))
        body = "".join(self.st_(q, ind + 1, d + 1) for _ in range(r.randint(1, 3)))
        tail = self.i(q)
        if star < .25: tail += " + len(rest) + num(rest)"
        if kw: tail += " + num(sorted(kw.items()))"
        if gen: body += f"{p}    yield {self.i(q)}\n"
        head = f"{p}def {nm}({', '.join(txt)}):\n" + (f"{p}    nonlocal {', '.join(sorted(q.nl))}\n" if q.nl else "")
        res = head + body + f"{p}    return {tail}\n"
        s_ok = not gen
        if s_ok: s.funs.append((nm, sig))
        else: res += self.start(s, ind, nm, sig, d)
        return res

    def start(self, s, ind, nm, sig, d):
        g = self.new("it"); e = self.call(s, (nm, sig), d)[4:-1]
        out = "    " * ind + f"{g} = {e}\n"
        s.gens.append(g)
        return out

    def pat(self, s, d=0):
        """(pattern, names it binds)"""
        r = self.r; c = r.random()
        if c < .25: return str(r.randint(0, 5)), []
        if c < .45:
            v = self.new("m"); return v, [v]
        if c < .5: return "_", []
        if c < .6:
            v = self.new("m"); return f"int({v})", [v]
        if c < .7 and d < 2:
            a = [str(r.randint(0, 9)) for _ in range(3)]; return f"({' | '.join(a)})", []
        if d < 2:
            ps = [self.pat(s, d + 1) for _ in range(r.randint(0, 3))]; t = [x for x, _ in ps]; b = [y for _, x in ps for y in x]
            if r.random() < .3:
                v = self.new("l"); t.insert(r.randint(0, len(t)), f"*{v}")
            if r.random() < .2: return "{'a': %s, **%s}" % (t[0] if t and t[0][0] != "*" else "_", self.new("d")), ps[0][1] if t and t[0][0] != "*" and ps else []
            return f"[{', '.join(t)}]", b
        return "7", []

    def subject(self, s):
        r = self.r; c = r.random(); i = lambda: self.i(s, 2)
        if c < .3: return i()
        if c < .5: return f"({i()} % 4, {i()})"
        if c < .7: return f"[{', '.join(i() + ' % 5' for _ in range(r.randint(0, 3)))}]"
        if c < .8: return f"({i()} % 3, [{i()}, {i()}])"
        return f"{{'a': {i()} % 4, 'b': {i()}}}"

    def st(self, s, ind, d=0):
        """A statement; names it creates inside a branch are mostly not used after it, so few programs stop at an unbound name."""
        keep = [(l, list(l)) for l in (s.ints, s.funs, s.gens, s.lists)]
        out = self.st_(s, ind, d)
        if self.r.random() > .03:
            for l, old in keep: l[:] = old
        return out

    def st_(self, s, ind, d=0):
        r = self.r; c = r.random(); p = "    " * ind
        if c < .16 or d > 4:
            v = self.new("v"); e = self.i(s)
            if not s.loop and d <= s.level + 1: s.ints.append(v)
            return f"{p}{v} = {e}\n" + (f"{p}acc = (acc + {v}) % 1009\n" if "acc" in s.ints else "")
        if c < .3 and s.ints:
            return f"{p}{(v := r.choice(s.ints))} = ({v} * 3 + {self.i(s)}) % 1009\n"
        if c < .36 and s.up:
            outer = [v for v in self.vis(s.up, "ints") if v not in s.ints and v not in ("n",)]
            if outer:
                v = r.choice(outer)
                q = s
                if not s.loop or True:
                    # the name must belong to the nearest scope that binds it
                    q.nl.add(v)
                    return f"{p}{v} = ({v} + {self.i(s)}) % 1009\n"
        if c < .5 and d < 4: return self.func(s, ind, d) if ind <= s.level + 1 else f"{p}pass\n"
        if c < .56 and d < 4 and ind <= s.level + 1: return self.func(s, ind, d, True)
        if c < .6 and ind <= s.level + 1:
            v = self.new("it"); out = f"{p}{v} = ((q * {self.q(s, 2)} + {self.q(s, 2)}) % 1009 for q in range({r.randint(0, 5)}) if q != {self.q(s, 3)})\n"; s.gens.append(v); return out
        if c < .65 and ind <= s.level + 1:
            v = self.new("fs"); out = f"{p}{v} = [(lambda z={self.q(s, 2)}: (z + q * {self.q(s, 2)}) % 1009) for q in range({r.randint(0, 4)})]\n"; s.lists.append(v); return out
        if c < .68:
            ls = self.vis(s, "lists")
            if ls: return f"{p}{r.choice(ls)}.append(lambda: {self.q(s, 1)})\n"
        if c < .73: return f"{p}if {self.b(s)}:\n{self.st(s, ind+1, d+1)}{p}else:\n{self.st(s, ind+1, d+1)}"
        if c < .79:
            v = self.new("i"); s.loop += 1; n = r.randint(1, 4); old = list(s.ints); s.ints.append(v); body = self.st(s, ind+1, d+1) + self.st(s, ind+1, d+1); s.loop -= 1; s.ints[:] = old
            return f"{p}for {v} in range({n}):\n{body}"
        if c < .87:
            out = f"{p}match {self.subject(s)}:\n"; old = list(s.ints); s.loop += 1
            for _ in range(r.randint(1, 3)):
                q, b = self.pat(s); s.ints[:] = old
                g = f" if {self.b(s)}" if r.random() < .4 or q in b or q == "_" else ""
                if g and b: g += f" or num({b[0]}) > {r.randint(0, 9)}"
                s.ints[:] = old + b
                out += f"{p}    case {q}{g}:\n" + "".join(f"{p}        {x} = num({x})\n" for x in b) + self.st(s, ind+2, d+1)
            s.ints[:] = old; s.loop -= 1
            return out
        if c < .91:
            a, b2, w = self.new("v"), self.new("v"), self.new("w")
            return f"{p}{a}, *{b2} = [{self.i(s)}, {self.i(s)}, *range({r.randint(0, 3)})]\n{p}if ({w} := {self.i(s)}) > 3 and len({b2}) < 3:\n{p}    trace({w}, {b2})\n"
        if c < .95:
            v = self.new("v")
            return f"{p}try:\n{p}    if {self.b(s)}:\n{p}        {v} = {self.i(s)}\n{p}    trace({v})\n{p}    del {v}\n{p}    raise KeyError({self.i(s)}) from None\n{p}except (NameError, KeyError) as e:\n{p}    trace(type(e).__name__, str(e))\n{p}finally:\n{self.st(s, ind+1, d+1)}"
        return f"{p}trace({self.i(s)}, {self.i(s)})\n"


def gen(seed):
    r = random.Random(seed)
    out = ["import gc, sys\nfrom fastpy import native, jit\nT = []\nBUDGET = [0]\ndef trace(*a): T.append(a)\n"
           "def num(x, k=0):\n    BUDGET[0] += 1\n    if BUDGET[0] > 3000: raise MemoryError\n    if x is None: return 1\n    if type(x) in (int, bool): return x % 1009\n"
           "    if type(x) is list and x and callable(x[0]): return num(x[k % len(x)]())\n    if type(x) in (list, tuple): return sum(num(q) for q in x) % 1009\n    if type(x) is str: return len(x)\n    return len(list(x)) if hasattr(x, '__next__') else 3\n"]
    for i in range(4):
        g = G(r); s = Scope(); s.ints += ["n", "acc"]; s.gen = i % 4 == 3
        body = "".join(g.st_(s, 1) for _ in range(r.randint(3, 7)))
        ret = ", ".join(["acc", g.i(s), *s.ints[2:5], *[f"num({q})" for q in s.lists[:2]], *[q[0] for q in s.funs[-1:]]])
        deco = "@jit" if i % 4 == 2 else "@native"
        if s.gen: body += "    yield acc\n"
        out.append(f"{deco}\ndef f{i}(n: int, x):\n    acc = 0\n{body}    return {ret}\n")
    return "\n".join(out) + '''
FNS = [f0, f1, f2, f3]
def show(x):
    if callable(x):
        r = [x.__name__, x.__qualname__]
        for a in ((), (1,), (2, 3), (4, 5, 6)):
            try: r.append(show(x(*a)))
            except (MemoryError, RecursionError): r.append('too deep')      # (the budget of num, or Python's limit: which comes first depends on how many frames there are)
            except TypeError as e: r.append(type(e).__name__)
            except Exception as e: r.append((type(e).__name__, str(e)))
        return r
    if hasattr(x, "send"):
        r = []
        try:
            r.append(next(x))
            for k in range(60): r.append(x.send(k))
            x.close()
        except StopIteration as e: r.append(("return", show(e.value)))
        return r
    if type(x) in (list, tuple): return [show(q) for q in x]
    return x
def once(f, n):
    T.clear(); BUDGET[0] = 0
    try: r = show(f(n, None))
    except (RecursionError, MemoryError) as e: r = type(e).__name__
    except Exception as e: r = type(e).__name__, str(e)
    return repr((r, T))
def refs(): gc.collect(); return sys.getallocatedblocks()
if __name__ == "__main__":
    for i, f in enumerate(FNS):
        for n in range(6): print(i, n, once(f, n))
    from fastpy import MODE
    if MODE != "off":
        from fastpy import engine
        for u in engine.Unit.units.values():
            for q in u.fns.values():
                if q.bad: print("BAD", q.name, q.bad, file=sys.stderr)
        for i, f in enumerate(FNS):
            for _ in range(4):
                for n in range(6): once(f, n)
            x = refs()
            for _ in range(4):
                for n in range(6): once(f, n)
            y = refs()
            if y - x > 40: print("LEAK", i, y - x, file=sys.stderr)
'''


def main(start, count):
    d = tempfile.mkdtemp(); calls = bad = exc = 0
    for seed in range(start, start + count):
        p = f"{d}/fs{seed}.py"; open(p, "w").write(gen(seed))
        try: compile(open(p).read(), p, "exec")
        except SyntaxError as e:
            print("generator error", p, e); return 1
        env = {**os.environ, "PYTHONPATH": os.path.dirname(H), "FASTPY_CACHE": d + "/c", "PYTHONMALLOC": "debug"}
        cap = lambda: resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
        try: a, b = [subprocess.run([sys.executable, "-X", "faulthandler", p], env={**env, "FASTPY_MODE": m}, capture_output=True, text=True, timeout=40, preexec_fn=cap) for m in ("off", "native")]
        except subprocess.TimeoutExpired as e: print(f"TIMEOUT seed={seed} {p}"); return 1
        if a.returncode: print("generator error", p, a.stderr[-300:]); return 1
        x, y = a.stdout.splitlines(), b.stdout.replace('fastpy.function', 'function').replace('fastpy.generator', 'generator').splitlines(); calls += len(x); exc += sum(q[4:].startswith(("(('", "('")) and "Error'" in q[:30] for q in x)
        diff = [(q, w) for q, w in zip(x, y) if q != w]
        if "ignored GeneratorExit" in a.stderr: b.stderr = "\n".join(l for l in b.stderr.splitlines() if l.startswith(("BAD", "LEAK")))
        if b.returncode or diff or b.stderr.strip():
            bad += 1; k = next((j for j, (u, v) in enumerate(zip(*diff[0])) if u != v), 0) if diff else 0
            print(f"MISMATCH seed={seed} exit={b.returncode} {p}\n  cpython {diff[0][0][:4]} ..{diff[0][0][max(0, k - 80):k + 120] if diff else ''}\n  fastpy  ..{diff[0][1][max(0, k - 80):k + 120] if diff else ''}\n  {b.stderr.strip()[-500:]}" if diff else f"MISMATCH seed={seed} exit={b.returncode} {p}\n  {b.stderr.strip()[-600:]}")
            if bad > 2: return 1
    print(f"ok: {calls} calls, {exc} raised" if not bad else f"{bad} modules differ")
    return bad


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
