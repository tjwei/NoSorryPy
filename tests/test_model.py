"""The meaning that the theorems give to Python (fastpy/theorems: model.lean, to_lean.py) is Python's; a wrong one is noticed; and what a proof cannot speak of has
no meaning.  Needs Lean, otherwise only the last part is tested.
python tests/test_model.py [first seed]"""
import ast
import concurrent.futures
import os
import subprocess
import sys

from fastpy.theorems import meaning, rules, to_lean

ok = True


def expect(what, good):
    global ok
    if not good:
        ok = False
        print("FAILED", what)


# ---- no meaning: where Lean would accept something else than what Python does
P = "a: int, xs: Items[int], ys: Items[int]"
NO = {
    "a chain of comparisons stops": "    return 1 < 0 < a // 0",
    "`and` stops": "    return a > 0 and a // 0 == 1",
    "a loop inside of a loop with the same variable": "    s = 0\n    for x in xs:\n        for x in ys:\n            s = s + 0\n        s = s + x\n    return s",
    "a loop over a variable that was there": "    x = 0\n    for x in xs:\n        a == a\n    return x",
    "the variable of a loop is assigned": "    s = 0\n    for x in xs:\n        if x < 0:\n            x = 5\n        s = s + x\n    return s",
    "the variable of a loop afterwards": "    for x in xs:\n        s = 1\n    return x",
    "a parameter is assigned": "    a = a + 1\n    return a",
    "it may have no value": "    if a > 0:\n        y = 1\n    return y",
    "a function that is a variable": "    len = a\n    return len(xs)",
    "a function as a value": "    return len == len",
    "a name of Lean": "    return id",
    "while": "    while a:\n        a = 1\n    return a",
}
for what, body in NO.items():
    try:
        text = to_lean.definition(ast.parse(f"def f({P}) -> int:\n{body}\n").body[0], "f")
        expect(f"{what}: has a meaning\n" + "\n".join(text[0]), False)
    except to_lean.NoMeaning:
        pass

# ---- what is in use rests on the model as it is now
have = meaning.tried()
expect("the model has been compared since it was changed: python -m fastpy.theorems check", have is not None)
for r in rules.every():
    if isinstance(r, rules.Rule):
        by = rules.certificates(os.path.dirname(r.path)).get(r.name, {}).get("by")
        expect(f"{r.name}: {by}, {meaning.missing(r)}", by == ("compared" if meaning.missing(r) else "proof") or by == "compared")
new = ast.parse("def f(a: int) -> int:\n    return abs(a) ^ 2").body[0]
expect("a new piece has a name of its own", have is None or {"abs()", "BitXor"} <= to_lean.parts(new) - have)

# ---- the model against Python, and wrong models
WRONG = {
    "2 ** -1": ("def pow (a b : Int) : Option Int := if b < 0", "def pow (a b : Int) : Option Int := if b < -999"), "a ** b is a * b": ("some (a ^ b.toNat)", "some (a * b.toNat)"),
    "range(a, b) begins with 0": ("fun (k : Nat) => a + k", "fun (k : Nat) => (k : Int)"), "range(a, b) has b": ("(List.range (b - a).toNat)", "(List.range (b - a + 1).toNat)"),
    "// rounds to zero": ("some (a.fdiv b)", "some (a.tdiv b)"), "the sign of %": ("some (a.fmod b)", "some (a.tmod b)"), "x // 0": ("def floordiv (a b : Int) : Option Int := if b = 0 then none else", "def floordiv (a b : Int) : Option Int := if b = 1234567 then none else"),
    "a set keeps what is twice": ("if x ∈ xs then toSet xs else", "if x ∈ xs then x :: toSet xs else"), "xs[-1]": ("xs[(xs.length + k).toNat]?", "xs[(xs.length + k - 1).toNat]?"), "far to the left": ("else if 0 ≤ xs.length + k then", "else if true then"),
    "range is one too long": ("(List.range n.toNat)", "(List.range (n.toNat + 1))"), "min is max": ("if b < a then b else a", "if b > a then b else a"), "min of nothing": ("def leastInt : List Int → Option Int\n  | [] => none", "def leastInt : List Int → Option Int\n  | [] => some 0"),
    "x % 0": ("def mod (a b : Int) : Option Int := if b = 0", "def mod (a b : Int) : Option Int := if b = 1234567"), "max of nothing": ("def greatestInt : List Int → Option Int\n  | [] => none", "def greatestInt : List Int → Option Int\n  | [] => some 0"),
    "x << -1": ("def shl (a b : Int) : Option Int := if b < 0", "def shl (a b : Int) : Option Int := if b < -999"), "x >> -1": ("def shr (a b : Int) : Option Int := if b < 0", "def shr (a b : Int) : Option Int := if b < -999"),
    "any of nothing": ("xs.any id", "(xs.any id || xs.isEmpty)"), "| with a negative number": ("| .ofNat m, .negSucc n => .negSucc (Nat.bitwise (fun a b => !a && b) m n)", "| .ofNat m, .negSucc n => .negSucc (Nat.bitwise (fun a b => a && b) m n)"),
    ">> of a negative number": ("some (a.fdiv (2 ^ b.toNat))", "some (a.tdiv (2 ^ b.toNat))"), "& of negative numbers": (".negSucc (m ||| n)", ".negSucc (m &&& n)"), "sorted does nothing": ("xs.mergeSort", "xs"), "all is any": ("xs.all id", "xs.any id"),
}
lean = True
try:
    subprocess.run(["lean", "+" + rules.LEAN, "--version"], capture_output=True, check=True)
except (OSError, subprocess.CalledProcessError):
    lean = False
if lean:
    with open(os.path.join(rules.HOME, "model.lean")) as f:
        model = f.read()
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        right = [pool.submit(meaning.look, functions=100, seed=first + k) for k in range(3)]
        for what, (a, b) in WRONG.items():
            assert model.count(a) == 1, what
        wrong = {what: pool.submit(meaning.look, model=model.replace(a, b), functions=0) for what, (a, b) in WRONG.items()}
        for f in right:
            expect(f"the model is not Python: {f.result()[1][:1]}", not f.result()[1])
        for what, f in wrong.items():
            expect(f"a wrong model is not noticed: {what} {f.result()[1][:1]}", any(" in Python and " in x for x in f.result()[1]))

# ---- a theorem with a piece that nobody has compared is compared itself; and one that the model gets wrong is found in that way
if lean and have:
    import contextlib
    import io
    import shutil
    import tempfile

    from fastpy.theorems import certify
    with tempfile.TemporaryDirectory() as d:
        for x in "in_list.py", "in_list.lean":
            shutil.copy(os.path.join(rules.HOME, x), os.path.join(d, x.replace("in_list", "mine")))
        os.environ["FASTPY_THEOREMS"] = d
        tried, compare, calls = meaning.tried, certify.compare, []
        certify.compare = lambda r: calls.append(r.name) or compare(r)
        try:
            for known, want in (have, "proof"), (have - {"In"}, "compared"):
                meaning.tried = lambda known=known: known
                with contextlib.redirect_stdout(io.StringIO()) as said:
                    failed = certify.certify(["mine"])
                c = rules.certificates(d).get("mine", {})
                expect(f"{want}: {c} {calls} {said.getvalue()}", not failed and c.get("by") == want and calls == ["mine"] * (want == "compared"))
        finally:
            meaning.tried, certify.compare = tried, compare
            del os.environ["FASTPY_THEOREMS"]
# ---- the premises of a theorem about a pass have to be possible
if lean:
    from fastpy.theorems import certify
    expect("every pass has a theorem `possible`", all("\ntheorem possible" in r.lean for r in rules.every() if isinstance(r, rules.Pass)))
    twin = next(r for r in rules.every() if r.name == "twin")
    text = twin.lean
    start = text.index("\nopen Twin in\n/--")
    for what, more, want in ("as it is", text[start:], None), ("none", "", "it needs a theorem `possible`"), ("sorry", "\ntheorem possible : 1 = 2 := sorry\n", "sorryAx"):
        twin.lean = text[:start] + more
        why = certify.prove(twin)
        expect(f"possible, {what}: {why}", why is None if want is None else want in (why or ""))
    twin.lean = text
print("test_model:", ("all passed" if ok else "FAILED") + ("" if lean else " (without Lean)"))
sys.exit(not ok)
