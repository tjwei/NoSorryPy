"""Runtime side of the JIT: decorators, compilation units, building and loading."""
from io import open  # (a program may have put something else in builtins)
import array
import ast
import builtins
import copyreg
import ctypes
import hashlib
import importlib.machinery
import importlib.util
import inspect
import os
import re
import subprocess
import sys
import sysconfig
import time
import types as pytypes
import weakref
import _thread

from . import MODE

HERE = os.path.dirname(os.path.abspath(__file__))
CC = os.environ.get("FASTPY_CC", "gcc")
OPT = os.environ.get("FASTPY_OPT", "-O2 -finline-functions --param=max-inline-insns-auto=200 --param=inline-unit-growth=200")
VERBOSE = int(os.environ.get("FASTPY_VERBOSE", "0"))
NO_DIRECT = os.environ.get("FASTPY_NO_DIRECT") == "1"      # ablation: call through Python objects
CORE = int(os.environ.get("FASTPY_CORE", "1"))             # 0: everything by the compiler of compiler.py
PARTIAL = int(os.environ.get("FASTPY_PARTIAL", "1"))       # 0: always recompile the whole module; 2 (for tests): never compile more than one function and what it uses
stats = {"compiles": 0, "frontend_s": 0.0, "cc_s": 0.0, "cache_hits": 0}


from . import _build as _b  # noqa: E402
from ._build import CACHE  # noqa: E402
from ._build import _build, _load  # noqa: E402,F401
_b.stats = stats
_rt = _b.base()
_rt.arrays()

from . import compiler as C  # noqa: E402
from .core import buffers, keys, records, units  # noqa: E402
from .core.driver import GOALS, goals  # noqa: E402
C._rt = _rt


# ---------------------------------------------------------------- typed containers
RELAX = {"int_as_float"}                             # the differences from Python that a program may allow, by name


class _Spec:
    """nlist[T] / ndict[K, V]: a constructor that also works as an annotation."""

    def __init__(self, kind, args, ctor):
        self.kind, self.args, self.ctor = kind, args, ctor

    def __call__(self, *a):
        return self.ctor(*a)

    def __repr__(self):
        return f"{self.kind}[{', '.join(getattr(a, '__name__', str(a)) for a in self.args)}]"

    def __or__(self, other):
        return pytypes.GenericAlias(C.Opt, (self,)) if other is None else NotImplemented


class nlist:
    def __class_getitem__(cls, t):
        ctor = _rt.nlist_types[C.storage(t)] if C.NATIVE_CONTAINERS else list
        return _Spec("nlist", (t,), ctor)


class ndict:
    def __class_getitem__(cls, kv):
        k, v = kv
        kt, vt = C.storage(k, key=True), C.storage(v, cell=True)
        ctor = _rt.ndict_types[kt + vt] if C.NATIVE_CONTAINERS else dict
        return _Spec("ndict", (k, v), ctor)


def typed(hint, value, strict=True):
    """`value` with its lists and dicts in the native storage that `hint` stands for, e.g. for module-level data."""
    from .bridge import to_native
    g = sys._getframe(1).f_globals
    r = to_native(value, C.norm(C.of_ann(hint, g, True)), _rt, {}, True)
    if r is None:
        if not strict:
            return value
        raise TypeError(f"value does not match {hint}")
    return r


def _again(kind, items):
    """What copy and pickle make of a list or dict with native storage"""
    new = (_rt.nlist_types if len(kind) == 1 else _rt.ndict_types)[kind]()
    new.extend(items) if len(kind) == 1 else new.update(items)
    return new


for _types, _plain in (_rt.nlist_types, list), (_rt.ndict_types, dict):
    for _kind, _type in _types.items():
        if _type is not _plain:
            copyreg.pickle(_type, lambda x, kind=_kind, plain=_plain: (_again, (kind, plain(x))))


# ---------------------------------------------------------------- units
_asts, _codes = {}, {}


def _file_of(path):
    """Where the source is.  What Python has frozen in itself (os.path, codecs, ...) calls its file `<frozen posixpath>`"""
    if path[:8] != "<frozen ":
        return path
    at = os.path.join(getattr(sys, "_stdlib_dir", None) or os.path.dirname(os.__file__), *path[8:-1].split("."))
    return at + ".py" if os.path.exists(at + ".py") else os.path.join(at, "__init__.py")


def _typed(co):
    """What was given with `python -c` or typed in, where Python has kept it (since 3.13)"""
    import linecache
    return "".join(getattr(linecache, "_getlines_from_code", lambda co: ())(co)).encode()


def _module_ast(path, co=None):
    """(the tree, {(line, name): function}) of the file as it is now: it may have been changed, and the module loaded again"""
    text = _typed(co) if co is not None and path[:1] == "<" and path[:8] != "<frozen " else None
    if text:
        now = text
    else:
        file = _file_of(path)
        now = os.stat(file)
        now = now.st_mtime_ns, now.st_size, now.st_ino
    if path not in _asts or _asts[path][0] != now:
        if not text:
            with open(file, "rb") as f:
                text = f.read()
        tree = ast.parse(text)
        at = {(min([d.lineno for d in n.decorator_list] + [n.lineno]), n.name): n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        _asts[path] = now, (records.expand(goals(tree)), at)         # (which takes decorators away)
        _codes[path] = {}
        todo = [compile(text, path, "exec", dont_inherit=True)]
        while todo:
            c = todo.pop()
            _codes[path][c.co_firstlineno, c.co_name] = c
            todo += [x for x in c.co_consts if isinstance(x, pytypes.CodeType)]
    return _asts[path][1]


def _source_of(co):
    """The function in the source, if that is really what runs: not if the file was changed since, or something rewrote the code"""
    node = _module_ast(co.co_filename, co)[1].get((co.co_firstlineno, co.co_name))
    return node if node is not None and _codes[co.co_filename].get((co.co_firstlineno, co.co_name)) == co else None


from . import NotProved  # noqa: E402


class FnInfo:
    def __init__(self, jf, fn, nat, owner=None, node=None):
        self.jf, self.fn, self.nat, self.owner = jf, fn, nat, owner
        self.name = fn.__qualname__
        self.node = node
        self.tree = None                 # the module that `node` belongs to
        self.passed = 0                  # left to Python by an exact module; how often it may still ask whether that has changed
        self.bad = None                  # reason it cannot be compiled
        self.observed = None             # types of unannotated params seen at entry
        self.respecialised = 0
        self.bridge = None               # how to pass it ordinary lists
        self.saved = None
        self.entry_params, self.entry_auto = [], set()       # of the compiled code in use; `params` belongs to the latest compilation
        self.demoted = set()             # inferred local lists that turned out to need Python objects
        self.children = []               # nested functions, lifted out of this one
        self.parent = self.closure = None        # for a nested function: where it came from; is it used as an object?
        self.cells = {}                  # variables shared with nested functions: name -> "heap", "stack" or "param"
        self.coro = self.lazy = False
        self.ncaps = 0

    def __deepcopy__(self, memo):
        return self

    def child(self, scope, need):
        """FnInfo of a nested function found by lower.py."""
        a = scope.node.args
        q = pytypes.SimpleNamespace(__qualname__=f"{self.name}.<locals>.{scope.node.name}", __name__=scope.node.name, __code__=scope.code, __globals__=self.fn.__globals__,
                                    __defaults__=tuple(ast.literal_eval(d) for d in a.defaults) if scope.direct else (),
                                    __kwdefaults__={p.arg: ast.literal_eval(d) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d} if scope.direct else {})
        r = FnInfo(None, q, self.nat, None, scope.node)
        r.saved, r.parent, r.ncaps, r.closure = scope.node, self, len(need), False
        return r

    @property
    def root(self):
        return self if self.parent is None else self.parent.root

    def spread(self, full):
        """All parameter values in order -> (args, kwargs) of an ordinary call."""
        co = self.fn.__code__
        n, k = co.co_argcount, co.co_argcount + co.co_kwonlyargcount
        args, kw = full[:n], dict(zip(co.co_varnames[n:k], full[n:k]))
        if co.co_flags & 4:
            args += tuple(full[k])
        if co.co_flags & 8:
            kw.update(full[-1])
        return args, kw

    def load_ast(self):
        if self.node is None:
            co = self.fn.__code__
            free = set(co.co_freevars) - {"__class__", ".type_params"}
            node = _source_of(co)
            if free:                                         # def f[T](...): fine while T is only used in annotations
                if node is None or free - {t.name for t in getattr(node, "type_params", ())} or free & C.values_used(node):
                    raise C.Unsupported("closure")
            if node is None:
                raise C.Unsupported("source not found")
            self.node, self.tree = node, _module_ast(co.co_filename, co)[0]
        return self.node


def signature_of(node, ncaps, info):
    """Signature of a nested function without the captured variables in front."""
    a = node.args
    pos = (a.posonlyargs + a.args)[ncaps:]
    return _rt.Sig(tuple(sys.intern(getattr(p, "fp_name", p.arg)) for p in pos + a.kwonlyargs), len(pos), len(a.posonlyargs) - ncaps, len(a.kwonlyargs), bool(a.vararg), bool(a.kwarg), info)


def signature(co, info=None):
    n = co.co_argcount + co.co_kwonlyargcount
    return _rt.Sig(tuple(map(sys.intern, co.co_varnames[:n])), co.co_argcount, co.co_posonlyargcount, co.co_kwonlyargcount, bool(co.co_flags & 4), bool(co.co_flags & 8), info)


def _closure_hook(f, *call):
    """Attributes of a function object created by compiled code, and the TypeError of a call that does not match its signature."""
    code, g, qualname = f.sig.info
    if not call or len(call) == 1:
        name = call[0]
        if name == "__name__":
            return code.co_name
        if name == "__qualname__":
            return qualname
        if name == "__module__":
            return g.get("__name__")
        if name == "__globals__":
            return g
        if name not in ("__doc__", "__code__", "__signature__", "__annotations__", "__type_params__"):
            raise AttributeError(name)
    p = pytypes.FunctionType(code, g, code.co_name, f.__defaults__, tuple(pytypes.CellType() for _ in code.co_freevars))
    p.__qualname__ = qualname
    p.__kwdefaults__ = f.__kwdefaults__
    if len(call) == 1:
        return inspect.signature(p) if name == "__signature__" else getattr(p, name)
    inspect.signature(p).bind(*call[0], **call[1])       # the usual reason to be here: raises TypeError
    raise TypeError(f"{qualname}() arguments do not match")


_rt.set_closure_hook(_closure_hook)


BUILTINS = dict(vars(builtins))


class Unit:
    """All jitted functions of one module; compiled together so calls are direct."""
    units = {}

    def __init__(self, g):
        self.globals = g
        self.fns = {}                    # JitFunc -> FnInfo
        self.serial = 0
        self.modules = []                # keep loaded code alive
        self.entries = {}                # JitFunc -> FnInfo of functions that have compiled code
        self.class_consts = set()        # names of class attributes whose value is in compiled code
        self.stale = True                # functions or classes were added since the last compilation
        self.guess = True                # see Module.sure in core/check.py
        self.exact = False               # __fastpy_exact__ = True in the module: always Python's answer, see core/exact.py
        self.running = []                # where the machine code that is in use looks whether it still is
        self.unsafe = set()              # names of methods that were replaced
        self.base, self.codes, self.paused, self.late, self.fixed, self.changes = {}, {}, set(), set(), set(), {}      # see replaced()
        self.outer = set()               # functions of other modules that are watched: "heapq.heappop"
        self.core = {}                   # JitFunc -> FnInfo of those compiled by fastpy.core

    @classmethod
    def of(cls, g):
        u = cls.units.get(id(g))
        if u is None:
            u = cls.units[id(g)] = cls(g)
        return u

    def add(self, fn, nat, owner=None, node=None):
        self.plain, self.again = _rt.PLAIN, _rt.AGAIN        # (still there when Python shuts down)
        jf = _rt.JitFunc(fn, self.hook)
        jf.sig = signature(fn.__code__)
        if fn.__code__.co_flags & inspect.CO_COROUTINE:
            inspect.markcoroutinefunction(jf)
        self.fns[jf] = FnInfo(jf, fn, nat, owner, node)
        self.stale = True
        self.retry()
        return jf

    def changed(self, name=None, new=None):
        """A variable that compiled code took as constant has another value now.  The second time it counts as a variable: compiled code looks it up at each use."""
        if name in self.late and name not in self.fixed:        # (one function may have been compiled when it was a function, another one when it was something else)
            return
        if name is not None:
            self.changes[name] = self.changes.get(name, 0) + 1
        if self.core:
            self.invalidate()

    def replaced(self, name, new):
        """Something else is put into the module builtins (often for a moment, as mock.patch does).  Python runs the functions until the old value is back."""
        if BUILTINS is None or name not in self.base:          # (None: Python is shutting down)
            return
        if new is self.base[name]:
            self.paused.discard(name)
            if not self.paused:
                for jf, (at, n) in self.codes.items():
                    _rt.set_entry(jf, at, n)
                for a in self.running:
                    ctypes.c_int64.from_address(a).value = 0
        elif new is BUILTINS.get(name):              # it was compiled while there was something else
            self.invalidate()
            self.retry()
        else:
            self.paused.add(name)
            for jf in self.codes:
                _rt.set_entry(jf, 0, 0)
            for a in self.running:
                ctypes.c_int64.from_address(a).value = 1

    def class_changed(self, name, constant):
        """cls.name has a new value, or a new class below a native class defines it."""
        if constant:
            if name in self.class_consts and self.entries:
                self.invalidate()
        elif name not in self.unsafe and self.entries:
            self.invalidate()                            # look_at_classes() sees what it is now

    def look_at_classes(self):
        """Compiled code calls methods of native classes directly.  Functions that use a method which was replaced stay in Python.
        (For a Python class below that has its own method, see overridden().)"""
        for c in {i.owner for i in self.fns.values() if i.owner is not None}:
            mine = {i.jf for i in self.fns.values() if i.owner is c}
            for n in {i.fn.__name__ for i in self.fns.values() if i.owner is c}:
                if c.__dict__.get(n) not in mine:
                    self.unsafe.add(n)
        if self.unsafe:
            for i in self.fns.values():
                if not i.bad and i.node is not None and uses(i.saved or i.node, self.unsafe):
                    i.bad = "a method it uses was replaced"

    def retry(self):
        """A hint may name a class that is defined further down: look at those functions again."""
        for jf, i in self.fns.items():
            if i.bad and (i.passed or i.bad.startswith("annotation")):
                i.passed = 0
                i.bad = None
                i.respecialised = 0
                jf.hook = self.hook

    def invalidate(self):
        if _rt is None:                              # Python is shutting down
            return
        self.stale = True
        _rt.outdated()
        for a in self.running:                       # calls that have not ended yet: Python goes on with them, see core/stale.py
            ctypes.c_int64.from_address(a).value = 1
        self.entries, self.core, self.running = {}, {}, []
        self.base, self.codes, self.paused, self.late, self.fixed = {}, {}, set(), set(), set()
        for jf, i in self.fns.items():
            _rt.set_entry(jf, 0, 0)
            if i.bridge is not None and not i.bridge.on and not i.bad:
                jf.hook = self.hook

    def mentions(self, new):
        """Does the source say one of these names?  (Not so when Python itself has put something there, such as __warningregistry__)"""
        trees = {id(i.tree): i.tree for i in self.fns.values()}
        if None in trees.values():
            return bool(new)
        for n in (n for t in trees.values() for n in ast.walk(t)):
            if isinstance(n, ast.Name) and n.id in new or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in new or isinstance(n, ast.alias) and (n.asname or n.name.partition(".")[0]) in new:
                return True
            if isinstance(n, ast.alias) and n.name == "*" or isinstance(n, ast.Constant) and isinstance(n.value, str) and not new.isdisjoint(re.findall(r"\w+", n.value)):      # (a hint may be a string)
                return True
        self.size, self.had = len(self.globals), set(self.globals)
        return False

    def hook(self, jf, args, kwargs, full):
        """Slow path of a call: compile, respecialise, or interpret. `full` holds every parameter in order, None if the call is wrong."""
        info = self.fns[jf]
        kwargs = kwargs or {}
        if self.paused or Unit.busy:                 # (busy: the compiler itself uses this function)
            return self.plain                         # Python runs it, but not from here: nobody should see a frame of ours
        if info.passed > 1 and jf not in self.core:      # compiled while the module was still being loaded?  Then again, when there are more names
            info.passed -= 1
            if len(self.globals) != self.size and self.mentions(self.globals.keys() - self.had):
                self.stale = True
                self.retry()
        elif info.bad and jf not in self.core:
            jf.hook = None
        if info.bad and jf not in self.core or full is None:
            return self.plain
        if jf in self.core and info.bridge is not None and info.bridge.gave_up(full):
            raise info.bridge.Again
        if jf in self.entries and any(info.entry_params[i][0] in info.entry_auto and type(a) in (list, dict, tuple, array.array) for i, a in enumerate(full)):
            if info.bridge is None:
                from .bridge import Bridge
                info.bridge = Bridge(info, self.fns, _rt)
            return info.bridge.call(info, full)
        if not Unit.turn.acquire(False):             # another thread compiles something: Python runs this call
            return self.plain
        try:
            return self.first(jf, info, full)
        finally:
            Unit.turn.release()

    def first(self, jf, info, full):
        if jf in self.core or info.respecialised >= 4:
            return self.plain
        seen = [C.typeof(a, info.nat) for a in full]
        info.observed = seen if info.observed is None else [C.join(a, b) for a, b in zip(info.observed, seen)]
        info.respecialised += 1
        self.compile(info)
        if info.bad or jf not in self.entries:
            jf.hook = None
            return self.plain
        return self.again

    busy, turn = False, _thread.allocate_lock()

    def compile(self, info):
        Unit.busy = True
        try:
            self.compile_(info)
        finally:
            Unit.busy = False

    def tell(self):
        if VERBOSE:
            for i in self.fns.values():
                if i.bad and i.jf not in self.core:
                    print(f"[fastpy] interpreting {i.name}: {i.bad}", file=sys.stderr)

    def compile_(self, info):
        """The first time, everything whose types are known; later only `info` and what it uses. Entries that exist stay valid:
        the new code has copies of its own of the functions it shares with older code, specialised for its own calls."""
        t = time.perf_counter()
        for i in self.fns.values():
            if not i.bad:
                try:
                    i.load_ast()
                except (C.Unsupported, OSError) as e:
                    i.bad = str(e)
        self.look_at_classes()
        if info.bad:
            if wanted := getattr(info.fn, "__fp_goals__", None):
                raise NotProved(f"{info.name}: {', '.join(sorted(wanted))} is not proved: {info.bad}")
            return
        everything = self.stale and PARTIAL < 2 or not PARTIAL
        if everything or self.stale:
            self.invalidate()
            self.exact = bool(self.globals.get("__fastpy_exact__"))
            relax = self.globals.get("__fastpy_relax__", ())
            if unknown := {relax} - RELAX if isinstance(relax, str) else set(relax) - RELAX:
                raise ValueError(f"__fastpy_relax__: {', '.join(sorted(unknown))} is not known, only {', '.join(sorted(RELAX))}")
            if CORE and MODE == "native":
                units.compile_(self, _rt)
            for i in self.fns.values():
                for line, code, why in getattr(i.node, "fp_bad", ()):
                    raise NotProved(f"{i.fn.__code__.co_filename}:{line}: {code}: {i.name}: {why}")
                wanted = {n for n, _ in getattr(i.node, "fp_goals", ())} | getattr(i.fn, "__fp_goals__", set())
                if wanted and i.jf not in self.core:
                    raise NotProved(f"{i.name}: {', '.join(sorted(wanted))} is not proved: {units.why.get(i.name) or i.bad or 'it is not compiled (every parameter needs a type)'}")
            for i in () if self.exact else self.fns.values():
                if i.jf not in self.core and not i.bad and "Python has to call them" in units.why.get(i.name, ""):        # (see Module.quiet)
                    i.bad, i.passed = units.why[i.name], 3
                    i.jf.hook = self.hook
                    self.size, self.had = len(self.globals), set(self.globals)
            if self.exact:                               # the rest stays in Python: the older compiler would raise OverflowError
                for i in self.fns.values():
                    if i.jf not in self.core:
                        if not i.bad:
                            i.bad, i.passed = units.why.get(i.name, "it has no types for all parameters"), 3
                            i.jf.hook = self.hook
                self.size, self.had = len(self.globals), set(self.globals)
                self.tell()
            if self.exact or info.jf in self.core:
                self.stale = False
                return
        else:
            _rt.set_entry(info.jf, 0, 0)
            self.entries.pop(info.jf, None)
        for i in self.fns.values():                      # as it was written: this compiler knows nothing of keys.py
            if i.node is not None:
                i.node = keys.back(i.node)
        src, consts, entries = C.compile_unit(self, [jf for jf in self.fns if jf not in self.core] if everything else [info.jf])
        stats["frontend_s"] += time.perf_counter() - t
        name = "u" + hashlib.sha256(src.encode()).hexdigest()[:12]
        n = _loaded[name] = _loaded.get(name, 0) + 1
        if n > 1:                                    # the same text in another module: the system would give the same code again, with the variables of the first one
            name += f"_{n}"
        self.tell()
        self.stale = False
        if not entries:
            return
        m = _load(name, _build(name, src, (*C.CFLAGS, f"-DFP_NAME=PyInit_{name}")))
        addrs = m.init(_rt.api, consts)
        self.modules.append((m, consts))
        for info, a in zip(entries, addrs):
            if info.jf is None or info.jf in self.entries:   # a nested function: reached through its parent
                continue
            co = info.fn.__code__
            _rt.set_entry(info.jf, a, -1 if co.co_flags & 12 or co.co_kwonlyargcount else co.co_argcount)
            self.entries[info.jf] = info
            info.bridge = None
            info.entry_params, info.entry_auto = list(info.params), set(info.auto_params)
        stats["compiles"] += 1


_loaded = {}                                         # name of the machine code -> how often it was wanted in this process


def outside(c):
    """The ordinary Python classes below a native class"""
    for s in type.__subclasses__(c):
        if "__fp_fields__" not in s.__dict__:
            if "__fp_temp__" in s.__dict__:              # what a native class was made from
                continue
            yield s
        yield from outside(s)


def uses(node, names):
    """May this function call a method with one of these names?  An operator can mean any special method."""
    return any(n.startswith("__") and n != "__init__" for n in names) or any(isinstance(n, ast.Attribute) and n.attr in names for n in ast.walk(node))


COMPARES = ["__lt__", "__le__", "__gt__", "__ge__", "__eq__", "__ne__"]
REFLECTED = {f"__r{x}__" for x in "add sub mul matmul truediv floordiv mod pow lshift rshift and or xor".split()}
_overriders = {}                                     # method name -> Python classes below a native class that have their own


def overridden(name):
    """Must a call of this method look at the type of the object, although no native class below has another one?"""
    return bool(_overriders.get(name))


def overriders(name):
    """Those classes"""
    return list(_overriders.get(name, ()))


def _class_hook(cls, name):
    """Called when an attribute of a native class, or of a class below one, gets a value (name), and for a new Python class below one (None)."""
    if "__fp_making__" in cls.__dict__:
        return
    above = [k for k in cls.__mro__[1:-1] if "__fp_fields__" in k.__dict__]
    if name is None and "__fp_fields__" not in cls.__dict__ and any(n in k.__dict__ and not isinstance(getattr(object, n), type(k.__dict__[n])) for k in above for n in COMPARES):
        known = overridden("compares")               # Python asks the object of the class below first
        _overriders.setdefault("compares", weakref.WeakSet()).add(cls)
        for u in () if known else list(Unit.units.values()):
            u.class_changed("__lt__", False)
    for n in [name] if name is not None else list(cls.__dict__):
        if above and n in REFLECTED and not overridden(n):
            _overriders.setdefault(n, weakref.WeakSet()).add(cls)
            for u in list(Unit.units.values()):
                u.class_changed(n, False)
        old = [k.__dict__[n] for k in cls.__mro__[name is None:-1] if n in k.__dict__ and "__fp_fields__" in k.__dict__]
        constant = not any(callable(x) or isinstance(x, (staticmethod, classmethod, property)) for x in old)
        if not old:
            continue
        if not constant and ("__fp_fields__" not in cls.__dict__ or name is not None):
            known = overridden(n)
            _overriders.setdefault(n, weakref.WeakSet()).add(cls)
            if known and "__fp_fields__" not in cls.__dict__:
                continue                             # calls of it look at the type already
        if constant or "__fp_fields__" not in cls.__dict__ or name is not None:
            for u in list(Unit.units.values()):
                u.class_changed(n, constant)


_rt.set_class_hook(_class_hook)


def _limit_hook(o, name):
    """Python code stores a number in a field that the compiled code does not expect there: it is made again."""
    for c in type(o).__mro__:
        if "__fp_fields__" in c.__dict__:
            Unit.of(sys.modules[c.__module__].__dict__).invalidate()


_rt.set_limit_hook(_limit_hook)


# ---------------------------------------------------------------- decorators
def _deco(nat):
    def d(f=None, **kw):
        if f is None:
            return lambda g: d(g, **kw)
        if isinstance(f, type):
            return struct(f, native=nat, ints=nat, **kw)
        kw.pop("assume", None)                       # (found in the syntax tree)
        if kw.keys() - GOALS:
            raise TypeError(f"@native cannot promise {', '.join(sorted(kw.keys() - GOALS))}; it can: {', '.join(sorted(GOALS))}")
        wanted = {k for k, v in kw.items() if v}
        if wanted and (not nat or MODE != "native"):
            raise TypeError(f"{f.__qualname__}: only @native functions can promise {', '.join(sorted(wanted))}")
        if wanted:                                   # (kept here too: the syntax tree may not be found)
            f.__fp_goals__ = wanted
        if kw and f.__qualname__.rpartition(".")[0].isidentifier():          # a method: its class is compiled, and finds the promise in the syntax tree
            return f
        if nat and MODE == "native" and buffers.wanted(f):
            return buffers.function(f)
        return Unit.of(f.__globals__).add(f, nat)
    return d


jit = _deco(False)            # exact Python semantics; only annotated ints are native
native = _deco(True)          # unannotated ints in this function are i64 too


def struct(cls=None, *, native=True, gc=None, ints=False):
    """Fixed-layout class with unboxed fields; its methods are compiled."""
    if cls is None:
        return lambda c: struct(c, native=native, gc=gc, ints=ints)
    g = sys.modules[cls.__module__].__dict__
    unit = Unit.of(g)
    base = cls.__bases__[0]
    if len(cls.__bases__) != 1 or not (base is object or hasattr(base, "__fp_fields__")):
        raise TypeError("a struct may only inherit from one other struct")
    inherited = dict(getattr(base, "__fp_fields__", {}))
    ann = _class_annotations(cls)
    made, shared = _dataclass(cls, g) if "__dataclass_fields__" in cls.__dict__ else ({}, ())
    ann = {n: t for n, t in ann.items() if n not in shared}
    fields = [(n, C.storage(t, field=True, g=g, nat=ints)) for n, t in ann.items()]
    if gc is None:
        gc = any(c == "O" for _, c in fields) or getattr(base, "__fp_gc__", False)
    checked = [(n, "C" if c == "O" and t is not object else "l" if c == "i" and g.get("__fastpy_exact__") else c) for (n, c), t in zip(fields, ann.values())]
    codes = getattr(base, "__fp_codes__", {})
    for k, (n, c) in enumerate(fields):
        if n in inherited:                       # another type for a field of the base: it stays where it is
            if c != codes[n] or c in "tl" and c != "O":
                if c != codes[n]:
                    raise TypeError(f"{cls.__name__}.{n}: a field of {base.__name__} can only get another type if both hold objects")
            checked[k] = *checked[k], inherited[n][0]
            if ann[n] != inherited[n][1]:
                C.VARIED.add(n)
    new = _rt.make_struct(f"{cls.__module__}.{cls.__name__}", None if base is object else base, checked, len(inherited), gc)
    allf = dict(inherited)
    for n, t in ann.items():
        allf[n] = (allf[n][0] if n in allf else len(allf), t)
    codes = {**getattr(base, "__fp_codes__", {}), **dict(fields)}
    skip = {"__dict__", "__weakref__", "__annotations__", "__annotate__", "__annotate_func__", "__annotations_cache__", "__static_attributes__",
            "__firstlineno__", "__fp_codes__", "__fp_nat__", "__fp_fields__", "__fp_gc__", "__fp_temp__", "__fp_making__", *ann}
    new.__fp_making__ = True
    cls.__fp_temp__ = True
    for x in _overriders.values():
        x.discard(cls)
    new.__fp_codes__ = codes
    new.__fp_nat__ = ints
    new.__fp_fields__, new.__fp_gc__, new.__qualname__ = allf, gc, cls.__qualname__
    body = dict(cls.__dict__)
    if "__init__" not in body and (base is object or ann):
        src = f"def __init__({', '.join(['self', *allf])}):\n" + ("".join(f"    self.{n} = {n}\n" for n in allf) or "    pass\n")
        ns = {}
        exec(compile(src, f"<struct {cls.__name__}>", "exec"), g, ns)
        fn = ns["__init__"]
        fn.__qualname__ = cls.__qualname__ + ".__init__"
        node = ast.parse(src).body[0]
        node.fp_field_params = True
        new.__init__ = unit.add(fn, native, new, node)
    for k, v in body.items():
        if k in skip or k in ann:
            continue
        f = v.__func__ if isinstance(v, (staticmethod, classmethod)) else v
        if type(f) is pytypes.FunctionType:
            for cell, name in zip(f.__closure__ or (), f.__code__.co_freevars):
                if name == "__class__" or name == "cls" and k in made and cell.cell_contents is cls:
                    cell.cell_contents = new             # super() must see the compiled class
                elif k in made and name[:17] == "__dataclass_dflt_" and cell.cell_contents in (list, dict):         # default_factory=list
                    cell.cell_contents = _maker(ann.get(name[17:-2]), g, ints, cell.cell_contents)
            if k in made:
                setattr(new, k, unit.add(f, native, new, made[k]) if made[k] is not None else f)
                continue
            v = unit.add(f, native, new) if f is v else type(v)(unit.add(f, native))
        setattr(new, k, v)
    if base is object:
        for f in _getstate, _setstate:
            if f.__name__ not in body and not {"__reduce__", "__reduce_ex__"} & body.keys():
                setattr(new, f.__name__, f)
    del new.__fp_making__
    unit.invalidate()
    unit.retry()
    unit.fresh = True
    for i in unit.fns.values():
        i.respecialised = 0
    return new


def _getstate(self):
    """For copy and pickle: the fields that have a value"""
    return {n: getattr(self, n) for n in type(self).__fp_fields__ if hasattr(self, n)} | getattr(self, "__dict__", {})


def _setstate(self, state):
    for n, v in state.items():
        object.__setattr__(self, n, v)               # (also of a frozen dataclass)


_getstate.__name__, _setstate.__name__ = "__getstate__", "__setstate__"


def _maker(a, g, nat, plain):
    """What makes the empty list or dict that a field with the annotation a holds"""
    try:
        t = C.norm(C.of_ann(a, g, nat))
    except Exception:
        return plain
    return _rt.nlist_types[t[1]] if t[0] == "nlist" and plain is list else _rt.ndict_types[t[1] + t[2]] if t[0] == "ndict" and plain is dict else plain


def _dataclass(cls, g):
    """What the module dataclasses has made for cls: {name: the function in the syntax tree that says the same, or None}, and the annotated names that are no fields"""
    import dataclasses
    made = {k: None for k, v in cls.__dict__.items() if type(f := getattr(v, "__wrapped__", v)) is pytypes.FunctionType and (f.__code__.co_filename == "<string>" or f.__module__ == "dataclasses")}
    shared = {n for n, f in cls.__dict__["__dataclass_fields__"].items() if f._field_type is not dataclasses._FIELD}
    f = sys._getframe(1)
    while f is not None and f.f_globals is not g:
        f = f.f_back
    try:
        body = _module_ast(f.f_code.co_filename, f.f_code)[0].body if f is not None else ()
    except (OSError, SyntaxError, ValueError):
        return made, shared
    node = next((n for n in body if isinstance(n, ast.ClassDef) and n.name == cls.__qualname__ and min([d.lineno for d in n.decorator_list] + [n.lineno]) == cls.__firstlineno__), None)
    r = getattr(node, "fp_record", None)
    if r is not None and not records.agrees(r, cls):
        r.odd, r.wrong = True, True
    elif r is not None:
        made.update({d.name: d for d in node.body if getattr(d, "fp_made", False) and d.name in made})
        if "__init__" in made and not r.odd and made["__init__"] is None and not any(isinstance(d, ast.AST) and not isinstance(d, ast.Constant) for _, d, *_ in r.fields):             # (check.py knows what it does)
            d = ast.parse(f"def __init__({', '.join(['self', *(n for n, *_ in r.fields)])}):\n" + ("".join(f"    self.{n} = {n}\n" for n, *_ in r.fields) or "    pass\n")).body[0]
            d.fp_field_params = d.fp_made = True
            made["__init__"] = d
    return made, shared


def _field_check(owner, name, v):
    """Called when interpreted code assigns to a field that holds an object of a declared type."""
    a = owner.__fp_fields__[name][1]
    a = eval(a, sys.modules[owner.__module__].__dict__) if isinstance(a, str) and "array" in a else a
    for x in getattr(a, "__args__", ()) if isinstance(a, pytypes.UnionType) else (a,):
        if getattr(x, "__origin__", None) is array.array:
            if type(v) is array.array and v.typecode == x.__args__[0] or v is None and x is not a:
                return v
            raise TypeError(f"{owner.__name__}.{name}: expected array[{x.__args__[0]!r}], got {type(v).__name__}")
    if a == "object" or a is object:
        _rt.trust_field()
        _rt.trust_field()                    # twice: whatever comes
        return v
    known = owner.__dict__.get("__fp_checks__", {})
    t = known.get(name)
    if t is None:
        try:
            t = C.norm(C.of_ann(a, sys.modules[owner.__module__].__dict__, owner.__fp_nat__))
        except Exception:
            t = C.OBJ
        if t == C.OBJ:
            C.LOOSE.add(name)                # not resolvable yet: compiled code has to check this field when it loads it
            return v
        if not known:
            owner.__fp_checks__ = known
        known[name] = t
    k = t[0]
    ok = {"struct": lambda: isinstance(v, t[1]) or t[2] and v is None, "nlist": lambda: type(v) is _rt.nlist_types[t[1]] or t[1] == "i" and type(v) is _rt.nlist_types["b"], "ndict": lambda: type(v) is _rt.ndict_types[t[1] + t[2]] or "i" in t[1:3] and type(v) is _rt.ndict_types["OO"],
          "list": lambda: type(v) is list, "dict": lambda: type(v) is dict, "str": lambda: type(v) is str, "bytes": lambda: type(v) is bytes,
          "tuple": lambda: type(v) is tuple and len(v) == len(t) - 1}.get(k, lambda: True)()
    if not ok and k in ("nlist", "ndict") and type(v) in (list, dict):
        from .bridge import to_native
        import warnings
        r = to_native(v, t, _rt, {}, True)
        if r is not None:
            warnings.warn(f"{owner.__name__}.{name}: an ordinary {k[1:]} was copied into native storage; later changes to the original are not shared", RuntimeWarning, stacklevel=2)
            return r
    if not ok:
        raise TypeError(f"{owner.__name__}.{name}: expected {C.show(t)}, got {type(v).__name__}")
    if k != "tuple":
        _rt.trust_field()
    return v


_rt.set_field_check(_field_check)


def _class_annotations(cls):
    """Field annotations; self-references resolve to `object` storage lazily by name."""
    import annotationlib
    return annotationlib.get_annotations(cls, format=annotationlib.Format.FORWARDREF)


def after_fork():
    """In a child process there are no other threads, which could still be compiling"""
    Unit.busy, Unit.turn = False, _thread.allocate_lock()


os.register_at_fork(after_in_child=after_fork)
