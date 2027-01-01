"""Machine code and its data have to be less than 2 GB apart, also where a large program has left only small holes in its memory: LLVM ends the process otherwise."""
import os
import subprocess
import sys
import tempfile

BODY = '''
import ctypes, sys, tempfile, os
from fastpy import native
c = ctypes.CDLL(None, use_errno=True)
c.mmap.restype = ctypes.c_void_p
c.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
c.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
native(lambda: 0)
@native
def warm(a: int) -> int:
    return a + 1
warm(1)                                              # (the compiler is loaded, and finds its places)
big, page = 5 << 30, 4096
holes = []
for k in range(300):                                 # PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE
    p = c.mmap(None, big, 0, 0x4022, -1, 0)
    assert p not in (None, ctypes.c_void_p(-1).value)
    holes.append(p + (big >> 1))
at = [[int(x, 16) for x in l.split()[0].split("-")] for l in open("/proc/self/maps")]
for (_, a), (b, _) in zip(at, at[1:]):               # the places that are free now
    if a > 1 << 46 and 0 < b - a < 1 << 40:
        c.mmap(a, b - a, 0, 0x104022, -1, 0)         # MAP_FIXED_NOREPLACE
for p in holes:
    c.munmap(p, page * int(sys.argv[1]))
__fastpy_exact__ = True
@native
def f(x, n):
    s = {"a": n, "b": [1.5, 2.5]}
    for i in range(n):
        s[str(i)] = x + i
    return sorted(s), "%s-%d" % (x, n), s["b"]
print(f(3, 4))
from fastpy.engine import Unit
assert f in Unit.of(globals()).core
'''


def main():
    want = "(['0', '1', '2', '3', 'a', 'b'], '3-4', [1.5, 2.5])"
    bad = []
    with tempfile.TemporaryDirectory() as d:
        with open(prog := os.path.join(d, "p.py"), "w") as f:
            f.write(BODY)
        for pages in range(1, 13):
            r = subprocess.run([sys.executable, prog, str(pages)], capture_output=True, text=True, env={**os.environ, "FASTPY_CACHE": d})
            if r.returncode or r.stdout.strip() != want:
                bad.append((pages, r.returncode, r.stdout, r.stderr[-300:]))
    assert not bad, bad
    print("test_far: all passed")


if __name__ == "__main__":
    main()
