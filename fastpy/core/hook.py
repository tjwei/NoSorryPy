"""Compile every module as it is imported.

    python -m fastpy.core run script.py [arguments]
    python -m fastpy.core run -m package [arguments]

FASTPY_SKIP=a,b   packages left to the interpreter
FASTPY_ONLY=a,b   compile only these packages
FASTPY_REPORT=1   print what was compiled when the program ends"""
from io import open  # (a program may have put something else in builtins)
import os
import sys
from _frozen_importlib import _call_with_frames_removed
from _frozen_importlib_external import SourceFileLoader, SourceLoader

from . import hints, module

SKIP = {"fastpy", "llvmlite", "importlib", "_frozen_importlib", "_frozen_importlib_external", "__main__"} | set(filter(None, os.environ.get("FASTPY_SKIP", "").split(",")))
ONLY = set(filter(None, os.environ.get("FASTPY_ONLY", "").split(",")))
failed = {}
_active = False


def wanted(name):
    parts = name.split(".")
    up = {".".join(parts[:k]) for k in range(1, len(parts) + 1)}
    return not up & SKIP and (not ONLY or bool(up & ONLY))


def attempt(name, what):
    """Failing to compile is never the program's problem."""
    try:
        return what()
    except Exception as e:
        failed[name] = f"{type(e).__name__}: {e}"
        if os.environ.get("FASTPY_STRICT"):
            raise


def activate(loaded=True):
    global _active
    if _active:
        return
    _active = True
    quietly = module.runtime().quietly               # debuggers and profilers are not told what this file does
    # (that is made before anything is patched: building it imports modules too)
    base = next(c for c in SourceLoader.__mro__ if "exec_module" in c.__dict__)      # (who replaces the method of SourceLoader is heard)
    plain = base.exec_module

    def exec_module(self, mod):
        name = mod.__spec__.name if mod.__spec__ else mod.__name__
        if type(self) is not SourceFileLoader or not quietly(wanted, name):
            return plain(self, mod)
        if module.loading:
            module.waiting.append(mod)
            return plain(self, mod)
        code = self.get_code(name)
        if code is None:
            raise ImportError(f"cannot load module {name!r} when get_code() returns None")
        stub = quietly(hints.find, name, self.is_package(name))
        if stub:
            code = quietly(attempt, name, lambda: hints.code(name, self.path, self.get_data(self.path), stub, mod.__dict__)) or code
        quietly(attempt, name, lambda: module.install(module.codes([code]), mod.__dict__))
        _call_with_frames_removed(exec, code, mod.__dict__)
    # warnings and tracebacks leave out the frames of the import system; this one belongs to it
    exec_module = type(exec_module)(exec_module.__code__.replace(co_filename="<frozen importlib._bootstrap_external>"), {**globals(), "__name__": "importlib._bootstrap_external"}, "exec_module", None, exec_module.__closure__)
    base.exec_module = exec_module
    sys._fastpy_main = main_code                     # our own CPython calls it for the program itself (cpython/patches/0004)
    if loaded:
        found = module.functions()
        for n, m in list(sys.modules.items()):
            if n != "__main__" and wanted(n) and type(m) is type(sys):
                attempt(n, lambda: module.adopt(m, found))
    if os.environ.get("FASTPY_REPORT"):
        import atexit
        atexit.register(report)


def main_code(code, globals_):
    """The code of a program (a script, or `python -m`) is about to run."""
    if type(code) is module.CODE and wanted("fastpy_main") and code.co_filename[:1] != "<":
        attempt("__main__", lambda: module.install(module.codes([code]), globals_))


def report():
    s, rt = module.stats, module.runtime()
    print(f"fastpy: {s['modules']} modules, {s['functions']} functions compiled, {s['skipped']} left to the interpreter; "
          f"{rt.attached()} function objects ran compiled; {s['hits']} modules from cache; compile {s['compile_s']:.1f} s, load {s['load_s']:.2f} s", file=sys.stderr)
    for n, f in hints.used.items():
        print(f"fastpy: {n}: {len(f)} functions native through {n}.pyi", file=sys.stderr)
    for n, e in failed.items():
        print(f"fastpy: {n} not compiled: {e}", file=sys.stderr)


def main(argv):
    activate()
    if argv[0] == "-m":
        sys.argv = argv[1:]
        import runpy
        runpy._run_module_as_main(argv[1], alter_argv=True)
        return
    path = argv[0]
    sys.argv = argv
    sys.path[0] = os.path.dirname(os.path.abspath(path))
    with open(path, "rb") as f:
        code = compile(f.read(), path, "exec", dont_inherit=True)
    main_ = type(sys)("__main__")
    main_.__dict__.update(__file__=path, __builtins__=__builtins__, __cached__=None)
    sys.modules["__main__"] = main_
    attempt("__main__", lambda: module.install(module.codes([code]), main_.__dict__))
    exec(code, main_.__dict__)
