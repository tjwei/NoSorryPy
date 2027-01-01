"""The official go and raytrace on larger problems, so that one run takes seconds: C, CPython and fastpy, the answers compared.

python benchmarks/big.py [-n TIMES] [--no-cpython] [name...]
  go        9 x 9, 250000 games instead of 200         go19      19 x 19, 50000 games
  raytrace  10000 x 10000 points instead of 100 x 100
The sizes are such that C needs about five seconds. "ready": loading the program, and what the first run needed more than the best one, with an empty cache: this is compiling."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(here)
sys.path.insert(0, os.path.join(here, "pyperf"))
import against_c  # noqa: E402

BIG = {"go": ("go", {"SIZE": 9, "GAMES": 250000}, ["-DGO_GAMES=250000"]), "go19": ("go", {"SIZE": 19, "GAMES": 50000}, ["-DGO_SIZE=19", "-DGO_GAMES=50000"]), "raytrace": ("raytrace", {}, ["-DRAY_WIDTH=10000"])}
WIDTH = 10000


def fnv(data):
    """What against_c.fnv says, for much data"""
    import ctypes
    so = os.path.join(tempfile.gettempdir(), f"fnv_{os.getpid()}.so")
    subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-x", "c", "-", "-o", so], check=True, text=True,
                   input="unsigned long long fnv(const unsigned char *s, unsigned long n) { unsigned long long h = 0xcbf29ce484222325ull; while (n--) h = (h ^ *s++) * 0x100000001b3ull; return h; }")
    f = ctypes.CDLL(so).fnv
    os.unlink(so)
    f.restype, f.argtypes = ctypes.c_ulonglong, [ctypes.c_char_p, ctypes.c_ulong]
    return f(data, len(data))


def worker(way, name, times):
    prog, consts, _ = BIG[name]
    with open(os.path.join(against_c.WAYS[way], "bm_" + prog, "run_benchmark.py")) as f:
        src = f.read()
    for k, v in consts.items():
        src, n = re.subn(rf"(?m)^{k}(: int)? = .*$", rf"{k}\1 = {v}", src)
        assert n == 1, k
    with tempfile.TemporaryDirectory() as d:
        with open(f"{d}/{name}.py", "w") as f:
            f.write(src)
        s = importlib.util.spec_from_file_location("bench", f.name)
        m = sys.modules["bench"] = importlib.util.module_from_spec(s)
        t = time.perf_counter()
        s.loader.exec_module(m)
        load, ts = time.perf_counter() - t, []
        for k in range(times):
            if prog == "go":
                m.TIMESTAMP = m.MOVES = 0
                t = time.perf_counter()
                r = m.versus_cpu()
                ts.append(time.perf_counter() - t)
                r = f"{r} {m.MOVES} {m.TIMESTAMP}"
            else:                                    # (it times itself, without writing the file)
                ts.append(m.bench_raytrace(1, WIDTH, WIDTH, f"{d}/x"))
                with open(f"{d}/x", "rb") as f:
                    r = str(fnv(f.read()[-WIDTH * WIDTH * 3:]))
    print(json.dumps({"s": ts, "load": load, "answer": r}))


def main(args):
    times, ways = 3, ["cpython", "inferred", "exact"]
    if "-n" in args:
        k = args.index("-n")
        times = int(args[k + 1])
        del args[k:k + 2]
    if "--no-cpython" in args:
        args.remove("--no-cpython")
        ways.remove("cpython")
    if "--only-cpython" in args:
        args.remove("--only-cpython")
        ways = ["cpython"]
    core = str(against_c.idle(1)[0])
    for name in args or BIG:
        exe = os.path.join(top, ".cache", "big_" + name)
        subprocess.run(["gcc", "-O3", "-march=native", "-ffp-contract=off", "-fno-math-errno", *BIG[name][2], os.path.join(here, "pyperf/ref_official.c"), "-o", exe, "-lgmp", "-lm"], check=True)
        _, ms, want = subprocess.run(["taskset", "-c", core, exe, "4", BIG[name][0]], capture_output=True, text=True, check=True).stdout.strip().split("\t")
        c = float(ms) / 1000
        print(f"{name:9} C        {c:8.2f} s", flush=True)
        for way in ways:
            with tempfile.TemporaryDirectory() as cache:
                p = subprocess.run(["taskset", "-c", core, sys.executable, "-W", "ignore", __file__, "--worker", way, name, str(1 if way == "cpython" else times)], capture_output=True, text=True,
                                   env={**os.environ, "FASTPY_CACHE": cache, "PYTHONPATH": os.pathsep.join((top, against_c.packages))})
            if p.returncode:
                print(f"{name:9} {way:9}FAILED {p.stderr[-500:]}")
                continue
            r = json.loads(p.stdout.splitlines()[-1])
            t = min(r["s"])
            print(f"{name:9} {way:8} {t:8.2f} s  {t / c:6.1f}x C  {'' if way == 'cpython' or times == 1 else f'ready after {r["load"] + r["s"][0] - t:.1f} s  '}{'the same answer' if r['answer'] == want else 'ANOTHER ANSWER ' + r['answer'] + ' / ' + want}", flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    else:
        main(sys.argv[1:])
