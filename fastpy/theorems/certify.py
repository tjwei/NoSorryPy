"""Writes the certificates.  A theorem is used by the compiler when
  1. Lean accepts the proof, with no axioms but its own three;
  2. the model that the proof speaks of is Python: every piece of it that the theorem uses was compared with Python (meaning.py).  A theorem with a piece that
     nobody has compared is itself compared on random arguments; so is every theorem with --compare;
  3. the compiled `after` is faster than the compiled `before`."""
import ast
import concurrent.futures
import json
import os
import random
import subprocess
import sys
import tempfile
import textwrap
import time

from . import conjectures, meaning, rules
from .rules import CERTIFICATES, GAIN, LEAN, Pass, Rule, certificates, every, key

AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
HEAD = "from __future__ import annotations\nclass GiveUp(Exception): pass\n"


def prove(rule):
    """None, or what is wrong; rule.assumes: the conjectures that Lean says the proof rests on"""
    rule.assumes = []
    try:
        text = rule.text()
    except OSError:
        return "there is no proof (.lean)"
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, rule.name + ".lean")
        with open(path, "w") as f:
            f.write(text)
        try:
            p = subprocess.run(["lean", "+" + LEAN, path], capture_output=True, text=True, timeout=300)
        except OSError:
            return "Lean is not installed"
        except subprocess.TimeoutExpired:
            return "Lean needs more than 300 s"
    out = p.stdout + p.stderr
    last = " ".join(out[out.rfind("'checked'"):].split()) if "'checked'" in out else ""          # (a long list takes several lines)
    if isinstance(rule, Pass) and "Unknown constant `possible`" in out:
        return "nothing shows that its premises can be met: it needs a theorem `possible`"
    if p.returncode or ": error" in out:
        return next((x for x in out.splitlines() if "error" in x), "failed").replace(path, rule.name + ".lean")
    if "does not depend on any axioms" in last and not isinstance(rule, Pass):
        return None
    if isinstance(rule, Pass):
        also = " ".join(out[out.find("'possible'"):out.rfind("'checked'")].split())
        if not (used := set(also.partition("[")[2].partition("]")[0].replace(" ", "").split(",")) - {""}) <= AXIOMS:
            return f"that its premises can be met (theorem possible) rests on {', '.join(sorted(used - AXIOMS))}"
    used = set(last.partition("[")[2].partition("]")[0].replace(" ", "").split(",")) - {""}
    known = {f"Conjecture.{n}" for n in conjectures.every()}
    rule.assumes = sorted(x.partition(".")[2] for x in used & known)
    for c in (c for n, c in conjectures.every().items() if n in rule.assumes):
        s = conjectures.state(c) or conjectures.look(c)
        new = meaning.unknown(c.says)
        if "refuted" in s:
            return f"it rests on the conjecture {c.name}, which is false: {s['refuted']}"
        if new:
            return f"it rests on the conjecture {c.name}, and nobody has compared its {', '.join(new)} with Python"
    return None if (used or "does not depend" in last) and used <= AXIOMS | known else f"the proof uses {', '.join(sorted(used - AXIOMS - known)) or 'nothing that can be seen'}"


def argument(t, r, n):
    """A random value for a parameter of the type t; n: how large"""
    near = r.choice((3, 20, 70, 10**6, 2**70))
    number = {"int": lambda: r.randrange(-near, near), "bool": lambda: r.random() < .5, "Num": lambda: r.randrange(-near, near), "Any": lambda: r.randrange(-near, near), "Key": lambda: r.randrange(-near, near)}
    if t.startswith("Items["):
        return [number[t[6:-1]]() for _ in range(n)]
    return r.choice((number["int"], lambda: r.randrange(-2, 30)))() if t == "int" else number[t]()


def compare(rule, count=3000):
    """None, or arguments for which the two sides differ in Python"""
    g = {}
    exec(HEAD + rule.source, g)
    r = random.Random(1)
    big = any(isinstance(n, ast.Name) and n.id == "range" for n in ast.walk(rule.before))
    for k in range(count):
        args = [argument(t, r, r.randrange(12)) for t in rule.params.values()]
        if big:
            args = [min(a, 500) if type(a) is int else a for a in args]
        try:
            y = g["after"](*args)
        except (g["GiveUp"], ValueError, IndexError, ZeroDivisionError, OverflowError):
            continue
        try:
            x = g["before"](*args)
        except Exception as e:
            x = e
        if type(x) is not type(y) or x != y:
            return f"before{tuple(args)} is {x!r}, after gives {y!r}"


USE = """
def run(k, {params}):
    s = 0
    for i in range(k):
        s = s + (1 if ({text}) == i else 0)
    return s
"""


def program(rule):
    """A program that uses the left side in a loop, with annotations"""
    gen = {"Items[int]": ("a: list[int]", "((v + i) % 50 for v in a)"), "Items[bool]": ("a: list[int]", "(v + i == 77 for v in a)"), "Items[Num]": ("a: list[int]", "(v + i for v in a)"), "Items[Any]": ("a: list[int]", "(v + i for v in a)"), "Items[Key]": ("a: list[int]", "((v + i) % 50 for v in a)"), "int": ("n: int", "(n + i) % 50"), "Key": ("n: int", "(n + i) % 50")}
    ps, names = [], {}
    for x, t in rule.params.items():
        p, e = gen[t]
        if x != next(iter(rule.params)):             # (a name of its own for each)
            p, e = p.replace("a:", f"a_{x}:").replace("n:", f"n_{x}:"), e.replace("in a)", f"in a_{x})").replace("(n ", f"(n_{x} ")
        ps.append(p)
        names[x] = ast.parse(e, mode="eval").body

    class Put(ast.NodeTransformer):
        def visit_Name(self, n):
            return names.get(n.id, n)
    text = ast.unparse(Put().visit(ast.parse(ast.unparse(rule.pattern), mode="eval").body))
    return "from fastpy import native\n" + USE.format(params=", ".join(ps), text=text).replace("def run(k,", "def run(k: int,").replace("):\n    s", ") -> int:\n    s", 1).replace("\ndef", "\n@native\ndef", 1), len(ps)


SLOWER = 0.8                                         # what a rule may cost where it does not help


def speed(rule):
    """How many times faster `after` is, compiled; what it was measured with"""
    from ..core import driver
    src, n = program(rule)
    src = src.replace("from fastpy import native\n", "").replace("@native\n", "")
    # numbers far apart, and near each other: a rule may be for one of these, but then the other must not suffer
    kinds = [[[(k * 37 + 11) % m for k in range(60)] if "Items" in t else 60 for t in rule.params.values()] for m in (1000, 30)]
    saved, out = rules.library, []
    from . import apply
    old = apply.library
    try:
        for lib in {}, {rule.name: rule}:
            apply.library = lambda lib=lib: lib
            mod, ns = driver.load(src, "<theorem>")
            funcs, _, m = driver.build(src, "<theorem>")
            used = [x for f in funcs.values() for x in getattr(f.lower, "used", ())]
            if bool(lib) != (rule.name in used):
                return 0.0, "it is not recognised in a program"
            run, reps, best, v = mod.run, 200, [1e9, 1e9], [None, None]
            for _ in range(16):
                for k, args in enumerate(kinds):
                    t = time.perf_counter()
                    v[k] = run(reps, *args)
                    best[k] = min(best[k], time.perf_counter() - t)
            out.append((best, v))
    finally:
        apply.library = old
        assert rules.library is saved
    if out[0][1] != out[1][1]:
        return 0.0, f"compiled, the results differ: {out[0][1]} and {out[1][1]}"
    gains = [a / b for a, b in zip(out[0][0], out[1][0])]
    return (max(gains) if min(gains) > SLOWER else min(gains)), ""


def save(d, cs):
    with open(os.path.join(d, CERTIFICATES), "w") as f:
        json.dump(dict(sorted(cs.items())), f, indent=1)
        f.write("\n")


def certify(names=(), always=False):
    """always: compare every theorem with Python, also where the proof is enough"""
    todo = [r for r in every() if not names or r.name in names]
    if any(isinstance(r, Rule) for r in todo) and meaning.tried() is None:
        wrong = meaning.certify()                    # the model, the translation, Lean or Python is not what it was
        print("the model:", f"no: {wrong[0]}" if wrong else f"{len(meaning.tried())} pieces are the same in Python", flush=True)
        if wrong:                                    # then a proof says nothing
            if not os.path.exists(meaning.CERTIFICATE):
                for d in {os.path.dirname(r.path) for r in every()}:
                    save(d, {n: c for n, c in certificates(d).items() if c["gain"] == 1e9})
            return True
    for c in conjectures.every().values():           # looked at each time; what rests on a false one is withdrawn, asked for or not
        if c.proof is None:
            s = conjectures.look(c)
            print(f"{c.name:22}", f"conjecture, false: {s['refuted']}" if "refuted" in s else f"conjecture, no counterexample in {s['had']} calls", flush=True)
            for d in rules.directories() if "refuted" in s else ():
                cs = certificates(d)
                gone = [n for n, x in cs.items() if c.name in x.get("assumes", ())]
                if gone:
                    save(d, {n: x for n, x in cs.items() if n not in gone})
                    print(f"{'':22} withdrawn: {', '.join(gone)}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        bad = dict(zip([r.path for r in todo], pool.map(prove, todo)))
    failed = 0
    for r in todo:
        d = os.path.dirname(r.path)
        cs = certificates(d)
        cs.pop(r.name, None)
        why, gain, how, new = bad[r.path], None, "proof", []
        if why is None and isinstance(r, Rule):
            new = meaning.missing(r)
            how = "compared" if new or always else "proof"
            why = compare(r) if new or always else None
            if why is None:
                gain, why = speed(r)
                why = why or None
        elif why is None and isinstance(r, Pass):
            gain = 1e9                               # what it brings is measured by the pass's own benchmarks
        if why is None:
            cs[r.name] = {"key": key(r), "gain": round(gain, 2), "by": how, **({"assumes": r.assumes} if r.assumes else {})}
        failed += why is not None
        rests = f"  (if {', '.join(r.assumes)} holds)" if why is None and r.assumes else ""
        print(f"{r.name:22}", f"no: {why}" if why else "proved" if gain == 1e9 else f"proved, {gain:.2f}x" + ("" if gain >= GAIN else "  (not used: not faster)") + (f"  (compared with Python: {', '.join(new) or 'as you asked'})" if how == "compared" else "") + rests, flush=True)
        save(d, cs)
    return failed > 0


def show():
    for r in every():
        c = certificates(os.path.dirname(r.path)).get(r.name)
        state = "not proved" if not c else "changed since it was proved" if c["key"] != key(r) else "in use" if c["gain"] >= GAIN else f"proved, but not faster ({c['gain']}x)"
        if c and c.get("assumes") and state != "changed since it was proved":
            state = f"if {', '.join(c['assumes'])} holds" + ("" if conjectures.allowed() else " (not used)")
        print(f"{r.name:22} {state:30} {r.doc.splitlines()[0] if r.doc else ''}")
        if isinstance(r, Rule) and sys.stdout.isatty():
            print(textwrap.indent(ast.unparse(r.pattern), " " * 24))
    for c in conjectures.every().values():
        s = conjectures.state(c)
        on = [n for d in rules.directories() for n, x in certificates(d).items() if c.name in x.get("assumes", ())]
        print(f"{c.name:22} {'conjecture, proved' if c.proof is not None else 'conjecture, not looked at' if not s else 'conjecture, false' if 'refuted' in s else 'conjecture':30} {'rests on it: ' + ', '.join(on) if on else c.doc.splitlines()[0] if c.doc else ''}")
