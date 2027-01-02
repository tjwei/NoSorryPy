"""Values with which nobody can tell 1 from 1.0.

In exact mode an int stays an int where a float is annotated (Module.strict_float): Python would print 2 and not 2.0, so Python has to go on from there.  But

    def scale(self, k: float): return Vector(k * self.x, k * self.y)            v.scale(-1)

gives the same for -1 and -1.0, because k is only multiplied by floats.  For every int n with |n| <= 2**53 and every float y, Python computes n + y, n - y, n * y, n / y and
n < y by making a float of n first, or as if it did.  So the variable v is blind if each use of it is
  - calculated (+ - * and v / y) with something that is a float for certain,
  - compared, tested (if v:), or given to a function of math that makes a float of it,
  - stored in a float field of a native class, which holds a float anyway,
  - the argument for a parameter that is blind, or given to another variable that is blind.
The last makes it a property of the whole program: the largest set for which all this holds is what remains when those are taken away for which it does not.

Two of them together are no float: 1 * 1 is an int.  But a sum is an int that is as large as the float, if one of the two is 0: 0 + n = n, and 0.0 + 0.0 is not -0.0.
So there are three levels: FLOATING (Python has a float), ZERO (a float or the int 0) and SMALL (a float or an int with |n| <= 2**53), and ZERO + ZERO is ZERO, ZERO + SMALL is
SMALL, and nobody may tell these sums from floats either.  (No product: 0 * -1 is 0, and 0.0 * -1.0 is -0.0.)

A float for certain is more than a float here.  In w - f() the value of f() is a float as long as this code runs; but f may return an int, and then Python goes on from there, with
0.0 for w where it would have 0, and 0.0 - 0 is not 0 - 0.  So what stands beside such a value has to be a float whatever happens (`certain`): not what a call gives, which may even
be another function by then.  With a companion it need not: that tells Python what w is.

What a function returns is looked at by others.  A call whose value is used in these ways goes to a second version of the function, in which `return 0` gives 0.0:

    def force(self, p: P) -> float:                 total += node.force(p)
        if self.mass == 0: return 0

Everybody else, above all Python, calls the first one.

A variable that starts with an int constant and is blind but for some uses, like `total` in

    total: float = 0
    for x in xs: total += x
    return total

gets a companion that tells whether Python has the int there.  Only the other uses look at it, and give the int to Python.
Whether |n| <= 2**53 is tested where the int is given, if it is no constant."""
import ast
import copy

from .ir import BOOL, FLOAT, INT

CALCULATED = (ast.Add, ast.Sub, ast.Mult)
SUMS = (ast.Add, ast.Sub)
COMPARED = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
FLOATS = {"sqrt", "sin", "cos", "tan", "exp", "atan", "asin", "acos", "atan2", "hypot", "fabs", "log"}            # functions of math that give a float, and the same one for 1 and 1.0
LOOKS = {"locals", "vars", "eval", "exec", "dir", "globals"}
FLOATING, ZERO, SMALL, OTHER = range(4)              # OTHER: nothing is known about it
VIEW = "$float"                                      # the name of the second version


def plain(name):
    return name.rpartition(".")[2]


def number(e):
    """The value of an int constant that is small enough, or None"""
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub) and isinstance(e.operand, ast.Constant) and type(e.operand.value) is int:
        return -e.operand.value if e.operand.value <= 2**53 else None
    return e.value if isinstance(e, ast.Constant) and type(e.value) is int and abs(e.value) <= 2**53 else None


def row(e):
    return isinstance(e, ast.Tuple) and not any(isinstance(x, ast.Starred) for x in e.elts)


def pairs(value, target):
    """What is assigned to what.  A target that is a tuple stays one if the value is no tuple with items to see"""
    if row(value) and row(target) and len(value.elts) == len(target.elts):
        for v, t in zip(value.elts, target.elts):
            yield from pairs(v, t)
    else:
        yield value, target


def parts(t):
    """The types in a result"""
    return t[1:] if isinstance(t, tuple) and t and t[0] == "tuple" else (t,)


class Function:
    """What the source says about a function, for both of its versions"""

    def __init__(self, m, s):
        self.m, self.s, node = m, s, s.node
        self.parent = {id(c): n for n in ast.walk(node) for c in ast.iter_child_nodes(n)}
        inner = {id(n) for d in ast.walk(node) if d is not node and isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp))
                 for n in ast.walk(d)}
        every = list(ast.walk(node))
        names = [n for n in every if isinstance(n, ast.Name)]
        shared = {x for n in every if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names} | {n.id for n in names if id(n) in inner}
        self.params = {p for p, _ in s.params}
        vs = {} if s.gen or any(n.id in LOOKS for n in names) else {**s.locals, **dict(s.params)}
        self.vars = {x for x, t in vs.items() if t == FLOAT and x not in shared}
        self.vars_in_order = [x for x in vs if x in self.vars]
        self.loads, self.changed, self.sources = ({x: [] for x in self.vars} for _ in range(3))
        self.calls = [n for n in every if isinstance(n, ast.Call) and id(n) not in inner]
        self.returns = [n.value for n in every if isinstance(n, ast.Return) and n.value is not None and id(n) not in inner] if not s.gen else []
        self.given = [p for n in every if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and id(n) not in inner for t in targets(n) for p in pairs(n.value, t)]
        # variables that get values in other ways than by assignment; those of a `for` over a list of floats are floats
        known_ = {id(t) for _, t in self.given} | {id(x) for _, t in self.given if row(t) for x in t.elts} | {
            id(n.target) for n in every if isinstance(n, ast.For) and m.types.get(id(n.iter)) == ("list", FLOAT)} | {id(n.target) for n in every if isinstance(n, (ast.AugAssign, ast.AnnAssign))}
        self.strange = {n.id for n in names if isinstance(n.ctx, ast.Store) and id(n) not in known_}
        self.ints = {}                               # {id: an int that goes where a float is announced}
        for v, t in self.given:
            if isinstance(t, ast.Name) and t.id in self.vars:
                self.sources[t.id].append((v, 0))
                self.slot(v)
            elif row(t):
                for k, x in enumerate(t.elts):
                    if isinstance(x, ast.Name) and x.id in self.vars:
                        self.sources[x.id].append((v, k))
            elif field(m, t):
                self.slot(v)
        for v in self.returns:
            for x, t in zip(v.elts, parts(s.ret)) if row(v) else [(v, s.ret)]:
                if t == FLOAT:
                    self.slot(x)
        self.constants = {(id(v), t.id) for v, t in self.given if isinstance(t, ast.Name) and t.id in self.vars and number(v) is not None}
        self.starts = {x for _, x in self.constants} - self.params             # total: float = 0
        for n in names:
            if n.id in self.vars:
                p = self.parent[id(n)]
                if isinstance(p, ast.AugAssign) and p.target is n:
                    self.changed[n.id].append(p)
                elif isinstance(n.ctx, ast.Load):
                    self.loads[n.id].append(n)
                elif not isinstance(n.ctx, ast.Store):
                    self.loads[n.id].append(None)    # del x

    def slot(self, e):
        if isinstance(e, ast.IfExp) and self.m.types.get(id(e)) == FLOAT:
            self.slot(e.body)
            self.slot(e.orelse)
        elif self.m.types.get(id(e)) in (INT, BOOL):
            self.ints[id(e)] = e

    def may_give_int(self, among):
        """Is it worth to have a second version?"""
        return FLOAT in parts(self.s.ret) and bool(self.returns) and (bool(self.starts) or any(id(x) in self.ints for v in self.returns for x in ast.walk(v)) or any(
            how[0] == "func" and how[1].name in among for how in (self.m.calls.get(id(c), ("",)) for c in self.calls)))


def targets(s):
    return s.targets if isinstance(s, ast.Assign) else [s.target]


def field(m, t):
    """Is t a float field of a native class?"""
    return isinstance(t, ast.Attribute) and m.types.get(id(t)) == FLOAT and isinstance(c := m.types.get(id(t.value)), tuple) and c[0] == "obj" and t.attr in m.classes[c[1]].fields


class Proof:
    """blind: {(version of a function, variable)}, half: those with a companion, calls: {(version, id of a call)}: those that go to a second version,
    ints: {(version, id)}: the ints that may become floats, looked: {(version, id)}: uses of variables with a companion that look at it.
    Everything is in there at first, and what breaks a rule is taken away until nothing does; only this last state counts."""

    def __init__(self, m):
        self.m = m
        fs = self.fs = {n: Function(m, s) for n, s in m.funcs.items() if s.node is not None and isinstance(s.node, ast.FunctionDef)}
        named = {}
        for n, s in m.funcs.items():
            if s.cls:
                named.setdefault(plain(n), []).append(s)
        below = lambda a, b: a.cls in b.cls.mro()
        self.family = {n: [o for o in named[plain(n)] if below(s, o) or below(o, s)] for n, s in m.funcs.items() if s.cls}         # a call may reach each of these
        second, old = set(), None
        alone = {n for n, f in fs.items() if not f.s.gen and n not in m.boxed and (not f.s.cls or len(self.family[n]) == 1)}
        while second != old:
            old, second = second, {n for n in alone if fs[n].may_give_int(second)}
        self.views = {**{n: (f, False) for n, f in fs.items()}, **{n + VIEW: (fs[n], True) for n in second}}
        self.blind = {(v, x) for v, (f, _) in self.views.items() for x in f.vars}
        self.calls = {(v, id(c)) for v, (f, _) in self.views.items() for c in f.calls if (how := m.calls.get(id(c), ("",)))[0] == "func" and how[1].name in second}
        self.callee = {i: m.calls[i][1].name for _, i in self.calls}
        self.ints = {(v, i) for v, (f, _) in self.views.items() for i in f.ints}
        self.half, self.looked = set(), set()
        self.sites = {}                              # {(function, parameter): [(version, the function around it, what is given)]}
        for v, (f, _) in self.views.items():
            for c in ast.walk(f.s.node):
                how = m.calls.get(id(c), ("",)) if isinstance(c, ast.Call) else ("",)
                s, given = (how[1], how[2] if len(how) > 2 else ()) if how[0] in ("func", "super") else (how[2], how[3]) if how[0] == "new" and how[2] is not None else (None, ())
                for a, k in zip(given, range(len(s.params) - len(given), len(s.params))) if s else ():
                    for o in self.family.get(s.name, [s]):
                        if k < len(o.params):
                            self.sites.setdefault((o.name, o.params[k][0]), []).append((v, f, a))
        self.asked = set()                           # parameters for which the program has an int somewhere
        for f in fs.values():
            for c in f.calls:
                how = m.calls.get(id(c), ("",))
                s, given = (how[1], how[2] if len(how) > 2 else ()) if how[0] in ("func", "super") else (how[2], how[3]) if how[0] == "new" and how[2] is not None else (None, ())
                self.asked |= {(s.name, p) for a, (p, _) in zip(given, s.params[len(s.params) - len(given):]) if isinstance(a, ast.AST) and m.types.get(id(a)) in (INT, BOOL)} if s else set()
        while True:
            self.levels()
            if not self.step():
                break

    def levels(self):
        """What the variables and the results of second versions may be, given what is in the sets"""
        self.floats = {(v, x) for v, (f, _) in self.views.items() for x in f.vars if x not in f.strange and not (x in f.params and (v, x) in self.blind)}
        while bad := {(v, x) for v, x in self.floats if not self.always(v, x)}:
            self.floats -= bad
        self.of = {(v, x): SMALL if x in f.params and (v, x) in self.blind else FLOATING for v, (f, _) in self.views.items() for x in f.vars}
        self.result = {v: [FLOATING] * len(parts(f.s.ret)) for v, (f, second) in self.views.items() if second}
        again = True
        while again:
            again = False
            for v, (f, second) in self.views.items():
                for x in f.vars:
                    new = self.of[v, x]
                    if (v, x) in self.half:
                        new = max([new, *(ZERO if number(e) == 0 else SMALL for e, _ in f.sources[x] if (id(e), x) in f.constants and (v, id(e)) in self.ints)])
                    elif (v, x) in self.blind:
                        for e, k in f.sources[x]:
                            new = max(new, self.part(v, f, e, k))
                        for s in f.changed[x]:
                            new = max(new, known(self.total(s.op, new, self.level(v, f, s.value))))
                    if new != self.of[v, x]:
                        self.of[v, x], again = new, True
                for e in f.returns if second else ():
                    for k in range(len(self.result[v])):
                        new = max(self.result[v][k], self.part(v, f, e, k))
                        if new != self.result[v][k]:
                            self.result[v][k], again = new, True

    def always(self, v, x):
        """Is x a float for certain, if those in self.floats are?"""
        f = self.views[v][0]
        return all(not isinstance(self.m.types.get(id(e)), tuple) and self.certain(v, f, e) for e, _ in f.sources[x]) and (
            x not in f.params or all(isinstance(a, ast.AST) and self.certain(w, g, a) for w, g, a in self.sites.get((f.s.name, x), ())))

    def certain(self, v, f, e):
        """Has Python a float here, whatever happens before?"""
        if isinstance(e, ast.Constant):
            return type(e.value) is float
        if self.m.types.get(id(e)) != FLOAT:
            return False
        if isinstance(e, ast.Name):
            return (v, e.id) in self.floats
        if isinstance(e, ast.BinOp):
            return isinstance(e.op, ast.Div) or isinstance(e.op, CALCULATED) and (self.certain(v, f, e.left) or self.certain(v, f, e.right))
        if isinstance(e, ast.UnaryOp):
            return isinstance(e.op, ast.USub) and self.certain(v, f, e.operand)
        if isinstance(e, ast.IfExp):
            return self.certain(v, f, e.body) and self.certain(v, f, e.orelse)
        if isinstance(e, ast.Attribute):
            return field(self.m, e)
        if isinstance(e, ast.Subscript):
            return self.m.types.get(id(e.value)) == ("list", FLOAT)
        how = self.m.calls.get(id(e), ("",)) if isinstance(e, ast.Call) else ("",)
        return how[0] == "math" and how[1] in FLOATS

    def part(self, v, f, e, k):
        """The level of the item k of e, or of e itself.  (What has the type float here and does not come from one of the ints is one in Python too.)"""
        if row(e) and k < len(e.elts):
            e, k = e.elts[k], 0
        if isinstance(self.m.types.get(id(e)), tuple):
            return self.result[self.m.calls[id(e)][1].name + VIEW][k] if (v, id(e)) in self.calls else FLOATING
        return known(self.level(v, f, e))

    def total(self, op, a, b):
        if isinstance(op, ast.Div):
            return FLOATING
        if not isinstance(op, CALCULATED):
            return OTHER
        if a == FLOATING or b == FLOATING:
            return FLOATING
        return max(a, b) if isinstance(op, SUMS) and OTHER not in (a, b) and ZERO in (a, b) else OTHER

    def level(self, v, f, e):
        t = self.m.types.get(id(e))
        if id(e) in f.ints:
            if (v, id(e)) not in self.ints:
                return FLOATING                      # Python goes on there
            return ZERO if number(e) == 0 else SMALL
        if isinstance(e, ast.Constant) and type(e.value) is float:
            return FLOATING
        if (n := number(e)) is not None:
            return SMALL if n else ZERO
        if t != FLOAT:
            return OTHER
        if isinstance(e, ast.Name):
            return OTHER if e.id not in f.vars else FLOATING if (v, id(e)) in self.looked else self.of[v, e.id]
        if isinstance(e, ast.BinOp):
            return self.total(e.op, self.level(v, f, e.left), self.level(v, f, e.right))
        if isinstance(e, ast.UnaryOp):
            return FLOATING if isinstance(e.op, ast.USub) and self.level(v, f, e.operand) == FLOATING else OTHER
        if isinstance(e, ast.IfExp):
            return max(self.level(v, f, e.body), self.level(v, f, e.orelse))
        if isinstance(e, ast.Attribute):
            return FLOATING if field(self.m, e) else OTHER
        if isinstance(e, ast.Subscript):
            return FLOATING if self.m.types.get(id(e.value)) == ("list", FLOAT) else OTHER
        how = self.m.calls.get(id(e), ("",)) if isinstance(e, ast.Call) else ("",)
        if (v, id(e)) in self.calls:
            return self.result[how[1].name + VIEW][0]
        return FLOATING if how[0] == "math" and how[1] in FLOATS or how[0] in ("func", "super") and how[1].ret == FLOAT else OTHER

    def into(self, v, f, e, t):
        """May e, which is no float for certain, go to the target t?"""
        if isinstance(t, ast.Name):
            return (v, t.id) in self.blind or (v, t.id) in self.half and (id(e), t.id) in f.constants
        return field(self.m, t)

    def same(self, v, f, n, exact=None):
        """Does this use of a value give the same for 1 and 1.0?  exact: it is a variable with a companion"""
        if exact is None:
            exact = isinstance(n, ast.Name) and (v, n.id) in self.half
        if n is None:
            return False
        p, second = f.parent[id(n)], self.views[v][1]
        if isinstance(p, ast.BinOp):
            a, b = self.level(v, f, p.left), self.level(v, f, p.right)
            if (b if p.left is n else a) == FLOATING and exact or self.certain(v, f, p.right if p.left is n else p.left):
                return isinstance(p.op, (*CALCULATED, ast.Div) if p.left is n else CALCULATED)
            return self.total(p.op, a, b) in (ZERO, SMALL) and self.same(v, f, p, False)
        if isinstance(p, ast.Compare):
            return len(p.ops) == 1 and isinstance(p.ops[0], COMPARED) and (
                self.m.types.get(id(o := p.comparators[0] if p.left is n else p.left)) == FLOAT or self.level(v, f, o) != OTHER)
        if isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.Not) or isinstance(p, (ast.If, ast.While, ast.IfExp)) and p.test is n or isinstance(p, ast.Expr):
            return True
        if isinstance(p, ast.IfExp):
            return self.same(v, f, p, exact)
        top, place = p, n
        while row(top):
            top, place = f.parent[id(top)], top
        if isinstance(top, (ast.Assign, ast.AnnAssign)) and top.value is place:
            if row(n) or isinstance(self.m.types.get(id(n)), tuple):                # a call that gives a tuple
                r = self.result[self.m.calls[id(n)][1].name + VIEW] if (v, id(n)) in self.calls else ()
                return bool(r) and place is n and all(row(t) and len(t.elts) == len(r) and all(k == FLOATING or self.into(v, f, n, x) for x, k in zip(t.elts, r)) for t in targets(top))
            to = [t for s in targets(top) for e, t in pairs(top.value, s) if e is n]
            return len(to) == len(targets(top)) and all(self.into(v, f, n, t) for t in to)
        if isinstance(top, ast.Return):
            ts = parts(f.s.ret)
            return second and (place is n or place is p and len(p.elts) == len(ts) and isinstance(f.s.ret, tuple) and FLOAT == ts[next(k for k, x in enumerate(p.elts) if x is n)])
        if isinstance(p, ast.AugAssign):             # y += x
            if not isinstance(p.op, CALCULATED):
                return False
            if not isinstance(p.target, ast.Name):
                return field(self.m, p.target)
            y = v, p.target.id
            return p.target.id in f.vars and (y in self.floats or exact and self.of[y] == FLOATING and y not in self.half or y in self.blind and self.total(p.op, self.of[y], self.level(v, f, n)) in (ZERO, SMALL))
        if isinstance(p, ast.keyword):
            p = f.parent[id(p)]
        if isinstance(p, ast.Call) and p.func is not n:
            how = self.m.calls.get(id(p), ("",))
            if how[0] == "math":
                return how[1] in FLOATS
            return any(a is n for a in self.arguments(how, VIEW if (v, id(p)) in self.calls else ""))
        return False

    def arguments(self, how, view):
        """The arguments of a call that are for a blind parameter.  how: what the checker found out about the call"""
        if how[0] not in ("func", "super", "new"):
            return []
        if how[0] == "new":
            s, given = how[2], how[3]
            if s is None:                            # the class has no __init__: the arguments go into the fields
                return [a for a in given if isinstance(a, ast.AST)]
        else:
            s, given = how[1], how[2] if len(how) > 2 else ()
        ps = s.params[len(s.params) - len(given):]
        return [a for a, (p, _) in zip(given, ps) if (s.name + view, p) in self.blind and isinstance(a, ast.AST)]

    def step(self):
        """Takes away what breaks a rule -> was there anything?  Calls first: then the other one of the two in x + f() can stay"""
        useless = {(v, i) for v, i in self.calls if not any(self.result[self.callee[i] + VIEW])}
        bad = {}
        for v, (f, _) in self.views.items():         # (one in each function: the innermost, then the ones around it may stay)
            bad.update({v: (v, id(c)) for c in f.calls if (v, id(c)) in self.calls and (v, id(c)) not in useless and not self.same(v, f, c)})
        if bad or useless:
            self.calls -= useless | set(bad.values())
            return True
        bad = {(v, i) for v, (f, _) in self.views.items() for i, e in f.ints.items() if (v, i) in self.ints and not self.same(v, f, e)}
        if bad:
            self.ints -= bad
            return True
        gone, looked = set(), set()
        for v, (f, _) in self.views.items():
            for x in f.vars:
                if self.of[v, x] == FLOATING and x not in f.params:
                    continue
                wrong = {(v, id(u)) for u in f.loads[x] if u is None or (v, id(u)) not in self.looked and not self.same(v, f, u)}
                if (v, x) in self.half:
                    if None in f.loads[x] or not all(isinstance(s.op, (*CALCULATED, ast.Div)) and self.level(v, f, s.value) == FLOATING for s in f.changed[x]):
                        gone.add((v, x))
                    looked |= wrong
                elif (v, x) in self.blind and (wrong or not self.stays(v, f, x)):
                    gone.add((v, x))
        for n, ss in self.family.items():
            for k, (p, _) in enumerate(self.m.funcs[n].params) if len(ss) > 1 else ():
                if (n, p) in self.blind and any(len(o.params) <= k or o.params[k][0] != p or (o.name, p) not in self.blind for o in ss):
                    gone.add((n, p))
        for v, x in self.enough(gone):
            if (v, x) in self.blind and x in self.views[v][0].starts:
                self.half.add((v, x))
            else:
                self.half.discard((v, x))
            self.blind.discard((v, x))
        self.looked |= looked
        return bool(gone or looked)


    def stays(self, v, f, x):
        """Can nobody tell either after each x += ...?"""
        return all(isinstance(s.op, (*CALCULATED, ast.Div)) and self.certain(v, f, s.value) or self.total(s.op, self.of[v, x], self.level(v, f, s.value)) in (ZERO, SMALL) for s in f.changed[x])

    def enough(self, gone):
        """In k * x only one of the two has to be a float for certain: those of `gone` that break a rule whatever the others are, or else one in each function"""
        groups = {}
        for v, x in gone:
            groups.setdefault(v, []).append(x)
        out = []
        for v, xs in groups.items():
            f, old, floats = self.views[v][0], self.of, self.floats
            if len(xs) > 1:
                always = []
                for x in xs:
                    self.of = {**old, **{(v, y): FLOATING for y in xs if y != x}}
                    self.floats = floats | {(v, y) for y in xs if y != x}
                    if (v, x) in self.half or None in f.loads[x] or not all((v, id(u)) in self.looked or self.same(v, f, u) for u in f.loads[x]) or not self.stays(v, f, x):
                        always.append(x)
                self.of, self.floats = old, floats
                order = list(f.vars_in_order)
                xs = always or [max(xs, key=lambda x: (x in f.params and (v, x) not in self.asked, order.index(x)))]
            out += [(v, x) for x in xs]
        return out


def known(k):
    return FLOATING if k == OTHER else k


def find(m):
    """Puts what was found into the Module, and the second versions that are called into m.views"""
    m.blind, m.blind_values, m.half, m.looked, m.near_calls, m.views = set(), set(), set(), set(), set(), {}
    if not m.strict_float:
        return
    p = Proof(m)
    m.blind, m.blind_values, m.looked = p.blind, p.ints, p.looked
    m.half = {(v, x) for v, x in p.half if p.of[v, x] != FLOATING}
    m.near_calls = p.calls
    todo = [v for v, (_, second) in p.views.items() if not second]
    while todo:                                      # those that are called, also by each other
        v = todo.pop()
        for c in p.views[v][0].calls:
            if (v, id(c)) in p.calls and (n := m.calls[id(c)][1].name) + VIEW not in m.views:
                s = m.views[n + VIEW] = copy.copy(m.funcs[n])
                s.view = n + VIEW
                todo.append(s.view)
