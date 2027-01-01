"""Compiling whole modules of ordinary Python: which functions, their constants, the cache on disk, and
attaching the result to the functions a module creates."""
from io import open  # (a program may have put something else in builtins)
import marshal
import os
import sys
import time

from _sha2 import sha256

from .._build import CACHE as _CACHE, READY, added, used
from .runtime import SYMBOLS, runtime

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("FASTPY_CACHE") or os.path.join(_CACHE, "dyn")
OPT = int(os.environ.get("FASTPY_LEVEL", "0"))              # 0: compile quickly; 1: optimise (what `build` does)
OFTEN = int(os.environ.get("FASTPY_OFTEN", "200000"))       # calls and rounds of loops in one run after which a function is worth being optimised the next time; 0: never
MAX_CODE = 40000                                      # bytes of bytecode; larger functions stay interpreted
stats = dict(modules=0, functions=0, skipped=0, compile_s=0.0, load_s=0.0, hits=0)
reasons = {}
_v = b"3"                                            # to be changed when what translate() returns changes
_ready = os.path.join(READY, "version")
for _n in () if os.path.exists(_ready) else ("dyn.py", "be_dyn.py", "be_llvm.py", "ir.py", "runtime.py", "rt_py.c", "rt_obj.c", "rt_core.c"):
    with open(os.path.join(HERE, _n), "rb") as _f:
        _v += _f.read()
VERSION = sha256(_v + sys.version.encode()).digest()
if os.path.exists(_ready):                            # (made by cpython/ready.py from the same files)
    with open(_ready, "rb") as _f:
        VERSION = _f.read()
CODE, FUNCTION = type((lambda: 0).__code__), type(lambda: 0)


def codes(roots):
    """All code objects inside, in a fixed order, each once."""
    out, seen = [], set()

    def walk(c):
        if id(c) not in seen:
            seen.add(id(c))
            out.append(c)
            for k in c.co_consts:
                if isinstance(k, CODE):
                    walk(k)
    for c in roots:
        walk(c)
    return out


loading, waiting = False, []


def compiler():
    """LLVM and the front end, loaded only when there is something to compile.  The modules they import
    cannot be compiled before they are there; `waiting` collects them."""
    global loading
    if "fastpy.core.be_dyn" in sys.modules:
        from . import be_dyn, dyn
        return be_dyn, dyn
    if loading:
        raise ImportError("the compiler is being loaded")
    # Modules in the middle of their own import are put aside: the compiler gets complete copies.
    half = {n: m for n, m in sys.modules.items() if getattr(getattr(m, "__spec__", None), "_initializing", False) and n.partition(".")[0] != "fastpy"}
    for n in half:
        del sys.modules[n]
    loading = True
    try:
        from . import be_dyn, dyn
    finally:
        loading = False
        sys.modules.update(half)
    while waiting:
        m = waiting.pop()
        try:
            adopt(m)
        except Exception as e:
            reasons[m.__name__, ""] = repr(e)
    return be_dyn, dyn


def translate(cs, often=()):
    """code objects -> (object file, numbers of the compiled functions, tables, positions in there of those that are optimised because they are often used)"""
    be_dyn, dyn = compiler()
    t, funcs, done = dyn.Tables(), [], []
    for n, c in enumerate(cs):
        if c.co_name in ("__annotate__", "__annotations__"):
            continue
        try:
            if len(c.co_code) > MAX_CODE:
                raise dyn.Unsupported("too large")
            funcs.append(dyn.Lower(c, n, t).f)
            done.append(n)
        except dyn.Unsupported as e:
            if c.co_flags & 1:
                reasons[c.co_filename, c.co_qualname] = str(e)
                stats["skipped"] += 1
    return (be_dyn.compile_(funcs, t, OPT, often) if funcs else None), done, list(t.consts), list(t.cells), sorted(often)


def compiled(cs):
    return look_up(cs)[0]


def look_up(cs):
    """-> what translate() says, from the cache if it is there; and the file in which it is, if the functions in it are counted"""
    h = sha256(VERSION)                       # constants themselves do not matter: they are filled in on loading
    for c in cs:
        h.update(c.co_code)
        h.update(repr((len(c.co_code), c.co_names, c.co_varnames, c.co_cellvars, c.co_freevars, c.co_flags, c.co_name, len(c.co_consts), c.co_exceptiontable)).encode())
    key = h.hexdigest()
    path = os.path.join(CACHE, key[:2], key)
    try:
        with open(os.path.join(READY, "dyn", key[:2], key), "rb") as f:
            r = marshal.load(f)
        stats["hits"] += 1
        return r, None
    except (OSError, EOFError, ValueError, TypeError):
        pass
    for level in range(1, OPT - 1, -1):              # the best there is, but not below what was asked for
        try:
            with open(f"{path}.{level}", "rb") as f:
                r = marshal.load(f)
            stats["hits"] += 1
            used(f"{path}.{level}")
            return r, None if level else path
        except (OSError, EOFError, ValueError, TypeError):
            pass
    t = time.perf_counter()
    often = ()
    if not OPT:
        try:
            with open(path + ".9", "rb") as f:       # (from remember)
                often = marshal.load(f)
        except (OSError, EOFError, ValueError, TypeError):
            pass
    r = translate(cs, often)
    write(f"{path}.{OPT}", r)
    added()
    stats["compile_s"] += time.perf_counter() - t
    return r, None if OPT else path


def write(path, what):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.urandom(6).hex()}"
    with open(tmp, "wb") as f:
        marshal.dump(what, f)
    os.replace(tmp, path)


counted = []


def remember():
    """At the end of the program: which functions were used so often that optimising them pays.  Their module is compiled anew when it is loaded the next time, those with care."""
    rt = runtime()
    for path, at, n, already in counted:
        more = rt.often(at, n, OFTEN)
        if more:
            try:
                write(path + ".9", sorted({*already, *more}))
                os.unlink(path + ".0")
            except OSError:                          # (a cache that cannot be written, or somebody was faster)
                pass


COMMON = [AssertionError, NotImplementedError, tuple, all, any]
_keep, _dicts = [], set()


def install(cs, globals_):
    """Functions later created from these code objects, in this module, run compiled."""
    if not any(c.co_flags & 1 for c in cs):          # no function: no need to load the compiler
        return
    rt = runtime()
    (obj, done, consts, cells, already), path = look_up(cs)
    if obj is None or id(globals_) in _dicts:        # os.path is posixpath: one module under two names
        return
    _dicts.add(id(globals_))
    t = time.perf_counter()
    addr = rt.image(obj)
    rt.poke_addresses(addr["F"], [rt.addresses[n] for n in SYMBOLS])

    if path and OFTEN and len(already) < len(done):
        if not counted:
            import atexit
            atexit.register(remember)
        counted.append((path, addr["H"], len(done), already))

    def const(r):
        k = r[0]
        return cs[r[1]].co_consts[r[2]] if k == "c" else cs[r[1]].co_names[r[2]] if k == "n" else cs[r[1]]._varname_from_oparg(r[2]) if k == "l" else COMMON[r[1]] if k == "common" else r[1]
    table = [const(r) for r in consts]
    rt.poke(addr["K"], table)
    index = {}
    for k, n in enumerate(cells):
        index[sys.intern(n)] = k
    rt.module(globals_, index, addr["G"])
    for n in done:
        rt.attach(cs[n], addr[f"fn_{n}"], globals_)
    _keep.append((table, cs))
    stats["modules"] += 1
    stats["functions"] += len(done)
    stats["load_s"] += time.perf_counter() - t


def run(src, file="<source>", ns=None):
    """Compile a module's functions, then execute it."""
    code = compile(src, file, "exec", dont_inherit=True) if not isinstance(src, CODE) else src
    ns = {"__name__": "module", "__builtins__": __builtins__} if ns is None else ns
    install(codes([code]), ns)
    exec(code, ns)
    return ns


def functions():
    """{id of a module's variables: the functions that exist and use them}"""
    import gc
    out = {}
    for f in gc.get_objects():
        if type(f) is FUNCTION:
            out.setdefault(id(f.__globals__), []).append(f)
    return out


def adopt(module, found=None):
    """Compile the functions of a module that is already running."""
    g = module.__dict__
    fs = (functions() if found is None else found).get(id(g), [])
    fs.sort(key=lambda f: (f.__code__.co_filename, f.__code__.co_firstlineno, f.__code__.co_qualname))
    if fs:
        install(codes([f.__code__ for f in fs]), g)
        rt = runtime()
        return sum(rt.adopt(f) for f in fs)
    return 0
