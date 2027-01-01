"""Everything that the compiler promises, checks or assumes about a program is a claim: a statement with a definition, the part of the program that it is
about, and what is known about it.

  who asks     @native(no_python=True), `with no_python:`, or the command line (no change to the program)       modes
               the compiler itself, before it may change the program                                          optimisations (`independent`)
               every program                                                                                   static checks (fastpy/core/lint.py)
  who answers  a general theorem of the library, applied to this function (Lean can look at every such proof), or a check of the syntax tree
  the answer   proved | refuted (it does not hold, or there is no proof: `why` tells where) | proved if `needs` holds, which compiled code tests when it runs

One list, so that a mode is not an option with a behaviour of its own: it is the name of a statement."""
import ast
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field

from ..core import ir
from .rules import LEAN


@dataclass(frozen=True)
class Claim:
    name: str
    means: str
    theorem: str | None = None                       # the file in library/ that has the definition and the general proof
    lines: bool = False                              # can it be about some lines of a function?
    goal: bool = True                                # can a program ask for it?
    implies: tuple = ()                              # claims that follow from it (proved in the library)
    needs: tuple = ()                                # claims that it is made of


CLAIMS = {c.name: c for c in (
    Claim("no_side_effect", "whatever existed before the call holds the same afterwards", "effects"),
    Claim("no_python", "no Python code runs, and nothing is left to the interpreter", "steps", True),
    Claim("no_gil", "no Python object is made, counted or freed, as long as no exception is raised", "steps", True, implies=("no_python",)),
    Claim("known_types", "every value has a type that the compiler knows", "steps", True),
    Claim("parallel", "a loop has iterations that do not depend on each other, and they are shared among the processors", "parallel", needs=("independent", "no_gil")),
    Claim("independent", "no iteration of a loop writes what another one reads or writes", "parallel", True, False),
    Claim("thread_safe", "other threads may run meanwhile, without the GIL: everything is as if the whole call had happened in one moment", "threads"),
    Claim("consistent", "what a function takes for granted can hold: there is an example.  Refuted: 1 = 0 follows from it", "premises"),
    Claim("checked", "no name, attribute, argument or operand is certainly wrong", None, True, False),
)}
GOALS = {n for n, c in CLAIMS.items() if c.goal}


@dataclass
class Answer:
    claim: str
    where: str                                       # function
    why: list = field(default_factory=list)          # [(line, reason)]; empty: proved
    needs: list = field(default_factory=list)        # what is tested when the program runs
    proof: object = None
    lines: tuple | None = None
    lean: str | None = None                          # "accepted", or what is wrong
    refuted: bool = False                            # certainly wrong, not only without a proof (then `proof` shows that)
    note: str = ""

    @property
    def proved(self):
        return not self.why

    @property
    def verdict(self):
        return "proved" if not self.why else "refuted" + (f" ({self.lean} by Lean)" if self.lean == "accepted" else "") if self.refuted else "not proved"

    def __str__(self):
        at = f"{self.where}{':%d-%d' % self.lines if self.lines else ''}"
        if self.why:
            return f"{at}: {self.claim} is {self.verdict}: " + "; ".join((f"line {x}: " if x else "") + y for x, y in self.why[:3]) + (f" (and {len(self.why) - 3} more)" if len(self.why) > 3 else "")
        return f"{at}: {self.claim} is proved" + (f", {self.lean} by Lean" if self.lean else "") + (f", if {'; '.join(self.needs)} (tested when it runs)" if self.needs else "") + (f": {self.note}" if self.note else "")


class Program:
    """The functions of a program as the source means them (IR), and why the others could not be read"""

    def __init__(self, funcs, m, bad=None, nodes=None):
        from ..core import driver
        self.funcs, self.m, self.bad, self.nodes = funcs, m, bad or {}, nodes or {}
        self.names = {k: what for what, k in m.table.items()} if m else {}
        self.classes = {n: c for n, c in m.classes.items() if n != driver.MODULE} if m else {}
        self.code = {}

    def translated(self, how):
        if how not in self.code:
            from . import effects, steps
            finalizers = any("__del__" in c.methods for c in self.classes.values())
            self.code[how] = {n: effects.Translate(f, self.names, finalizers) if how == "effects" else steps.Kinds(f, self.names, self.classes) for n, f in (self.funcs or {}).items()}
        return self.code[how]

    def ask(self, claim, f, lines=None):
        """Does the claim hold for the function f, or for these lines of it?"""
        from . import effects, steps
        if claim == "consistent":                    # (this is about what is written, whether it can be compiled or not)
            from ..core import assume
            what, why, example = assume.answer(self.nodes.get(f))
            if lines:
                return Answer(claim, f, [(lines[0], "this can only be asked about a whole function")], lines=lines)
            p = getattr(self.nodes.get(f), "fp_premises", None)
            return Answer(claim, f, why, proof=p if what in ("consistent", "contradictory") else None, refuted=what == "contradictory", note=f"for example {example}" if example else "it has no premises" if what == "none" else "")
        if f in self.bad:
            return Answer(claim, f, [self.bad[f]], lines=lines)
        if lines and not CLAIMS[claim].lines:
            return Answer(claim, f, [(lines[0], "this can only be asked about a whole function")], lines=lines)
        if claim == "parallel":
            from ..core import parallel
            found = parallel.look(self.funcs[f], self.funcs, self.names)
            good = [(line, xs) for line, why, _, xs in found if not why]
            return Answer(claim, f, [] if good else [y for _, why, *_ in found for y in why] or [(0, "it has no loop over a range")],
                          sorted({n for _, why, needs, _ in found if not why for n in needs}), proof=parallel.Proof(f, good) if good else None)
        if claim == "thread_safe":
            from . import threads
            p = threads.Proof(f, self.funcs, self.classes, {what: k for k, what in self.names.items()})
            return Answer(claim, f, list(p.why), proof=p)
        if claim == "no_side_effect":
            p = effects.Proof(f, self.translated("effects"))
        else:
            here = lines and next(((a, b) for a, b in [lines]), None)
            p = steps.Proof(claim, f, self.translated("steps"), here)
        return Answer(claim, f, list(p.why), proof=p, lines=lines)


def failures(tree, funcs_wanted, classes, build):
    """Compiles as many of these functions as possible -> (funcs, m, {function: (line, why not)})"""
    from ..core.units import place
    left, native, bad = set(funcs_wanted), set(classes), {}
    while left:
        funcs, diags, m = build(left, native)
        if funcs is not None:
            return funcs, m, bad
        drop, gone = set(), set()
        for d in (d for d in diags if d.severity == "error"):
            n, c = place(tree, d.line)
            if n in left:
                drop.add(n)
                bad.setdefault(n, (d.line, d.msg if hasattr(d, "msg") else d.message))
            elif c in native:
                gone.add(c)
                for x in [x for x in left if x.startswith(c + ".")]:
                    drop.add(x)
                    bad.setdefault(x, (d.line, d.message))
        if not drop and not gone:
            d = next((d for d in diags if d.severity == "error"), None)
            bad.update({x: (d.line if d else 0, d.message if d else "it cannot be compiled") for x in left})
            break
        left -= drop
        native -= gone
    return None, None, bad


def read(src, file="<source>"):
    """A program of any kind, with or without annotations -> Program.  Types that are not written are inferred."""
    from ..core import assume, driver
    tree = driver.goals(ast.parse(src, file))
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    clss = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    is_native = lambda d: any(ast.unparse(x).split(".")[-1] == "native" for x in d.decorator_list)
    marked = any(map(is_native, defs + clss))
    typed = lambda d, k=0: all(a.annotation is not None for a in [*d.args.posonlyargs, *d.args.args, *d.args.kwonlyargs][k:])
    methods = [(c, d) for c in clss for d in c.body if isinstance(d, ast.FunctionDef)]
    every = {d.name for d in defs} | {f"{c.name}.{d.name}" for c, d in methods}
    if marked or all(map(typed, defs)) and all(typed(d, 0 if any(ast.unparse(x) == "staticmethod" for x in d.decorator_list) else 1) for _, d in methods) and all(
            any(isinstance(n, ast.AnnAssign) for n in c.body) or not any(isinstance(n, ast.FunctionDef) for n in c.body) for c in clss):
        want = {d.name for d in defs if is_native(d) or not marked} | {f"{c.name}.{d.name}" for c, d in methods if is_native(c) or not marked}
        funcs, m, bad = failures(tree, want, {c.name for c in clss if is_native(c) or not marked}, lambda left, native: driver.build(tree, file, meaning=True, chosen=left, classes=native, soft=True))
        bad.update({x: (0, "it is not @native, so Python runs it") for x in every - want})
        return Program(funcs, m, bad, dict(assume.functions(tree)))
    from ..core import infer
    try:
        out, report, compiled = infer.propose(src)
    except Exception as e:                           # (a program that the inference cannot read)
        return Program(None, None, {x: (0, f"no types were found: {type(e).__name__}: {e}") for x in every}, dict(assume.functions(tree)))
    t = ast.parse(out)
    left = set(report["compiled"]) | {d.name for d in defs if typed(d) and d.returns is not None}      # (with types it can also be looked at if nobody calls it)
    for a, b in zip(defs, [n for n in t.body if isinstance(n, ast.FunctionDef)]):      # what is written counts, also where no call shows it
        if a.name == b.name and typed(a) and a.returns is not None and a.name not in report["compiled"]:
            b.args, b.returns = a.args, a.returns
    driver.goals(t)
    at = lines_of(tree, t)
    funcs, m, bad = failures(t, left, {n.name for n in t.body if isinstance(n, ast.ClassDef) and is_native(n)}, lambda left, native: driver.build(t, file, meaning=True, chosen=left, classes=native, soft=True))
    bad = {n: (at(x), y) for n, (x, y) in bad.items()}
    bad.update({x: (0, report["why"].get(x, "its types were not found").replace("never called", "it is never called here, so that the types of its parameters are not known")) for x in every - left})
    for i in {id(i): i for f in (funcs or {}).values() for b in f.blocks for i in [*b.ins, b.term] if i is not None}.values():
        i.line = i.line and at(i.line)               # (the lines of the user's file, not of what was compiled)
    nodes = dict(assume.functions(tree))
    for n, x in assume.functions(t):                 # (with the types that were found, more can be read)
        if getattr(x, "fp_premises", None) and n in nodes:
            for c in x.fp_premises.parts:
                c.line = at(c.line)
            x.fp_bad, x.fp_other = [(at(line), *r) for line, *r in x.fp_bad], [(at(line), *r) for line, *r in x.fp_other]
            nodes[n] = x
    return Program(funcs, m, bad, nodes)


def lines_of(old, new):
    """The inference writes the program anew: line of the new text -> line of the old one"""
    def flat(body, out):
        for s in body:
            if isinstance(s, (ast.ImportFrom, ast.Import)) or isinstance(s, ast.AnnAssign) and s.value is None or isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__fastpy_exact__":
                continue
            out.append(s)
            for x in ("body", "orelse", "finalbody"):
                flat(getattr(s, x, None) or (), out)
            for h in getattr(s, "handlers", ()):
                flat(h.body, out)
        return out

    def parts(t):
        r = {}
        for n in t.body:
            if isinstance(n, ast.FunctionDef):
                r[n.name] = n
            elif isinstance(n, ast.ClassDef):
                r.update({f"{n.name}.{d.name}": d for d in n.body if isinstance(d, ast.FunctionDef)})
        return r
    a, b, to = parts(old), parts(new), {}
    for n in a.keys() & b.keys():
        x, y = flat([a[n]], []), flat([b[n]], [])
        same = len(x) == len(y)
        for k, s in enumerate(y):
            to[s.lineno] = x[k].lineno if same else a[n].lineno
    return lambda n: to.get(n, to.get(max((k for k in to if k <= n), default=None), n))


def lean(answers):
    """Lets Lean look at the proofs of these answers, and notes in each what it said"""
    from .certify import AXIOMS
    from ..core import parallel
    from . import effects, premises, steps, threads
    todo = [a for a in answers if a.proof is not None and (not a.why or a.refuted)]
    for text, group in ((effects.library, [a for a in todo if a.claim == "no_side_effect"]), (parallel.library, [a for a in todo if a.claim == "parallel"]), (premises.library, [a for a in todo if a.claim == "consistent"]), (threads.library, [a for a in todo if a.claim == "thread_safe"]), (steps.library, [a for a in todo if a.claim not in ("no_side_effect", "parallel", "consistent", "thread_safe")])):
        if not group:
            continue
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "claims.lean")
            with open(path, "w") as f:
                f.write(text() + "\n" + "\n".join(a.proof.text(f"f{k}") for k, a in enumerate(group)))
            try:
                out = subprocess.run(["lean", "+" + LEAN, path], capture_output=True, text=True, timeout=300)
                said = out.stdout + out.stderr
            except OSError:
                said = "error: Lean is not installed"
            except subprocess.TimeoutExpired:
                said = "error: Lean needs more than 300 s"
        good = {int(x[1]): set((x[3] or "").replace("\n", "").replace(" ", "").split(",")) - {""} <= AXIOMS
                for x in re.finditer(r"'f(\d+)_\w+' (does not depend on any axioms|depends on axioms: \[([^\]]*)\])", said)}
        for k, a in enumerate(group):
            a.lean = "accepted" if good.get(k) else next((x for x in said.splitlines() if "error" in x), "not accepted")
    return answers
