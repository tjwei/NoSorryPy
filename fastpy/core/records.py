"""@native on top of @dataclass: what the module dataclasses makes for such a class, written out for the compiler.

    @native                                      def __eq__(self, other: P) -> bool:
    @dataclass(order=True)                           if self is other: return True
    class P:                        ----->           if other.__class__ is self.__class__: return self.x == other.x and self.y == other.y
        x: int                                       return NotImplemented
        y: float = 0.0                           def __lt__(self, other: P) -> bool: ...

These are the definitions in dataclasses.py (_process_class).  Python runs the functions that the module itself has made; they are what the compiled ones are compared with.
An object is made in place, with the defaults filled in; only with a __post_init__, or fields that are no parameters, there is an __init__ that is called.
What is left to Python: __repr__, parameters by keyword only, InitVar, and defaults that are not known here, when they are needed."""
import ast
import copy

from . import match

FLAGS = {"init": True, "repr": True, "eq": True, "order": False, "unsafe_hash": False, "frozen": False, "match_args": True, "kw_only": False, "slots": False, "weakref_slot": False}
COLUMN = 300                                         # where the made functions seem to be, in the line of the class
ORDER = {"__lt__": "<", "__le__": "<=", "__gt__": ">", "__ge__": ">="}


class Record:
    """fields: [(name, default, is it a parameter, is it compared)], those of the classes above first; default: None, a constant, an expression that makes a new object, or ... (only Python knows)
    odd: Python has to make the objects"""

    def __init__(self, fields, flags):
        self.fields, self.flags, self.odd = fields, flags, False

    def defaults(self):
        return {n: d for n, d, *_ in self.fields if d is not None}


def names(tree, module, name):
    """What `name` of that module is called in this one: a set of expressions as text"""
    out = set()
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module == module and not n.level:
            out |= {a.asname or a.name for a in n.names if a.name == name}
        elif isinstance(n, ast.Import):
            out |= {f"{a.asname or a.name}.{name}" for a in n.names if a.name == module}
    return out


def expand(tree):
    """Adds these functions to the classes of the module, in place; they have the mark fp_made"""
    if getattr(tree, "fp_records", False):
        return tree
    tree.fp_records = True
    deco, makes, native = (names(tree, *x) for x in (("dataclasses", "dataclass"), ("dataclasses", "field"), ("fastpy", "native")))
    flags = lambda d: ast.unparse(d.func if isinstance(d, ast.Call) else d)
    clss = [c for c in tree.body if isinstance(c, ast.ClassDef) and any(flags(d) in deco for d in c.decorator_list)]
    if not deco or not clss or not any(flags(d) in native for c in clss for d in c.decorator_list):
        return tree
    match.simplify(tree)                             # (which wants to see the classes as they were written)
    special = {x: names(tree, m, x) for m, x in (("typing", "ClassVar"), ("dataclasses", "InitVar"), ("dataclasses", "KW_ONLY"))}
    bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    known = {}
    for c in clss:
        ds = c.decorator_list
        if len(ds) != 2 or flags(ds[0]) not in native or flags(ds[1]) not in deco or [x.name for x in clss].count(c.name) != 1:
            continue
        given = {k.arg: k.value.value if isinstance(k.value, ast.Constant) else None for k in ds[1].keywords} if isinstance(ds[1], ast.Call) else {}
        if given.keys() - FLAGS.keys() or any(type(v) is not bool for v in given.values()) or isinstance(ds[1], ast.Call) and ds[1].args:
            continue
        above = known.get(c.bases[0].id) if len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) else None
        r = record(c, {**FLAGS, **given}, above, bool(c.bases), makes, special, bound)
        if r is not None:
            c.fp_record = known[c.name] = r
            c.body += made(c, r, above)
    return tree


def record(c, flags, above, below, makes, special, bound):
    fields = {n: (n, *x) for n, *x in above.fields} if above else {}
    r = Record([], flags)
    r.odd = below and above is None or bool(above) and above.odd or flags["kw_only"] or not flags["init"]
    for s in c.body:
        if not isinstance(s, ast.AnnAssign) or not isinstance(s.target, ast.Name):
            continue
        kind = ast.unparse(s.annotation.value if isinstance(s.annotation, ast.Subscript) else s.annotation)
        if kind in special["ClassVar"]:
            s.fp_shared = True
            continue
        if kind in special["InitVar"] or kind in special["KW_ONLY"] or isinstance(s.annotation, ast.Constant) or s.target.id == "self":
            return None
        v, init, compare = s.value, True, True
        if isinstance(v, ast.Call) and ast.unparse(v.func) in makes:
            got = {k.arg: k.value for k in v.keywords}
            if v.args or got.keys() - {"default", "default_factory", "init", "compare", "repr", "hash", "metadata", "doc"} or "hash" in got or len(got) != len(v.keywords):
                return None
            on = [k.value if isinstance(k := got.get(x), ast.Constant) else k for x in ("init", "compare")]
            if any(x not in (None, True, False) for x in on):
                return None
            init, compare = on[0] is not False, on[1] is not False
            v = got.get("default") or (factory(got["default_factory"], bound) if "default_factory" in got else None)
        elif v is not None and isinstance(v, (ast.List, ast.Dict, ast.Set)):
            return None                              # (an error in Python)
        fields[s.target.id] = s.target.id, v if v is None or v is ... or isinstance(v, (ast.List, ast.Dict, ast.Call)) else constant(v), init, compare
    r.fields = list(fields.values())
    return r


def constant(v):
    x = v.operand if isinstance(v, ast.UnaryOp) and isinstance(v.op, ast.USub) else v
    return v if isinstance(x, ast.Constant) and type(x.value) in (int, float, bool, str, type(None)) else ...


def factory(f, bound):
    """The expression for what the factory f makes"""
    if isinstance(f, ast.Name) and f.id in ("list", "dict", "set") and f.id not in bound:
        return {"list": ast.List([], ast.Load()), "dict": ast.Dict([], []), "set": ast.Call(ast.Name("set", ast.Load()), [], [])}[f.id]
    if isinstance(f, ast.Lambda) and not f.args.args and isinstance(f.body, (ast.List, ast.Dict)) and not any(isinstance(n, (ast.Name, ast.Call)) for n in ast.walk(f.body)):
        return f.body
    return ...


def made(c, r, above):
    own = {n.name for n in c.body if isinstance(n, ast.FunctionDef)}
    stored = own | {t.id for n in c.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    fields, flags, out = r.fields, r.flags, []
    compared = [n for n, _, _, k in fields if k]
    post = "__post_init__" in own or getattr(above, "post", False)
    r.post = post
    if "__init__" in own or any(i and d is not None and (d is ... or not isinstance(d, (ast.Constant, ast.UnaryOp))) for _, d, i, _ in fields) and (post or any(not i for _, _, i, _ in fields)):
        r.odd = True
    elif not r.odd and (post or any(not i for _, _, i, _ in fields)):
        types = {s.target.id: s.annotation for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
        types = {**getattr(above, "types", {}), **types}
        lines = []
        for n, d, i, _ in fields:
            if not i and d is ...:
                r.odd = True
            elif i or d is not None:
                lines.append(f"    self.{n} = {n if i else ast.unparse(d)}\n")
        if not r.odd:
            args = ["self", *(f"{n}: {ast.unparse(types[n])}" + (f" = {ast.unparse(d)}" if d is not None else "") for n, d, i, _ in fields if i)]
            out.append(f"def __init__({', '.join(args)}) -> None:\n{''.join(lines)}" + ("    self.__post_init__()\n" if post else "") + ("" if lines or post else "    pass\n"))
    r.types = {**getattr(above, "types", {}), **{s.target.id: s.annotation for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}}
    head = f"(self, other: {c.name}) -> bool:\n"
    if flags["eq"] and "__eq__" not in stored:
        out.append(f"def __eq__{head}    if self is other:\n        return True\n    if other.__class__ is self.__class__:\n        return {' and '.join(f'self.{n} == other.{n}' for n in compared) or 'True'}\n    return NotImplemented\n")
    a, b = ("(" + "".join(f"{x}.{n}, " for n in compared) + ")" for x in ("self", "other"))
    for name, op in ORDER.items() if flags["order"] and compared else ():
        out.append(f"def {name}{head}    if other.__class__ is self.__class__:\n        return {a} {op} {b}\n    return NotImplemented\n")
    if (flags["unsafe_hash"] or flags["eq"] and flags["frozen"]) and "__hash__" not in stored and compared:
        out.append(f"def __hash__(self) -> int:\n    return hash({a})\n")
    defs = []
    for k, text in enumerate(out):
        d = ast.parse(text).body[0]
        d.fp_made = True
        for n in ast.walk(d):
            if "lineno" in n._attributes:
                n.lineno = n.end_lineno = c.lineno
                n.col_offset = n.end_col_offset = COLUMN + k      # (units.place finds the function by that)
        defs.append(d)
    return defs


def agrees(r, cls):
    """Is the record what the module dataclasses has found in the class?"""
    import dataclasses
    real = [f for f in cls.__dict__.get("__dataclass_fields__", {}).values() if f._field_type is dataclasses._FIELD]
    if [(f.name, f.init, f.compare) for f in real] != [(n, i, k) for n, _, i, k in r.fields] or any(f.kw_only for f in real):
        return False
    for f, (_, d, *_) in zip(real, r.fields):
        if (d is None) != (f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING):
            return False
        if isinstance(d, (ast.Constant, ast.UnaryOp)):
            v = ast.literal_eval(d)
            if type(v) is not type(f.default) or repr(v) != repr(f.default):
                return False
    return True


def fill(r, e, got):
    """Puts the defaults of r into got, {field: expression}, for the call e.  False: only Python knows one of them"""
    for n, d in r.defaults().items():
        if n not in got:
            if d is ...:
                return False
            new = e.__dict__.setdefault("fp_defaults", {})
            if n not in new:
                new[n] = copy.deepcopy(d)
                for x in ast.walk(new[n]):
                    if "lineno" in x._attributes:
                        x.lineno = x.end_lineno = e.end_lineno
                        x.col_offset = x.end_col_offset = e.end_col_offset
            got[n] = new[n]
    return True
