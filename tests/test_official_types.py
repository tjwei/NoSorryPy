"""Which functions of the official programs are left to Python?  A change that makes one more of them inexact slows a program down without any wrong answer: nbody once
became 28 times slower that way.  A function that is compiled now, but was not, has to be taken out of LEFT.   python tests/test_official_types.py [write: also puts the types in benchmarks/untyped]"""
import ast
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(here)
BOTH = {"bm_chaos": ["main"], "bm_meteor_contest": ["get_puzzle", "permute"], "bm_pidigits": ["calc_ndigits", "gen_x"]}
LEFT = {False: BOTH, True: {**BOTH, "bm_chaos": [], "bm_go": ["Board.__repr__", "Square.__init__"], "bm_raytrace": ["CheckerboardSurface.__init__"]}}


def main():
    folder = os.path.join(top, "benchmarks", "untyped")
    names = [(b, x) for x in (False, True) for b in sorted(os.listdir(os.path.join(folder, "official-exact" if x else "official"))) if b[:3] == "bm_"]
    bad, count = [], 0
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(3) as pool:
        out = folder if sys.argv[1:] == ["write"] else d

        def one(a):
            r = subprocess.run([os.path.join(top, ".venv/bin/python"), "-W", "ignore", os.path.join(folder, "official.py"), a[0], *["exact"] * a[1]], capture_output=True, text=True, timeout=600,
                               env={**os.environ, "OUT": out, "PYTHONPATH": top})
            assert r.returncode == 0, r.stderr[-2000:]
            return re.fullmatch(r"(\S+) (\d+) compiled (\{.*\})", r.stdout.strip().splitlines()[-1]).groups()
        for (b, exact), (_, n, why) in zip(names, pool.map(one, names)):
            why, want = ast.literal_eval(why), LEFT[exact].get(b, [])
            count += int(n)
            if sorted(why) != want:
                bad.append((b, "exact" if exact else "default", "left to Python:", why, "expected:", want))
    print(f"{len(names)} programs, {count} functions compiled")
    for x in bad:
        print(*x)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
