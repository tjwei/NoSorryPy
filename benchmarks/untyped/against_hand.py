"""Compares the types that infer finds with those written by hand: python benchmarks/untyped/against_hand.py"""
import ast, collections, glob, json, os
here = os.path.dirname(os.path.abspath(__file__))
rep = json.load(open(os.path.join(here, "report.json")))
c, diff = collections.Counter(), []
for p in sorted(glob.glob(os.path.join(os.path.dirname(here), "b_*.py"))):
    b = os.path.basename(p)[2:-3]
    facts = rep[b]["facts"]
    want = {}
    for n in ast.parse(open(p).read()).body:
        for f, pre in [(n, "")] if isinstance(n, ast.FunctionDef) else [(m, n.name + ".") for m in n.body if isinstance(m, ast.FunctionDef)] if isinstance(n, ast.ClassDef) else []:
            want.update({f"{pre}{f.name}({a.arg})": a.annotation for a in f.args.args if a.annotation})
            if f.returns: want[f"{pre}{f.name} ->"] = f.returns
        if isinstance(n, ast.ClassDef):
            want.update({f"{n.name}.{s.target.id}": s.annotation for s in n.body if isinstance(s, ast.AnnAssign)})
    for k, t in want.items():
        t, g = ast.unparse(t), facts.get(k)
        kind = "same" if t == g else "not found" if g is None else "different"
        c[kind] += 1
        if kind != "same": diff.append(f"{b} {k}: by hand {t}, found {g}")
print(dict(c)); print("\n".join(diff))
