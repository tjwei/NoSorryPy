"""Finds types for ordinary Python code without annotations.

The whole module is looked at together: which values reach every parameter, field,
result and container, starting from the code of the module itself.  The answer is only
a proposal: it is written down as annotations, and check.py decides whether they fit.
A function whose annotations do not pass stays ordinary Python.

python -m fastpy.core.infer FILE        prints the annotated program"""
import ast
import copy
import re
import sys

from . import keys
from .check import BYTES_METHODS, EXTERN, MATH2, STR_METHODS, Maps, always, ends, list_in_all_but_name, named, stores
from .ir import ARRAY, ELEM, NONE

INT64 = -2**63, 2**63 - 1
SIMPLE = ("int", "float", "bool", "str", "bytes", "None")
FROM_CHECK = {"int": "int", "float": "float", "bool": "bool", "str": "str", "bytes": "bytes"}


class Site:
    """A container: the types of what is in it.  Containers that reach the same place are one site."""
    n = 0

    def __init__(self, kind, size=0):
        Site.n += 1
        self.id, self.kind, self.same = Site.n, kind, None
        self.cls = None                              # the class, if it is one below list
        self.items = [set() for _ in range(size or {"list": 1, "set": 1, "frozenset": 1, "dict": 2}[kind])]

    def find(self):
        s = self
        while s.same:
            s = s.same
        return s


class Func:
    def __init__(self, name, node, cls=None):
        self.name, self.node, self.cls = name, node, cls
        a = node.args
        self.plain, self.more = not a.posonlyargs, [x.arg for x in (a.vararg, a.kwarg) if x]
        self.static = any(ast.unparse(d) == "staticmethod" for d in node.decorator_list)
        self.of_class = any(ast.unparse(d) == "classmethod" for d in node.decorator_list)
        self.other = [d for d in node.decorator_list if ast.unparse(d) not in ("staticmethod", "classmethod")]
        self.params = [p.arg for p in a.args + a.kwonlyargs]
        self.yields = set()                          # what a generator gives
        self.env = {p: set() for p in self.params} | {p: {"?"} for p in self.more}
        self.ret = set()
        self.globals = {x for n in ast.walk(node) if isinstance(n, ast.Global) for x in n.names}
        self.gen = any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(node))
        for x in names_stored(node.body) - self.globals:
            self.env.setdefault(x, set())
        if cls and not self.static and self.params:
            self.env[self.params[0]].add(("class" if self.of_class else "obj", cls.name))
        self.falls = not ends(node.body)


class Class:
    def __init__(self, node, base):
        self.node, self.name, self.base = node, node.name, base
        self.methods, self.fields, self.consts, self.later = {}, {}, {}, {}         # later: values given to attributes of the class itself

    def mro(self):
        c = self
        while c:
            yield c
            c = c.base

    def find(self, what, name):
        return next((getattr(c, what)[name] for c in self.mro() if name in getattr(c, what)), None)


def kind(x):
    return x[0] if isinstance(x, tuple) else None


def names_stored(body):
    """Names that the statements assign, without those of nested scopes"""
    out = set()

    def go(n):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
            return
        if isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out.add(n.id)
        if isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        for x in ast.iter_child_nodes(n):
            go(x)
    for s in body:
        go(s)
    return out


def ends(body):
    from .check import ends
    return ends(body)


class Infer:
    dead = False                                     # is the function that is being looked at never called, as far as is known?
    wide, good = True, None                          # good: names of the classes that can be native, if that is known

    def __init__(self, tree, seen=None, together=(), only={}):
        """together: (class, field) that is no field of its own, although it could be, see own_field.  only: see `always`"""
        self.mixed = False                           # show: are numbers of different types in a tuple `object`?
        self.limit = {}                              # id of the place with the elements of a list or dict -> all that it holds
        outside, inside = seen or ({}, {})           # from observe.py
        self.seen, self.hints = {k.partition('(')[0] for k in outside}, {}
        self.tree, self.funcs, self.classes, self.sites = tree, {}, {}, {}
        self.exact = False
        self.named = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.math, self.mathfn, self.imported, self.env = set(), {}, set(), {}
        self.ext, self.extfn = {}, {}
        self.opaque = set()                          # ids of places that an unknown value reaches
        self.changed, self.unknown, self.big = True, {}, set()
        self.gone = []
        self.loose = set()                           # (class or None when it is not known, attribute) set from anywhere without being a field
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                self.funcs[n.name] = Func(n.name, n)
            elif isinstance(n, ast.ClassDef):
                base = self.classes.get(n.bases[0].id) if len(n.bases) == 1 and isinstance(n.bases[0], ast.Name) else None
                c = self.classes[n.name] = Class(n, base)
                c.odd = bool(n.keywords or n.decorator_list or len(n.bases) > 1 or n.bases and base is None and ast.unparse(n.bases[0]) != "object")
                c.list_ = base is None and list_in_all_but_name(n)
                for m in n.body:
                    if isinstance(m, ast.FunctionDef):
                        c.methods[m.name] = Func(f"{n.name}.{m.name}", m, c)
                    elif isinstance(m, ast.Assign) and isinstance(m.targets[0], ast.Name):
                        c.consts[m.targets[0].id] = m.value
            elif isinstance(n, ast.Import):
                for a in n.names:
                    (self.math if a.name == "math" else self.imported).add(a.asname or a.name)
                    if a.name in EXTERN:
                        self.ext[a.asname or a.name] = a.name
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    if n.module == "math":
                        self.mathfn[a.asname or a.name] = a.name
                    else:
                        self.imported.add(a.asname or a.name)
                        if n.module in EXTERN and a.name in EXTERN[n.module]:
                            self.extfn[a.asname or a.name] = n.module, a.name
        for c in self.classes.values():              # a field belongs to the highest class that assigns it
            for m in c.methods.values():
                me = m.params[0] if m.params and not m.static and not m.of_class else None
                for x in ast.walk(m.node):
                    if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Store) and isinstance(x.value, ast.Name) and x.value.id == me and c.find("fields", x.attr) is None:
                        c.fields[x.attr] = set()
        self.own = []                                # (class, field): it may have another type than in the class above
        for c in self.classes.values():
            for x in [x for b in c.mro() if b is not c for x in b.fields]:
                if x not in c.fields and (c.name, x) not in together and self.own_field(c, x):
                    c.fields[x] = set()
                    self.own.append((c.name, x))
        self.main = Func("<module>", ast.FunctionDef("<module>", ast.arguments([], [], None, [], [], None, []), [s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.ClassDef))] or [ast.Pass()], []))
        self.env = self.main.env
        self.all = [self.main, *self.funcs.values(), *(m for c in self.classes.values() for m in c.methods.values())]
        self.by_name = {f.name: f for f in self.all}
        self.f = self.main
        for f in self.all[1:]:                       # what was seen in a run is used where the analysis finds nothing
            for x, c in f.env.items():
                if f"{f.name}: {x}" in inside:
                    self.hint(c, f"{f.name}: {x}", inside)
            if f"{f.name} ->" in inside:
                self.hint(f.ret, f"{f.name} ->", inside)
        for c in self.classes.values():
            for x, cell in c.fields.items():
                ks = [f"{d.name}.{x}" for d in self.classes.values() if c in d.mro() and d.find("fields", x) is cell and f"{d.name}.{x}" in inside]
                if ks:
                    self.hint(cell, ks[0], {ks[0]: set().union(*(inside[k] for k in ks))})
        for f in self.all[1:]:
            if f.name in self.seen and f.plain:
                f.called = True
                for k, x in enumerate(f.params):
                    if not (f.cls and not f.static and k == 0):
                        self.flow(f.env[x], {self.known((f.name, x), t) for t in outside.get(f"{f.name}({x})", ())})
        for (c, x), (k, a) in only.items():
            if x in self.classes[c].fields:
                s = self.sites["only", c, x] = Site(k)
                s.items[-1].add(a)
                self.limit[id(s.items[-1])] = {a}
                self.classes[c].fields[x].add(s)
        rounds, self.late = 0, False
        while (self.changed or not self.late) and rounds < 100:
            self.late |= not self.changed
            self.changed, rounds = False, rounds + 1
            for f in self.all:
                self.dead = not (f is self.main or f.called or f.params == [])
                if not self.dead or f.cls:           # (a method that nobody seems to call still tells what is in the fields)
                    self.f, self.scopes, self.sure = f, [], frozenset()
                    self.body(f.node.body)
                    if f.falls and f is not self.main:
                        self.flow(f.ret, {"None"})
        self.rounds = rounds

    def always(self, inside):
        """(class, field) -> what the lists and dicts there held in the run, if they could hold anything but it was always the same.  (Else exact mode leaves it to Python, typed code raises TypeError)"""
        out = {}
        for c in self.classes.values():
            for x, cell in c.fields.items():
                raw = set().union(*(inside.get(f"{d.name}.{x}", ()) for d in self.classes.values() if c in d.mro() and d.find("fields", x) is cell)) - {"None"}
                raw = {t for t in raw if not (type(t) is tuple and t[0] in ("list", "dict") and not all(t[1:]))}
                sites = {s.find() for s in cell if isinstance(s, Site)}
                t = next(iter(raw)) if len(raw) == 1 else None
                if len(sites) != 1 or type(t) is not tuple or t[0] not in ("list", "dict") or next(iter(sites)).kind != t[0]:
                    continue
                item, s = next(iter(t[-1])) if len(t[-1]) == 1 else None, next(iter(sites))
                a = self.array(item[1]) if kind(item) == "array" else item if kind(item) == "obj" and item[1] in self.classes else None
                if a in s.items[-1] and len(s.items[-1]) > 1 and self.show(s.items[-1]) == "object":
                    out[c.name, x] = s.kind, a
        return out

    def own_field(self, c, x):
        """Does the class c do everything itself that has to do with the field x of the classes above?  Then its objects may have something else there."""
        def uses(m):
            return any(isinstance(n, ast.Attribute) and n.attr == x for n in ast.walk(m.node))
        if "__init__" not in c.methods or c.methods["__init__"].static or not uses(c.methods["__init__"]):
            return False
        above = {n for b in c.mro() if b is not c for n, m in b.methods.items() if uses(m) or n == "__init__"}
        names = {b.name for b in c.mro() if b is not c}
        return above <= set(c.methods) and not any(isinstance(n, ast.Attribute) and n.attr in above and (isinstance(n.value, ast.Name) and n.value.id in names or isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == "super")
                                                   for m in c.methods.values() for n in ast.walk(m.node))

    def not_own(self):
        """Fields that turned out to need no type of their own, or cannot have one"""
        out = set()
        for c, x in self.own:
            c = self.classes[c]
            up = c.base.find("fields", x) if c.base else None
            if x in c.fields and up is not None:
                a, b = self.show(c.fields[x]), self.show(up)
                if a == b or not a or not b or any(t in ("int", "float", "bool") for t in (a, b)):
                    out.add((c.name, x))
        return out

    def hint(self, cell, key, seen):
        self.hints[id(cell)] = {self.known((key,), t) for t in seen[key]} - {"?"}
        for x in [x for x in self.hints[id(cell)] if kind(x) == "obj" and self.classes[x[1]].base]:            # a run shows some classes of a family, others may come later
            root = [*self.classes[x[1]].mro()][-1]
            self.hints[id(cell)] |= {("obj", c.name) for c in self.classes.values() if c.base and root in c.mro()}
        if self.hints[id(cell)] == {"None"}:         # variables are looked at when the function ends: this says nothing about before
            del self.hints[id(cell)]

    def known(self, key, t):
        """A type from observe.py as an atom"""
        if t[0] == "array":
            return self.array(t[1])
        if type(t) is str or t[0] in ("obj", "func", "class"):
            return t if type(t) is str or t[1] in (self.funcs if t[0] == "func" else self.classes) else "?"
        key = (*key, t[0], len(t) if t[0] == "tuple" else 0)
        s = self.sites.setdefault(key, Site(t[0], len(t) - 1)).find()
        for k, (c, xs) in enumerate(zip(s.items, t[1:])):
            self.flow(c, {self.known((*key, k), x) for x in xs})
        return s.find()

    def array(self, code):
        """An array.array as an atom: with the name that its class has here"""
        name = next((x for x, r in self.extfn.items() if r == ("array", "array")), None) or next((x + ".array" for x, m in self.ext.items() if m == "array"), None)
        return ("array", name, code) if name and code in ARRAY else "?"

    # ---- sets of types
    def flow(self, cell, atoms):
        """Adds atoms to a place."""
        if id(cell) in self.limit:
            atoms = self.limit[id(cell)]
        if "?" in atoms:
            self.opaque.add(id(cell))
        if "?" in atoms and self.hints.get(id(cell)):
            atoms = atoms - {"?"} | self.hints[id(cell)]
        for a in list(atoms):
            a = a.find() if isinstance(a, Site) else a
            if isinstance(a, Site):
                for b in [b for b in cell if isinstance(b, Site)]:
                    b = b.find()
                    if b is not a and b.kind == a.kind and len(b.items) == len(a.items):
                        self.merge(b, a)
                        a = a.find()
            if a not in cell:
                cell.add(a)
                self.changed = True
        for a in [a for a in cell if isinstance(a, Site) and a.same]:
            cell.discard(a)
            cell.add(a.find())

    def merge(self, a, b):
        a, b = a.find(), b.find()
        if a is b:
            return
        if id(b.items[-1]) in self.limit and id(a.items[-1]) not in self.limit:
            a, b = b, a
        b.same = a
        if a.cls != b.cls:
            a.cls = "?"
        self.changed = True
        for x, y in zip(a.items, b.items):
            self.flow(x, y)

    def site(self, node, kind, size=0):
        k = self.f.name, id(node), kind, size
        if k not in self.sites:
            self.sites[k] = Site(kind, size)
        return self.sites[k].find()

    def make(self, node, kind, *items):
        s = self.site(node, kind, len(items) if kind == "tuple" else 0)
        for c, x in zip(s.items, items):
            self.flow(c, x)
        return {s.find()}

    def of_type(self, e):
        """isinstance(x, a builtin type) or x.method(): the answer, if it is the same for all that x can be, as far as is known"""
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and not e.args and not e.keywords and isinstance(e.func.value, ast.Name):
            v = self.ev(e.func.value)
            if not v and not self.late:
                return "later"
            if v and all(kind(x) == "obj" for x in v):
                self.ev(e)
                cs = {c for x in v for c in self.classes.values() if self.classes[x[1]] in c.mro()}
                r = {always(m.node) if (m := c.find("methods", e.func.attr)) and not m.gen else None for c in cs}
                return r.pop() if len(r) == 1 else None
            return None
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "isinstance" and self.cell("isinstance") is None and len(e.args) == 2 and isinstance(e.args[0], ast.Name) \
                and isinstance(e.args[1], ast.Name) and e.args[1].id in ("int", "float", "bool", "str", "bytes", "list", "dict", "set", "frozenset", "tuple") and self.cell(e.args[1].id) is None:
            n = e.args[1].id
            r = {None if x in ("?", "big") or x == "None" else x == n or x == "bool" and n == "int" if type(x) is str else isinstance(x, Site) and x.find().kind == n for x in self.ev(e.args[0])}
            return r.pop() if len(r) == 1 else "later" if not r and not self.late else None

    def dunno(self, node, why):
        self.unknown[self.f.name, getattr(node, "lineno", 0), why] = 1
        return {"?"}

    # ---- expressions: each returns the set of types that the value may have
    def ev(self, e):
        return getattr(self, "e_" + type(e).__name__, self.other)(e)

    def other(self, e):
        for x in ast.iter_child_nodes(e):
            if isinstance(x, ast.expr):
                self.ev(x)
        return self.dunno(e, type(e).__name__)

    def e_Constant(self, e):
        v = e.value
        if type(v) is int and not INT64[0] <= v <= INT64[1]:
            self.big.add((self.f.name, e.lineno))
            return {"big"}
        return {type(v).__name__ if v is not None else "None"} if type(v) in (int, float, bool, str, bytes, type(None)) else {"?"}

    def cell(self, x):
        for s in reversed(self.scopes):
            if x in s:
                return s[x]
        if x in self.f.env and x not in self.f.globals:
            return self.f.env[x]
        return self.env.get(x)

    def e_Name(self, e):
        c = self.cell(e.id)
        if c is not None:
            return set(c) - {"None"} if id(c) in self.sure or e.id in self.sure and c is self.f.env.get(e.id) else set(c)
        if e.id in self.funcs:
            return {("func", e.id)}
        if e.id in self.classes:
            return {("class", e.id)}
        if e.id in self.mathfn:
            return {"float"} if self.mathfn[e.id] in ("pi", "e", "tau", "inf", "nan") else {("math", self.mathfn[e.id])}
        if e.id in self.extfn:
            return {("extern", *self.extfn[e.id])}
        return {("builtin", e.id)} if e.id not in self.imported else {"?"}

    def e_NamedExpr(self, e):
        v = self.ev(e.value)
        self.target(e.target, v)
        return v

    def e_BoolOp(self, e):
        old, out, both = self.sure, set(), isinstance(e.op, ast.And)
        for v in e.values:
            x = self.ev(v)
            out |= x if both or v is e.values[-1] else x - {"None"}              # (`x or y` is x only if x is true)
            self.sure |= self.there(v)[0 if both else 1]
        self.sure = old
        return out

    def there(self, e):
        """Which variables are certainly not None if e is true, and if it is false: as check.py sees it (`cond`)"""
        no = frozenset()
        if self.f is self.main:
            return no, no
        if isinstance(e, ast.BoolOp):
            r = no.union(*(self.there(v)[0 if isinstance(e.op, ast.And) else 1] for v in e.values))
            return (r, no) if isinstance(e.op, ast.And) else (no, r)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return self.there(e.operand)[::-1]
        if isinstance(e, ast.Name):
            return frozenset({e.id}), no
        if isinstance(e, ast.Compare) and len(e.ops) == 1 and isinstance(e.ops[0], (ast.Is, ast.IsNot)) and isinstance(e.left, ast.Name) and isinstance(e.comparators[0], ast.Constant) and e.comparators[0].value is None:
            r = frozenset({e.left.id})
            return (no, r) if isinstance(e.ops[0], ast.Is) else (r, no)
        return no, no

    def under(self, sure, body):
        """The statements `body`, where these variables are not None (those that it does not assign)"""
        old, self.sure = self.sure, (self.sure | sure) - stores(body)
        self.body(body)
        self.sure = old

    def e_IfExp(self, e):
        self.ev(e.test)
        old, (yes, no) = self.sure, self.there(e.test)
        self.sure = old | yes
        a = self.ev(e.body)
        self.sure = old | no
        b = self.ev(e.orelse)
        self.sure = old
        return a | b

    def e_Compare(self, e):
        vs = [self.ev(e.left), *map(self.ev, e.comparators)]
        for a, b, op in zip(vs, vs[1:], e.ops):
            n = {ast.Lt: "lt", ast.LtE: "le", ast.Eq: "eq", ast.NotEq: "ne", ast.Gt: "gt", ast.GtE: "ge", ast.In: "contains", ast.NotIn: "contains"}.get(type(op))
            if n == "contains":
                a, b = b, a
            for x in a if n else ():
                if kind(x) == "obj":
                    m = self.classes[x[1]].find("methods", f"__{n}__")
                    if m:
                        self.call(m, [{x}, b - {"None"}], {}, e)
        return {"bool"}

    def e_UnaryOp(self, e):
        v = self.ev(e.operand)
        if isinstance(e.op, ast.Not):
            return {"bool"}
        return self.numeric(e, {"int" if x == "bool" else x for x in v}, None, {ast.USub: "neg", ast.UAdd: "pos", ast.Invert: "invert"}[type(e.op)])

    def e_BinOp(self, e):
        return self.binop(e, self.ev(e.left), self.ev(e.right), e.op)

    def numeric(self, e, a, _, name):
        out = set()
        for x in a:
            if x in ("int", "float", "?", "big"):
                out.add(x)
            elif kind(x) == "obj":
                m = self.classes[x[1]].find("methods", f"__{name}__")
                out |= self.call(m, [{x}], {}, e) if m else self.dunno(e, name)
        return out

    def binop(self, e, a, b, op):
        out, o = set(), type(op)
        for x in a:
            if isinstance(x, tuple) and x[0] == "obj":
                from .check import DUNDER
                m = self.classes[x[1]].find("methods", f"__{DUNDER[o]}__")
                out |= self.call(m, [{x}, b], {}, e) if m else self.dunno(e, "operator")
                continue
            for y in b:
                out |= self.pair(e, x, y, o)
        return out

    def pair(self, e, x, y, o):
        num = ("int", "float", "bool")
        if "None" in (x, y):                         # would be an error, so it does not happen
            return set()
        if x in num and y in num:
            if o is ast.Div or "float" in (x, y):
                return {"float"}
            if o in (ast.BitAnd, ast.BitOr, ast.BitXor) and x == y == "bool":
                return {"bool"}
            if o is ast.Pow and isinstance(getattr(e, "right", None), ast.UnaryOp):
                return self.dunno(e, "int ** something that may be negative")
            return {"int"}
        for a, b in ((x, y), (y, x)):
            if kind(a) == "array" and (o is ast.Mult and b in ("int", "bool") or o is ast.Add and a == b):
                return {a}
        if "big" in (x, y) and x in (*num, "big") and y in (*num, "big"):
            return {"big"}
        if x in ("str", "bytes"):
            if o is ast.Mod or o is ast.Add and x == y or o is ast.Mult and y in ("int", "bool"):
                return {x}
        if y in ("str", "bytes") and o is ast.Mult and x in ("int", "bool"):
            return {y}
        if isinstance(y, Site) and o is ast.Mult and x in ("int", "bool"):
            x, y = y, x
        if isinstance(x, Site):
            x = x.find()
            if x.kind == "list" and o is ast.Mult and y in ("int", "bool"):
                return self.make(e, "list", x.items[0]) if x.cls else {x}
            if isinstance(y, Site):
                y = y.find()
                if x.kind == y.kind == "list" and o is ast.Add and (x.cls or y.cls):       # an ordinary list
                    return self.make(e, "list", x.items[0] | y.items[0])
                if x.kind == y.kind != "tuple" and o in (ast.Add, ast.BitOr, ast.BitAnd, ast.Sub, ast.BitXor):
                    self.merge(x, y)
                    return {x.find()}
                if x.kind == y.kind == "tuple" and o is ast.Add:
                    return self.make(e, "tuple", *x.items, *y.items)
        return self.dunno(e, "operator")

    def e_Tuple(self, e):
        if any(isinstance(x, ast.Starred) for x in e.elts):
            return self.other(e)
        return self.make(e, "tuple", *map(self.ev, e.elts))

    def e_List(self, e, kind="list"):
        items = set()
        for x in e.elts:
            items |= self.items(x.value, self.ev(x.value)) if isinstance(x, ast.Starred) else self.ev(x)
        return self.make(e, kind, items)

    def e_Set(self, e):
        return self.e_List(e, "set")

    def e_Dict(self, e):
        k, v = set(), set()
        for a, b in zip(e.keys, e.values):
            if a is None:
                for s in self.ev(b):
                    if isinstance(s, Site) and s.kind == "dict":
                        k |= s.find().items[0]
                        v |= s.find().items[1]
            else:
                k |= self.ev(a)
                v |= self.ev(b)
        return self.make(e, "dict", k, v)

    def comp(self, e, *elts):
        n, old = len(self.scopes), self.sure
        for g in e.generators:
            it = self.items(g.iter, self.ev(g.iter))
            key = self.f.name, id(g), "scope"
            scope = self.sites.setdefault(key, {x: set() for x in names_stored([g.target])})
            self.scopes.append(scope)
            self.target(g.target, it)
            for c in g.ifs:
                self.ev(c)
                self.sure |= {x if (y := self.cell(x)) is self.f.env.get(x) else id(y) for x in self.there(c)[0]}
        out = [self.ev(x) for x in elts]
        self.sure = old
        del self.scopes[n:]
        return out

    def e_ListComp(self, e):
        return self.make(e, "list", *self.comp(e, e.elt))

    def e_SetComp(self, e):
        return self.make(e, "set", *self.comp(e, e.elt))

    def e_DictComp(self, e):
        return self.make(e, "dict", *self.comp(e, e.key, e.value))

    def e_GeneratorExp(self, e):
        return {("iter", frozenset(self.comp(e, e.elt)[0]))}

    def e_JoinedStr(self, e):
        for x in ast.walk(e):
            if isinstance(x, ast.FormattedValue):
                self.ev(x.value)
        return {"str"}

    def e_Yield(self, e):
        self.flow(self.f.yields, self.ev(e.value) if e.value is not None else {"None"})
        return {"?"}

    def e_YieldFrom(self, e):
        self.flow(self.f.yields, self.items(e, self.ev(e.value), True))
        return {"?"}

    def items(self, e, v, loop=False):
        """Types of what an iteration over v gives.  loop: for a `for` statement, where the items of a generator are tested (see check.item)"""
        out = set()
        for x in v:
            if isinstance(x, Site):
                x = x.find()
                out |= set().union(*x.items) if x.kind == "tuple" else x.items[0]
            elif x == "str":
                out.add("str")
            elif x == "bytes":
                out.add("int")
            elif kind(x) == "array":
                out.add(ELEM[ARRAY[x[2]]][0])
            elif kind(x) in ("iter", "many"):
                out |= x[1]
            elif kind(x) == "gen":
                out |= self.by_name[x[1]].yields if loop else self.dunno(e, "generator")
            elif kind(x) == "obj" and (m := self.classes[x[1]].find("methods", "__iter__")) and m.gen:
                self.call(m, [{x}], {}, e)
                out |= m.yields if loop else self.dunno(e, "generator")
            elif x != "None":
                out |= self.dunno(e, "iteration")
        return out

    def e_Subscript(self, e):
        v, out = self.ev(e.value), set()
        cut = isinstance(e.slice, ast.Slice)
        i = set() if cut else self.ev(e.slice)
        if cut:
            for x in (e.slice.lower, e.slice.upper, e.slice.step):
                x and self.ev(x)
        for x in v:
            if isinstance(x, Site):
                x = x.find()
                if x.kind == "tuple":
                    if cut:
                        try:
                            k = slice(*(None if y is None else ast.literal_eval(y) for y in (e.slice.lower, e.slice.upper, e.slice.step)))
                            out |= self.make(e, "tuple", *x.items[k])
                        except ValueError:
                            out |= self.dunno(e, "slice of a tuple")
                        continue
                    try:
                        out |= x.items[ast.literal_eval(e.slice)]
                    except (ValueError, IndexError, TypeError):
                        out |= set().union(*x.items)
                elif x.kind == "dict":
                    self.flow(x.items[0], i)
                    out |= x.items[1]
                else:
                    out |= x.items[0] if not cut else self.make(e, "list", x.items[0]) if x.cls else {x}
            elif x in ("str", "bytes"):
                out.add("int" if x == "bytes" and not cut else x)
            elif kind(x) == "many":
                out |= {x} if cut else x[1]
            elif kind(x) == "array":
                out.add(x if cut else ELEM[ARRAY[x[2]]][0])
            elif kind(x) == "obj":
                m = self.classes[x[1]].find("methods", "__getitem__")
                out |= self.call(m, [{x}, i], {}, e) if m else self.dunno(e, "index")
            elif x != "None":
                out |= self.dunno(e, "index")
        return out

    def fields(self, c, name):
        """Places of a field, seen from class c"""
        r = c.find("fields", name)
        if r is not None:
            return [r]
        return [d.fields[name] for d in self.classes.values() if c in d.mro() and name in d.fields]

    def lift(self, atoms, name):
        """Objects of several classes, or of one that has no such field, are used as if they had the field: it goes to the class that they have in common"""
        cs = [self.classes[x[1]] for x in atoms if kind(x) == "obj"]
        if not cs or any(c.find("methods", name) or c.find("consts", name) is not None or c.find("later", name) is not None for c in cs) or all(c.find("fields", name) is cs[0].find("fields", name) is not None for c in cs):
            return
        base = next((b for b in cs[0].mro() if all(b in c.mro() for c in cs)), None)
        if base is None or base.odd or any(name in c.methods or name in c.consts for c in self.classes.values() if base in c.mro()):
            return
        cell = base.fields.setdefault(name, set())
        self.changed = True
        for c in self.classes.values():
            if c is not base and base in c.mro() and name in c.fields:
                old = c.fields.pop(name)
                if id(old) in self.hints:
                    self.hints.setdefault(id(cell), set()).update(self.hints[id(old)])
                self.gone.append(old)                # (its id must not be used again)
                self.flow(cell, old)

    def e_Attribute(self, e):
        if isinstance(e.value, ast.Name) and e.value.id in self.math and self.cell(e.value.id) is None:
            return {"float"} if e.attr in ("pi", "e", "tau", "inf", "nan") else {("math", e.attr)}
        if isinstance(e.value, ast.Name) and e.value.id in self.ext and self.cell(e.value.id) is None and e.attr in EXTERN[self.ext[e.value.id]]:
            return {("extern", self.ext[e.value.id], e.attr)}
        out = set()
        v = self.ev(e.value)
        if sum(kind(x) == "obj" for x in v) > 1:
            self.lift(v, e.attr)
        for x in v:
            if isinstance(x, tuple) and x[0] in ("obj", "class"):
                c = self.classes[x[1]]
                m, k = c.find("methods", e.attr), c.find("consts", e.attr)
                fs = self.fields(c, e.attr) if x[0] == "obj" else ()
                if fs:
                    out = out.union(*fs)
                elif m:
                    out.add(("method", m.name, ("class", x[1]) if m.of_class else x if x[0] == "obj" and not m.static else None))
                    for d in self.classes.values():  # a class below may have its own
                        if x[0] == "obj" and c in d.mro() and d is not c and e.attr in d.methods:
                            out.add(("method", d.methods[e.attr].name, ("class" if d.methods[e.attr].of_class else "obj", d.name)))
                elif k is not None or c.find("later", e.attr) is not None:
                    out |= self.ev(k) if k is not None else set()
                    out = out.union(*(d.later[e.attr] for d in self.classes.values() if e.attr in d.later and (d in c.mro() or c in d.mro())))
                elif x[0] == "obj" and (below := [d for d in self.classes.values() if c in d.mro() and e.attr in d.methods]):         # only the classes below have it
                    out |= {("method", d.methods[e.attr].name, None if d.methods[e.attr].static else ("class" if d.methods[e.attr].of_class else "obj", d.name)) for d in below}
                else:
                    out |= self.dunno(e, "attribute")
            elif isinstance(x, Site) or x in ("str", "bytes") or kind(x) == "array":
                out.add(("part", x, e.attr))
            elif x != "None":
                out |= self.dunno(e, "attribute")
        return out

    # ---- calls
    def e_Call(self, e):
        if isinstance(e.func, ast.Attribute) and isinstance(e.func.value, ast.Call) and self.f.cls and self.f.cls.base and ast.unparse(e.func.value) in ("super()", f"super({self.f.cls.name}, {(self.f.params or [''])[0]})"):
            m = self.f.cls.base.find("methods", e.func.attr)
            fs = {("method", m.name, ("obj", self.f.cls.name))} if m else {"?"}
        else:
            fs = self.ev(e.func)
        args, kw, out, more = [], {k.arg: self.ev(k.value) for k in e.keywords if k.arg}, set(), None
        for a in e.args:
            v = self.ev(a.value if isinstance(a, ast.Starred) else a)
            if more is not None:                     # after a * of unknown length: anywhere
                more |= self.items(a, v) if isinstance(a, ast.Starred) else v
            elif isinstance(a, ast.Starred):
                ts = [x.find() for x in v if isinstance(x, Site)]
                if len(ts) == len(v) == 1 and ts[0].kind == "tuple":
                    args += map(set, ts[0].items)
                else:
                    more = self.items(a, v)
            else:
                args.append(v)
        for k in e.keywords:
            if k.arg is None:
                more = (more or set()).union(*(x.find().items[1] if isinstance(x, Site) and x.find().kind == "dict" else {"?"} for x in self.ev(k.value)))
        if more is not None:
            args += [set(more) for _ in range(9)]
        for f in fs:
            k = f[0] if isinstance(f, tuple) else "?"
            if k == "func":
                out |= self.call(self.funcs[f[1]], args, kw, e)
            elif k == "class":
                if self.classes[f[1]].list_:
                    s = self.site(e, "list")
                    s.cls = s.cls or f[1]
                    if args:
                        self.flow(s.items[0], self.items(e, args[0]))
                    out.add(s)
                    continue
                m = self.classes[f[1]].find("methods", "__init__")
                if m:
                    self.call(m, [{("obj", f[1])}, *args], kw, e)
                out.add(("obj", f[1]))
            elif k == "method":
                c, _, n = f[1].partition(".")
                out |= self.call(self.classes[c].methods[n], [{f[2]}, *args] if f[2] else args, kw, e)
            elif k == "math":
                r = MATH2.get(f[1], (None, "float"))[-1]
                out.add(FROM_CHECK.get(r, "?") if type(r) is str else "?")
            elif k == "extern":
                r = EXTERN[f[1]][f[2]]
                if f[1] == "heapq" and len(args) == 2:
                    for x in args[0]:
                        if kind(x) == "list":
                            self.flow(x.find().items[0], args[1])
                if r == "array":
                    a = e.args[0] if e.args else None
                    out |= {self.array(a.value)} if isinstance(a, ast.Constant) else self.dunno(e, "array")
                    continue
                out |= self.items(e, args[0]) if r == "item" and args else {"None" if r == NONE else r}
            elif k == "builtin":
                out |= self.builtin(e, f[1], args, kw)
            elif k == "part":
                out |= self.part(e, f[1], f[2], args, kw)
            elif k == "obj" and self.classes[f[1]].find("methods", "__call__"):
                out |= self.call(self.classes[f[1]].find("methods", "__call__"), [{f}, *args], kw, e)
            elif f != "None":
                out |= self.dunno(e, "call")
        return out

    def call(self, f, args, kw, e):
        if not f.plain:
            return self.dunno(e, "*args")
        if self.dead and not f.called:               # only what is really called gets types
            return {("gen", f.name)} if f.gen else set(f.ret)
        if not f.called:
            f.called = self.changed = True
        given = dict(zip(f.params, args)) | kw
        a = f.node.args
        for p, d in [*zip(a.args[len(a.args) - len(a.defaults):], a.defaults), *zip(a.kwonlyargs, a.kw_defaults)]:
            if d is not None:
                k = f.cls.consts.get(d.id) if f.cls and isinstance(d, ast.Name) else None        # a name of the class body
                given[p.arg] = given.get(p.arg, set()) | self.ev(d if k is None else k)
        for p, v in given.items():
            if p in f.params and not self.dead:
                if f.cls and not f.static and p == f.params[0] and not f.of_class:
                    continue
                self.flow(f.env[p], v - {"?"} if f.name in self.seen and self.f is self.main else v)     # what the types at the start of the program are was seen
        return {("gen", f.name)} if f.gen else set(f.ret)

    def builtin(self, e, n, args, kw):
        it = [self.items(e, a) if n in ("min", "max", "sum", "sorted", "list", "set", "frozenset", "tuple", "enumerate", "zip", "reversed", "dict", "any", "all") and not (n in ("min", "max") and len(args) > 1) else a for a in args]
        if n in ("len", "ord", "int", "hash", "id"):
            return {"int"}
        if n == "round":
            return {"int"} if len(args) == 1 else {"float"}
        if n in ("float",):
            return {"float"}
        if n in ("bool", "isinstance", "any", "all", "callable", "hasattr"):
            return {"bool"}
        if n in ("str", "repr", "chr", "hex", "bin", "oct", "format", "input"):
            return {"str"}
        if n == "bytes":
            return {"bytes"}
        if n == "print":
            return {"None"}
        if n == "abs":
            return {"int" if x == "bool" else x for x in args[0]}
        if keys.keyed(e):
            g = e.args[0].generators[0]
            it = [self.items(g.iter, self.ev(g.iter))]
        if n in ("min", "max"):
            return set().union(*it, *kw.values() if "default" in kw else ())
        if n == "sum":
            return {"int" if x == "bool" else x for x in it[0].union(*args[1:])}
        if n == "range":
            return {("iter", frozenset({"int"}))}
        if n in ("sorted", "list"):
            return self.make(e, "list", it[0] if it else set())
        if n in ("set", "frozenset"):
            return self.make(e, n, it[0] if it else set())
        if n == "dict" and not args and not kw:
            return self.make(e, "dict", set(), set())
        if n == "reversed":
            return {("iter", frozenset(it[0]))}
        if n == "tuple" and len(it) == 1 and it[0] <= {"int", "bool", "float", "str"} and len(it[0]) == 1:      # tuple[T, ...]
            return {("many", frozenset(it[0]))}
        if n == "enumerate":
            return {("iter", frozenset(self.make(e, "tuple", {"int"}, it[0])))}
        if n == "zip":
            return {("iter", frozenset(self.make(e, "tuple", *it)))}
        if n == "divmod":
            r = {"float"} if any("float" in a for a in args) else {"int"}
            return self.make(e, "tuple", r, r)
        return self.dunno(e, f"builtin {n}")

    def part(self, e, x, n, args, kw):
        """Method n of a str, bytes or container"""
        if x in ("str", "bytes"):
            t = (STR_METHODS if x == "str" else BYTES_METHODS).get(n)
            if t is None or kw:
                return self.dunno(e, f"{x}.{n}")
            t = t[1]
            if type(t) is str:
                return {FROM_CHECK[t]}
            return self.make(e, t[0], *({FROM_CHECK[u]} for u in t[1:]))
        if kind(x) == "array":
            return {"None"} if n in ("append", "extend", "insert", "remove", "reverse", "byteswap", "clear", "frombytes", "fromlist") else {ELEM[ARRAY[x[2]]][0]} if n == "pop" else {"int"} if n in (
                "index", "count") else {"bytes"} if n == "tobytes" else self.make(e, "list", {ELEM[ARRAY[x[2]]][0]}) if n == "tolist" else self.dunno(e, f"array.{n}")
        x = x.find()
        c = x.items
        if x.kind == "list":
            if n in ("append", "remove", "index", "count"):
                n != "append" or self.flow(c[0], args[0])
                return {"int"} if n in ("index", "count") else {"None"}
            if n == "insert":
                self.flow(c[0], args[1])
            elif n == "extend":
                self.flow(c[0], self.items(e, args[0]))
            elif n == "pop":
                return set(c[0])
            elif n == "copy":
                return self.make(e, "list", c[0]) if x.cls else {x}
            elif n not in ("sort", "reverse", "clear"):
                return self.dunno(e, f"list.{n}")
            return {"None"}
        if x.kind in ("set", "frozenset"):
            if x.kind == "frozenset" and (n in ("add", "pop", "discard", "remove", "clear") or "update" in n):
                return self.dunno(e, f"frozenset.{n}")
            if n == "add":
                self.flow(c[0], args[0])
            elif n in ("update", "symmetric_difference_update"):
                self.flow(c[0], set().union(*(self.items(e, a) for a in args)))
            elif n in ("intersection_update", "difference_update"):
                pass
            elif n == "pop":
                return set(c[0])
            elif n in ("copy", "union", "intersection", "difference", "symmetric_difference"):
                self.flow(c[0], set().union(*(self.items(e, a) for a in args)))
                return {x.find()}
            elif n in ("issubset", "issuperset", "isdisjoint"):
                return {"bool"}
            elif n not in ("discard", "remove", "clear"):
                return self.dunno(e, f"set.{n}")
            return {"None"}
        if x.kind == "dict":
            if n in ("get", "pop", "setdefault"):
                if n == "setdefault":
                    self.flow(c[0], args[0])
                    self.flow(c[1], args[1] if len(args) > 1 else {"None"})
                return set(c[1]) | (args[1] if len(args) > 1 else {"None"} if n != "pop" else set())
            if n in ("items", "keys", "values"):
                return {("iter", frozenset(self.make(e, "tuple", *c) if n == "items" else c[n == "values"]))}
            if n == "copy":
                return {x}
            if n == "update" and len(args) == 1:
                for y in args[0]:
                    if isinstance(y, Site) and y.find().kind == "dict":
                        self.merge(x, y)
                return {"None"}
            if n == "clear":
                return {"None"}
        return self.dunno(e, f"{x.kind}.{n}")

    # ---- statements
    def target(self, t, v):
        if isinstance(t, ast.Name):
            c = self.cell(t.id)
            if c is not None:
                self.flow(c, v)
        elif isinstance(t, (ast.Tuple, ast.List)):
            star = next((k for k, e in enumerate(t.elts) if isinstance(e, ast.Starred)), None)
            if star is not None and isinstance(t.elts[star].value, ast.Name):
                out, after = [set() for _ in t.elts], len(t.elts) - 1 - star
                for x in v:
                    x = x.find() if isinstance(x, Site) else x
                    if isinstance(x, Site) and x.kind == "tuple" and len(x.items) >= len(t.elts) - 1:
                        n = len(x.items) - after
                        for k, i in enumerate(x.items):
                            out[k if k < star else star if k < n else k - n + star + 1] |= i
                    elif x != "None":
                        for o in out:
                            o |= self.items(t, {x})
                for k, (e, o) in enumerate(zip(t.elts, out)):
                    if k != star:
                        self.target(e, o)
                    elif (c := self.cell(e.value.id)) is not None:
                        self.flow(c, {self.make(e, "list", o)})
                return
            for x in v:
                x = x.find() if isinstance(x, Site) else x
                if isinstance(x, Site) and x.kind == "tuple" and len(x.items) == len(t.elts):
                    for a, b in zip(t.elts, x.items):
                        self.target(a, set(b))
                elif x != "None":
                    for a in t.elts:
                        self.target(a, self.items(t, {x}))
        elif isinstance(t, ast.Subscript):
            i = set() if isinstance(t.slice, ast.Slice) else self.ev(t.slice)
            for x in self.ev(t.value):
                if isinstance(x, Site):
                    x = x.find()
                    if x.kind == "dict":
                        self.flow(x.items[0], i)
                        self.flow(x.items[1], v)
                    elif x.kind == "list":
                        self.flow(x.items[0], self.items(t, v) if isinstance(t.slice, ast.Slice) else v)
                elif isinstance(x, tuple) and x[0] == "obj":
                    m = self.classes[x[1]].find("methods", "__setitem__")
                    if m:
                        self.call(m, [{x}, i, v], {}, t)
        elif isinstance(t, ast.Attribute):
            self.lift(self.ev(t.value), t.attr)
            for x in self.ev(t.value):
                if isinstance(x, tuple) and x[0] == "obj":
                    fs = self.fields(self.classes[x[1]], t.attr)
                    for c in fs:
                        self.flow(c, v)
                    if not fs:
                        self.loose.add((x[1], t.attr))
                elif isinstance(x, tuple) and x[0] == "class":
                    self.flow(self.classes[x[1]].later.setdefault(t.attr, set()), v)
                elif x == "?":                       # (setting an attribute of a class itself does no harm)
                    self.loose.add((None, t.attr))
        elif isinstance(t, ast.Starred):
            self.target(t.value, {"?"})

    def body(self, stmts):
        old = self.sure
        for k, s in enumerate(stmts):
            if getattr(s, "fp_gone", False):
                continue
            if isinstance(s, ast.Assign):
                v = self.ev(s.value)
                for t in s.targets:
                    self.target(t, v)
            elif isinstance(s, ast.AugAssign):
                x = copy.copy(s.target)
                x.ctx = ast.Load()
                a, b = self.ev(x), self.ev(s.value)
                lists = {y for y in a if isinstance(y, Site) and y.find().kind == "list"}
                if lists and isinstance(s.op, ast.Add):
                    for y in lists:
                        self.flow(y.find().items[0], self.items(s, b))
                else:
                    self.target(s.target, self.binop(s, a, b, s.op))
            elif isinstance(s, ast.For):
                v = self.items(s.iter, self.ev(s.iter), True)
                before, self.sure = self.sure, self.sure - stores([s])
                self.target(s.target, v)
                self.body(s.body)
                self.body(s.orelse)
                self.sure = before
            elif isinstance(s, ast.If) and (r := self.of_type(s.test)) is not None:
                if r != "later":                     # (nothing is known about x yet)
                    self.body(s.body if r else s.orelse)
            elif isinstance(s, ast.While):
                before, self.sure = self.sure, self.sure - stores([s])
                self.ev(s.test)
                self.under(self.there(s.test)[0], s.body)
                self.body(s.orelse)
                self.sure = before
            elif isinstance(s, ast.If):
                self.ev(s.test)
                yes, no = self.there(s.test)
                self.under(yes, s.body)
                self.under(no, s.orelse)
                more = no if ends(s.body) else yes if s.orelse and ends(s.orelse) else ()
                if more:                             # (for the rest of this block)
                    self.sure |= more - stores(stmts[k + 1:])
            elif isinstance(s, ast.Return):
                self.flow(self.f.ret, self.ev(s.value) if s.value else {"None"})
            elif isinstance(s, ast.Expr):
                self.ev(s.value)
            elif isinstance(s, ast.Assert):
                self.ev(s.test)
            elif isinstance(s, ast.Raise):
                s.exc and self.ev(s.exc)
            elif isinstance(s, ast.Try):
                for h in s.handlers:
                    h.type and self.ev(h.type)
                    h.name and self.target(ast.Name(h.name, ast.Store()), {"?"})
                for b in (s.body, *(h.body for h in s.handlers), s.orelse, s.finalbody):
                    self.body(b)
            elif isinstance(s, ast.With):
                for i in s.items:
                    self.ev(i.context_expr)
                    i.optional_vars and self.target(i.optional_vars, {"?"})
                self.body(s.body)
            elif isinstance(s, ast.FunctionDef):
                self.target(ast.Name(s.name, ast.Store()), {"?"})
        self.sure = old

    # ---- writing the result down
    def show(self, cell, notes=None, depth=0):
        """A set of types as an annotation, or None.  notes: where the annotation says more than was seen"""
        note = notes.append if notes is not None else lambda x: None
        ks = {x.find() if isinstance(x, Site) else x for x in cell}
        if self.mixed and depth and "float" in ks and ks & {"int", "bool"}:
            return "object"
        other = "object" if self.wide and (ks or depth) else None         # when nothing better is found; only operations of Python then
        if depth > 6:
            return other
        none = "None" in ks
        ks.discard("None")
        if not ks:
            return "None" if none else other
        if ks <= {"int", "bool"} and len(ks) == 2:
            note("bool stored as int")
            ks = {"int"}
        if ks <= {"int", "bool", "float"} and "float" in ks and len(ks) > 1:
            note("int stored as float")
            ks = {"float"}
        if all(kind(x) == "func" for x in ks):
            fs = [self.funcs[x[1]] for x in ks]
            ts = {(tuple(self.show(f.env[p], None, depth + 1) for p in f.params), self.show(f.ret, None, depth + 1)) for f in fs}
            ps, r = next(iter(ts))
            return f"Callable[[{', '.join(ps)}], {r}]" + " | None" * none if len(ts) == 1 and r and None not in ps and "object" not in (r, *ps) and all(f.plain and not f.node.args.kwonlyargs and not f.more for f in fs) else other
        if all(isinstance(x, tuple) and x[0] == "obj" for x in ks):
            cs = [list(self.classes[x[1]].mro()) for x in ks]
            c = next((c for c in cs[0] if all(c in m for m in cs)), None)
            t = c and (self.good is None or c.name in self.good) and c.name or None
            if t and len(cs) > 1 and not self.exact and any(self.shown(m[0], n) != self.shown(c, n) for m in cs for n in c.methods if n[:2] == n[-2:] == "__" and n != "__init__"):
                t = other                            # c[i] means different things
        elif len(ks) > 1:
            return other
        else:
            x = next(iter(ks))
            if isinstance(x, Site):
                ts = [self.show(c, notes, depth + 1) for c in x.items]
                if x.kind != "tuple" and self.wide:
                    ts = ["object" if t in ("None", None) else t for t in ts]
                    if x.kind != "list" and ts[0].startswith(("list", "dict", "set", "frozenset")):
                        ts[0] = "object"
                if None in ts or "None" in ts and x.kind != "tuple":
                    return other
                if x.cls == "?":
                    return other
                if x.cls:
                    ts = ["object" if t in SIMPLE or "[" in t else t for t in ts]
                t = f"{x.cls or x.kind}[{', '.join(ts)}]"
            else:
                t = x if x in SIMPLE else f"{x[1]}[{x[2]!r}]" if kind(x) == "array" else None
        return f"{t} | None" if t and none and t != "object" else t or other

    def shown(self, c, name):
        """The types in the signature of a method"""
        f = c.find("methods", name)
        return f and [*(self.show(f.env[p], None, 3) for p in f.params[1:]), self.show(f.ret, None, 3)]

    def usual(self, cell):
        """What a parameter can be: objects of unrelated classes, but only one of them came in the run -> that one.  (Another one: exact mode leaves the call to Python, else a TypeError)"""
        ran = self.hints.get(id(cell), set()) - {"None"}
        if len(ran) == 1 and ran < cell and all(kind(x) == "obj" or x == "None" for x in cell) and self.show(cell) in ("object", None):
            t = ran | cell & {"None"}
            return t if self.show(t) not in ("object", None) else cell
        return cell

    def fresh(self, e):
        """Does e make a new object of which no part is known elsewhere?"""
        return isinstance(e, (ast.List, ast.Dict, ast.ListComp, ast.DictComp, ast.BinOp)) and all(
            not any(isinstance(a, Site) or kind(a) == "obj" or a == "?" for a in self.env.get(n.id, ())) for n in ast.walk(e) if isinstance(n, ast.Name)) and not any(
            isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in ("range", "ord", "len", "float", "int", "min", "max", "abs")) for n in ast.walk(e))

    def annotate(self, exact=False, loose=()):
        """-> (tree with annotations, {place: type}, {place: note}).  loose: functions in which variables that hold values of several types get `object`"""
        tree = copy.deepcopy(self.tree)
        facts, notes = {}, {}
        self.exact = exact
        subs = [c.name for c in self.classes.values() if c.list_]

        def fact(place, cell, opaque=False):
            n = []
            t = self.show(cell, n)
            if t == "object":
                n = ["any object"]
            if opaque and (t is None and (cell or self.wide) or t == "None" and id(cell) in self.opaque):
                t, n = "object", ["any object"]
            facts[place] = t
            if n:
                notes[place] = sorted(set(n))
            return t and ast.parse(t, mode="eval").body

        def func(d, f):
            a = d.args
            certain = numbers(d)
            sizes = only_sizes(d) if f.cls is None and d.name not in self.named else ()
            for k, p in enumerate(a.args + a.kwonlyargs):
                if p.arg in sizes and (t := self.show(self.usual(f.env[p.arg]))) and t.startswith(("list[list", "list[dict", "list[tuple")):       # nobody looks at its items, so nothing has to be converted
                    p.annotation = ast.parse("list[object]", mode="eval").body
                    facts[f"{f.name}({p.arg})"] = "list[object]"
                elif not (f.cls and not f.static and k == 0):
                    cell = self.usual(f.env[p.arg])
                    if "None" in cell and cell - {"None"} <= {"int", "float", "bool"} and p.arg in certain:        # who gives None finds out before the call
                        cell = cell - {"None"}
                    p.annotation = fact(f"{f.name}({p.arg})", cell, True)
            if f.gen:
                t = self.show(f.yields) if f.called else None
                d.returns = ast.parse(f"Iterator[{t}]", mode="eval").body if t and t != "object" and t != "None" else None
            elif f.called and f.ret:
                d.returns = fact(f"{f.name} ->", f.ret) if not {"int", "float"} <= f.ret else ast.Name("object", ast.Load()) if f.name in loose else None
                if f.name in loose and {"int", "bool"} == f.ret:
                    d.returns = ast.Name("object", ast.Load())
            seen = {*f.params, *f.more} | f.globals
            if f.name in loose:
                caught = {h.name for h in ast.walk(d) if isinstance(h, ast.ExceptHandler)}
                for x in sorted(set(f.env) - seen - caught):
                    ks = {y.find() if isinstance(y, Site) else y for y in f.env[x]} - {"None"}
                    if len(ks) > 1 and (self.show(f.env[x]) == "object" or {"int", "float"} <= ks and exact):
                        d.body.insert(1 if ast.get_docstring(d) else 0, ast.copy_location(ast.AnnAssign(ast.Name(x, ast.Store()), ast.Name("object", ast.Load()), None, 1), d.body[0]))
                        facts[f"{f.name}: {x}"] = "object"
                        seen.add(x)
                    elif exact and len(ks) == 1 and isinstance(y := next(iter(ks)), Site) and y.kind == "tuple":
                        self.mixed = True
                        t = self.show(f.env[x])
                        self.mixed = False
                        if t and t != "object" and t != self.show(f.env[x]):
                            d.body.insert(1 if ast.get_docstring(d) else 0, ast.copy_location(ast.AnnAssign(ast.Name(x, ast.Store()), ast.parse(t, mode="eval").body, None, 1), d.body[0]))
                            facts[f"{f.name}: {x}"] = t
                            seen.add(x)
            first = {}                               # `a, b = None, None`: what else they hold is not known there
            for s in ast.walk(d):
                if isinstance(s, ast.Assign) and any(isinstance(t, ast.Tuple) for t in s.targets) and isinstance(s.value, ast.Tuple) and any(isinstance(v, ast.Constant) and v.value is None for v in s.value.elts):
                    first.update(dict.fromkeys(names_stored([s])))
            for x in first:
                if x not in seen and (t := self.show(f.env[x])) and t.endswith("| None"):
                    d.body.insert(1 if ast.get_docstring(d) else 0, ast.copy_location(ast.AnnAssign(ast.Name(x, ast.Store()), fact(f"{f.name}: {x}", f.env[x]), None, 1), d.body[0]))
                    seen.add(x)

            for s in ast.walk(d) if not exact else ():      # a = b = 0, and later they are floats
                if isinstance(s, ast.Assign) and len(s.targets) > 1:
                    for x in (t.id for t in s.targets if isinstance(t, ast.Name)):
                        if x not in seen and len(f.env[x]) > 1 and self.show(f.env[x]) == "float":
                            d.body.insert(1 if ast.get_docstring(d) else 0, ast.copy_location(ast.AnnAssign(ast.Name(x, ast.Store()), fact(f"{f.name}: {x}", f.env[x]), None, 1), d.body[0]))
                            seen.add(x)

            for x, v in f.env.items():               # tuples of any length, but with items of one type
                if x not in {*f.more} | f.globals and len(v) == 1 and kind(y := next(iter(v))) == "many":
                    t = f"tuple[{next(iter(y[1]))}, ...]"
                    if x in f.params:
                        a_ = next(p for p in a.args + a.kwonlyargs if p.arg == x)
                        a_.annotation = ast.parse(t, mode="eval").body
                    elif x not in seen:
                        d.body.insert(1 if ast.get_docstring(d) else 0, ast.copy_location(ast.AnnAssign(ast.Name(x, ast.Store()), ast.parse(t, mode="eval").body, None, 1), d.body[0]))
                        seen.add(x)
                    facts[f"{f.name}: {x}"] = t

            def declare(body):
                for k, s in enumerate(body):
                    if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id not in seen:
                        x = s.targets[0].id
                        seen.add(x)
                        t = self.show(f.env[x])
                        fresh = isinstance(s.value, (ast.List, ast.Dict, ast.Set, ast.BinOp, ast.ListComp, ast.DictComp, ast.SetComp)) or isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name) and s.value.func.id in ("list", "dict", "set", "frozenset", "sorted", *subs)
                        if t and t != "None" and (t.endswith("| None") or t == "float" and len(f.env[x]) > 1 or isinstance(s.value, ast.Tuple) and t.startswith("tuple[") and "float" in t or fresh and t.startswith(("list", "dict", "set", "frozenset", *(f"{c}[" for c in subs)))):
                            body[k] = ast.copy_location(ast.AnnAssign(s.targets[0], fact(f"{f.name}: {x}", f.env[x]), s.value, 1), s)
                    elif not isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                        seen.update(names_stored([s]) if isinstance(s, (ast.Assign, ast.AugAssign, ast.AnnAssign)) else names_stored([s.target]) if isinstance(s, ast.For) else ())
                        for n in ("body", "orelse", "finalbody"):
                            declare(getattr(s, n, []))
            declare(d.body)
        times = {}
        for n in ast.walk(tree):
            for x in [n.id] if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.names if isinstance(n, ast.Global) else ():
                times[x] = times.get(x, 0) + 1
        done = set()
        for k, n in enumerate(tree.body):            # module variables; one that keeps its value may have native storage
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id not in done:
                done.add(n.targets[0].id)
                once = times[n.targets[0].id] == 1
                x = n.targets[0].id
                t = self.show(self.env[x])
                if t and t != "None" and not (once and isinstance(n.value, ast.Constant)):
                    v = n.value
                    if re.search(r"list\[(int|float|bool)\]|dict\[", t) and once and self.fresh(v) and not (exact and "int" in t):      # (exact: Python code may put larger numbers there)
                        v = ast.Call(ast.Name("typed", ast.Load()), [ast.Constant(t), v, ast.Constant(False)], [])
                    tree.body[k] = ast.copy_location(ast.AnnAssign(n.targets[0], fact(x, self.env[x]), v, 1), n)
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                func(n, self.funcs[n.name])
            elif isinstance(n, ast.ClassDef):
                c = self.classes[n.name]
                for m in n.body:
                    if isinstance(m, ast.FunctionDef):
                        func(m, c.methods[m.name])
                fs = []
                for x, cell in c.fields.items():
                    t = fact(f"{c.name}.{x}", cell, True)
                    if t is not None:
                        fs.append(ast.AnnAssign(ast.Name(x, ast.Store()), t, None, 1))
                n.body = [s for s in n.body if not (isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__slots__")]
                n.body[1 if ast.get_docstring(n) else 0:0] = fs
        return ast.fix_missing_locations(tree), facts, notes


Func.called = False


def numbers(d):
    """Parameters that the first statement of the function d calculates with, whatever happens: None fails there"""
    s = next((s for s in d.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), None)
    if not isinstance(s, (ast.Return, ast.Assign, ast.Expr, ast.AnnAssign)) or s.value is None:
        return set()
    out, todo = set(), [s.value]
    while todo:
        e = todo.pop()
        if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Pow)):
            out |= {x.id for x in (e.left, e.right) if isinstance(x, ast.Name)}
        if isinstance(e, (ast.BinOp, ast.Call, ast.Tuple, ast.List, ast.UnaryOp, ast.keyword, ast.Attribute, ast.Subscript)):
            todo += ast.iter_child_nodes(e)
    return out


def only_sizes(d):
    """Parameters of which only the length is used"""
    good = {id(n.args[0]) for n in ast.walk(d) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "len" and len(n.args) == 1}
    return {p.arg for p in d.args.args} - {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and id(n) not in good}


class Untyped(ast.NodeTransformer):
    def visit_AnnAssign(self, n):
        return ast.copy_location(ast.Assign([n.target], n.value), n) if n.value is not None else n


def parsed(src):
    t = ast.parse(src)
    keys.simplify(t)
    return Maps(named(t), {n.name for n in t.body if isinstance(n, ast.FunctionDef)}).visit(t)


def propose(src, seen=None, exact=False):
    """Types for a program -> (source with annotations and @native on what passes the checker, report)

    exact: the program is marked `__fastpy_exact__`, and only functions that always give Python's answer are compiled (see exact.py)."""
    from . import driver
    inf, together, only = Infer(parsed(src), seen), set(), {}
    while (new := inf.not_own()) or (seen and (more := {k: v for k, v in inf.always(seen[1]).items() if k not in only})):
        if new:
            together |= new
        else:
            only |= more
        inf = Infer(parsed(src), seen, together, only)
    good_classes = {c.name for c in inf.classes.values() if not c.odd}
    good_classes = {x for x in good_classes if not any(c in (None, x) and a not in {f for k in inf.classes[x].mro() for f in k.fields} for c, a in inf.loose)}
    good_classes = {x for x in good_classes if all(c.name in good_classes for c in inf.classes[x].mro())}
    loose, banned, why = set(), set(), {}

    def start():
        """Annotations for the present good_classes and loose -> (program, facts, notes, functions to try)"""
        nonlocal good_classes
        while True:
            inf.good = good_classes
            tree, facts, notes = inf.annotate(exact, loose)
            good = {x for x in good_classes if all(facts.get(f"{c.name}.{y}") for c in inf.classes[x].mro() for y in c.fields)}
            if good == good_classes:
                break
            good_classes = good
        left = set()
        for f in inf.all[1:]:
            ps = f.params[1 if f.cls and not f.static else 0:]
            if f.plain and not f.other and (f.called or not ps) and all(facts.get(f"{f.name}({p})") for p in ps) and (f.cls is None or f.cls.name in good_classes):
                left.add(f.name)
        for f in inf.all[1:]:
            if f.name not in left:
                why.setdefault(f.name, "a type was not found" if f.called else "never called")
        if "from __future__" not in src:
            tree.body.insert(1 if ast.get_docstring(tree) else 0, ast.parse("from __future__ import annotations").body[0])
        return ast.unparse(tree), facts, notes, left - banned
    text, facts, notes, left = start()

    def marked(names):
        t = ast.parse(text)
        for n in t.body:
            if isinstance(n, ast.FunctionDef) and n.name in names or isinstance(n, ast.ClassDef) and n.name in good_classes:
                n.decorator_list.append(ast.Name("native", ast.Load()))
        at = next(k for k, n in enumerate(t.body) if isinstance(n, ast.ImportFrom) and n.module == "__future__")
        if exact:
            t.body.insert(at + 1, ast.parse("__fastpy_exact__ = True").body[0])
        t.body.insert(at + 1, ast.parse("from fastpy import native, typed" if "typed(" in text else "from fastpy import native").body[0])
        return ast.unparse(ast.fix_missing_locations(t)) + "\n"

    def only(names):
        """The program with types in these functions only: elsewhere nobody has checked them, and Python code must not depend on them"""
        t = ast.parse(out)
        for c in [t, *(n for n in t.body if isinstance(n, ast.ClassDef))]:
            for d in (n for n in c.body if isinstance(n, ast.FunctionDef)):
                if (f"{c.name}.{d.name}" if c is not t else d.name) not in names:
                    d.returns = None
                    for a in ast.walk(d.args):
                        if isinstance(a, ast.arg):
                            a.annotation = None
                    Untyped().visit(d)
        return ast.unparse(ast.fix_missing_locations(t)) + "\n"
    def callees(name):
        """The functions of the program that `name` may call, as far as their names tell"""
        f = next(f for f in inf.all[1:] if f.name == name)
        names = {n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id for n in ast.walk(f.node) if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))}
        return {x for x in left if x.rpartition(".")[2] in names and x != name}
    from .units import place
    helped = {}                                      # function -> those that it calls whose types are looser because of it (exact mode: a result that is an int may not fit)
    out = tried = marked(left)
    while left:
        out = marked(left)
        t = ast.parse(out)
        funcs, diags, _ = driver.build(t, "x.py", chosen=left, classes=good_classes, soft=True, exact=exact)
        if funcs is not None:
            break
        drop, gone = set(), set()
        for d in (d for d in diags if d.severity == "error"):
            n, c = place(t, d.line)
            if n in left:
                drop.add(n)
                why[n] = str(d).split("]: ", 1)[-1]
            elif c in good_classes:
                gone |= {x for x in good_classes if any(y.name == c for y in inf.classes[x].mro())}
                why.update({x: str(d).split("]: ", 1)[-1] for x in left if x.partition(".")[0] in gone and "." in x and x not in why})
        more = {f: callees(f) - loose for f in drop & loose if exact and f not in helped}
        if not drop and not gone:
            left = set()
        elif any(more.values()):
            helped.update(more)
            loose |= drop | set().union(*more.values())
            text, facts, notes, left = start()
            tried = marked(left | banned)
        elif gone or drop - loose:                   # once more, with other types
            good_classes = good_classes - gone
            banned |= drop & loose
            loose -= {x for f in drop & banned for x in helped.pop(f, ())}
            loose |= drop
            text, facts, notes, left = start()
            tried = marked(left | banned)
        else:
            banned |= drop
            left -= drop
            if undo := {x for f in drop for x in helped.pop(f, ())}:
                loose -= undo
                text, facts, notes, left = start()
                tried = marked(left | banned)
    if not left:                                     # nothing compiled: ordinary Python, only with annotations
        good_classes, out = set(), marked(left)
    else:
        out = only(left)
    return out, dict(facts=facts, notes=notes, why={k: v for k, v in why.items() if k not in left}, compiled=sorted(left), unknown=sorted(inf.unknown), big=sorted(inf.big), rounds=inf.rounds, tried=tried), funcs if left else {}


if __name__ == "__main__":
    out, report, _ = propose(open(sys.argv[1]).read())
    print(out)
    for k in ("compiled", "why", "notes", "unknown", "big"):
        print(f"# {k}: {report[k]}")
