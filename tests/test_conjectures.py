"""Conjectures (fastpy/theorems/conjectures.py): a proof may rest on one, Lean says so, the compiler uses it only if that is allowed; a proof of the
conjecture ends that, a counterexample withdraws what rests on it.  Needs Lean."""
import json
import os
import subprocess
import sys
import tempfile

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
n = 0


def expect(what, good, *more):
    global n
    n += 1
    assert good, (what, *more)


with tempfile.TemporaryDirectory() as d:
    os.mkdir(f"{d}/conjectures")
    env = {k: v for k, v in os.environ.items() if k != "FASTPY_CONJECTURES"} | {"PYTHONPATH": top, "FASTPY_THEOREMS": d}

    def write(**files):
        for name, text in files.items():
            with open(f"{d}/{name.replace('__', '/').replace('_dot_', '.')}", "w") as f:
                f.write(text)

    def check(*names):
        p = subprocess.run([sys.executable, "-m", "fastpy.theorems", "check", *names], capture_output=True, text=True, env=env, timeout=900)
        return p.stdout + p.stderr

    def certificate(name):
        with open(f"{d}/certificates.json") as f:
            return json.load(f).get(name)

    def used(**more):
        src = "from fastpy import native\n@native\ndef f(xs: list[int]) -> int:\n    return sum(sorted(xs))\nprint(f([3, 1, 2]), f([]))\n"
        code = f"from fastpy.core import driver\nfuncs, _, m = driver.build({src.split('print')[0]!r}, soft=True)\nprint(sorted(u.rule.name for u in m.uses.values()))"
        with open(f"{d}/_prog.py", "w") as f:
            f.write(src)
        a = subprocess.run([sys.executable, f"{d}/_prog.py"], capture_output=True, text=True, env=env | more, timeout=200)
        b = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env | more, timeout=200)
        expect("the answer", a.stdout == "6 0\n", a.stdout, a.stderr[-800:])
        return b.stdout.strip() or b.stderr[-800:]

    def state():
        return subprocess.run([sys.executable, "-m", "fastpy.theorems"], capture_output=True, text=True, env=env, timeout=100).stdout

    RULE = '"""Sorting does not change the sum."""\n\n\ndef before(xs: Items[int]) -> int:\n    return sum(sorted(xs))\n\n\ndef after(xs: Items[int]) -> int:\n    return sum(xs)\n'
    SAYS = '"""The sum of the sorted items."""\n\n\ndef says(xs: Items[int]) -> bool:\n    return sum(sorted(xs)) == sum(xs)\n'
    PROOF = """theorem proof : Statement := by
  intro xs r h
  have c := Conjecture.sorted_sum xs
  simp [Conjecture.Of_sorted_sum.says, before, after, Py.Num.sum] at c h ⊢
  omega
"""
    write(sum_of_sorted_dot_py=RULE, sum_of_sorted_dot_lean=PROOF, conjectures__sorted_sum_dot_py=SAYS)
    # 1. believed
    out = check("sum_of_sorted")
    expect("it says on what it rests", "(if sorted_sum holds)" in out and "sorted_sum             conjecture, no counterexample in 20000 calls" in out, out)
    expect("the certificate too", certificate("sum_of_sorted")["assumes"] == ["sorted_sum"])
    expect("not used unless allowed", used() == "[]", used())
    expect("used if allowed", used(FASTPY_CONJECTURES="1") == "['sum_of_sorted']", used(FASTPY_CONJECTURES="1"))
    expect("what rests on it", "rests on it: sum_of_sorted" in state() and "if sorted_sum holds (not used)" in state(), state())
    # 2. proved
    write(conjectures__sorted_sum_dot_lean="""theorem same {a b : List Int} (h : a.Perm b) : a.sum = b.sum := by
  induction h with
  | nil => rfl
  | cons x _ ih => simp [ih]
  | swap x y l => simp; omega
  | trans _ _ h1 h2 => exact h1.trans h2
theorem proof : Statement := by
  intro xs
  have h : (xs.mergeSort).sum = xs.sum := same (List.mergeSort_perm xs _)
  simp [says, Py.sorted, Py.Num.sum, h]
""")
    expect("the old certificate is about something else", used(FASTPY_CONJECTURES="1") == "[]")
    out = check("sum_of_sorted")
    expect("nothing is assumed any more", "holds)" not in out and "assumes" not in (certificate("sum_of_sorted") or {"assumes": "no certificate"}), out)
    expect("used by everybody", used() == "['sum_of_sorted']", used())
    # a wrong proof of a conjecture is no proof
    write(conjectures__sorted_sum_dot_lean="theorem proof : Statement := sorry\n")
    out = check("sum_of_sorted")
    expect("sorry", "no: the proof uses sorryAx" in out and certificate("sum_of_sorted") is None, out)
    # 3. false: found by looking, and what rests on it is withdrawn although only another theorem was asked for
    os.unlink(f"{d}/conjectures/sorted_sum.lean")
    check("sum_of_sorted")
    expect("again", certificate("sum_of_sorted")["assumes"] == ["sorted_sum"])
    write(conjectures__sorted_sum_dot_py=SAYS.replace("== sum(xs)", "== sum(xs) and len(xs) < 11"))
    out = check("nothing")
    expect("a counterexample, and where it leads", "conjecture, false: says([" in out and "withdrawn: sum_of_sorted" in out and certificate("sum_of_sorted") is None, out)
    out = check("sum_of_sorted")
    expect("the reason is given", "no: it rests on the conjecture sorted_sum, which is false" in out or "no: " in out and certificate("sum_of_sorted") is None, out)
    # 4. two that lean on each other prove nothing
    write(conjectures__sorted_sum_dot_py=SAYS, conjectures__a_dot_py=SAYS, conjectures__sorted_sum_dot_lean="theorem proof : Statement := Conjecture.a\n", conjectures__a_dot_lean="theorem proof : Statement := Conjecture.sorted_sum\n")
    out = check("sum_of_sorted")
    expect("a circle", "go round in a circle" in out and certificate("sum_of_sorted") is None, out)
    # 5. a chain: what a proved conjecture itself rests on is found too
    os.unlink(f"{d}/conjectures/a.lean")
    out = check("sum_of_sorted")
    expect("a chain", certificate("sum_of_sorted") and certificate("sum_of_sorted")["assumes"] == ["a"], out)
    # 6. an axiom of one's own is none of these
    write(sum_of_sorted_dot_lean="axiom mine : Statement\ntheorem proof : Statement := mine\n")
    out = check("sum_of_sorted")
    expect("another axiom", "no: the proof uses mine" in out, out)
print(f"test_conjectures: {n} checks, all as expected")
