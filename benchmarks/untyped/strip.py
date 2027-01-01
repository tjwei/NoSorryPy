"""Writes copies of the annotated benchmarks as ordinary Python: no types, no fastpy.

python benchmarks/untyped/strip.py [folder with b_*.py] [output folder]
The annotated programs are only read.  A class whose fields were declared gets the __init__ that they stood for."""
import ast
import glob
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))


class Strip(ast.NodeTransformer):
    def visit_arg(self, n):
        n.annotation = None
        return n

    def visit_FunctionDef(self, n):
        n.returns = None
        n.decorator_list = [d for d in n.decorator_list if ast.unparse(d) not in ("native", "jit")]
        self.generic_visit(n)
        return n

    def visit_AnnAssign(self, n):
        self.generic_visit(n)
        return ast.copy_location(ast.Assign([n.target], n.value), n) if n.value is not None else None

    def visit_ImportFrom(self, n):
        return None if n.module in ("fastpy", "__future__") else n

    def visit_ClassDef(self, n):
        n.decorator_list = [d for d in n.decorator_list if ast.unparse(d) != "native"]
        fields = [x.target.id for x in n.body if isinstance(x, ast.AnnAssign) and x.value is None]
        own = any(isinstance(x, ast.FunctionDef) and x.name == "__init__" for x in n.body)
        self.generic_visit(n)
        if fields and not own:
            if n.bases:
                raise SystemExit(f"{n.name}: fields together with a base class")
            n.body.insert(0, ast.parse(f"def __init__(self, {', '.join(fields)}):\n" + "\n".join(f"    self.{f} = {f}" for f in fields)).body[0])
        n.body = n.body or [ast.Pass()]
        return n


def strip(src):
    return ast.unparse(ast.fix_missing_locations(Strip().visit(ast.parse(src)))) + "\n"


if __name__ == "__main__":
    src, out = (sys.argv[1:] + [os.path.dirname(here), os.path.join(here, "plain")][len(sys.argv) - 1:])[:2]
    os.makedirs(out, exist_ok=True)
    for p in sorted(glob.glob(os.path.join(src, "b_*.py"))):
        with open(p) as f, open(os.path.join(out, os.path.basename(p)), "w") as g:
            g.write(strip(f.read()))
