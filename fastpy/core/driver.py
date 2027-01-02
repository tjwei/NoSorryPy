"""Ties the stages together: check(), load() and the command line."""
import array
import ast
import builtins
import ctypes
import functools
import os
import sys
import types

from . import apart, assume, bare, blind, borrow, defaults, empty, exact, frames, free, fuse, generators, hand, ir, keys, once, parallel, passes, push, records, region, resume, stack, twin
from .check import MODULE, Diag, Module, Sig
from .lower import Entry, Lower
from ..theorems import rules as theorems


class CheckFailed(Exception):
    def __init__(self, diags):
        self.diags = diags
        super().__init__("\n" + "\n".join(map(str, diags)))


PARALLEL = os.environ.get("FASTPY_PARALLEL") == "1"      # share every loop for which that is possible, not only where @native(parallel=True) asks for it
CHECK = os.environ.get("FASTPY_CHECK_RANGES") == "1"      # test at run time what the analysis says about every number


class Funcs(dict):
    """name -> Func, and the table of objects that they refer to"""


def wide_type(t):
    """Is a t a native list or dict of ints?  Python may put larger numbers into it, and then it has another type."""
    t = t[1] if ir.is_opt(t) else t
    return isinstance(t, tuple) and (t[0] == "list" and t[1] == ir.INT or t[0] == "dict" and "i" in ir.dict_kinds(t))


def called(m, node):
    """Names of the compiled functions that may be called in `node`"""
    out = set()
    for n in ast.walk(node):
        c = m.calls.get(id(n))
        if c and c[0] == "python" and isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            out |= {s.name for _, s in m.guess(n)}
        for s in c[1:] if c else ():
            if isinstance(s, Sig):
                out.add(s.name)
                if s.cls:                            # or one that replaces it in a class below
                    out |= {b.methods[s.node.name].name for b in s.cls.below() if b.methods.get(s.node.name)}
    return out


GOALS = {"no_side_effect", "no_python", "no_gil", "known_types", "parallel", "consistent", "thread_safe"}      # what @native(...) can ask for, see theorems/claims.py


def goals(tree):
    """@native(no_python=True) is @native, and something to prove; `with no_python:` is what is in it, and the same for these lines.
    The names are kept in the function's node: fp_goals = [(name, None or (first line, last line))]"""
    def blocks(body, found):
        out = []
        for s in body:
            for x in ("body", "orelse", "finalbody"):
                if getattr(s, x, None) and not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    setattr(s, x, blocks(getattr(s, x), found))
            for h in getattr(s, "handlers", ()):
                h.body = blocks(h.body, found)
            if isinstance(s, ast.With) and all(isinstance(i.context_expr, ast.Name) and i.context_expr.id in GOALS & named and i.optional_vars is None for i in s.items):
                found += [(i.context_expr.id, (s.body[0].lineno, s.end_lineno)) for i in s.items]
                out += s.body
            else:
                out.append(s)
        return out
    named = {a.name for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "fastpy" for a in n.names if a.asname in (None, a.name)}
    owner, wished = {id(d): c.name for c in tree.body if isinstance(c, ast.ClassDef) for d in c.body}, assume.wishes()
    for n in [*tree.body, *(d for c in tree.body if isinstance(c, ast.ClassDef) for d in c.body)]:
        if not isinstance(n, ast.FunctionDef):
            continue
        found, texts, method, wrong = [], [], n not in tree.body, []
        for k, d in enumerate(n.decorator_list):
            if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "native" and "native" in named and not d.args:
                wrong += [(x.value.lineno, "no-such-goal", f"@native cannot promise {x.arg or '**'}; it can: {', '.join(sorted(GOALS))}" if x.arg not in GOALS | {"assume"} else
                           f"{x.arg}= needs a constant here, or nobody knows before the program runs what is to be proved") for x in d.keywords if x.arg not in GOALS | {"assume"} or not isinstance(x.value, ast.Constant)]
                d.keywords = [x for x in d.keywords if x.arg in GOALS | {"assume"} and isinstance(x.value, ast.Constant)]
                n.decorator_list[k] = d.func
                found += [(x.arg, None) for x in d.keywords if x.value.value and x.arg != "assume"]
                texts += [(str(x.value.value), x.value.lineno) for x in d.keywords if x.arg == "assume"]
                if method:                           # (a method: it is the class that is @native)
                    n.decorator_list[k] = None
        n.decorator_list = [d for d in n.decorator_list if d is not None]
        if named & GOALS:
            n.body = blocks(n.body, found)
        if found:
            n.fp_goals = found
        name = f"{owner[id(n)]}.{n.name}" if method else n.name
        texts += [(t, n.lineno) for t in wished.get(name, ())]
        if texts or any(isinstance(s, ast.Assert) for s in n.body[:2]):
            assume.put(n, texts, method)
        if wrong:
            n.fp_bad = getattr(n, "fp_bad", []) + wrong
    return tree


class Everything:
    def __contains__(self, x):
        return True

    def __ior__(self, x):
        return self


noted = None                                         # explain.py wants to see what comes out


def build(src, file="<source>", optimize=True, meaning=False, methods=None, chosen_fns=None, **kw):
    """source or syntax tree -> (functions of IR, or None when there are errors; diagnostics; Module)

    meaning: only what the source says, without what the compiler adds (Python taking over, tests for code that is out of date): this is what is proved"""
    try:
        source = tree = records.expand(goals(ast.parse(src, file))) if isinstance(src, str) else src
    except SyntaxError as e:
        return None, [Diag("syntax", e.lineno or 1, (e.offset or 1) - 1, e.msg, file=file)], None
    keys.simplify(tree)
    tree, methods, defaulted = defaults.simplify(tree, kw.get("values"), methods)
    if kw.get("exact") and not meaning:
        from . import inner
        tree = inner.transform(tree, file, kw.get("chosen"), kw.get("values"), methods)
    m = Module(tree, file, **kw)
    m.watched |= {x for x in defaulted if "." not in x}
    m.outside |= {("collections", x.partition(".")[2]) for x in defaulted if "." in x}
    wanted = {k: n for k, n in assume.functions(tree) if getattr(n, "fp_goals", None)} if not meaning else {}
    for k, n in assume.functions(tree):
        for line, code, why in getattr(n, "fp_bad", ()) if k in m.funcs else ():
            m.error(code, types.SimpleNamespace(lineno=line, col_offset=0), f"'{k}': {why}")
    m.plain, m.doubted = Everything() if meaning else set(), set()                # functions that look nothing up again when they are out of date, see stale.py; those that do
    m.table, m.keep = {}, []                         # objects the code refers to; syntax nodes made by the lowering

    def failed(names=None):
        nonlocal tree
        """Once more, with numbers of any size, or objects only, in the functions that did not work (see Checker.big): what is slow there is better than nothing"""
        boxed = m.boxed
        if m.exact and not meaning and isinstance(boxed, dict):
            fns = {n: k for n, k in assume.functions(tree) if n in m.funcs}
            where = lambda ds: {n for d in ds if d.severity == "error" for n, k in fns.items() if k.lineno <= d.line <= k.end_lineno}
            names = names if names is not None else where(m.diags)
            whole = {**dict(assume.functions(source)), **{n: x[0] for n, x in (methods or {}).items()}}
            undone = [whole[n] for n in names if n in whole and keys.undo(source, whole[n])]
            if undone:                               # with a key that is a function of Python, as it was written
                r = build(source, file, optimize, meaning, methods, chosen_fns, **{**kw, "boxed": dict(boxed)})
                if r[0] is not None:
                    return r
                for d in undone:
                    keys.redo(source, d)
                tree = inner.transform(source, file, kw.get("chosen"), kw.get("values"), methods)
            again = {n: 1 if d == 0 and n in bad_ints else 2 for n in names if (d := boxed.get(n, 0)) < 2}
            if again:
                boxed.update(again)
                r = build(source, file, optimize, meaning, methods, chosen_fns, **{**kw, "boxed": boxed})
                if r[0] is not None:
                    return r
                bad = where(r[1])                    # the first errors say more
                first = [d for d in m.diags if d.severity == "error" and where([d]) & bad]
                return None, first + [d for d in r[1] if not (d.severity == "error" and where([d]) <= where(first))] if first else r[1], m
        return None, m.diags, m
    first = lambda ns: {n.removesuffix(blind.VIEW) for n in ns}         # (the functions that these versions belong to)
    bad_ints = set()
    if any(d.severity == "error" for d in m.diags):
        return failed()
    calls = {n: called(m, s.node) for n, s in m.funcs.items()}

    def reaches(a, b):
        seen, todo = set(), [a]
        while todo:
            for c in calls[todo.pop()] - seen:
                seen.add(c)
                todo.append(c)
        return b in seen
    known = list(m.diags)

    def lowered(old=None, again=()):
        """old: the functions as they were made before; again: those that are different now"""
        if old is None:
            m.diags[:] = known
        funcs = Funcs()
        funcs.table = m.table
        for n, s in {**m.funcs, **m.views}.items():
            if old is not None and n not in again:
                funcs[n] = old[n]
                continue
            L = Lower(m, s, reaches(s.name, s.name))
            f = funcs[n] = L.f
            f.given = L.given
            passes.prune(f)
            if s.ret != ir.NONE and not (s.auto and s.gen) and any(b is L.falls_off for b in f.blocks):
                m.error("missing-return", s.node, f"'{n}' can end without returning a value of type {ir.show(s.ret)}")

            def report(x, line, never):
                at = types.SimpleNamespace(lineno=line, col_offset=0)
                m.error("unbound", at, f"'{x}' is used before it has a value" if never else f"'{x}' may not have a value here", severity="error" if never else "warning")
            passes.resolve_unbound(f, report)
            passes.prune(f)
        m.diags.sort(key=lambda d: (d.line, d.col))
        if any(d.severity == "error" for d in m.diags):
            return None
        for n, f in funcs.items() if not meaning else ():
            if old is None or n in again:
                passes.items(f, funcs)
        return funcs
    blind.find(m)
    funcs = lowered()
    if meaning:
        return funcs, m.diags, m
    if funcs is None:
        return failed()
    if wanted.keys() & m.funcs.keys():
        from ..theorems import claims
        fs, _, m2 = build(tree, file, meaning=True, **{**kw, "exact": False})
        p = claims.Program(fs, m2, nodes=dict(assume.functions(tree))) if fs is not None else None
        for n in wanted.keys() & m.funcs.keys() if p else ():
            for goal, lines in wanted[n].fp_goals:
                if goal == "parallel" and m.strided:     # (buffers whose items have gaps: these calls are done by one thread)
                    continue
                for line, why in p.ask(goal, n, lines).why:
                    m.error("not-proved", types.SimpleNamespace(lineno=line or wanted[n].lineno, col_offset=0), f"'{n}' was to have {goal.replace('_', ' ')}, but {why}" if goal[:3] == "no_" else f"'{n}' was to be {goal}, but {why}" if goal == "parallel" else f"'{n}' was to have {goal.replace('_', ' ')}, but {why}")
        if any(d.severity == "error" for d in m.diags):
            return None, m.diags, m
    if m.exact:
        kinds = {n: c for n, c in m.classes.items() if n != MODULE}
        memo = {}
        doubted = {n for n in m.doubted if n not in m.boxed}         # (those can also stay in Python)
        m.sums, bad, m.fields = exact.analyse(funcs, m.table, kinds, m.seen, memo, doubted)
        if bad.keys() & doubted:                     # better without that than not compiled
            m.plain |= bad.keys() & doubted
            before, funcs = funcs, lowered(funcs, bad.keys() & doubted)
            made = {n for n, f in before.items() if f is not funcs[n]}
            for k in [k for k in memo if k in {id(before[n]) for n in made} or isinstance(k, tuple) and k[0] in made]:         # (it goes by where they are, or by name)
                del memo[k]
            m.sums, bad, m.fields = exact.analyse(funcs, m.table, kinds, m.seen, memo)
        for n, why in bad.items():
            m.error("inexact", (m.funcs.get(n) or m.views[n]).node, f"'{n.removesuffix(blind.VIEW)}' may not give Python's answer: {why}")
        if bad:
            bad_ints |= first(bad)
            return failed(first(bad))
    elif m.soft:
        m.sums = exact.outdated(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE})
    if chosen_fns and m.exact and frames.ON:
        framed = frames.functions(chosen_fns, m.funcs, kw["values"])
        for n in framed:
            funcs[n].loud = m.sums[n].runs
    if optimize:
        if not m.exact:                              # (else it is done)
            for f in funcs.values():
                passes.ranges(f)
        shared = {n for n in m.funcs if not m.funcs[n].gen and (PARALLEL or any(g == "parallel" for g, _ in getattr(wanted.get(n), "fp_goals", ())))}
        if shared and theorems.proved("parallel"):
            done = parallel.share(funcs, shared)
            for n in shared - done.keys():
                if not m.strided and any(g == "parallel" for g, _ in getattr(wanted.get(n), "fp_goals", ())):
                    m.error("not-proved", wanted[n], f"'{n}' was to be parallel, but none of its loops could be shared")
            if any(d.severity == "error" for d in m.diags):
                return None, m.diags, m
        if theorems.proved("fuse"):
            m.fused, m.apart = fuse.fuse(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE}, m.exact)
        ok = passes.keep_lists(funcs)
        for f in funcs.values():
            passes.version_loops(f, ok)
            if CHECK:
                passes.check_ranges(f)
    gens = {n for n, s in m.funcs.items() if s.gen}
    parts = {n: generators.Parts(funcs[n]) for n in m.funcs if n in gens}
    names = {n: m.table.setdefault(("const", "str", ".".join(n.split("-")[:-1]) if "-" in n else n), len(m.table)) for n in m.funcs if n in gens}      # (in this order: the same program gives the same code in each run)
    if optimize and gens and theorems.proved("push"):
        push.push(funcs, parts, names)
    what = {k: key for key, k in m.table.items() if key[0] == "resume"}
    if what:
        k = m.table.setdefault(("const", "Unset", resume.UNSET), len(m.table))
        for f in funcs.values():
            resume.hand_over(f, what, k)
            empty.sweep(f)
    for n in parts:
        f = funcs.pop(n)
        f.name = n + "$body"
        funcs[n + "$new"], funcs[f.name] = generators.maker(f, parts[n], n, names[n]), f
        generators.split(f, parts[n])
    for n, s in m.funcs.items():
        funcs[n + "$entry"] = e = Entry(m, s, m.exact and m.sums[n].resumes and exact.BIG in m.sums[n].sinks).f
        if m.exact:
            exact.guard(e, m.sums)
    for f in funcs.values() if gens else ():
        generators.called(f, gens)
    if optimize and APART and theorems.proved("apart"):
        m.taken_apart = apart.apart(funcs, m.table, {*gens, *(n + "$body" for n in gens)})
    if optimize and theorems.proved("bare"):
        m.bare = bare.bare(funcs, m.table, gens)
    if optimize and theorems.proved("once"):
        m.once = once.once(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE}, gens)
    if optimize and theorems.proved("stack"):
        m.placed = stack.place(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE}, theorems.proved("lend"))
    if optimize and theorems.proved("region") and theorems.proved("threads"):
        region.early(funcs, free.own(funcs, [n for n in m.funcs if n not in gens], classes_ := {n: c for n, c in m.classes.items() if n != MODULE}, m.table), classes_)
    if optimize and theorems.proved("borrow"):
        m.borrowed = borrow.borrow(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE})
    if optimize and theorems.proved("hand"):
        m.handed = hand.hand(funcs, m.table, {n: c for n, c in m.classes.items() if n != MODULE}, getattr(m, "borrowed", None) or {})
    if chosen_fns and m.exact and frames.ON:
        frames.add(funcs, m.sums, framed, m.table, exact)
    if optimize and theorems.proved("threads"):
        m.free, m.held_gil, reads, m.parts = free.free(funcs, [n for n in m.funcs if n not in gens], {n: c for n, c in m.classes.items() if n != MODULE}, file, m.table)
        for n in reads:
            m.funcs[n].only_reads = True
        for n, why in m.held_gil.items():
            if any(g == "thread_safe" for g, _ in getattr(wanted.get(n), "fp_goals", ())):
                m.error("not-proved", types.SimpleNamespace(lineno=why[0][0] or wanted[n].lineno, col_offset=0), f"'{n}' is thread safe, but would have to keep the GIL: {why[0][1]}")
        if any(d.severity == "error" for d in m.diags):
            return None, m.diags, m
    for f in funcs.values():
        empty.sweep(f, last=True)
        passes.fill_sets(f)
        if optimize and theorems.proved("twin"):
            m.twins = getattr(m, "twins", 0) + twin.twins(f)
        ir.verify(f, funcs)
    if noted is not None:
        noted(funcs, m, file)
    return funcs, m.diags, m


def check(src, file="<source>"):
    """All problems found without running the program."""
    return build(src, file)[1]


from .runtime import runtime  # noqa: E402
from .._build import base as _runtime  # noqa: E402
_runtime().arrays()


APART = os.environ.get("FASTPY_APART") != "off"
LATE = os.environ.get("FASTPY_LATE") != "off"
FIXED = {}                                           # string -> the copy of it
EXAMPLES = {}                                        # typecode -> an array of that type, to compare others with


def objects(table, classes=None):
    """The objects that compiled code refers to by number"""
    import math
    from .._build import base
    rt, out = base(), []
    for what, _, x in table:
        if what == "const":
            x = sys.intern(x) if type(x) is str else x
        elif what == "fixed":                        # never counted, for code that runs without the GIL
            if x not in FIXED:
                FIXED[x] = runtime().text_fixed(sys.intern(x) if type(x) is str else x)
            x = FIXED[x]
        elif what == "module":
            x = classes
        elif what == "default":
            from .check import defaults_of
            f, _, p = x.partition(" ")
            x = defaults_of(classes[f])[p]
            rt.pin(x)
        elif what == "collections":
            import collections
            x = getattr(collections, x)
        elif what == "unguess":
            def x(g=classes):
                from ..engine import Unit
                u = Unit.of(g)
                u.guess = False
                u.invalidate()
        elif what == "resume":
            x = x.bind(classes)
        elif what == "helper":
            x = x[0]
        elif what == "frame":
            rt.pin(x)
        elif what == "random":
            from . import rand
            import random
            n, x = x, rand.known(x)
            x = x and (*x, rt.gcell(vars(random), sys.intern(n)))
        elif what in ("class", "global"):
            x = classes[x]
            rt.pin(x)
        elif what == "gcell":
            x = rt.gcell(classes, sys.intern(x))
        elif what == "builtin":
            x = getattr(builtins, x)
        elif what == "math":
            x = getattr(math, x)
        elif x == ("list", "O") or x == ("dict", "OO") or x in (("set", "?"), ("frozenset", "?")):
            x = {"list": list, "dict": dict, "set": set, "frozenset": frozenset}[x[0]]
        elif isinstance(x, tuple) and x[0] == "array":
            x = EXAMPLES.setdefault(x[1], array.array(x[1]))
        elif isinstance(x, tuple):
            x = (rt.nlist_types if x[0] == "list" else rt.ndict_types)[x[1]]
        else:
            x = {"str": str, "bytes": bytes, "tuple": tuple, "NoneType": type(None), "int": int, "float": float, "bool": bool, "array": array.array}[x]
        out.append(x)
    return out


def machine_code(funcs, backend="llvm", classes=None, **kw):
    """IR -> {name: address of its entry}, what has to stay alive"""
    from . import be_c, be_llvm
    from . import late
    rt = runtime()
    if LATE:
        late.fuse(funcs, funcs.table)
        for f in funcs.values():
            ir.verify(f, funcs)
    addrs, table, keep = (be_llvm if backend == "llvm" else be_c).compile_(funcs, {**rt.addresses, **rt.objects}, **kw)
    objs = objects(funcs.table, classes)
    for k, x in enumerate(objs):
        ctypes.c_void_p.from_address(table + 8 * k).value = id(x)
    return addrs, (keep, objs)


def native(funcs, backend="llvm", **kw):
    """IR -> {name: entry callable}"""
    addrs, keep = machine_code(funcs, backend, **kw)
    return {n: runtime().make(a, n.removesuffix("$entry")) for n, a in addrs.items()}, keep


def needs(t):
    """Is there a list or dict with native storage in a t?"""
    return isinstance(t, tuple) and (t[0] == "list" and not ir.plain_list(t) or t[0] == "dict" and ir.dict_kinds(t) != "OO" or t[0] in ("list", "dict", "tuple", "opt") and any(map(needs, t[1:])))


def to_native(x, t, memo):
    """A Python list or dict as typed storage; the same one twice stays the same one."""
    from .._build import base as _base
    base = _base()
    if not needs(t) or x is None and ir.is_opt(t):
        return x
    if ir.is_opt(t):
        return to_native(x, t[1], memo)
    if ir.is_tuple(t):
        return tuple(to_native(v, u, memo) for v, u in zip(x, t[1:])) if type(x) is tuple and len(x) == len(t) - 1 else x
    lst = t[0] == "list"
    cls = (list if ir.plain_list(t) else base.nlist_types[ir.kind(t[1])]) if lst else dict if ir.dict_kinds(t) == "OO" else base.ndict_types[ir.dict_kinds(t)]
    if type(x) is cls and cls not in (list, dict) or type(x) in (base.nlist_types["b"], base.ndict_types["OO"]):       # (the latter: with numbers that do not fit)
        return x
    if type(x) is not (list if lst else dict):
        raise TypeError(f"expected {ir.show(t)}, got {type(x).__name__}")
    if id(x) not in memo:
        new = cls([to_native(v, t[1], memo) for v in x] if needs(t[1]) else x) if lst else cls({k: to_native(v, t[2], memo) for k, v in x.items()} if needs(t[2]) else x)
        memo[id(x)] = new, x, t
    return memo[id(x)][0]


def fill(p, n, t, back):
    """The contents of the native n, back into the ordinary p"""
    if t[0] == "list":
        p[:] = [to_python(v, t[1], back) for v in n] if needs(t[1]) else n
    else:
        new = {k: to_python(v, t[2], back) for k, v in n.items()}
        p.clear()
        p.update(new)


def to_python(x, t, back):
    """The list or dict for a native one: the original if it came from there, with its new contents."""
    if id(x) in back:
        return back[id(x)]
    if not needs(t) or x is None:
        return x
    if ir.is_opt(t):
        return to_python(x, t[1], back)
    if ir.is_tuple(t):
        return tuple(to_python(v, u, back) for v, u in zip(x, t[1:]))
    r = back[id(x)] = [] if t[0] == "list" else {}
    fill(r, x, t, back)
    return r


def wrap(fn, sig):
    """Lets ordinary lists and dicts in and out."""
    if not any(needs(t) for _, t in sig.params) and not needs(sig.ret):
        return fn
    kinds = [t if needs(t) else None for _, t in sig.params]
    reads = getattr(sig, "only_reads", False)

    def call(*args):
        memo = {}
        given = [a if t is None else to_native(a, t, memo) for a, t in zip(args, kinds)] if len(args) == len(kinds) else args
        try:
            r = fn(*given)
        finally:                                     # what the function changed must show, also after an error
            back = {id(n): p for n, p, _ in memo.values()}
            if not reads:                            # (if nothing was changed, another thread may have done it meanwhile, and that must stay)
                for n, p, t in list(memo.values()):
                    fill(p, n, t, back)
        return to_python(r, sig.ret, back)
    call.__name__ = call.__qualname__ = sig.name
    call.native = fn
    return call


def strip(tree):
    """The module as plain Python: no fastpy, no decorators from it."""
    tree.body = [s for s in tree.body if not (isinstance(s, ast.ImportFrom) and s.module == "fastpy")]
    for s in tree.body:
        if isinstance(s, ast.FunctionDef):
            s.decorator_list = [d for d in s.decorator_list if not (isinstance(d, ast.Name) and d.id == "native")]
    return tree


def with_defaults(fn, sig, fn_defaults):
    if not sig.defaults:
        return fn
    n, d = len(sig.params), fn_defaults

    def call(*args):
        k = n - len(args)
        return fn(*args, *d[-k:]) if 0 < k <= len(d) else fn(*args)
    call.__name__ = call.__qualname__ = sig.name
    return call


def two_layouts(sig, fast, make):
    """fast handles buffers without gaps between their items; the code for others is made when one turns up."""
    if not any(ir.is_buf(t) for _, t in sig.params):
        return fast
    gaps, slow = runtime().NotContiguous, None

    def call(*args):
        nonlocal slow
        try:
            return fast(*args)
        except gaps:                                 # raised before the function began
            pass
        if slow is None:
            slow = make()
        return slow(*args)
    call.__name__ = call.__qualname__ = sig.name
    call.native = fast
    return call


def load(src, file="<source>", backend="llvm", **kw):
    """Compile a module's functions and run its other code as ordinary Python.
    backend None: everything as ordinary Python."""
    ns = {"__name__": os.path.basename(file).removesuffix(".py")}
    exec(compile(strip(goals(ast.parse(src, file))), file, "exec"), ns)
    if backend is None:
        return types.SimpleNamespace(**ns), ns
    funcs, diags, m = build(src, file)
    if funcs is None:
        raise CheckFailed([d for d in diags if d.severity == "error"])
    kw["classes"] = ns
    entries, keep = native(funcs, backend, **kw)
    ns["$code"] = keep
    other = {}

    def strided(n):
        if not other:
            funcs, _, m2 = build(src, file, strided=True)
            entries, other["$code"] = native(funcs, backend, **kw)
            other.update({n: wrap(entries[n + "$entry"], s) for n, s in m2.funcs.items()})
        return other[n]
    for n, s in m.funcs.items():
        ns[n] = with_defaults(two_layouts(s, wrap(entries[n + "$entry"], s), lambda n=n: strided(n)), s, tuple(ns[d.id] if isinstance(d, ast.Name) else d for d in s.defaults))
    return types.SimpleNamespace(**ns), ns
