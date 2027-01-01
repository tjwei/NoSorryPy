"""`match` as the `if` that it stands for, before anything else looks at the program.

    match shape:                                 if isinstance(shape, Circle) and shape.r > 0:
        case Circle(r=r) if r > 0:                   r = shape.r
            return r * 2            ----->           return r * 2
        case Square() | None:                    elif isinstance(shape, Square) or shape is None:
            return 0                                 return 0

Python does the rest of a function from the same tree, so it sees the `if` as well.  What would not be the same in all cases stays a `match` (and is left to somebody else): sequences and
mappings, but for `match a, b:`; attributes that are not set in `__init__` or may be properties; names of a case with a guard that are used elsewhere, as Python sets them even if the guard says no.

An object whose `__init__` never ran (made with `__new__`) has no attributes: here that is an AttributeError, in Python the case does not match."""
import ast
import copy

BUILTIN = {"int", "float", "str", "bool", "bytes", "list", "dict", "tuple", "set"}


class No(Exception):
    pass


def simplify(tree):
    """Changes the functions of the module in place"""
    if getattr(tree, "fp_match", False):
        return
    tree.fp_match = True
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    for n in [*tree.body, *(d for c in classes.values() for d in c.body)]:
        if isinstance(n, ast.FunctionDef) and any(isinstance(x, ast.Match) for x in ast.walk(n)):
            Simplify(n, classes, {t.attr for x in ast.walk(tree) if isinstance(x, ast.Delete) for t in x.targets if isinstance(t, ast.Attribute)}).block(n)


def load(x):
    return ast.Name(x, ast.Load())


class Put(ast.NodeTransformer):
    """The names of a pattern become what they stand for"""

    def __init__(self, names):
        self.names = names

    def visit_Name(self, n):
        return ast.copy_location(copy.deepcopy(self.names[n.id]), n) if n.id in self.names and isinstance(n.ctx, ast.Load) else n


class Simplify:
    def __init__(self, f, classes, dropped):
        self.f, self.classes, self.dropped, self.count = f, classes, dropped, 0
        a = f.args
        self.locals = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs]} | {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        self.locals -= {x for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}

    def block(self, n):
        for field in ("body", "orelse", "finalbody"):
            out = []
            for s in getattr(n, field, ()) or ():
                if isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                    out.append(s)
                    continue
                self.block(s)
                for h in [*getattr(s, "handlers", ()), *(s.cases if isinstance(s, ast.Match) else ())]:
                    self.block(h)
                if isinstance(s, ast.Match):
                    try:
                        out += self.match(s)
                        continue
                    except No:
                        pass
                out.append(s)
            if out:
                setattr(n, field, out)

    def tmp(self, e, first):
        self.count += 1
        x = f"case__{self.count}"
        first.append(ast.copy_location(ast.Assign([ast.Name(x, ast.Store())], e), e))
        return load(x)

    def match(self, s):
        first = []
        if isinstance(s.subject, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in s.subject.elts):
            what = [e if isinstance(e, ast.Constant) else self.tmp(e, first) for e in s.subject.elts]
        elif isinstance(s.subject, ast.Name) and s.subject.id in self.locals:
            what = load(s.subject.id)
        else:
            what = self.tmp(s.subject, first)
        rest = []
        for c in reversed(s.cases):
            names = {}
            tests = self.pattern(c.pattern, what, names)
            body = [ast.Assign([ast.Name(x, ast.Store())], copy.deepcopy(e)) for x, e in names.items()]
            if len(body) > 1 and {n.id for e in names.values() for n in ast.walk(e) if isinstance(n, ast.Name)} & set(names):
                raise No                             # (x: y, y: x)
            if c.guard is not None:
                if names and (self.elsewhere(names, c) or any(isinstance(n, (ast.NamedExpr, ast.Lambda, ast.comprehension)) for n in ast.walk(c.guard))
                              or any(isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id == "isinstance") for n in ast.walk(c.guard)) and any(isinstance(n, ast.Attribute) for e in names.values() for n in ast.walk(e))):
                    raise No                         # (the names are read when the guard is; a call in it may change an attribute)
                tests = [*tests, Put(names).visit(copy.deepcopy(c.guard))]
            body += c.body
            if not tests:
                rest = body
            else:
                rest = [ast.copy_location(ast.If(tests[0] if len(tests) == 1 else ast.BoolOp(ast.And(), tests), body, rest), c.pattern)]
        out = [*first, *rest]
        for x in out:
            for n in ast.walk(x):
                if isinstance(n, (ast.expr, ast.stmt)) and not hasattr(n, "lineno"):
                    ast.copy_location(n, s.subject)
        return out or [ast.copy_location(ast.Pass(), s)]

    def elsewhere(self, names, case):
        """Is a name of the case used outside of it, other than in a case that gives it a value of its own first?"""
        for x in names:
            fine = set()
            for m in ast.walk(self.f):
                for c in m.cases if isinstance(m, ast.Match) else ():
                    if c is case or any(isinstance(p, (ast.MatchAs, ast.MatchStar)) and p.name == x or isinstance(p, ast.MatchMapping) and p.rest == x for p in ast.walk(c.pattern)):
                        fine |= {id(n) for n in ast.walk(c)}
            if any(isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Load, ast.Del)) and n.id == x and id(n) not in fine for n in ast.walk(self.f)):
                return True
        return False

    def pattern(self, p, what, names):
        """The tests, all of which have to be true.  names: name -> what it is given then"""
        def bind(x):
            if x in names or isinstance(what, list):
                raise No
            names[x] = what
        if isinstance(p, ast.MatchAs):
            tests = self.pattern(p.pattern, what, names) if p.pattern else []
            if p.name:
                bind(p.name)
            return tests
        if isinstance(p, ast.MatchOr):
            each, given = [], []
            for q in p.patterns:
                given.append({})
                each.append(self.pattern(q, what, given[-1]))
            if any({k: ast.dump(v) for k, v in g.items()} != {k: ast.dump(v) for k, v in given[0].items()} for g in given) or given[0].keys() & names.keys():
                raise No                             # the names are not given the same in all of them
            names.update(given[0])
            if any(not t for t in each):
                return []
            return [ast.BoolOp(ast.Or(), [t[0] if len(t) == 1 else ast.BoolOp(ast.And(), t) for t in each])]
        if isinstance(what, list):                   # match a, b:
            if not isinstance(p, ast.MatchSequence) or any(isinstance(q, ast.MatchStar) for q in p.patterns):
                raise No
            if len(p.patterns) != len(what):
                return [ast.Constant(False)]
            return [t for q, w in zip(p.patterns, what) for t in self.pattern(q, w, names)]
        e = copy.deepcopy(what)
        if isinstance(p, ast.MatchValue):
            return [ast.copy_location(ast.Compare(e, [ast.Eq()], [p.value]), p)]
        if isinstance(p, ast.MatchSingleton):
            return [ast.copy_location(ast.Compare(e, [ast.Is()], [ast.Constant(p.value)]), p)]
        if isinstance(p, ast.MatchClass) and isinstance(p.cls, ast.Name) and p.cls.id not in self.locals:
            c = p.cls.id
            test = ast.copy_location(ast.Call(load("isinstance"), [e, load(c)], []), p)
            if c in BUILTIN and c not in self.classes and len(p.patterns) <= 1 and not p.kwd_attrs:
                return [test, *(self.pattern(p.patterns[0], what, names) if p.patterns else ())]
            if c in self.classes:
                attrs = [*self.order(self.classes[c], len(p.patterns)), *p.kwd_attrs]
                if len(set(attrs)) == len(attrs) and set(attrs) <= self.has(self.classes[c]) - self.computed(self.classes[c]):
                    return [test, *(t for a, q in zip(attrs, [*p.patterns, *p.kwd_patterns]) for t in self.pattern(q, ast.copy_location(ast.Attribute(copy.deepcopy(what), a, ast.Load()), q), names))]
        raise No

    @staticmethod
    def data(c):
        """Is c a class whose __init__ sets all its fields, because it was made for it?"""
        return any(isinstance(d, ast.Name) and d.id in ("dataclass", "native") for d in c.decorator_list) and not c.bases and not any(isinstance(d, ast.FunctionDef) and d.name == "__init__" for d in c.body)

    def base(self, c):
        """The class that c takes from the one it is made from, if c says nothing itself"""
        if len(c.bases) == 1 and not c.keywords and isinstance(c.bases[0], ast.Name) and all(isinstance(d, ast.Name) and d.id == "native" for d in c.decorator_list):
            b = self.classes.get(c.bases[0].id)
            return b if b is not c else None

    def computed(self, c, seen=()):
        """The names that c itself or a class above it defines: such an attribute may be a property"""
        out = {d.name for d in c.body if isinstance(d, (ast.FunctionDef, ast.ClassDef))} | {t.id for s in c.body if isinstance(s, ast.Assign) for n in s.targets for t in ast.walk(n) if isinstance(t, ast.Name)}
        if c.keywords or c.name in seen or out & {"__getattribute__", "__getattr__", "__setattr__", "__class__"}:
            raise No
        for b in c.bases:
            if not isinstance(b, ast.Name) or b.id not in self.classes:
                raise No
            out |= self.computed(self.classes[b.id], (*seen, c.name))
        return out

    def order(self, c, n):
        """The attributes that stand for n positions"""
        if not n:
            return []
        for s in c.body:
            if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__match_args__" for t in s.targets):
                if isinstance(s.value, ast.Tuple) and all(isinstance(e, ast.Constant) and type(e.value) is str for e in s.value.elts) and len(s.value.elts) >= n:
                    return [e.value for e in s.value.elts[:n]]
                raise No
        if (b := self.base(c)) is not None:
            return self.order(b, n)
        fields = [s.target.id for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
        if self.data(c) and any(d.id == "dataclass" for d in c.decorator_list if isinstance(d, ast.Name)) and len(fields) >= n:
            return fields[:n]
        raise No

    def has(self, c):
        """The attributes that every object of c has from the beginning"""
        if self.data(c):
            return {s.target.id for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)} - self.dropped
        init = next((d for d in c.body if isinstance(d, ast.FunctionDef) and d.name == "__init__"), None)
        if init is None and (b := self.base(c)) is not None:
            return self.has(b)
        out = set()
        for s in init.body if init and init.args.args else ():
            if any(isinstance(n, ast.Return) for n in ast.walk(s)):
                break
            for t in s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) and s.value else ():
                for a in t.elts if isinstance(t, ast.Tuple) else [t]:
                    if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name) and a.value.id == init.args.args[0].arg:
                        out.add(a.attr)
        return out - self.dropped
