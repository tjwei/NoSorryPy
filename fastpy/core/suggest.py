"""Premises that the compiler finds by itself: python -m fastpy.core suggest prog.py [arguments of the program]

  1. watch     the program runs once in the ordinary interpreter; the numbers with which its @native functions are called are noted, and some of the calls are kept
  2. propose   every interval and order that held in all these calls is a candidate.  What does not change the code that the compiler makes is left out, and each bound is
               moved outwards as far as the code stays the same
  3. measure   the calls that were kept run again, with the machine code in four places, without a premise, with one that says nothing, and with those that were proposed.  Only what is faster than both is suggested

What was seen in some calls is no proof for the next one.  It need not be: `assume` tests the premise when the function is called (assume.py), so that a wrong guess costs a
little time and changes no answer."""
import ast
import copy
import dis
import json
import os
import pickle
import subprocess
import sys
import tempfile
import time

from . import assume, keys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GAIN = 1.1                                           # what is less faster than this is not worth a line in the program
PLAIN = (int, float, bool, str, bytes, type(None))
PLACES = 0, 16, 32, 48                               # bytes by which the machine code is moved (be_llvm.SHIFT): the same loop can be twice as slow in one of them, so the mean counts
KEPT, ITEMS, KINDS = 2, 4_000_000, 12                # calls kept of each size; items in all calls of a function that are kept; sizes
SAFE = {"math", "typing", "fastpy", "__future__", "array", "collections", "dataclasses", "itertools", "functools", "operator", "enum"}      # modules that may be imported to measure


# ---- 1. watch
class Seen:
    """The calls of one function"""

    def __init__(self, ints, lists):
        self.ints, self.lists = sorted(ints), lists
        self.calls = self.looked = 0
        self.full = False                            # enough was seen: nobody counts any more
        self.last = 0                                # the number of the last call that was looked at
        self.spans = {}                              # ("num", n) | ("len", xs) | ("item", xs) -> [least, greatest]
        self.orders = None                           # {(a, "<=" or "<", b)} that held in every call
        self.sizes, self.items = {}, 0               # size -> [how many calls, [arguments]]
        self.odd = {}                                # parameter -> why nothing is known about it

    def look(self, args):
        """args: {parameter: value}"""
        weight, self.last = self.calls - self.last, self.calls
        self.looked += 1
        now, held, size = {}, set(), 0
        for x in self.ints:
            v = args[x]
            if type(v) is not int or not -2**63 <= v < 2**63:
                self.odd[x] = "it was no int of 64 bits"
                continue
            now["num", x] = v, v
        for x, numbers in self.lists.items():
            v = args[x]
            try:
                now["len", x] = len(v), len(v)
            except TypeError:
                self.odd[x] = f"it was {type(v).__name__}"
                continue
            size += len(v)
            if numbers and type(v) is list and v:
                if all(type(y) is int for y in v) and -2**63 <= (lo := min(v)) and (hi := max(v)) < 2**63:
                    now["item", x] = lo, hi
                else:
                    self.odd[x] = "not all its items were ints of 64 bits"
        for k, (lo, hi) in now.items():
            old = self.spans.setdefault(k, [lo, hi])
            old[:] = min(old[0], lo), max(old[1], hi)
        for a, (_, x) in now.items():
            for b, (y, _) in now.items():
                if a != b and a[0] != "len" and b[0] != "item" and (a[0] == "num" or b[0] == "len") and x <= y:
                    held.add((a, "<=", b))
                    if x < y:
                        held.add((a, "<", b))
        empty = {("item", x) for x, n in self.lists.items() if n and ("len", x) in now and now["len", x][1] == 0}      # (everything holds for the items of an empty list)
        if self.orders is None:
            self.orders, self.free = held, empty
        else:
            self.orders = {o for o in self.orders if o in held or o[0] in empty} | {o for o in held if o[0] in self.free}
            self.free &= empty
        self.keep(args, size, weight)

    def keep(self, args, size, weight):
        big = max((abs(v) for v in args.values() if type(v) is int), default=0)
        k = size.bit_length(), min(big.bit_length(), 40)
        if k not in self.sizes and len(self.sizes) >= KINDS:
            k = min(self.sizes, key=lambda o: abs(o[0] - k[0]) + abs(o[1] - k[1]))
        n = self.sizes.setdefault(k, [0, []])
        n[0] += weight
        if len(n[1]) < KEPT:
            count = [ITEMS - self.items]
            if plain(args, count):
                self.items = ITEMS - count[0]
                n[1].append(copy.deepcopy(args))
            else:
                self.odd.setdefault("", "its arguments are objects, or too large, so that the calls could not be repeated")


def plain(v, left, depth=0):
    """Is it made of numbers, text and ordinary containers only?  Counts the items"""
    t = type(v)
    if t in PLAIN:
        return True
    if t not in (list, tuple, dict, set, frozenset) or depth > 5:
        return False
    left[0] -= len(v)
    if left[0] < 0:
        return False
    return all(plain(x, left, depth + 1) for x in ([*v, *v.values()] if t is dict else v))


def watch(path, argv, out, seconds, targets):
    """Runs the program and writes what was seen of its functions; targets: {name: (names of ints, {name with a length: list of ints?})}.  (In a process of its own)"""
    import signal
    import threading
    path = os.path.abspath(path)
    seen, busy = {n: Seen(*x) for n, x in targets.items()}, threading.Lock()
    pid, mon = os.getpid(), sys.monitoring
    tool = next(k for k in (3, 4, 2, 1) if mon.get_tool(k) is None)
    mon.use_tool_id(tool, "fastpy suggest")

    def start(code, at):
        s = seen.get(code.co_qualname) if code.co_filename == path else None
        if s is None or os.getpid() != pid:
            return mon.DISABLE
        s.calls += 1
        k = s.calls
        if k > 50 and k % 61 and k & k - 1 or not busy.acquire(blocking=False):
            return None
        try:
            here = sys._getframe(1).f_locals
            s.look({x: here[x] for x in code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]})
        finally:
            busy.release()
        s.full = s.looked > 3000
        return mon.DISABLE if s.full else None

    def write(how):
        if os.getpid() == pid:
            mon.set_events(tool, 0)
            with open(out, "wb") as f:
                pickle.dump((how, {n: s.__dict__ for n, s in seen.items() if s.calls}), f)

    def late(*_):
        write("stopped")
        os._exit(0)
    mon.register_callback(tool, mon.events.PY_START, start)
    mon.set_events(tool, mon.events.PY_START)
    if seconds:
        signal.signal(signal.SIGALRM, late)
        signal.setitimer(signal.ITIMER_REAL, seconds)
    import runpy
    sys.argv = [path, *argv]
    sys.path[0] = os.path.dirname(path)
    how = "ended"
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        how = "ended" if not e.code else f"ended with {e.code}"
    except BaseException as e:
        import traceback
        traceback.print_exc()
        how = f"raised {type(e).__name__}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        write(how)


def child(code, *args, **kw):
    """Runs a function of this file in another process"""
    env = {**os.environ, **kw.pop("env", {})}
    env.pop("FASTPY_ASSUME", None)
    return subprocess.run([sys.executable, "-c", f"import sys, pickle; sys.path.insert(1, {ROOT!r}); from fastpy.core import suggest; suggest.{code}(*pickle.load(open(sys.argv[1], 'rb')))", *args], env=env, **kw)


# ---- the part of a program that a function needs
def outer(s):
    """Names of the module that a statement uses, also in annotations and in functions inside of it"""
    out, todo = set(), [compile(ast.Module([s], []), "", "exec")]
    while todo:
        c = todo.pop()
        out |= {i.argval for i in dis.get_instructions(c) if i.opname in ("LOAD_GLOBAL", "LOAD_NAME")}
        todo += [x for x in c.co_consts if hasattr(x, "co_code")]
    for x in ast.walk(s):                            # (these may be in quotes, or left as text)
        for a in (getattr(x, "annotation", None), getattr(x, "returns", None)):
            if a is not None:
                for y in ast.walk(a):
                    if isinstance(y, ast.Constant) and isinstance(y.value, str):
                        try:
                            out |= {z.id for z in ast.walk(ast.parse(y.value, mode="eval")) if isinstance(z, ast.Name)}
                        except SyntaxError:
                            pass
                    elif isinstance(y, ast.Name):
                        out.add(y.id)
    return sorted(out)


def own(tree, name):
    """The function `name` and everything it uses, as a program of its own -> (syntax tree, None) or (None, why not)"""
    top = {}
    for s in tree.body:
        if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
            top.setdefault(s.name, []).append(s)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                top.setdefault((a.asname or a.name).partition(".")[0], []).append(s)
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            for t in ast.walk(ast.Tuple(s.targets if isinstance(s, ast.Assign) else [s.target], ast.Store())):
                if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store):
                    top.setdefault(t.id, []).append(s)
        else:
            for x in ast.walk(s):
                if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                    top.setdefault(x.id, []).append(s)
    lost = assume.written(tree.body)
    todo, seen, take = [name], set(), []
    while todo:
        n = todo.pop()
        if n in seen or n not in top:
            seen.add(n)                              # (a builtin)
            continue
        seen.add(n)
        if len(top[n]) > 1:
            return None, f"`{n}` is defined more than once"
        s, = top[n]
        if isinstance(s, (ast.Import, ast.ImportFrom)):
            modules = [s.module or ""] if isinstance(s, ast.ImportFrom) else [a.name for a in s.names]
            if any(m.partition(".")[0] not in SAFE for m in modules) or getattr(s, "level", 0):
                return None, f"it uses `{n}` from another module"
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            v = s.value
            if v is None or any(isinstance(x, (ast.Call, ast.Await, ast.NamedExpr)) and not (isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("range", "list", "tuple", "len", "TypeVar")) for x in ast.walk(v)):
                return None, f"the value of `{n}` is only known when the program runs"
            if n in lost and not isinstance(v, ast.Constant):
                return None, f"the program changes `{n}`"
        elif not isinstance(s, (ast.FunctionDef, ast.ClassDef)):
            return None, f"the value of `{n}` is only known when the program runs"
        take.append(s)
        for x in ast.walk(s):
            if isinstance(x, ast.Global):
                return None, f"it uses `global {', '.join(x.names)}`"
        todo += outer(s)
    keep = {id(s) for s in take}
    always = lambda s: isinstance(s, ast.ImportFrom) and s.module in ("__future__", "fastpy", "typing") or isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__fastpy_exact__"
    return ast.Module([copy.deepcopy(s) for s in tree.body if id(s) in keep or always(s)], []), None


def with_premise(tree, name, text):
    """The program as text, where the function `name` has this premise"""
    t = copy.deepcopy(tree)
    for n in t.body:
        if isinstance(n, ast.FunctionDef) and n.name == name and text:
            for k, d in enumerate(n.decorator_list):
                if marks(d):
                    old = d.keywords if isinstance(d, ast.Call) else []
                    n.decorator_list[k] = ast.Call(ast.Name("native", ast.Load()), [], [*old, ast.keyword("assume", ast.Constant(text))])
    return ast.unparse(ast.fix_missing_locations(t)) + "\n"


def marks(d):
    """Is this decorator `native`, or `native(...)`?"""
    d = d.func if isinstance(d, ast.Call) else d
    return isinstance(d, ast.Name) and d.id == "native"


# ---- 2. propose
HIGH = [10**k for k in range(1, 18)] + [None]        # what a bound can be, from narrow to wide; None: no bound
LOW = [1, 0, *(-10**k for k in range(1, 18)), None]


class Bound:
    """One side of an interval, or an order: `where` is ("num" | "len" | "item", name)"""

    def __init__(self, where, side, steps, order=None):
        self.where, self.side, self.steps, self.at, self.order = where, side, steps, 0, order

    @property
    def value(self):
        return self.steps[self.at]

    @property
    def gone(self):
        return self.value is None

    @property
    def costly(self):
        return self.where[0] == "item"


def candidates(s):
    """Everything that held in the calls, as narrow as it is ever proposed"""
    out = []
    for k, (lo, hi) in sorted(s.spans.items(), key=lambda x: ("item", "len", "num").index(x[0][0])):
        if k[1] in s.odd:
            continue
        lows, highs = [x for x in LOW if x is None or x <= min(lo, 2 * lo)], [x for x in HIGH if x is None or x >= 2 * hi]      # (with room: the next call may have a little more)
        if k[0] == "len":                            # (a length is never negative, and below 2**48)
            lows, highs = [x for x in lows if x is None or x == 1], [x for x in highs if x is None or x < 2**48]
        out += [Bound(k, side, steps) for side, steps in (("lo", lows), ("hi", highs)) if len(steps) > 1]
    for a, o, b in sorted(s.orders or ()):
        if a[1] not in s.odd and b[1] not in s.odd:
            if o == "<=" and (a, "<", b) in s.orders:
                out.append(Bound(a, "order", ["<", "<=", None], b))
            elif o == "<=":
                out.append(Bound(a, "order", ["<=", None], b))
    return sorted(out, key=lambda b: (not b.costly, b.side != "order", b.where[0] == "num"))      # in which one is given up first


def number(v):
    return f"{'-' if v < 0 else ''}10**{len(str(abs(v))) - 1}" if abs(v) > 10**6 else str(v)


def text(bounds, taken):
    """The premise in Python; taken: names of the parameters"""
    item = next(x for x in ("x", "v", "item", *(f"x{k}" for k in range(99))) if x not in taken)
    show = lambda k: k[1] if k[0] == "num" else f"len({k[1]})" if k[0] == "len" else item
    parts = {}
    for b in bounds:
        if not b.gone:
            parts.setdefault(b.where, {}).setdefault(b.side, []).append(b)
    out = []
    for k in sorted(parts, key=lambda k: (k[0] == "item", k)):
        p, x = parts[k], show(k)
        lo = p["lo"][0].value if "lo" in p else None
        his = [f"<= {number(p['hi'][0].value)}"] if "hi" in p else []
        his += [f"{b.value} {show(b.order)}" for b in p.get("order", ())]
        tests = [f"{x} {h}" for h in his] or [x]
        if lo is not None:
            tests[0] = f"{number(lo)} <= {tests[0]}"
        out += [f"all({t} for {x} in {k[1]})" for t in tests] if k[0] == "item" else tests
    return " and ".join(out)


class Shape:
    """What the compiler makes of a function"""

    def __init__(self, tree, name):
        self.tree, self.name, self.known, self.why = tree, name, {}, None
        self.exact = any(isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__fastpy_exact__" and ast.unparse(s.value) != "False" for s in tree.body)

    def of(self, premise):
        """-> its instructions, without the constants in them, where the premise holds"""
        if premise not in self.known:
            from . import driver
            funcs, diags, _ = driver.build(with_premise(self.tree, self.name, premise), exact=self.exact)
            if funcs is None:
                self.why = next((d.message for d in diags if d.severity == "error"), "it cannot be compiled")
                self.known[premise] = None
            else:
                f = funcs[self.name] if self.name in funcs else funcs[self.name + "$body"]
                at = {id(b) for b, _ in f.given}
                here = [b for b in f.blocks if at & f.dom.get(id(b), set())] if premise and at else [b for b in f.blocks]
                self.known[premise] = tuple((i.op, str(i.mode) if i.op not in ("load", "store") else "", i.err is None) for b in here for i in b.ins)
        return self.known[premise]


def nothing(s):
    """A premise that is tested like any other, and tells the compiler nothing.  The body of the function is there twice with it, and its machine code lies elsewhere: that alone can
    make a loop a quarter faster or slower.  So a premise has to be better than this one, not only better than none"""
    x = next((x for k, x in s.spans if k == "num"), None)
    return f"{x} != 10**14 + 1" if x else next((f"len({x}) != 10**14 + 1" for k, x in s.spans if k == "len"), "")


def fewest(shape, bounds, taken, idle, seconds=8):
    """Gives up every bound that the code does not need, and moves the others outwards as long as it stays the same -> the bounds that are left"""
    if not bounds:
        return []
    goal, end = shape.of(text(bounds, taken)), time.monotonic() + seconds
    if goal is None or goal == shape.of(idle):
        return []

    def fine(b, at):
        old, b.at = b.at, at
        t = text(bounds, taken)
        if time.monotonic() < end and t and shape.of(t) == goal:
            return True
        b.at = old
        return False
    for b in bounds:
        fine(b, len(b.steps) - 1)
    left = [b for b in bounds if not b.gone]
    todo = list(left)
    while todo:                                      # (all of them by the same step, so that none takes the room of the others)
        todo = [b for b in todo if b.at + 2 < len(b.steps) and fine(b, b.at + 1)]
    return left


def propose(shape, s, taken):
    """-> premises to try, the best guess first"""
    every, out = candidates(s), []
    for bounds in ([b for b in every if not b.costly], every):      # those that are tested at once; then also what needs a look at every item
        bounds = fewest(shape, [copy.copy(b) for b in bounds], taken, nothing(s))
        if bounds:
            out.append(text(bounds, taken))
            for b in bounds:
                b.at = 0
            out.append(text(bounds, taken))          # (with a narrow interval LLVM sometimes finds more)
    return list(dict.fromkeys(x for x in out if x))


# ---- 3. measure
def contents(v, depth=0):
    """What can be compared of a result: numbers and text, also inside of containers and of objects of native classes; of other objects only the type"""
    t = type(v)
    if t in PLAIN:
        return repr(v)
    if depth > 200:                                  # (or it refers to itself)
        return "..."
    if isinstance(v, dict) or t.__name__.startswith("ndict"):
        return "dict", [(contents(a, depth + 1), contents(b, depth + 1)) for a, b in v.items()]
    if isinstance(v, (set, frozenset)):
        return "set", sorted(map(str, (contents(x, depth + 1) for x in v)))
    if isinstance(v, (list, tuple)) or t.__name__.startswith("nlist"):
        return "items", [contents(x, depth + 1) for x in v]
    return t.__qualname__, [contents(getattr(v, f, None), depth + 1) for f in getattr(t, "__fp_fields__", ())]


def measure(out, name, paths, sizes, kinds, seconds):
    """Writes {"times": [ns for all calls, one for each path], "holds": .., "wrong": ..}.  (In a process of its own)"""
    import importlib.util
    from .._build import base
    fs = []
    for k, p in enumerate(paths):
        spec = importlib.util.spec_from_file_location(f"suggest_{k}", p)
        m = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        fs.append(getattr(m, name))
    typed = base().nlist_types

    def given(args):
        """Fresh arguments, lists as native code would hand them on (else most of the time goes into copying them)"""
        return [typed[kinds[x]](v) if x in kinds and type(v) is list else copy.deepcopy(v) for x, v in args.items()]

    def call(f, a):
        try:
            return f(*a), None
        except Exception as e:
            return None, type(e).__name__
    clock, total, skipped, end = time.perf_counter_ns, [0.0] * len(fs), 0, time.monotonic() + seconds
    calls = [(n / len(kept), args) for n, kept in sizes for args in kept]
    share = seconds / max(1, len(calls))
    for weight, args in calls:
        ends = []
        for f in fs:
            a = given(args)
            r = call(f, a)
            ends.append(contents((r, a)))
        if any(x != ends[0] for x in ends):
            with open(out, "w") as f:
                json.dump({"wrong": repr(args)[:300]}, f)
            return
        fresh = contents(given(args)) != contents(a) or r[1]  # it changes its arguments: each call needs new ones
        best, until, rounds = [float("inf")] * len(fs), time.monotonic() + share, 0
        kept = given(args)
        reps = 1
        if not fresh:
            t = clock()
            call(fs[0], kept)
            reps = max(1, min(2000, 200_000 // max(1, clock() - t)))
        while rounds < 5 or rounds < 60 and time.monotonic() < until:
            for k in range(len(fs)):
                j = (k + rounds) % len(fs)
                a, f = given(args) if fresh else kept, fs[j]
                if r[1]:
                    t = clock()
                    call(f, a)
                    t = clock() - t
                else:
                    t = clock()
                    for _ in range(reps):
                        f(*a)
                    t = clock() - t
                best[j] = min(best[j], t / reps)
            rounds += 1
            if time.monotonic() > end + 2 * seconds:
                break
        for k, t in enumerate(best):
            total[k] += weight * t
    with open(out, "w") as f:
        json.dump({"times": total}, f)


def timed(tree, name, premises, s, scratch, seconds):
    """-> the answer of measure() for the program without a premise and with each of these"""
    paths = []
    for k, p in enumerate(["", *premises]):
        paths.append(os.path.join(scratch, f"{name}_{k}.py"))
        with open(paths[-1], "w") as f:
            f.write(with_premise(tree, name, p))
    n = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    kinds = {a.arg: {"list[int]": "i", "list[float]": "d"}.get(ast.unparse(a.annotation)) for a in [*n.args.posonlyargs, *n.args.args] if a.annotation}
    job, out = os.path.join(scratch, name + ".pickle"), os.path.join(scratch, name + ".json")
    with open(job, "wb") as f:
        pickle.dump((out, name, paths, [x for x in s.sizes.values() if x[1]], {x: c for x, c in kinds.items() if c}, seconds / len(PLACES)), f)
    every = []
    for shift in PLACES:
        if os.path.exists(out):
            os.unlink(out)
        try:
            r = child("measure", job, env={"FASTPY_MODE": "native", "FASTPY_SHIFT": str(shift)}, capture_output=True, text=True, timeout=60 + 10 * seconds)
        except subprocess.TimeoutExpired:
            return {"failed": "it took too long"}
        try:
            with open(out) as f:
                t = json.load(f)
        except OSError:
            return {"failed": (r.stderr.strip().splitlines() or [f"it ended with {r.returncode}"])[-1]}
        if "times" not in t:
            return t
        every.append(t["times"])
    return {"times": [sum(x) / len(every) for x in zip(*every)]}


def choose(plain, idle, *times):
    """-> (which premise, the time to compare it with, its time)"""
    k = next(k for k, x in enumerate(times) if x <= min(times) * 1.15)      # the earlier ones are more general: a later one has to be clearly faster
    return k, min(plain, idle), times[k]


# ---- all together
class Result:
    def __init__(self, name, line, why=None):
        self.name, self.line, self.why = name, line, why
        self.premise, self.gain, self.calls, self.more, self.before, self.after = None, None, 0, False, None, None

    def __str__(self):
        calls = f"{'more than ' * self.more}{self.calls} call{'s' * (self.calls != 1)}"
        if self.premise:
            return f"{self.name}: {self.gain:.1f}x as fast ({calls}, {span(self.before)} -> {span(self.after)})\n    @native(assume=\"{self.premise}\")"
        return f"{self.name}: nothing suggested: {self.why}" + (f" ({calls})" if self.calls else "")


def span(ns):
    return next(f"{ns / k:.3g} {u}" for k, u in ((1e9, "s"), (1e6, "ms"), (1e3, "us"), (1, "ns")) if ns >= k or u == "ns")


def targets(tree):
    """{function: its node} for those that can get a premise, {function: (line, why not)}"""
    good, bad = {}, {}
    classes = {c.name for c in tree.body if isinstance(c, ast.ClassDef) and any(marks(d) for d in c.decorator_list)}
    for name, n in assume.functions(tree):
        d = next((d for d in n.decorator_list if marks(d)), None)
        if name.partition(".")[0] in classes and "." in name:
            bad[name] = n.lineno, "it is a method, whose calls cannot be repeated"
        elif d is None:
            continue
        elif isinstance(d, ast.Call) and any(k.arg == "assume" for k in d.keywords):
            bad[name] = n.lineno, "it has a premise already"
        elif n.args.vararg or n.args.kwarg or n.args.kwonlyargs:
            bad[name] = n.lineno, "it has *args, **kwargs or parameters that need a name"
        elif not any(assume.parameters(n, False)):
            bad[name] = n.lineno, "it has no parameter that is an int or has a length"
        else:
            good[name] = n
    return good, bad


def suggest(path, argv=(), seconds=60, only=None, budget=2.0, log=lambda x: None):
    """-> [Result], how the program ended"""
    with open(path) as f:
        src = f.read()
    tree = ast.parse(src, path)
    good, bad = targets(tree)
    results = [Result(n, line, why) for n, (line, why) in bad.items() if not only or n in only]
    good = {n: x for n, x in good.items() if not only or n in only}
    if not good:
        return results, "was not run"
    with tempfile.TemporaryDirectory(prefix="fastpy_suggest_") as d:
        job, out = os.path.join(d, "watch.pickle"), os.path.join(d, "seen.pickle")
        with open(job, "wb") as f:
            pickle.dump((path, list(argv), out, seconds, {n: assume.parameters(x, False) for n, x in good.items()}), f)
        log(f"{path}: running it once in the ordinary interpreter")
        child("watch", job, env={"FASTPY_MODE": "off"}, stdout=sys.stderr)
        try:
            with open(out, "rb") as f:
                how, seen = pickle.load(f)
        except OSError:
            return results + [Result(n, x.lineno, "the program ended before it could be looked at") for n, x in good.items()], "was lost"
        for name, n in good.items():
            r = Result(name, n.lineno)
            results.append(r)
            if name not in seen:
                r.why = "it was not called"
                continue
            s = Seen.__new__(Seen)
            s.__dict__.update(seen[name])
            r.calls, r.more = s.calls, s.full
            part, r.why = own(tree, name)
            r.why = r.why or not any(k[1] for _, k in s.sizes.items()) and s.odd.get("", "no call could be kept") or safe(part, name)
            if r.why:
                continue
            log(f"{name}: looking for premises")
            shape = Shape(part, name)
            taken = {a.arg for a in ast.walk(n) if isinstance(a, ast.arg)} | {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
            if shape.of("") is None:
                r.why = f"it cannot be compiled: {shape.why}"
                continue
            premises = propose(shape, s, taken)
            if not premises:
                r.why = "no premise that held changes the code"
                continue
            log(f"{name}: measuring {len(premises)} premises")
            t = timed(part, name, [nothing(s), *premises], s, d, budget)
            if "times" not in t:
                r.why = f"it could not be measured: {t['failed']}" if "failed" in t else f"WRONG ANSWER with a premise, please report this: {name}({t['wrong']})"
                continue
            if not all(t["times"]):
                r.why = "no call could be measured"
                continue
            k, r.before, r.after = choose(*t["times"])
            gain = r.before / r.after
            if gain < GAIN:
                r.why = f"the best premise is not worth it, {gain:.2f}x as fast"
            else:
                r.premise, r.gain = premises[k], gain
    return sorted(results, key=lambda r: r.line), how


def safe(tree, name):
    """Can it be called again, just to look how long it takes?  -> None, or why not.  This is a claim like the others: it is proved that no code of Python runs"""
    from ..theorems import claims
    p = claims.read(ast.unparse(keys.back(tree)))
    whys = [p.ask(c, name).why for c in ("no_python", "no_side_effect")]
    if all(whys):
        return f"calling it again, to measure it, might do something else too: {whys[0][0][1]}"
    return None


def write(path, results):
    """Puts the premises into the file, and changes nothing else in it -> how many"""
    with open(path, newline="") as f:
        src = f.read()
    lines, done = src.splitlines(True), 0
    nodes = dict(assume.functions(ast.parse(src)))
    for r in results:
        if not r.premise:
            continue
        d = next(d for d in nodes[r.name].decorator_list if marks(d))
        new = f'assume="{r.premise}"'
        k = d.end_lineno - 1
        raw = lines[k].encode()
        if isinstance(d, ast.Call):                  # native(...) -> native(..., assume="...")
            head = raw[:d.end_col_offset - 1].rstrip()
            put = head + (b"" if head.endswith((b"(", b",")) else b", ") + new.encode() + raw[d.end_col_offset - 1:]
        else:
            put = raw[:d.end_col_offset] + f"({new})".encode() + raw[d.end_col_offset:]
        lines[k] = put.decode()
        done += 1
    text_ = "".join(lines)
    ast.parse(text_)
    if done:
        with open(path, "w", newline="") as f:
            f.write(text_)
    return done


def main(argv):
    import argparse
    p = argparse.ArgumentParser("python -m fastpy.core suggest", description="Runs the program once, and looks for premises that make its @native functions faster.")
    p.add_argument("--write", action="store_true", help="put them into the file")
    p.add_argument("--only", type=lambda x: x.split(","), help="only these functions")
    p.add_argument("--seconds", type=float, default=60, help="stop the program after this time (60; 0: never)")
    p.add_argument("--json", action="store_true")
    p.add_argument("file")
    p.add_argument("arguments", nargs=argparse.REMAINDER, help="for the program")
    a = p.parse_args(argv)
    results, how = suggest(a.file, a.arguments, a.seconds, a.only, log=lambda x: print(x, file=sys.stderr))
    if how not in ("ended", "was not run"):
        print(f"{a.file}: the program {how}" + (f" after {a.seconds:g} s; what was seen until then is used" if how == "stopped" else ""), file=sys.stderr)
    if a.json:
        print(json.dumps([r.__dict__ for r in results], indent=1))
    else:
        for r in results:
            print(f"{a.file}:{r.line}: {r}")
        if not results:
            print(f"{a.file}: it has no @native function" + (" with this name" if a.only else ""))
        found = [r for r in results if r.premise]
        if found and a.write:
            print(f"{a.file}: {write(a.file, found)} premises written")
        elif found:
            print("\nwithout a change to the file (or with --write):\n    FASTPY_ASSUME='" + "; ".join(f"{r.name}: {r.premise}" for r in found) + "'")
    if a.json and a.write:
        write(a.file, results)
    return any("WRONG ANSWER" in (r.why or "") for r in results)
