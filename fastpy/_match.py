"""Run-time helpers for statements that are rewritten by lower.py."""
import builtins
import collections.abc
import importlib
import sys
import types


def is_sequence(x):
    return type(x).__flags__ & 1 << 5 != 0


def is_mapping(x):
    return type(x).__flags__ & 1 << 6 != 0


def middle(s, before, after):
    return list(s[before:len(s) - after]) if type(s) in (list, tuple) else [s[i] for i in range(before, len(s) - after)]


_MISSING = object()


def values(m, keys):
    """Values of the keys, None if one is missing."""
    if len(set(keys)) != len(keys):
        raise ValueError(f"mapping pattern checks duplicate key ({next(k for i, k in enumerate(keys) if k in keys[:i])!r})")
    r = tuple(m.get(k, _MISSING) for k in keys)
    return None if any(v is _MISSING for v in r) else r


def rest(m, keys):
    r = dict(m)
    for k in keys:
        del r[k]
    return r


SELF = (bool, bytearray, bytes, dict, float, frozenset, int, list, set, str, tuple)


def attributes(x, cls, n, names):
    """Class pattern: values of the first n positional attributes and of `names`; None if x does not match."""
    if not isinstance(cls, type):
        raise TypeError("called match pattern must be a class")
    if not isinstance(x, cls):
        return None
    if n:
        order = getattr(cls, "__match_args__", None)
        if order is None:
            if n == 1 and issubclass(cls, SELF):
                try:
                    return (x, *(getattr(x, a) for a in names))
                except AttributeError:
                    return None
            order = ()
        if type(order) is not tuple:
            raise TypeError(f"{cls.__name__}.__match_args__ must be a tuple (got {type(order).__name__})")
        if len(order) < n:
            raise TypeError(f"{cls.__name__}() accepts {len(order)} positional sub-pattern{'s' * (len(order) != 1)} ({n} given)")
        for a in order[:n]:
            if type(a) is not str:
                raise TypeError(f"__match_args__ elements must be strings (got {type(a).__name__})")
            if a in names:
                raise TypeError(f"{cls.__name__}() got multiple sub-patterns for attribute '{a}'")
        names = order[:n] + names
    try:
        return tuple(getattr(x, a) for a in names)
    except AttributeError:
        return None


def import_(name, whole):
    m = importlib.import_module(name)
    return m if whole else sys.modules[name.partition(".")[0]]


def import_from(module, package, level, names):
    m = builtins.__import__(module, {"__package__": package, "__name__": package}, None, names, level)
    r = []
    for n in names:
        try:
            r.append(getattr(m, n))
        except AttributeError:
            sub = sys.modules.get(f"{m.__name__}.{n}")
            if sub is None:
                raise ImportError(f"cannot import name {n!r} from {m.__name__!r} ({getattr(m, '__file__', None) or 'unknown location'})", name=m.__name__, path=getattr(m, "__file__", None)) from None
            r.append(sub)
    return tuple(r)


class Class:
    """A class statement inside a compiled function: the body itself runs interpreted."""

    def __init__(self, code, g):
        self.code, self.g = code, g

    def __deepcopy__(self, memo):
        return self

    def __call__(self, values, *bases, **kw):
        it, code = iter(values), self.code
        cells = tuple(types.CellType() if n == "__class__" else types.CellType(next(it)) for n in code.co_freevars)
        return builtins.__build_class__(types.FunctionType(code, self.g, code.co_name, None, cells), code.co_name, *bases, **kw)


def aiter_(x):
    f = getattr(type(x), "__aiter__", None)
    if f is None:
        raise TypeError(f"'async for' requires an object with __aiter__ method, got {type(x).__name__}")
    it = f(x)
    if not hasattr(type(it), "__anext__"):
        raise TypeError(f"'async for' received an object from __aiter__ that does not implement __anext__: {type(it).__name__}")
    return it

