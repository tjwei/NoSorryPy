"""Every function of a module of the standard library is compiled in exact mode, and then the module has to pass CPython's own tests.
python tests/exact_stdlib.py textwrap shlex ...          (needs a Python with the package `test`)
python tests/exact_stdlib.py --plain textwrap ...        the same without compiling, to compare"""
import importlib
import importlib.machinery
import importlib.util
import io
import os
import sys
import types
import unittest
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def compile_all(m):
    """Puts @native before all functions of m and all methods of its classes -> how many"""
    from fastpy import engine, native as ours
    from fastpy.core import be_llvm, driver, units  # noqa: F401
    m.__fastpy_exact__ = True
    made = {}                                        # (the same function in two classes stays the same)
    native = lambda f: made.setdefault(f, None) or made.__setitem__(f, ours(f)) or made[f]
    n = 0
    mine = lambda f: isinstance(f, types.FunctionType) and f.__globals__ is m.__dict__ and f.__code__.co_name != "<lambda>" and "<locals>" not in f.__qualname__

    def change(owner, seen):
        nonlocal n
        for k, f in list(vars(owner).items()):
            if mine(f) and f.__qualname__ == (f"{owner.__qualname__}.{f.__name__}" if isinstance(owner, type) else f.__name__):
                g = native(f)
            elif isinstance(f, (staticmethod, classmethod)) and mine(f.__func__):
                g = type(f)(native(f.__func__))
            elif isinstance(f, property) and f.fget and mine(f.fget):
                g = property(native(f.fget), f.fset and (native(f.fset) if mine(f.fset) else f.fset), f.fdel, f.__doc__)
            elif isinstance(f, type) and f.__module__ == m.__name__ and f not in seen:
                seen.add(f)
                change(f, seen)
                continue
            else:
                continue
            try:
                setattr(owner, k, g)
                n += 1
            except (AttributeError, TypeError):
                pass
    change(m, set())

    # The same function may also have another name, or be in a table of the module: there it is replaced as well.
    def other(x):
        if isinstance(x, types.FunctionType):
            return made.get(x) or x
        if type(x) in (staticmethod, classmethod):
            f = other(x.__func__)
            return x if f is x.__func__ else type(x)(f)
        if type(x) in (tuple, list):
            new = [other(y) for y in x]
            return x if all(map(lambda p, q: p is q, x, new)) else type(x)(new)
        if type(x) is dict:
            for k, y in list(x.items()):
                if (z := other(y)) is not y:
                    x[k] = z
        return x
    ours_ = set(made.values())
    for owner in [m, *(c for c in vars(m).values() if isinstance(c, type) and c.__module__ == m.__name__)]:
        for k, x in list(vars(owner).items()):
            if not k.startswith("__") or k in ("__new__", "__new_member__"):
                if x not in ours_ if isinstance(x, types.FunctionType) else True:
                    if (y := other(x)) is not x:
                        try:
                            setattr(owner, k, y)
                        except (AttributeError, TypeError):
                            pass
    if not n:
        del m.__fastpy_exact__                       # (test_decimal looks at the names in a module that only imports)
    return n


class Again:
    """Many tests import the module once more, with or without the part of it that is written in C: that one is compiled as well"""
    def __init__(self, name):
        self.name, self.inside = name, False

    def find_spec(self, name, path=None, target=None):
        if name != self.name or self.inside:
            return None
        self.inside = True
        try:
            spec = importlib.util.find_spec(name) if path is None else importlib.machinery.PathFinder.find_spec(name, path)
        finally:
            self.inside = False
        run = getattr(spec and spec.loader, "exec_module", None)
        if run is None:
            return spec

        class Loader(type(spec.loader) if isinstance(spec.loader, importlib.machinery.SourceFileLoader) else importlib.machinery.SourceFileLoader):
            def exec_module(self, m):
                super().exec_module(m)
                compile_all(m)
            exec_module.__code__ = exec_module.__code__.replace(co_filename="<frozen importlib._bootstrap_external>")         # (`warnings` does not count frames of the import system)
        origin = spec.origin if spec.origin not in (None, "frozen", "built-in") else getattr(spec.loader_state, "filename", None)
        if origin is None:
            return spec
        return importlib.util.spec_from_file_location(name, origin, loader=Loader(name, origin), submodule_search_locations=spec.submodule_search_locations)


def main(args):
    plain = args[:1] == ["--plain"]
    ever = {}
    if not plain:
        from fastpy.core import units
        run = units.compile_

        def compile_(unit, rt):
            run(unit, rt)
            ever.setdefault(getattr(unit.globals.get("__spec__"), "name", None), set()).update(i.fn.__qualname__ for i in unit.core.values())
        units.compile_ = compile_
    bad = 0
    for name in args[plain:]:
        name, _, test = name.partition(":")
        m = importlib.import_module(name)
        n = 0 if plain else compile_all(m)
        if not plain:
            sys.meta_path.insert(0, Again(name))
        t = importlib.import_module("test." + (test or "test_" + name.replace(".", "_")))
        out = io.StringIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r = unittest.TextTestRunner(out, verbosity=0).run(unittest.defaultTestLoader.loadTestsFromModule(t))
        core, why = 0, {}
        if not plain:
            core, why = len(ever.get(name, ())), units.why
        failed = [str(x[0]) for x in r.failures + r.errors]
        bad += len(failed)
        print(f"{name}: {r.testsRun} tests, {len(failed)} failed, {len(r.skipped)} skipped; {core} of {n} functions compiled", flush=True)
        if failed and os.environ.get("DETAIL"):
            print(out.getvalue()[-int(os.environ["DETAIL"]):])
        elif failed:
            print("   ", *failed[:12], sep="\n    ")
        if os.environ.get("WHY"):
            for k, v in why.items():
                print("    in Python:", k, v[:300])
            from fastpy import engine
            for i in {i.fn.__qualname__: i for i in engine.Unit.of(vars(m)).fns.values() if i.fn.__qualname__ not in ever.get(name, ())}.values() if not plain and n else ():
                print("    not compiled:", i.fn.__qualname__, i.fn.__code__.co_firstlineno, i.bad)
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(sys.argv[1:])))
