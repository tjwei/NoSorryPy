"""`==` of objects whose classes have no __eq__ compares addresses (n_rich): but a subclass may have one, and a class may get one later"""
import os
import subprocess
import sys
import tempfile

PROGRAM = '''from __future__ import annotations
from fastpy import native
@native
class P: v: int
class Q(P):
    def __eq__(self, o): return True
    __hash__ = None
class R(P):
    def __ne__(self, o): return False
@native
def eq(a: object, b: object) -> bool: return a == b
@native
def ne(a: object, b: object) -> bool: return a != b
@native
def pe(a: P | None, b: P | None) -> bool: return a == b
@native
def pn(a: P | None, b: P | None) -> bool: return a != b
p,q,r=P(1),Q(1),R(1); L=[p,P(1),q,r,None]; M=L+[object(),int,3,3.0,...]
def go(): return [[int(f(a,b)) for a in l for b in l] for f,l in ((eq,M),(ne,M),(pe,L),(pn,L))]
print(go()); P.__eq__=lambda a,b: True; print(go()); del P.__eq__; print(go())
'''


def main():
    top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = []
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "p.py")
        with open(path, "w") as f:
            f.write(PROGRAM)
        for mode in ({"FASTPY_MODE": "off"}, {}):
            p = subprocess.run([sys.executable, "-W", "ignore", path], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": os.pathsep.join((top, os.environ.get("PYTHONPATH", ""))), **mode})
            out.append(p.stdout + p.stderr)
    good = out[0] == out[1] and out[0].count("\n") == 3
    print("test_same:", "all passed" if good else f"FAILED\n{out[0]}\n{out[1]}")
    return not good


if __name__ == "__main__":
    sys.exit(main())
