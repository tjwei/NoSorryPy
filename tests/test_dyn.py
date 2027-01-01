"""Object mode (fastpy.core.hook): ordinary programs run compiled and interpreted, output compared; then references counted.

    python tests/test_dyn.py [first seed] [generated programs per kind]"""
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
ENV = {**os.environ, "PYTHONPATH": os.path.dirname(here) + ":" + here, "FASTPY_MODE": "off", "PYTHONMALLOC": "debug", "FASTPY_STRICT": "1", "FASTPY_REPORT": "1"}
# appended to generated programs: does calling everything again and again leave objects behind?
LEAK = """
if "--leaks" in sys.argv:
    for i, f in enumerate(FNS):
        for _ in range(5):
            for n in range(6): once(f, n)
        x = refs()
        for _ in range(4):
            for n in range(6): once(f, n)
        if refs() - x > 40: print("LEAK", i)
"""


def run(compiled, *args):
    r = subprocess.run([sys.executable, "-X", "faulthandler", *(["-m", "fastpy.core", "run"] if compiled else []), *args], env=ENV, capture_output=True, text=True, timeout=100)
    return r.returncode, re.sub(r"0x[0-9a-f]+", "0x", r.stdout), r.stderr


def check(name, *args):
    a, b = run(0, *args), run(1, *args)
    ran = re.search(r"(\d+) function objects ran compiled", b[2])
    if a[:2] == b[:2] and a[1] and "LEAK" not in b[1] and ran and int(ran[1]) > 5:
        return name, len(a[1].splitlines()), None
    d = next(((x[:300], y[:300]) for x, y in zip(a[1].splitlines(), b[1].splitlines()) if x != y), ("", ""))
    return name, 0, f"{args[0]}: exit {a[0]}/{b[0]}\n  python {d[0]}\n  fastpy {d[1]}\n  {b[2][-600:]}"


def hints():
    """Types from a separate file: same results, and the functions really are native."""
    d = tempfile.mkdtemp()
    os.mkdir(d + "/h")
    with open(d + "/hinted.py", "w") as f:
        f.write("def add(xs, k):\n    r = []\n    for x in xs: r.append(x + k)\n    r += [k]\n    return r\n\ndef gen(n):\n    for i in range(n): yield i * i\n\ndef total(n):\n    return sum(gen(n))\n")
    with open(d + "/h/hinted.pyi", "w") as f:
        f.write("from collections.abc import Iterator as It\ndef add(xs: list[int], k: int) -> list[int]: ...\ndef gen(n: int) -> It[int]: ...\ndef total(n: int) -> int: ...\n")
    with open(d + "/p.py", "w") as f:
        f.write("import hinted, sys\nprint(list(hinted.add([1, 2], 3)), hinted.total(10), list(hinted.gen(4)))\nif type(hinted.add).__name__ != 'function':\n    from fastpy import engine\n"
                "    bad = [(i.name, i.bad) for i in engine.Unit.of(hinted.__dict__).fns.values() if i.bad]\n    if bad: print(bad)\n    print('native', file=sys.stderr)\n")
    env = {**ENV, "FASTPY_HINTS": d + "/h", "FASTPY_MODE": "native"}
    a, b = [subprocess.run([sys.executable, *m, d + "/p.py"], env=env, capture_output=True, text=True) for m in ([], ["-m", "fastpy.core", "run"])]
    return "hints", 1, None if a.stdout == b.stdout != "" and "native" in b.stderr else a.stdout + b.stdout + b.stderr[-800:]


def main(start=0, count=4):
    import fuzz_objects
    import fuzz_syntax
    d = tempfile.mkdtemp()
    jobs = [("program", os.path.join(here, "dyn_program.py"))]
    with open(d + "/cases.py", "w") as f:
        f.write("import syntax_cases as m\nfor n in sorted(x for x in dir(m) if x.startswith('case_')):\n    for _ in range(2):\n        try: print(n, repr(getattr(m, n)()))\n        except Exception as e: print(n, type(e).__name__, e)\n")
    jobs.append(("fast paths", os.path.join(here, "dyn_fastpaths.py")))
    jobs.append(("reference counts", os.path.join(here, "dyn_refcounts.py")))
    jobs.append(("module", "-m", "dyn_program"))
    jobs.append(("library module", "-m", "pydoc", "bisect"))
    jobs.append(("syntax cases", d + "/cases.py"))
    for kind, mod in ("syntax", fuzz_syntax), ("objects", fuzz_objects):
        for seed in range(start, start + count):
            p = f"{d}/{kind}{seed}.py"
            with open(p, "w") as f:
                f.write(mod.gen(seed) + LEAK)
            jobs.append((kind, p, "--leaks"))
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda j: check(*j), jobs)) + [hints()]
    for r in rs:
        if r[2]:
            print("FAILED", r[0], r[2])
    print(f"test_dyn: {len(rs)} programs, {sum(r[1] for r in rs)} lines of output, {sum(bool(r[2]) for r in rs)} failed")
    return any(r[2] for r in rs)


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
