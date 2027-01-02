"""Ordinary lists and dicts passed to compiled code that expects native storage.

The argument is copied into native storage, and changes are copied back into the
caller's own object.  That is only invisible when the callee keeps no reference to
the argument, so a parameter that may escape makes the call run interpreted instead.
And nobody else may look at the object or change it before the call is over: a function that may run code of which nothing is known gets no copies either."""
import _bisect
import _thread
import array
import ast
import builtins
import io
import math
import sys
import time
import types
import warnings

from .lower import Lifted, all_args

PURE = {"get", "items", "keys", "values", "index", "count", "copy"}
READERS = {len, sum, min, max, any, all, sorted, enumerate, zip, reversed, list, tuple, set, frozenset, str, repr, print, bool, bytes, bytearray, isinstance}
LAZY = {map, filter}                                 # read the items later: fine for somebody who takes them all at once


ITEM = {"nlist": 2, "list": 1, "ndict": 4, "dict": 2}      # where the type of a list or dict has that of its items or values
KEYED = {len, sum, min, max, any, all, sorted, enumerate, zip, reversed, list, tuple, set, frozenset}      # those of them that only see the keys of a dict


def has_tuple(t):
    return t[0] == "tuple" or t[0] == "list" and has_tuple(t[1]) or t[0] == "dict" and t[2] is not None and (has_tuple(t[2]) and any(depth(x) for x in t[2][1:] if x) if t[2][0] == "tuple" else has_tuple(t[2]))


def depth(t):
    """How many containers there are in each other"""
    return 1 + depth(t[ITEM[t[0]]]) if t and t[0] in ITEM else 0


def bare(t):
    """list[int] | None -> list[int]"""
    return t[1] if t[0] == "opt" else t


class _Escape(Exception):
    pass


def place(e):
    return e.lineno, e.col_offset, e.end_lineno, e.end_col_offset


def looks(f, calls):
    """Where the function f calls methods of lists, sets, dicts and strings that take the items of their arguments, but neither change nor keep these themselves.  calls: what the checker found"""
    return {place(e): c[2] for e in ast.walk(f) if isinstance(e, ast.Call) and (c := calls.get(id(e))) and c[0] == "method" and c[2] and not c[2].strip("*S=")}


class Uses:
    """Follows every use of a container parameter. Raises _Escape, or records whether it is mutated."""

    def __init__(self, info, fns, seen, t):
        """t: the type of the parameter"""
        self.info, self.fns, self.seen = info, fns, seen
        self.types = {}                              # {depth: type of the containers there}
        while depth(t):
            self.types[depth(t)] = t
            t = t[ITEM[t[0]]]
        self.mutated, self.names = False, set()
        node = info.saved
        self.parent = {id(c): p for p in ast.walk(node) for c in ast.iter_child_nodes(p)}
        self.loads, self.stored, self.targets = {}, set(), {}
        for n in ast.walk(node):
            if isinstance(n, ast.Name):
                if isinstance(n.ctx, ast.Load):
                    self.loads.setdefault(n.id, []).append(n)
                else:
                    self.stored.add(n.id)
                    self.targets.setdefault(n.id, []).append(n)
        self.args = {a.arg for a in all_args(node)}

    def name(self, n, d):
        if (n, d) not in self.names:
            self.names.add((n, d))
            for u in self.loads.get(n, ()):
                self.use(u, d)
            if any(isinstance(p := self.parent[id(t)], ast.AugAssign) and p.target is t for t in self.targets.get(n, ())):
                self.mutated = True                      # xs += ys changes the list itself

    def bind(self, t, d):
        if not isinstance(t, ast.Name):
            raise _Escape
        self.name(t.id, d)

    def store(self, t, d):
        while isinstance(t, ast.Subscript):             # a row moved within the same (nested) container
            t = t.value
            if isinstance(t, ast.Name) and (t.id, d + 1) in self.names:
                return
        self.bind(t, d)

    def is_dict(self, d):
        return d in self.types and self.types[d][0] in ("dict", "ndict")

    def method(self, p, d):
        """x.p(...), where x is a dict with containers as values"""
        call = self.parent[id(p)]
        out = self.parent[id(call)]
        self.mutated |= p.attr not in PURE
        if p.attr in ("keys", "clear"):
            return
        if p.attr in ("items", "values") and isinstance(out, (ast.For, ast.comprehension)) and out.iter is call:
            t = out.target
            if p.attr == "values":
                return self.bind(t, d - 1)
            if isinstance(t, ast.Tuple) and len(t.elts) == 2:
                return self.bind(t.elts[1], d - 1)
        if p.attr in ("get", "pop", "setdefault") and all(isinstance(a, (ast.List, ast.Dict, ast.Constant)) and (d == 2 or not any(isinstance(n, ast.Name) for n in ast.walk(a))) for a in call.args[1:]):      # (a default that is new, and holds none of the containers)
            return self.use(call, d - 1) if not isinstance(out, ast.Expr) else None
        raise _Escape

    def taken(self, e):
        """Are all items of e used up before the next thing happens?"""
        p = self.parent[id(e)]
        if isinstance(p, ast.Call) and isinstance(p.func, ast.Attribute):
            return p.func.attr == "join" and isinstance(p.func.value, ast.Constant)
        f = self.info.fn.__globals__.get(p.func.id, getattr(builtins, p.func.id, None)) if isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id not in self.stored | self.args else None
        return e in getattr(p, "args", ()) and any(f is r for r in (list, tuple, set, frozenset, sum, min, max, any, all, sorted))

    def use(self, e, d):
        p = self.parent[id(e)]
        if isinstance(p, ast.Subscript) and p.value is e:
            if not isinstance(p.ctx, ast.Load):
                self.mutated = True
            elif d > 1:
                if isinstance(p.slice, ast.Slice):
                    raise _Escape
                self.use(p, d - 1)
            if isinstance(self.parent[id(p)], ast.AugAssign):
                self.mutated = True
        elif isinstance(p, ast.Assign) and p.value is e:
            for t in p.targets:
                if isinstance(t, (ast.Tuple, ast.List)):     # p, *q = xs reads the items
                    for x in t.elts if d > 1 else ():
                        self.bind(x, d - 1)                  # (not *q: a new list with the same rows)
                else:
                    self.store(t, d)
        elif isinstance(p, ast.AnnAssign) and p.value is e:
            self.store(p.target, d)
        elif isinstance(p, ast.Tuple):
            q = self.parent[id(p)]
            if not (isinstance(q, ast.Assign) and q.value is p and len(q.targets) == 1 and isinstance(q.targets[0], ast.Tuple)
                    and len(q.targets[0].elts) == len(p.elts)):
                raise _Escape
            self.store(q.targets[0].elts[next(i for i, x in enumerate(p.elts) if x is e)], d)
        elif isinstance(p, (ast.For, ast.comprehension)) and p.iter is e:
            if d > 1 and not self.is_dict(d):
                self.bind(p.target, d - 1)
        elif isinstance(p, (ast.Compare, ast.UnaryOp)) or isinstance(p, (ast.If, ast.While, ast.IfExp, ast.Assert)) and p.test is e:
            pass
        elif isinstance(p, ast.Return):
            if d != self.top:
                raise _Escape
        elif isinstance(p, ast.Attribute) and isinstance(self.parent[id(p)], ast.Call) and d > 1 and self.is_dict(d):
            self.method(p, d)
        elif isinstance(p, ast.Attribute) and isinstance(self.parent[id(p)], ast.Call):
            if d > 1 and p.attr not in ("index", "count"):
                raise _Escape
            self.mutated |= p.attr not in PURE
        elif isinstance(p, Lifted):                      # a nested function: the variable it closes over
            if not any(x is e for x in p.caps + p.args):
                raise _Escape
            i = next(i for i, x in enumerate(p.caps + p.args) if x is e)
            if p.info.lazy and not isinstance(self.parent[id(p)], (ast.Call, ast.For)):      # may outlive this call
                raise _Escape
            self.mutated |= mutates(p.info, all_args(p.info.saved)[i].arg, self.types[d], self.fns, self.seen)
        elif self.is_dict(d) and isinstance(p, ast.Starred) and isinstance(self.parent[id(p)], (ast.List, ast.Tuple, ast.Set)):
            pass                                         # (its keys)
        elif d == 1 and (isinstance(p, ast.BinOp) or isinstance(p, ast.AugAssign) and p.value is e or isinstance(p, ast.FormattedValue) or isinstance(p, ast.Starred) and isinstance(self.parent[id(p)], (ast.List, ast.Tuple, ast.Set, ast.Call))):
            pass                                         # makes a new object out of the elements
        elif isinstance(p, ast.Call) and isinstance(p.func, ast.Attribute) and (how := getattr(self.info, "looks", {}).get(place(p))) and (d == 1 or self.is_dict(d) and "=" not in how):
            pass                                         # out.extend(xs), s.union(d): only what is in it goes there
        elif isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id not in self.stored | self.args and any(x is e for x in p.args):
            f = self.info.fn.__globals__.get(p.func.id, getattr(builtins, p.func.id, None))
            callee = self.fns.get(f) if type(f) is type(self.info.jf) else None
            if callee is None:
                if not (f is len or d == 1 and (any(f is r for r in READERS) or any(f is r for r in LAZY) and self.taken(p)) or self.is_dict(d) and any(f is r for r in KEYED)):
                    raise _Escape
                return
            if callee.saved is None or p.keywords:
                raise _Escape
            i = next(i for i, x in enumerate(p.args) if x is e)
            self.mutated |= mutates(callee, all_args(callee.saved)[i].arg, self.types[d], self.fns, self.seen)
        else:
            raise _Escape


def mutates(info, param, t, fns, seen):
    """Does the function change the container of type t that it gets as param, or one in it?"""
    key, d = (info, param), depth(t)
    if key in seen:
        return False
    seen.add(key)
    u = Uses(info, fns, seen, t)
    u.top = d
    u.name(param, d)
    if param in u.stored and d > 1:                  # `if xs is None: xs = []` is fine
        raise _Escape
    return u.mutated


EXACT = {"i": {int}, "w": {int}, "B": {int}, "u": {int}, "d": {float}, "?": {bool}, "O": None}


PICK_FROM, PICK_SIZES, PICK_AGAIN, PICK_ALONE = 512, 64, 512, 0                 # see Bridge.pick


def to_native(v, t, rt, memo, loose=False):
    """Native copy of a Python list/dict, or None if an element would change type."""
    if id(v) in memo:
        return memo[id(v)][1]
    if t[0] == "tuple" and type(v) is tuple and len(v) == len(t) - 1:
        r = tuple(to_native(x, e, rt, memo, loose) if type(x) in (list, dict, tuple) else x for x, e in zip(v, t[1:]))
        if any(x is None and y is not None for x, y in zip(r, v)):
            return None
    elif t[0] in ("vt", "tuple", "obj"):
        return v
    elif t[0] == "dict" and type(v) is dict:
        r = {k: to_native(x, t[2], rt, memo, loose) if type(x) in (list, dict, tuple) else x for k, x in v.items()}
        if any(x is None and y is not None for x, y in zip(r.values(), v.values())):
            return None
        if all(x is y for x, y in zip(r.values(), v.values())):
            r = v
    elif t[0] == "nlist" and type(v) is array.array and depth(t) == 1 and t[1] in "id" and (v.typecode in "fd") == (t[1] == "d") and v.typecode not in "uw":
        r = rt.nlist_types[t[1]](v)
    elif t[0] == "list" and type(v) is list:
        r = [to_native(x, t[1] or ("obj",), rt, memo, loose) if type(x) in (list, dict, tuple) else x for x in v]
        if any(x is None and y is not None for x, y in zip(r, v)):
            return None
        if all(x is y for x, y in zip(r, v)):        # it is what the compiled code expects: no copy, which would hold what the function takes out of the list
            r = v
    elif t[0] == "nlist" and type(v) is list:
        cls = rt.nlist_types[t[1]]
        if depth(t) > 1:
            v2 = [x if type(x) is not list and type(x) is not dict else to_native(x, t[2], rt, memo, loose) for x in v]
            if any(x is None for x in v2):
                return None
            r = cls(v2)
        else:
            if EXACT[t[1]] and not set(map(type, v)) <= EXACT[t[1]] and not (loose and t[1] == "d" and set(map(type, v)) <= {int, float}):
                return None
            r = cls(v)
    elif t[0] == "ndict" and type(v) is dict and depth(t) == 1:
        if EXACT[t[1]] and not set(map(type, v)) <= EXACT[t[1]] or EXACT[t[2]] and not set(map(type, v.values())) <= EXACT[t[2]]:
            return None
        r = rt.ndict_types[t[1] + t[2]](v)
    else:
        return None
    memo[id(v)] = (v, r)
    return r


def to_ordinary(x, back):                            # (not inside copy_back: a function that knows itself would keep everything alive until the next collection)
    if id(x) in back:
        return back[id(x)]
    if "ndict" in type(x).__name__ or type(x) is dict:
        return {k: to_ordinary(v, back) for k, v in x.items()}
    return x if "nlist" not in type(x).__name__ and type(x) is not list else [to_ordinary(y, back) for y in x]


def copy_back(memo):
    back = {id(n): o for o, n in memo.values()}
    for o, n in memo.values():
        if o is n:
            continue
        if type(o) is dict:
            items = [(k, to_ordinary(v, back)) for k, v in n.items()]
            o.clear()
            o.update(items)
        elif type(o) is array.array:
            o[:] = array.array(o.typecode, n)
        else:
            o[:] = [to_ordinary(x, back) for x in n] if "nlist_O" in type(n).__name__ or type(n) is list else list(n)


def harmless(f):
    """Is f written in C, and does it look at nothing but its arguments?"""
    if f is print:
        o = sys.stdout
        return type(o) is io.StringIO or type(o) is io.TextIOWrapper and type(o.buffer) is io.BufferedWriter and type(o.buffer.raw) is io.FileIO
    return type(f) is type(len) and f.__self__ in (time, math, _bisect)


class Bridge:
    """Per-function state for calls whose arguments are not in native storage."""

    class Again(Exception):
        """The compiled function gave up before it changed anything"""

    def gave_up(self, full):
        given = self.given.get(_thread.get_ident())
        return given is not None and len(full) == len(given) and all(a is b for a, b in zip(full, given))

    def __init__(self, info, fns, rt):
        self.rt, self.on, self.never, self.given = rt, True, False, {}      # given: {thread: what it has handed to the compiled code}
        self.exact = bool(info.fn.__globals__.get("__fastpy_exact__"))
        self.t_copy = self.t_run = 0.0
        self.restarts = 0                            # calls that Python did after all, from the start: explain.py
        self.tried = {}                              # {how large the arguments are: see `pick`}
        self.types, self.mutates = {i: bare(t) for i, (n, t) in enumerate(info.entry_params) if n in info.entry_auto}, False
        try:
            for i, (n, t) in enumerate(info.entry_params):
                if n in info.entry_auto:
                    t = bare(t)
                    if has_tuple(t):
                        raise _Escape
                    self.mutates |= mutates(info, n, t, fns, set())
        except _Escape:
            self.on = False

    def convert(self, a, t, memo, *strict):
        try:
            return to_native(a, t, self.rt, memo, *strict)
        except OverflowError:
            if self.exact:                           # Python can do it
                return None
            raise

    def alone(self, info, args, memo):
        """Can nobody else see the lists while the function runs?  (Some functions of modules are all right, as long as nobody has put others in their place.)"""
        g = info.fn.__globals__
        for x in getattr(info, "asks", (None,)):
            if x is None:
                return False
            from .core.check import defaults_of
            who, f = x[0], None
            if type(who) is int:
                f = args[who] if who < len(args) else None
            elif who[0] == "global":
                f = g.get(who[1], getattr(builtins, who[1], None))
            else:
                n, _, p = who[1].partition(" ")
                f = defaults_of(g[n])[p] if n in g else None
            if type(f) is list and x[1] == "append" and id(f) not in memo:
                continue                             # log.append(...), and log is none of the arguments
            if x[1] is not None:
                f = vars(f).get(x[1]) if type(f) is types.ModuleType else None
            if not harmless(f):
                return False
        return True

    def pick(self, args):
        """Where making the copies takes longer than what the function then does, Python may be faster.  That is measured, for each size of the arguments: three calls each way, and
        after that the better one, with a look at the other one now and then.  -> [best time here, best time of Python, calls, does copying take longer?] or None: no question"""
        if not self.exact or _thread._count() > PICK_ALONE:      # (only there both always give the same.)  With other threads the compiled code has more than its speed to offer: it may run without the GIL
            return None
        size, large = [], False
        for i, a in enumerate(args):
            if i in self.types and type(a) in (list, dict, array.array):
                size.append(len(a).bit_length())
                large |= len(a) >= PICK_FROM
            elif type(a) is int:
                size.append(a.bit_length())
        if not large:
            return None
        size = tuple(size)
        p = self.tried.get(size)
        if p is None and len(self.tried) < PICK_SIZES:
            p = self.tried[size] = [9e9, 9e9, 0, False]
        return p

    def python(self, info, args, p):
        t = time.perf_counter()
        try:
            return self.go(info, info.fn, args)
        finally:
            t = time.perf_counter() - t
            p[1] = min(p[1], t) if t < 4 * p[1] else 9e9      # (much longer than before: it has other work to do now, so both are tried again)
            if p[1] == 9e9:
                p[0], p[2] = 9e9, 0

    def go(self, info, f, full):
        args, kw = info.spread(tuple(full))
        return f(*args, **kw)

    def keep(self, info, args):
        """A method of a native class may store its argument in a field, which holds native storage: hand it a copy."""
        new, memo = list(args), {}
        for i, t in self.types.items():
            if type(args[i]) in (list, dict, tuple, array.array):
                new[i] = self.convert(args[i], t, memo, True)
                if new[i] is None:
                    return self.go(info, info.fn, args)
                warnings.warn(f"{info.name}: ordinary {type(args[i]).__name__} {info.entry_params[i][0]!r} was copied into native storage; later changes to the original are not shared",
                              RuntimeWarning, stacklevel=4)
        return self.go(info, info.jf, new)

    def back(self, me, old):
        if old is None:
            self.given.pop(me, None)
        else:
            self.given[me] = old

    def call(self, info, args):
        if not self.on:
            if info.owner is not None:
                return self.keep(info, args)
            info.jf.hook = None                      # from now on without this detour
            return self.go(info, info.fn, args)
        if self.never:
            return self.go(info, info.fn, args)
        p = self.pick(args)
        if p is not None:
            p[2] += 1
            if p[3] and p[2] > 3 and (p[2] <= 6 or (p[1] < .9 * p[0]) ^ (p[2] % PICK_AGAIN == 0)):
                return self.python(info, args, p)
        t0 = time.perf_counter()
        memo, new = {}, list(args)
        for i, t in self.types.items():
            if type(args[i]) in (list, dict, array.array):
                new[i] = self.convert(args[i], t, memo)
                if new[i] is None:
                    return self.go(info, info.fn, args)
        if any(o is not n for o, n in memo.values()) and not self.alone(info, args, memo):
            self.never = None in getattr(info, "asks", (None,))
            if self.never and info.owner is None and not self.given:
                info.jf.hook = None                  # from now on without this detour
            return self.go(info, info.fn, args)
        t1 = time.perf_counter()
        me = _thread.get_ident()
        old = self.given.get(me)
        self.given[me] = new
        try:
            r = self.go(info, info.jf, new)
        except self.Again:                           # the function starts again with the lists as they were
            self.restarts += 1
            self.back(me, old)
            memo.clear()
            return self.go(info, info.fn, args)
        finally:
            self.back(me, old)
            t2 = time.perf_counter()
            if self.mutates:
                copy_back(memo)
        for o, n in memo.values():
            if r is n:
                r = o
        t3 = time.perf_counter()
        if p is not None:
            p[0], p[3] = min(p[0], t3 - t0), p[3] or t1 - t0 + t3 - t2 > t2 - t1
        self.t_copy += t1 - t0 + t3 - t2
        self.t_run += t2 - t1
        if self.t_copy > (0.0004 if self.exact else 0.002) and self.t_copy > 20 * self.t_run:    # copying costs more than interpreting would
            self.on = False
            if info.owner is None and not self.given:
                info.jf.hook = None                  # ordinary lists go to Python at once; native ones still reach the compiled code
        return r
