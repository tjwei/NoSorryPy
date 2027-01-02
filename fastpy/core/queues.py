"""q = deque() as a list and the place where it begins, where nobody can tell.

    q = deque([a])                        q = [a]; $q = 0
    while q:                              while len(q) > $q:
        x = q.popleft()           ->          if len(q) <= $q: raise IndexError("pop from an empty deque")
        q.append(y)                           $q = $q + 1; x = q[$q - 1]; if type(q) is list: q[$q - 1] = None
                                              if $q > 99 and $q + $q > len(q): del q[:$q]; $q = 0
                                              q.append(y)

The statement with None lets the object go when Python would; the compiler leaves it out where the list holds numbers.  At most as many places are empty as there
are items (and 99), so that each item is moved twice at most on average.  As in defaults.py this is the same if each use of the variable is one of those in `allowed`."""
import ast

from . import defaults
from .defaults import LOOKERS, at

NEEDS = {"len", "list", "type", "IndexError"}
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def made(e, known):
    """deque(...) -> the list that it is at first, or None"""
    if not (isinstance(e, ast.Call) and ast.unparse(e.func) in known and len(e.args) < 2 and not e.keywords) or e.args and isinstance(e.args[0], ast.Starred):
        return None
    return ast.List([], ast.Load()) if not e.args else e.args[0] if isinstance(e.args[0], (ast.List, ast.ListComp)) else ast.Call(ast.Name("list", ast.Load()), e.args, [])


class Uses:
    """The variables of the function f that can be lists: {name: [the statements that make one]}"""

    def __init__(self, f, known, taken):
        self.parent = {id(c): n for n in ast.walk(f) for c in ast.iter_child_nodes(n)}
        self.f, self.found, self.keep = f, {}, [f]
        a = f.args
        params = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]}
        names = [n for n in ast.walk(f) if isinstance(n, ast.Name)]
        self.taken = taken = taken | params | {n.id for n in names if not isinstance(n.ctx, ast.Load)}
        if ({k.partition(".")[0] for k in known} | NEEDS) & taken or any(n.id in ("locals", "vars", "eval", "exec") for n in names):
            return
        inner = {n.id for d in ast.walk(f) if d is not f and isinstance(d, (*SCOPES, ast.GeneratorExp)) for n in ast.walk(d) if isinstance(n, ast.Name)}
        shared = {x for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
        stores = {}
        for s in ast.walk(f):
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) or isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
                x = (s.targets[0] if isinstance(s, ast.Assign) else s.target).id
                new = made(s.value, known) if s.value is not None else None
                stores.setdefault(x, []).append(s if new is not None and not any(isinstance(n, ast.Name) and n.id == x for n in ast.walk(s.value)) else None)
        for x, ss in stores.items():
            mine = [n for n in names if n.id == x]
            if None not in ss and x not in inner | shared | params and sum(not isinstance(n.ctx, ast.Load) for n in mine) == len(ss) and all(isinstance(n.ctx, ast.Store) or self.allowed(n) for n in mine):
                self.found[x] = ss

    swap = defaults.Uses.swap

    def within(self, t, x, *but):
        return any(isinstance(n, ast.Name) and n.id == x and n not in but for n in ast.walk(t))

    def allowed(self, n):
        """-> how the variable is used here, or None"""
        if not isinstance(n.ctx, ast.Load):
            return None
        p = self.parent[id(n)]
        q = self.parent.get(id(p))
        r = self.parent.get(id(q))
        if isinstance(p, ast.Attribute) and isinstance(q, ast.Call) and q.func is p and not q.keywords and not any(isinstance(a, ast.Starred) for a in q.args):
            if p.attr in ("append", "extend") and len(q.args) == 1 and isinstance(r, ast.Expr):
                return p.attr
            if p.attr == "clear" and not q.args and isinstance(r, ast.Expr):
                return "clear"
            if p.attr in ("popleft", "pop") and not q.args:
                if isinstance(r, ast.Expr) or isinstance(r, ast.Assign) and not any(self.within(t, n.id) for t in r.targets) or isinstance(r, ast.AnnAssign) and isinstance(r.target, ast.Name):
                    return p.attr
                s = self.parent.get(id(r))           # q.append(q.popleft())
                if isinstance(r, ast.Call) and isinstance(s, ast.Expr) and r.args == [q] and not r.keywords and isinstance(r.func, ast.Attribute) and r.func.attr == "append" and isinstance(r.func.value, ast.Name):
                    return p.attr
            return None
        if isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id in LOOKERS - self.taken and p.args == [n] and not p.keywords:
            return "len" if p.func.id == "len" else "true" if p.func.id == "bool" else "all" if p.func.id not in ("dict", "enumerate") else None
        if isinstance(p, ast.Compare) and len(p.ops) == 1 and isinstance(p.ops[0], (ast.In, ast.NotIn)) and p.comparators[0] is n and not self.within(p.left, n.id):
            return "all"
        if isinstance(p, ast.For) and p.iter is n and not any(self.within(s, n.id) for s in p.body):
            return "all"
        if isinstance(p, ast.comprehension) and isinstance(q, (ast.ListComp, ast.SetComp, ast.DictComp)) and p is q.generators[0] and p.iter is n and not self.within(q, n.id, n):
            return "all"
        c, t = n, p                                  # `while q and ...`: only whether it is empty
        while isinstance(t, ast.BoolOp):
            c, t = t, self.parent[id(t)]
        if isinstance(t, (ast.If, ast.While, ast.IfExp, ast.Assert)) and t.test is c or isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not) or isinstance(t, ast.comprehension) and c in t.ifs:
            return "true"
        return None


def rewrite(u):
    """Makes the variables that `Uses` has found lists, in the syntax tree itself"""
    todo = [(n, u.allowed(n)) for n in ast.walk(u.f) if isinstance(n, ast.Name) and n.id in u.found and isinstance(n.ctx, ast.Load)]
    L, before, after = ast.Load, {}, {}
    for x, ss in u.found.items():
        for s in ss:
            s.value = at(made(s.value, {ast.unparse(s.value.func)}), s.value)
            if isinstance(s, ast.AnnAssign) and isinstance(s.annotation, ast.Subscript):
                s.annotation = at(ast.Subscript(ast.Name("list", L()), s.annotation.slice, L()), s.annotation)
            elif isinstance(s, ast.AnnAssign):
                s.annotation = at(ast.Name("list", L()), s.annotation)
            after.setdefault(id(s), []).append(at(ast.parse(f"{'H'} = 0").body[0], s))
            after[id(s)][-1].targets[0].id = f"${x}"
    for n, how in todo:
        x, h, p = n.id, f"${n.id}", u.parent[id(n)]
        name = lambda y: ast.Name(y, L())
        code = lambda text: [at(named(s, x, h), n) for s in ast.parse(text).body]
        value = lambda text: at(named(ast.parse(text, mode="eval").body, x, h), n)
        if how in ("append", "extend"):
            continue
        if how in ("len", "true"):
            u.swap(p if isinstance(p, ast.Call) else n, value("len(Q) - H" if how == "len" else "len(Q) > H"))
        elif how == "all":
            u.swap(n, value("Q[H:]"))
        else:
            q = u.parent[id(p)]
            s = q
            while not isinstance(s, ast.stmt):
                s = u.parent[id(s)]
            if how == "clear":
                after.setdefault(id(s), []).extend(code("H = 0"))
                continue
            test = code("if len(Q) <= H: raise IndexError('pop from an empty deque')")
            if how == "pop":
                before.setdefault(id(s), []).extend(test)
                continue
            before.setdefault(id(s), []).extend([*test, *code("H = H + 1")])
            u.swap(q, value("Q[H - 1]"))
            gone = code("if type(Q) is list: Q[H - 1] = None")
            gone[0].fp_gone = True
            after.setdefault(id(s), []).extend([*gone, *code("if H > 99 and H + H > len(Q):\n    del Q[:H]\n    H = 0")])
    for b in [n for n in ast.walk(u.f)]:
        for _, v in ast.iter_fields(b):
            if isinstance(v, list) and any(id(s) in before or id(s) in after for s in v if isinstance(s, ast.stmt)):
                v[:] = [y for s in v for y in [*before.pop(id(s), ()), s, *after.pop(id(s), ())]]


def named(t, x, h):
    """Q and H in the tree t are the variables x and h"""
    for n in ast.walk(t):
        if isinstance(n, ast.Delete):
            n.fp_front = True
        if isinstance(n, ast.BinOp):
            n.fp_fits = True                         # (no list has 2**62 items)
        if isinstance(n, ast.Name):
            n.id = {"Q": x, "H": h}.get(n.id, n.id)
        for a in ("lineno", "col_offset", "end_lineno", "end_col_offset"):
            n.__dict__.pop(a, None)
    return t
