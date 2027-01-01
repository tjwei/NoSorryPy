"""python -m fastpy.core build [-j N] PACKAGE|FILE|DIRECTORY...    compile ahead of time, optimised, into the cache"""
from io import open  # (a program may have put something else in builtins)
import os
import sys
import time


def files(what):
    if os.path.isdir(what):
        for d, sub, names in os.walk(what):
            sub[:] = [s for s in sub if s != "__pycache__"]
            yield from (os.path.join(d, n) for n in names if n.endswith(".py"))
    elif what.endswith(".py"):
        yield what
    elif what == "stdlib":
        root = os.path.dirname(os.__file__)
        for n in sorted(os.listdir(root)):
            if n not in ("test", "idlelib", "turtledemo", "lib2to3", "site-packages", "dist-packages", "ensurepip", "__pycache__"):
                yield from files(os.path.join(root, n)) if os.path.isdir(os.path.join(root, n)) or n.endswith(".py") else ()
    else:
        import importlib.util
        spec = importlib.util.find_spec(what)
        if spec is None or not spec.origin:
            raise SystemExit(f"no module named {what!r}")
        yield from files(os.path.dirname(spec.origin) if spec.submodule_search_locations else spec.origin)


def one(path):
    from . import module
    module.OPT = 1
    before = dict(module.stats)
    try:
        with open(path, "rb") as f:
            code = compile(f.read(), path, "exec", dont_inherit=True)
        done = module.compiled(module.codes([code]))[1]
        return path, len(done), module.stats["compile_s"] - before["compile_s"], None
    except Exception as e:
        return path, 0, 0.0, f"{type(e).__name__}: {e}"


def main(argv):
    import warnings
    from concurrent.futures import ProcessPoolExecutor
    warnings.simplefilter("ignore")
    jobs = 4
    if argv[:1] == ["-j"]:
        jobs, argv = int(argv[1]), argv[2:]
    todo = sorted({p for a in argv for p in files(a)}, key=os.path.getsize, reverse=True)
    t, n, cpu = time.perf_counter(), 0, 0.0
    with ProcessPoolExecutor(jobs) as ex:
        for path, k, s, err in ex.map(one, todo):
            n, cpu = n + k, cpu + s
            if err:
                print(f"{path}: {err}", file=sys.stderr)
    print(f"{len(todo)} files, {n} functions; {time.perf_counter() - t:.1f} s, {cpu:.1f} s of processor time")
