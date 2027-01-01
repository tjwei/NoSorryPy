"""The rewritten stdlib functions must agree with CPython's; then time both."""
from __future__ import annotations
import base64, difflib, heapq, os, random, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastpy import *
from fastpy.stdlib import base64 as fb, difflib as fd, heapq as fh
r = random.Random(1)
n = 0
def res(f, *a):
    try: return f(*a)
    except Exception as e: return type(e).__name__, str(e)
for _ in range(1500):
    al = r.choice(["ab", "abcd ", "abcdefghijklmnop \n"])
    a = "".join(r.choices(al, k=r.randint(0, 60))); b = "".join(r.choices(al, k=r.randint(0, 260 if r.random() < .2 else 60)))
    junk = r.choice([None, lambda c: c == " "])
    x, y = difflib.SequenceMatcher(junk, a, b), fd.SequenceMatcher(junk, a, b)
    assert x.get_opcodes() == y.get_opcodes(), (a, b); assert x.ratio() == y.ratio()
    y.set_seq1(b); x.set_seq1(b); assert x.get_matching_blocks() == y.get_matching_blocks()
    d = r.randbytes(r.randint(0, 40)); p = r.random() < .5
    e = base64.b85encode(d, p); assert fb.b85encode(d, p) == e
    bad = bytearray(e)
    if bad and r.random() < .5: bad[r.randrange(len(bad))] = r.choice(b' "~|,z')
    assert res(base64.b85decode, bytes(bad)) == res(fb.b85decode, bytes(bad)), bytes(bad)
    v = [r.randint(-50, 50) for _ in range(r.randint(1, 50))]
    h, k = list(v), nlist[i64](v); heapq.heapify(h); fh.heapify(k); assert list(k) == h
    for _ in range(60):
        if r.random() < .4 or not h: q = r.randint(-99, 99); heapq.heappush(h, q); fh.heappush(k, q)
        else: assert heapq.heappop(h) == fh.heappop(k)
    assert list(k) == h; n += 1
print(f"{n} random rounds agree with CPython")

def best(f, k=5):
    ts = []
    for _ in range(k): t = time.perf_counter(); f(); ts.append(time.perf_counter() - t)
    return min(ts)
la = [f"line {r.randint(0, 300)}" for _ in range(1500)]; lb = list(la)
for _ in range(200): lb[r.randrange(len(lb))] = f"line {r.randint(0, 300)}"
blob = r.randbytes(300000); enc = base64.b85encode(blob)
xs = [r.randint(0, 10**9) for _ in range(100000)]
def heap_c():
    h = []
    for x in xs: heapq.heappush(h, x)
    while h: heapq.heappop(h)
def heap_mixed():
    h = nlist[i64](); pu, po = fh.heappush_i64, fh.heappop_i64
    for x in xs: pu(h, x)
    while h: po(h)
sm = lambda M, a, b: lambda: M(None, a, b, False).ratio()
for name, f, g in [("difflib ratio, 1500 lines", sm(difflib.SequenceMatcher, la, lb), sm(fd.SequenceMatcher, la, lb)),
                   ("difflib ratio, 3 kB chars", sm(difflib.SequenceMatcher, enc[:3000].decode(), enc[1000:4000].decode()), sm(fd.SequenceMatcher, enc[:3000].decode(), enc[1000:4000].decode())),
                   ("b85encode 300 kB", lambda: base64.b85encode(blob), lambda: fb.b85encode(blob)),
                   ("b85decode 375 kB", lambda: base64.b85decode(enc), lambda: fb.b85decode(enc)),
                   ("heapq 100k push+pop from Python (vs C _heapq)", heap_c, heap_mixed)]:
    g(); a, b = best(f), best(g)
    print(f"{name:48s} {a*1e3:8.2f} ms -> {b*1e3:7.2f} ms  {a/b:5.1f}x")
