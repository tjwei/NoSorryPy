"""Code that is out of date while it runs.

Compiled code takes functions, methods, module variables, class attributes and builtins as constants.  When one of them changes, the code is thrown away,
but a call that is running still has it.  So after anything that can run code nobody knows (a call of an object, `==` of objects, a __del__ ...), the next
statement first tests a flag that belongs to this machine code (be_llvm: @stale, set by Unit.invalidate).  If it is set, Python does the rest of the
function, see resume.py; so do the functions that wait for its result, when it comes back to them.

Where Python cannot take over (in the middle of a comprehension, in a function with a lambda ...), functions, methods and constants are looked up as Python
does it, if the flag is set (Lower.looked_up).  Not so: builtins, operators of classes and __init__."""
from . import passes, resume
from .ir import BOOL, FLOAT, INT, NONE, STR, Block, Const, head, is_ref

SIMPLE = tuple(getattr(resume.ast, x) for x in "Assign AnnAssign AugAssign Return Expr If While For With Assert".split())


def later(L, e):
    """Is something looked up, called or used through its class after e in the present statement?"""
    end = e.end_lineno, e.end_col_offset
    return any(uses(L, n) and (n.lineno, n.col_offset) >= end for p in resume.parts(L.at.stmt) if p is not None for n in resume.ast.walk(p) if hasattr(n, "lineno"))


def uses(L, n):
    """Does the code for the expression n rely on something that can be replaced?"""
    ast = resume.ast
    if L.m.calls.get(id(n), ("",))[0] == "helper":
        return False
    if isinstance(n, (ast.Call, ast.Attribute, ast.Lambda, ast.JoinedStr)):
        return True
    if isinstance(n, ast.Name):
        return isinstance(n.ctx, ast.Load) and "'" not in n.id and n.id not in L.sig.locals and n.id not in L.names
    return isinstance(n, ast.expr) and head(L.plain(L.ty_or_none(n) or INT)) in ("obj", "any")


def statement(L, s):
    """The same for a statement (what it tests, if it has others inside)"""
    ast = resume.ast
    return not isinstance(s, SIMPLE) or isinstance(s, ast.With) or any(uses(L, n) for p in resume.parts(s) if p is not None for n in ast.walk(p))


KINDS = {"python", "value", "extern", "dynamic"}         # of what check.py notes in Module.calls: may run code nobody knows
HARMLESS = {"len", "abs", "min", "max", "round", "str", "int", "float", "repr", "bool", "divmod", "pow", "range", "ord", "chr", "isinstance"}
COMP = resume.ast.ListComp, resume.ast.SetComp, resume.ast.DictComp, resume.ast.GeneratorExp


def unknown(m, n):
    """Is n an operation that is left to Python, other than one that only looks at numbers and the like?"""
    ast = resume.ast
    c = m.calls.get(id(n), ("",))
    if c[0] not in KINDS and not (c[0] == "chain" and "dynamic" in c):
        return False
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in HARMLESS and all(m.types.get(id(a)) in (INT, FLOAT, BOOL, STR) for a in n.args):
        return False
    return True


def loud(m, n):
    """May the expression n itself run such code?  (Not certain: Planner removes what turns out to be needless.)"""
    from .driver import called
    if not hasattr(m, "loud"):
        m.loud, old = {x for x, s in m.funcs.items() if any(unknown(m, k) for k in resume.ast.walk(s.node))}, None
        calls = {x: called(m, s.node) for x, s in m.funcs.items()}
        while old != (old := len(m.loud)):
            m.loud |= {x for x, c in calls.items() if c & m.loud}
    return unknown(m, n) or any(getattr(s, "name", None) in m.loud for s in m.calls.get(id(n), ("",))[1:])


def doubt(L, s):
    """May something be replaced in the middle of the statement s (or before it, if Python can never take over) so that a later part of it is wrong?"""
    ast = resume.ast
    if (L.sig.view or L.sig.name) in L.m.plain:
        return False
    if L.stuck is None:
        L.stuck = any(isinstance(t, tuple) and head(t) == "buf" for t in L.f.locals.values()) or any(isinstance(n, (ast.Lambda, ast.FunctionDef)) and n is not L.sig.node for n in ast.walk(L.sig.node))
        loud(L.m, None)
        L.stuck = L.stuck and L.sig.name in L.m.loud
    if L.stuck:
        return True
    ps = [p for p in resume.parts(s) if p is not None] if isinstance(s, SIMPLE) else []
    if L.m.exact:                                    # (elsewhere it can, or the function stays in Python)
        ps = [n for p in ps for n in ast.walk(p) if isinstance(n, COMP)]
    return any(loud(L.m, n) for p in ps for n in ast.walk(p))


def quiet(t, classes, calm):
    """Can a t go away without running a __del__?  calm: {class -> the answer}, for what is known already"""
    from .exact import plain_type
    if plain_type(t):
        return True
    if not isinstance(t, tuple) or t[0] not in ("obj", "list", "dict", "set", "frozenset", "opt", "tuple", "rec"):
        return False
    if t[0] != "obj":
        return all(quiet(x, classes, calm) for x in t[1:])
    if t[1] not in classes:
        return False
    if t[1] not in calm:
        calm[t[1]] = True
        calm[t[1]] = all("__del__" not in c.methods and all(quiet(u, classes, calm) for _, u in c.fields.values()) for x in classes[t[1]].below() for c in x.mro())
    return calm[t[1]]


class Planner:
    def __init__(self, funcs, sums, bad, make, classes, taken):
        """make(name): the exact.Function that tells where Python can take over; taken: ids of calls after whose failure it does so already"""
        from .exact import can_resume
        self.funcs = {n: f for n, f in funcs.items() if n not in bad and f.lower and f.lower.sig}
        self.sums, self.classes, self.taken = sums, classes, taken
        self.F = {n: make(n) for n in self.funcs}
        self.can = {n for n, f in self.funcs.items() if can_resume(f)}
        for F in self.F.values():
            F.allow = True
        self.calm = {}                               # class -> does nothing happen when an object of it goes away?
        self.hard = set()                            # functions whose callers cannot all go on with a result of another type
        self.loud = set()                            # functions that may run code nobody knows

    def quiet(self, t):
        return quiet(t, self.classes, self.calm)

    def runs(self, n, i):
        """May the instruction i of the function n run code nobody knows?"""
        from .exact import CHANGES
        E = self.F[n].eff
        if i.op == "call":
            return i.mode in self.loud or i.mode not in self.funcs
        if i.op == "rt" and i.mode == "pd_set" and E.module(i.args[0]) and E.tame(i.args[-1]):
            return False                             # a module variable that this code counts with
        if i.op == "release" or i.op == "rt" and i.mode in CHANGES:
            v = i.args[0]
            if is_ref(v.ty) and not self.quiet(v.ty) and not E.tame(v):
                return True
        if i.op == "release":
            return False
        old, E.runs = E.runs, False
        E.changes(i)
        r, E.runs = E.runs, old
        return r

    def plan(self):
        """-> {function: [(instruction, the calls that are done then)]}, for the tests that are needed; the others are removed"""
        old = None
        while old != (old := len(self.loud)):
            for n, f in self.funcs.items():
                if n not in self.loud and any(self.runs(n, i) for b in f.blocks for i in b.ins):
                    self.loud.add(n)
        out = {}
        for n, f in self.funcs.items():
            tests = {id(i): self.F[n].resumable(i) if n in self.can else None for b in f.blocks for i in b.ins if i.op == "raiseif" and i.mode == "stale"}
            asks = {id(i) for b in f.blocks for i in b.ins if i.op == "rt" and i.mode == "stale"}
            wanted = self.needed(n, {k for k, c in tests.items() if c is not None}, asks) if asks else ()
            out[n] = [(i, tests[id(i)]) for b in f.blocks for i in b.ins if id(i) in wanted and id(i) in tests]
            for b in f.blocks:
                gone = {i.args[0].n for i in b.ins if id(i) in tests and id(i) not in wanted}        # (nobody else looks at that)
                b.ins = [i for i in b.ins if (id(i) not in tests or id(i) in wanted) and not (i.dst and i.dst.n in gone)]
                for i in b.ins:
                    if id(i) in asks and id(i) not in wanted:
                        i.op, i.mode, i.args = "copy", None, [Const(False, BOOL)]
            if asks:
                passes.prune(f)
        # what Python returns may be of another type, or too large: then the callers have to go on in Python, too
        done, todo = set(), [n for n, p in out.items() if p]
        while todo:
            n = todo.pop()
            if n in done or self.funcs[n].ret == NONE or self.funcs[n].lower.sig.gen:
                continue
            done.add(n)
            sites = [(m, i, self.F[m].resumable(i, True) if m in self.can else None) for m, f in self.funcs.items() for b in f.blocks for i in b.ins if i.op == "call" and i.mode == n and id(i) not in self.taken]
            if any(c is None for _, _, c in sites) or self.sums[n].odd:
                self.hard.add(n)
                continue
            for m, i, c in sites:
                out[m].append((i, c))
                todo.append(m)
        return out

    def needed(self, n, tests, asks):
        """Those tests, and those places where the flag is read, before which something unknown may have run since the test before"""
        f = self.funcs[n]
        start, todo, out = {id(f.blocks[0]): f.lower.sig.gen is not None and bool(f.lower.sig.gen)}, [f.blocks[0]], set()
        run = {id(b): [id(i) in tests or (None if not self.runs(n, i) else False) for i in b.ins] for b in f.blocks}       # True: a test, False: runs something, None: neither

        def go(a, s):
            if id(a) not in start or s and not start[id(a)]:
                start[id(a)] = s
                todo.append(a)
        while todo:
            b = todo.pop()
            s = start[id(b)]
            for i, k in zip(b.ins, run[id(b)]):
                if s and id(i) in asks:
                    out.add(id(i))
                if k and s:
                    out.add(id(i))
                    s = False
                elif k is False:
                    s = True
                if i.err and i.err.caught:
                    go(i.err, s)
            for a in b.term.args:
                if isinstance(a, Block):
                    go(a, s)
        return out
