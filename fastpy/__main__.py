"""python -m fastpy script.py [args]: run an unmodified, type-annotated program with @native on
every module-level function whose parameters are all annotated."""
import ast
import sys


def annotated(n):
    a = n.args
    return not (n.decorator_list or a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs) and all(x.annotation for x in a.args) \
        and (a.args or n.returns)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    sys.argv = sys.argv[1:]
    import os
    sys.path[0] = os.path.dirname(os.path.abspath(path))
    with open(path) as f:
        tree = ast.parse(f.read(), path)
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and annotated(n):
            n.decorator_list = [ast.copy_location(ast.Name("__fastpy_native__", ast.Load()), n)]
    import fastpy
    m = type(sys)("__main__")
    m.__file__ = path
    m.__fastpy_native__ = fastpy.native
    sys.modules["__main__"] = m
    exec(compile(tree, path, "exec"), m.__dict__)


main()
