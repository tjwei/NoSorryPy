"""The order of a set that is made of a dict, a list or another set, in every way there is: the same as in Python, for which it matters how large the table was when the items came.
python tests/test_set_order.py"""
import importlib.util
import os
import random
import sys
import tempfile

if "free" in sys.argv:                               # without the GIL
    os.environ["FASTPY_FREE"] = "always"
os.environ["FASTPY_STRICT"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CASES = {
    "of_dict": "s = set(d)", "of_frozen": "s = set(frozenset(d))", "of_set": "s = set(set(d.keys()))", "of_keys": "s = set(d.keys())", "of_list": "s = set(list(d))", "of_list2": "x = list(d)\n    s = set(x)",
    "of_either": "s = set(d or d2)", "star": "s = {K, *d}", "comp": "s = {k for k in d}", "copy": "s = set(d).copy()",
    "update": "s = {K}\n    s.update(d)", "update_empty": "s: set[T] = set()\n    s.update(d)", "update_keys": "s = {K}\n    s.update(d.keys())", "update_list": "s = {K}\n    s.update(list(d))",
    "update_two": "s = {K}\n    s.update(d, d2)", "update_set": "s = {K}\n    s.update(set(d.keys()))", "update_frozen": "s = {K}\n    s.update(frozenset(d.keys()))", "update_comp": "s = {K}\n    s.update(k for k in d)",
    "union": "s = {K}.union(d)", "union_set": "s = {K}.union(set(d.keys()))", "union_frozen": "s = set(frozenset(d).union(d2))",
    "minus": "s = set(d) - {K}", "minus_set": "s = set(d) - set(d2)", "difference": "s = set(d.keys()).difference(d2)", "difference_set": "s = set(d.keys()).difference(set(d2.keys()))",
    "both": "s = set(d.keys()).intersection(d2)", "both_set": "s = set(d.keys()).intersection(set(d2.keys()))", "one": "s = set(d.keys()).symmetric_difference(d2)", "one_set": "s = set(d.keys()).symmetric_difference(set(d2.keys()))",
    "and_": "s = set(d) & set(d2)", "xor": "s = set(d) ^ set(d2)", "or_to": "s = {K}\n    s |= set(d)", "and_to": "s = set(d)\n    s &= set(d2)",
    "union_two": "s = {K}.union(d, list(d2), d)", "both_two": "s = set(d).intersection(d2, set(d))", "minus_two": "s = set(d).difference(set(d2), d2)", "both_two_to": "s = set(d)\n    s.intersection_update(set(d2), d)", "minus_two_to": "s = set(d)\n    s.difference_update(d2, [K])",
    "nothing": "s = set(d).union()", "nothing_to": "s = set(d)\n    s.intersection_update()", "minus_to": "s = set(d)\n    s -= set(d2)", "xor_to": "s = set(d)\n    s ^= set(d2)", "pop": "s = set(d)\n    for _ in range(len(s) // 2):\n        s.pop()",
    "pop_or": "s = set(d)\n    for _ in range(len(s) // 2):\n        s.pop()\n    s |= set(d2)", "pop_add": "s = {K} | set(d)\n    for k in d2:\n        s.pop()\n        s.add(k)\n        s.add(K)", "pop_add_keys": "s = set(d)\n    for k in [*d2, *d]:\n        if s:\n            s.pop()\n        s.add(k)",
    "late": "s = {K}\n    s.update(d, (k for k in d2 if len(s) > 20))",
    "both_to": "s = set(d.keys())\n    s.intersection_update(d2)", "difference_to": "s = set(d.keys())\n    s.difference_update(d2)", "one_to": "s = set(d.keys())\n    s.symmetric_difference_update(d2)",
    "one_to_set": "s = set(d.keys())\n    s.symmetric_difference_update(set(d2.keys()))",
}


def make(n, q, t, v):
    return {(k * q % 1009 if t == "int" else f"k{k * q % 1009}"): (k if v == "int" else str(k) if v == "str" else [k]) for k in range(n)}


def load(src, name):
    with open(path := os.path.join(tempfile.mkdtemp(), name + ".py"), "w") as f:
        f.write(src)
    spec = importlib.util.spec_from_file_location(name, path)
    spec.loader.exec_module(m := importlib.util.module_from_spec(spec))
    return m


def main():
    from fastpy import engine
    from fastpy.core.runtime import runtime
    bad = calls = 0
    r = random.Random(1)
    for t, key, v in ("int", "3", "int"), ("str", "'k3'", "int"), ("str", "'k3'", "str"), ("int", "3", "list[int]"):
        src = "".join(f"@native\ndef {n}(d: dict[{t}, {v}], d2: dict[{t}, {v}]) -> list[{t}]:\n    {c.replace('K', key).replace('[T]', f'[{t}]')}\n    return [x for x in s]\n\n\n" for n, c in CASES.items())
        plain = {}
        exec(src.replace("@native\n", ""), plain)
        for exact in False, True:
            m = load(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n{src}", f"sets{exact}")
            for name in CASES:
                wrong = []
                for n in range(0, 120, 1 + exact):
                    a, b = make(n, 37, t, v), make(r.randrange(60), 74, t, v)
                    calls += 1
                    if [*getattr(m, name)(a, b)] != [*plain[name](a, b)]:
                        wrong.append(n)
                if wrong:
                    bad += 1
                    print(f"FAILED {name} dict[{t}, {v}] exact={exact}: another order for {len(wrong)} sizes, first {wrong[0]}")
            left = [(i.name, i.bad) for i in engine.Unit.of(vars(m)).fns.values() if i.bad and not (exact and i.name in ("star", "update_comp", "pop_or", "pop_add", "pop_add_keys", "late"))]      # (these are left to Python there)
            if left:
                bad += 1
                print("FAILED: not compiled", left)
    runs = runtime().gil_count()
    if "free" in sys.argv and runs - runtime().gil_lost() < calls // 2:
        bad += 1
        print(f"FAILED: only {runs} of {calls} calls without the GIL, {runtime().gil_lost()} of them in vain")
    print(f"test_set_order: {'FAILED' if bad else 'ok'}, {calls} calls, {runs} without the GIL")
    return bad


if __name__ == "__main__":
    bad = main()
    if "free" not in sys.argv:
        import subprocess
        bad += subprocess.run([sys.executable, __file__, "free"]).returncode
    sys.exit(bool(bad))
