"""The official pyperformance programs against the same programs in C (ref_official.c). CPython is only the reference for the answers.

  python benchmarks/pyperf/against_c.py [-j N] [name...]

Every version runs in a process of its own; its answer must be the one of the C program.
  cpython   the official program, untouched
  inferred  types found by fastpy.core.infer, native integers (benchmarks/untyped/official)
  exact     the same, always with Python's answer (benchmarks/untyped/official-exact)
  pypy      the official program with PyPy, if PYPY says where it is; it gets 3 seconds to become warm"""
import importlib.util
import io
import json
import math
import os
import subprocess
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
top = os.path.dirname(os.path.dirname(here))
packages = os.path.join(top, ".venv/lib/python3.14/site-packages")
WAYS = {"cpython": os.path.join(packages, "pyperformance/data-files/benchmarks"), "inferred": os.path.join(top, "benchmarks/untyped/official"), "exact": os.path.join(top, "benchmarks/untyped/official-exact")}
PYPY = os.environ.get("PYPY")
if PYPY:
    WAYS["pypy"] = WAYS["cpython"]


def fnv(data):
    h = 0xcbf29ce484222325
    for b in data:
        h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
    return h


def f17(*xs):
    return " ".join("%.17g" % x for x in xs)


# Each entry: module -> (the timed call, how often it does the work, the answer)

def barnes_hut(m):
    def answer():
        ps = m.create_deterministic_galaxy(200, 500.0, 400.0)
        e = m.calculate_system_energy(ps)
        for _ in range(100):
            m.advance_system(ps, 0.5, m.TIME_STEP, 1000, 800)
        return f17(e, m.calculate_system_energy(ps))
    return lambda: m.bench_quadtree_nbody(1, 200, 100, 0.5), 1, answer


def chaos(m):
    G, S = m.GVector, m.Spline
    sp = [S([G(1.59735, 3.30446, 0.0), G(1.57581, 4.12326, 0.0), G(1.31321, 5.28835, 0.0), G(1.6189, 5.32991, 0.0), G(2.88994, 5.5027, 0.0), G(2.37306, 4.38183, 0.0), G(1.662, 4.36028, 0.0)], 3, [0, 0, 0, 1, 1, 1, 2, 2, 2]),
          S([G(2.8045, 4.01735, 0.0), G(2.5505, 3.52523, 0.0), G(1.97901, 2.62036, 0.0), G(1.97901, 2.62036, 0.0)], 3, [0, 0, 0, 1, 1, 1]),
          S([G(2.00167, 4.01132, 0.0), G(2.33504, 3.31283, 0.0), G(2.3668, 3.23346, 0.0), G(2.3668, 3.23346, 0.0)], 3, [0, 0, 0, 1, 1, 1])]
    c = m.Chaosgame(sp, 0.25)

    def answer():
        f = f"/dev/shm/fp_chaos_{os.getpid()}"
        c.create_image_chaos(256, 256, 5000, f, 1234)
        with open(f, encoding="latin1", newline="") as h:
            px = h.read()[-256 * 256 * 3::3]
        os.unlink(f)
        im = bytes(px[j * 256 + i] != "\0" for i in range(256) for j in range(256))
        return f"{im.count(0)} {fnv(im)}"
    return lambda: c.create_image_chaos(256, 256, 5000, None, 1234), 1, answer


def deltablue(m):
    def answer():
        m.chain_test(100)
        a = m.planner.current_mark
        m.projection_test(100)
        return f"{a} {m.planner.current_mark}"
    return lambda: m.delta_blue(100), 1, answer


def generators(m):
    def answer():
        h = 0
        for x in m.tree(range(100000)):
            h = h * 31 + x & 0xffffffff
        return str(h)
    return lambda: m.bench_generators(1), 1, answer


def go(m):
    def answer():
        m.TIMESTAMP = m.MOVES = 0
        return f"{m.versus_cpu()} {m.MOVES} {m.TIMESTAMP}"
    return m.versus_cpu, 1, answer


def hexiom(m):
    def answer():
        o = io.StringIO()
        m.solve_file(m.LEVELS[25][0].strip(), m.Done.FIRST_STRATEGY, m.DESCENDING, o)
        return o.getvalue().replace("\n", "|")
    return lambda: m.main(1, 25), 1, answer


def meteor_contest(m):
    b, cti, p = m.get_puzzle(m.WIDTH, m.HEIGHT)
    fps, nh = m.get_footprints(b, cti, p), m.get_senh(b, cti)

    def answer():
        s = []
        m.solve(60, 0, frozenset(range(50)), [-1] * 50, list(range(10)), s, fps, nh)
        return "".join(s)
    return lambda: m.bench_meteor_contest(1, b, p, 60, fps, nh), 1, answer


def nbody(m):
    m.offset_momentum(m.BODIES["sun"])
    e = m.report_energy()
    m.advance(0.01, 20000)
    a = f17(e, m.report_energy())
    return lambda: m.bench_nbody(1, "sun", 20000), 1, lambda: a


def nqueens(m):
    def answer():
        r = list(m.n_queens(8))
        return f"{len(r)} {fnv(bytes(x for v in r for x in v))}"
    return lambda: m.bench_n_queens(8), 1, answer


def raytrace(m):
    def answer():
        f = f"/dev/shm/fp_ray_{os.getpid()}"
        m.bench_raytrace(1, 100, 100, f)
        with open(f, "rb") as h:
            b = h.read()[-30000:]
        os.unlink(f)
        # (the program puts 255 in every blue byte first, and then writes them all)
        return str(fnv(b))
    return lambda: m.bench_raytrace(1, 100, 100, None), 1, answer


def richards(m):
    def answer():
        assert m.Richards().run(1) is True
        return f"{m.taskWorkArea.holdCount} {m.taskWorkArea.qpktCount}"
    return lambda: m.Richards().run(1), 1, answer


def spectral_norm(m):
    def answer():
        u = [1] * 130
        for _ in range(10):
            v = m.eval_AtA_times_u(u)
            u = m.eval_AtA_times_u(v)
        a = b = 0
        for x, y in zip(u, v):
            a += x * y
            b += y * y
        return f17(a, b)
    return lambda: m.bench_spectral_norm(1), 1, answer


def total(xs):
    s = 0.0
    for x in xs:
        s += x
    return s


def sor(m):
    def answer():
        G = m.Array2D(100, 100)
        m.SOR_execute(1.25, G, 10, m.Array2D)
        return f17(total(G.data))
    return lambda: m.bench_SOR(1, 100, 10, m.Array2D), 1, answer


def lu(m):
    def answer():
        A = m.Random(7).RandomMatrix(m.ArrayList(100, 100))
        B, piv, s, h = m.ArrayList(100, 100), m.array("i", [0]) * 100, 0.0, 0
        m.LU(B, A, piv)
        for i in range(100):
            h = (h * 31 + piv[i]) % 1000003
            for k in range(100):
                s += B.data[i][k] * (i - k)
        return f17(s) + f" {h}"
    return lambda: m.bench_LU(10, 100), 10, answer


def fft(m):
    def answer():
        x = m.copy_vector(m.Random(7).RandomVector(2048))
        for _ in range(50):
            m.FFT_transform(2048, x)
            m.FFT_inverse(2048, x)
        return f17(total(v * i for i, v in enumerate(x)))
    return lambda: m.bench_FFT(1, 1024, 50), 1, answer


SPEC = {
    "barnes_hut": barnes_hut, "chaos": chaos, "deltablue": deltablue, "fannkuch": lambda m: (lambda: m.fannkuch(9), 1, lambda: str(m.fannkuch(9))),
    "float": lambda m: (lambda: m.benchmark(100000), 1, lambda: (lambda p: f17(p.x, p.y, p.z))(m.benchmark(100000))), "generators": generators, "go": go, "hexiom": hexiom, "meteor_contest": meteor_contest,
    "nbody": nbody, "nqueens": nqueens, "pidigits": lambda m: (lambda: m.calc_ndigits(2000), 1, lambda: "".join(map(str, m.calc_ndigits(2000)))), "raytrace": raytrace, "richards": richards, "richards_super": richards,
    "sor": sor, "sparse_mat_mult": lambda m: (lambda: m.bench_SparseMatMult(10, 1000, 50000), 10, lambda: "0"), "monte_carlo": lambda m: (lambda: m.MonteCarlo(100000), 1, lambda: f17(m.MonteCarlo(100000))), "lu": lu, "fft": fft,
    "spectral_norm": spectral_norm}
SCIMARK = {"sor", "sparse_mat_mult", "monte_carlo", "lu", "fft"}
TIMED = {"barnes_hut", "generators", "meteor_contest", "sparse_mat_mult", "lu", "fft"}           # these time themselves and leave out the preparation, as the official run does


def worker(way, name):
    secs = 3 if way == "pypy" else 0.25
    path = os.path.join(WAYS[way], "bm_" + ("scimark" if name in SCIMARK else name), "run_benchmark.py")
    s = importlib.util.spec_from_file_location("bench", path)
    m = sys.modules["bench"] = importlib.util.module_from_spec(s)
    out, sys.stdout = sys.stdout, io.StringIO()
    s.loader.exec_module(m)
    run, times, answer = SPEC[name](m)
    a = answer()
    best, end, n = 1e9, time.perf_counter() + secs, 0
    while n < 5 or time.perf_counter() < end:
        t = time.perf_counter()
        r = run()
        t = r if name in TIMED else time.perf_counter() - t
        best, n = min(best, t), n + 1
    said, sys.stdout = sys.stdout.getvalue().strip(), out
    print(json.dumps({"ms": best * 1000 / times, "answer": a, "said": said[:80]}))


def measure(job):
    way, name, core = job
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((top, packages))}
    try:
        p = subprocess.run(["taskset", "-c", str(core), PYPY if way == "pypy" else sys.executable, __file__, "--worker", way, name], capture_output=True, text=True, timeout=110, env=env)
        r = json.loads(p.stdout.splitlines()[-1]) if p.returncode == 0 else {"error": p.stderr.strip()[-300:]}
    except subprocess.TimeoutExpired:
        r = {"error": "timeout"}
    return way, name, r


def idle(n):
    """n physical cores on which nothing else runs now"""
    def busy():
        with open("/proc/stat") as f:
            return {int(x[0][3:]): sum(map(int, x[1:4])) + sum(map(int, x[6:8])) for x in map(str.split, f) if x[0][:3] == "cpu" and x[0] != "cpu"}
    a = busy()
    time.sleep(0.5)
    b, load = busy(), {}
    for c in b:
        with open(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list") as f:
            first = int(f.read().replace("-", ",").split(",")[0])
        load[first] = load.get(first, 0) + b[c] - a.get(c, 0)
    return sorted(load, key=lambda c: (load[c] > 2, c == 0, c))[:n]


def main(args):
    from concurrent.futures import ThreadPoolExecutor
    jobs = 3
    if args[:1] == ["-j"]:
        jobs, args = int(args[1]), args[2:]
    exe = os.path.join(top, ".cache", "ref_official")
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    subprocess.run(["gcc", "-O3", "-march=native", "-ffp-contract=off", "-fno-math-errno", os.path.join(here, "ref_official.c"), "-o", exe, "-lgmp", "-lm"], check=True)
    c = {n: (float(t), a) for n, t, a in (x.split("\t") for x in subprocess.run(["taskset", "-c", str(idle(1)[0]), exe, "0.4", *args], capture_output=True, text=True, check=True).stdout.splitlines())}
    names = list(c)
    todo, r = [(w, n) for n in names for w in WAYS], {}
    for turn in range(2):                            # twice, at different times and on other cores: the better one counts
        cores = idle(jobs)
        with ThreadPoolExecutor(jobs) as pool:
            for part in pool.map(lambda k: [measure((w, n, cores[k])) for w, n in todo[(k + turn) % jobs::jobs]], range(jobs)):
                for w, n, x in part:
                    old = r.get((n, w))
                    r[n, w] = x if old is None or "error" in x or "error" not in old and x["ms"] < old["ms"] else old
    rows, bad = [], 0
    for n in names:
        t = {}
        for w in WAYS:
            x = r[n, w]
            if "error" in x or x["answer"] != c[n][1] or x["said"]:
                bad += 1
                print(f"{n} {w}: {x.get('error') or (x['said'] or 'answer ' + x['answer'][:60] + ' but C says ' + c[n][1][:60])}")
            else:
                t[w] = x["ms"]
        rows.append((n, c[n][0], t))
    rows.sort(key=lambda x: -x[2].get("inferred", 0) / x[1])
    cell = lambda v: "–" if v is None else f"{v:.3g}" if v < 100 else f"{v:.0f}"
    print("| program | C ms | " + " | ".join(f"{w} ms" for w in WAYS) + " | " + " | ".join(f"{w} / C" for w in WAYS) + " |\n|---|--:" + "|--:" * 2 * len(WAYS) + "|")
    for n, base, t in rows:
        print(f"| {n} | {cell(base)} | " + " | ".join(cell(t.get(w)) for w in WAYS) + " | " + " | ".join(cell(t[w] / base if w in t else None) for w in WAYS) + " |")
    q = {w: sorted(t[w] / b for _, b, t in rows if w in t) for w in WAYS}
    print("| **geometric mean** |" + " |" * (len(WAYS) + 1) + " " + " | ".join(f"**{math.exp(sum(map(math.log, v)) / len(v)):.3g}**" for v in q.values()) + " |")
    print("| **median** |" + " |" * (len(WAYS) + 1) + " " + " | ".join(f"**{v[len(v) // 2]:.3g}**" for v in q.values()) + " |")
    print(f"\n{len(names)} programs, {bad} wrong answers or failures")
    if args:
        return
    with open(os.path.join(here, "against_c.json"), "w") as f:
        json.dump([{"name": n, "c": b, **t} for n, b, t in rows], f, indent=0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:])
    else:
        main(sys.argv[1:])
