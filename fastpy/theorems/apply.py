"""Finds the places where a theorem can be used, and what is compiled there instead.

The checker calls find() for each expression whose type it knows; the lowering (Lower.by_theorem) makes the code: `after`, and if that has no value
because a number does not fit, an exception is raised or it gives up, what was written.  That is right since `before` changes nothing."""
import ast
import itertools

from .rules import Rule, library

COMP = {ast.ListComp: "list", ast.SetComp: "set"}
_number = itertools.count()


class GiveUp(ast.stmt):
    """`raise GiveUp` in a rule"""
    _fields = ()


class Answer(ast.stmt):
    """`return` in a rule"""
    _fields = "value",


class Use:
    """A theorem in one place of a program"""

    def __init__(self, rule, found, node):
        self.rule, self.found, self.node = rule, found, node             # (the node is kept: others know it by its id)
        self.local = f"$th{next(_number)}_"
        self.values = [v for v in found.values()]    # the parts of the program that stand for its parameters
        names = {}

        def new(n):
            if isinstance(n, ast.Name):
                if n.id in rule.items:
                    return found[n.id]
                if n.id in rule.locals or n.id in rule.params:
                    return ast.Name(self.local + n.id, n.ctx)
                return ast.Name(n.id, n.ctx)
            if isinstance(n, ast.Raise):
                return GiveUp()
            if isinstance(n, ast.Return):
                return Answer(new(n.value))
            kids = {f: [new(x) if isinstance(x, ast.AST) else x for x in v] if isinstance(v, list) else new(v) if isinstance(v, ast.AST) else v for f, v in ast.iter_fields(n)}
            return type(n)(**kids)
        body = [new(s) for s in rule.after.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        first = [ast.Assign([ast.Name(self.local + x, ast.Store())], v) for x, v in found.items() if x not in rule.items]
        self.body = first + body
        self.names = {self.local + x for x in rule.locals | set(rule.params) - rule.items}
        mine = {id(n) for v in self.values for n in ast.walk(v)}

        def place(n):                                # (errors and tracebacks speak of the line of the program)
            if id(n) in mine:
                return
            ast.copy_location(n, node)
            for c in ast.iter_child_nodes(n):
                place(c)
        for s in self.body:
            place(s)


def generator(e):
    """The comprehension e as a generator"""
    return ast.copy_location(ast.GeneratorExp(e.elt, e.generators), e)


def match(p, e, rule, found, made):
    """Is the expression e the pattern p?  found: {parameter: what stands for it}"""
    if isinstance(p, ast.Name) and p.id in rule.params:
        if p.id in found:
            return False
        if isinstance(e, ast.Starred):
            return False
        found[p.id] = e
        return True
    if isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id in ("list", "set") and COMP.get(type(e)) == p.func.id:
        if id(e) not in made:
            made[id(e)] = generator(e), e
        return match(p.args[0], made[id(e)][0], rule, found, made)
    if type(p) is not type(e):
        return False
    if isinstance(p, ast.Constant):
        return type(p.value) is type(e.value) and p.value == e.value
    if isinstance(p, ast.Call) and (e.keywords or len(e.args) != len(p.args)):
        return False
    for f in p._fields:
        a, b = getattr(p, f), getattr(e, f, None)
        if isinstance(a, list):
            if len(a) != len(b) or not all(match(x, y, rule, found, made) if isinstance(x, ast.AST) else x == y for x, y in zip(a, b)):
                return False
        elif isinstance(a, ast.AST):
            if not isinstance(b, ast.AST) or not match(a, b, rule, found, made):
                return False
        elif f in ("id", "attr") and a != b:
            return False
    return True


def shape(p):
    """What the outside of an expression has to be, so that most rules need no closer look"""
    return type(p), p.func.id if isinstance(p, ast.Call) and isinstance(p.func, ast.Name) else None


def candidates(e, made):
    """(rule, {parameter: expression}) for the theorems whose left side is e"""
    k = shape(e)
    for r in library().values():
        if isinstance(r, Rule) and shape(r.pattern) == k:
            found = {}
            if match(r.pattern, e, r, found, made) and not all(isinstance(x, ast.Constant) for x in found.values()):       # (2 ** 32 is a constant)
                yield r, found


def total(e):
    """Does computing e certainly raise nothing?  (A number that does not fit is no exception of Python.)"""
    if isinstance(e, (ast.Constant, ast.Name)):
        return True
    if isinstance(e, ast.BinOp):
        if isinstance(e.op, (ast.Mod, ast.FloorDiv, ast.LShift, ast.RShift)):
            return isinstance(e.right, ast.Constant) and type(e.right.value) is int and e.right.value > 0 and total(e.left)
        return isinstance(e.op, (ast.Add, ast.Sub, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)) and total(e.left) and total(e.right)
    if isinstance(e, ast.UnaryOp):
        return total(e.operand)
    if isinstance(e, ast.BoolOp):
        return all(map(total, e.values))
    if isinstance(e, ast.Compare):
        return all(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.Is, ast.IsNot)) for o in e.ops) and all(map(total, [e.left, *e.comparators]))
    if isinstance(e, ast.IfExp):
        return total(e.test) and total(e.body) and total(e.orelse)
    if isinstance(e, ast.GeneratorExp):
        return total(e.elt) and all(isinstance(g.target, ast.Name) and total(g.iter) and all(map(total, g.ifs)) for g in e.generators)
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id in ("range", "len", "abs") and not e.keywords:
        return len(e.args) < 3 and all(map(total, e.args))
    return False
