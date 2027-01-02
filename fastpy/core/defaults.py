"""d = defaultdict(list) as an ordinary dict, where nobody can tell.

    d = defaultdict(int)                          d = {}
    for w in words: d[w] += 1          ->         for w in words: d[w] = d.get(w, 0) + 1
    return d                                      return defaultdict(int, d)

and d[k] that is read becomes d.setdefault(k, []).  All that is known about dicts is then known about these, and Python can go on in the middle, because it does
so with the same syntax tree.  That is the same if nobody sees the dict itself before the function returns it: each use of the variable is one of those in `allowed`,
and only `d = defaultdict(...)` gives it a value, each time with the same factory.

The same for c = Counter(): there c[k] that is read becomes c.get(k, 0), and Counter(x for ...) a loop that counts."""
import ast
import collections
import copy

FACTORIES = {"int": "0", "float": "0.0", "str": "''", "list": "[]", "set": "set()", "dict": "{}", "tuple": "()", "bool": "False"}
LOOKERS = {"len", "sorted", "list", "tuple", "set", "frozenset", "sum", "min", "max", "any", "all", "dict", "enumerate", "bool"}         # they look at the keys, and keep no dict
METHODS = {"get", "items", "keys", "values", "pop", "setdefault", "clear", "popitem", "update"}
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
EMPTY = {"int", "float", "str", "tuple", "bool"}     # these cannot be changed: d[k] += v is d[k] = d.get(k, 0) + v


def names_of(tree, what="defaultdict"):
    """What the module calls collections.defaultdict: {"defaultdict", "collections.defaultdict"}"""
    out = set()
    for s in tree.body:
        if isinstance(s, ast.ImportFrom) and s.module == "collections" and not s.level:
            out |= {a.asname or a.name for a in s.names if a.name == what}
        elif isinstance(s, ast.Import):
            out |= {(a.asname or a.name) + "." + what for a in s.names if a.name == "collections"}
    return out


COUNTER = "Counter"
SHOWN = {"most_common", "total", "elements", "copy"}       # Python does these, with a Counter made for it
WRITTEN = (ast.List, ast.ListComp, ast.GeneratorExp)     # certainly no mapping, whose numbers would be taken


def factory(e, known, taken, counters=()):
    """defaultdict(F) -> (F as it is written, the value it makes, can that not be changed?), or None"""
    if isinstance(e, ast.Call) and ast.unparse(e.func) in counters:
        return (COUNTER, "0", True) if not e.keywords and (not e.args or len(e.args) == 1 and isinstance(e.args[0], WRITTEN)) else None
    if not (isinstance(e, ast.Call) and ast.unparse(e.func) in known and len(e.args) == 1 and not e.keywords):
        return None
    f = e.args[0]
    if isinstance(f, ast.Name) and f.id in FACTORIES and f.id not in taken:
        return f.id, FACTORIES[f.id], f.id in EMPTY
    if isinstance(f, ast.Lambda) and not f.args.args and not f.args.vararg and not f.args.kwarg and not f.args.kwonlyargs and isinstance(f.body, ast.Constant) and type(f.body.value) in (int, float, str, bool):
        return ast.unparse(f), ast.unparse(f.body), True
    return None


def simple(e):
    """May e be evaluated twice, and a little later?"""
    return isinstance(e, (ast.Name, ast.Constant)) or isinstance(e, ast.Tuple) and all(map(simple, e.elts))


def quiet(e, d):
    """Does evaluating e neither look at the dict d nor call anything?"""
    return not any(isinstance(n, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom, ast.NamedExpr, ast.Attribute, ast.Subscript)) and not isinstance(n, ast.Attribute)
                   or isinstance(n, ast.Name) and n.id == d for n in ast.walk(e))


class Uses:
    """The variables of the function f that can be ordinary dicts: {name: (factory, value, can it not be changed?)}"""

    def __init__(self, f, known, taken, counters=frozenset()):
        self.parent = {id(c): n for n in ast.walk(f) for c in ast.iter_child_nodes(n)}
        self.f, self.found, self.keep, self.name, self.counter = f, {}, [f], min(known, key=len, default=None), min(counters, key=len, default=None)
        # keep: the ids stay valid
        a = f.args
        params = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]}
        names = [n for n in ast.walk(f) if isinstance(n, ast.Name)]
        taken = taken | params | {n.id for n in names if not isinstance(n.ctx, ast.Load)}
        if {k.partition(".")[0] for k in known | counters} & taken or any(n.id in ("locals", "vars", "eval", "exec") for n in names):
            return
        inner = {n.id for d in ast.walk(f) if d is not f and isinstance(d, SCOPES) for n in ast.walk(d) if isinstance(n, ast.Name)}
        shared = {x for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
        self.taken = taken
        self.tries = any(isinstance(n, (ast.Try, ast.TryStar, ast.With)) for n in ast.walk(f))
        made = collections.defaultdict(list)
        for s in ast.walk(f):
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) or isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
                x = (s.targets[0] if isinstance(s, ast.Assign) else s.target).id
                old = s.value is None or any(isinstance(n, ast.Name) and n.id == x for n in ast.walk(s.value))
                made[x].append(None if old else factory(s.value, known, taken, counters))
        for x, hows in made.items():
            mine = [n for n in names if n.id == x]
            if None in hows or len(set(hows)) != 1 or x in inner | shared | params or sum(isinstance(n.ctx, ast.Store) for n in mine) != len(hows):
                continue
            if all(isinstance(n.ctx, ast.Store) or self.allowed(n, hows[0]) for n in mine):
                self.found[x] = hows[0]

    def replace(self, s, *new):
        """The statement s becomes these"""
        p = self.parent[id(s)]
        for _, v in ast.iter_fields(p):
            if isinstance(v, list) and any(x is s for x in v):
                k = next(k for k, x in enumerate(v) if x is s)
                v[k:k + 1] = new
        for x in new:
            self.parent[id(x)] = p
            for n in ast.walk(x):
                for c in ast.iter_child_nodes(n):
                    self.parent[id(c)] = n
            self.keep.append(x)

    def swap(self, old, new):
        """The expression `old` becomes `new`"""
        p = self.parent[id(old)]
        replaced(p, old, new)
        self.parent[id(new)] = p
        for n in ast.walk(new):
            for c in ast.iter_child_nodes(n):
                self.parent[id(c)] = n
        self.keep += [old, new]

    def allowed(self, n, how):
        p = self.parent[id(n)]
        q = self.parent.get(id(p))
        if not isinstance(n.ctx, ast.Load):
            return False
        if isinstance(p, ast.Subscript) and p.value is n:
            return not isinstance(p.slice, ast.Slice) and not (how[0] == COUNTER and isinstance(p.ctx, ast.Del))
        if isinstance(p, ast.Attribute) and how[0] == COUNTER and p.attr in SHOWN:
            return isinstance(q, ast.Call) and q.func is p and not any(isinstance(m, ast.Name) and m.id == n.id for a in [*q.args, *q.keywords] for m in ast.walk(a))
        if isinstance(p, ast.Attribute):
            return p.attr in METHODS and not (how[0] == COUNTER and p.attr == "update") and isinstance(q, ast.Call) and q.func is p
        if isinstance(p, ast.Call):
            return isinstance(p.func, ast.Name) and p.func.id in LOOKERS - self.taken and n in p.args
        if isinstance(p, ast.Compare):
            return len(p.ops) == 1 and isinstance(p.ops[0], (ast.In, ast.NotIn)) and p.comparators[0] is n
        if isinstance(p, (ast.For, ast.comprehension)):
            return p.iter is n
        if isinstance(p, (ast.If, ast.While)) or isinstance(p, ast.UnaryOp) and isinstance(p.op, ast.Not):
            return True
        # the function returns it: nobody has it after that, and what else is returned with it must not change it
        looks = lambda p: isinstance(p, (ast.Call, ast.Compare)) or isinstance(p, ast.Attribute) and p.attr in {"get", *SHOWN} or isinstance(p, ast.Subscript) and how[0] == COUNTER
        r = q if isinstance(p, ast.Tuple) else p
        return isinstance(r, ast.Return) and not self.tries and all(m is n or looks(self.parent[id(m)]) for m in ast.walk(r) if isinstance(m, ast.Name) and m.id == n.id)


def replaced(p, old, new):
    """The node `old`, which is right below p, becomes `new`"""
    for k, v in ast.iter_fields(p):
        if v is old:
            setattr(p, k, new)
        elif isinstance(v, list):
            v[:] = [new if x is old else x for x in v]


def at(new, old):
    ast.copy_location(new, old)
    for n in ast.walk(new):
        if "lineno" in n._attributes and not hasattr(n, "lineno"):
            ast.copy_location(n, old)
    return new


def rewrite(u):
    """Makes the variables that `Uses` has found ordinary dicts, in the syntax tree itself"""
    f, count, call = u.f, 0, lambda d, m, *a: ast.Call(ast.Attribute(d, m, ast.Load()), list(a), [])
    for n in [n for n in ast.walk(f) if isinstance(n, ast.Name) and n.id in u.found]:
        how, value, fixed = u.found[n.id]
        new = lambda: ast.parse(value, mode="eval").body
        new_one = lambda: ast.Constant(1)
        p = u.parent[id(n)]
        if isinstance(n.ctx, ast.Store):
            given = p.value.args if how == COUNTER else ()
            p.value = at(ast.Dict([], []), p.value)
            if given:                                # Counter(x for x in xs)
                count += 1
                x = f"$item{count}"
                one = ast.Assign([ast.Subscript(ast.Name(n.id, ast.Load()), ast.Name(x, ast.Load()), ast.Store())],
                                 ast.BinOp(call(ast.Name(n.id, ast.Load()), "get", ast.Name(x, ast.Load()), new()), ast.Add(), new_one()))
                u.replace(p, p, at(ast.For(ast.Name(x, ast.Store()), given[0], [one], []), p))
            if isinstance(p, ast.AnnAssign):
                if isinstance(p.annotation, ast.Subscript):
                    p.annotation = at(ast.Subscript(ast.Name("dict", ast.Load()), p.annotation.slice if how != COUNTER else ast.Tuple([p.annotation.slice, ast.Name("int", ast.Load())], ast.Load()), ast.Load()), p.annotation)
                else:
                    u.replace(p, at(ast.Assign([p.target], p.value), p))
            continue
        if isinstance(p, ast.Subscript) and p.value is n:
            q = u.parent[id(p)]
            if isinstance(p.ctx, ast.Load):
                u.swap(p, at(call(n, "get" if how == COUNTER else "setdefault", p.slice, new()), p))
            elif isinstance(q, ast.AugAssign):
                before = []
                if not simple(p.slice):              # it is evaluated once
                    count += 1
                    x = f"$key{count}"
                    before.append(at(ast.Assign([ast.Name(x, ast.Store())], p.slice), q))
                    p.slice = at(ast.Name(x, ast.Load()), q)
                key, d = copy.deepcopy(p.slice), lambda: at(ast.Name(n.id, ast.Load()), n)
                if how == COUNTER or fixed and not u.tries and quiet(q.value, n.id):
                    get = call(d(), "get", key, new())
                    if isinstance(q.value, ast.Constant) and type(q.value.value) in (int, float) and type(ast.literal_eval(value)) in (int, float):
                        now = [ast.Assign([p], ast.BinOp(get, q.op, q.value))]
                    else:                            # (an error says "+=", not "+")
                        count += 1
                        x = lambda c: ast.Name(f"$new{count}", c())
                        now = [ast.Assign([x(ast.Store)], get), ast.AugAssign(x(ast.Store), q.op, q.value), ast.Assign([p], x(ast.Load))]
                    u.replace(q, *before, *(at(s, q) for s in now))
                else:                                # (the key is there also if the rest fails)
                    u.replace(q, *before, at(ast.Expr(call(d(), "setdefault", key, new())), q), q)
            continue
        r = p if isinstance(p, ast.Return) else u.parent[id(p)] if isinstance(p, ast.Tuple) else None
        if isinstance(r, ast.Return) or how == COUNTER and isinstance(p, ast.Attribute) and p.attr in SHOWN:
            made = at(ast.Call(ast.parse(u.counter if how == COUNTER else u.name, mode="eval").body, [*([] if how == COUNTER else [ast.parse(how, mode="eval").body]), n], []), n)
            made.fp_made = True
            replaced(p, n, made)


def simplify(tree, values=None, methods=None):
    """In all functions of the module.  values: the variables of the running module, which may have been changed; methods: see inner.transform
    -> the module (another one: the next time these names may mean something else), the methods, and the names that must keep their meaning for this to be right:
    "defaultdict", "collections.defaultdict", "int" """
    from . import queues
    queue, counter = names_of(tree, "deque"), names_of(tree, COUNTER)
    known = names_of(tree) | queue | counter
    if values is not None:
        real = lambda k: collections.deque if k in queue else collections.Counter if k in counter else collections.defaultdict
        known = {k for k in known if (values.get(k) if "." not in k else getattr(values.get(k.partition(".")[0]), k.partition(".")[2], None)) is real(k)}
    flat = [n for s in tree.body for n in (ast.walk(s) if not isinstance(s, SCOPES) else ())] if known else []
    bound = {n.id for n in flat if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
    if known:
        bound |= {s.name for s in tree.body if isinstance(s, SCOPES)} | {x for n in ast.walk(tree) if isinstance(n, ast.Global) for x in n.names}
    known = {k for k in known if k.partition(".")[0] not in bound}
    if not known:
        return tree, methods, set()
    bound |= {(a.asname or a.name).partition(".")[0] for n in flat if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} - {k.partition(".")[0] for k in known}
    if values is not None:
        bound |= {x for x in {*FACTORIES, *LOOKERS, *queues.NEEDS} if x in values}
    done = tree.__dict__.setdefault("fp_default", {}).setdefault((frozenset(known), frozenset(bound)), {})         # the same functions give the same nodes every time
    used = set()

    def new(f):
        if id(f) not in done:
            g, names = copy.deepcopy(f), set()
            for h in [n for n in ast.walk(g) if isinstance(n, ast.FunctionDef)]:
                u = known & queue and queues.Uses(h, known & queue, bound)
                if u and u.found:
                    queues.rewrite(u)
                    names |= {*(known & queue), *(k.partition(".")[0] for k in known & queue), *queues.NEEDS}
                dicts = known - queue
                u = dicts and Uses(h, dicts - counter, bound, dicts & counter)
                if u and u.found:
                    rewrite(u)
                    names |= {*dicts, *(k.partition(".")[0] for k in dicts), *(how for how, *_ in u.found.values() if how in FACTORIES)}
            done[id(f)] = (g if names else f), names, f
        used.update(done[id(f)][1])
        return done[id(f)][0]

    body = []
    for s in tree.body:
        if isinstance(s, ast.FunctionDef):
            s = new(s)
        elif isinstance(s, ast.ClassDef):
            inner = [new(x) if isinstance(x, ast.FunctionDef) else x for x in s.body]
            if any(x is not y for x, y in zip(inner, s.body)):
                if id(s) not in done:
                    done[id(s)] = copy.copy(s), (), s
                    done[id(s)][0].body = inner
                s = done[id(s)][0]
        body.append(s)
    methods = methods and {n: (new(node), *more) for n, (node, *more) in methods.items()}
    if used:
        if "tree" not in done:
            done["tree"] = copy.copy(tree)
            done["tree"].__dict__.pop("fp_inner", None)
            done["tree"].body = body
        tree = done["tree"]
    return tree, methods, used
