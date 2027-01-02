"""python -m fastpy.core check FILE... [--json]     report every problem, without running anything
       --mode no_python,no_side_effect,...      also ask for these about every function; nothing in the program has to be changed
       --assume "f: 0 <= n < 1000"              a premise for a function, as @native(assume="...") would say it
       --only f,Class.g    --lines FIRST-LAST   only about these functions, or these lines
       --lean                                   let Lean look at the proofs
       --native                                 hold the file to the types of native code, also if it does not import fastpy
   python -m fastpy.core suggest [--write] FILE [arguments]    run it once, and look for premises that make its functions faster (suggest.py)
   python -m fastpy.core explain [--json] [--threads] FILE|-m MODULE [arguments]    run it once, and say what keeps its functions from being fast (explain.py)
   python -m fastpy.core run script.py|-m module [arguments]    compile everything that is imported, then run it
   python -m fastpy.core build [-j N] PACKAGE|FILE|DIRECTORY|stdlib     the same ahead of time, optimised
   python -m fastpy.core ir|llvm|llvm-opt|c FILE    show a stage of the compilation"""
import ast
import os
import sys


def main(argv):
    from .. import UNSUPPORTED
    if UNSUPPORTED and argv[:1] in (["run"], ["build"], ["suggest"], ["explain"]):
        sys.exit(UNSUPPORTED)
    if argv[:1] == ["run"] and argv[1:]:
        from . import hook
        return hook.main(argv[1:])
    if argv[:1] == ["explain"] and argv[1:]:
        from . import explain
        return explain.main(argv[1:])
    if argv[:1] == ["build"] and argv[1:]:
        from . import build
        return build.main(argv[1:])
    if argv[:1] == ["suggest"] and argv[1:]:
        from . import suggest
        return suggest.main(argv[1:])
    from . import be_c, be_llvm, ir
    from .check import to_json
    from .driver import build
    if len(argv) < 2 or argv[0] not in ("check", "ir", "llvm", "llvm-opt", "c"):
        print(__doc__)
        return 2
    what = argv[0]
    if what == "check":
        return check(argv[1:])
    files = [a for a in argv[1:] if not a.startswith("--")]
    found = []
    for name in files:
        with open(name) as f:
            funcs, diags, _ = build(f.read(), name)
        found += diags
        if funcs:
            print({"ir": lambda: "\n\n".join(map(ir.dump, funcs.values())), "llvm": lambda: be_llvm.text(funcs),
                   "llvm-opt": lambda: str(be_llvm.optimize(be_llvm.text(funcs))[0]), "c": lambda: be_c.text(funcs)[0]}[what]())
    for d in found:
        print(d, file=sys.stderr)
    return any(d.severity == "error" for d in found)


def check(argv):
    import argparse
    from ..theorems import claims
    from . import assume, lint
    from .check import Diag, to_json
    from .driver import build, goals
    p = argparse.ArgumentParser("python -m fastpy.core check")
    names = lambda x: [y.strip().replace("-", "_") for y in x.split(",") if y.strip()]
    p.add_argument("files", nargs="+")
    p.add_argument("--mode", "--modes", type=names, default=[])
    p.add_argument("--only", type=lambda x: x.split(","))
    p.add_argument("--lines", type=lambda x: tuple(map(int, x.split("-"))))
    p.add_argument("--lean", action="store_true")
    p.add_argument("--native", action="store_true", help="hold the file to the types of native code, also if it does not import fastpy")
    p.add_argument("--json", action="store_true")
    p.add_argument("--assume", action="append", default=[], metavar="F: PREMISE")
    a = p.parse_args(argv)
    if a.assume:
        os.environ["FASTPY_ASSUME"] = ";".join([os.environ.get("FASTPY_ASSUME", ""), *a.assume])
    if set(a.mode) - claims.GOALS:
        p.error(f"no such mode: {', '.join(sorted(set(a.mode) - claims.GOALS))}; there are {', '.join(sorted(claims.GOALS))}")
    found, answers, names = [], [], set()
    for name in a.files:
        with open(name) as f:
            src = f.read()
        diags = lint.check(src, name)
        found += diags
        if any(d.code == "syntax" for d in diags):
            continue
        if a.native or any(x in src for x in ("@native", "fastpy")):       # what it says about itself
            found += [d for d in build(src, name, soft=True)[1] if not any(d.line == x.line and d.code == x.code for x in diags)]
        tree = goals(ast.parse(src))
        names |= {f for f, _ in assume.functions(tree)}
        found += [Diag(code, line, 0, f"'{f}': {why}", severity=sev, file=name) for f, line, code, sev, why in assume.report(tree) if not any((d.line, d.code) == (line, code) for d in found if d.file == name)]
        if a.mode:
            program = claims.read(src, name)
            for f, (first, last) in lint.functions(src).items():
                if a.only and f not in a.only or a.lines and (last < a.lines[0] or first > a.lines[1]):
                    continue
                new = [program.ask(m, f, a.lines) for m in a.mode]
                answers += [(name, first, x) for x in new]
    if assume.wishes().keys() - names and a.assume:
        p.error(f"there is no function {', '.join(sorted(assume.wishes().keys() - names))}")
    if a.lean:
        claims.lean([x for _, _, x in answers])
    for name, first, x in answers:
        if x.why or x.lean not in (None, "accepted"):
            for line, why in x.why or [(first, x.lean)]:
                found.append(Diag("not-proved", line or first, 0, f"{x.where}: {x.claim} is {x.verdict}: {why}", file=name))
    found.sort(key=lambda d: (a.files.index(d.file) if d.file in a.files else 0, d.line, d.col))
    if a.json:
        print(to_json(found))
    else:
        for d in sorted(found, key=lambda d: (d.file, d.line, d.col)):
            print(d)
        for name, _, x in answers:
            if not x.why:
                print(f"{name}: {x}")
    return any(d.severity == "error" for d in found)


sys.exit(main(sys.argv[1:]))
