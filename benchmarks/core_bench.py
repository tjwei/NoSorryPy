"""core_bench.py [name ...]: programs the new pipeline compiles, on LLVM and C, against the old compiler and hand-written C (ms, best of several)."""
import concurrent.futures as cf, json, math, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(here))
KINDS = {"llvm": dict(backend="llvm"), "gcc": dict(backend="c"), "clang": dict(backend="c", cc="clang"), "llvm-native": dict(backend="llvm", cpu="native")}


def best(f, budget=0.35):
    ts, end = [], time.perf_counter() + budget
    while len(ts) < 5 or time.perf_counter() < end and len(ts) < 300:
        t = time.perf_counter(); r = f(); ts.append(time.perf_counter() - t)
    return min(ts) * 1e3, r


def one(name, kind):
    path = f"{here}/b_{name}.py"
    if kind == "old":
        sys.path.insert(0, here)
        m = __import__("b_" + name); m.run()
        return best(m.run)
    from fastpy.core import load
    t = time.perf_counter()
    m, _ = load(open(path).read(), path, **KINDS[kind])
    return best(m.run) + ((time.perf_counter() - t) * 1e3,)


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        r = one(*sys.argv[2:4]); print(json.dumps([r[0], repr(r[1])])); sys.exit()
    kinds = ["old", *KINDS]
    ref = {}
    for cc in ("gcc", "clang"):
        exe = f"/tmp/ref_{os.getpid()}_{cc}"
        subprocess.run([cc, "-O2", "-w", f"{here}/ref.c", "-o", exe, "-lm"], check=True)
        for k in range(3):
            for r in map(json.loads, subprocess.run([exe], capture_output=True, text=True, check=True).stdout.splitlines()):
                ref[cc, r["name"]] = min(ref.get((cc, r["name"]), 1e9), r["best"] * 1e3)
        os.unlink(exe)
    names = sys.argv[1:]
    print(f"{'':12}" + "".join(f"{k:>12}" for k in kinds + ["C gcc", "C clang"]) + "   llvm/old llvm/clang")
    logs = {}
    def go(n):
        row = {}
        for k in kinds:                              # one after the other, so that they are measured alike
            p = subprocess.run([sys.executable, __file__, "--one", n, k], capture_output=True, text=True)
            row[k] = json.loads(p.stdout) if p.returncode == 0 else (float("nan"), p.stderr[-300:])
        return n, row
    acc = {}
    with cf.ThreadPoolExecutor(6) as ex:
        for n, row in ex.map(go, names):
            v = [row[k][0] for k in kinds] + [ref["gcc", n], ref["clang", n]]
            same = len({row[k][1] for k in kinds}) == 1
            a, b = row["llvm"][0] / row["old"][0], row["llvm"][0] / ref["clang", n]
            for k in kinds:
                acc.setdefault(k, []).append((row[k][0] / row["old"][0], row[k][0] / min(ref["gcc", n], ref["clang", n])))
            print(f"{n:12}" + "".join(f"{x:12.3f}" for x in v) + f"{a:10.2f}{b:10.2f}" + ("" if same else "  DIFFERS " + str([row[k][1] for k in kinds])[:300]), flush=True)
    g = lambda xs: math.exp(sum(map(math.log, xs)) / len(xs))
    for k in kinds:
        print(f"{k:12} {g([a for a, _ in acc[k]]):.2f}x of old, {g([b for _, b in acc[k]]):.2f}x of the faster C")
