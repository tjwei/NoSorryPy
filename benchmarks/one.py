"""one.py <bench> [seconds]: time run() in this process, print one JSON line."""
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.environ.get("BENCH_DIR", here), here, os.path.dirname(here)]
name, budget = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
t0 = time.perf_counter()
m = __import__("b_" + name)
r = m.run()
first = time.perf_counter() - t0
ts, end = [], time.perf_counter() + budget
while len(ts) < 5 or (time.perf_counter() < end and len(ts) < 200):
    t = time.perf_counter(); r2 = m.run(); ts.append(time.perf_counter() - t)
    assert r2 == r
ts.sort()
out = dict(name=name, best=ts[0], median=ts[len(ts) // 2], first=first, n=len(ts), result=repr(r))
if os.environ.get("FASTPY_MODE") != "off":
    from fastpy import engine
    out["stats"] = engine.stats
    out["bad"] = [f"{i.name}: {i.bad}" for i in engine.Unit.of(m.__dict__).fns.values() if i.bad]
    u = engine.Unit.of(m.__dict__)
    out["old"] = [i.name for jf, i in u.fns.items() if jf not in u.core]

print(json.dumps(out))
