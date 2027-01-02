"""class P(NamedTuple): a tuple for the compiler, with a name.

Its values are kept one by one, as those of any tuple: `p = P(i, 0.5)` makes no object, and p.x is p[0].  Only where Python may see it, or a list, dict
or object holds it, an object of the class is made.  The type is ir.Named, which is ("tuple", T...) but equal only to itself, so that P(1, 2) and (1, 2)
are never taken for each other.

Not for classes whose tuples would not behave as tuples (with an __eq__, __hash__, __getitem__ ... of their own) or that are made in another way.  Python runs
the methods, and makes the objects whose arguments it has to look at."""
import ast

from .ir import ANY, CHAR, FLOAT, INT, NONE, STR, Named, is_buf, is_opt, is_tuple

SHOWS = {"__repr__", "__str__", "__format__"}
USUAL = {"__new__", "__repr__", "__getnewargs__", "__replace__", "__slots__", "__match_args__", "__module__", "__doc__", "__qualname__", "__firstlineno__", "__static_attributes__",
         "__annotations__", "__annotate__", "__annotate_func__", "__annotations_cache__", "__orig_bases__", "__classdictcell__", "__str__", "__format__"}


def special(x):
    return x[:2] == x[-2:] == "__"


class Maker:
    """What is known of such a class: [(name, annotation, default or None)]"""

    def __init__(self, node):
        self.node, self.type, self.busy = node, None, False
        self.fields = [(n.target.id, n.annotation, n.value) for n in node.body if isinstance(n, ast.AnnAssign)]
        self.shows = any(isinstance(n, ast.FunctionDef) and n.name in SHOWS for n in node.body)

    def same(self, c):
        """Is the class what its definition says?  Anything may have been done to it since."""
        try:
            new = vars(c)["__new__"].__func__
            return (type(c) is type and c.__bases__ == (tuple,) and c._fields == tuple(n for n, *_ in self.fields) and {x for x in vars(c) if special(x)} <= USUAL
                    and all(type(vars(c)[n]).__name__ == "_tuplegetter" for n, *_ in self.fields) and new.__globals__.get("__name__") == f"namedtuple_{self.node.name}"
                    and all(repr(a) == repr(b) for a, b in zip(reversed(new.__defaults__ or ()), [value(d) for *_, d in reversed(self.fields) if d is not None], strict=True)))
        except (AttributeError, KeyError, TypeError, ValueError):
            return False


def value(d):
    """A default: its value, if it cannot be changed, else something that equals nothing"""
    fixed = lambda v: type(v) in (int, float, bool, str, bytes, type(None)) or type(v) is tuple and all(map(fixed, v))
    try:
        v = ast.literal_eval(d)
        return v if fixed(v) else object()
    except ValueError:
        return object()


def find(tree, count, values):
    """The classes of the module: {name: Maker}"""
    from .records import names
    base, out = names(tree, "typing", "NamedTuple"), {}
    for c in tree.body if base else ():
        if isinstance(c, ast.ClassDef) and count.get(c.name) == 1 and len(c.bases) == 1 and ast.unparse(c.bases[0]) in base and not c.keywords and not c.decorator_list and not getattr(c, "type_params", None):
            plain = all(isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.simple or isinstance(n, ast.FunctionDef) and (not special(n.name) or n.name in SHOWS)
                        or isinstance(n, (ast.Pass, ast.Assign)) and not any(special(x.id) for t in getattr(n, "targets", ()) for x in ast.walk(t) if isinstance(x, ast.Name))
                        or isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) for n in c.body)
            m = Maker(c)
            if plain and m.fields and (values is None or m.same(values.get(c.name))):
                out[c.name] = m
    return out


def known(tree, values):
    """Their names, as far as they are still what the source says"""
    from .check import bindings
    return sorted(find(tree, bindings(tree)[0], values)) if any(isinstance(n, ast.ClassDef) and "NamedTuple" in ast.dump(ast.Tuple(n.bases)) for n in tree.body) else []


def type_of(m, name):
    """The type for the name in the module m, or None"""
    c = m.tupled[name]
    if c.type is None and not c.busy:
        from .check import native_storage
        c.busy, out, k = True, [], len(m.diags)
        for _, a, _ in c.fields:
            t = m.ann(a)
            out.append(ANY if t is None or t == NONE or is_buf(t) or native_storage(t) else t)        # (a field of its own class, too)
        del m.diags[k:]
        c.busy, c.type = False, Named(name, [n for n, *_ in c.fields], out, c.shows)
    return ANY if c.busy else c.type


def unchanged(t, want):
    """Is a t, as an object, what it was when it is kept as a `want`?  (an int in the place of a float is not)"""
    return t == want or want == ANY or (t, want) == (CHAR, STR) or is_opt(want) and (t == NONE or unchanged(t[1] if is_opt(t) else t, want[1])) \
        or type(t) is tuple and type(want) is tuple and is_tuple(t) and is_tuple(want) and len(t) == len(want) and all(map(unchanged, t[1:], want[1:]))


def construct(k, e, name):
    """P(...) for the checker k"""
    t, c = type_of(k.m, name), k.m.tupled[name]
    k.m.watched.add(name)
    k.expr(e.func, ANY)
    fields = [n for n, *_ in c.fields]
    got = dict(zip(fields, e.args))
    keys = [x.arg for x in e.keywords]
    odd = any(isinstance(a, ast.Starred) for a in e.args) or len(e.args) > len(fields) or len(set(keys)) < len(keys) or any(x in got or x not in fields for x in keys)
    got.update({x.arg: x.value for x in e.keywords})
    for n, _, d in c.fields:
        if n not in got and d is not None:
            got[n] = d
    if odd or len(got) < len(fields):                # Python says what is wrong
        return k.python(e)
    for n, w in zip(fields, t[1:]):
        u = k.expr(got[n], w)
        if u is None:
            return None
        if k.m.exact and not unchanged(u, w) or k.m.exact and not k.m.ok(u, w):
            return k.python(e)
        k.fits(u, w, got[n], f"field '{n}' is")
    k.m.calls[id(e)] = "named", t, [got[n] for n in fields]
    return t
