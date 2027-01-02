"""Variables with which nobody can tell 1 from 1.0.

In exact mode an int stays an int where a float is annotated (Module.strict_float): Python would print 2 and not 2.0, so Python has to go on from there.  But

    def scale(self, k: float): return Vector(k * self.x, k * self.y)            v.scale(-1)

gives the same for -1 and -1.0, because k is only multiplied by floats.  For every int n with |n| <= 2**53 and every float y, Python computes n + y, n - y, n * y, n / y and
n < y by making a float of n first, or as if it did.  So the variable v is blind if each use of it is
  - calculated (+ - * and v / y) or compared with something that is a float for certain,
  - tested (if v:), or given to a function of math that makes a float of it,
  - stored in a float field of a native class, which holds a float anyway,
  - the argument for a parameter that is blind.
The last makes it a property of the whole program: the largest set for which all this holds is what remains when those are taken away for which it does not.
A variable that starts with an int constant and is blind but for some uses, like `total` in

    total: float = 0
    for x in xs: total += x
    return total

gets a companion that tells whether Python has the int there.  Only the other uses look at it, and give the int to Python.
Two of them together are no float: 1 * 1 is an int.  Whether |n| <= 2**53 is tested where the int is given, if it is no constant."""
import ast

from .ir import BOOL, FLOAT, INT

CALCULATED = (ast.Add, ast.Sub, ast.Mult)
COMPARED = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
FLOATS = {"sqrt", "sin", "cos", "tan", "exp", "atan", "asin", "acos", "atan2", "hypot", "fabs", "log"}            # functions of math that give a float, and the same one for 1 and 1.0
LOOKS = {"locals", "vars", "eval", "exec", "dir", "globals"}


def plain(name):
    return name.rpartition(".")[2]


class Function:
    def __init__(self, m, s):
        self.m, self.s, node = m, s, s.node
        self.parent = {id(c): n for n in ast.walk(node) for c in ast.iter_child_nodes(n)}
        inner = {id(n) for d in ast.walk(node) if d is not node and isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp))
                 for n in ast.walk(d)}
        names = [n for n in ast.walk(node) if isinstance(n, ast.Name)]
        shared = {x for n in ast.walk(node) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names} | {n.id for n in names if id(n) in inner}
        vs = {} if s.gen or any(n.id in LOOKS for n in names) else {**s.locals, **dict(s.params)}
        self.vars = {x for x, t in vs.items() if t == FLOAT and x not in shared}
        ints = [n for n in ast.walk(node) if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Constant) and type(n.value.value) is int and abs(n.value.value) <= 2**53]
        self.constants = {id(n.value) for n in ints}
        self.starts = {t.id for n in ints for t in targets(n) if isinstance(t, ast.Name) and t.id in self.vars} - {p for p, _ in s.params}         # total: float = 0
        self.loads, self.changed = {x: [] for x in self.vars}, {x: [] for x in self.vars}
        for n in names:
            if n.id in self.vars:
                p = self.parent[id(n)]
                if isinstance(p, ast.AugAssign) and p.target is n:
                    self.changed[n.id].append(p)
                elif isinstance(n.ctx, ast.Load):
                    self.loads[n.id].append(n)
                elif not isinstance(n.ctx, ast.Store):
                    self.loads[n.id].append(None)    # del x


def find(m):
    """-> {(name of a function, variable)}: the blind ones; the ids of ints that are assigned to them, to the next ones, or to float fields;
    {(name of a function, variable)}: those that are blind but for some uses; the ids of these uses"""
    fs = {n: Function(m, s) for n, s in m.funcs.items() if s.node is not None and isinstance(s.node, ast.FunctionDef)}
    half = {(n, x) for n, f in fs.items() for x in f.starts}
    while True:
        blind = largest(m, fs, half)
        bad = {(n, x) for n, x in half if (n, x) not in blind and not changes(m, fs[n], x, blind | half)}
        if not bad:
            break
        half -= bad
    half -= blind
    ok = blind | half
    values = {id(n.value) for f in fs.values() for n in ast.walk(f.s.node) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None
              and all(isinstance(t, ast.Name) and ((f.s.name, t.id) in blind or (f.s.name, t.id) in half and id(n.value) in f.constants) or field(m, t) for t in targets(n))}
    return blind, values, half, {id(u) for (n, x) in half for u in fs[n].loads[x] if not same(m, fs[n], u, ok, blind)}


def targets(s):
    return s.targets if isinstance(s, ast.Assign) else [s.target]


def largest(m, fs, half):
    blind = {(n, x) for n, f in fs.items() for x in f.vars}
    methods = {}                                     # a call may reach each method with that name
    for n, s in m.funcs.items():
        if s.cls:
            methods.setdefault(plain(n), []).append(s)
    while True:
        gone = {(n, x) for n, x in blind if not changes(m, fs[n], x, blind | half) or not all(same(m, fs[n], u, blind | half, blind) for u in fs[n].loads[x])}
        for ss in methods.values():
            for s in ss:
                for k, (p, _) in enumerate(s.params):
                    if len(ss) > 1 and (s.name, p) in blind and any(len(o.params) <= k or o.params[k][0] != p or (o.name, p) not in blind for o in ss):
                        gone.add((s.name, p))
        if not gone:
            return blind
        blind -= gone


def field(m, t):
    """Is t a float field of a native class?"""
    return isinstance(t, ast.Attribute) and m.types.get(id(t)) == FLOAT and isinstance(c := m.types.get(id(t.value)), tuple) and c[0] == "obj" and t.attr in m.classes[c[1]].fields


def sure(m, f, e, unsure):
    """Is the value of e a float for certain?  unsure: the variables that may have an int in Python"""
    if isinstance(e, ast.Constant):
        return type(e.value) is float
    if m.types.get(id(e)) != FLOAT:
        return False
    if isinstance(e, ast.Name):
        return e.id in f.vars and (f.s.name, e.id) not in unsure
    if isinstance(e, ast.BinOp):
        return isinstance(e.op, ast.Div) or isinstance(e.op, CALCULATED) and (sure(m, f, e.left, unsure) or sure(m, f, e.right, unsure))
    if isinstance(e, ast.UnaryOp):
        return isinstance(e.op, ast.USub) and sure(m, f, e.operand, unsure)
    if isinstance(e, ast.Attribute):
        return field(m, e)
    how = m.calls.get(id(e), ("",)) if isinstance(e, ast.Call) else ("",)
    return how[0] == "math" and how[1] in FLOATS or how[0] in ("func", "super") and how[1].ret == FLOAT


def changes(m, f, x, unsure):
    """Is x a float after each x += ...?"""
    return all(isinstance(s.op, (*CALCULATED, ast.Div)) and sure(m, f, s.value, unsure) for s in f.changed[x])


def same(m, f, n, unsure, blind=None):
    """Does this use of a variable give the same for 1 and 1.0?"""
    if n is None:
        return False
    p = f.parent[id(n)]
    if isinstance(p, ast.BinOp):
        left = p.left is n
        return isinstance(p.op, (*CALCULATED, ast.Div) if left else CALCULATED) and sure(m, f, p.right if left else p.left, unsure)
    if isinstance(p, ast.Compare):
        return len(p.ops) == 1 and isinstance(p.ops[0], COMPARED) and sure(m, f, p.comparators[0] if p.left is n else p.left, unsure)
    if isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.Not) or isinstance(p, (ast.If, ast.While)) and p.test is n:
        return True
    if isinstance(p, ast.Assign):
        return all(field(m, t) for t in p.targets)
    if isinstance(p, ast.AnnAssign):
        return field(m, p.target)
    if isinstance(p, ast.AugAssign):                 # y += x
        return isinstance(p.op, CALCULATED) and (field(m, p.target) or isinstance(p.target, ast.Name) and p.target.id in f.vars and (f.s.name, p.target.id) not in unsure)
    if isinstance(p, ast.keyword):
        p = f.parent[id(p)]
    if isinstance(p, ast.Call) and p.func is not n:
        how = m.calls.get(id(p), ("",))
        if how[0] == "math":
            return how[1] in FLOATS
        return blind is not None and any(a is n for a in arguments(m, how, blind))
    return False


def arguments(m, how, blind):
    """The arguments of a call that are for a blind parameter.  how: what the checker found out about the call"""
    if how[0] not in ("func", "super", "new"):
        return []
    if how[0] == "new":
        s, given = how[2], how[3]
        if s is None:                                # the class has no __init__: the arguments go into the fields
            return [a for a in given if isinstance(a, ast.AST)]
    else:
        s, given = how[1], how[2] if len(how) > 2 else ()
    ps = s.params[len(s.params) - len(given):]
    return [a for a, (p, _) in zip(given, ps) if (s.name, p) in blind and isinstance(a, ast.AST)]
