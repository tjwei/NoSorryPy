"""Runs a program once in the ordinary interpreter and notes the types of the arguments with which its functions are called from outside its own file.

This tells infer.py what a library passes in.  It is only a hint: compiled functions check their arguments whenever Python calls them."""
import array
import runpy
import sys
import types

LIMIT = 5000                                         # items looked at per container


def shape(v, classes, depth=0):
    """A type as nested tuples: "int", ("list", {types}), ("obj", name) ..."""
    t = type(v)
    if v is None:
        return "None"
    if t in (int, float, bool, str, bytes):
        return t.__name__ if t is not int or -2**63 <= v < 2**63 else "big"
    if depth < 5 and len(v) <= LIMIT if t in (list, set, frozenset, dict, tuple) else False:
        go = lambda xs: frozenset(shape(x, classes, depth + 1) for x in xs)
        if t is tuple:
            return "tuple", *(go([x]) for x in v)
        return (t.__name__, go(v), go(v.values())) if t is dict else (t.__name__, go(v))
    if t is array.array:
        return "array", v.typecode
    if classes.get(t.__name__) == t.__module__:
        return "obj", t.__name__
    if type(v) is types.FunctionType and v.__module__ == "__main__" and "." not in v.__qualname__:
        return "func", v.__name__
    if t is type and classes.get(v.__name__) == v.__module__:
        return "class", v.__name__
    return "?"


def observe(path, argv=(), classes=(), calls=20):
    """-> {"function(parameter)" of calls from outside, "function: variable", "function ->", "Class.field": {types}}; the first `calls` calls of each function are looked at, and some of the others."""
    outside, inside, count = {}, {}, {}
    known = dict.fromkeys(classes, "__main__")

    def add(d, k, v):
        d.setdefault(k, set()).add(shape(v, known))

    def watch(frame, event, arg):
        c = frame.f_code
        if event not in ("call", "return") or c.co_filename != path or c.co_name[0] == "<" or "<locals>" in c.co_qualname:
            return
        n = c.co_qualname
        count[n, event] = k = count.get((n, event), 0) + 1
        if k > calls and k % 61 and k & k - 1:       # and some later ones: the first may all be alike
            return
        if event == "call":
            if frame.f_back is not None and frame.f_back.f_code.co_filename != path:
                for x in c.co_varnames[:c.co_argcount + c.co_kwonlyargcount]:
                    add(outside, f"{n}({x})", frame.f_locals[x])
            return
        for x, v in frame.f_locals.items():
            add(inside, f"{n}: {x}", v)
            if known.get(type(v).__name__) == type(v).__module__:
                for f, y in getattr(v, "__dict__", {}).items():
                    add(inside, f"{type(v).__name__}.{f}", y)
        add(inside, f"{n} ->", arg)
    old = sys.argv
    sys.argv = [path, *argv]
    sys.setprofile(watch)
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit:
        pass
    finally:
        sys.setprofile(None)
        sys.argv = old
    return outside, inside
