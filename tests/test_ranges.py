"""test_ranges.py [FIRST COUNT]: the analysis of ranges leaves out what it has seen already: blocks for which nothing changed, and questions that were
asked before.  Here every answer is compared with one that leaves out nothing."""
import collections, os, sys
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
import fuzz_fuse  # noqa: E402
from fastpy.core import driver, passes  # noqa: E402

asked, seen = passes.asked, collections.Counter()


def plain(r):
    return r and (r.over, r.never, list(r.args.items()), r.ret, [(id(h), n) for h, n in r.trips], r.tests, list(r.puts.items()))


def both(memo, f, *a):
    before, known = len(memo[id(f)][0]) if id(f) in memo else 0, dict(f.known)
    r = asked(memo, f, *a)
    seen["remembered" if len(memo[id(f)][0]) == before else "new"] += 1
    mine, f.known, passes.EVERY = f.known, known, True
    try:
        full = passes.ranges(f, *a)
    finally:
        passes.EVERY = False
    if plain(r) != plain(full) or mine != f.known:
        seen["different"] += 1
        print("DIFFERENT:", f.name)
    f.known = mine
    return r


first, count = map(int, sys.argv[1:3]) if len(sys.argv) > 2 else (1, 6)
passes.asked = both
here = os.path.dirname(os.path.abspath(__file__))
for k in range(first, first + count):
    driver.build(fuzz_fuse.Gen(k).program(True, False), "m.py", soft=True, exact=True)
for p in ("generators", "chains", "shortcuts", "with"):
    driver.build(open(f"{here}/programs/{p}.py").read(), p, soft=True, exact=True)
assert seen["new"] > 100 and seen["remembered"] > 100, seen
print(f"test_ranges: {seen['new']} analyses and {seen['remembered']} remembered ones, {seen['different']} different")
sys.exit(bool(seen["different"]))
