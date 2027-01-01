"""fastpy: a Python superset with native ints, typed containers and a method JIT.

Every construct is an ordinary Python object, so a program that uses fastpy also
runs unmodified on plain CPython or PyPy with FASTPY_MODE=off ("erased" mode).

FASTPY_MODE selects how much the compiler may specialise (used for ablation):
  off      decorators do nothing, nlist = list, ndict = dict
  plain    all annotations ignored; types only observed at run time, like ordinary
           code under a method JIT (struct = normal class, nlist = list)
  boxed    compiled, but every value is a PyObject and every op a C-API call
  guarded  boxed + inline type-guarded fast paths
  tagged   float unboxed; every int (also i64) is a tagged small-int/bigint
  scalar   i64/u64 are machine ints; containers stay list/dict of objects
  native   scalar + nlist/ndict with unboxed storage          (default)
  wrap     native without overflow checks (C semantics; for measurement only)
"""
import os
import sys

MODES = ("off", "plain", "boxed", "guarded", "tagged", "scalar", "native", "wrap")
# uv ignores the upper bound of requires-python, so that a project may well get a newer Python than the compiler knows
UNSUPPORTED = None if sys.implementation.name != "cpython" or sys.version_info[:2] == (3, 14) and "t" not in sys.abiflags \
    else f"fastpy compiles for CPython 3.14 with the GIL only, this is {sys.version.split()[0]}{' without it' if 't' in sys.abiflags else ''}"
MODE = os.environ.get("FASTPY_MODE") or ("off" if UNSUPPORTED or sys.implementation.name != "cpython" else "native")
if UNSUPPORTED and not os.environ.get("FASTPY_MODE"):
    import warnings
    warnings.warn(f"{UNSUPPORTED}: nothing is compiled, Python runs the program.  In a uv project: uv python pin 3.14", RuntimeWarning, stacklevel=2)
if MODE not in MODES:
    raise ValueError(f"FASTPY_MODE must be one of {MODES}")

__all__ = ["i64", "i32", "i8", "i16", "u8", "u16", "u32", "u64", "f32", "f64", "buffer", "nlist", "ndict", "irange", "jit", "native", "struct", "typed", "MODE"]


def _int_type(name, lo, hi):
    class T(int):
        __slots__ = ()

        def __new__(cls, x=0):
            v = int(x)
            if not lo <= v <= hi:
                raise OverflowError(f"value does not fit {name}")
            return v
    T.__name__ = T.__qualname__ = name
    return T


i64 = _int_type("i64", -2**63, 2**63 - 1)
i32 = _int_type("i32", -2**31, 2**31 - 1)
u64 = _int_type("u64", 0, 2**64 - 1)
u8 = _int_type("u8", 0, 255)
i8, i16 = _int_type("i8", -2**7, 2**7 - 1), _int_type("i16", -2**15, 2**15 - 1)
u16, u32 = _int_type("u16", 0, 2**16 - 1), _int_type("u32", 0, 2**32 - 1)
f64 = float


class f32(float):
    """The item type of buffers of 32-bit floats; computing is done with 64 bits."""
    __slots__ = ()


class buffer:
    """buffer[T] or buffer[T, dimensions] in an annotation: memory with items of type T that any object may own
    (bytes, bytearray, array.array, memoryview, mmap, a NumPy array ...).  It is used in place, never copied."""
    def __class_getitem__(cls, item):
        t, nd = item if isinstance(item, tuple) else (item, 1)
        if t not in (int, float, bool, i8, u8, i16, u16, i32, u32, i64, u64, f32) or type(nd) is not int or not 1 <= nd <= 4:
            raise TypeError(f"not a buffer type: {item!r}")
        import types
        return types.GenericAlias(cls, item)

    def __new__(cls, *a):
        raise TypeError("buffer[T] is for annotations; make an array.array, a bytearray or a NumPy array")

irange = range          # inside compiled code: the loop variable is an i64


def _auto_init(cls):
    if not any("__init__" in b.__dict__ for b in cls.__mro__[:-1]):
        names = [n for b in reversed(cls.__mro__[:-1]) for n in b.__dict__.get("__annotations__", None) or getattr(b, "__annotations__", {})]
        ns = {}
        exec(f"def __init__(self, {', '.join(names)}):\n" + ("".join(f"    self.{n} = {n}\n" for n in names) or "    pass\n"), ns)
        cls.__init__ = ns["__init__"]
    return cls


class _Block:
    """`with no_python:` ... : the compiler has to prove this about these lines, see theorems/claims.py"""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"fastpy.{self.name}"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None


no_python, no_gil, known_types = map(_Block, ("no_python", "no_gil", "known_types"))


class NotProved(TypeError):
    """A function promises something, and the compiler finds no proof"""


def typed(hint, value, strict=True):
    return value


if MODE == "off":
    class nlist(list):
        def __class_getitem__(cls, item):
            return list

    class ndict(dict):
        def __class_getitem__(cls, item):
            return dict

    def jit(f=None, **kw):
        return (lambda g: jit(g)) if f is None else _auto_init(f) if isinstance(f, type) else f
    native = jit

    def struct(cls=None, **kw):
        return struct if cls is None else _auto_init(cls)
elif MODE == "plain":
    from .engine import nlist, ndict, jit  # noqa: F401

    def native(f=None, **kw):
        return (lambda g: native(g, **kw)) if f is None else struct(f) if isinstance(f, type) else jit(f)

    def struct(cls=None, **kw):
        if cls is None:
            return struct
        for k, v in list(cls.__dict__.items()):
            if type(v) is type(struct):
                setattr(cls, k, jit(v))
        return _auto_init(cls)
else:
    def __getattr__(name):                           # the compiler is loaded when first used
        if name in ("nlist", "ndict", "jit", "native", "struct", "typed"):
            from . import engine
            g = globals()
            for n in ("nlist", "ndict", "jit", "native", "struct", "typed"):
                g[n] = getattr(engine, n)
            return g[name]
        if name in ("engine", "compiler", "bridge"):
            import importlib
            return importlib.import_module("fastpy." + name)
        raise AttributeError(f"module 'fastpy' has no attribute {name!r}")
