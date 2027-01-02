"""sorted(xs, key=...), min, max and xs.sort with a key.

The expression of the key is compiled where it stands, as that of a generator is.  That is how it is written for everything that looks at the syntax tree:

    sorted(xs, key=lambda x: E, reverse=r)      ->      sorted((E for x in xs), reverse=r, key'=1)

which still means the items of xs in the order of their keys: what makes code for it knows that (check.py, lower.py: `keyed`), and what hands a tree to CPython calls `back`."""
import ast
import copy

MARK = "key'"
OWN = "'"
PLAIN = {"str", "int", "float", "abs", "len", "ord", "chr", "repr", "bool"}
SIMPLE = {"int", "float", "str", "bool", "bytes"}


def keyed(e):
    """Is this call one that was written with a key?"""
    return any(k.arg == MARK for k in e.keywords)


def stored(d):
    return {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(d) if isinstance(n, ast.arg)}


class Kinds:
    """What is a list or a dict for sure in the function d: it is said to be one, or is only ever given new ones"""

    def __init__(self, d):
        self.said = {a.arg: a.annotation for a in ast.walk(d.args) if isinstance(a, ast.arg) and a.annotation}
        self.given, self.odd = {}, {a.arg for a in ast.walk(d.args) if isinstance(a, ast.arg) and not a.annotation}
        fine = set()
        for n in ast.walk(d):
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                self.said[n.target.id] = n.annotation
                fine.add(id(n.target))
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        self.given.setdefault(t.id, []).append(n.value)
                        fine.add(id(t))
        self.odd |= {n.id for n in ast.walk(d) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) not in fine}
        self.odd |= {n.name for n in ast.walk(d) if isinstance(n, (ast.ExceptHandler, ast.FunctionDef, ast.ClassDef)) and n.name}
        self.odd |= {x for n in ast.walk(d) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}

    def is_a(self, x, what, taken):
        if x in self.said:
            a = self.said[x]
            return x not in self.odd and isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id == what
        new = {"list": (ast.List, ast.ListComp), "dict": (ast.Dict, ast.DictComp)}[what]
        return x not in self.odd and bool(self.given.get(x)) and all(
            isinstance(v, new) or isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in (what, "sorted" if what == "list" else what) and v.func.id not in taken for v in self.given[x])

    def simple(self, x):
        """Nothing that could hold a list"""
        a = self.said.get(x)
        return x not in self.odd and isinstance(a, ast.Name) and a.id in SIMPLE


class Keys(ast.NodeTransformer):
    def __init__(self, d, taken, funcs):
        self.taken, self.kinds = taken | stored(d), Kinds(d)
        self.funcs, self.found = funcs - stored(d), False

    def scope(self, n):
        """Inside of these CPython does the work"""
        return n

    visit_Lambda = visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = scope

    def key(self, k):
        """(the variable, the expression, how it was written) for the key k, or None"""
        from .inner import eaten
        if isinstance(k, ast.Lambda):
            a = k.args
            k.body = self.visit(k.body)
            odd, fine = (ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await, ast.NamedExpr, ast.GeneratorExp), eaten(k.body)
            if len(a.args) != 1 or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or any(isinstance(n, odd) and id(n) not in fine for n in ast.walk(k.body)):
                return None
            x = a.args[0].arg
            if any(isinstance(n, ast.Name) and n.id == x and not isinstance(n.ctx, ast.Load) for n in ast.walk(k.body)):
                return None
            return x, k.body, 1
        x = ast.Name("_item", ast.Load())
        if isinstance(k, ast.Name) and (k.id in PLAIN and k.id not in self.taken or k.id in self.funcs):
            return "_item", ast.Call(k, [x], []), 2
        if isinstance(k, ast.Attribute) and k.attr == "get" and isinstance(k.value, ast.Name) and self.kinds.is_a(k.value.id, "dict", self.taken):
            return "_item", ast.Call(k, [x], []), 2
        return None

    def alone(self, x, e):
        """Does e look at nothing but x and numbers?  (list.sort: the list is empty while the keys are made, and another name may stand for it)"""
        for n in ast.walk(e):
            if isinstance(n, ast.Name) and n.id != x and not (n.id in PLAIN | {"min", "max", "sum"} and n.id not in self.taken or self.kinds.simple(n.id)):
                return False
        return True

    def visit_Call(self, e):
        self.generic_visit(e)
        f, kw = e.func, {k.arg: k.value for k in e.keywords}
        if "key" not in kw or None in kw or len(kw) != len(e.keywords):
            return e
        if isinstance(f, ast.Name) and f.id in ("sorted", "min", "max") and f.id not in self.taken and len(e.args) == 1 and not isinstance(e.args[0], ast.Starred):
            xs, more = e.args[0], {"reverse"} if f.id == "sorted" else set()
        elif isinstance(f, ast.Attribute) and f.attr == "sort" and isinstance(f.value, ast.Name) and not e.args and self.kinds.is_a(f.value.id, "list", self.taken):
            xs, more = ast.copy_location(ast.Name(f.value.id, ast.Load()), f.value), {"reverse"}
        else:
            return e
        if set(kw) - more - {"key"} or not isinstance(kw.get("reverse", ast.Constant(False)), (ast.Constant, ast.Name)):
            return e
        if isinstance(kw["key"], ast.Constant) and kw["key"].value is None:
            if isinstance(f, ast.Attribute) or f.id == "sorted":
                e.keywords = [k for k in e.keywords if k.arg != "key"]
                self.found = True
            return e
        k = self.key(kw["key"])
        if k is None or isinstance(f, ast.Attribute) and not self.alone(k[0], k[1]):
            return e
        x, body, how = k
        if how == 1:                                 # a name of its own: the function may have another x
            for n in ast.walk(body):
                if isinstance(n, ast.Name) and n.id == x:
                    n.id = OWN + x
            x = OWN + x
        gen = ast.GeneratorExp(body, [ast.comprehension(ast.Name(x, ast.Store()), xs, [], 0)])
        for n in ast.walk(gen):
            if "lineno" in n._attributes and not hasattr(n, "lineno"):
                ast.copy_location(n, kw["key"])
        e.args = [gen]
        e.keywords = [k for k in e.keywords if k.arg != "key"] + [ast.copy_location(ast.keyword(MARK, ast.copy_location(ast.Constant(how), kw["key"])), kw["key"])]
        self.found = True
        return e


def simplify(tree):
    """Changes the functions of the module in place"""
    if getattr(tree, "fp_keys", False):
        return
    tree.fp_keys = True
    if not any(isinstance(n, ast.keyword) and n.arg == "key" for n in ast.walk(tree)):
        return
    k = known(tree)
    for d in [*tree.body, *(d for c in tree.body if isinstance(c, ast.ClassDef) for d in c.body)]:
        if isinstance(d, ast.FunctionDef):
            write(d, k)


def known(tree):
    """(the names that the module gives a value, its functions)"""
    top = {n.id for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.ClassDef)) for n in ast.walk(s) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {
        (a.asname or a.name).split(".")[0] for s in ast.walk(tree) if isinstance(s, (ast.Import, ast.ImportFrom)) for a in s.names} | {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {
        x for n in ast.walk(tree) if isinstance(n, ast.Global) for x in n.names}
    return top, {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


def write(d, known):
    k = Keys(d, *known)
    d.body = [k.visit(s) for s in d.body]


class Back(ast.NodeTransformer):
    def visit_Call(self, e):
        if keyed(e):
            how = next(k.value.value for k in e.keywords if k.arg == MARK)
            g = e.args[0]
            x, xs = g.generators[0].target.id, g.generators[0].iter
            if how == 1:
                for n in ast.walk(g.elt):
                    if isinstance(n, ast.Name) and n.id == x:
                        n.id = x[len(OWN):]
                x = x[len(OWN):]
            k = ast.copy_location(g.elt.func if how == 2 else ast.Lambda(ast.arguments([], [ast.copy_location(ast.arg(x), g)], None, [], [], None, []), g.elt), g)
            e = ast.copy_location(ast.Call(e.func, [] if isinstance(e.func, ast.Attribute) else [xs], [ast.copy_location(ast.keyword("key", k), g), *(y for y in e.keywords if y.arg != MARK)]), e)
        return self.generic_visit(e)


def undo(tree, d):
    """Writes the function d of the module as it was.  -> was there something to do?"""
    if not any(isinstance(n, ast.keyword) and n.arg == MARK for n in ast.walk(d)):
        return False
    d.body = [Back().visit(s) for s in d.body]
    forget(tree, d)
    return True


def redo(tree, d):
    write(d, known(tree))
    forget(tree, d)


def forget(tree, d):
    """inner.py has made something of what was there before"""
    for done in tree.__dict__.get("fp_inner", {}).values():
        done.pop(id(d), None)


def back(tree):
    """The tree as it was written, for CPython"""
    if not any(isinstance(n, ast.keyword) and n.arg == MARK for n in ast.walk(tree)):
        return tree
    return Back().visit(copy.deepcopy(tree))
