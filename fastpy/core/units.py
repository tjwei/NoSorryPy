"""@native functions and classes of a running module: those this package can compile, before the older compiler sees the rest."""
import ast
import builtins
import os
import sys
import time
import warnings

import fastpy
from .._build import CACHE, used
from . import driver, named as tuples
from ..bridge import looks
from .buffers import CPU, NAMES

stats = {"compiles": 0, "seconds": 0.0, "functions": 0}
_code = []                                           # machine code stays loaded
STRICT = bool(os.environ.get("FASTPY_STRICT"))        # for tests: a mistake of the compiler itself is an error
NOTES = os.environ.get("FASTPY_NOTES") != "off"
why = {}                                             # name of a function -> why it was left to the older compiler


def apart(i, g):
    """Is the function not simply the one of its name in the module?  (It has a decorator that is not ours, or there are two)"""
    from .. import __name__ as us

    def ours(d):
        d = d.func if isinstance(d, ast.Call) else d
        while isinstance(d, ast.Attribute):
            d = d.value
        x = g.get(d.id) if isinstance(d, ast.Name) else None
        return (getattr(x, "__module__", None) or getattr(x, "__name__", None) or us).partition(".")[0] == us
    if i.tree is not None and sum(isinstance(s, ast.FunctionDef) and s.name == i.node.name for s in i.tree.body) > 1:
        return True
    return not all(map(ours, i.node.decorator_list))


def candidates(unit):
    """{file: {name in the source: FnInfo}}, {file: names of classes}: what is still what the source says"""
    g, fns, classes = unit.globals, {}, {}
    for jf, i in unit.fns.items():
        if not i.nat or i.bad or i.node is None:
            continue
        path, name = i.fn.__code__.co_filename, i.fn.__qualname__
        c, _, f = name.rpartition(".")
        if c:
            k = g.get(c)
            x = k.__dict__.get(f) if isinstance(k, type) else None
            if x is not jf and getattr(x, "__func__", None) is not jf or not hasattr(k, "__fp_fields__"):
                if unit.exact and i.owner is None and "<locals>" not in name and set(i.fn.__code__.co_freevars) <= {"__class__"}:         # a method of an ordinary class
                    fns.setdefault(path, {})[f"{name.replace('.', '-')}-{i.fn.__code__.co_firstlineno}"] = i
                continue
            if path.startswith("<struct ") or path == "<string>" and getattr(i.node, "fp_made", False):          # the __init__ made for the fields, and what records.py makes
                path = next((j.fn.__code__.co_filename for j in unit.fns.values() if j.nat and not j.fn.__code__.co_filename.startswith("<struct ") and not getattr(j.node, "fp_made", False)), g.get("__file__"))
        elif g.get(f) is not jf or unit.exact and apart(i, g):
            if unit.exact and name == f and i.owner is None and i.fn.__module__ == g.get("__name__"):          # another decorator has it, or another function has the name now
                fns.setdefault(path, {})[f"{name}-{i.fn.__code__.co_firstlineno}"] = i
            continue
        if path:
            fns.setdefault(path, {})[name] = i
    for path, x in fns.items():
        classes[path] = {n.rpartition(".")[0] for n in x if "-" not in n} - {""}
    return fns, classes


def failed(left, make, e):
    """The compiler itself went wrong (e).  That must not stop the program: the functions of `left` for which it does stay in Python."""
    out = set()
    for n in sorted(left):
        try:
            make({n})
        except Exception as x:
            out.add(n)
            why[n] = f"the compiler failed: {type(x).__name__}: {x}"
    if not out:                                      # only together
        out = set(left)
        why.update({n: f"the compiler failed: {type(e).__name__}: {e}" for n in out})
    warnings.warn(f"fastpy: {', '.join(sorted(out))} stays in Python: {why[min(out)]} (this is a mistake in fastpy)", RuntimeWarning, stacklevel=2)
    return out


_version = None


def hint_file(tree, *more):
    """Where it is written down which functions of this source could not be compiled the last time.  To find that out takes several rounds of the whole analysis.
    It is only a hint: whatever it says, what is compiled then has passed every test, and Python runs the rest; a wrong one costs speed, nothing else."""
    global _version
    import hashlib
    import sys
    if _version is None:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _version = repr([(f.path, f.stat().st_size, f.stat().st_mtime_ns) for d in ("", "core", "theorems") for f in sorted(os.scandir(os.path.join(here, d)), key=lambda f: f.name) if f.name.endswith((".py", ".c", ".h", ".lean"))])
    env = sorted((k, v) for k, v in os.environ.items() if k.startswith("FASTPY_") and k not in ("FASTPY_CACHE", "FASTPY_VERBOSE", "FASTPY_STRICT"))
    return os.path.join(CACHE, "core", "h" + hashlib.sha256("\0".join([_version, sys.version, ast.dump(tree, include_attributes=False), repr((env, more))]).encode("utf-8", "surrogatepass")).hexdigest()[:32])


def hint(path):
    """-> {function: why it is left to Python}, {function: 1 or 2, see Checker.big}"""
    import json
    try:
        with open(path, encoding="utf-8") as f:
            drop, boxed = json.load(f)
        if all(type(x) is str for x in drop.values()) and all(x in (1, 2) for x in boxed.values()):
            used(path)
            return drop, boxed
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}, {}


def note_hint(path, drop, boxed):
    import json
    tmp = f"{path}.{os.urandom(6).hex()}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump([drop, boxed], f)
        os.replace(tmp, path)
    except OSError:                                  # a cache that cannot be written
        pass


def compile_(unit, rt):
    """Compiles what it can and sets the entries."""
    from .. import engine
    start = time.perf_counter()
    g = unit.globals
    if any(isinstance(g.get(n), type) for n in ("int", "float", "bool", "str", "bytes", "list", "dict", "set", "frozenset", "tuple")):
        return
    known = {id(getattr(fastpy, n)): n for n in NAMES if n != "f64"}
    names = {k: known[id(v)] for k, v in g.items() if id(v) in known and v is not float}
    names.update({k: "fastpy" for k, v in g.items() if v is fastpy})
    fns, classes = candidates(unit)
    for path, chosen in fns.items():
        tree = next((i.tree for i in chosen.values() if i.tree is not None), None)            # (the file may have been changed since)
        if tree is None:
            continue
        chosen = {n: i for n, i in chosen.items() if i.tree in (None, tree)}
        native = {n.name for n in tree.body if isinstance(n, ast.ClassDef) and isinstance(g.get(n.name), type) and "__fp_fields__" in g[n.name].__dict__ and g[n.name].__fp_nat__}
        left = {n for n, i in chosen.items() if unit.exact or annotated(i, n)}
        methods = {n: (i.node, i.name, dict(zip(i.fn.__code__.co_freevars, i.fn.__closure__ or ()))) for n, i in chosen.items() if "-" in n}
        file = hint_file(tree, path, sorted(left), sorted(native), unit.exact, unit.guess, tuples.known(tree, g), sorted((k, type(v).__name__) for k, v in g.items() if type(k) is str)) if NOTES else None
        known_bad, known_boxed = hint(file) if file else ({}, {})
        known_bad = {n: x for n, x in known_bad.items() if n in left}
        left -= known_bad.keys()
        why.update(known_bad)
        first = set(left)
        seen, boxed = {}, known_boxed
        for c in native if unit.exact else ():       # what Python code has put into the int fields
            base = len(getattr(g[c].__bases__[0], "__fp_fields__", ()))
            for x, (k, _) in g[c].__fp_fields__.items():
                if k >= base and g[c].__fp_codes__[x] == "i":
                    seen[c, k] = rt.field_seen(g[c], x)
        chosen_ = chosen
        funcs, varied = None, {n for n, k in unit.changes.items() if k > 1}
        broken = False
        while left:
            make = lambda chosen: driver.build(tree, path, names=names, chosen=chosen, classes=native, values=g, soft=True, loose=engine.C.LOOSE, exact=unit.exact, seen=seen, guess=unit.guess, methods=methods, chosen_fns={n: i.fn for n, i in chosen_.items()}, varied=varied, boxed=boxed)
            try:
                funcs, diags, m = make(left)
            except Exception as e:
                if not unit.exact or STRICT:
                    raise
                broken = True                        # (a mistake of the compiler: that is told each time)
                left -= failed(left, make, e)
                continue
            if funcs is not None:
                break
            drop, gone = set(), set()
            for d in (d for d in diags if d.severity == "error"):
                n, c = next(((n, None) for n in methods if n in left and within(methods[n][0], d.line)), None) or place(tree, d.line, d.col)
                if n in left:
                    drop.add(n)
                    why[n] = str(d)
                elif c in native:
                    gone.add(c)
                    drop |= {x for x in left if x.startswith(c + ".")}
                    why.update({x: str(d) for x in drop})
            if not drop and not gone:
                left = set()
            left -= drop
            native -= gone
        if file and funcs is not None and (first - left or m.boxed != known_boxed) and not broken:
            note_hint(file, {**known_bad, **{n: why.get(n, "") for n in first - left}}, m.boxed)
        if not left:
            continue
        if unit.exact:
            for (c, k), (lo, hi) in m.fields.items():
                rt.field_limit(g[c], next(x for x, (j, _) in g[c].__fp_fields__.items() if j == k), lo, hi)
        try:
            addrs, keep = driver.machine_code(funcs, "llvm", g, cpu=CPU, cache=os.path.join(CACHE, "core"))
        except Exception as e:                       # (what LLVM does not accept)
            if STRICT:
                raise
            for n in m.funcs:
                why[n] = f"the compiler failed: {type(e).__name__}: {str(e)[:200]}"
            warnings.warn(f"fastpy: {', '.join(sorted(m.funcs))} stays in Python: {why[min(m.funcs)]} (this is a mistake in fastpy)", RuntimeWarning, stacklevel=2)
            continue
        _code.append(keep)
        unit.late |= m.unfixed
        unit.running.append(keep[0].get_global_value_address("stale"))
        for n, s in m.funcs.items():
            i = chosen[n]
            co = i.fn.__code__
            fill(i, g, engine.C)
            i.asks = m.sums[n].asks | {None for c in m.classes.values() if "__del__" in c.methods}
            i.looks = looks(s.node, m.calls)
            rt.set_entry(i.jf, addrs[n + "$entry"], -1 if co.co_kwonlyargcount or co.co_flags & 12 else co.co_argcount)
            unit.entries[i.jf] = unit.core[i.jf] = i
            unit.codes[i.jf] = addrs[n + "$entry"], -1 if co.co_kwonlyargcount or co.co_flags & 12 else co.co_argcount
        for n in {*m.funcs, *m.classes, *m.consts, *m.held, *m.math, *m.mathfn, *m.ext, *m.extfn, *m.leave, *m.watched}:
            if "." not in n and "-" not in n and n[0] != "<":
                rt.watch(g, n, unit.changed, True)
                if n not in m.unfixed:
                    unit.fixed.add(n)
        for n in {x for x in m.watched if x not in g and hasattr(builtins, x)}:              # mock.patch("builtins.open")
            rt.watch(builtins.__dict__, n, unit.replaced, True)
            unit.base[n] = getattr(builtins, n)
        for module, n in m.outside:                  # mock.patch("heapq.heappop")
            key, d = f"{module}.{n}", vars(sys.modules[module])
            if key not in unit.outer:
                unit.outer.add(key)
                rt.watch(d, sys.intern(n), lambda _, new, key=key, unit=unit: unit.replaced(key, new), True)
            unit.base[key] = d[n]
        for n in {*m.subs, *m.tupled} & m.watched:
            rt.watch_type(g[n], unit.changed)
        unit.class_consts |= {x for c in m.classes.values() for x in c.consts}
        stats["functions"] += len(m.funcs)
        stats["compiles"] += 1
    stats["seconds"] += time.perf_counter() - start


def annotated(i, name):
    """Does every parameter have a type?"""
    a = i.node.args
    ps = a.posonlyargs + a.args + a.kwonlyargs
    return getattr(i.node, "fp_field_params", False) or "-" in name or all(p.annotation is not None for p in ps[i.owner is not None or "classmethod" in map(ast.unparse, i.node.decorator_list):])


def within(n, line):
    return min([d.lineno for d in n.decorator_list] + [n.lineno]) <= line <= n.end_lineno


def place(tree, line, col=0):
    """The function (as "name" or "Class.name") and the class at a line of the source"""
    for n in tree.body:
        first = min([d.lineno for d in getattr(n, "decorator_list", ())] + [n.lineno])
        if first <= line <= n.end_lineno:
            if isinstance(n, ast.FunctionDef):
                return n.name, None
            if isinstance(n, ast.ClassDef):
                f = next((f for f in n.body if getattr(f, "fp_made", False) and (f.lineno, f.col_offset) == (line, col)), None)        # (records.py)
                if f is not None:
                    return f"{n.name}.{f.name}", n.name
                for f in n.body:
                    if isinstance(f, ast.FunctionDef) and not getattr(f, "fp_made", False) and min([d.lineno for d in f.decorator_list] + [f.lineno]) <= line <= f.end_lineno:
                        return f"{n.name}.{f.name}", n.name
                return None, n.name
    return None, None


def fill(i, g, C):
    """What the bridge for ordinary lists and dicts needs to know"""
    a = i.node.args
    if i.bridge is not None and driver.noted is not None:      # explain.py adds them up
        i.past = [*getattr(i, "past", ()), i.bridge]
    i.entry_params, i.entry_auto, i.bridge = [], set(), None
    if i.saved is None:
        i.saved = i.node
    for k, p in enumerate(a.posonlyargs + a.args + a.kwonlyargs):
        t = C.OBJ
        if p.annotation is not None:
            t = C.norm(C.of_ann(ast.unparse(p.annotation), g, True))
            if (t[1] if t[0] == "opt" else t)[0] in ("list", "nlist", "dict", "ndict", "tuple", "vt"):
                i.entry_auto.add(p.arg)
        i.entry_params.append((p.arg, t))
    i.entry_params += [(p.arg, C.OBJ) for p in (a.vararg, a.kwarg) if p]
