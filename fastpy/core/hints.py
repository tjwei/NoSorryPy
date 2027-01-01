"""Types kept in separate files: package/module.pyi, looked up in fastpy/hints and in the directories of FASTPY_HINTS.

The file is an ordinary stub.  A function in it with every parameter annotated is compiled with native types,
as if the source had those annotations and @native; the source itself is not touched."""
from io import open  # (a program may have put something else in builtins)
import os

DIRS = [d for d in os.environ.get("FASTPY_HINTS", "").split(os.pathsep) if d] + [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hints")]
used = {}


def find(name, package):
    for d in DIRS:
        p = os.path.join(d, *name.split("."))
        p = os.path.join(p, "__init__.pyi") if package else p + ".pyi"
        if os.path.exists(p):
            return p


def functions(body, prefix=""):
    import ast
    for n in body:
        if isinstance(n, ast.FunctionDef):
            yield prefix + n.name, n
        elif isinstance(n, ast.ClassDef):
            yield from functions(n.body, prefix + n.name + ".")


def merge(src, path, stub):
    """The module's syntax tree with the stub's annotations; names of the functions to compile natively."""
    import ast
    with open(stub) as f:
        s = ast.parse(f.read(), stub)
    hints, extra = dict(functions(s.body)), {}
    exec(compile(ast.Module([n for n in s.body if isinstance(n, (ast.Import, ast.ImportFrom))], []), stub, "exec"), extra)
    extra.pop("__builtins__", None)
    for n in ast.walk(s):                                    # names the stub imports are not names of the module
        if isinstance(n, ast.Name) and n.id in extra:
            n.id = "__fastpy_" + n.id
    tree, names = ast.parse(src, path), []
    for name, n in functions(tree.body):
        h = hints.get(name)
        if h is None:
            continue
        given = {a.arg: a for a in (*h.args.posonlyargs, *h.args.args, *h.args.kwonlyargs)}
        mine = [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs]
        if [a.arg for a in mine] != list(given):
            raise ValueError(f"{stub}: the parameters of {name} are not those of the source")
        at = lambda x, to: [ast.copy_location(y, to) for y in ast.walk(x)] and x
        for a in mine:
            if given[a.arg].annotation:
                a.annotation = at(given[a.arg].annotation, a)
        if h.returns:
            n.returns = at(h.returns, n)
        if "." not in name and not n.decorator_list and all(a.annotation for a in mine):
            n.decorator_list = [ast.copy_location(ast.Name("__fastpy_native__", ast.Load()), n)]
            names.append(name)
    return tree, names, {"__fastpy_" + k: v for k, v in extra.items()}


def code(name, path, src, stub, ns):
    """Code object of the module with native functions; prepares the native compiler for it."""
    import ast
    from .. import engine
    tree, names, extra = merge(src, path, stub)
    ns.update(extra)
    engine._asts[path] = tree, {(n.lineno, n.name): n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    ns["__fastpy_native__"] = engine.native
    used[name] = names
    return compile(tree, path, "exec", dont_inherit=True)
