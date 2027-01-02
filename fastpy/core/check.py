"""Type checking.  Fills `types` (id of expression node -> type) for the lowering
and collects every problem instead of stopping at the first."""
import ast
import builtins
import collections
import copy
import json
import math
import operator
import os
import sys
from dataclasses import asdict, dataclass

from . import match, named as tuples, records
from .keys import keyed
from ..theorems import apply as theorems
from .ir import ARRAY, ANY, BOOL, BYTES, CHAR, FLOAT, INT, MATH, NONE, OBJ, STR, EXC, ELEM, head, is_buf, is_list, is_named, is_opt, is_ref, is_set, is_sub, is_tuple, show

NUM = (INT, FLOAT, BOOL)
BUILTINS = {"len", "range", "abs", "min", "max", "int", "float", "bool", "str", "repr", "ord", "chr", "sum", "any", "all", "sorted", "list", "tuple", "set", "frozenset", "dict", "bytes",
            "enumerate", "zip", "reversed", "round", "divmod", "isinstance", "print", "super"}
L_STR = ("list", STR)
# arguments ("|": the rest is optional) and result.  s str  y bytes  i int  b bool  S an iterable of str  Y bytes or an int  T/K/V the types of the container
FLAGS = ("isdigit isalpha isalnum isspace isupper islower istitle isascii", "isdecimal isnumeric isidentifier isprintable")
STR_METHODS = {**dict.fromkeys("upper lower title capitalize casefold swapcase".split(), ("", STR)), **dict.fromkeys(" ".join(FLAGS).split(), ("", BOOL)),
               **dict.fromkeys(("strip", "lstrip", "rstrip"), ("|s", STR)), **dict.fromkeys(("startswith", "endswith"), ("s|ii", BOOL)),
               **dict.fromkeys("find rfind index rindex count".split(), ("s|ii", INT)), "replace": ("ss|i", STR), "zfill": ("i", STR), "expandtabs": ("|i", STR),
               **dict.fromkeys(("ljust", "rjust", "center"), ("i|s", STR)), **dict.fromkeys(("split", "rsplit"), ("|si", L_STR)), "splitlines": ("|b", L_STR),
               **dict.fromkeys(("partition", "rpartition"), ("s", ("tuple", STR, STR, STR))), **dict.fromkeys(("removeprefix", "removesuffix"), ("s", STR)),
               "join": ("S", STR), "encode": ("|ss", BYTES)}
BYTES_METHODS = {**dict.fromkeys("upper lower title capitalize swapcase".split(), ("", BYTES)), **dict.fromkeys(FLAGS[0].split(), ("", BOOL)),
                 **dict.fromkeys(("strip", "lstrip", "rstrip"), ("|y", BYTES)), **dict.fromkeys(("startswith", "endswith"), ("y|ii", BOOL)),
                 **dict.fromkeys("find rfind index rindex count".split(), ("Y|ii", INT)), "replace": ("yy|i", BYTES), "zfill": ("i", BYTES),
                 **dict.fromkeys(("ljust", "rjust", "center"), ("i|y", BYTES)), **dict.fromkeys(("split", "rsplit"), ("|yi", ("list", BYTES))), "decode": ("|ss", STR), "hex": ("", STR), "join": ("J", BYTES)}
LIST_METHODS = {"append": ("T", NONE), "pop": ("|i", "T"), "insert": ("iT", NONE), "extend": ("*", NONE), "remove": ("T", NONE), "index": ("T", INT), "count": ("T", INT),
                "reverse": ("", NONE), "sort": ("", NONE), "clear": ("", NONE), "copy": ("", "self")}
DICT_METHODS = {"get": ("K|V", "V"), "pop": ("K|V", "V"), "setdefault": ("KV", "V"), "clear": ("", NONE), "copy": ("", "self"), "update": ("=", NONE)}
SET_METHODS = {"add": ("T", NONE), "discard": ("T", NONE), "remove": ("T", NONE), "pop": ("", "T"), "clear": ("", NONE), "copy": ("", "self"), "symmetric_difference": ("*", "self"), "symmetric_difference_update": ("*", NONE),
               **dict.fromkeys(("union", "intersection", "difference"), ("**", "self")), **dict.fromkeys(("update", "intersection_update", "difference_update"), ("**", NONE)), **dict.fromkeys(("issubset", "issuperset", "isdisjoint"), ("*", BOOL))}
FROZEN_METHODS = {k: v for k, v in SET_METHODS.items() if k not in ("add", "discard", "remove", "pop", "clear") and "update" not in k}
METHODS = {"frozenset": FROZEN_METHODS, STR: STR_METHODS, BYTES: BYTES_METHODS, "list": LIST_METHODS, "dict": DICT_METHODS, "set": SET_METHODS}
COMPUTE = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
           ast.LShift: operator.lshift, ast.RShift: operator.rshift, ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor}
DUNDER = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "truediv", ast.FloorDiv: "floordiv", ast.Mod: "mod", ast.Pow: "pow", ast.MatMult: "matmul", ast.BitAnd: "and",
          ast.BitOr: "or", ast.BitXor: "xor", ast.LShift: "lshift", ast.RShift: "rshift", ast.USub: "neg", ast.UAdd: "pos", ast.Invert: "invert",
          ast.Lt: "lt", ast.LtE: "le", ast.Eq: "eq", ast.NotEq: "ne", ast.Gt: "gt", ast.GtE: "ge"}
MATH2 = {"atan2": (FLOAT, FLOAT, FLOAT), "hypot": (FLOAT, FLOAT, FLOAT), "copysign": (FLOAT, FLOAT, FLOAT), "fmod": (FLOAT, FLOAT, FLOAT), "pow": (FLOAT, FLOAT, FLOAT), "gcd": (INT, INT, INT), "lcm": (INT, INT, INT),
         "isqrt": (INT, INT), "comb": (INT, INT, INT), "factorial": (INT, INT), "floor": (FLOAT, INT), "ceil": (FLOAT, INT), "trunc": (FLOAT, INT), "fabs": (FLOAT, FLOAT), "isnan": (FLOAT, BOOL), "isinf": (FLOAT, BOOL),
         "isfinite": (FLOAT, BOOL), "log1p": (FLOAT, FLOAT), "expm1": (FLOAT, FLOAT), "degrees": (FLOAT, FLOAT), "radians": (FLOAT, FLOAT)}      # arguments, result


def always(d):
    """What the method d gives, if that is True or False whatever happens"""
    body = [s for s in d.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    a = d.args
    if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Constant) and type(body[0].value.value) is bool and isinstance(d, ast.FunctionDef) and not d.decorator_list and len(a.args) == 1 \
            and not (a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg):
        return body[0].value.value


def wide(t):
    """The type for a place that outlives the expression: a single character becomes an ordinary str."""
    return STR if t == CHAR else t if is_named(t) else ("tuple", *map(wide, t[1:])) if is_tuple(t) else t


def open_(t):
    """Is some item type in t still unknown?"""
    return t == "?" or isinstance(t, tuple) and any(map(open_, t[1:]))


def closed(t):
    """An empty list, dict or set that is used as an object holds any objects"""
    return (t[0], *[ANY] * (len(t) - 1)) if isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset") and open_(t) else t


def ends(body):
    """Can the end of these statements not be reached?"""
    for s in body:
        if isinstance(s, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return True
        if isinstance(s, ast.If) and s.orelse and ends(s.body) and ends(s.orelse):
            return True
        if isinstance(s, ast.If) and isinstance(s.test, ast.Constant) and ends(s.body if s.test.value else s.orelse):
            return True
        if isinstance(s, ast.Assert) and isinstance(s.test, ast.Constant) and not s.test.value:
            return True
        if isinstance(s, ast.Match) and (c := s.cases[-1]).guard is None and isinstance(c.pattern, ast.MatchAs) and c.pattern.pattern is None and all(ends(c.body) for c in s.cases):
            return True
        if isinstance(s, ast.Try) and (ends(s.finalbody) or (ends(s.body) or ends(s.orelse)) and all(ends(h.body) for h in s.handlers)):
            return True
        if isinstance(s, ast.While) and isinstance(s.test, ast.Constant) and s.test.value and not has_break(s.body):
            return True
    return False


def has_break(body):
    return any(isinstance(s, ast.Break) or not isinstance(s, (ast.For, ast.While)) and any(has_break(getattr(s, f, ())) for f in ("body", "orelse", "finalbody"))
               or isinstance(s, ast.Try) and any(has_break(h.body) for h in s.handlers) or isinstance(s, ast.With) and has_break(s.body)
               or isinstance(s, (ast.For, ast.While)) and has_break(s.orelse) for s in body)


def imports(n):
    """What the statement n, an import, gives a value -> [(name, alias)]"""
    return [(a.asname or a.name.split(".")[0], a) for a in n.names] if isinstance(n, (ast.Import, ast.ImportFrom)) else []


def stores(nodes):
    return {n.id for b in nodes for n in ast.walk(b) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {x for b in nodes for n in ast.walk(b) for x, _ in imports(n)}


def is_super(call, sig):
    """super() or super(C, self) in a method of C"""
    a = call.args
    return sig.cls and not call.keywords and (not a or len(a) == 2 and all(isinstance(x, ast.Name) for x in a) and a[0].id == sig.cls.name and sig.params and a[1].id == sig.params[0][0])


def list_in_all_but_name(c):
    """Is this `class X(list)` without anything of its own?"""
    return len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) and c.bases[0].id == "list" and not c.keywords and not c.decorator_list and all(
        isinstance(n, ast.Pass) or isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) for n in c.body)


def still_a_list(c):
    """The same for the class itself, to which anything may have been added"""
    return type(c) is type and c.__bases__ == (list,) and set(vars(c)) <= {"__module__", "__qualname__", "__doc__", "__dict__", "__weakref__", "__firstlineno__", "__static_attributes__", "__annotations__", "__annotate__", "__annotate_func__", "__annotations_cache__"}


def native_storage(t):
    """Is there something in a t that Python code would not see as an ordinary list or dict?"""
    from .driver import needs
    return needs(t)


UNSAFE = {"locals", "vars", "dir", "eval", "exec", "globals", "super", "__import__", "breakpoint", "help", "exit", "quit", "__build_class__"}
FRAMED = {"vars": 1, "dir": 1, "eval": 2, "exec": 2, "__import__": 1}               # with so many arguments they do not look at who calls them
CERTAIN = {"len", "ord", "hash", "id", "hasattr", "callable", "isinstance", "issubclass"}
RESULTS = {**dict.fromkeys(("hasattr", "callable", "issubclass", "isinstance", "any", "all"), BOOL), **dict.fromkeys(("len", "ord", "hash", "id"), INT), **dict.fromkeys(("str", "repr", "chr", "hex", "bin", "oct", "ascii", "format"), STR),
           "bytes": BYTES, "list": ("list", ANY), "sorted": ("list", ANY), "dict": ("dict", ANY, ANY), "setattr": NONE, "delattr": NONE}
EATS = {"list", "tuple", "set", "frozenset", "dict", "sorted", "sum", "min", "max", "bytes", "bytearray", "array"}      # they use up what they are given at once, and never show it to anybody
SHOWS = {"len", "repr", "str", "print", "isinstance", "id", "bool", "tuple", "sorted", "sum", "min", "max", "frozenset", "bytes", "bytearray", "array"}      # these take native lists for what they are
MATHOBJ = dict.fromkeys(("gcd", "lcm", "isqrt", "factorial", "comb", "perm"), INT)


def bindings(tree):
    """-> {name: how often the module gives it a value}, the names that functions change with `global`"""
    count, changed = {}, set()

    def add(xs):
        for x in xs:
            count[x] = count.get(x, 0) + 1

    def look(n, mine):
        """mine: the names that belong to the module here, None: all"""
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            if not isinstance(n, ast.Lambda):
                add([n.name] if mine is None or n.name in mine else ())
            body = n.body if isinstance(n.body, list) else [n.body]
            for x in ast.iter_child_nodes(n):
                if not any(x is y for y in body):    # (defaults, decorators, bases)
                    look(x, mine)
            own = {x for m in inside(body) if isinstance(m, ast.Global) for x in m.names}
            changed.update(own)
            for x in body:
                look(x, own)
            return
        xs = [n.id] if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) else [(a.asname or a.name).split(".")[0] for a in n.names] if isinstance(n, (ast.Import, ast.ImportFrom)) else \
            [n.name] if isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name else ()
        add(x for x in xs if mine is None or x in mine)
        for x in ast.iter_child_nodes(n):
            look(x, mine)
    look(tree, None)
    for x in changed:                                # (declared is enough to count as a second one)
        add([x])
    return count, changed


def inside(body):
    """The nodes of these statements, without those of functions and classes in them"""
    todo = list(body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            todo += ast.iter_child_nodes(n)


def top_names(tree):
    """What the statements of the module itself give a value"""
    out, todo = set(), list(tree.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif not isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                out.add(n.id)
            todo += ast.iter_child_nodes(n)
    return out


MODULE = "<module>"                                   # stands for the module where a variable of it is read or changed


def holds(v, t, g, classes, depth=0):
    """Is v an object of type t, with its lists and dicts in the storage that t stands for?"""
    from .._build import base
    from .ir import dict_kinds, kind, plain_list
    if t in (INT, FLOAT, BOOL, STR, BYTES, NONE):
        return type(v) is {INT: int, FLOAT: float, BOOL: bool, STR: str, BYTES: bytes, NONE: type(None)}[t] and (t != INT or -2**63 <= v < 2**63)
    h, go = head(t), lambda x, u: depth > 8 or holds(x, u, g, classes, depth + 1)
    if h == "opt":
        return v is None or go(v, t[1])
    if h == "tuple":
        return type(v) is (g.get(t.name) if is_named(t) else tuple) and len(v) == len(t) - 1 and all(map(go, v, t[1:]))
    if h == "obj":
        return isinstance(g.get(t[1]), type) and isinstance(v, g[t[1]])
    if h == "list":
        return type(v) is (list if plain_list(t) else base().nlist_types[kind(t[1])]) and (not plain_list(t) or all(go(x, t[1]) for x in v))
    if h == "dict":
        k = dict_kinds(t)
        return type(v) is (dict if k == "OO" else base().ndict_types[k]) and all(go(a, t[1]) and go(b, t[2]) for a, b in v.items())
    return is_set(t) and type(v) is (set if h == "set" else frozenset) and all(go(x, t[1]) for x in v)


def ours(module):
    """Is it the module of the standard library, not a file of the same name?"""
    m = sys.modules.get(module)
    return m is not None and os.path.dirname(getattr(m, "__file__", os.__file__)) == os.path.dirname(os.__file__)


# result types of functions in other modules ("item": an item of the argument); what comes back is checked
EXTERN = {"random": {**dict.fromkeys(["random", "uniform", "triangular", "gauss", "normalvariate", "expovariate", "betavariate"], FLOAT),
                     "randrange": INT, "randint": INT, "seed": NONE, "shuffle": NONE, "choice": "item"},
          "time": {**dict.fromkeys(["time", "perf_counter", "monotonic", "process_time"], FLOAT), **dict.fromkeys(["time_ns", "perf_counter_ns", "monotonic_ns"], INT), "sleep": NONE},
          "array": {"array": "array"},
          "heapq": {x + y: NONE if x in ("heappush", "heapify") else "item" for x in ("heappush", "heappop", "heappushpop", "heapify", "heapreplace") for y in ("", "_max")}}
HEAP = {"heappush": 0, "heappop": 1, "heappushpop": 2, "heapify": 3, "heapreplace": 4}            # (rt_text.c)


PEEK = {"locals", "vars", "dir", "eval", "exec"}          # these see the names of local variables


def is_range(e):
    return isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "range" and not e.keywords and 1 <= len(e.args) <= 3 and not any(isinstance(a, ast.Starred) for a in e.args) \
        and (len(e.args) < 3 or isinstance(s := e.args[2].operand if isinstance(e.args[2], ast.UnaryOp) and isinstance(e.args[2].op, ast.USub) else e.args[2], ast.Constant) and type(s.value) is int and s.value != 0)


def split_handlers(d):
    """`except A as e: ... except B as e: ...`: every handler gets a variable of its own, in place"""
    if any(isinstance(n, ast.Name) and n.id in PEEK for n in ast.walk(d)):
        return
    hs = [n for n in ast.walk(d) if isinstance(n, ast.ExceptHandler) and n.name]
    for x in {h.name for h in hs}:
        mine = [h for h in hs if h.name == x]
        inside = [[n for b in h.body for n in ast.walk(b)] for h in mine]
        ids = {id(n) for ns in inside for n in ns}
        if len(mine) < 2 or any(n is h for ns in inside for n in ns for h in mine) or any(
                isinstance(n, ast.Name) and n.id == x and (id(n) not in ids or not isinstance(n.ctx, ast.Load)) or isinstance(n, ast.arg) and n.arg == x or isinstance(n, (ast.Lambda, ast.Nonlocal, ast.Global))
                for n in ast.walk(d)):
            continue
        for k, (h, ns) in enumerate(zip(mine, inside)):
            h.name = f"{x}${k}"
            for n in ns:
                if isinstance(n, ast.Name) and n.id == x:
                    n.id = h.name


def split_ranges(d):
    """`r = range(n)` ... `for i in r` -> `r_0 = n` ... `for i in range(r_0)`, in place, when r is assigned once and only looped over.
    `r = range(n) if c else xs` keeps c, and each loop over r becomes two: one over the range, one over xs."""
    if any(isinstance(n, (ast.Global, ast.Nonlocal, ast.Lambda)) or isinstance(n, ast.FunctionDef) and n is not d for n in ast.walk(d)):
        return
    names = [n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [n.arg for n in ast.walk(d.args) if isinstance(n, ast.arg)]
    if "range" in names or any(isinstance(n, ast.Name) and n.id in PEEK for n in ast.walk(d)):
        return
    either = lambda v: isinstance(v, ast.IfExp) and (is_range(v.body) or is_range(v.orelse))
    budget = 4

    def new(like, text, **parts):
        s = ast.parse(text).body[0]
        for n in ast.walk(s):
            if hasattr(n, "lineno"):
                ast.copy_location(n, like)
        for k, v in parts.items():
            setattr(s, k, v)
        return s

    def two(s, test, a, b):
        """The loop s over a if test, over b otherwise"""
        other = copy.deepcopy(s)
        s.iter, other.iter = a, b
        return new(s, "if x: pass", test=test, body=[s], orelse=[other])

    def small(s):
        return sum(1 for _ in ast.walk(s)) < 800

    def kept(x, r, at):
        """Statements that keep the arguments of the range r, and a function that makes the range again"""
        keep, args = [], []
        for k, a in enumerate(r.args):
            if isinstance(a, ast.Constant) or k == 2:
                args.append(a)
            else:
                keep.append(new(at, f"{x}_{k} = 0", value=a))
                args.append(keep[-1].targets[0].id)
        make = lambda: ast.copy_location(ast.Call(ast.copy_location(ast.Name("range", ast.Load()), r),
                                                  [ast.copy_location(ast.Name(a, ast.Load()), r) if type(a) is str else copy.deepcopy(a) for a in args], []), r)
        return keep, make

    def block(body):
        nonlocal budget
        k = 0
        while k < len(body):
            s = body[k]
            if isinstance(s, ast.For) and either(s.iter) and budget and small(s):
                budget -= 1
                body[k] = s = two(s, s.iter.test, s.iter.body, s.iter.orelse)
            v = getattr(s, "value", None)
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and (is_range(v) or either(v)):
                x = s.targets[0].id
                rest = body[k + 1:]
                loads = {id(n) for n in ast.walk(d) if isinstance(n, ast.Name) and n.id == x and isinstance(n.ctx, ast.Load)}
                loops = [n for t in rest for n in ast.walk(t) if isinstance(n, (ast.For, ast.comprehension) if is_range(v) else ast.For) and id(n.iter) in loads]
                given = [(n, j) for t in rest for n in ast.walk(t) if isinstance(n, ast.Call) for j, a in enumerate(n.args) if id(a) in loads] if is_range(v) and loops else []
                if len(given) > 2:                   # (f(r) gets one of its own)
                    given = []
                if names.count(x) == 1 and len(loops) + len(given) == len(loads) and not any(n.startswith(x + "_") for n in names) \
                        and (is_range(v) or len(loops) <= budget and all(map(small, loops))):
                    if is_range(v):
                        keep, make = kept(x, v, s)
                        for n in loops:
                            n.iter = make()
                        for n, j in given:
                            n.args[j] = make()
                        body[k:k + 1] = keep or [ast.copy_location(ast.Pass(), s)]
                    else:
                        budget -= len(loops)
                        sides = []
                        for w in (v.body, v.orelse):
                            sides.append(kept(x, w, s) if is_range(w) else ([new(s, f"{x} = 0", value=w)], lambda: ast.copy_location(ast.Name(x, ast.Load()), s)))
                        body[k] = new(s, "if x: pass", test=v.test, body=[*sides[0][0], new(s, f"{x}_is = True")], orelse=[*sides[1][0], new(s, f"{x}_is = False")])
                        swap(d, {id(n): (lambda n: two(n, ast.copy_location(ast.Name(f"{x}_is", ast.Load()), n), sides[0][1](), sides[1][1]())) for n in loops})
                    continue
            for part in ("body", "orelse", "finalbody"):
                if isinstance(getattr(s, part, None), list):
                    block(getattr(s, part))
            k += 1
    block(d.body)


def split_conversions(d):
    """`x = int(x)`: from here on x is another variable, `x_int`, in place, when every use of x is in the same block, after its first assignment there."""
    if any(isinstance(n, (ast.Global, ast.Nonlocal, ast.Lambda)) or isinstance(n, ast.FunctionDef) and n is not d for n in ast.walk(d)):
        return
    params = {n.arg for n in ast.walk(d.args) if isinstance(n, ast.arg)}
    used = {n.id for n in ast.walk(d) if isinstance(n, ast.Name)} | params
    taken = params | {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
    if used & PEEK:
        return
    uses = lambda s, x: [n for n in ast.walk(s) if isinstance(n, ast.Name) and n.id == x]
    for b in [getattr(n, part) for n in ast.walk(d) for part in ("body", "orelse", "finalbody") if isinstance(getattr(n, part, None), list)]:
        for k, s in enumerate(b):
            v = getattr(s, "value", None)
            if not (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("int", "float", "str")
                    and v.func.id not in taken and not v.keywords and uses(v, s.targets[0].id)):
                continue
            x, y = s.targets[0].id, f"{s.targets[0].id}_{v.func.id}"
            here = [uses(t, x) for t in b]
            first = next(j for j, h in enumerate(here) if h)
            t = b[first]
            starts = x in params and b is d.body or x not in params and first < k and isinstance(t, (ast.Assign, ast.AnnAssign)) and t.value is not None and len(here[first]) == 1 \
                and here[first][0] is (t.targets[0] if isinstance(t, ast.Assign) else t.target)
            if y in used or not starts or sum(map(len, here)) != len(uses(d, x)):
                continue
            used.add(y)
            for n in [s.targets[0], *(n for h in here[k + 1:] for n in h)]:
                n.id = y


def swap(d, new):
    """Replaces statements, inside out"""
    for part in ("body", "orelse", "finalbody"):
        b = getattr(d, part, None)
        if isinstance(b, list):
            for k, s in enumerate(b):
                swap(s, new)
                if id(s) in new:
                    b[k] = new[id(s)](s)


def inline_aliases(d, modules=()):
    """`push = xs.append` ... `push(1)` -> `xs.append(1)`, in place, when both names are assigned once and push is only called: then nothing can tell the difference
    (that reading the attribute itself fails is found where it is called; an alias made in a loop or in a branch stays)."""
    params = {a.arg for a in d.args.args + d.args.kwonlyargs}
    count = dict.fromkeys(params, 1)
    for n in ast.walk(d):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            count[n.id] = count.get(n.id, 0) + 1
        if isinstance(n, (ast.Global, ast.Nonlocal, ast.Lambda)) or isinstance(n, ast.FunctionDef) and n is not d:
            return
    alias = {}
    for k, s in enumerate(d.body):
        v = getattr(s, "value", None)
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name):
            x, o = s.targets[0].id, v.value.id
            if count[x] == 1 and x not in params and (count.get(o) == 1 or o in modules and o not in count):
                alias[x] = k, v
    if not alias:
        return
    called = {id(n.func) for n in ast.walk(d) if isinstance(n, ast.Call)}
    for n in ast.walk(d):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in alias and id(n) not in called:
            alias.pop(n.id)
    last = {}                                        # the first statement that uses a name must come after the alias
    for k, s in enumerate(d.body):
        for n in ast.walk(s):
            if isinstance(n, ast.Name) and n.id in alias and isinstance(n.ctx, ast.Load):
                last.setdefault(n.id, k)
    for x, (k, v) in list(alias.items()):
        if last.get(x, k + 1) <= k:
            alias.pop(x)
    for n in ast.walk(d):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in alias:
            v = alias[n.func.id][1]
            n.func = ast.copy_location(ast.Attribute(ast.copy_location(ast.Name(v.value.id, ast.Load()), n.func), v.attr, ast.Load()), n.func)
    for k, _ in alias.values():
        d.body[k] = ast.copy_location(ast.Pass(), d.body[k])


def apart(a, b):
    """Can no value of type a be the same object as one of type b (but None)?  A number and something that is none"""
    a, b = (t[1] if is_opt(t) else t for t in (a, b))
    return any(x in (INT, FLOAT, BOOL) and (y in (STR, BYTES, CHAR) or head(y) in ("obj", "list", "dict", "set", "frozenset", "tuple", "array", "fn")) for x, y in ((a, b), (b, a)))


def numbers(e, expr):
    """The type of [0] * n or [1, 2, 3]: a list of numbers of one kind that are written there.  expr: gives the type of n"""
    if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Mult):
        e, n = (e.left, e.right) if isinstance(e.left, ast.List) else (e.right, e.left)
        if not isinstance(e, ast.List) or expr(n) not in (INT, BOOL):
            return None
    if isinstance(e, ast.List) and e.elts:
        for t, x in (int, INT), (float, FLOAT):
            if all(isinstance(a, ast.Constant) and type(a.value) is t and abs(a.value) < 2**63 for a in e.elts):
                return "list", x


@dataclass
class Diag:
    code: str
    line: int
    col: int
    message: str
    hint: str = ""
    file: str = ""
    severity: str = "error"

    def __str__(self):
        return f"{self.file}:{self.line}:{self.col + 1}: {self.severity}[{self.code}]: {self.message}" + (f"\n    hint: {self.hint}" if self.hint else "")


def to_json(diags):
    return json.dumps([asdict(d) for d in diags], ensure_ascii=False)


CANON = {"i64": INT, "f64": FLOAT}


class Made:
    """The default of a parameter that only Python knows: a call that leaves it out is Python's"""
    def __repr__(self):
        return "..."


MADE = Made()


class Given(str):
    """The same of a function (not of a method) whose parameter is an `object`: "function parameter"; compiled code has the object"""


def defaults_of(f):
    """{parameter: default} of the Python function f"""
    f = getattr(f, "__func__", f)
    f = getattr(f, "func", f)
    co = getattr(f, "__code__", None)
    ds = getattr(f, "__defaults__", None) or ()
    return dict(zip(co.co_varnames[co.co_argcount - len(ds):co.co_argcount], ds)) | (getattr(f, "__kwdefaults__", None) or {}) if co else {}


class Sig:
    view = None                                      # the name of a second version, see blind.py
    writes = frozenset()                             # parameters whose buffer the function changes, itself or in a call

    def __init__(self, node, params, ret, cls=None, static=False):
        self.node, self.params, self.ret, self.locals, self.cls, self.static = node, params, ret, {}, cls, static
        self.name = f"{cls.name}.{node.name}" if cls else node.name
        self.auto = node.returns is None             # the result type is found from the return statements
        self.default = {}                            # parameter -> constant
        self.kwonly = len(node.args.kwonlyargs)
        a = node.args
        self.rest, self.more = a.vararg and a.vararg.arg, a.kwarg and a.kwarg.arg        # *rest and **more: the last parameters
        self.gen = None                              # of a generator: the type of its items; as a function it returns nothing
        self.bound = None                            # of a class method: "cls" if it uses its class, "" if not.  It is compiled for the class that defines it, without that parameter

    @property
    def fixed(self):
        """How many parameters can be given by position"""
        return len(self.params) - self.kwonly - bool(self.rest) - bool(self.more)

    @property
    def defaults(self):
        """constants for the last positional parameters"""
        return tuple(self.default[p] for p, _ in self.params[:self.fixed] if p in self.default)


class Class:
    """A @native class: fields at fixed places and compiled methods."""

    def __init__(self, node, base):
        self.node, self.name, self.base, self.subs = node, node.name, base, []
        self.fields, self.methods, self.consts, self.auto_init = dict(base.fields) if base else {}, {}, {}, False
        self.record = getattr(node, "fp_record", None)            # of a dataclass (records.py)
        if base:
            base.subs.append(self)

    def mro(self):
        c = self
        while c:
            yield c
            c = c.base

    def find(self, name):
        return next((c.methods[name] for c in self.mro() if name in c.methods), None)

    def const(self, name):
        return next((c.consts[name] for c in self.mro() if name in c.consts), None)

    def below(self):
        """This class and all that inherit from it."""
        return [self] + [x for s in self.subs for x in s.below()]

    def depth(self):
        return sum(1 for _ in self.mro()) - 1


def least(e):
    """-9223372036854775808, which fits, though it is written as minus a number that does not"""
    return isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and isinstance(e.operand, ast.Constant) and type(e.operand.value) is int and e.operand.value == 2**63


class Maps(ast.NodeTransformer):
    """list(map(f, xs)) -> list(f(x) for x in xs), and the same for what else uses it up at once.  taken: names that do not mean the builtin function"""
    PLAIN = {"str", "int", "float", "abs", "len", "ord", "chr", "repr", "bool"}

    def __init__(self, taken, funcs=()):
        self.taken, self.funcs, self.found = taken, funcs, False

    def visit_Call(self, e):
        self.generic_visit(e)
        f = e.func
        if e.args and (isinstance(f, ast.Name) and f.id in ("list", "set", "frozenset", "sorted", "sum", "min", "max", "any", "all") and f.id not in self.taken or isinstance(f, ast.Attribute) and f.attr == "join" and len(e.args) == 1):
            m = e.args[0]
            if isinstance(m, ast.Call) and isinstance(m.func, ast.Name) and m.func.id == "map" and "map" not in self.taken and len(m.args) == 2 and not m.keywords and not isinstance(m.args[1], ast.Starred):
                g = m.args[0]
                if isinstance(g, ast.Name) and (g.id in self.PLAIN and g.id not in self.taken or g.id in self.funcs):
                    self.found = True
                    x = "_item"
                    gen = ast.GeneratorExp(ast.Call(g, [ast.Name(x, ast.Load())], []), [ast.comprehension(ast.Name(x, ast.Store()), m.args[1], [], 0)])
                    for n in ast.walk(gen):
                        if "lineno" in n._attributes and not hasattr(n, "lineno"):
                            ast.copy_location(n, m)
                    e.args[0] = gen
        return e


def named(tree):
    """All names that are given a value somewhere"""
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} | {
        n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {(a.asname or a.name).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def relaxed(tree):
    """What the program allows: __fastpy_relax__ = ("int_as_float",)"""
    for s in tree.body:
        if isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__fastpy_relax__":
            names = ast.literal_eval(s.value)
            return {names} if isinstance(names, str) else set(names)          # (the engine looks whether they exist)
    return set()


class Module:
    """Functions to compile, module constants and what the names `math...` mean."""

    def __init__(self, tree, file="<source>", names=None, chosen=None, strided=False, soft=False, loose=(), classes=None, values=None, exact=False, seen=None, guess=True, boxed=(), varied=()):
        """names: what names in annotations mean, besides what the imports tell; chosen: functions to compile, by name ("Class.method" for methods);
        varied: variables of the module that have had several values: looked up at each use; strided: buffers may have gaps between their items; soft: an entry answers wrong types with a mark instead of an error; loose: fields whose types Python code may violate;
        classes: names of the native classes; values: the variables of the running module, which must agree with the constants in the source."""
        match.simplify(tree)
        self.named, self.boxed = None, boxed or {}   # boxed: {function: 1 or 2}, see Checker.big and Checker.all
        self.exact, self.seen, self.several = exact, seen, varied          # see exact.py
        self.strict_float = exact and "int_as_float" not in relaxed(tree)  # an int where a float is annotated stays one: Python goes on there
        self.sure = exact and guess                  # x.name(...) with an unknown x is taken to be one of the methods known here, and else Python goes on (and then this gets False, see driver.objects)
        self.uses, self.known_uses, self.made_generators = {}, {}, {}                # id of an expression -> the theorem that is used there (theorems.Use); all that were tried; comprehensions as generators
        self.strided, self.fp, self.aliases, self.soft, self.loose = strided, dict(names or {}), {}, soft, loose
        self.loose_joins = set()                     # ids of the arguments of str.join that hold objects
        self.leaves = {}                             # function -> does it change nothing and call nobody?  See lower.py
        self.settled = {}                            # id of an `if` -> is its test always true, or never?
        self.sets = None
        self.tree, self.file, self.diags, self.types, self.funcs, self.classes, self.calls = tree, file, [], {}, {}, {}, {}
        self.ext, self.extfn = {}, {}                # names of other modules, and of functions in them, whose results we know the type of
        self.consts, self.math, self.mathfn = {}, set(), {}
        defs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        clss = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        native = lambda d: any(isinstance(x, ast.Name) and x.id == "native" for x in d.decorator_list)
        every = chosen is None and not any(map(native, defs + clss))
        clss = [c for c in clss if (c.name in classes if classes is not None else every or native(c))]
        fns = [d for d in defs if (d.name in chosen if chosen is not None else every or native(d))]
        self.leave = {d.name for d in defs if d not in fns} if chosen is not None else set()
        count, self.rebound = bindings(tree)
        for x in {x for d in tree.body for x in getattr(d, "fp_far", ())} - self.rebound:                # (see inner.py)
            self.rebound.add(x)
            count[x] = count.get(x, 0) + 1
        self.bound = count                           # names that the module binds anywhere
        for n in tree.body:
            if isinstance(n, ast.Import):
                self.math |= {a.asname or a.name for a in n.names if a.name == "math"}
                self.fp.update({a.asname or a.name: "fastpy" for a in n.names if a.name == "fastpy"})
                self.ext.update({a.asname or a.name: a.name for a in n.names if a.name in EXTERN and count.get(a.asname or a.name) == 1})
            elif isinstance(n, ast.ImportFrom) and n.module == "fastpy":
                self.fp.update({a.asname or a.name: a.name for a in n.names})
            elif isinstance(n, ast.ImportFrom) and n.module == "math":
                self.mathfn.update({a.asname or a.name: a.name for a in n.names})
            elif isinstance(n, ast.ImportFrom) and n.module in EXTERN and not n.level:
                self.extfn.update({a.asname or a.name: (n.module, a.name) for a in n.names if a.name in EXTERN[n.module] and count.get(a.asname or a.name) == 1})
            elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                t = n.targets[0] if isinstance(n, ast.Assign) else n.target
                if isinstance(t, ast.Name) and count.get(t.id) == 1:
                    if isinstance(n.value, ast.Subscript) and self.canon(n.value.value) == "buffer":
                        self.aliases[t.id] = n.value
                        continue
                    v = self.literal(n.value)
                    if v is not None and t.id not in self.mathfn:
                        self.consts[t.id] = v
                elif isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):       # A, B = 1, 2
                    for x, y in zip(t.elts, n.value.elts):
                        if isinstance(x, ast.Name) and count.get(x.id) == 1 and self.literal(y) is not None:
                            self.consts[x.id] = self.literal(y)
        if values is not None:
            same = lambda x, v: type(x) is type(v) and x == v
            self.stale = {k for k, v in self.consts.items() if not same(values.get(k), v)}         # changed from outside: may change again
            self.consts = {k: v for k, v in self.consts.items() if same(values.get(k), v)}
            self.math = {k for k in self.math if values.get(k) is math}
            self.ext = {k: m for k, m in self.ext.items() if ours(m) and values.get(k) is sys.modules[m]}
            self.extfn = {k: (m, f) for k, (m, f) in self.extfn.items() if ours(m) and values.get(k) is getattr(sys.modules[m], f, self)}
            self.mathfn = {k: v for k, v in self.mathfn.items() if values.get(k) is getattr(math, v, self)}
        self.subs = {n.name for n in tree.body if isinstance(n, ast.ClassDef) and count.get(n.name) == 1 and list_in_all_but_name(n) and (values is None or still_a_list(values.get(n.name)))}
        self.tupled = tuples.find(tree, count, values)
        clss = [c for c in clss if c.name not in self.subs and c.name not in self.tupled]
        for c in clss:
            if count.get(c.name) != 1:
                self.error("redefined", c, f"class '{c.name}' is defined twice")
                continue
            base = c.bases[0].id if len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) else "object" if not c.bases else None
            if base != "object" and base not in self.classes or c.keywords or len(c.decorator_list) > 1 + hasattr(c, "fp_record"):
                self.error("unsupported", c, f"class '{c.name}' can only inherit from one other native class")
                continue
            self.classes[c.name] = Class(c, self.classes.get(base))
        for d in [n for c in clss for n in c.body if isinstance(n, ast.FunctionDef)] + fns:
            inline_aliases(d, self.math)
            split_conversions(d)
            if "range" not in count:
                split_ranges(d)
                split_handlers(d)
        self.leave = {x for x in self.leave if count[x] == 1 and (values is None or callable(values.get(x)))}        # functions of the module that Python runs
        self.outside = set()                         # functions of other modules that are compiled here: (module, name)
        self.values, self.names, self.watched, self.spread, self.items = values, count, set(), {}, {}        # (items: what a generator says about its items, for the loop over it)
        self.top = top_names(tree) if values is None else values
        self.tree, self.later = tree, None
        self.set_later = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load) and not (isinstance(n.value, ast.Name) and n.value.id == "self")}
        self.hold(tree, count, values)
        self.unfixed -= {d.name for d in fns}        # what is a function here is one now, and compiled code calls it directly
        self.rebound |= self.unfixed
        for x in self.unfixed:
            self.consts.pop(x, None)
            self.held.pop(x, None)
        for c in list(self.classes.values()):
            self.members(c, chosen)
        for d in fns:
            if d.name in self.funcs:
                self.error("redefined", d, f"function '{d.name}' is defined twice")
            self.funcs[d.name] = self.signature(d)
        if self.varying:                             # the module, seen as an object with these fields
            c = self.classes[MODULE] = Class(ast.ClassDef(MODULE, [], [], [], []), None)
            c.fields = {x: (k, t) for k, (x, t) in enumerate(self.varying.items())}
        self.fixed = list(self.diags)
        self.rounds()
        self.find_writes()
        self.diags.sort(key=lambda d: (d.line, d.col))

    def quiet(self, t, seen=()):
        """What is read when a value of this type is hashed, or compared with one that it may be equal to: {(class, field)}.
        None if that may do anything else: then it matters how often it happens, and nobody knows what has changed after it;
        or if the fields change after __init__: where Python finds an object whose hash is another one now depends on its table."""
        if t in (INT, FLOAT, BOOL, CHAR, STR, BYTES, NONE, "?"):
            return set()
        if isinstance(t, tuple) and head(t) in ("list", "dict", "set", "frozenset", "opt", "tuple"):
            parts = [self.quiet(x, seen) for x in t[1:]]
            return None if None in parts else set().union(*parts)
        if head(t) != "obj" or t[1] not in self.classes:
            return None
        if t[1] in seen:
            return set()
        names, out = ("__eq__", "__hash__"), set()
        if self.values is not None:
            from ..engine import overriders
            if any(issubclass(x, self.values.get(t[1], object)) for n in names for x in overriders(n)):
                return None
        for c in {id(c): c for x in self.classes[t[1]].below() for c in x.mro()}.values():
            own = [c.methods.get(n) for n in names if n in c.methods]
            if any(s is None or not (getattr(s.node, "fp_made", False) or self.only_looks(s.node, c)) for s in own):
                return None
            if own and not (c.record is not None and c.record.flags["frozen"]) and self.assigned_fields(c):
                return None
            if own:
                for k, u in c.fields.values():
                    below = self.quiet(u, (*seen, t[1]))
                    if below is None:
                        return None
                    out |= below | {k}
        return out

    def assigned_fields(self, c):
        """Does the module give a field of c, or one with the same name, another value, other than in __init__?"""
        if self.sets is None:
            self.sets = set()                        # (class whose method says self.x = ..., or None, and x)

            def visit(n, cls, me):
                if isinstance(n, ast.ClassDef):
                    cls, me = n.name, None
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and cls is not None and me is None:
                    me = n.args.args[0].arg if n.args.args else ""
                    if n.name == "__init__":
                        me = me, "init"
                elif isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load):
                    mine = isinstance(n.value, ast.Name) and n.value.id == (me[0] if isinstance(me, tuple) else me)
                    if not (mine and isinstance(me, tuple)):
                        self.sets.add((cls if mine else None, n.attr))
                elif isinstance(n, ast.Name) and n.id in ("setattr", "delattr"):
                    self.sets.add((None, None))
                for x in ast.iter_child_nodes(n):
                    visit(x, cls, me)
            visit(self.tree, None, None)
        kin = {None, *(x.name for x in (*c.mro(), *c.below()))}
        return (None, None) in self.sets or any(x in c.fields and k in kin for k, x in self.sets)

    def only_looks(self, f, c):
        """Does the method f only compare and hash fields?"""
        params = {a.arg for a in f.args.args}

        def good(n):
            if isinstance(n, ast.Attribute):
                return isinstance(n.value, ast.Name) and n.value.id in params and (n.attr in c.fields or n.attr == "__class__")
            if isinstance(n, ast.Call):
                return isinstance(n.func, ast.Name) and n.func.id in ("hash", "isinstance", "type", "int", "bool") and n.func.id not in self.top and not n.keywords and all(map(good, n.args))
            if isinstance(n, ast.Name):
                return n.id in params or n.id in self.classes or n.id == "NotImplemented" and n.id not in self.top
            return isinstance(n, (ast.Return, ast.If, ast.Pass, ast.Expr, ast.Compare, ast.BoolOp, ast.UnaryOp, ast.BinOp, ast.IfExp, ast.Tuple, ast.Constant)) \
                and all(good(x) for x in ast.iter_child_nodes(n) if isinstance(x, (ast.expr, ast.stmt)))
        return not f.decorator_list and not f.args.vararg and not f.args.kwarg and not f.args.kwonlyargs and not f.args.defaults and all(map(good, f.body))

    def hold(self, tree, count, values):
        """Module variables that are assigned once: compiled code refers to the object itself.  Whoever loads the code watches for a new value.
        A number or string is a constant; for other objects the annotation tells the type, and the present value must agree with it."""
        self.held, self.varying, stale = {}, {}, getattr(self, "stale", ())
        taken = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for n in tree.body:
            if not isinstance(n, (ast.Assign, ast.AnnAssign)) or n.value is None:
                continue
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id not in taken and n.target.id not in self.consts and (count[n.target.id] > 1 or n.target.id in stale):
                saved = list(self.diags)             # assigned more than once: looked up each time
                ty = self.ann(n.annotation)
                self.diags[:] = saved
                if ty and ty != NONE and not is_buf(ty) and head(ty) != "fn":
                    self.varying[n.target.id] = ty
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if not isinstance(t, ast.Name) or count.get(t.id) != 1 or t.id in stale or t.id in self.consts or t.id in self.aliases or t.id in self.mathfn:
                    continue
                if values is not None and type(values.get(t.id)) in (int, float, bool, str):
                    if type(values[t.id]) is not int or -2**63 <= values[t.id] < 2**63:
                        self.consts[t.id] = values[t.id]
                elif isinstance(n, ast.AnnAssign):
                    saved = list(self.diags)
                    ty = self.ann(n.annotation)
                    self.diags[:] = saved                # (an annotation that means nothing here is not an error)
                    if ty and ty != NONE and not is_buf(ty) and (values is None or t.id in values and holds(values[t.id], ty, values, self.classes)):
                        self.held[t.id] = ty
        for x in [x for x, v in self.consts.items() if type(v) is str] if self.exact and values is not None else ():
            if sys.intern(values[x]) is not values[x]:           # code has the interned one, and `y is x` tells which one it is
                self.held[x] = STR
                del self.consts[x]
        self.unfixed = {x for x in self.several if x in self.top and x not in self.funcs and x not in self.classes and x not in self.aliases} if self.exact else set()

    def literal(self, e, cls=None):
        """The value of a constant, or of arithmetic with constants, also those that the class cls or the module has above.  None: not known"""
        try:
            v = self.computed(e, cls) if isinstance(e, (ast.BinOp, ast.UnaryOp, ast.Call)) else ast.literal_eval(e)
        except (ValueError, TypeError, SyntaxError, ArithmeticError):
            return None
        return v if type(v) in (int, float, bool, str) and (type(v) is not int or -2**63 <= v < 2**63) else None

    def computed(self, e, cls):
        if isinstance(e, ast.Constant):
            v = e.value
        elif isinstance(e, ast.Name) and isinstance(e.ctx, ast.Load):
            v = cls.consts.get(e.id) if cls and e.id in cls.stored else self.consts.get(e.id)
        elif isinstance(e, ast.UnaryOp) and isinstance(e.op, (ast.USub, ast.UAdd, ast.Invert)):
            v = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}[type(e.op)](self.computed(e.operand, cls))
        elif isinstance(e, ast.BinOp) and type(e.op) in COMPUTE:
            a, b = self.computed(e.left, cls), self.computed(e.right, cls)
            if isinstance(e.op, (ast.Pow, ast.LShift)) and not (type(a) is type(b) is int and 0 <= b < 1000):
                raise ValueError
            v = COMPUTE[type(e.op)](a, b)
        elif isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id in ("float", "int") and e.func.id not in self.bound and len(e.args) == 1 and not e.keywords:
            v = {"float": float, "int": int}[e.func.id](self.computed(e.args[0], cls))
        else:
            raise ValueError
        if type(v) not in (int, float) or type(v) is int and v.bit_length() > 2000:
            raise ValueError
        return v

    def members(self, c, chosen):
        c.stored = {x for n in c.node.body for x in ([n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [y.id for y in ast.walk(n) if isinstance(y, ast.Name) and not isinstance(y.ctx, ast.Load)])}
        for n in c.node.body:
            if getattr(n, "fp_shared", False):       # ClassVar
                continue
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and (n.value is None or c.record):
                t = self.ann(n.annotation)
                if t and t != NONE:
                    old = c.fields.get(n.target.id)
                    if old and old[1] != t and any(x in (INT, FLOAT, BOOL) for x in (old[1], t)):
                        self.error("type", n, f"field '{n.target.id}' is {show(old[1])} in the class above, and can only get another type if both are objects")
                        continue
                    c.fields[n.target.id] = old[0] if old else len(c.fields), t
                    for s in c.below()[1:]:
                        s.fields = dict(c.fields)
            elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                v = self.literal(n.value, c)
                if v is None:                        # compiled code does not know it; Python code can use it
                    if any(n.targets[0].id in x.fields for x in (*c.mro(), *c.below())) or n.targets[0].id in ("__getattr__", "__getattribute__", "__setattr__", "__new__", "__init__", "__class__"):
                        self.error("unsupported", n, "a class attribute must be a constant")
                elif self.lasting(c, n.targets[0].id, v):
                    c.consts[n.targets[0].id] = v
            elif isinstance(n, ast.FunctionDef):
                deco = [x.id if isinstance(x, ast.Name) else "?" for x in n.decorator_list]
                if chosen is not None and f"{c.name}.{n.name}" not in chosen:
                    c.methods[n.name] = None
                    continue
                if deco not in ([], ["staticmethod"], ["classmethod"]) or deco == ["classmethod"] and not self.soft:
                    self.error("unsupported", n, f"methods with @{deco[0]} are not supported yet")
                    c.methods[n.name] = None
                    continue
                s = c.methods[n.name] = self.signature(n, c, bool(deco)) if deco != ["classmethod"] else self.of_the_class(n, c)
                self.funcs[s.name] = s
            elif not (isinstance(n, ast.Pass) or isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
                self.error("unsupported", n, "a native class holds annotated fields, constants and methods")
        own = any(isinstance(n, ast.AnnAssign) for n in c.node.body)
        c.auto_init = "__init__" not in c.methods and (c.base is None or own or c.record is not None)
        if c.record and c.auto_init and (c.record.odd or len(c.fields) != len(c.record.fields)):
            c.methods["__init__"], c.auto_init = None, False
        if c.auto_init and chosen is not None and f"{c.name}.__init__" in chosen:         # for calls from Python; compiled code fills the fields in directly
            d = ast.parse(f"def __init__({', '.join(['self', *c.fields])}):\n" + ("".join(f"    self.{n} = {n}\n" for n in c.fields) or "    pass\n")).body[0]
            for n in ast.walk(d):
                if hasattr(n, "lineno"):
                    n.lineno, n.col_offset = c.node.lineno, c.node.col_offset
            d.fp_made = True
            s = Sig(d, [("self", ("obj", c.name)), *((n, t) for n, (_, t) in c.fields.items())], NONE, c)
            self.funcs[s.name] = s

    def of_the_class(self, n, c):
        """The signature of a class method: as a static method in which `cls` is the class c itself"""
        d = copy.deepcopy(n)
        ps = d.args.posonlyargs or d.args.args
        if not ps:
            self.error("unsupported", n, "a class method needs a parameter for its class")
            return None
        cls = ps.pop(0).arg
        names = [x for x in ast.walk(d) if isinstance(x, ast.Name) and x.id == cls]
        if any(not isinstance(x.ctx, ast.Load) for x in names) or any(isinstance(x, ast.arg) and x.arg in (cls, c.name) or isinstance(x, ast.Name) and (
                x.id == c.name and not isinstance(x.ctx, ast.Load) or x.id in ("super", "__class__") or x.id in PEEK) for x in ast.walk(d)):
            self.error("unsupported", n, "this use of the class in a class method is not supported yet")
        for x in names:
            x.id = c.name
        s = self.signature(d, c, True)
        s.bound = cls if names else ""
        return s

    def varied(self, c, name):
        """The classes below c in which the field has another type"""
        return [b for b in c.below()[1:] if b.fields[name][1] != c.fields[name][1]]

    def odd(self, c, s):
        """Classes at and below c whose method of this name cannot be called like s"""
        out = []
        for b in c.below():
            o = b.find(s.node.name) if s.node.name in {n for x in b.mro() for n in x.methods} else s
            if o is None or o is not s and ((o.kwonly, o.rest, o.more, o.bound is None, o.gen) != (s.kwonly, s.rest, s.more, s.bound is None, s.gen) or [t for _, t in o.params[1 - o.static:]] != [t for _, t in s.params[1 - s.static:]] or o.default != s.default or o.static != s.static or
                                            "?" not in (o.ret, s.ret) and None not in (o.ret, s.ret) and self.join(s.ret, o.ret) is None):
                out.append(b)
        return out

    def guess(self, e):
        """x.name(...), where nothing is known about x, or only a class above: [(class, method)] that compiled code can call if x is an object of that class, or () if there are too many"""
        name, out = e.func.attr, []
        if e.keywords or any(isinstance(a, (ast.Starred, ast.GeneratorExp)) for a in e.args) or name[:2] == "__":
            return ()
        if self.values is not None:
            from ..engine import overridden
            if overridden(name):
                return ()
        ts = [self.types.get(id(a)) for a in e.args]
        x = self.types.get(id(e.func.value))
        x = x[1] if x is not None and is_opt(x) else x
        above = self.classes.get(x[1]) if x is not None and head(x) == "obj" else None
        for c in above.below() if above else self.classes.values():
            s = c.find(name) if name in {n for x in c.mro() for n in x.methods} else None
            if s is None or s.gen or s.static or s.bound is not None or s.kwonly or s.rest or s.more or s.cls is None or s.name not in self.funcs or s.ret in ("?", None) or is_buf(s.ret) or native_storage(s.ret):
                continue
            if len(s.params) != len(ts) + 1 or not all(t == p or is_opt(p) and p[1] == t or t is not None and p == ANY and self.ok(t, ANY) and not native_storage(t) for t, (_, p) in zip(ts, s.params[1:])):
                continue
            out.append((c, s))
        return out if len(out) <= 8 else ()

    def usual(self, c, s):
        """May an operation on a c use s, and leave objects of the classes in odd() to Python?  (Unless the module is exact, their result must be of the same type.)"""
        body = [x for x in s.node.body if not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant))]
        return self.soft and s.name.endswith("__") and s.ret not in ("?", None) and not isinstance(body[0] if body else None, (ast.Raise, ast.Pass, type(None)))

    def made_later(self, c, name):
        """`C.name = D(...)` after the class C, and nowhere another value for an attribute of this name: the type D"""
        if self.later is None:
            self.later, seen = {}, {}
            for n in ast.walk(self.tree):
                if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load):
                    k = n.value.id if isinstance(n.value, ast.Name) and n.value.id in self.classes else None
                    seen[k, n.attr] = seen.get((k, n.attr), 0) + 1
            for s in self.tree.body:
                if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(t := s.targets[0], ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id in self.classes and seen[t.value.id, t.attr] == 1 and (None, t.attr) not in seen \
                        and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name) and s.value.func.id in self.classes:
                    self.later[t.value.id, t.attr] = s.value.func.id
        d = self.later.get((c, name))
        if d and self.values is not None:            # (when it changes, this is compiled again)
            k, x = self.values.get(d), getattr(self.values.get(c), "__dict__", {}).get(name)
            if type(x) is not k:
                return None
        return d and ("obj", d)

    def lasting(self, c, name, v):
        """Does the class attribute keep the value the class body gives it?"""
        if name in self.set_later:
            return False
        if self.values is None:
            return True
        from ..engine import outside
        k = self.values.get(c.name)
        x = k.__dict__.get(name) if isinstance(k, type) else v
        return type(x) is type(v) and x == v and not (isinstance(k, type) and any(name in s.__dict__ for s in outside(k)))

    def through_module(self, d):
        """Uses of module variables that change become fields of MODULE, in a copy of the function."""
        mine = {x for n in ast.walk(d) if isinstance(n, ast.Global) for x in n.names}
        local = (stores([d]) | {a.arg for a in ast.walk(d.args) if isinstance(a, ast.arg)}) - mine
        used = {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and n.id in self.varying} - local
        if not used and not mine:
            return d
        if mine - set(self.varying):
            self.error("unsupported", d, f"the module variable '{min(mine - set(self.varying))}' has no type", "annotate it where the module assigns it")
        if mine & {x for n in ast.walk(d) for x, _ in imports(n)}:
            self.error("unsupported", d, "`global` for an imported name is not supported yet")

        class Change(ast.NodeTransformer):
            def visit_Name(self, n):
                return ast.copy_location(ast.Attribute(ast.copy_location(ast.Name(MODULE, ast.Load()), n), n.id, n.ctx), n) if n.id in used else n

            def visit_Global(self, n):
                return ast.copy_location(ast.Pass(), n)

            def visit_arguments(self, n):
                return n
        return Change().visit(copy.deepcopy(d))

    def signature(self, d, cls=None, static=False):
        if any(isinstance(n, ast.Name) and n.id == "map" for n in ast.walk(d)):
            if self.named is None:
                self.named = named(self.tree)
            maps = Maps(self.named, {n.name for n in self.tree.body if isinstance(n, ast.FunctionDef)} - {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} - {n.arg for n in ast.walk(d) if isinstance(n, ast.arg)})
            new = maps.visit(copy.deepcopy(d))
            if maps.found:
                d = new
                self.watched.add("map")
        d = self.through_module(d)
        a = d.args
        value = lambda x: x.value if isinstance(x, ast.Constant) else self.consts[x.id] if isinstance(x, ast.Name) and x.id in self.consts else x if isinstance(x, ast.Name) and x.id in self.held else self.literal(x)
        if cls:                                      # a name of the class body: its value, if nothing gives it another one
            for ds in (a.defaults, a.kw_defaults):
                for k, x in enumerate(ds):
                    if isinstance(x, ast.Name) and type(cls.consts.get(x.id)) in (int, float, bool, str):
                        ds[k] = ast.copy_location(ast.Constant(cls.consts[x.id]), x)
        given = list(zip(a.args[len(a.args) - len(a.defaults):], a.defaults)) + [(p, x) for p, x in zip(a.kwonlyargs, a.kw_defaults) if x is not None]
        plain = lambda x: isinstance(x, ast.Constant) and (x.value is None or type(x.value) in (int, float, bool, str)) or type(value(x)) in (int, float, ast.Name) or isinstance(x, ast.Name) and value(x) is not None
        if (a.vararg or a.kwarg) and not self.soft or a.posonlyargs or not self.soft and not all(plain(x) for _, x in given) or getattr(d, "type_params", None):
            self.error("unsupported", d, "only plain parameters are supported, with constants as defaults")
        if d.decorator_list and cls is None and [x.id if isinstance(x, ast.Name) else "?" for x in d.decorator_list] != ["native"] and any(isinstance(x, ast.Name) and x.id == "native" for x in d.decorator_list):
            self.error("unsupported", d, "other decorators are not supported yet")
        ps = []
        for k, p in enumerate(a.args + a.kwonlyargs):
            if cls and not static and k == 0:
                ps.append((p.arg, ("obj", cls.name)))
                continue
            if p.annotation is None:
                self.error("missing-annotation", p, f"parameter '{p.arg}' has no type", f"write {p.arg}: int")
            ps.append((p.arg, self.ann(p.annotation) if p.annotation else None))
        if a.vararg:
            ps.append((a.vararg.arg, ANY))
        if a.kwarg:
            ps.append((a.kwarg.arg, ("dict", STR, ANY)))
        gen = [n for n in own_nodes(d) if isinstance(n, (ast.Yield, ast.YieldFrom))]
        if gen:
            if not self.soft:
                self.error("unsupported", d, "generators are not supported here")
            for n in own_nodes(d):                   # a `yield` is all that a statement does
                for f in ("value",) if isinstance(n, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)) else ():
                    gen = [x for x in gen if x is not getattr(n, f)]
            if gen:
                self.error("unsupported", gen[0], "a `yield` inside of an expression is not supported yet", "give its value to a variable")
            s = Sig(d, ps, NONE, cls, static)
            r = d.returns
            many = isinstance(r, ast.Subscript) and ast.unparse(r.value).rpartition(".")[2] in ("Iterator", "Iterable", "Generator")
            s.gen, s.auto = many and self.ann(r.slice.elts[0] if isinstance(r.slice, ast.Tuple) and ast.unparse(r.value).endswith("Generator") else r.slice) or ANY, False
            for p, t in ps:                          # (an ordinary list would be copied, but the caller goes on with it)
                if native_storage(t):
                    self.error("unsupported", d, f"a generator cannot have a parameter of type {show(t)}")
            if self.exact and any(isinstance(n, ast.Return) and n.value is not None and not isinstance(n.value, ast.Constant) for t in ast.walk(d) if isinstance(t, (ast.Try, ast.With)) for n in ast.walk(t)):
                self.error("unsupported", d, "a generator that returns a value inside of `try` or `with` is not supported yet")
        else:
            s = Sig(d, ps, self.ann(d.returns) if d.returns else "?", cls, static)
            if self.exact and s.ret not in ("?", None, NONE) and self.boxed.get(s.name) == 2:
                s.ret = ANY                          # `def tell(self) -> int: pass`
        if is_buf(s.ret):
            self.error("unsupported", d.returns, "a buffer cannot be returned; let the caller pass the one to fill")
        types = dict(ps)
        if self.values is not None and any(isinstance(x, ast.Name) for _, x in given):         # the default is what the variable was when the function was made
            f = getattr(self.values.get(cls.name), "__dict__", {}).get(d.name) if cls else self.values.get(d.name)
            f = getattr(f, "__func__", f)
            f = getattr(f, "func", f)
            old = dict(zip([p.arg for p in a.args[len(a.args) - len(a.defaults):]], getattr(f, "__defaults__", None) or ())) | (getattr(f, "__kwdefaults__", None) or {})
            for p, x in given:
                if isinstance(x, ast.Name) and plain(x) and (p.arg not in old or old[p.arg] is not self.values.get(x.id)):
                    self.error("unsupported", x, f"the variable '{x.id}' has changed since it became the default of '{p.arg}'")
        for p, x in given:
            if not plain(x):
                s.default[p.arg] = Given(f"{d.name} {p.arg}") if cls is None and types[p.arg] == ANY and (isinstance(x, ast.Name) and self.soft if self.values is None else p.arg in defaults_of(self.values.get(d.name))) else MADE      # (no values: infer.py wants to know what will be possible)
            else:
                v = s.default[p.arg] = value(x)
                t = types[p.arg]
                if t is not None and not self.ok(self.held[v.id] if isinstance(v, ast.Name) else {int: INT, float: FLOAT, bool: BOOL, str: STR, type(None): NONE}[type(v)], t):
                    self.error("type", x, f"parameter '{p.arg}' is {show(t)}, not {type(v).__name__}")
        return s

    def rounds(self):
        """Checks every function; again when a result type that was already used turns out to be different."""
        for n in range(12):
            self.diags[:] = self.fixed
            self.used_ret, again = {}, False
            for s in self.funcs.values():
                Checker(self, s).run()
            again = any(self.funcs[k].ret != t for k, t in self.used_ret.items())
            if not again:
                break
        for s in self.funcs.values():
            if s.ret == "?":
                if not any(d.severity == "error" for d in self.diags):
                    self.error("unknown-type", s.node, f"the result type of '{s.name}' is not known", "write it after ->")
                s.ret = None

    def error(self, code, node, msg, hint="", severity="error"):
        d = Diag(code, node.lineno, node.col_offset, msg, hint, self.file, severity)
        if d not in self.diags:
            self.diags.append(d)

    def canon(self, a):
        """The fastpy name that a name in an annotation stands for."""
        if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name) and self.fp.get(a.value.id) == "fastpy":
            return a.attr
        return self.fp.get(a.id) if isinstance(a, ast.Name) else None

    def find_writes(self):
        """Which buffers a function changes, following other names for them and calls."""
        def roots(e):
            if isinstance(e, ast.Name):
                return {e.id}
            return roots(e.value) if isinstance(e, ast.Subscript) else roots(e.body) | roots(e.orelse) if isinstance(e, ast.IfExp) else set()
        todo = {}
        for s in self.funcs.values():
            if any(is_buf(t) for t in s.locals.values()):
                nodes = list(ast.walk(s.node))
                same = [(set().union(*map(roots, n.targets if isinstance(n, ast.Assign) else [n.target])), roots(n.value)) for n in nodes
                        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and is_buf(self.types.get(id(n.value)))]
                same += [(roots(t), roots(v)) for n in nodes if isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) and isinstance(n.targets[0], ast.Tuple)
                         for t, v in zip(n.targets[0].elts, n.value.elts) if is_buf(self.types.get(id(v)))]
                direct = {x for n in nodes if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) for x in roots(n)}
                calls = [(c[1], c[2]) for n in nodes if isinstance(n, ast.Call) for c in [self.calls.get(id(n))] if c and c[0] == "func"]
                todo[s.name] = s, same, direct, calls
        changed = True
        while changed:
            changed = False
            for s, same, w, calls in todo.values():
                n = len(w)
                for g, args in calls:
                    for a, (p, _) in zip(args[-len(g.params):], g.params):
                        if p in g.writes and isinstance(a, ast.AST):
                            w |= roots(a)
                for to, frm in same:
                    if to & w:
                        w |= frm
                changed |= len(w) != n
                s.writes = frozenset(p for p, t in s.params if p in w and is_buf(t))
                changed |= any(p in w for p, _ in s.params) and len(w) != n

    def ann(self, a):
        if isinstance(a, ast.Constant) and isinstance(a.value, str):
            try:
                a = ast.copy_location(ast.parse(a.value, mode="eval").body, a)
            except SyntaxError:
                pass
        if isinstance(a, ast.Constant) and a.value is None:
            return NONE
        if isinstance(a, ast.Name) and a.id in ("int", "float", "bool", "str", "bytes"):
            return a.id
        if isinstance(a, ast.Name) and a.id in self.aliases:
            return self.ann(self.aliases[a.id])
        if isinstance(a, ast.Name) and a.id in self.classes:
            return "obj", a.id
        if isinstance(a, ast.Name) and a.id in self.tupled:
            self.watched.add(a.id)
            return tuples.type_of(self, a.id)
        if isinstance(a, ast.Name) and a.id == "object":
            return ANY
        if isinstance(a, ast.Subscript) and ast.unparse(a.value) in ("Callable", "typing.Callable") and isinstance(a.slice, ast.Tuple) and len(a.slice.elts) == 2 and isinstance(a.slice.elts[0], ast.List):
            ps, r = [self.ann(x) for x in a.slice.elts[0].elts], self.ann(a.slice.elts[1])
            if r is not None and None not in ps and not any(map(is_buf, [*ps, r])):
                return "fn", tuple(ps), r
        if self.canon(a) in CANON:
            return CANON[self.canon(a)]
        if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id in self.subs:
            t = self.ann(a.slice)
            if t is None or t in (INT, FLOAT, BOOL, CHAR, NONE) or is_buf(t) or native_storage(("list", t)):
                self.error("unsupported", a, f"the items of a {a.value.id} have to be objects")
                return None
            self.watched.add(a.value.id)
            return "sub", a.value.id, t
        either = [a.left, a.right] if isinstance(a, ast.BinOp) and isinstance(a.op, ast.BitOr) else [a.slice, ast.Constant(None)] if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id == "Optional" else ()
        if either:
            ts = [self.ann(x) for x in either]
            if None in ts:
                return None
            if NONE in ts and ts != [NONE, NONE]:
                t = ts[ts[0] == NONE]
                if not is_buf(t):
                    return t if is_opt(t) or t == ANY else ("opt", t)
        if isinstance(a, ast.Subscript) and isinstance(a.slice, ast.Constant) and a.slice.value in ARRAY and (
                isinstance(a.value, ast.Name) and self.extfn.get(a.value.id) == ("array", "array") or
                isinstance(a.value, ast.Attribute) and isinstance(a.value.value, ast.Name) and (self.ext.get(a.value.value.id), a.value.attr) == ("array", "array")):
            return "array", a.slice.value
        if isinstance(a, ast.Subscript) and self.canon(a.value) == "buffer":
            e, nd = a.slice, 1
            if isinstance(e, ast.Tuple) and len(e.elts) == 2:
                e, nd = e.elts[0], e.elts[1].value if isinstance(e.elts[1], ast.Constant) else None
            name = {"int": "i64", "float": "f64", "bool": "bool"}.get(e.id if isinstance(e, ast.Name) else None) or self.canon(e)
            if name not in ELEM or type(nd) is not int or not 1 <= nd <= 4:
                self.error("unsupported", a, f"'{ast.unparse(a)}' is not a buffer type", f"write buffer[T] or buffer[T, dimensions]; T is int, float, bool, {', '.join(x for x in ELEM if x != 'bool')} (from fastpy)")
                return None
            return "buf", name, nd, self.strided
        if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id in ("list", "dict", "set", "frozenset", "tuple", "List", "Dict", "Set", "FrozenSet", "Tuple"):
            kind, xs = a.value.id.lower(), a.slice.elts if isinstance(a.slice, ast.Tuple) else [a.slice]
            if kind == "tuple" and len(xs) == 2 and isinstance(xs[1], ast.Constant) and xs[1].value is ...:       # any object; what x[i] gives is known, see Checker.each
                t = self.ann(xs[0])
                return t if t is None else ANY
            if len(xs) == dict(list=1, set=1, frozenset=1, dict=2).get(kind, len(xs)) and not any(isinstance(x, ast.Constant) and x.value is ... for x in xs):
                ts = [self.ann(x) for x in xs]
                if None in ts:
                    return None
                if NONE in ts:
                    self.error("unsupported", a, f"{kind}[None] is not supported")
                    return None
                if any(map(is_buf, ts)):
                    self.error("unsupported", a, f"a {kind} cannot hold buffers yet")
                    return None
                return kind, *ts
        if self.exact and self.soft:                 # Python does not look at it either
            return ANY
        self.error("unsupported", a, f"type '{ast.unparse(a)}' is not supported")
        return None

    # ---- relations between types
    def sub(self, a, b):
        """Is class a the class b or below it?"""
        return any(c.name == b for c in self.classes[a].mro())

    def ok(self, t, want):
        """May a t be put where a `want` is expected?  int -> float, bool -> int and one character -> str convert; T | None -> T is tested when the program runs."""
        if want == ANY:
            return t is not None and not is_buf(t) and not open_(t) and not (self.exact and native_storage(t))
        if t == ANY:                                 # tested when the program runs
            return not is_buf(want) and (head(want) != "fn" or self.exact) and want != NONE and not open_(want)
        if t == want or want == FLOAT and t in (INT, BOOL) or want == INT and t == BOOL or want == STR and t == CHAR:
            return True
        if is_opt(want):
            return t == NONE or self.ok(t[1] if is_opt(t) else t, want[1])
        if is_opt(t):
            return self.ok(t[1], want)
        if is_tuple(t) and is_tuple(want):
            return not is_named(t) and not is_named(want) and len(t) == len(want) and all(map(self.ok, t[1:], want[1:]))
        if head(t) == head(want) == "obj":
            return self.sub(t[1], want[1])
        return head(t) == head(want) and isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset") and open_(t) and all(x == "?" or x == y or open_(x) and self.ok(x, y) for x, y in zip(t[1:], want[1:]))

    def plain_item(self, e, t):
        """str.join(e) with items of type t: does str.join have to look at them itself?"""
        return ANY in (t, t[1] if is_opt(t) else None) and head(self.types.get(id(e))) in ("list", "tuple")

    def join(self, a, b):
        """The type that holds both, or None."""
        if a == b or b == "?":
            return a
        if a == "?":
            return b
        if ANY in (a, b):
            return ANY if self.ok(closed(a), ANY) and self.ok(closed(b), ANY) else None
        if NONE in (a, b):
            y = b if a == NONE else a
            return y if is_opt(y) else ("opt", wide(y)) if not is_buf(y) else None
        for x, y in ((a, b), (b, a)):
            if is_opt(x):
                j = self.join(x[1], y[1] if is_opt(y) else wide(y))
                return ANY if j == ANY else j and ("opt", j)
            if x == CHAR and y == STR:
                return STR
        if head(a) == head(b) == "obj":
            return next((("obj", c.name) for c in self.classes[a[1]].mro() if self.sub(b[1], c.name)), None)
        if is_tuple(a) and is_tuple(b) and len(a) == len(b) and not is_named(a) and not is_named(b):
            js = [self.join(x, y) for x, y in zip(a[1:], b[1:])]
            return None if None in js else ("tuple", *js)
        if head(a) == head(b) and isinstance(a, tuple) and a[0] in ("list", "dict", "set", "frozenset") and (open_(a) or open_(b)):
            js = [self.join(x, y) if open_(x) or open_(y) else x if x == y else None for x, y in zip(a[1:], b[1:])]
            if None not in js:
                return (a[0], *js)
        return ANY if self.exact and {a, b} != {INT, FLOAT} and self.ok(closed(a), ANY) and self.ok(closed(b), ANY) else None


def own_nodes(d):
    """The nodes of a function without those of functions in it"""
    todo = list(d.body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp)):
            todo += ast.iter_child_nodes(n)


def needs_native(t):
    return native_storage(t) or is_buf(t)


class Checker:
    def __init__(self, m, sig):
        self.m, self.sig, self.vars, self.err = m, sig, dict(sig.params), m.error
        self.assigned = stores([sig.node]) | {p for p, _ in sig.params}
        self.unresolved, self.changed = [], False
        self.declared = {p for p, _ in sig.params}
        for x in self.assigned:
            if x[-2:] == "''":                       # (see inner.py: a list that goes into a cell)
                self.vars[x] = "list", ANY
                self.declared.add(x)
        self.all = m.boxed.get(sig.name) == 2        # the same for all variables: for functions in which types do not fit together
        self.big = sig.name in m.boxed               # numbers that are calculated are Python's: for functions that Python cannot take over where one gets too big
        self.fresh_ = None
        self.each_ = None                            # see each()
        self.walrus = None
        self.facts = {}                              # variable -> narrower type that is known to hold here
        self.proving = False                         # is this the text of a theorem?
        self.least = {}                              # calls of min and max for a variable that is a float; see fractions()

    def run(self):
        body = self.sig.node.body
        for x in ast.walk(self.sig.node):            # declared types are known everywhere in the function
            if isinstance(x, ast.AnnAssign) and isinstance(x.target, ast.Name):
                t = self.m.ann(x.annotation)
                if x.target.id in self.vars and self.vars[x.target.id] != t:
                    self.err("redefined", x, f"'{x.target.id}' is declared with two types")
                self.vars[x.target.id] = t
                self.declared.add(x.target.id)
        # A variable may be read above the line that shows its type (in a loop), or turn out to need a wider one: repeat until nothing new is learnt.
        saved = list(self.m.diags)
        for _ in range(40):
            self.m.diags[:] = saved
            known = len(self.vars)
            self.unresolved, self.changed, self.rets = [], False, "?" if self.sig.auto else None
            self.facts = {}
            self.block(body)
            if self.sig.auto:
                if self.rets == "?" and not self.unresolved or not ends(body) and self.rets != NONE:
                    r = NONE if self.rets == "?" else self.m.join(self.rets, NONE)
                else:
                    r = self.rets
                r = wide(r) if r else r
                if r is None:
                    self.err("type", self.sig.node, f"'{self.sig.name}' returns different types", "write the type after ->")
                elif r != self.sig.ret and r != "?":
                    self.sig.ret, self.changed = r, True
            if not self.changed and len(self.vars) == known:
                empty = [x for x, t in self.vars.items() if self.m.exact and t is not None and open_(t) and x not in self.declared]
                if not empty:
                    break
                for x in empty:                      # nothing says what is in it
                    self.vars[x] = closed(self.vars[x])
        for x, t in self.vars.items():
            if open_(t) and x not in self.declared and not any(d.severity == "error" for d in self.m.diags):
                n = next(n for n in ast.walk(self.sig.node) if isinstance(n, ast.Name) and n.id == x and isinstance(n.ctx, ast.Store))
                self.err("unknown-type", n, f"the item type of this empty {head(t)} is not known", f"declare it: {x}: {'dict[int, int] = {}' if t[0] == 'dict' else 'list[int] = []'}")
        if self.unresolved:
            mine = range(self.sig.node.lineno, self.sig.node.end_lineno + 1)
            for n in self.unresolved if not any(d.line in mine for d in self.m.diags) else ():    # else a consequence
                if isinstance(n, ast.Name):
                    self.err("unknown-type", n, f"the type of '{n.id}' is not known here", f"declare it first: {n.id}: int")
                elif self.sig.ret != "?":
                    self.m.used_ret[self.m.calls[id(n)][1].name] = "?"
        if not any(d.severity == "error" for d in self.m.diags) and any("__eq__" in c.methods or "__hash__" in c.methods for c in self.m.classes.values()):
            for n in ast.walk(self.sig.node):        # also where the type comes from elsewhere
                t = self.vars.get(n.id) if isinstance(n, ast.Name) else self.m.types.get(id(n))
                if t is not None and self.bad_keys(t) and not self.hashable(self.bad_keys(t), n):
                    break
        self.sig.locals = self.vars
        if self.m.exact and not any(d.severity == "error" for d in self.m.diags):
            self.fractions()

    def fractions(self):
        """x = min(1, x) with a float variable x: Python's x may then be the int 1.  Nobody can tell, if x is only calculated and compared with floats:
        1 * y, 1 + y, 1 - y and 1 < y are the same as with 1.0 for every float y.  Then this min or max is one of floats."""
        node, FLOATS = self.sig.node, {}
        for n in ast.walk(node):
            v = n.value if isinstance(n, (ast.Assign, ast.AnnAssign)) else None
            if id(v) in self.least:
                x = n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else n.target if isinstance(n, ast.AnnAssign) else None
                kinds = [FLOAT if self.m.types.get(id(a)) == FLOAT else INT if isinstance(a, ast.Constant) and type(a.value) is int and abs(a.value) <= 2**53 else None for a in v.args]
                if isinstance(x, ast.Name) and self.vars.get(x.id) == FLOAT and set(kinds) == {INT, FLOAT}:
                    FLOATS[id(v)] = v, x.id
        if not FLOATS:
            return
        parent = {id(c): n for n in ast.walk(node) for c in ast.iter_child_nodes(n)}
        inner = {id(n) for d in ast.walk(node) if d is not node and isinstance(d, (ast.FunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp)) for n in ast.walk(d)}
        shared = {x for n in ast.walk(node) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names} | ({n.id for n in ast.walk(node) if isinstance(n, ast.Name) and id(n) in inner})

        def hidden(n):
            """Does this use of the variable give the same for 1 and 1.0?"""
            p = parent[id(n)]
            other = p.right if isinstance(p, ast.BinOp) and p.left is n else p.left if isinstance(p, ast.BinOp) else None
            if other is not None:
                return self.m.types.get(id(other)) == FLOAT and other is not n and isinstance(p.op, (ast.Add, ast.Sub, ast.Mult) if n is p.right else (ast.Add, ast.Sub, ast.Mult, ast.Div)) and not own(other)
            if isinstance(p, ast.Compare):
                return not any(isinstance(o, (ast.Is, ast.IsNot, ast.In, ast.NotIn)) for o in p.ops) and all(self.m.types.get(id(c)) in (INT, FLOAT) for c in (p.left, *p.comparators))
            return id(p) in FLOATS

        def own(n):
            """Can n itself be such a 1?  (1 * 1 is an int)"""
            return isinstance(n, ast.Name) and n.id in {x for _, x in FLOATS.values()} or id(n) in FLOATS
        while True:
            uses = {x: [n for n in ast.walk(node) if isinstance(n, ast.Name) and n.id == x and isinstance(n.ctx, ast.Load)] for _, x in FLOATS.values()}
            bad = {x for x, ns in uses.items() if x in shared or not all(map(hidden, ns))}
            bad |= {n.target.id for n in ast.walk(node) if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id in uses
                    and not (isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)) and self.m.types.get(id(n.value)) == FLOAT and not own(n.value))}
            if not bad:
                break
            for k in [k for k, (_, x) in FLOATS.items() if x in bad]:
                del FLOATS[k]
        for v, _ in FLOATS.values():
            self.m.types[id(v)] = FLOAT

    # ---- statements
    def block(self, body):
        old = self.facts
        for k, s in enumerate(body):
            if getattr(s, "fp_gone", False):         # see queues.py
                t = s.body[0].targets[0]
                if (self.expr(t.slice, INT), is_list(self.expr(t.value)))[1] is False:
                    self.err("unsupported", s, "this deque is not a list")
                continue
            f = getattr(self, "s_" + type(s).__name__, None)
            if f is None:
                self.err("unsupported", s, f"'{type(s).__name__.lower()}' statements are not supported yet")
                continue
            facts = f(s)
            if facts:                                # hold for the rest of this block
                gone = stores(body[k + 1:])
                self.facts = {**self.facts, **{x: t for x, t in facts.items() if x not in gone}}
        self.facts = old

    def s_Import(self, s):
        for x, a in imports(s):
            self.bind(x, ANY, s)

    s_ImportFrom = s_Import

    def under(self, facts, body, run=None):
        """Checks `body` where `facts` hold, for variables it does not assign."""
        old, gone = self.facts, stores(body)
        self.facts = {x: t for x, t in {**old, **facts}.items() if x not in gone}
        r = self.block(body) if run is None else run()
        self.facts = old
        return r

    def bind(self, name, t, node):
        if t is None:
            return
        if self.all and name not in self.declared and not is_buf(t) and self.m.ok(closed(t), ANY):
            self.refine(node, closed(t))
            t = ANY
        old = self.vars.get(name)
        if name not in self.vars:
            self.vars[name] = t
        elif old is None or old == t:
            pass
        elif name in self.declared:
            if not self.m.ok(t, old):
                hint = f"declare it as float: {name}: float" if (old, t) == (INT, FLOAT) else ""
                self.err("type", node, f"'{name}' is {show(old)} but is assigned {show(t)}", hint)
        else:
            j = self.m.join(old, t)
            if j is not None and j != old:
                self.vars[name], self.changed = j, True
            elif j is None and self.m.exact and (not self.m.ok(t, old) or {old, t} == {INT, FLOAT}) and not is_buf(t) and not is_buf(old):
                self.vars[name], self.changed = ANY, True
            elif j is None and not self.m.ok(t, old):
                self.err("type", node, f"'{name}' is {show(old)} but is assigned {show(t)}", f"declare it as float: {name}: float" if (old, t) == (INT, FLOAT) else "")

    def refine(self, e, want):
        """An empty list, dict or set in a variable is used as a `want`: now its item type is known."""
        if isinstance(e, ast.Name) and e.id in self.vars and want and open_(self.vars[e.id] or 0):
            j = self.m.join(self.vars[e.id], want)
            if j and j != self.vars[e.id]:
                self.vars[e.id], self.changed = j, True

    def apart(self, *ts):
        """Do these have no type in common, so that they have to be objects?"""
        if not self.m.exact or None in ts or any(map(is_buf, ts)):
            return False
        j = ts[0]
        for t in ts[1:]:
            if {j, t} == {INT, FLOAT}:
                j = FLOAT
            else:
                j = self.m.join(j, t)
            if j is None:
                return True
        return False

    def holds(self, t, want):
        """Can a t be kept as a `want`, and is still what it was?  (an int as a float is not)"""
        return self.m.ok(t, want) and not (self.m.exact and want == FLOAT and t == INT)

    def mixed(self, e, k, t):
        """Python's own: an item of type t goes into the list, dict or set e, whose type was only found from the first ones.  k: which part of the type.  From now on it holds objects."""
        if self.m.exact and isinstance(e, ast.Name) and e.id in self.vars and e.id not in self.declared and type(self.vars[e.id]) is tuple and t is not None:
            old = self.vars[e.id]
            if old[0] in ("list", "dict", "set") and old[k] not in ("?", ANY) and self.m.ok(closed(t), ANY):
                if self.holds(t, old[k]) or not self.m.ok(t, old[k]) or self.fresh(e.id):
                    self.vars[e.id], self.changed = (old[0], *(ANY if i == k else x for i, x in enumerate(old) if i)), True
                    return True

    def fresh(self, x):
        """Is every value of the variable x a container that is made here?  (then nobody else says what it holds)"""
        if self.fresh_ is None:
            new = (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.Set, ast.SetComp)

            def made(e):
                return isinstance(e, new) or isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Mult, ast.Add)) and (made(e.left) or made(e.right)) \
                    or isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id in ("list", "dict", "set", "sorted")
            count, good = collections.Counter(n.id for n in ast.walk(self.sig.node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)), collections.Counter()
            for n in ast.walk(self.sig.node):
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name) and made(n.value):
                            good[t.id] += 1
                        elif isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):
                            good.update(a.id for a, b in zip(t.elts, n.value.elts) if isinstance(a, ast.Name) and made(b))
                elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                    good[n.target.id] += 1
            self.fresh_ = {x for x in good if count[x] == good[x]}
        return x in self.fresh_

    def deep(self, e, node):
        """An int for a place in the list, dict or set e, which holds float"""
        x = e
        while isinstance(x, ast.Subscript):
            x = x.value
        if isinstance(x, ast.Name) and x is not e and x.id not in self.declared and self.fresh(x.id):
            self.err("unsupported", node, "an int in this container of float would become a float", f"declare it: {x.id}: list[...]")

    def rest_of(self, t, ty, node):
        """a, *b, c = something that is a ty"""
        k = next(k for k, e in enumerate(t.elts) if isinstance(e, ast.Starred))
        after, star = len(t.elts) - 1 - k, t.elts[k]
        ty = self.plain(ty) if is_sub(ty) else ty
        if not isinstance(star.value, ast.Name) or not (ty == ANY or is_list(ty) or is_tuple(ty)):
            return self.err("unsupported", t, f"cannot unpack {show(ty)} into this")
        if is_tuple(ty):
            ts = ty[1:]
            if len(ts) < k + after:
                return self.err("type", node, f"{show(ty)} has {len(ts)} items, not {k + after}")
            mid = ts[k:len(ts) - after]
            have = self.vars.get(star.value.id)
            j = have[1] if is_list(have) and have[1] != "?" else None
            for x in mid if j is None else ():
                j = x if j is None else self.m.join(j, x) or ANY
            if any(not self.m.ok(x, j) for x in mid):
                return self.err("type", node, f"the items of {show(ty)} have no common type")
            parts = [*ts[:k], ("list", wide(j) if j is not None else "?"), *ts[len(ts) - after:]]
        else:
            x = ANY if ty == ANY else ty[1]
            parts = [*[x] * k, ("list", x), *[x] * after]
        self.m.types[id(t)] = ty
        for e, x in zip(t.elts, parts):
            if e is star:
                self.bind(e.value.id, x, node)
                self.m.types[id(e)] = self.vars.get(e.value.id) or x
            else:
                self.target(e, x, node)

    def target(self, t, ty, node):
        if isinstance(t, ast.Name):
            self.bind(t.id, ty, node)
        elif isinstance(t, (ast.Tuple, ast.List)):
            if ty is None:
                return
            if any(isinstance(e, ast.Starred) for e in t.elts):
                return self.rest_of(t, ty, node)
            ty = self.plain(ty) if is_sub(ty) else ty
            n = len(t.elts)
            if ty == ANY and not any(isinstance(e, ast.Starred) for e in t.elts):
                self.m.types[id(t)] = ty
                for e in t.elts:
                    self.target(e, ANY, node)
                return
            if self.m.exact and not (is_tuple(ty) or is_list(ty)) and self.m.ok(closed(ty), ANY):
                self.refine(node, closed(ty))
                return self.target(t, ANY, node)
            if any(isinstance(e, ast.Starred) for e in t.elts) or not (is_tuple(ty) or is_list(ty)):
                self.err("unsupported" if is_tuple(ty) or is_list(ty) else "type", t, f"cannot unpack {show(ty)} into this")
                return
            if is_tuple(ty) and len(ty) - 1 != n:
                self.err("type", node, f"{show(ty)} has {len(ty) - 1} items, not {n}")
                return
            self.m.types[id(t)] = ty
            for e, x in zip(t.elts, ty[1:] if is_tuple(ty) else [ty[1]] * n):
                self.target(e, x, node)
        elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice):
            want = self.expr(t)
            if want == ANY:
                return self.fits(ty, ANY, node)
            if want is not None and not is_list(want):
                self.err("type", t, f"slices of {show(want)} cannot be assigned")
            elif want:
                self.fits(ty, want, node)
        elif isinstance(t, ast.Subscript):
            if self.m.exact and isinstance(t.value, ast.Name) and head(b := self.vars.get(t.value.id)) in ("list", "dict") and not open_(b):
                k = self.expr(t.slice, b[1]) if b[0] == "dict" else None
                if k is not None and not self.holds(k, b[1]):
                    self.mixed(t.value, 1, k)
                if ty is not None and not self.holds(ty, b[-1]):
                    self.mixed(t.value, len(b) - 1, ty)
            want = self.expr(t)
            if want == FLOAT and ty == INT:
                self.deep(t.value, node)
            if ty is not None and want is None:
                self.learn(t, ty)
            self.fits(ty, want, node)
        elif isinstance(t, ast.Attribute):
            raw = self.expr(t.value)
            o = ANY if is_sub(raw[1] if is_opt(raw) else raw) else self.plain(raw)
            if head(o) == "obj" and t.attr in self.m.classes[o[1]].fields:
                self.m.types[id(t)] = want = self.m.classes[o[1]].fields[t.attr][1]
                if any(c.record and c.record.flags["frozen"] for c in self.m.classes[o[1]].mro()) and not getattr(self.sig.node, "fp_made", False):
                    self.err("type", t, f"a field of a frozen {o[1]} is assigned")
                self.fits(ty, want, node, f"field '{t.attr}' is")
            elif o == ANY:
                self.m.types[id(t)] = ANY
                self.fits(ty, ANY, node)
            elif o is not None:
                self.err("type", t, f"{show(o)} has no field '{t.attr}'", "declare it in the class body" if head(o) == "obj" else "")
        else:
            self.err("unsupported", t, "this assignment target is not supported yet")

    def learn(self, t, ty):
        """x[k] = v where x is an empty container of unknown type"""
        if isinstance(t.value, ast.Name) and open_(self.vars.get(t.value.id) or 0) and ty != NONE:
            b = self.vars[t.value.id]
            if b[0] == "dict":
                k = self.m.types.get(id(t.slice))
                self.refine(t.value, ("dict", wide(k), wide(ty)) if k else None)
            elif b[0] == "list":
                self.refine(t.value, ("list", wide(ty)))

    def fits(self, t, want, node, what="expected"):
        if t is not None and want is not None:
            self.refine(node, closed(t) if want == ANY else want)
            if not self.m.ok(closed(t) if want == ANY and isinstance(node, ast.Name) else t, want):
                self.err("type", node, f"{what} {show(want)}, got {show(t)}")

    def plain(self, t):
        """T for T | None: what is done with the value is only possible if it is not None.  An object of a class that is list in all but the name is used as a list."""
        t = t[1] if is_opt(t) else t
        return ("list", t[2]) if is_sub(t) else t

    def want_of(self, t):
        if isinstance(t, ast.Name):
            w = self.vars.get(t.id)
            if self.all and t.id not in self.declared:
                return ANY
            return w if t.id in self.declared or w not in (CHAR, NONE) else None
        if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice):
            return self.expr(t.value)
        if isinstance(t, ast.Subscript):
            b = self.plain(self.expr(t.value))
            r = ANY if b == ANY and self.m.soft else b[1] if is_list(b) else b[2] if head(b) == "dict" else ELEM[b[1]][0] if is_buf(b) else ELEM[ARRAY[b[1]]][0] if head(b) == "array" else None
            return None if r == "?" else r
        if isinstance(t, ast.Attribute):
            o = self.plain(self.expr(t.value))
            return self.m.classes[o[1]].fields.get(t.attr, (0, None))[1] if head(o) == "obj" else ANY if o == ANY and self.m.soft else None
        if isinstance(t, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in t.elts):
            return ("tuple", *map(self.want_of, t.elts))

    def s_Assign(self, s):
        t = s.targets[0]
        if isinstance(t, ast.Tuple) and self.shape_of(s.value):
            if len(s.targets) > 1 or len(t.elts) != self.shape_of(s.value)[2]:
                self.err("type", s, f"this shape has {self.shape_of(s.value)[2]} items")
            for e in t.elts:
                self.target(e, INT, s.value)
            return
        if isinstance(t, ast.Tuple) and isinstance(s.value, ast.Tuple) and len(s.targets) == 1:
            if any(isinstance(e, ast.Starred) for e in t.elts) and not any(isinstance(e, ast.Starred) for e in s.value.elts):
                ty = self.expr(s.value)
                if ty is not None:
                    self.rest_of(t, ty, s.value)
                return
            if self.m.exact and any(isinstance(e, ast.Starred) for e in s.value.elts):
                self.target(t, self.expr(s.value, ANY), s.value)
                return
            if len(t.elts) != len(s.value.elts) or any(isinstance(e, ast.Starred) for e in t.elts + s.value.elts):
                self.err("unsupported", s, "only `a, b = x, y` with the same number of items is supported")
                return
            tys = [self.expr(v, self.want_of(e)) for e, v in zip(t.elts, s.value.elts)]
            for e, v, ty in zip(t.elts, s.value.elts, tys):
                self.target(e, ty, v)
            return
        ty = self.expr(s.value, self.want_of(t))
        if is_buf(ty) and any(not isinstance(t, ast.Name) for t in s.targets):
            self.err("unsupported", s, "a buffer can only be given to a variable")
            return
        for t in s.targets:
            self.target(t, ty, s.value)

    def s_AnnAssign(self, s):
        if isinstance(s.target, ast.Attribute):      # self.x: int = 0
            ty = self.expr(s.value, self.want_of(s.target)) if s.value is not None else None
            self.target(s.target, ty, s.value or s)
        elif not isinstance(s.target, ast.Name):
            self.err("unsupported", s, "only plain variables can be annotated")
        elif s.value is not None:
            self.bind(s.target.id, self.expr(s.value, self.vars.get(s.target.id)), s.value)

    def s_AugAssign(self, s):
        a = self.expr(ast.copy_location(ast.Name(s.target.id, ast.Load()), s.target) if isinstance(s.target, ast.Name) else s.target)
        if isinstance(s.target, ast.Subscript):      # with a Store context only __setitem__ was looked at
            o = self.m.types.get(id(s.target.value))
            o = o and self.plain(o)
            if head(o) == "obj" and self.method(o, "__getitem__") is None:
                self.err("type", s.target, f"{show(o)} cannot be indexed")
                return
        a = self.plain(a)
        b = self.expr(s.value, a if is_list(a) else None)
        if a == ANY or b == ANY and not is_list(a):
            t = self.generic(a, b, s)
            if t:
                self.target(s.target, t, s)
            return
        if is_list(a) and isinstance(s.op, ast.Add) and b is not None:
            self.elements(s.value, a, s)
            return
        if is_list(a) and isinstance(s.op, ast.Mult) and b in (INT, BOOL):
            return
        if a is None or b is None:
            return
        i = head(a) == "obj" and f"i{DUNDER[type(s.op)]}"
        if i and self.method(a, f"__{i}__"):         # changes the object; what it returns is assigned
            t = self.dunder(s, a, i, b)
            if t:
                self.target(s.target, t, s)
            return
        if i and any(f"__{i}__" in c.methods for c in self.m.classes[a[1]].below()):
            self.err("unsupported", s, f"__{i}__ of a class below {a[1]} is not supported here")
            return
        if is_buf(a) or is_list(a) or head(a) == "dict":
            self.err("unsupported", s, f"augmented assignment to {'lists' if is_list(a) else 'dicts' if not is_buf(a) else 'buffers'} is not supported yet")
            return
        t = self.binop(s.op, a, self.plain(b), s)
        if t:
            self.target(s.target, t, s)

    def elements(self, e, want, node):
        """e is iterated over, to give the items of the list or set `want`"""
        t = self.item(e)
        if t is not None:
            if want[1] == "?":
                self.refine(node.target if isinstance(node, ast.AugAssign) else node, (want[0], wide(t)))
            else:
                x = node.target if isinstance(node, ast.AugAssign) else node
                if want[1] == FLOAT and t == INT and self.m.exact and self.mixed(x, 1, t):
                    return
                if not self.holds(t, want[1]):
                    self.deep(x, node)
                self.fits(t, want[1], node, "the items must be")

    def s_Expr(self, s):
        if not isinstance(s.value, ast.Constant):
            c = s.value
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in self.m.leave and c.func.id not in self.assigned and not c.keywords and not any(isinstance(a, ast.Starred) for a in c.args):
                ts = [self.expr(a) for a in c.args]          # the result is not used, so its type does not matter
                if any(map(is_buf, ts)):
                    self.err("unsupported", c, "a buffer cannot be passed to it")
                self.m.calls[id(c)], self.m.types[id(c)] = ("extern", (c.func.id,), NONE), NONE
                return
            self.expr(c, stmt=True)

    def s_Pass(self, s):
        pass

    def of_type(self, e):
        """isinstance(x, a builtin type), where the type of x is known: the answer; else None"""
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            r = self.of_type(e.operand)
            return None if r is None else not r
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and not e.args and not e.keywords and isinstance(e.func.value, ast.Name) and e.func.value.id in self.assigned:      # x.is_leaf(), a method that says the same for each x
            t = self.expr(e.func.value)
            if head(t) == "obj" and t[1] in self.m.classes:
                rs = {always(m.node) if (m := c.find(e.func.attr)) and not m.gen else None for c in self.m.classes[t[1]].below()}
                if self.m.values is not None:
                    from ..engine import overridden
                    if overridden(e.func.attr):
                        return None
                return rs.pop() if len(rs) == 1 else None
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "isinstance" and self.builtin_("isinstance") and len(e.args) == 2 and not e.keywords and isinstance(e.args[0], ast.Name):
            t, cs = self.expr(e.args[0]), e.args[1].elts if isinstance(e.args[1], ast.Tuple) else [e.args[1]]
            kinds = {"int": (INT, BOOL), "float": (FLOAT,), "bool": (BOOL,), "str": (STR, CHAR), "bytes": (BYTES,), "list": ("list", "sub"), "dict": ("dict",), "set": ("set",), "frozenset": ("frozenset",), "tuple": ("tuple",)}
            if t is not None and head(t) not in ("any", "opt", "fn", "buf") and all(isinstance(c, ast.Name) and c.id in kinds and self.builtin_(c.id) for c in cs):
                self.m.watched |= {"isinstance", *(c.id for c in cs)}
                return any(head(t) in kinds[c.id] for c in cs)

    def s_If(self, s):
        known = self.of_type(s.test)
        self.m.settled.pop(id(s), None)
        if known is not None:                        # the other part is never reached, and need not make sense for this type
            self.m.settled[id(s)] = known
            self.block(s.body if known else s.orelse)
            return None
        yes, no = self.cond(s.test)
        self.under(yes, s.body)
        self.under(no, s.orelse)
        return no if ends(s.body) else yes if s.orelse and ends(s.orelse) else None

    def s_While(self, s):
        gone = stores([s])
        old, self.facts = self.facts, {x: t for x, t in self.facts.items() if x not in gone}
        yes, _ = self.cond(s.test)
        self.under(yes, s.body)
        self.block(s.orelse)
        self.facts = old

    def s_For(self, s):
        t = self.item(s.iter, True)
        gone = stores([s])
        old, self.facts = self.facts, {x: t for x, t in self.facts.items() if x not in gone}
        self.target(s.target, t, s.target)
        if isinstance(s.target, ast.Name) and t is not None and self.vars.get(s.target.id) not in (None, t) and s.target.id in self.declared and not (t == CHAR and self.vars[s.target.id] == STR) and self.vars[s.target.id] not in (ANY, ("opt", t)):
            self.err("type", s.target, f"loop variable '{s.target.id}' is declared {show(self.vars[s.target.id])} but iterates over {show(t)}")
        self.block(s.body)
        self.block(s.orelse)
        self.facts = old

    def s_Delete(self, s):
        for t in [x for t in s.targets for x in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t])]:
            if isinstance(t, ast.Name) and t.id in self.assigned:
                empty = lambda y: y == NONE or is_tuple(y) and all(map(empty, y[1:]))
                if empty(self.expr(t)):
                    self.err("unsupported", t, "a variable that is always None cannot be deleted")
                continue
            b = self.plain(self.expr(t.value)) if isinstance(t, ast.Subscript) else None
            if b == ANY or isinstance(t, ast.Attribute) and self.plain(self.expr(t.value)) == ANY:
                self.expr(t)
            elif head(b) not in ("list", "dict"):
                self.err("unsupported", s, "only variables, attributes, and items of lists and dicts can be deleted")
            elif isinstance(t.slice, ast.Slice):
                self.expr(t)
            else:
                self.fits(self.expr(t.slice), INT if is_list(b) else b[1], t.slice, "the index must be")

    def item(self, it, loop=False):
        """The type of the items of the expression `it`.  loop: it is what a `for` statement runs over; only there Python can go on when a generator gives something else than it announced"""
        n = self.iterator(it)
        if n == "range":
            self.range(it)
            return INT
        if n in ("enumerate", "reversed", "zip"):
            if it.keywords or not (len(it.args) >= 1 if n == "zip" else 1 <= len(it.args) <= 1 + (n == "enumerate")):
                self.err("unsupported", it, f"{n} with these arguments is not supported")
                return None
            if n == "enumerate" and len(it.args) == 2:
                self.fits(self.expr(it.args[1]), INT, it.args[1])
            ts = [self.item(x) for x in (it.args if n == "zip" else it.args[:1])]
            if None in ts:
                return None
            if n == "reversed":
                if self.m.soft and self.iterator(it.args[0]) is None and self.plain(self.m.types[id(it.args[0])]) == ANY:
                    return ANY
                if self.iterator(it.args[0]) not in (None, "range") or self.iterator(it.args[0]) is None and head(self.plain(self.m.types[id(it.args[0])])) not in ("list", STR, BYTES):
                    self.err("type", it, "only a sequence can be reversed")
                return ts[0]
            if any(map(is_buf, ts)):
                self.err("unsupported", it, f"{n} over buffers is not supported yet")
            return ("tuple", INT, ts[0]) if n == "enumerate" else ("tuple", *ts)
        if n == "view":
            d = self.plain(self.m.types[id(it.func.value)])
            k = {"keys": d[1], "values": d[2]}.get(it.func.attr, ("tuple", *d[1:]))
            return None if open_(k) else k
        if n == "gen":
            return self.comprehension(it, it.elt)
        t = self.plain(self.expr(it))
        if t is None:
            return None
        h = head(t)
        if t == ANY:
            s = self.made_by(it)
            t = self.m.items[id(it)] = s.gen if loop and s and s.gen and not needs_native(s.gen) else ANY
            return t
        if h == "obj" and self.m.soft and self.m.classes[t[1]].find("__iter__"):
            s = self.m.classes[t[1]].find("__iter__")
            t = self.m.items[id(it)] = s.gen if loop and s.gen and not self.differs(self.m.classes[t[1]], s) and not needs_native(s.gen) else ANY
            return t
        if h in ("list", "set", "frozenset", "dict"):
            if t[1] == "?" and isinstance(it, ast.Name):
                self.unresolved.append(it)
            return None if t[1] == "?" else t[1]
        if h in (STR, CHAR, BYTES):
            return INT if h == BYTES else CHAR
        if is_buf(t) and t[2] == 1:
            return ELEM[t[1]][0]
        if h == "array":
            return ELEM[ARRAY[t[1]]][0]
        if is_tuple(t) and len(set(map(wide, t[1:]))) == 1:
            return wide(t[1])
        self.err("type", it, f"cannot iterate over {show(t)}", "loop over range(x.shape[0])" if is_buf(t) else "")

    def made_by(self, e):
        """The signature of the generator function that the call e calls"""
        f = e.func if isinstance(e, ast.Call) else None
        if isinstance(f, ast.Name) and f.id not in self.assigned:
            return self.m.funcs.get(f.id)
        if isinstance(f, ast.Attribute) and not self.is_module(f.value):
            t = self.plain(self.m.types.get(id(f.value)))
            s = self.m.classes[t[1]].find(f.attr) if head(t) == "obj" else None
            return s if s and not self.differs(self.m.classes[t[1]], s) else None

    def iterator(self, e):
        """What kind of loop does `for x in e` need, if e is not simply a container?"""
        if isinstance(e, ast.GeneratorExp):
            return "gen"
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id in ("range", "enumerate", "zip", "reversed") and self.builtin_(e.func.id):
            if self.big and e.func.id == "range" and any(self.expr(a) not in (INT, BOOL) for a in e.args):
                return None
            if e.func.id == "enumerate" and self.m.soft and len(e.args) == 2 and not e.keywords and (self.big or self.expr(e.args[1]) == ANY):         # the first number may be anything
                return None
            return e.func.id if not self.m.soft or not any(isinstance(a, ast.Starred) for a in e.args) and not e.keywords else None
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in ("keys", "values", "items") and not e.args and not e.keywords and not self.is_module(e.func.value) \
                and head(self.plain(self.expr(e.func.value))) == "dict":
            return "view"

    def is_module(self, e):
        return isinstance(e, ast.Name) and e.id in self.m.math and e.id not in self.assigned

    def free(self, name):
        """Is `name` the builtin?"""
        return name not in self.assigned and name not in self.m.funcs and name not in self.m.classes and name not in self.m.consts and name not in self.m.held

    def builtin_(self, name):
        """The same, for a name that is one: the module may have something else of that name."""
        if not self.free(name) or name in self.m.top or self.m.values is not None and self.m.values.get(name, self) not in (self, getattr(builtins, name, None)):
            return False
        self.m.watched.add(name)                     # (it may get something of that name while the program runs)
        return True

    def shape_of(self, e):
        """The type of x for x.shape, where x is a buffer."""
        if isinstance(e, ast.Attribute) and e.attr == "shape":
            t = self.vars.get(e.value.id) if isinstance(e.value, ast.Name) else self.expr(e.value) if isinstance(e.value, ast.Subscript) else None
            if is_buf(t):
                self.expr(e.value)
                return t

    def range(self, c):
        if c.keywords or not 1 <= len(c.args) <= 3:
            self.err("call", c, "range takes one to three arguments")
        for a in c.args:
            self.fits(self.expr(a), INT, a)

    def s_Break(self, s):
        pass

    s_Continue = s_Break

    def e_Yield(self, e, want):
        t = self.expr(e.value, ANY) if e.value is not None else NONE
        if open_(t) and t is not None:
            self.refine(e.value, ("list", ANY) if head(t) == "list" else ("dict", ANY, ANY) if head(t) == "dict" else None)
        elif t is not None and not self.m.ok(t, ANY):
            self.err("unsupported", e, f"{show(t)} cannot be the item of a generator")
        return ANY

    def e_YieldFrom(self, e, want):
        t = self.expr(e.value, ANY)
        if t is not None and not self.m.ok(t, ANY):
            self.err("unsupported", e, f"{show(t)} cannot be used here")
        return ANY

    def leaves(self, e, t):
        """Python code gets the value of e, of type t.  A list, dict ... whose type nobody wrote down has to be an ordinary one there."""
        def chosen(e):
            if isinstance(e, ast.Tuple):
                return all(map(chosen, e.elts))
            if isinstance(e, ast.Call):
                return isinstance(self.m.calls.get(id(e), (0, 0))[1], Sig)
            return isinstance(e, ast.Name) and (e.id in self.declared or e.id not in self.vars) or isinstance(e, ast.Attribute) or isinstance(e, ast.Subscript) and chosen(e.value) or not (
                (t := self.m.types.get(id(e))) is not None and native_storage(t))
        if self.m.exact and not self.all and t is not None and native_storage(t) and not chosen(e):
            self.err("unsupported", e, f"Python code would get a {show(t)} here that is not declared")

    def s_Return(self, s):
        if self.sig.gen:
            t = self.expr(s.value, ANY) if s.value is not None else NONE
            if t is not None and (open_(t) or not self.m.ok(t, ANY)):
                self.err("unsupported", s, f"{show(t)} cannot be the result of a generator")
            return
        if self.sig.auto and self.all and s.value is not None and not isinstance(s.value, ast.Constant):
            self.fits(self.expr(s.value, ANY), ANY, s.value)
            self.rets = ANY
            return
        if self.sig.auto:
            t = self.expr(s.value, None if self.sig.ret in (None, "?", NONE) else self.sig.ret, stmt=True) if s.value is not None else NONE
            self.leaves(s.value, t)
            if t is not None and self.rets is not None:
                if isinstance(s.value, ast.Name) and self.sig.ret not in (None, "?"):
                    self.refine(s.value, self.sig.ret)
                j = self.m.join(self.rets, wide(t))
                self.rets = j if j else FLOAT if {self.rets, t} == {INT, FLOAT} and not self.m.exact else ANY if self.m.exact else None
            return
        want = self.sig.ret
        t = self.expr(s.value, want, stmt=want == NONE) if s.value is not None else NONE
        if t is not None and want is not None:
            self.refine(s.value, want)
            if not self.m.ok(t, want):
                self.err("type", s, f"'{self.sig.name}' returns {show(want)}, not {show(t)}")

    def s_Assert(self, s):
        yes, _ = self.cond(s.test)
        if s.msg is not None and self.m.exact and self.expr(s.msg) not in (STR, None):          # any object
            self.fits(self.expr(s.msg, ANY), ANY, s.msg)
            self.m.calls[id(s)] = "any",
        elif s.msg is not None:
            self.fits(self.expr(s.msg), STR, s.msg, "the message must be")
        return yes

    def s_Raise(self, s):
        e, f = s.exc, s.exc.func if isinstance(s.exc, ast.Call) else s.exc
        if isinstance(f, ast.Name) and f.id in EXC and self.outer(f.id) == "builtin" and s.cause is None and (e is f or len(e.args) < 2 and not e.keywords and not any(isinstance(a, ast.Starred) for a in e.args)):
            self.m.calls[id(s)] = "raise", f.id, e.args[0] if e is not f and e.args else None
            for a in e.args if e is not f else ():
                t = self.expr(a, ANY if self.all else None)
                if is_buf(t):
                    self.err("unsupported", a, "a buffer cannot be passed to it")
                self.leaves(a, t)
            return
        for x in (e, s.cause):
            if x is not None and is_buf(self.expr(x)):
                self.err("type", x, "exceptions must derive from BaseException")

    def s_Try(self, s):
        gone = stores([s])
        old, self.facts = self.facts, {x: t for x, t in self.facts.items() if x not in gone}
        self.block(s.body)
        for h in s.handlers:
            for t in h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else ():
                k = self.expr(t)
                if k is not None and k != ANY:
                    self.err("type", t, "catching classes that do not inherit from BaseException is not allowed")
            n = h.name
            if n:                                    # gone after the handler; so it is a variable of its own
                inside = {id(x) for g in ast.walk(self.sig.node) if isinstance(g, ast.ExceptHandler) and g.name == n for b in g.body for x in ast.walk(b)}
                if any(isinstance(x, ast.Name) and x.id == n and (id(x) not in inside or not isinstance(x.ctx, ast.Load)) or isinstance(x, ast.arg) and x.arg == n or
                       isinstance(x, ast.ExceptHandler) and x is not h and x.name == n and id(x) in inside for x in ast.walk(self.sig.node)):
                    self.err("unsupported", h, f"'{n}' is also used outside of this `except`", "use another name")
                    continue
                self.assigned.add(n)
                self.vars[n] = ANY
            self.block(h.body)
            if n:
                self.assigned.discard(n)
                self.vars.pop(n)
        self.block(s.orelse)
        self.block(s.finalbody)
        self.facts = {x: t for x, t in old.items() if x not in gone}

    def s_With(self, s):
        gone = stores([s])
        old, self.facts = self.facts, {x: t for x, t in self.facts.items() if x not in gone}
        for i in s.items:
            t = self.expr(i.context_expr, ANY)
            if t is not None and not self.m.ok(t, ANY):
                self.err("type", i.context_expr, f"{show(t)} cannot be used in `with`")
            if i.optional_vars is not None:
                self.target(i.optional_vars, ANY, s)
        self.block(s.body)
        self.facts = {x: t for x, t in old.items() if x not in gone}

    # ---- expressions
    def expr(self, e, want=None, stmt=False):
        f = getattr(self, "e_" + type(e).__name__, None)
        if f is None:
            self.err("unsupported", e, f"this expression ({type(e).__name__}) is not supported yet")
            t = None
        else:
            t = f(e, want)
        if t == NONE and not stmt and not isinstance(e, ast.Constant) and not (isinstance(e, ast.Name) or isinstance(e, ast.IfExp)):
            self.err("type", e, "this call returns nothing")
            t = None
        self.m.types[id(e)] = t
        self.theorem(e, t)
        return t

    # ---- theorems (fastpy/theorems)
    def theorem(self, e, t):
        """Is e the left side of a proved equation whose right side is faster?  Then the lowering takes that."""
        if t not in (INT, BOOL, FLOAT) or self.proving or isinstance(e, (ast.Constant, ast.Name)):
            return
        self.m.uses.pop(id(e), None)
        for rule, found in theorems.candidates(e, self.m.made_generators):
            if not all(map(self.builtin_, rule.builtins)) or not self.stands(rule, found, t):
                continue
            u = self.m.known_uses.get((id(e), rule.name))
            if u is None:
                u = self.m.known_uses[id(e), rule.name] = theorems.Use(rule, found, e)
            saved, assigned, changed, known = list(self.m.diags), self.assigned, self.changed, dict(self.vars)
            self.assigned, self.proving = assigned | u.names, True
            self.answers = set()
            self.block(u.body)
            self.proving, self.assigned, self.changed = False, assigned, changed
            if self.answers == {t} and len(self.m.diags) == len(saved) and not any(self.vars.get(x) is None for x in u.names):
                self.m.uses[id(e)] = u
                self.m.watched |= rule.builtins
                return
            self.m.diags[:] = saved
            self.vars = known

    def stands(self, rule, found, t):
        """Do the expressions have the types of the parameters?"""
        keys = set()
        for x, e in found.items():
            want = rule.params[x]
            if x in rule.items:
                if rule.lazy and not theorems.total(e):
                    return False
                saved = list(self.m.diags)
                self.proving = True
                have = self.item(e)
                self.proving = False
                bad = len(self.m.diags) != len(saved)
                self.m.diags[:] = saved
                if bad or have not in {"Items[int]": (INT,), "Items[bool]": (BOOL,), "Items[Num]": (INT, FLOAT), "Items[Any]": (have,) if have is not None else (), "Items[Key]": (INT, STR, BYTES)}[want]:
                    return False
                keys |= {have} if want == "Items[Key]" else set()
            elif want == "Key":
                keys.add(self.m.types.get(id(e)))
            elif self.m.types.get(id(e)) != {"int": INT, "bool": BOOL}[want]:
                return False
        return len(keys) < 2                         # (things of one type)

    def s_Answer(self, s):
        self.answers.add(self.expr(s.value))

    def s_GiveUp(self, s):
        pass

    def cond(self, e):
        """Only the truth of e matters: the parts of and/or may have different types.  -> what is known about variables if e is true, if it is false"""
        if isinstance(e, ast.BoolOp):
            both, facts, old = isinstance(e.op, ast.And), {}, self.facts
            for v in e.values:
                r = self.cond(v)[0 if both else 1]
                facts.update(r)
                self.facts = {**self.facts, **r}
            self.facts = old
            return (facts, {}) if both else ({}, facts)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            self.m.types[id(e)] = BOOL
            return self.cond(e.operand)[::-1]
        t = self.expr(e)
        if is_buf(t):
            self.err("type", e, "a buffer has no truth value", "write len(x) > 0")
        def name(x):
            """What is found out about a variable must stay true: one that is given a value inside of an expression is only looked at there, if that is the only place"""
            x, here = (x.target, 1) if isinstance(x, ast.NamedExpr) else (x, 0)
            if self.walrus is None:
                self.walrus = collections.Counter(n.target.id for n in ast.walk(self.sig.node) if isinstance(n, ast.NamedExpr))
            return x.id if isinstance(x, ast.Name) and x.id in self.assigned and self.walrus[x.id] == here else None
        if name(e) and is_opt(t):
            return {name(e): t[1]}, {}
        if isinstance(e, ast.Compare) and len(e.ops) == 1 and isinstance(e.ops[0], (ast.Is, ast.IsNot)) and name(e.left) and isinstance(e.comparators[0], ast.Constant) and e.comparators[0].value is None:
            t = self.m.types[id(e.left)]
            if is_opt(t):
                r = {name(e.left): t[1]}, {}
                return r[::-1] if isinstance(e.ops[0], ast.Is) else r
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "isinstance" and len(e.args) == 2 and name(e.args[0]) and isinstance(e.args[1], ast.Name) and e.args[1].id in self.m.classes:
            t = self.plain(self.m.types[id(e.args[0])])
            if t == ANY or head(t) == "obj" and self.m.sub(e.args[1].id, t[1]):
                return {name(e.args[0]): ("obj", e.args[1].id)}, {}
        return {}, {}

    def e_NamedExpr(self, e, want):
        x = e.target.id
        have = self.vars.get(x)
        t = self.expr(e.value, have if x in self.declared or have not in (CHAR, NONE) else None)
        if is_buf(t):
            self.err("unsupported", e, "a buffer can only be given to a variable")
            return None
        self.bind(x, t, e.value)
        if t is None:
            return None
        if want is not None and open_(self.vars[x] or 0):
            self.refine(ast.copy_location(ast.Name(x, ast.Load()), e), closed(self.vars[x]) if want == ANY else want)
        self.m.types[id(e.target)] = self.vars[x]
        return self.vars[x]

    def e_Constant(self, e, want):
        v = e.value
        if v is None:
            return NONE
        if (want == ANY or self.m.soft) and (type(v) in (complex, type(...)) or type(v) is int and v >= 2**63):
            return ANY
        if type(v) not in (bool, int, float, str, bytes):
            self.err("unsupported", e, f"{type(v).__name__} values are not supported yet")
            return None
        if type(v) is int and v >= 2**63:
            self.err("overflow", e, "this constant does not fit a 64-bit int")
        return self.type_of(v)

    def type_of(self, v):
        return CHAR if type(v) is str and len(v) == 1 else {bool: BOOL, int: INT, float: FLOAT, str: STR, bytes: BYTES}[type(v)]

    def e_Name(self, e, want):
        if e.id[-1] == "'" and e.id in getattr(self.sig.node, "fp_helpers", ()):
            return ANY
        if e.id in self.assigned:
            if e.id not in self.vars:
                self.unresolved.append(e)
                return None
            return self.facts.get(e.id, self.vars[e.id])
        if e.id in self.m.consts and not self.all:
            return self.type_of(self.m.consts[e.id])
        if e.id in self.m.held:
            return self.m.held[e.id]
        if e.id == MODULE:
            return "obj", MODULE
        if head(want) == "fn" and e.id in self.m.funcs and self.alike(self.m.funcs[e.id], want):
            return want
        if self.m.mathfn.get(e.id) in ("pi", "e", "tau", "inf", "nan"):
            return FLOAT
        if self.outer(e.id):
            self.m.calls[id(e)] = "object", self.outer(e.id)
            return ANY
        if (want == ANY or self.m.soft) and e.id not in self.m.math and e.id not in self.m.mathfn:         # functions and classes as objects
            r = "class" if e.id in self.m.classes else "global" if e.id in self.m.funcs else "builtin" if self.free(e.id) and e.id in BUILTINS and e.id not in self.m.top and e.id != "super" else None
            if r:
                self.m.watched.add(e.id)
                self.m.calls[id(e)] = "object", r
                return ANY
        known = e.id in self.m.funcs or e.id in self.m.classes or e.id in BUILTINS
        self.err("unsupported" if known else "undefined", e, f"'{e.id}' can only be called" if known else f"'{e.id}' is not defined, or is not a constant")

    def outer(self, x):
        """Is this name an object that is only known when the program runs: "global" or "builtin"?  Python looks it up at each use; here a new value makes the code be compiled again."""
        if (self.free(x) or self.all and x in self.m.consts and x not in self.assigned) and x not in self.m.math and x not in self.m.mathfn:
            b = getattr(builtins, x, None)
            r = "global" if x in self.m.top and x not in self.m.rebound else "builtin" if x not in self.m.top and b is not None and x not in UNSAFE else None
            if r is None and self.m.exact and x not in UNSAFE and x != "super" and "'" not in x:
                return "late"                        # looked up at each use, as Python does
            if r:
                self.m.watched.add(x)
            return r

    def alike(self, s, t):
        """May the function s be called as a t?"""
        self.m.used_ret.setdefault(s.name, s.ret)
        return s.cls is None and s.fixed == len(s.params) and tuple(x for _, x in s.params) == t[1] and s.ret == t[2]

    def e_Attribute(self, e, want):
        if self.is_module(e.value):
            if e.attr in ("pi", "e", "tau", "inf", "nan"):
                return FLOAT
        elif isinstance(e.value, ast.Name) and e.value.id in self.m.classes and e.value.id not in (*self.assigned, MODULE):
            v = self.m.classes[e.value.id].const(e.attr)
            if v is not None:
                return self.type_of(v)
            if self.m.soft and self.m.classes[e.value.id].find(e.attr) is None:
                self.expr(e.value, ANY)
                self.dynamic(e)
                return self.m.made_later(e.value.id, e.attr) or ANY
        else:
            raw = self.expr(e.value)
            t = self.plain(raw)
            if t is None or t == ANY:
                return t
            if is_sub(raw[1] if is_opt(raw) else raw):
                return self.dynamic(e)
            if is_named(t):
                return t[1 + t.fields.index(e.attr)] if e.attr in t.fields and isinstance(e.ctx, ast.Load) else self.dynamic(e)
            if head(t) == "obj":
                c = self.m.classes[t[1]]
                if e.attr in c.fields:
                    return c.fields[e.attr][1]
                v = c.const(e.attr)
                if v is not None and not any(e.attr in s.consts for s in c.below()[1:]):
                    return self.type_of(v)
                if self.m.soft and c.find(e.attr) is None:
                    return self.dynamic(e)
                self.err("type" if c.find(e.attr) is None and v is None else "unsupported", e, f"{t[1]} has no field '{e.attr}'" if c.find(e.attr) is None else f"method '{e.attr}' can only be called",
                         "declare it in the class body")
                return None
        if self.m.exact and not self.is_module(e.value) and self.plain(self.expr(e.value, ANY)) not in (None,) and self.m.ok(self.plain(self.expr(e.value, ANY)), ANY):
            return self.dynamic(e)
        self.err("unsupported", e, f"attribute '{e.attr}' is not supported yet")

    def dynamic(self, e):
        self.m.calls[id(e)] = "dynamic",
        return ANY

    def generic(self, a, b, e):
        """An operation on objects that is left to Python"""
        if a is None or b is None:
            return None
        for t in (a, b):
            if not self.m.ok(t, ANY):
                self.err("unsupported", e, f"this operation on {show(a)} and {show(b)} is not supported")
                return None
        return self.dynamic(e)

    def method(self, t, name):
        """The compiled method of a class, or None"""
        return self.m.classes[t[1]].find(name) if head(t) == "obj" else None

    def unfit(self, t, name, *args):
        """Is there a method __name__ of t, but not one that compiled code can call with these arguments (None: any)?"""
        c, s = self.m.classes[t[1]], self.method(t, f"__{name}__")
        if not self.m.soft:
            return False
        if s is None:
            return any(f"__{name}__" in b.methods for b in c.mro())
        return len(s.params) != len(args) + 1 or any(a is not None and w is not None and not self.m.ok(a, w) for a, (_, w) in zip(args, s.params[1:])) or self.differs(c, s) and not self.m.usual(c, s)

    def differs(self, c, s):
        """Does a class below c have such a method that cannot be called in the same way?"""
        return bool(self.m.odd(c, s))

    def dunder(self, e, t, name, *args):
        """e means a call of the special method `name` of t"""
        s = self.method(t, f"__{name}__")
        if s is None:
            return None
        self.m.calls[id(e)] = "op", s
        if len(s.params) != len(args) + 1:
            self.err("call", e, f"'{s.name}' takes {len(s.params) - 1} arguments, got {len(args)}")
            return None
        for a, (p, w) in zip(args, s.params[1:]):
            if a is not None and w is not None and not self.m.ok(a, w):
                self.err("type", e, f"parameter '{p}' of '{s.name}' is {show(w)}, got {show(a)}")
        r = self.result(s, e)
        if r is not None and self.replaced(e, self.m.classes[self.plain(t)[1]], s, r) != r:
            self.err("unsupported", e, f"classes below {show(t)} give other results for __{name}__")
        return r

    def result(self, s, e):
        if s.auto:
            self.m.used_ret.setdefault(s.name, s.ret)
        if s.ret == "?":
            self.unresolved.append(e)
            self.m.calls[id(e)] = self.m.calls.get(id(e), ("func", s))
            return None
        return s.ret

    def binop(self, op, a, b, e):
        o = type(op).__name__
        a, b = self.plain(a), self.plain(b)
        self.m.calls.pop(id(e), None)
        if ANY in (a, b) or not (getattr(e, "fp_fits", False) and a == b == INT) and (self.big and {a, b} <= {INT, BOOL} or self.all and self.m.ok(a, ANY) and self.m.ok(b, ANY)):
            return self.generic(a, b, e)
        if head(a) == "obj" and self.unfit(a, DUNDER[type(op)], b) or self.m.soft and head(b) == "obj" and head(a) != "obj":
            return self.generic(a, b, e)
        if head(a) == "obj":
            t = self.dunder(e, a, DUNDER[type(op)], b)
            if t is None and self.method(a, f"__{DUNDER[type(op)]}__") is None:
                self.err("type", e, f"operator {o} is not defined for {show(a)} and {show(b)}")
            return t
        for x, y in ((a, b), (b, a)):
            if head(x) == "array" and (o == "Mult" and y in (INT, BOOL) or o == "Add" and x == y):
                self.dynamic(e)
                return x
        if a not in NUM or b not in NUM:
            text = lambda t: t in (STR, CHAR)
            if o == "Mult":
                for x, y in ((a, b), (b, a)):
                    if y in (INT, BOOL) and (is_list(x) or text(x) or x == BYTES):
                        return wide(x)
            if o == "Add":
                if text(a) and text(b) or a == b == BYTES:
                    return wide(a)
                if is_list(a) and is_list(b):
                    j = self.m.join(a, b)
                    if j:
                        return j
                if is_tuple(a) and is_tuple(b):
                    return a + b[1:]
            if o == "Mod" and text(a) and not is_buf(b):
                return STR
            if is_set(a) and is_set(b) and a[1] == b[1] and o in ("BitAnd", "BitOr", "BitXor", "Sub"):
                return a
            self.err("type", e, f"operator {o} is not defined for {show(a)} and {show(b)}")
            return None
        if o in ("BitAnd", "BitOr", "BitXor", "LShift", "RShift"):
            if FLOAT in (a, b):
                self.err("type", e, f"operator {o} is not defined for {show(a)} and {show(b)}")
                return None
            return BOOL if a == b == BOOL and o.startswith("Bit") else INT
        if o == "MatMult":
            self.err("type", e, "operator @ is not defined for numbers")
            return None
        if o == "Div" or FLOAT in (a, b):
            return FLOAT
        if o == "Pow":
            r = e.right if isinstance(e, ast.BinOp) else e.value
            if not (isinstance(r, ast.Constant) and type(r.value) is int):
                if self.m.exact and not isinstance(r, ast.UnaryOp) or self.not_negative(r):     # (exact: the lowering looks, and leaves 2 ** -1 to Python)
                    return INT
                if self.m.soft:
                    return self.dynamic(e)
                self.err("type", e, "int ** int may be an int or a float; the exponent must be a constant >= 0", "write float(x) ** y for a float result")
                return None
        return INT

    def not_negative(self, e):
        """Can one see that the int e is never below 0?"""
        f = self.not_negative
        if isinstance(e, ast.Constant):
            return type(e.value) in (int, bool) and e.value >= 0
        if isinstance(e, ast.BinOp):
            if isinstance(e.op, ast.BitAnd):
                return f(e.left) or f(e.right)
            if isinstance(e.op, ast.Mod):
                return isinstance(e.right, ast.Constant) and f(e.right)
            return isinstance(e.op, (ast.Add, ast.Mult, ast.FloorDiv, ast.RShift, ast.LShift, ast.BitOr)) and f(e.left) and f(e.right)
        if isinstance(e, ast.IfExp):
            return f(e.body) and f(e.orelse)
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and not e.keywords and self.builtin_(e.func.id):
            return e.func.id in ("len", "abs") or len(e.args) > 1 and (e.func.id == "max" and any(map(f, e.args)) or e.func.id == "min" and all(map(f, e.args)))
        if isinstance(e, ast.Name) and e.id not in {a.arg for a in ast.walk(self.sig.node) if isinstance(a, ast.arg)} and self.builtin_("range"):
            at = [n for n in ast.walk(self.sig.node) if isinstance(n, ast.Name) and n.id == e.id and not isinstance(n.ctx, ast.Load)]
            loops = [n for n in ast.walk(self.sig.node) if isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.target, ast.Name) and n.target.id == e.id]
            return len(at) == len(loops) > 0 and e.id not in self.shared_names() and all(
                isinstance(n.iter, ast.Call) and isinstance(n.iter.func, ast.Name) and n.iter.func.id == "range" and len(n.iter.args) in (1, 2)
                and (len(n.iter.args) == 1 or f(n.iter.args[0])) for n in loops)
        return False

    def shared_names(self):
        return {x for n in ast.walk(self.sig.node) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}

    def e_BinOp(self, e, want):
        want = want if isinstance(e.op, (ast.Mult, ast.Add)) and head(want) in ("list", "any") else None
        a = self.expr(e.left, want)
        b = self.expr(e.right, want if isinstance(e.op, ast.Add) or not is_list(a) else None)
        return a and b and self.binop(e.op, a, b, e)

    def e_UnaryOp(self, e, want):
        if isinstance(e.op, ast.Not):
            self.cond(e.operand)
            return BOOL
        if least(e):
            return INT
        t = self.plain(self.expr(e.operand))
        if t is None:
            return None
        if t == ANY or self.big and t in (INT, BOOL) and not isinstance(e.operand, ast.Constant):
            return self.dynamic(e)
        if self.method(t, f"__{DUNDER[type(e.op)]}__"):
            return self.dunder(e, t, DUNDER[type(e.op)])
        if t not in NUM or isinstance(e.op, ast.Invert) and t == FLOAT:
            self.err("type", e, f"unary {type(e.op).__name__} is not defined for {show(t)}")
            return None
        return INT if t == BOOL else t

    def e_BoolOp(self, e, want):
        both, old, vs = isinstance(e.op, ast.And), self.facts, []
        for k, v in enumerate(e.values):
            if k < len(e.values) - 1:
                saved = list(self.m.diags)
                r = self.cond(v)[0 if both else 1] if not isinstance(v, (ast.Name, ast.BoolOp)) or is_opt(self.vars.get(getattr(v, "id", None))) else {}
                self.m.diags[:] = saved
            t = self.expr(v, want)
            if not both and k < len(e.values) - 1 and is_opt(t):     # `x or y` gives x only if it is not None
                t = t[1]
            vs.append((v, t))
            self.facts = {**self.facts, **r}
        self.facts = old
        return self.same(vs, e, "and/or", want)

    def same(self, items, e, what, want=None):
        ts = [t for _, t in items]
        if None in ts:
            return None
        r = ts[0]
        for t in ts[1:]:
            r = r and self.m.join(r, t)
        if r == ANY:
            for n, t in items:
                if open_(t):                         # `x or []`
                    self.refine(n, closed(t))
                    self.expr(n, ANY)
        if r is None and (want == ANY or self.m.soft and want is None and {self.plain(t) for t in ts} <= {INT, BOOL, FLOAT, STR, CHAR}) and all(self.m.ok(t, ANY) for t in ts):
            return ANY
        if r is None:
            self.err("type", e, f"the parts of this {what} have different types: {', '.join(sorted(set(map(show, ts))))}")
        return r

    def e_IfExp(self, e, want):
        yes, no = self.cond(e.test)
        a, b = self.under(yes, [], lambda: self.expr(e.body, want)), self.under(no, [], lambda: self.expr(e.orelse, want))
        if want == FLOAT and {a, b} <= {INT, FLOAT}:
            return FLOAT
        if self.apart(a, b):
            for how, x in ((yes, e.body), (no, e.orelse)):
                self.fits(self.under(how, [], lambda: self.expr(x, ANY)), ANY, x)
            return ANY
        return self.same([(e.body, a), (e.orelse, b)], e, "conditional expression", want)

    def unlike(self, a, b):
        """Containers of different types, which only Python can compare"""
        kinds = ("list", "dict", "set", "frozenset", "tuple", "array")
        return self.m.soft and head(a) in kinds and head(b) in kinds and not open_(a) and not open_(b) and not self.comparable(a, b, False) and all(self.m.ok(t, ANY) or native_storage(t) for t in (a, b))

    def comparable(self, a, b, order):
        a, b = self.plain(a), self.plain(b)
        text = lambda t: t in (STR, CHAR)
        if ANY in (a, b):
            return self.m.ok(a, ANY) and self.m.ok(b, ANY)
        if a in NUM and b in NUM or text(a) and text(b) or a == b == BYTES:
            return True
        if is_tuple(a) and is_tuple(b):
            return len(a) == len(b) and all(self.comparable(x, y, order) for x, y in zip(a[1:], b[1:]))
        if head(a) == "obj":
            return not order and head(b) == "obj"
        if is_list(a) and is_list(b):
            return a == b or open_(a) or open_(b)
        return is_set(a) and is_set(b) and a[1] == b[1] or a == b and not order and head(a) == "dict"

    def e_Compare(self, e, want):
        es = [e.left, *e.comparators]
        ts = []
        self.m.calls.pop(id(e), None)
        for k, x in enumerate(es):                   # x in (1, 2, 3): the display is not made
            shown = k and isinstance(e.ops[k - 1], (ast.In, ast.NotIn)) and isinstance(x, (ast.Tuple, ast.List, ast.Set))
            if shown and not any(isinstance(y, ast.Starred) for y in x.elts):
                self.m.types[id(x)] = t = ("tuple", *(self.expr(y) for y in x.elts))
                ts.append(None if None in t else t)
            else:
                ts.append(self.expr(x))
        many = len(e.ops) > 1
        how = [None] * len(e.ops)                    # in a chain, for each part: a method of a class that is compiled, "dynamic" (Python's), or None
        for k, (op, a, b) in enumerate(zip(e.ops, ts, ts[1:])):
            if a is None or b is None:
                continue
            if isinstance(op, (ast.Is, ast.IsNot)):
                if NONE not in (a, b) and not apart(a, b) and not (is_ref(self.plain(a)) and is_ref(self.plain(b)) and (self.m.exact or self.plain(a) not in (STR, BYTES))):
                    if ANY in (a, b) and all(self.plain(t) == ANY or is_ref(self.plain(t)) or t in (BOOL, STR) for t in (a, b)):
                        continue
                    self.err("unsupported", e, f"'is' between {show(a)} and {show(b)} is not supported", "use ==")
            elif isinstance(op, (ast.In, ast.NotIn)):
                b = self.plain(b)
                x = b[1] if head(b) in ("list", "dict", "set", "frozenset") else STR if b in (STR, CHAR) else INT if b == BYTES else None
                if b == ANY:
                    if not self.m.ok(a, ANY):
                        self.err("type", e, f"cannot look for {show(a)} in {show(b)}")
                elif self.method(b, "__contains__"):
                    self.dunder(e, b, "contains", a)
                    how[k] = self.m.calls.pop(id(e), (0, None))[1] if many else None
                elif is_tuple(b):
                    if not all(self.comparable(a, y, False) or NONE in (a, y) for y in b[1:]):
                        self.err("type", e, f"cannot look for {show(a)} in {show(b)}")
                elif x is None or x != "?" and not self.m.ok(a, x) and not (b == BYTES and a == BYTES):
                    self.err("type", e, f"cannot look for {show(a)} in {show(b)}")
            elif self.m.exact and not isinstance(op, (ast.Eq, ast.NotEq)) and (NONE in (a, b) or is_opt(a) or is_opt(b)) and self.m.ok(a, ANY) and self.m.ok(b, ANY):
                self.dynamic(e)                      # Python says what is wrong with None, when it gets there
                if not many:
                    return ANY
                how[k] = self.m.calls.pop(id(e), (None,))[0]
            elif ANY in (self.plain(a), self.plain(b)) and not (NONE in (a, b) and isinstance(op, (ast.Eq, ast.NotEq))) or self.unlike(a, b) and isinstance(op, (ast.Eq, ast.NotEq)):
                self.dynamic(e) if self.unlike(a, b) else self.generic(a, b, e)        # (== of containers keeps neither of them)
                if not many:
                    return ANY
                how[k] = self.m.calls.pop(id(e), (None,))[0]
            else:
                name = DUNDER[type(op)]
                s = self.method(self.plain(a), f"__{name}__") or name == "ne" and self.method(self.plain(a), "__eq__")
                if s and not is_opt(a) and b != NONE:
                    self.dunder(e, a, s.node.name.strip("_"), b)
                    how[k] = self.m.calls.pop(id(e), (0, None))[1] if many else None
                    if s.ret not in (BOOL, "?"):
                        self.err("unsupported", e, f"'{s.name}' must return bool")
                elif name in ("eq", "ne") and NONE in (a, b) and not s and ANY not in (a, b):          # (with an __eq__ of its own: only `is None`)
                    pass
                elif not self.comparable(a, b, name not in ("eq", "ne")):
                    self.err("unsupported" if is_buf(a) or is_buf(b) else "type", e, f"cannot compare {show(a)} and {show(b)}")
        if any(how):
            self.m.calls[id(e)] = "chain", *how
        return ANY if "dynamic" in how else BOOL

    # ---- containers
    def items(self, e, es, w, what):
        """The common type of the items es of a display; w: what is wanted, if known"""
        w = ANY if self.big and w is None else w
        ts = [self.expr(x, w) for x in es]
        if w is not None:
            for x, t in zip(es, ts):
                self.fits(t, w, x, f"{what} items must be")
            return w
        if None in ts:
            return None
        if self.apart(*ts) or self.m.exact and set(ts) == {NONE}:
            for x in es:
                self.fits(self.expr(x, ANY), ANY, x, f"{what} items must be")
            return ANY
        t = self.same(list(zip(es, ts)), e, what)
        if is_buf(t):
            self.err("unsupported", e, f"a {what} cannot hold buffers yet")
            return None
        if t == NONE:
            self.err("unknown-type", e, f"the item type of this {what} is not known", "declare it: xs: list[T | None] = ...")
            return None
        return wide(t) if t else None

    def e_List(self, e, want):
        want = self.plain(want)
        want = ("list", ANY) if want == ANY else want
        w = want[1] if is_list(want) and want[1] != "?" else None
        if any(isinstance(x, ast.Starred) for x in e.elts):
            ts = [self.item(x.value) if isinstance(x, ast.Starred) else self.expr(x, w) for x in e.elts]
            if w is not None:
                for x, t in zip(e.elts, ts):
                    self.fits(t, w, x, "list items must be")
                return want
            t = self.same(list(zip(e.elts, ts)), e, "list")
            return t and ("list", wide(t))
        if not e.elts:
            return want if w else ("list", ANY if self.big else "?")
        t = self.items(e, e.elts, w, "list")
        return want if w else t and ("list", t)

    def e_Set(self, e, want):
        if any(isinstance(x, ast.Starred) for x in e.elts):
            self.err("unsupported", e, "* in a set is not supported yet")
            return None
        w = want[1] if head(want) == "set" and want[1] != "?" else None
        t = self.items(e, e.elts, w, "set")
        return t and self.hashable(("set", t), e)

    def e_Dict(self, e, want):
        want = self.plain(want)
        want = ("dict", ANY, ANY) if want == ANY else want
        k, v = want[1:] if head(want) == "dict" and not open_(want) else (None, None)
        if None in e.keys:
            self.err("unsupported", e, "** in a dict is not supported yet")
            return None
        if not e.keys:
            return want if k else ("dict", ANY, ANY) if self.big else ("dict", "?", "?")
        a, b = self.items(e, e.keys, k, "dict"), self.items(e, e.values, v, "dict")
        return a and b and self.hashable(("dict", a, b), e)

    def bad_keys(self, t):
        """A dict or set in the type t whose keys are no good"""
        if not isinstance(t, tuple) or t[0] not in ("list", "dict", "set", "frozenset", "opt", "tuple"):
            return None
        if t[0] in ("dict", "set", "frozenset") and self.has_object(t[1]) and self.m.quiet(t[1]) is None:
            return t
        return next(filter(None, map(self.bad_keys, t[1:])), None)

    def has_object(self, t):
        return head(t) == "obj" or isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset", "opt", "tuple") and any(map(self.has_object, t[1:]))

    def hashable(self, t, e):
        def good(k):
            return k in (INT, FLOAT, BOOL, STR, BYTES, "?") or is_tuple(k) and all(map(good, k[1:])) or is_opt(k) and good(k[1]) or k == ANY or head(k) == "frozenset" and (k[1] == ANY or good(k[1])) or head(k) == "obj" and self.m.quiet(k) is not None
        if not good(t[1]):
            self.err("type", e, f"{show(t[1])} cannot be a key", "" if not self.has_object(t[1]) else "its __eq__ and __hash__ may do more than compare fields, or the fields change later, so that Python has to call them")
            return None
        return t

    def e_Tuple(self, e, want):
        want = self.plain(want)
        ws = want[1:] if is_tuple(want) and len(want) == len(e.elts) + 1 else [ANY if want == ANY else None] * len(e.elts)
        if any(isinstance(x, ast.Starred) for x in e.elts):
            out = []
            for x in e.elts:
                t = self.expr(x.value) if isinstance(x, ast.Starred) else self.expr(x)
                if t is None:
                    return None
                if isinstance(x, ast.Starred) and not is_tuple(t):
                    out = None
                    break
                out += t[1:] if isinstance(x, ast.Starred) else [t]
            if out is not None and not any(map(is_buf, out)):
                return ("tuple", *out)
            for x in e.elts:                         # of a length that only the running program knows
                self.fits(self.item(x.value) if isinstance(x, ast.Starred) else self.expr(x, ANY), ANY, x)
            return self.dynamic(e)
        ts = [self.expr(x, w) for x, w in zip(e.elts, ws)]
        if any(map(is_buf, ts)):
            self.err("unsupported", e, "a tuple cannot hold buffers yet")
            return None
        return None if None in ts else ("tuple", *ts)

    def comprehension(self, e, *elts, wants=(None, None)):
        """Types of the expressions `elts`, evaluated for every item of the generators of e"""
        saved = dict(self.vars), set(self.assigned), self.facts
        names = set()
        for g in e.generators:
            if g.is_async:
                self.err("unsupported", e, "asynchronous comprehensions are not supported")
            t = self.item(g.iter)
            mine = stores([g.target])                # their own scope: visible only in here
            names |= mine
            for x in mine:
                self.vars.pop(x, None)
            self.declared -= mine
            self.assigned |= mine
            self.facts = {x: u for x, u in self.facts.items() if x not in mine}
            self.target(g.target, t, g.iter)
            if t is None:
                for x in mine:
                    self.vars.setdefault(x, None)
            self.m.types[id(g.target)] = t
            for c in g.ifs:
                yes, _ = self.cond(c)
                self.facts = {**self.facts, **yes}
        r = [self.expr(x, w) for x, w in zip(elts, wants)]
        learnt = {x: t for x, t in self.vars.items() if x not in names}
        self.vars, self.assigned, self.facts = {**learnt, **{x: t for x, t in saved[0].items() if x in names}}, saved[1], saved[2]
        self.declared |= {p for p, _ in self.sig.params} | {n.target.id for n in ast.walk(self.sig.node) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}
        return r[0] if len(r) == 1 else r

    def e_ListComp(self, e, want):
        want = self.plain(want)
        want = ("list" if isinstance(e, ast.ListComp) else "set", ANY) if want == ANY else want
        w = want[1] if head(want) in ("list", "set") and want[1] != "?" else None
        r = self.comprehension(e, e.elt, wants=(w,))
        if w is not None:
            self.fits(r, w, e.elt, "list items must be")
            r = w
        if is_buf(r):
            self.err("unsupported", e, "a list cannot hold buffers yet")
            return None
        return r and ("list" if isinstance(e, ast.ListComp) else "set", wide(r))

    def e_SetComp(self, e, want):
        t = self.e_ListComp(e, want)
        return t and self.hashable(t, e)

    def e_DictComp(self, e, want):
        want = self.plain(want)
        want = ("dict", ANY, ANY) if want == ANY else want
        w = want[1:] if head(want) == "dict" and not open_(want) else (None, None)
        k, v = self.comprehension(e, e.key, e.value, wants=w)
        if w[0]:
            self.fits(k, w[0], e.key, "dict keys must be")
            self.fits(v, w[1], e.value, "dict values must be")
            return want
        return k and v and self.hashable(("dict", wide(k), wide(v)), e)

    def e_GeneratorExp(self, e, want):
        self.err("unsupported", e, "a generator is only supported as the argument of sum, any, all, min, max, list, set, tuple, sorted, dict, join or in a loop")

    def e_JoinedStr(self, e, want):
        for v in e.values:
            if isinstance(v, ast.FormattedValue):
                if is_buf(self.expr(v.value)):
                    self.err("unsupported", v, "a buffer has no text")
                if v.format_spec:
                    self.expr(v.format_spec)
        return STR

    def each(self, x):
        """T for a variable x that was declared as tuple[T, ...]: its items are tested when they are looked at"""
        if self.each_ is None:
            self.each_ = {}
            d = self.sig.node
            for x_, a in [(n.arg, n.annotation) for n in ast.walk(d.args) if isinstance(n, ast.arg)] + [(n.target.id, n.annotation) for n in ast.walk(d) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]:
                if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id in ("tuple", "Tuple") and isinstance(a.slice, ast.Tuple) and len(a.slice.elts) == 2 \
                        and isinstance(a.slice.elts[1], ast.Constant) and a.slice.elts[1].value is ...:
                    t = self.m.ann(a.slice.elts[0])
                    if t in (INT, FLOAT, BOOL, STR) or head(t) == "obj":
                        self.each_[x_] = t
        return self.each_.get(x)

    def e_Subscript(self, e, want):
        s = self.shape_of(e.value)
        if s:
            k = e.slice.value if isinstance(e.slice, ast.Constant) else None
            if type(k) is not int or not 0 <= k < s[2]:
                self.err("type", e, f"the index of this shape must be a constant from 0 to {s[2] - 1}")
            return INT
        b = self.plain(self.expr(e.value))
        if b == ANY and isinstance(e.value, ast.Name) and isinstance(e.ctx, ast.Load) and not isinstance(e.slice, ast.Slice) and self.each(e.value.id):
            if self.plain(self.expr(e.slice)) in (INT, BOOL):
                self.m.calls[id(e)] = "each", self.each(e.value.id)
                return self.each(e.value.id)
            self.m.calls.pop(id(e), None)
        if is_buf(b):
            idx = e.slice.elts if isinstance(e.slice, ast.Tuple) else [e.slice]
            if b[2] == 1 and isinstance(e.slice, ast.Slice) and isinstance(e.ctx, ast.Load):
                if e.slice.step is not None:
                    self.err("unsupported", e, "slices with a step are not supported yet")
                for x in (e.slice.lower, e.slice.upper):
                    if x is not None:
                        self.fits(self.expr(x), INT, x, "a slice bound must be")
                return b
            if len(idx) != b[2] or any(isinstance(x, (ast.Slice, ast.Starred)) for x in idx):
                self.err("unsupported", e, f"{show(b)} needs {b[2]} ind{'ex' if b[2] == 1 else 'ices'} here")
                return None
            for x in idx:
                self.fits(self.expr(x), INT, x, "an index must be")
            return ELEM[b[1]][0]
        name = "getitem" if isinstance(e.ctx, ast.Load) else "setitem"
        odd = head(b) == "obj" and self.unfit(b, name, None if isinstance(e.slice, ast.Slice) else self.expr(e.slice), *[None] * (name == "setitem"))
        if self.m.calls.get(id(e)) == ("dynamic",):
            self.m.calls.pop(id(e))
        if self.big and not odd and not isinstance(e.slice, ast.Slice) and b is not None and self.m.ok(b, ANY) and self.plain(self.expr(e.slice)) == ANY:
            odd = True                               # (the index may be of any size)
        if odd:
            self.dynamic(e)
        if b == ANY or odd:
            for x in (e.slice.lower, e.slice.upper, e.slice.step) if isinstance(e.slice, ast.Slice) else [e.slice]:
                if x is not None:
                    self.fits(self.expr(x, ANY), ANY, x, "the index must be")
            return ANY
        if isinstance(e.slice, ast.Slice):
            for x in (e.slice.lower, e.slice.upper, e.slice.step):
                if x is not None and not (isinstance(x, ast.Constant) and x.value is None):
                    self.fits(self.expr(x), INT, x, "a slice bound must be")
            if b is None:
                return None
            if head(b) == "array":
                self.dynamic(e)
                return b if isinstance(e.ctx, ast.Load) else ANY
            if is_tuple(b):
                k = [None if x is None else self.const_int(x) for x in (e.slice.lower, e.slice.upper, e.slice.step)]
                if all(x is None or y is not None for x, y in zip((e.slice.lower, e.slice.upper, e.slice.step), k)) and k[2] != 0:
                    return ("tuple", *b[1:][slice(*k)])
                if self.m.exact and isinstance(e.ctx, ast.Load) and self.m.ok(b, ANY):
                    return self.dynamic(e)           # (how many items that gives is not known)
            if not is_list(b) and b not in (STR, CHAR, BYTES):
                self.err("type", e, f"{show(b)} cannot be sliced here")
                return None
            return wide(b)
        if is_tuple(b):
            k = self.const_int(e.slice)
            self.expr(e.slice)
            if k is not None and -(len(b) - 1) <= k < len(b) - 1:
                return b[1:][k]
            if len(b) > 1 and len(set(b[1:])) == 1 and k is None:
                self.fits(self.m.types[id(e.slice)], INT, e.slice, "a tuple index must be")
                return b[1]
            if self.all and k is None and self.m.ok(b, ANY):
                self.fits(self.expr(e.slice, ANY), ANY, e.slice)
                return self.dynamic(e)
            self.err("type", e, f"the index of {show(b)} must be a constant in its range" if k is None else "tuple index out of range")
            return None
        if self.method(b, "__getitem__") or self.method(b, "__setitem__"):
            i = self.expr(e.slice)
            if isinstance(e.ctx, ast.Store):
                s = self.method(b, "__setitem__")
                if s is None or len(s.params) != 3:
                    self.err("type", e, f"items of {show(b)} cannot be assigned")
                    return None
                self.fits(i, s.params[1][1], e.slice, "the index must be")
                self.replaced(e, self.m.classes[b[1]], s, NONE)
                self.m.calls[id(e)] = "op", s
                return s.params[2][1]
            if self.method(b, "__getitem__") is None:
                self.err("type", e, f"{show(b)} cannot be indexed")
            return self.dunder(e, b, "getitem", i)
        i = self.expr(e.slice, b[1] if head(b) == "dict" else None)
        if head(b) == "dict":
            if open_(b):
                return None
            self.fits(i, b[1], e.slice, "a key must be")
            return b[2]
        self.fits(i, INT, e.slice, "a list index must be" if is_list(b) else "an index must be")
        if b in (STR, CHAR) and isinstance(e.ctx, ast.Load):
            return CHAR
        if b == BYTES and isinstance(e.ctx, ast.Load):
            return INT
        if head(b) == "array":
            return ELEM[ARRAY[b[1]]][0]
        if b is not None and not is_list(b):
            self.err("type", e, f"{show(b)} cannot be indexed")
            return None
        return b and (None if b[1] == "?" else b[1])

    def const_int(self, e):
        v = self.m.literal(e)
        return v if type(v) is int else None

    # ---- calls
    def e_Call(self, e, want):
        f = e.func
        if getattr(e, "fp_made", False):             # see defaults.py
            for a in e.args[:-1]:
                self.expr(a, ANY)
            self.m.calls[id(e)] = "made", None
            return ANY if self.expr(e.args[-1]) else None
        if any(isinstance(a, ast.Starred) for a in e.args) or any(k.arg is None for k in e.keywords):
            return self.spread(e, want)
        if isinstance(f, ast.Name) and "'" in f.id and f.id in getattr(self.sig.node, "fp_helpers", ()):       # see inner.py
            for a in e.args:
                self.fits(self.expr(a, ANY), ANY, a, "a variable of an inner function must be")
            self.m.calls[id(e)] = "helper", f.id
            return ANY
        if isinstance(f, ast.Attribute):
            if self.is_module(f.value):
                return self.mathcall(e, f.attr)
            if isinstance(f.value, ast.Name) and f.value.id in self.m.ext and f.value.id not in self.assigned:
                return self.extern(e, self.m.ext[f.value.id], f.attr, (f.value.id, f.attr))
            if isinstance(f.value, ast.Call) and isinstance(f.value.func, ast.Name) and f.value.func.id == "super" and is_super(f.value, self.sig) and self.builtin_("super"):
                if self.sig.cls.base is None:
                    if f.attr == "__init__" and not e.args:
                        self.m.calls[id(e)] = "nothing",
                        return NONE
                    self.err("type", e, f"'{self.sig.cls.name}' has no native base class")
                    return None
                return self.of_class(e, self.sig.cls.base, f.attr, True)
            if isinstance(f.value, ast.Name) and f.value.id in self.m.classes and f.value.id not in self.assigned:
                c = self.m.classes[f.value.id]
                s = c.find(f.attr)
                if self.m.soft and (s is None and f.attr != "__init__" or s and s.bound and s.cls is not c):
                    self.expr(f.value, ANY)
                    return self.python(e)
                return self.of_class(e, c, f.attr, False)
            t = self.plain(self.expr(f.value))
            if t is None:
                return None
            if is_named(t):
                return self.python(e)
            if t == ANY or head(t) == "array":
                return self.python(e, NONE if t != ANY and f.attr in ("append", "extend", "insert", "remove", "reverse", "byteswap", "clear", "frombytes", "fromlist") else ANY)
            if head(t) == "obj":
                c = self.m.classes[t[1]]
                s = c.find(f.attr)
                if s is None:
                    known = any(f.attr in x.methods for x in c.mro())
                    if self.m.soft:
                        return self.python(e)
                    self.err("unsupported" if known else "type", e, f"method '{f.attr}' of {t[1]} is not compiled" if known else f"{t[1]} has no method '{f.attr}'")
                    return None
                if self.m.soft and (self.differs(c, s) or s.bound):              # (the object may be of a class below, also one of Python)
                    return self.python(e)
                return self.replaced(e, c, s, self.bind_args(e, s, 0 if s.static else 1, virtual=True))
            return self.builtin_method(e, t, f.attr, want)
        if isinstance(f, ast.Name) and f.id in self.assigned and head(self.vars.get(f.id)) == "fn":
            t = self.vars[f.id]
            if e.keywords or len(e.args) != len(t[1]):
                self.err("call", e, f"'{f.id}' takes {len(t[1])} arguments")
                return None
            for a, w in zip(e.args, t[1]):
                self.fits(self.expr(a, w), w, a, "the argument is")
            self.m.calls[id(e)] = "value", t, *(s for s in self.m.funcs.values() if self.alike(s, t))
            return t[2]
        if not isinstance(f, ast.Name) or f.id in self.assigned:
            t = self.expr(f)
            if t == ANY:
                return self.python(e)
            if head(t) == "obj" and self.method(t, "__call__"):
                e.func = ast.copy_location(ast.Attribute(f, "__call__", ast.Load()), f)
                return self.expr(e, want)
            if self.m.exact and t is not None and self.m.ok(t, ANY) and not is_sub(t):
                self.expr(f, ANY)
                return self.python(e)
            self.err("unsupported", e, "only named functions can be called")
            return None
        name = f.id
        if name in self.m.funcs:
            return self.bind_args(e, self.m.funcs[name], 0)
        if name in self.m.classes:
            return self.construct(e, self.m.classes[name])
        if name in self.m.tupled:
            return tuples.construct(self, e, name)
        if name in self.m.mathfn:
            return self.mathcall(e, self.m.mathfn[name])
        if name in self.m.extfn:
            return self.extern(e, *self.m.extfn[name], (name,))
        if name == "str" and len(e.args) == 1 and not e.keywords and isinstance(a := e.args[0], ast.Call) and ast.unparse(a.func) == "type" and len(a.args) == 1 and not a.keywords and self.builtin_("str") and self.builtin_("type"):
            t = self.expr(a.args[0])
            if t is None or is_buf(t) or open_(t):
                return None
            self.m.calls[id(e)] = "strtype", a.args[0]
            return STR
        if name in BUILTINS and self.builtin_(name) and name != "super":
            return self.or_python(e, lambda: self.builtin(e, name, want), name)
        if name in self.m.subs:
            self.m.watched.add(name)
            t = want[1] if is_opt(want) else want
            t = t if is_sub(t) and t[1] == name else ("sub", name, ANY)
            if not e.args and not e.keywords:
                self.m.calls[id(e)] = "list_sub", t
                return t
            self.expr(f, ANY)
            return self.python(e, t)
        if name in FRAMED and len(e.args) >= FRAMED[name] and self.m.exact and self.free(name) and name not in self.m.top:
            self.m.watched.add(name)
            self.m.calls[id(f)] = "object", "builtin"
            self.m.types[id(f)] = ANY
            return self.python(e, ANY, name)
        if self.outer(name):
            self.expr(f)
            return self.python(e, RESULTS.get(name, ANY) if self.outer(name) == "builtin" else ANY, name if self.outer(name) == "builtin" else None)
        self.err("unsupported" if hasattr(__import__("builtins"), name) else "undefined", e, f"'{name}' is not a function that can be called here")

    def or_python(self, e, run, name):
        """A call of a builtin function; Python's own, if it is used in a way that has nothing better here"""
        k = len(self.m.diags)
        r = run()
        new = self.m.diags[k:]
        if r is not None or not self.m.soft or not new or any(d.line != e.lineno or d.col != e.col_offset for d in new) or not isinstance(e.func, ast.Name) or name in UNSAFE:
            return r
        del self.m.diags[k:]
        self.expr(e.func, ANY)
        t = RESULTS.get(name, ANY)
        r = self.python(e, t if t in (BOOL, INT) and name in ("len", "ord", "hash", "id", "hasattr", "callable", "isinstance") else ANY)
        if r is None:
            del self.m.diags[k:]
            self.m.diags += new
        return r

    def python(self, e, ret=ANY, builtin=None):
        """A call that is left to Python, of an object or of a method (e.func.value is an object, or can be one).  builtin: the name of the function, if it is known"""
        good = True
        if self.big and builtin not in CERTAIN:
            ret = ANY
        for a in [*e.args, *(k.value for k in e.keywords)]:
            x = a.value if isinstance(a, ast.Starred) else a
            if isinstance(x, ast.GeneratorExp) and (builtin in EATS or self.m.exact and builtin is None and isinstance(e.func, ast.Attribute) and e.func.attr == "join" and len(e.args) == 1 and not e.keywords
                                                    and self.plain(self.m.types.get(id(e.func.value))) in (ANY, BYTES)):
                t = self.comprehension(x, x.elt, wants=(ANY if self.all else None,))
                t = t and ("list", ANY if self.all and self.m.ok(t, ANY) else wide(t))
                self.m.types[id(x)] = t
            else:
                t = self.expr(x, None if isinstance(a, ast.Starred) else builtin == "array" and numbers(x, self.expr) or ANY)
            if open_(t) and t is not None:
                self.refine(x, ("list", ANY) if head(t) == "list" else ("dict", ANY, ANY) if head(t) == "dict" else None)
                good = False
            elif t is None:
                good = False
            elif not self.m.ok(t, ANY) and (builtin not in SHOWS or is_buf(t)):
                self.err("unsupported", a, f"{show(t)} cannot be passed to it")
                good = False
        if not good:
            return None
        if ret == ANY and self.m.sure and not self.big and isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute):
            ts = {s.ret for _, s in self.m.guess(e)}
            if len(ts) == 1 and self.m.ok(next(iter(ts)), ANY):
                ret = ts.pop()
        self.m.calls[id(e)] = "python", ret
        return ret

    def spread(self, e, want):
        """A call with * or **.  Tuples whose length is known are written out if the function is compiled; else the call is Python's."""
        f = e.func
        if e.keywords and [k.arg for k in e.keywords].count(None) == 1 and not any(isinstance(a, ast.Starred) for a in e.args):
            t = self.forward(e, next(k.value for k in e.keywords if k.arg is None), want)
            if t is not None:
                return t[0]
        args = []
        for a in e.args:
            t = self.plain(self.expr(a.value)) if isinstance(a, ast.Starred) else None
            if t is not None and is_tuple(t) and len(t) > 1:
                args += [ast.copy_location(Item(a.value, k, t), a.value) for k in range(len(t) - 1)]
            else:
                args.append(a)
        if not any(isinstance(a, ast.Starred) for a in args) and all(k.arg for k in e.keywords) and isinstance(f, (ast.Name, ast.Attribute)):
            new = self.m.spread.setdefault(id(e), ast.copy_location(ast.Call(f, args, e.keywords), e))
            for a, b in zip(new.args, args):         # (the same nodes in every round)
                if isinstance(a, Item):
                    a.t = b.t
            t = self.expr(new, want, True)
            self.m.calls[id(e)] = "spread", new
            return t
        if isinstance(f, ast.Name):
            c, r = f.id in self.m.classes and f.id not in self.assigned, self.m.funcs[f.id].ret if f.id in self.m.funcs and f.id not in self.assigned else ANY
            t = self.expr(f, ANY)
            return t and self.python(e, ("obj", f.id) if c else ANY if r in (None, "?", NONE) or not self.m.ok(ANY, r) else r, f.id if f.id not in self.m.top and self.free(f.id) else None)
        if isinstance(f, ast.Attribute) and not self.is_module(f.value):
            t = self.plain(self.expr(f.value, ANY))
            if t is None:
                return None
            if self.m.ok(t, ANY):
                return self.python(e)
        if self.m.exact and not isinstance(f, ast.Attribute):
            t = self.expr(f, ANY)
            if t is None or self.m.ok(t, ANY):
                return t and self.python(e)
        self.err("unsupported", e, "* and ** in this call are not supported yet")

    def forward(self, e, d, want):
        """f(..., **more) with the `more` of this function, as it came: a copy of it is what f gets.  -> (type,) or None: do it in another way"""
        me, f = self.sig, e.func
        if not isinstance(d, ast.Name) or d.id != me.more:
            return None
        c = s = None
        if isinstance(f, ast.Name) and f.id not in self.assigned:
            c = self.m.classes.get(f.id)
            s = self.m.funcs.get(f.id)
            if c:
                b = next((b for b in c.mro() if "__init__" in b.methods or b.auto_init), None)
                s = b and b.methods.get("__init__")
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in self.m.classes and f.value.id not in self.assigned:
            s = self.m.classes[f.value.id].find(f.attr)
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Call) and isinstance(f.value.func, ast.Name) and f.value.func.id == "super" and is_super(f.value, me) and me.cls.base:
            s = me.cls.base.find(f.attr)
        if s is None or not s.more:
            return None
        mine = {p for p, _ in me.params}
        named = {p for p, _ in s.params} - {s.rest, s.more}
        if not named <= mine or any(k.arg and k.arg not in named for k in e.keywords):
            return None                              # what is in there may be the value of a parameter
        good = 0                                     # nothing may be put into it here
        for n in ast.walk(me.node):
            good += isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == d.id and n.attr in ("get", "items", "keys", "values", "copy")
            good += isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == d.id and isinstance(n.ctx, ast.Load)
            good += isinstance(n, ast.Compare) and any(isinstance(x, ast.Name) and x.id == d.id and isinstance(o, (ast.In, ast.NotIn)) for o, x in zip(n.ops, n.comparators))
            good += isinstance(n, ast.keyword) and n.arg is None and isinstance(n.value, ast.Name) and n.value.id == d.id
        if good != sum(isinstance(n, ast.Name) and n.id == d.id for n in ast.walk(me.node)):
            return None
        new = self.m.spread.get((id(e), 3))
        if new is None:
            at = lambda x: ast.copy_location(x, d)
            new = self.m.spread[id(e), 3] = ast.copy_location(ast.Call(f, e.args, [k for k in e.keywords if k.arg]), e)
            new.forward = at(ast.Call(at(ast.Attribute(d, "copy", ast.Load())), [], []))
        t = self.expr(new, want, True)
        self.m.calls[id(e)] = "spread", new
        return t,

    def e_Item(self, e, want):
        return e.t[1 + e.k]

    def heap(self, e, name, ref):
        """A function of heapq on a list that is compiled, or None.  What goes in is appended to it, and what comes out is taken from its end."""
        how = HEAP[name.removesuffix("_max")]
        if e.keywords or len(e.args) != 2 - how % 2 or any(isinstance(a, ast.Starred) for a in e.args):
            return None
        if self.m.values is not None:
            import _heapq
            f = getattr(_heapq, name, None)
            if f is None or getattr(sys.modules["heapq"], name, None) is not f:
                return None
        k, l = len(self.m.diags), e.args[0]
        t = self.expr(l)
        if not is_list(t) or is_sub(t) or head(t) != "list":
            return None
        put = None
        if len(e.args) == 2:
            put = e.fp_put = getattr(e, "fp_put", None) or ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(l, "append", ast.Load()), e), e.args[1:], []), e)
            if self.builtin_method(put, t, "append", None) is None:
                return ()
            t = self.expr(l)
        if open_(t):
            self.unresolved.append(l) if isinstance(l, ast.Name) else self.err("unsupported", e, "the type of the heap is not known")
            return ()
        if not (t[1] in (INT, FLOAT, BOOL, STR, BYTES) or is_tuple(t[1])):
            del self.m.diags[k:]
            return None
        if len(ref) == 2:
            self.m.outside.add(("heapq", name))
        ret = NONE if how in (0, 3) else t[1]
        self.m.calls[id(e)] = "heap", how + 8 * name.endswith("_max"), put, ret
        return ret

    def extern(self, e, module, name, ref):
        ret = EXTERN[module].get(name)
        if module == "heapq" and ret:
            r = self.heap(e, name, ref)
            if r is not None:
                return r or None
            ret = None
        if ret == "array":
            c = e.args[0].value if e.args and isinstance(e.args[0], ast.Constant) else None
            if c in ARRAY and len(e.args) < 3 and not e.keywords:
                if self.python(e, ("array", c), "array") is None:
                    return None
                self.m.calls[id(e)] = "array", c
                return "array", c
            ret = None
        if (ret is None or e.keywords) and self.outer(ref[0]):
            self.expr(e.func.value if len(ref) == 2 else e.func)
            return self.python(e)
        ts = [self.expr(a) for a in e.args]
        if ret is None or e.keywords:
            self.err("unsupported", e, f"{module}.{name}{' with keyword arguments' if ret else ''} is not supported yet")
            return None
        if any(map(is_buf, ts)) or None in ts:
            return None if None in ts else self.err("unsupported", e, "a buffer cannot be passed to it")
        if ret == "item":
            t = self.plain(ts[0]) if len(ts) == 1 else None
            if not is_list(t) or open_(t):
                self.err("unsupported", e, f"{module}.{name} is only supported for a list")
                return None
            ret = t[1]
        self.m.calls[id(e)] = "extern", ref, ret
        return ret

    def replaced(self, e, c, s, r):
        """r: the result type of calling the method s of an object of class c.  -> the type if classes below replace the method; they must fit"""
        odd = self.m.odd(c, s) if self.m.usual(c, s) else ()
        for b in c.below():
            if b in odd:
                continue
            if s.node.name not in b.methods or b.methods[s.node.name] is s:
                continue
            o = b.methods[s.node.name]
            if o is None:
                self.err("unsupported", e, f"method '{s.node.name}' of {b.name} is not compiled")
                return None
            self.result(o, e)
            if [t for _, t in o.params[1 - o.static:]] != [t for _, t in s.params[1 - s.static:]] or o.default != s.default or o.static != s.static \
                    or [p for p, _ in o.params[1:]] != [p for p, _ in s.params[1:]] and getattr(e, "keywords", ()):
                self.err("unsupported", e, f"'{o.name}' has other parameters than '{s.name}'")
            elif "?" not in (o.ret, s.ret) and None not in (o.ret, s.ret):
                r = r and self.m.join(r, o.ret)
                if r is None:
                    self.err("unsupported", e, f"'{o.name}' returns {show(o.ret)}, but '{s.name}' returns {show(s.ret)}")
        return r

    def bind_args(self, e, s, skip, virtual=False, kind="func"):
        """Matches the arguments with the parameters: an expression, or a constant for one that is left out"""
        if s.gen:                                    # Python makes the generator object
            f = e.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Call) and is_super(f.value, self.sig):
                self.err("unsupported", e, "a generator method of the class above cannot be called with super() yet")
                return None
            if isinstance(f, (ast.Name, ast.Attribute)) and self.expr(f.value if isinstance(f, ast.Attribute) else f, ANY) is not None:
                return self.python(e)
            return None
        ps = s.params[skip:]
        names, got = [p for p, _ in ps], {}
        n = s.fixed - skip
        bad = len(e.args) > n and not s.rest
        for p, a in zip(names[:n], e.args):
            got[p] = a
        others = []
        for k in e.keywords:
            if s.more and (k.arg not in names or k.arg in (s.rest, s.more)):
                others.append(k)
                bad |= len({x.arg for x in others}) < len(others)
                continue
            bad |= k.arg not in names or k.arg in got or k.arg == s.rest
            got[k.arg] = k.value
        if s.rest:
            t = got[s.rest] = self.m.spread.setdefault((id(e), 1), ast.copy_location(ast.Tuple([], ast.Load()), e.args[n] if len(e.args) > n else e))
            t.elts = e.args[n:]
        if s.more:
            t = got[s.more] = getattr(e, "forward", None) or self.m.spread.setdefault((id(e), 2), ast.copy_location(ast.Dict([], []), others[0].value if others else e))
            if isinstance(t, ast.Dict):
                if len(t.keys) != len(others):
                    t.keys = [ast.copy_location(ast.Constant(k.arg), k.value) for k in others]
                t.values = [k.value for k in others]
                last = max([(k.value.lineno, k.value.col_offset) for k in e.keywords if k not in others], default=None)
                if last and others and last > (t.lineno, t.col_offset) and not all(isinstance(k.value, (ast.Constant, ast.Name)) for k in others):
                    self.err("unsupported", e, "keyword arguments for ** must come after the others here")
        if any(p not in got and s.default.get(p) is MADE for p in names) and not bad:
            if isinstance(e.func, ast.Attribute) and isinstance(e.func.value, ast.Call) and is_super(e.func.value, self.sig):
                self.err("unsupported", e, "this call with super() leaves out an argument whose default is not a constant")
                return None
            if self.expr(e.func.value if isinstance(e.func, ast.Attribute) else e.func, ANY) is None:
                return None
            return self.python(e)
        missing = [p for p in names if p not in got and p not in s.default]
        if bad or missing:
            self.err("call", e, f"'{s.name}' takes {len(ps)} arguments, got {len(e.args) + len(e.keywords)}" + (f"; '{missing[0]}' is missing" if missing and not bad else ""))
        for p, t in ps:
            if p in got:
                self.fits(self.expr(got[p], t), t, got[p], f"parameter '{p}' of '{s.name}' is")
        self.m.calls[id(e)] = kind, s, [got.get(p, Default(s.default.get(p))) for p in names], virtual
        return self.result(s, e)

    def of_class(self, e, c, name, sup):
        """Base.method(self, ...) or super().method(...)"""
        s = c.find(name)
        if s is None:
            auto = next((b for b in c.mro() if b.auto_init), None) if name == "__init__" else None
            if auto:
                self.err("unsupported", e, f"'{c.name}' has no __init__ of its own to call", "write it out")
            elif name == "__init__" and len(e.args) == (0 if sup else 1):
                for a in e.args:
                    self.expr(a)
                self.m.calls[id(e)] = "nothing",
                return NONE
            elif sup and self.m.soft and (b := next((b for b in c.mro() if name in b.methods), None)):      # Base.name(self, ...)
                me = ast.Name(self.sig.params[0][0], ast.Load())
                new = self.m.spread.setdefault(id(e), ast.copy_location(ast.Call(ast.Attribute(ast.Name(b.name, ast.Load()), name, ast.Load()), [me, *e.args], e.keywords), e))
                ast.fix_missing_locations(new)
                self.expr(new.func.value, ANY)
                t = self.m.types[id(new)] = self.python(new)
                self.m.calls[id(e)] = "spread", new
                return t
            else:
                self.err("type", e, f"'{c.name}' has no method '{name}' that is compiled")
            return None
        return self.bind_args(e, s, 1 if sup and not s.static else 0, kind="super" if sup and not s.static else "func")

    def construct(self, e, c):
        init = next((b for b in c.mro() if "__init__" in b.methods or b.auto_init), None)
        if self.m.soft and init is not None and not init.auto_init and init.methods["__init__"] is None:
            self.expr(e.func, ANY)
            t = self.python(e, ("obj", c.name))
            if t and "__new__" not in {n for b in c.mro() for n in b.methods}:         # there is nothing to test
                self.m.calls[id(e)] = "python", t, True
            return t
        if "__new__" in {n for b in c.mro() for n in b.methods}:
            self.err("unsupported", e, "classes with __new__ are not supported")
            return None
        if init is not None and not init.auto_init:
            s = init.methods["__init__"]
            if s is None:
                self.err("unsupported", e, f"'{init.name}.__init__' is not compiled")
                return None
            t = self.bind_args(e, s, 1)
            if self.m.calls.get(id(e), ("python",))[0] == "python":        # an argument is left out whose default only Python knows
                return self.python(e, ("obj", c.name)) if t else None
            self.m.calls[id(e)] = "new", c, s, self.m.calls[id(e)][2]
            return "obj", c.name
        fields = [(n, t) for n, (_, t) in init.fields.items()] if init else []
        got = dict(zip([n for n, _ in fields], e.args))
        bad = len(e.args) > len(fields) or any(k.arg in got or k.arg not in dict(fields) for k in e.keywords)
        got.update({k.arg: k.value for k in e.keywords})
        if not bad and init is not None and init.record and not records.fill(init.record, e, got):
            self.expr(e.func, ANY)
            return self.python(e, ("obj", c.name))
        if bad or len(got) != len(fields):
            self.err("call", e, f"'{c.name}' takes {len(fields)} arguments, got {len(e.args) + len(e.keywords)}")
            return "obj", c.name
        for n, t in fields:
            self.fits(self.expr(got[n], t), t, got[n], f"field '{n}' is")
        self.m.calls[id(e)] = "new", c, None, [got[n] for n, _ in fields]
        return "obj", c.name

    def builtin_method(self, e, t, name, want):
        spec = METHODS.get(STR if t == CHAR else head(t), {}).get(name)
        if spec and spec[0] == "**":                 # any number of them.  (Python takes the items of the second one when it is done with the first, and a dict as it is by then)
            late = any(isinstance(a, ast.GeneratorExp) or isinstance(a, ast.Call) and isinstance(a.func, ast.Name) and a.func.id in ("map", "filter", "zip", "enumerate", "reversed", "iter") or k and any(isinstance(n, (ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom, ast.GeneratorExp)) or isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in ("list", "tuple", "set", "frozenset", "dict", "sorted", "range", "len", "str")) for n in ast.walk(a)) for k, a in enumerate(e.args))
            spec = None if late and len(e.args) > 1 else ("*" * len(e.args), spec[1])
        if keyed(e):
            if not is_list(t):
                self.err("unsupported", e, f"method 'sort' of {show(t)} is not supported yet with these arguments")
                return None
            self.m.calls[id(e)] = "method", name, "", NONE
            return self.keyed(e, name, want) and NONE
        if name == "join" and t == BYTES and len(e.args) == 1 and (self.m.exact and isinstance(e.args[0], ast.GeneratorExp) or self.item(e.args[0]) != BYTES):
            spec = None                              # (Python's own join knows what to do with them)
        if spec is None or name in ("sort",) and [k.arg for k in e.keywords] not in ([], ["reverse"]) or name != "sort" and e.keywords:
            if (name, head(t)) == ("format", STR) or (name, t) == ("format", CHAR):
                if not e.keywords:
                    ts = [self.expr(a) for a in e.args]
                    self.m.calls[id(e)] = "method", name, "", STR
                    return None if None in ts else STR
            if self.m.ok(t, ANY) and hasattr({"list": list, "dict": dict, "set": set, "frozenset": frozenset, "tuple": tuple, STR: str, CHAR: str, BYTES: bytes, INT: int, FLOAT: float, BOOL: bool}.get(head(t) if isinstance(t, tuple) else t), name):
                return self.python(e, *([NONE] if (head(t), name) == ("list", "sort") else []))
            for a in e.args:
                self.expr(a)
            self.err("unsupported", e, f"method '{name}' of {show(t)} is not supported yet with these arguments")
            return None
        args, ret = spec
        need, _, more = args.partition("|")
        if not len(need) <= len(e.args) <= len(need + more):
            self.err("call", e, f"{name} takes {len(need)}{f' to {len(need + more)}' if more else ''} arguments, got {len(e.args)}")
            return None
        for k in e.keywords:
            self.fits(self.expr(k.value), BOOL, k.value)
        part = lambda k: t[k] if isinstance(t, tuple) and len(t) > k and t[k] != "?" else None
        wants = {"s": STR, "y": BYTES, "i": INT, "b": BOOL, "T": part(1), "K": part(1), "V": part(2), "=": t}
        got = []
        for c, a in zip(need + more, e.args):
            if c in "SJ*":
                x = self.item(a)
                if c == "S":
                    if self.m.exact and x is not None and not isinstance(a, ast.GeneratorExp) and self.m.plain_item(a, x):
                        self.m.loose_joins.add(id(a))
                    else:
                        self.m.loose_joins.discard(id(a))
                        self.fits(x, STR, a, "join needs items that are")
                elif c == "J":
                    self.fits(x, BYTES, a, "join needs items that are")
                elif x is not None:
                    self.elements(a, t, f_value(e))
                got.append(x)
            elif c == "V" and name in ("get", "pop") and isinstance(a, ast.Constant) and a.value is None:
                self.expr(a)
                got.append(NONE)
            elif c == "Y":
                got.append(self.expr(a))
                if got[-1] not in (BYTES, INT, None):
                    self.err("type", a, f"expected bytes or int, got {show(got[-1])}")
            else:
                got.append(self.expr(a, wants[c]))
                if c not in "TKV" or got[-1] is None or wants[c] is None or self.holds(got[-1], wants[c]) or not self.mixed(f_value(e), 2 if c == "V" else 1, got[-1]):
                    if c in "TV" and wants[c] == FLOAT and got[-1] == INT:
                        self.deep(f_value(e), a)
                    self.fits(got[-1], wants[c], a, f"{name} needs")
        if name in ("append", "insert", "add") and got[-1] is not None and part(1) is None:
            self.refine(e.func.value, (t[0], wide(got[-1])))
        if name == "setdefault" and None not in got and open_(t):
            self.refine(e.func.value, ("dict", wide(got[0]), wide(got[1])))
        if is_set(t) or t[0] == "dict":
            if not open_(t):
                self.hashable(t, e)
        if ret == "self":
            ret = t
        elif ret in ("T", "V"):
            ret = part(1 if ret == "T" else 2)
            if ret is None:
                if isinstance(e.func.value, ast.Name):
                    self.unresolved.append(e.func.value)
                return None
            if name == "get" and (len(got) == 1 or got[1] == NONE) or name == "pop" and got[-1:] == [NONE] and head(t) == "dict":
                ret = ret if is_opt(ret) or ret == ANY else ("opt", ret)
        self.m.calls[id(e)] = "method", name, args, ret
        return ret

    def keyed(self, e, name, want):
        """sorted, min, max and list.sort with a key, see keys.py"""
        gen = e.args[0]
        for k in e.keywords:
            if k.arg == "reverse":
                self.fits(self.expr(k.value), BOOL, k.value)
        k = self.plain(self.comprehension(gen, gen.elt))
        t = self.plain(self.m.types.get(id(gen.generators[0].target)))
        if k is None or t is None:
            return None
        if open_(t) or open_(k) or is_buf(t) or is_buf(k):
            self.err("type", e, f"{name} of {show(t)} by {show(k)} is not supported")
            return None
        if not self.comparable(k, k, True):
            if not self.m.ok(k, ANY):
                self.err("type", e, f"{show(k)} cannot be compared")
                return None
            k = ANY
        self.m.types[id(gen)] = ("list", wide(k))
        return ("list", ANY if self.all and self.m.ok(t, ANY) else wide(t)) if name == "sorted" else t

    def builtin(self, e, name, want):
        self.m.calls[id(e)] = "builtin", name
        if keyed(e):
            return self.keyed(e, name, want)
        n, kw = len(e.args), {k.arg: k.value for k in e.keywords}
        if name == "print":
            for a in [*e.args, *kw.values()]:
                if is_buf(self.expr(a)):
                    self.err("unsupported", a, "a buffer cannot be printed")
            if set(kw) - {"sep", "end", "file", "flush"}:
                self.err("call", e, "print has no such keyword argument")
            return NONE
        if name == "sorted" and set(kw) == {"reverse"}:
            self.fits(self.expr(kw["reverse"]), BOOL, kw["reverse"])
        elif kw or name in ("min", "max", "sorted", "sum", "tuple", "set", "frozenset", "dict", "bytes", "int", "round", "abs", "divmod", "float", "list", "len", "enumerate", "zip", "reversed", "range") and self.odd(e, name):
            if kw and name not in ("sorted", "min", "max", "enumerate", "zip", "int", "round", "dict", "sum"):
                self.err("unsupported", e, f"{name} with keyword arguments is not supported yet")
                return None
            self.m.watched.add(name)
            self.m.calls[id(e.func)], self.m.types[id(e.func)] = ("object", "builtin"), ANY
            return self.python(e, {"int": INT, "float": FLOAT, "len": INT}.get(name) or RESULTS.get(name, ANY), name)
        if name == "isinstance" and n == 2:
            t = self.plain(self.expr(e.args[0]))
            cs = e.args[1].elts if isinstance(e.args[1], ast.Tuple) else [e.args[1]]
            if t is None:
                return None
            if not all(isinstance(c, ast.Name) and c.id in self.m.classes and c.id not in self.assigned for c in cs) and self.m.ok(t, ANY) or t == ANY and len(cs) != 1:
                self.m.watched.add(name)
                self.m.calls[id(e.func)], self.m.types[id(e.func)] = ("object", "builtin"), ANY
                return self.python(e, BOOL)
            if head(t) not in ("obj", "any") or not all(isinstance(c, ast.Name) and c.id in self.m.classes for c in cs):
                self.err("unsupported", e, "isinstance is only supported for native classes")
            return BOOL
        if name in ("sum", "any", "all", "sorted", "list", "tuple", "set", "frozenset", "min", "max", "dict", "bytes") and (n == 1 or name == "sum" and n == 2):
            a = e.args[0]
            if name in ("list", "set", "frozenset", "sorted") and isinstance(a, ast.GeneratorExp):
                w = ("list" if name == "sorted" else name, ANY) if want == ANY and self.all else self.plain(want)
                t = self.comprehension(a, a.elt, wants=(w[1] if head(w) in ("list", "set", "frozenset") and w[1] != "?" else None,))
                if t is not None and head(w) in ("list", "set", "frozenset") and w[1] != "?" and self.m.ok(t, w[1]):
                    t = w[1]
            else:
                t = self.item(a)
            if t is None:
                return None
            if name == "sum":
                if t not in NUM:
                    self.err("type", e, f"sum of {show(t)} is not supported")
                    return None
                if n == 2:
                    s = self.expr(e.args[1])
                    if s not in NUM:
                        self.err("type", e, "sum must start with a number")
                    elif FLOAT in (s, t):
                        return FLOAT
                return FLOAT if t == FLOAT else INT
            if name in ("any", "all"):
                return BOOL
            if name in ("min", "max"):
                if not self.comparable(t, t, True):
                    self.err("type", e, f"{name} of {show(t)} is not supported")
                return t
            if name == "dict":
                if head(self.plain(self.m.types.get(id(a)))) == "dict":
                    return self.plain(self.m.types[id(a)])
                self.err("unsupported", e, "dict() of this is not supported yet", "write a dict comprehension")
                return None
            if name == "bytes":
                if t not in (INT, BOOL):
                    self.err("type", e, "bytes needs ints")
                return BYTES
            if name == "sorted":
                if not self.comparable(t, t, True):
                    self.err("type", e, f"{show(t)} cannot be sorted")
            if name == "tuple":
                self.err("unsupported", e, "tuple() makes a tuple of unknown length", "use a list")
                return None
            return ("list", wide(t)) if name not in ("set", "frozenset") else self.hashable((name, wide(t)), e)
        ts = [self.expr(a) for a in e.args]
        if None in ts:
            return None
        if NONE in ts:
            self.err("type", e, f"{name} of None")
            return None
        ts = [self.plain(t) if name not in ("str", "repr", "bool") else t for t in ts]
        if name in ("list", "set", "frozenset", "dict") and n == 0:
            w = self.plain(want)
            t = (name, "?", "?") if name == "dict" else (name, "?")
            return w if head(w) == name else closed(t) if w == ANY else t
        if name == "str" and n == 0:
            return STR
        if name == "len" and n == 1:
            if head(ts[0]) in ("list", "dict", "set", "frozenset", "buf", "tuple", "array", STR, CHAR, BYTES):
                return INT
            if self.method(ts[0], "__len__"):
                self.dunder(e, ts[0], "len")
                return INT
        if name == "abs" and n == 1 and ts[0] in NUM:
            return INT if ts[0] == BOOL else ts[0]
        if name in ("min", "max") and n >= 2:
            if want == FLOAT and set(ts) == {INT, FLOAT} and not self.m.exact and all(t == FLOAT or isinstance(a, ast.Constant) for a, t in zip(e.args, ts)):
                return FLOAT                         # a float variable: min(1, x) can as well be min(1.0, x)
            if want == FLOAT and set(ts) == {INT, FLOAT}:
                self.least[id(e)] = e
            t = self.same(list(zip(e.args, ts)), e, name)
            if t is not None and not self.comparable(t, t, True):
                self.err("type", e, f"{name} of {show(t)} is not supported")
            return t
        if name in ("int", "float") and (n == 1 and ts[0] in (*NUM, STR, CHAR) or name == "int" and n == 2 and ts[0] in (STR, CHAR) and ts[1] == INT):
            return name
        if name == "bool" and n == 1 and not is_buf(ts[0]):
            return BOOL
        if name in ("str", "repr") and n == 1 and not is_buf(ts[0]):
            return STR
        if name == "ord" and n == 1 and ts[0] in (STR, CHAR):
            return INT
        if name == "chr" and n == 1 and ts[0] in (INT, BOOL):
            return CHAR
        if name == "divmod" and n == 2 and set(ts) <= {INT, BOOL, FLOAT}:
            t = FLOAT if FLOAT in ts else INT
            return "tuple", t, t
        if name == "round" and ts[0] in NUM and (n == 1 or n == 2 and ts[1] == INT):
            return FLOAT if n == 2 and ts[0] == FLOAT else INT
        self.err("type", e, f"{name}({', '.join(map(show, ts))}) is not supported")

    def odd(self, e, name):
        """Are there arguments with which the compiled version of a builtin function cannot do anything?"""
        saved = list(self.m.diags)
        if name in ("enumerate", "zip", "reversed", "range"):                    # as a value, not in a loop
            return True
        if self.big and name in ("int", "sum", "abs", "min", "max", "round", "divmod", "pow", "bytes", "sorted", "list", "tuple", "dict", "set", "frozenset"):
            return True
        if name in ("sorted", "list", "tuple", "set", "frozenset", "sum", "min", "max", "dict", "bytes") and len(e.args) == 1:
            a = e.args[0]
            t = self.comprehension(a, a.elt) if isinstance(a, ast.GeneratorExp) else self.item(a) if name != "bytes" or not isinstance(a, ast.Constant) else INT
            r = t is not None and (name == "tuple" or name in ("sum", "set", "bytes") and t == ANY or name == "dict" and head(self.plain(self.m.types.get(id(a)))) != "dict" or name in ("list", "sorted") and head(t) == "any" and not self.iterator(a))
        else:
            r = ANY in [self.plain(self.expr(a)) for a in e.args]
        self.m.diags[:] = saved
        return r

    def mathcall(self, e, name):
        if name in MATHOBJ or name not in MATH2 and name not in ("sqrt", *MATH) or ANY in [self.plain(self.expr(a)) for a in e.args]:
            if isinstance(e.func, ast.Name):
                self.m.calls[id(e.func)], self.m.types[id(e.func)] = ("object", "global"), ANY
            else:
                self.m.calls[id(e.func.value)], self.m.types[id(e.func.value)] = ("object", "global"), ANY
            return self.python(e, MATHOBJ.get(name) or ({"floor": INT, "ceil": INT, "trunc": INT}.get(name) or FLOAT if name in MATH2 or name in ("sqrt", *MATH) else ANY))
        ts = [self.plain(self.expr(a)) for a in e.args]
        spec = MATH2.get(name) or ((FLOAT, FLOAT) if name in ("sqrt", *MATH) else None)
        if spec is None or len(ts) != len(spec) - 1 or e.keywords:
            self.err("unsupported", e, f"math.{name} with {len(ts)} arguments is not supported yet")
            return None
        for t, w in zip(ts, spec):
            if t is not None and (t not in NUM or w == INT and t == FLOAT):
                self.err("type", e, f"math.{name} needs {'an int' if w == INT else 'a number'}, got {show(t)}")
        self.m.calls[id(e)] = "math", name
        return spec[-1]


class Item(ast.expr):
    """One item of the tuple `value`, which is evaluated once, for the first of them"""
    _fields = ()

    def __init__(self, value, k, t):
        super().__init__()
        self.value, self.k, self.t = value, k, t


class Default:
    """The constant of a parameter that a call leaves out"""
    def __init__(self, value):
        self.value = value


def f_value(e):
    return e.func.value
