"""The mistakes that a compiler of C would not let through, found in any Python program without running it: names, attributes and arguments that do not
exist, and operands that do not fit.  Every report is a claim that this line fails whenever it runs (error), or may fail (warning); so what is not certain, for
example because a name is made by `globals()`, an attribute by `setattr`, or a class has a base that is not known, is not reported.

Modules of the program itself and installed ones are read, never run; only modules of the standard library are imported to look at what is in them."""
import annotationlib
import ast
import builtins
import difflib
import importlib
import importlib.util
import inspect
import os
import re
import symtable
import sys
import types

from .check import Diag

BUILTIN = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__", "__loader__", "__path__", "__builtins__", "__cached__", "__annotations__", "__conditional_annotations__", "__dict__", "__class__", "__debug__", "WindowsError"}
SAMPLES = {"int": 1, "float": 1.5, "str": "a", "bytes": b"a", "list": [1], "tuple": (1,), "dict": {1: 1}, "set": {1}, "frozenset": frozenset({1}), "bool": True, "complex": 1j}
BINARY = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.LShift: lambda a, b: a << b,
          ast.RShift: lambda a, b: a >> b, ast.BitAnd: lambda a, b: a & b, ast.BitOr: lambda a, b: a | b, ast.BitXor: lambda a, b: a ^ b}
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE = (*FUNCTION, ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
ANY = None                                           # a value about which nothing is known


def functions(src):
    """{function or Class.method: (first line, last line)}"""
    out = {}
    for n in ast.parse(src).body:
        for d in [n] if isinstance(n, ast.FunctionDef) else n.body if isinstance(n, ast.ClassDef) else ():
            if isinstance(d, ast.FunctionDef):
                out[d.name if d is n else f"{n.name}.{d.name}"] = min([d.lineno] + [x.lineno for x in d.decorator_list]), d.end_lineno
    return out


def names_in(t):
    """Names that a target assigns"""
    return [n.id for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))]


# ---- modules
class Module:
    """What can be said about the names in a module without running it.  names: {name: node, value or None}; open: there may be more"""

    def __init__(self, name, path=None, value=None):
        self.name, self.path, self.value, self.names, self.open, self.tree = name, path, value, {}, False, None
        self.dir = os.path.dirname(path) if path and os.path.basename(path) == "__init__.py" else None

    def has(self, x):
        """True, False, or None if that is not known"""
        if self.value is not None:
            return hasattr(self.value, x) or None if hasattr(self.value, "__getattr__") else hasattr(self.value, x)
        return x in self.names or x in ("__name__", "__file__", "__doc__", "__path__", "__dict__", "__spec__", "__package__", "__loader__", "__cached__", "__builtins__", "__annotations__", "__class__") or (None if self.open else False)

    def near(self, x):
        return close(x, dir(self.value) if self.value is not None else self.names)


_modules, _sources, reading = {}, {}, None


def close(x, names):
    m = difflib.get_close_matches(x, [n for n in names if type(n) is str and n != x and (n[0] != "_" or x[0] == "_")], 1, 0.7)
    return f"did you mean '{m[0]}'?" if m else ""


def typo(x, names):
    """Does x look like one of the names, typed wrongly?"""
    return any(type(n) is str and n != x and abs(len(n) - len(x)) <= 1 and difflib.SequenceMatcher(None, n, x).ratio() >= 0.75 for n in names)


def module_of(name, near=None):
    """The module `name` -> Module, None (it does not exist), or False (nothing is known about it).  near: directories that are searched first"""
    key = name, tuple(near or ())
    if key not in _modules:
        _modules[key] = False                        # (while it is being read)
        _modules[key] = find(name, near or ())
    return _modules[key]


def find(name, near):
    top, _, rest = name.partition(".")
    lib = os.path.dirname(os.__file__)
    if top in sys.stdlib_module_names:
        near = [d for d in near if os.path.realpath(d) != os.path.realpath(lib)]
    parts = name.split(".")
    for d in [*near, *(p or os.getcwd() for p in sys.path)] if top not in sys.stdlib_module_names else near:
        base = os.path.join(d, *parts)
        if os.path.isfile(base + ".py"):
            return read(name, base + ".py", near)
        if os.path.isfile(os.path.join(base, "__init__.py")):
            return read(name, os.path.join(base, "__init__.py"), near)
        first = os.path.join(d, top)
        if os.path.isfile(os.path.join(first, "__init__.py")) or os.path.isfile(first + ".py"):
            if rest and os.path.isdir(first) and top not in sys.stdlib_module_names:
                here = os.path.join(d, *parts[:-1])
                if os.path.isdir(here) and not any(x.split(".")[0] == parts[-1] for x in os.listdir(here)):
                    m = module_of(name.rpartition(".")[0], near)
                    return None if m and not m.open and parts[-1] not in m.names else False
            return False
        if os.path.isdir(first) and top not in sys.stdlib_module_names:
            return False                             # a namespace package
    if top in sys.stdlib_module_names:
        if top in ("antigravity", "this", "idlelib", "test", "turtledemo", "turtle", "tkinter") or "__main__" in parts:
            return False
        try:
            return Module(name, value=importlib.import_module(name))
        except ImportError as e:
            m = module_of(name.rpartition(".")[0], near) if rest else False
            return None if isinstance(e, ModuleNotFoundError) and e.name == name and rest and m and m.value is not None and not hasattr(m.value, parts[-1]) and not other_platform(name) else False
        except Exception:
            return False
    try:                                             # (hooks of the import system: editable installs, zip files ...)
        return False if importlib.util.find_spec(top) else None
    except (ImportError, ValueError, AttributeError):
        return False


def other_platform(name):
    lib = os.path.dirname(os.__file__)
    return os.path.exists(os.path.join(lib, *name.split("."))) or os.path.exists(os.path.join(lib, *name.split(".")) + ".py")


def read(name, path, near):
    if path == reading:                              # a file with the name of the module that it imports
        return False
    m = Module(name, path)
    try:
        with open(path, "rb") as f:
            m.tree = ast.parse(f.read())
    except (SyntaxError, ValueError, OSError, RecursionError):
        m.open = True
        return m
    bound(m.tree, m, near)
    return m


def bound(tree, m, near):
    """Fills in the names that a module binds at its top level, or with `global` in a function"""
    if m.dir:
        for x in os.listdir(m.dir):
            m.names.setdefault(x.split(".")[0], None)
    for n in ast.walk(tree):
        if isinstance(n, ast.Global):
            m.names.update(dict.fromkeys(n.names))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and (n.func.id in ("exec", "execfile") and len(n.args) < 2 or n.func.id == "setattr" and n.args and ast.unparse(n.args[0]).startswith(("sys.modules", "module", "mod", "this"))):
            m.open = True
        elif isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load) and ast.unparse(n.value) in ("globals()", "vars()", "locals()") or isinstance(n, ast.Attribute) and n.attr in ("update", "setdefault") and ast.unparse(n.value) in ("globals()", "vars()", "locals()"):
            m.open = True
        elif isinstance(n, ast.Call) and ast.unparse(n.func) not in ("dict", "len", "sorted", "list", "eval", "id") and any(ast.unparse(a) == "globals()" for a in [*n.args, *(k.value for k in n.keywords)]):
            m.open = True                            # whoever gets it may change it
        elif isinstance(n, ast.Assign) and ast.unparse(n.value) == "globals()":
            m.open = True
        elif isinstance(n, ast.Attribute) and n.attr in ("_convert_", "global_enum"):
            m.open = True                            # (of enum: it puts names into the module)
        elif isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load) and ast.unparse(n) == "sys.modules[__name__]":
            m.open = True                            # it replaces itself

    def go(body):
        for s in body:
            if isinstance(s, (*FUNCTION, ast.ClassDef)):
                m.names[s.name] = None if s.name in m.names else s
                continue
            if isinstance(s, (ast.Import, ast.ImportFrom)):
                for a in s.names:
                    if a.name == "*":
                        o = module_of(absolute(s, m), near)
                        names = o and exported(o)
                        if not names:
                            m.open = True
                        else:
                            m.names.update({x: None for x in names if x not in m.names})
                            m.open |= o.open
                    else:
                        m.names[a.asname or a.name.split(".")[0]] = None if (a.asname or a.name.split(".")[0]) in m.names else (s, a)
                continue
            inner = [getattr(x, k, None) for x in ast.iter_child_nodes(s) for k in ("context_expr", "type", "guard") if isinstance(x, (ast.withitem, ast.ExceptHandler, ast.match_case))]
            for x in (*ast.iter_child_nodes(s), *inner):
                if isinstance(x, ast.expr):
                    stack = [x]
                    while stack:
                        y = stack.pop()
                        if isinstance(y, ast.Name) and not isinstance(y.ctx, ast.Load):
                            m.names[y.id] = None
                        elif isinstance(y, ast.NamedExpr) or not isinstance(y, SCOPE):
                            stack += ast.iter_child_nodes(y)
                        elif isinstance(y, SCOPE[4:]):
                            m.names.update({z.target.id: None for z in ast.walk(y) if isinstance(z, ast.NamedExpr)})
                elif isinstance(x, ast.withitem) and x.optional_vars is not None:
                    m.names.update(dict.fromkeys(names_in(x.optional_vars)))
            if isinstance(s, ast.TypeAlias):
                m.names[s.name.id] = None
            for x in ("body", "orelse", "finalbody"):
                if isinstance(getattr(s, x, None), list):
                    go(getattr(s, x))
            for h in getattr(s, "handlers", ()):
                if h.name:
                    m.names[h.name] = None
                go(h.body)
            for c in getattr(s, "cases", ()):
                m.names.update({x: None for p in ast.walk(c.pattern) for x in (getattr(p, "name", None), getattr(p, "rest", None)) if x})
                go(c.body)
    go(tree.body)
    if "__getattr__" in m.names:
        m.open = True


def exported(m):
    if m.value is not None:
        return getattr(m.value, "__all__", None) or [x for x in dir(m.value) if x[0] != "_"]
    if "__all__" in m.names:
        try:
            alls = [s for s in m.tree.body if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in s.targets)]
            if len(alls) == 1 and sum(isinstance(n, ast.Name) and n.id == "__all__" for n in ast.walk(m.tree)) == 1:
                return ast.literal_eval(alls[0].value)
        except ValueError:
            pass
        m.open = True
    return [x for x in m.names if x[0] != "_"] or None


def absolute(s, m):
    """The full name of the module of `from ... import`"""
    if not s.level:
        return s.module
    parts = m.name.split(".")
    parts = parts[:len(parts) - s.level + (m.dir is not None)]
    return ".".join([*parts, *([s.module] if s.module else [])]) if parts else "?"


# ---- signatures
class Signature:
    def __init__(self, a, name, skip=0):
        ps = [*a.posonlyargs, *a.args]
        self.name, self.pos = name, [p.arg for p in ps][skip:]
        self.only = {p.arg for p in a.posonlyargs}
        self.need = {p.arg for p in ps[:len(ps) - len(a.defaults)][skip:]}
        self.kw, self.kwneed = {p.arg for p in a.kwonlyargs}, {p.arg for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is None}
        self.star, self.stars = a.vararg is not None, a.kwarg is not None

    def wrong(self, c):
        """What is wrong with the arguments of the call c, and a hint"""
        n = len(c.args)
        if any(isinstance(x, ast.Starred) for x in c.args):
            n = None
        keys = [k.arg for k in c.keywords]
        more = None in keys
        if n is not None and n > len(self.pos) and not self.star:
            return f"'{self.name}' takes {len(self.pos)} positional argument{'s' * (len(self.pos) != 1)}, but {n} {'are' if n != 1 else 'is'} given", ""
        for k in keys:
            if k is not None and not self.stars and (k not in self.pos or k in self.only) and k not in self.kw:
                return f"'{self.name}' has no parameter '{k}'", close(k, [*self.pos, *self.kw])
            if k is not None and n is not None and k in self.pos[:n] and k not in self.only:
                return f"'{self.name}' gets the argument '{k}' twice", ""
        if n is not None and not more:
            miss = [x for x in self.pos[n:] if x in self.need and x not in keys] + sorted(self.kwneed - set(keys))
            if miss:
                return f"'{self.name}' is called without {', '.join(repr(x) for x in miss)}", ""


def of_value(f, name):
    """The signature of an object of the standard library"""
    try:
        s = inspect.signature(f, annotation_format=annotationlib.Format.STRING)
    except Exception:                                # (it may run code of the module)
        return None
    a = ast.parse(f"def f{s.replace(parameters=[p.replace(annotation=p.empty, default=p.empty if p.default is p.empty else None) for p in s.parameters.values()], return_annotation=s.empty)}: pass").body[0].args
    return Signature(a, name)


# ---- values: ("a", type name) | ("module", Module) | ("class", node, where) | ("object", node, where) | ("def", node, how many first parameters are given) | ("std", object) | ANY
class Class:
    """Attributes of a class of the program; open: there may be others"""

    def __init__(self, node, file):
        self.node, self.file, self.attrs, self.methods, self.open, self.bases = node, file, {}, {}, bool(node.keywords or node.decorator_list and not all(simple_deco(d) for d in node.decorator_list)), []
        self.plain = not node.decorator_list and not node.keywords
        for n in node.body:
            if isinstance(n, FUNCTION):
                self.methods[n.name] = None if n.name in self.methods or n.name in self.attrs else n
                self.attrs[n.name] = n
        scan = Module("?")
        bound(ast.Module(node.body, []), scan, ())
        self.open |= scan.open
        for x in scan.names:
            self.attrs.setdefault(x, None)
            if x in self.methods and scan.names[x] is not self.methods[x]:
                self.methods[x] = None
        for n in ast.walk(node):
            if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load):
                self.attrs.setdefault(n.attr, None)
                if n.attr in self.methods:
                    self.methods[n.attr] = None
            elif isinstance(n, ast.Attribute) and n.attr == "__dict__" or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("setattr", "vars", "exec", "locals"):
                self.open = True
            elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__slots__" for t in n.targets):
                self.attrs.update(dict.fromkeys(x.value for x in ast.walk(n.value) if isinstance(x, ast.Constant) and type(x.value) is str))
        if {"__getattr__", "__getattribute__", "__setattr__"} & self.attrs.keys():
            self.open = True

    @classmethod
    def of_type(cls, t):
        """A class whose instances have nothing that the class does not tell"""
        c = cls.__new__(cls)
        c.node, c.file, c.attrs, c.methods, c.open, c.bases, c.plain = ast.ClassDef(t.__name__, [], [], [], []), None, dict.fromkeys(dir(t)), {}, False, [], False
        return c

    def mro(self):
        """The class and those above it, or None"""
        out, todo = [], [self]
        while todo:
            c = todo.pop(0)
            if c is None:
                return None
            if c not in out:
                out.append(c)
                todo += c.bases
        return out

    def has(self, x):
        cs = self.mro()
        if any(x in c.attrs for c in cs or [self] if c is not None):
            return True
        return None if cs is None or any(c.open for c in cs) or hasattr(object, x) else False

    def method(self, x):
        for c in self.mro() or ():
            if x in c.attrs:
                return c.methods.get(x)


def simple_deco(d):
    return ast.unparse(d).split("(")[0].split(".")[-1] in ("dataclass", "native", "struct", "final", "total_ordering", "runtime_checkable", "unique")


class Lint:
    def __init__(self, src, file, near=None):
        self.file, self.diags, self.src = file, [], src
        path = os.path.abspath(file)
        parts, d = [os.path.basename(path).removesuffix(".py")], os.path.dirname(path)
        while os.path.isfile(os.path.join(d, "__init__.py")):
            parts.insert(0, os.path.basename(d))
            d = os.path.dirname(d)
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        self.near = list(dict.fromkeys([d, *(near or ())]))
        self.tree = ast.parse(src, file)
        self.m = Module(name, path)
        self.m.tree = self.tree
        bound(self.tree, self.m, self.near)
        self.classes, self.set_somewhere = {}, set()
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load):
                self.set_somewhere.add(n.attr)       # from outside of the class
        self.guards = {}                             # id of a node -> exceptions that are expected there: in `try`, after a test with hasattr ...
        self.mark(self.tree, frozenset())
        self.scopes = [None]

    def mark(self, n, on):
        """on: the kinds of exceptions that are expected here"""
        if on:
            self.guards[id(n)] = on
        if isinstance(n, ast.Try) and n.handlers:
            caught = set()
            for h in n.handlers:
                caught |= {"soft"} if h.type is None else {x.id if isinstance(x, ast.Name) else x.attr for x in ast.walk(h.type) if isinstance(x, (ast.Name, ast.Attribute))}
            if caught & {"Exception", "BaseException"}:
                caught.add("soft")
            for s in n.body:
                self.mark(s, on | caught)
            for s in [*n.handlers, *n.orelse, *n.finalbody]:
                self.mark(s, on)
            return
        if isinstance(n, ast.With) and any(x in ast.unparse(i.context_expr).lower() for i in n.items for x in ("raises", "suppress")):
            on = on | {"*"}
        for test, parts in ((n.test, [*(n.body if type(n.body) is list else [n.body])]), (n.test, [*(n.orelse if type(n.orelse) is list else [n.orelse])])) if isinstance(n, (ast.If, ast.IfExp, ast.While)) else ():
            text = ast.unparse(test)
            more = {"*"} if "TYPE_CHECKING" in text else set()
            if re.search(r"hasattr|version_info|PY\d|platform|os\.name|hexversion|globals\(|dir\(|WINDOWS|_available|HAS_|PYPY|\bin sys\.modules", text, re.I):
                more |= {"AttributeError", "ImportError", "NameError", "TypeError"}
            if re.search(r"isinstance|issubclass|callable|type\(|is None|is not None|getattr", text):
                more |= {"AttributeError", "TypeError"}
            for c in parts:
                self.mark(c, on | more)
        if isinstance(n, (ast.If, ast.IfExp, ast.While)):
            return self.mark(n.test, on)
        if isinstance(n, ast.BoolOp):
            text = ast.unparse(n)
            if re.search(r"hasattr|version_info|platform|isinstance|issubclass|callable|globals\(|dir\(|is not None|is None", text):
                on = on | {"AttributeError", "NameError" if "globals(" in text or "dir(" in text else "TypeError", "TypeError"}
        for c in ast.iter_child_nodes(n):
            self.mark(c, on)

    def report(self, code, n, text, hint="", severity="error"):
        kinds = {"undefined": ("NameError", "UnboundLocalError"), "unbound": ("NameError", "UnboundLocalError"), "import": ("ImportError", "ModuleNotFoundError"), "attribute": ("AttributeError",), "call": ("TypeError",), "type": ("TypeError",)}
        expected = self.guards.get(id(n), ())
        if "*" in expected or any(k in expected for k in kinds[code]):
            return
        if "soft" in expected and code != "undefined":
            severity = "warning"
        self.diags.append(Diag(code, n.lineno, n.col_offset, text, hint, self.file, severity))

    # ---- names
    def undefined(self):
        """Names that no scope binds"""
        if self.m.open:
            return
        try:
            top = symtable.symtable(self.src, self.file, "exec")
        except (SyntaxError, ValueError, RecursionError):
            return
        free = {}

        def go(t):
            for s in t.get_symbols():
                if s.is_global() and s.is_referenced() or t is top and s.is_referenced() and not s.is_assigned():
                    free.setdefault(s.get_name(), 0)
            for c in t.get_children():
                go(c)
        go(top)
        bad = {x for x in free if x not in self.m.names and x not in BUILTIN}
        if not bad:
            return
        for n in ast.walk(self.tree):
            for p in getattr(n, "type_params", ()):
                bad.discard(p.name)
        deleted = {x for n in ast.walk(self.tree) if isinstance(n, ast.Delete) for t in n.targets for x in names_in(t)}
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in bad and n.id not in deleted and not self.local(n):
                self.report("undefined", n, f"'{n.id}' is not defined", close(n.id, [*self.m.names, *BUILTIN]))

    def local(self, n):
        """Does some function around it bind the name?  (mangled names, names of class bodies)"""
        if self.bound_in is None:
            self.bound_in = {}
            for f in ast.walk(self.tree):
                if isinstance(f, SCOPE):
                    names = {x.id for x in ast.walk(f) if isinstance(x, ast.Name) and not isinstance(x.ctx, ast.Load)} | {x.name for x in ast.walk(f) if isinstance(x, (*FUNCTION, ast.ClassDef)) and x is not f} | {a.arg for a in ast.walk(f) if isinstance(a, ast.arg)}
                    for x in ast.walk(f):
                        if isinstance(x, ast.Name) and x.id in names:
                            self.bound_in.setdefault(id(x), set()).add(x.id)
        return n.id.startswith("__") and not n.id.endswith("__") or n.id in self.bound_in.get(id(n), ())
    bound_in = None

    def unbound(self, f):
        """Locals that are used before they can have a value"""
        a = f.args
        params = {p.arg for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, *([a.vararg] if a.vararg else []), *([a.kwarg] if a.kwarg else [])]}
        outer = {x for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
        flow = Flow(self, f, params, outer)
        flow.run()

    # ---- values
    def look(self, name, env):
        """What a name stands for in a function (env: its locals), or in the module"""
        if name in env:
            return env[name]
        if name in self.m.names:
            return self.entry(self.m, name)
        if name in SAMPLES and name not in self.m.names and not self.m.open:
            return "std", getattr(builtins, name)
        if hasattr(builtins, name) and not self.m.open:
            return "std", getattr(builtins, name)
        return ANY

    def entry(self, m, name):
        x = m.names.get(name)
        if m.value is not None:
            v = getattr(m.value, name, None)
            return ("module", module_of(v.__name__, self.near) or None) if isinstance(v, types.ModuleType) else ("std", v) if v is not None else ANY
        if x is None or m.path and m is not self.m and m.tree is None:
            return ANY
        if isinstance(x, tuple):
            s, a = x
            if isinstance(s, ast.Import):
                k = module_of(a.name if a.asname else a.name.split(".")[0], self.near)
                return ("module", k) if k else ANY
            k = module_of(absolute(s, m), self.near)
            if not k:
                return ANY
            sub = module_of(f"{k.name}.{a.name}", self.near) if k.value is None and k.dir and a.name in k.names and k.names[a.name] is None else None
            if sub:
                return "module", sub
            return self.entry(k, a.name) if k is not m else ANY
        if isinstance(x, ast.ClassDef):
            return "class", self.class_of(x, m)
        if isinstance(x, FUNCTION):
            return ("def", x, 0) if not x.decorator_list or all(ast.unparse(d) in ("native", "jit") for d in x.decorator_list) else ANY
        return ANY

    def class_of(self, node, m):
        if id(node) not in self.classes:
            c = self.classes[id(node)] = Class(node, m)
            for b in node.bases:
                v = ANY
                if isinstance(b, ast.Name):
                    v = self.entry(m, b.id) if b.id in m.names else ("std", object) if b.id == "object" else ANY
                elif isinstance(b, ast.Attribute) and isinstance(b.value, ast.Name) and b.value.id in m.names:
                    v = self.entry(m, b.value.id)
                    v = self.entry(v[1], b.attr) if v and v[0] == "module" and v[1] else ANY
                if v == ("std", object):
                    continue
                c.bases.append(v[1] if v and v[0] == "class" else self.of_std(v[1]) if v and v[0] == "std" else self.builtin(b, m))
        return self.classes[id(node)]

    def builtin(self, b, m):
        t = getattr(builtins, b.id, None) if isinstance(b, ast.Name) and b.id not in m.names and not m.open else None
        return self.of_std(t) if t else None

    def of_std(self, t):
        """A class of the standard library, or None"""
        if not isinstance(t, type):
            return None
        if t.__module__ == "builtins":
            return Class.of_type(t)
        if type(t) is not type or t.__module__ not in sys.modules:
            return None
        path = getattr(sys.modules[t.__module__], "__file__", None)
        if not path or not path.endswith(".py") or "." in t.__qualname__:
            return None
        if path not in _sources:
            _sources[path] = read(t.__module__, path, [])
        node = _sources[path] and _sources[path].names.get(t.__name__)
        return self.class_of(node, _sources[path]) if isinstance(node, ast.ClassDef) else None

    def ev(self, e, env):
        """What is known about the value of an expression"""
        if isinstance(e, ast.Constant):
            t = type(e.value).__name__
            return ("a", t) if t in SAMPLES else ANY
        if isinstance(e, ast.JoinedStr):
            return "a", "str"
        for k, t in ((ast.List, "list"), (ast.ListComp, "list"), (ast.Dict, "dict"), (ast.DictComp, "dict"), (ast.Set, "set"), (ast.SetComp, "set"), (ast.Tuple, "tuple")):
            if isinstance(e, k):
                return "a", t
        if isinstance(e, ast.Name):
            return self.look(e.id, env)
        if isinstance(e, ast.Attribute):
            v = self.ev(e.value, env)
            if v and v[0] == "module" and v[1] and v[1].has(e.attr):
                return self.entry(v[1], e.attr)
            if v and v[0] == "object" and e.attr not in self.set_somewhere:
                f = v[1].method(e.attr)
                if f is not None and v[1].mro():
                    d = [ast.unparse(x) for x in f.decorator_list]
                    return ("def", f, 0) if d == ["staticmethod"] else ("def", f, 1) if d in ([], ["classmethod"]) else ANY
            return ANY
        if isinstance(e, ast.Call):
            v = self.ev(e.func, env)
            if v and v[0] == "class" and v[1].plain and v[1].mro() and not any("__new__" in c.attrs or not c.plain for c in v[1].mro()):
                return "object", v[1]
            if v and v[0] == "std" and v[1] in map(type, SAMPLES.values()):
                return "a", v[1].__name__
        if isinstance(e, ast.BinOp):
            a, b = self.ev(e.left, env), self.ev(e.right, env)
            if a and b and a[0] == b[0] == "a" and type(e.op) in BINARY:
                try:
                    r = type(BINARY[type(e.op)](SAMPLES[a[1]], SAMPLES[b[1]])).__name__
                    return ("a", r) if r in SAMPLES else ANY
                except TypeError:
                    return ANY
        return ANY

    def annotation(self, a, m):
        """The value of a parameter with this annotation"""
        if isinstance(a, ast.Constant) and type(a.value) is str:
            try:
                a = ast.parse(a.value, mode="eval").body
            except SyntaxError:
                return ANY
        if isinstance(a, ast.Subscript):
            a = a.value
        if isinstance(a, ast.Name):
            if a.id in SAMPLES and a.id not in m.names:
                return "a", a.id
            v = self.entry(m, a.id) if a.id in m.names else ANY
            if v and v[0] == "class":
                return "object", v[1]
        return ANY

    # ---- walks
    def run(self):
        self.imports()
        self.undefined()
        self.walk_body(self.tree.body, {}, None)
        return self.diags

    def imports(self):
        for n in ast.walk(self.tree):
            if not isinstance(n, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(n, ast.Import):
                for a in n.names:
                    if module_of(a.name, self.near) is None:
                        self.report("import", n, f"there is no module '{a.name}'", close(a.name, sys.stdlib_module_names), "error" if self.sure(a.name) else "warning")
                continue
            name = absolute(n, self.m)
            if name == "__future__" or name == "?":
                continue
            m = module_of(name, self.near)
            if m is None:
                self.report("import", n, f"there is no module '{'.' * n.level}{n.module or ''}'", close(name, sys.stdlib_module_names), "error" if self.sure(name) else "warning")
            for a in n.names if m else ():
                if a.name != "*" and m.has(a.name) is False and not (m.dir and module_of(f"{name}.{a.name}", self.near) is not None) and not (m.value is not None and module_of(f"{name}.{a.name}") is not None) and not (m.path == self.m.path):
                    self.report("import", n, f"'{name}' has no '{a.name}'", m.near(a.name), self.here(m, a.name))

    def here(self, m, x):
        """What the standard library has depends on the system and the version; what looks like a slip is one"""
        return "error" if m.value is None or typo(x, dir(m.value)) else "warning"

    def sure(self, name):
        """Is it a mistake, and not just something that is not installed here?"""
        return typo(name, sys.stdlib_module_names) or module_of(name.split(".")[0], self.near) not in (None, False) or name.split(".")[0] in sys.stdlib_module_names

    def walk_body(self, body, env, cls):
        for s in body:
            self.walk(s, env, cls)

    def walk(self, n, env, cls):
        if isinstance(n, FUNCTION):
            for d in [*n.decorator_list, *n.args.defaults, *(x for x in n.args.kw_defaults if x)]:
                self.walk(d, env, cls)
            return self.function(n, env, cls)
        if isinstance(n, ast.Lambda):
            env = {**env, **{a.arg: ANY for a in ast.walk(n.args) if isinstance(a, ast.arg)}}
            return self.walk(n.body, env, cls)
        if isinstance(n, SCOPE[4:]):
            env = {**env, **{x: ANY for g in n.generators for x in names_in(g.target)}}
        if isinstance(n, ast.ClassDef):
            for d in [*n.decorator_list, *n.bases]:
                self.walk(d, env, cls)
            c = self.class_of(n, self.m) if n in self.tree.body or True else None
            inner = {**env, **{x: ANY for x in c.attrs}}
            for s in n.body:
                if isinstance(s, FUNCTION):
                    self.function(s, env, c)
                else:
                    self.walk(s, inner, c)
            return
        self.look_at(n, env)
        if isinstance(n, (ast.arg, ast.AnnAssign)) and n.annotation is not None:
            if isinstance(n, ast.AnnAssign):
                self.walk(n.target, env, cls)
                if n.value is not None:
                    self.walk(n.value, env, cls)
            return
        for c in ast.iter_child_nodes(n):
            self.walk(c, env, cls)

    def function(self, f, env, cls):
        a = f.args
        inner = dict(env)
        for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, *([a.vararg] if a.vararg else []), *([a.kwarg] if a.kwarg else [])]:
            inner[p.arg] = ANY
        stored, values, imported = {}, {}, {}
        own, glob, nested = [], set(), []

        def collect(n):
            for c in ast.iter_child_nodes(n):
                if isinstance(c, (*FUNCTION, ast.ClassDef)):
                    stored[c.name] = stored.get(c.name, 0) + 2
                    glob.update(x for y in ast.walk(c) if isinstance(y, ast.Nonlocal) for x in y.names)
                    continue
                if isinstance(c, (ast.Global, ast.Nonlocal)):
                    glob.update(c.names)
                if isinstance(c, ast.Name) and not isinstance(c.ctx, ast.Load):
                    stored[c.id] = stored.get(c.id, 0) + 1
                if isinstance(c, ast.ExceptHandler) and c.name:
                    stored[c.name] = stored.get(c.name, 0) + 2
                for x in (getattr(c, "name", None), getattr(c, "rest", None)) if isinstance(c, ast.pattern) else ():
                    if x:
                        stored[x] = stored.get(x, 0) + 2
                if isinstance(c, (ast.Import, ast.ImportFrom)):
                    for x in c.names:
                        stored[x.asname or x.name.split(".")[0]] = stored.get(x.asname or x.name.split(".")[0], 0) + 1
                        imported[x.asname or x.name.split(".")[0]] = c, x
                if isinstance(c, ast.Assign) and len(c.targets) == 1 and isinstance(c.targets[0], ast.Name):
                    values.setdefault(c.targets[0].id, []).append(c.value)
                own.append(c)
                collect(c)
        collect(ast.Module(f.body, []))
        for x in stored:
            inner[x] = ANY
        for c in own:
            for d in getattr(c, "body", ()) if isinstance(getattr(c, "body", None), list) else ():
                nested.append(d)
        for d in [*f.body, *nested]:
            if isinstance(d, FUNCTION) and stored.get(d.name) == 2 and not d.decorator_list:
                inner[d.name] = "def", d, 0
        for x in glob:
            inner[x] = ANY
        ps = [*a.posonlyargs, *a.args]
        none = {p.arg for p, d in zip(reversed(ps), reversed(a.defaults)) if isinstance(d, ast.Constant) and d.value is None} | {p.arg for p, d in zip(a.kwonlyargs, a.kw_defaults) if isinstance(d, ast.Constant) and d.value is None}
        for p in [*ps, *a.kwonlyargs]:
            if p.annotation is not None and p.arg not in stored and p.arg not in none:
                v = self.annotation(p.annotation, self.m)
                inner[p.arg] = ("said", v) if v else ANY
        if cls is not None and ps and ps[0].arg not in stored and not f.decorator_list and f.name not in ("__new__", "__init_subclass__", "__class_getitem__"):
            inner[ps[0].arg] = "self", cls
        for x, (s, y) in imported.items():
            if stored[x] == 1 and x not in glob:
                here = Module(self.m.name, self.m.path)
                here.tree, here.dir, here.names = self.tree, self.m.dir, {x: (s, y)}
                inner[x] = self.entry(here, x)
        for x, n in stored.items():                  # the same type at every assignment
            if len(values.get(x, ())) == n and x not in glob and x not in {p.arg for p in ps}:
                vs = [self.ev(v, {**inner, x: ANY}) for v in values[x]]
                if vs[0] and vs[0][0] in ("a", "object") and all(v == vs[0] for v in vs):
                    inner[x] = vs[0]
        try:
            self.unbound(f)
        except RecursionError:
            pass
        self.walk_body(f.body, inner, None)

    def look_at(self, n, env):
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
            self.attribute(n, env)
        elif isinstance(n, ast.Call):
            self.call(n, env)
        elif isinstance(n, (ast.BinOp, ast.AugAssign)) and type(n.op) in BINARY:
            a, b = (self.ev(n.left, env), self.ev(n.right, env)) if isinstance(n, ast.BinOp) else (self.ev(n.target, env) if isinstance(n.target, ast.Name) else ANY, self.ev(n.value, env))
            a, b = (v[1] if v and v[0] == "said" else v for v in (a, b))
            if a and b and a[0] == b[0] == "a" and not (isinstance(n, ast.AugAssign) and a[1] in ("list", "set", "dict")):
                try:
                    BINARY[type(n.op)](SAMPLES[a[1]], SAMPLES[b[1]])
                except TypeError as e:
                    self.report("type", n, str(e))
                except Exception:
                    pass

    def attribute(self, n, env):
        v = self.ev(n.value, env)
        said = v and v[0] == "said"
        v = v[1] if said else v
        x = n.attr
        if v is ANY or x[:2] == "__":
            return
        if v[0] == "module" and v[1] and v[1].has(x) is False and not (v[1].path and v[1].dir):
            if v[1].value is not None and (hasattr(v[1].value, "__path__") or x in self.set_somewhere):
                if x in self.set_somewhere or module_of(f"{v[1].name}.{x}", self.near) is not None:
                    return
            if x not in self.set_somewhere:
                self.report("attribute", n, f"the module '{v[1].name}' has no '{x}'", v[1].near(x), self.here(v[1], x))
        elif v[0] == "a" and not hasattr(SAMPLES[v[1]], x):
            self.report("attribute", n, f"{v[1]} has no '{x}'", close(x, dir(SAMPLES[v[1]])))
        elif v[0] == "std" and isinstance(v[1], type) and v[1].__module__ == "builtins" and not hasattr(v[1], x):
            self.report("attribute", n, f"{v[1].__name__} has no '{x}'", close(x, dir(v[1])))
        elif v[0] in ("object", "self", "class") and v[1].has(x) is False and x not in self.set_somewhere and not (v[0] == "class" and x in dir(type)):
            c = v[1]
            names = [y for b in c.mro() for y in b.attrs]
            if v[0] == "self" and self.below(c, x):  # a class that is made to be extended
                return
            self.report("attribute", n, f"'{c.node.name}' has no '{x}'", close(x, names), "warning" if (v[0] == "self" and self.extended(c) or said) and not typo(x, names) else "error")

    def extended(self, c):
        """May there be classes below c in other files that have more?"""
        return not any("__init__" in b.attrs for b in c.mro()) or c.node.name.endswith(("Mixin", "Base")) or c.node.name.startswith(("Base", "Abstract", "_"))

    def below(self, c, x):
        for n in ast.walk(self.tree):
            if isinstance(n, ast.ClassDef) and n is not c.node:
                d = self.class_of(n, self.m)
                if x in d.attrs and (d.mro() is None or c in d.mro()):
                    return True
        return False

    def call(self, n, env):
        v = self.ev(n.func, env)
        if v is ANY:
            if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
                w = env.get(n.func.value.id)
                said = w and w[0] == "said"
                w = w[1] if said else w
                if w and w[0] in ("self", "object") and n.func.attr not in self.set_somewhere and w[1].mro() and not self.below(w[1], n.func.attr):
                    v = self.ev(ast.Attribute(ast.Name("$", ast.Load()), n.func.attr, ast.Load()), {"$": ("object", w[1])})
                    if v and (w[0] == "self" or said) and v[0] == "def":
                        return self.arguments(n, Signature(v[1].args, v[1].name, v[2]), "warning")
            return
        if v[0] == "def":
            self.arguments(n, Signature(v[1].args, v[1].name, v[2]))
            self.types(n, v)
        elif v[0] == "class":
            cs = v[1].mro()
            if cs and all(c.plain for c in cs) and not any("__new__" in c.attrs for c in cs):
                c = next((c for c in cs if "__init__" in c.attrs), None)
                f = c and c.methods.get("__init__")
                if f is not None and not f.decorator_list:
                    self.arguments(n, Signature(f.args, v[1].node.name, 1))
                    self.types(n, ("def", f, 1))
                elif c is None and (n.args or n.keywords):
                    self.report("call", n, f"'{v[1].node.name}' takes no arguments")
        elif v[0] == "std" and callable(v[1]) and not isinstance(v[1], type):
            s = of_value(v[1], getattr(v[1], "__name__", "?"))
            if s:
                self.arguments(n, s)
        elif v[0] == "a":
            self.report("type", n, f"'{v[1]}' object is not callable")

    def arguments(self, n, s, severity="error"):
        w = s.wrong(n)
        if w:
            self.report("call", n, *w, severity)

    def types(self, n, v):
        """Constants that do not fit the annotation of a parameter"""
        f, skip = v[1], v[2]
        ps = [*f.args.posonlyargs, *f.args.args][skip:]
        given = list(zip(ps, n.args)) if not any(isinstance(x, ast.Starred) for x in n.args) else []
        by = {p.arg: p for p in [*ps, *f.args.kwonlyargs]}
        for p, x in given + [(by[k.arg], k.value) for k in n.keywords if k.arg in by]:
            a, t = p.annotation, isinstance(x, ast.Constant) and type(x.value).__name__
            if isinstance(a, ast.Name) and a.id in ("int", "float", "str", "bytes", "bool") and a.id not in self.m.names and t in SAMPLES and t != a.id and (t, a.id) not in (("int", "float"), ("bool", "int"), ("bool", "float"), ("int", "bool")):
                self.report("type", x, f"'{p.arg}' of '{f.name}' is of type {a.id}, not {t}", "", "warning")


class Flow:
    """Which locals certainly, and which possibly, have a value at each point of a function"""

    def __init__(self, lint, f, params, outer):
        self.lint, self.f, self.outer, self.said = lint, f, outer, set()
        self.locals = set()

        def collect(n):
            for c in ast.iter_child_nodes(n):
                if isinstance(c, ast.Name) and not isinstance(c.ctx, ast.Load):
                    self.locals.add(c.id)
                elif isinstance(c, (*FUNCTION, ast.ClassDef)):
                    self.locals.add(c.name)
                    self.outer = self.outer | {x for y in ast.walk(c) if isinstance(y, ast.Nonlocal) for x in y.names}
                    continue
                elif isinstance(c, ast.ExceptHandler) and c.name:
                    self.locals.add(c.name)
                elif isinstance(c, (ast.Import, ast.ImportFrom)):
                    self.locals |= {x.asname or x.name.split(".")[0] for x in c.names}
                elif isinstance(c, ast.pattern):
                    self.locals |= {x for x in (getattr(c, "name", None), getattr(c, "rest", None)) if x}
                elif isinstance(c, SCOPE):
                    self.locals |= {y.target.id for y in ast.walk(c) if isinstance(y, ast.NamedExpr)}
                    continue
                collect(c)
        collect(ast.Module(f.body, []))
        self.locals -= self.outer
        self.params = params
        self.open = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("exec", "locals") for n in ast.walk(f)) or "*" in self.locals

    def run(self):
        if self.open:
            return
        self.loops = []
        self.body(self.f.body, (frozenset(self.params), frozenset(self.params)))

    # a state: (names that surely have a value, names that may have one), or None: this point is not reached
    @staticmethod
    def join(*states):
        states = [s for s in states if s is not None]
        if not states:
            return None
        sure, may = states[0]
        for a, b in states[1:]:
            sure, may = sure & a, may | b
        return sure, may

    def use(self, e, s):
        """Looks at the names in an expression, in the order in which they are evaluated -> state"""
        if e is None or s is None:
            return s
        if isinstance(e, ast.Name):
            if isinstance(e.ctx, ast.Load) and e.id in self.locals and e.id not in s[0]:
                if e.id not in self.said:
                    self.said.add(e.id)
                    if e.id not in s[1]:
                        self.lint.report("unbound", e, f"'{e.id}' is used before it has a value")
                    else:
                        self.lint.report("unbound", e, f"'{e.id}' may not have a value here", "", "warning")
            return s
        if isinstance(e, ast.NamedExpr):
            s = self.use(e.value, s)
            return s and self.bind([e.target.id], s)
        if isinstance(e, ast.BoolOp):
            s = self.use(e.values[0], s)
            r = s
            for v in e.values[1:]:
                r = self.use(v, r)
            return self.join(s, r) if not isinstance(e.op, ast.And) else self.join(s, r)
        if isinstance(e, ast.IfExp):
            s = self.use(e.test, s)
            t = self.true(e.test, s)
            return self.join(self.use(e.body, t), self.use(e.orelse, s))
        if isinstance(e, ast.Lambda):
            return s
        if isinstance(e, SCOPE):
            s = self.use(e.generators[0].iter, s)
            names = [y.target.id for y in ast.walk(e) if isinstance(y, ast.NamedExpr)]
            return s and (s[0], s[1] | set(names))
        for c in ast.iter_child_nodes(e):
            s = self.use(c, s)
        return s

    def bind(self, names, s):
        return s and (s[0] | set(names), s[1] | set(names))

    def true(self, test, s):
        """The state where the test is true: `a and (x := ...)` has bound x"""
        if s is None:
            return None
        names = [e.target.id for v in (test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]) for e in
                 [v, *([v.left] if isinstance(v, ast.Compare) else [])] if isinstance(e, ast.NamedExpr)]
        return self.bind(names, s) if names else s

    def target(self, t, s):
        for n in ast.iter_child_nodes(t) if not isinstance(t, ast.Name) else ():
            s = self.target(n, s) if isinstance(n, (ast.Name, ast.Tuple, ast.List, ast.Starred)) and not isinstance(t, (ast.Attribute, ast.Subscript)) else self.use(n, s)
        return self.bind([t.id], s) if isinstance(t, ast.Name) and s else s

    def body(self, stmts, s):
        for x in stmts:
            if s is None:
                return None
            s = self.stmt(x, s)
        return s

    def stmt(self, x, s):
        if isinstance(x, (ast.Return, ast.Raise)):
            for c in ast.iter_child_nodes(x):
                s = self.use(c, s)
            return None
        if isinstance(x, (ast.Break, ast.Continue)):
            if self.loops:
                self.loops[-1][isinstance(x, ast.Continue)].append(s)
            return None
        if isinstance(x, ast.Assign):
            s = self.use(x.value, s)
            for t in x.targets:
                s = self.target(t, s)
            return s
        if isinstance(x, ast.AnnAssign):
            if x.value is not None:
                s = self.target(x.target, self.use(x.value, s))
            return s
        if isinstance(x, ast.AugAssign):
            if isinstance(x.target, ast.Name):
                s = self.use(ast.copy_location(ast.Name(x.target.id, ast.Load()), x.target), s)
            return self.target(x.target, self.use(x.value, s))
        if isinstance(x, ast.Delete):
            for t in x.targets:
                if isinstance(t, ast.Name):
                    s = s[0] - {t.id}, s[1]          # (what is done with it afterwards is not looked at closely)
                else:
                    s = self.target(t, s)
            return s
        if isinstance(x, (*FUNCTION, ast.ClassDef)):
            for d in x.decorator_list + ([*x.args.defaults, *x.args.kw_defaults] if isinstance(x, FUNCTION) else x.bases):
                s = self.use(d, s)
            return self.bind([x.name], s)
        if isinstance(x, (ast.Import, ast.ImportFrom)):
            return self.bind([a.asname or a.name.split(".")[0] for a in x.names], s)
        if isinstance(x, ast.If):
            s = self.use(x.test, s)
            c = x.test.value if isinstance(x.test, ast.Constant) else None
            a = self.body(x.body, self.true(x.test, s)) if c is None or c else None
            b = self.body(x.orelse, s) if c is None or not c else None
            return self.join(a, b)
        if isinstance(x, (ast.For, ast.AsyncFor, ast.While)):
            loop = isinstance(x, ast.While)
            s = self.use(x.test if loop else x.iter, s)
            always = loop and isinstance(x.test, ast.Constant) and x.test.value
            if s is None:
                return None
            later = {n.id for n in ast.walk(x) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} & self.locals
            again = s[0], s[1] | later               # a later round
            self.loops.append(([], []))
            r = self.body(x.body, self.true(x.test, again) if loop else self.target(x.target, again))
            breaks, conts = self.loops.pop()
            out = None if always else self.join(s, r, *conts)
            out = self.body(x.orelse, out) if x.orelse and out else out
            return self.join(out, *breaks)
        if isinstance(x, (ast.With, ast.AsyncWith)):
            for i in x.items:
                s = self.use(i.context_expr, s)
                if i.optional_vars is not None:
                    s = self.target(i.optional_vars, s)
            r = self.body(x.body, s)
            return r if r is not None else self.hidden(x.body, s)      # the exit may swallow an exception
        if isinstance(x, (ast.Try, ast.TryStar)):
            r = self.body(x.body, s)
            before = self.hidden(x.body, s)          # an exception can come from anywhere in it
            outs = [self.body(x.orelse, r) if r else None]
            for h in x.handlers:
                t = self.use(h.type, before)
                t = self.bind([h.name], t) if h.name else t
                t = self.body(h.body, t)
                outs.append((t[0] - {h.name}, t[1]) if t and h.name else t)
            out = self.join(*outs)
            if x.finalbody:
                f = self.body(x.finalbody, (s[0], self.hidden([*x.body, *x.orelse, *(y for h in x.handlers for y in h.body)], s)[1]))
                if f is None:
                    return None
                out = out and (out[0] | (f[0] - s[0]), out[1] | f[1])
            return out
        if isinstance(x, ast.Match):
            s = self.use(x.subject, s)
            outs, whole = [], False
            for c in x.cases:
                names = [y for p in ast.walk(c.pattern) for y in (getattr(p, "name", None), getattr(p, "rest", None)) if y]
                t = self.bind(names, s)
                t = self.use(c.guard, t) if c.guard else t
                outs.append(self.body(c.body, t))
                whole |= c.guard is None and isinstance(c.pattern, ast.MatchAs) and c.pattern.pattern is None
            return self.join(*outs, *(() if whole else (s,)))
        if isinstance(x, ast.Assert):
            s = self.use(x.test, s)
            return None if isinstance(x.test, ast.Constant) and not x.test.value else self.true(x.test, s)
        if isinstance(x, ast.Expr):
            s = self.use(x.value, s)
            f = x.value.func if isinstance(x.value, ast.Call) else None
            leaves = f is not None and ast.unparse(f) in ("sys.exit", "exit", "quit", "os._exit", "os.abort", "self.fail", "self.skipTest", "pytest.fail", "pytest.skip")
            return None if leaves else s
        for c in ast.iter_child_nodes(x):
            if isinstance(c, ast.expr):
                s = self.use(c, s)
        return s

    def hidden(self, body, s):
        """The state after some part of these statements"""
        names = set()
        for x in body:
            for n in ast.walk(x):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    names.add(n.id)
                elif isinstance(n, (*FUNCTION, ast.ClassDef)):
                    names.add(n.name)
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    names |= {a.asname or a.name.split(".")[0] for a in n.names}
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    names.add(n.name)
                elif isinstance(n, ast.pattern):
                    names |= {y for y in (getattr(n, "name", None), getattr(n, "rest", None)) if y}
        return s and (s[0], s[1] | names)


def check(src, file="<source>", near=None):
    """-> [Diag]"""
    try:
        global reading
        reading = os.path.abspath(file)
        l = Lint(src, file, near)
    except SyntaxError as e:
        return [Diag("syntax", e.lineno or 1, (e.offset or 1) - 1, e.msg, file=file)]
    except ValueError as e:
        return [Diag("syntax", 1, 0, str(e), file=file)]
    out, seen = l.run(), set()
    return [d for d in sorted(out, key=lambda d: (d.line, d.col)) if (d.line, d.col, d.code) not in seen and not seen.add((d.line, d.col, d.code))]
