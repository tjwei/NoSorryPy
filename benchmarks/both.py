"""both.py [name ...]: every benchmark with the new pipeline (LLVM) and with the older compiler (C, gcc), against hand-written C; ms, best of several."""
import concurrent.futures as cf, glob, json, math, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
want = {r["name"]: r["result"] for r in map(json.loads, open(here + "/results/cpython.jsonl"))}
names = sys.argv[1:] or sorted(os.path.basename(p)[2:-3] for p in glob.glob(here + "/b_*.py"))
ref = {}
for cc in ("gcc", "clang"):
    exe = f"/tmp/ref_{os.getpid()}_{cc}"
    subprocess.run([cc, "-O2", "-w", here + "/ref.c", "-o", exe, "-lm"], check=True)
    for r in map(json.loads, subprocess.run([exe], capture_output=True, text=True, check=True).stdout.splitlines()):
        ref[r["name"]] = min(ref.get(r["name"], 1e9), r["best"] * 1e3)
    os.unlink(exe)


def go(n):
    row = {}
    for core in "0101":                              # one after the other, so that they are measured alike
        p = subprocess.run([sys.executable, here + "/one.py", n, "0.4"], capture_output=True, text=True, env={**os.environ, "FASTPY_CORE": core})
        r = json.loads(p.stdout) if p.returncode == 0 else dict(best=float("nan"), first=0, result=p.stderr[-300:], old=[])
        if core not in row or r["best"] < row[core]["best"]:
            row[core] = r
    return n, row


ratio, toc = [], {"0": [], "1": []}
with cf.ThreadPoolExecutor(3) as ex:
    print(f"{'':14}{'old':>9}{'new':>9}{'C':>9}  new/old   old/C   new/C")
    for n, r in ex.map(go, names):
        a, b, c = r["0"]["best"] * 1e3, r["1"]["best"] * 1e3, ref.get(n, float("nan"))
        note = "".join(f"  WRONG({k})={x['result'][:200]}" for k, x in r.items() if n in want and x["result"] != want[n])
        note += f"  left to the older compiler: {', '.join(r['1']['old'])}" if r["1"]["old"] else ""
        print(f"{n:14}{a:9.2f}{b:9.2f}{c:9.2f}{b / a:9.2f}{a / c:8.2f}{b / c:8.2f}{note}", flush=True)
        ratio.append(b / a)
        if c == c:
            toc["0"].append(a / c), toc["1"].append(b / c)
g = lambda xs: math.exp(sum(map(math.log, xs)) / len(xs))
print(f"geometric mean: new/old {g(ratio):.3f}, old/C {g(toc['0']):.3f}, new/C {g(toc['1']):.3f} ({len(toc['1'])} programs)")
