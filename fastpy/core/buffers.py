"""@native functions with buffer[...] parameters: compiled by this package's pipeline when they are first called."""
import ast
import functools
import os
import re
import types
import warnings

import fastpy

NAMES = ("buffer", "i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64", "f32", "f64")
DECO = ("native", "__fastpy_native__")
CPU = os.environ.get("FASTPY_CPU", "native")
stats = {"compiles": 0, "seconds": 0.0}


def names_in(co):
    """Names in the code that computes the annotations.  Those in quotes, or all with `from __future__ import annotations`, are strings."""
    for c in co.co_consts:
        if isinstance(c, types.CodeType):
            yield from names_in(c)
        elif isinstance(c, str):
            yield from re.findall(r"\w+", c)
    yield from co.co_names


def wanted(f):
    """Does f have a parameter of a type buffer[...]?"""
    a, g = getattr(f, "__annotate__", None), f.__globals__
    names = [n for t in f.__annotations__.values() for n in re.findall(r"\w+", str(t))] if a is None else names_in(a.__code__)
    return any(n == "buffer" or fastpy.buffer is g.get(n) or fastpy.buffer is getattr(g.get(n), "__origin__", None) for n in names)


def is_native(d):
    return any(isinstance(x, ast.Name) and x.id in DECO or isinstance(x, ast.Attribute) and x.attr in DECO for x in d.decorator_list)


def compile_(f, strided=False):
    """-> callable, or the reasons why not"""
    import time
    from ..engine import _module_ast, _source_of
    from . import driver
    start = time.perf_counter()
    path, g = f.__code__.co_filename, f.__globals__
    if "." in f.__qualname__:
        return [f"{path}:{f.__code__.co_firstlineno}: {f.__qualname__}: only functions of a module can take buffers yet"]
    if _source_of(f.__code__) is None:
        return [f"{path}:{f.__code__.co_firstlineno}: {f.__qualname__}: the file does not say what runs here; was it changed after the import?"]
    tree = _module_ast(path, f.__code__)[0]
    defs = {d.name: d for d in tree.body if isinstance(d, ast.FunctionDef)}
    chosen, todo = set(), [f.__name__]
    while todo:
        n = todo.pop()
        if n in defs and n not in chosen and (n == f.__name__ or is_native(defs[n])):
            chosen.add(n)
            todo += [x.func.id for x in ast.walk(defs[n]) if isinstance(x, ast.Call) and isinstance(x.func, ast.Name)]
    chosen |= {f"{c.name}.{d.name}" for c in tree.body if isinstance(c, ast.ClassDef) and is_native(c) and c.name in f.__globals__ for d in c.body if isinstance(d, ast.FunctionDef)}
    known = {id(getattr(fastpy, n)): n for n in NAMES if n != "f64"}
    names = {k: known[id(v)] for k, v in g.items() if id(v) in known and v is not float}
    funcs, diags, m = driver.build(tree, path, names=names, chosen=chosen, strided=strided)
    if funcs is None:
        return [d for d in diags if d.severity == "error"]
    for n in [n for n, x in funcs.items() if x.entry and n != f.__name__ + "$entry"]:
        del funcs[n]
    entries, code = driver.native(funcs, cpu=CPU, classes=g)
    r = driver.wrap(entries[f.__name__ + "$entry"], m.funcs[f.__name__])
    stats["compiles"] += 1
    stats["seconds"] += time.perf_counter() - start
    _code.append(code)
    return r


_code = []                                           # machine code stays loaded


def function(f):
    from .runtime import runtime
    gaps = runtime().NotContiguous
    fast = slow = None
    co = f.__code__
    n, d = co.co_argcount, f.__defaults__ or ()
    names = co.co_varnames[:n]
    optional = dict(zip(names[n - len(d):], d))

    def arrange(args, kw):
        r = [*args]
        for x in names[len(args):]:
            r.append(kw.pop(x) if x in kw else optional[x])
        if kw or len(r) != n:
            raise KeyError
        return r

    @functools.wraps(f)
    def call(*args, **kw):
        nonlocal fast, slow
        if kw or len(args) != n:
            try:
                args = arrange(args, dict(kw))
            except KeyError:
                return f(*args, **kw)                # raises the usual TypeError
        if fast is None:
            r = compile_(f)
            if isinstance(r, list):
                text = f"{f.__qualname__} stays interpreted:\n" + "\n".join(map(str, r))
                if getattr(f, "__fp_goals__", None) or any(d.code == "not-proved" for d in r):
                    from .. import NotProved
                    raise NotProved(f"{f.__qualname__}: " + "\n".join(map(str, r)))
                if os.environ.get("FASTPY_STRICT") == "1":
                    raise TypeError(text)
                warnings.warn(text, RuntimeWarning, stacklevel=2)
                r = f
            fast = call.native = r
        try:
            return fast(*args)
        except gaps:                                 # raised before the function began: some buffer has gaps between its items
            pass
        if slow is None:
            slow = compile_(f, True)
        return slow(*args)
    return call
