"""check.py <bench> : run the official and the annotated program in separate processes, compare results, show time and what was not compiled."""
import importlib.util, io, json, os, subprocess, sys, time, random, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../.."), HERE, os.path.join(HERE, "../../.cache/pyperf/venv/lib/python3.14/site-packages"), os.path.join(HERE, "../../.venv/lib/python3.14/site-packages")]
from port import OFFICIAL
L = lambda x: [L(y) for y in x] if hasattr(x, "__iter__") and not isinstance(x, (str, bytes)) else x


def chaos(m):
    G, S = m.GVector, m.Spline
    sp = [S([G(1.597350, 3.304460, 0.0), G(1.575810, 4.123260, 0.0), G(1.313210, 5.288350, 0.0), G(1.618900, 5.329910, 0.0), G(2.889940, 5.502700, 0.0), G(2.373060, 4.381830, 0.0), G(1.662000, 4.360280, 0.0)], 3, [0, 0, 0, 1, 1, 1, 2, 2, 2]),
          S([G(2.804500, 4.017350, 0.0), G(2.550500, 3.525230, 0.0), G(1.979010, 2.620360, 0.0), G(1.979010, 2.620360, 0.0)], 3, [0, 0, 0, 1, 1, 1]),
          S([G(2.001670, 4.011320, 0.0), G(2.335040, 3.312830, 0.0), G(2.366800, 3.233460, 0.0), G(2.366800, 3.233460, 0.0)], 3, [0, 0, 0, 1, 1, 1])]
    c = m.Chaosgame(sp, 0.25)
    f = f"/dev/shm/fp_chaos_{os.getpid()}"
    c.create_image_chaos(256, 256, 5000, f, 1234)
    h = hashlib.md5(open(f, "rb").read()).hexdigest(); os.unlink(f)
    return (lambda: c.create_image_chaos(256, 256, 5000, None, 1234)), lambda r: h


def nbody(m):
    m.offset_momentum(m.BODIES["sun"])
    def go(): m.report_energy(); m.advance(0.01, 20000); return m.report_energy()
    return go, lambda r: repr(r)


def spectral(m):
    def go():
        u = [1] * 130
        for _ in range(10): v = m.eval_AtA_times_u(u); u = m.eval_AtA_times_u(v)
        return u
    return (lambda: m.bench_spectral_norm(1)), lambda r: L(go())


def raytrace(m):
    f = f"/dev/shm/fp_ray_{os.getpid()}"
    m.bench_raytrace(1, 100, 100, f); h = hashlib.md5(open(f, "rb").read()).hexdigest(); os.unlink(f)
    return (lambda: m.bench_raytrace(1, 100, 100, None)), lambda r: h


def bh(m):
    def go():
        ps = m.create_deterministic_galaxy(200, 500.0, 400.0)
        for _ in range(100): m.advance_system(ps, 0.5, m.TIME_STEP, 1000, 800)
        return m.calculate_system_energy(ps)
    return go, repr


def meteor(m):
    b, cti, p = m.get_puzzle(m.WIDTH, m.HEIGHT); fps = m.get_footprints(b, cti, p); nh = m.get_senh(b, cti)
    return (lambda: m.bench_meteor_contest(1, b, p, 60, fps, nh)), lambda r: "checked inside"


def sci(k):
    def f(m):
        if k == "sor":
            def go():
                G = m.Array2D(100, 100)
                for y in range(100):
                    for x in range(100): G[x, y] = (x * y % 7) / 3
                m.SOR_execute(1.25, G, 10, m.Array2D); return G
            return (lambda: m.bench_SOR(1, 100, 10, m.Array2D)), lambda r: L(go().data)
        if k == "sparse": return (lambda: m.bench_SparseMatMult(10, 1000, 50000)), lambda r: "no result in official program"
        if k == "monte": return (lambda: m.MonteCarlo(100000)), repr
        if k == "lu":
            def go():
                A = m.Random(7).RandomMatrix(m.ArrayList(100, 100)) if hasattr(m.ArrayList, "indexes") else m.Random(7).RandomMatrix(m.ArrayList(100, 100))
                lu = m.ArrayList(100, 100); pv = m.array("i", [0]) * 100 if not hasattr(m, "native") else [0] * 100; m.LU(lu, A, pv); return L(lu.data)
            return (lambda: m.bench_LU(10, 100)), lambda r: go()
        def go():
            v = m.Random(7).RandomVector(2048); x = m.copy_vector(v); m.FFT_transform(2048, x); return L(x)
        return (lambda: m.bench_FFT(1, 1024, 50)), lambda r: go()
    return f


SPEC = {
    "fannkuch": ("fannkuch", lambda m: ((lambda: m.fannkuch(9)), repr)), "nbody": ("nbody", nbody), "spectral_norm": ("spectral_norm", spectral),
    "float": ("float", lambda m: ((lambda: m.benchmark(100000)), repr)), "nqueens": ("nqueens", lambda m: ((lambda: m.bench_n_queens(8)), lambda r: L(m.n_queens(8)))),
    "generators": ("generators", lambda m: ((lambda: sum(1 for _ in [m.bench_generators(1)])), lambda r: L(m.tree(range(1000))))),
    "pidigits": ("pidigits", lambda m: ((lambda: m.calc_ndigits(2000)), repr)), "chaos": ("chaos", chaos), "barnes_hut": ("barnes_hut", bh), "raytrace": ("raytrace", raytrace),
    "go": ("go", lambda m: (m.versus_cpu, repr)), "hexiom": ("hexiom", lambda m: ((lambda: m.main(1, 25) and None), repr)),
    "richards": ("richards", lambda m: ((lambda: m.Richards().run(1)), repr)), "richards_super": ("richards_super", lambda m: ((lambda: m.Richards().run(1)), repr)),
    "meteor_contest": ("meteor_contest", meteor), "deltablue": ("deltablue", lambda m: ((lambda: m.delta_blue(100)), repr)),
    **{"scimark_" + n: ("scimark", sci(k)) for n, k in [("sor", "sor"), ("sparse_mat_mult", "sparse"), ("monte_carlo", "monte"), ("lu", "lu"), ("fft", "fft")]}}


def worker(name, which, secs):
    f, setup = SPEC[name]
    path = f"{OFFICIAL if which == 'official' else HERE + '/ported'}/bm_{f}/run_benchmark.py"
    s = importlib.util.spec_from_file_location("bm_" + f, path); m = importlib.util.module_from_spec(s); sys.modules["bm_" + f] = m
    out = io.StringIO(); old, sys.stdout = sys.stdout, out
    s.loader.exec_module(m)
    run, res = setup(m)
    t = time.perf_counter(); r = run(); first = time.perf_counter() - t
    ts, end = [], time.perf_counter() + secs
    while len(ts) < 3 or time.perf_counter() < end:
        t = time.perf_counter(); run(); ts.append(time.perf_counter() - t)
    d = dict(best=min(ts), first=first, result=hashlib.md5(repr(res(r)).encode()).hexdigest()[:8] + " " + repr(res(r))[:40], printed=hashlib.md5(out.getvalue()[:400].encode()).hexdigest())
    if which != "official":
        from fastpy import engine
        d["bad"] = [f"{i.name}: {i.bad}" for u in engine.Unit.units.values() for i in u.fns.values() if i.bad]
    sys.stdout = old; print(json.dumps(d))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] in ("official", "ported"):
        worker(sys.argv[1], sys.argv[2], 0.3)
    else:
        from concurrent.futures import ThreadPoolExecutor
        def one(a):
            i, n = a
            r = []
            for w in ("official", "ported"):
                p = subprocess.run(["taskset", "-c", str(2 + i % 6), sys.executable, __file__, n, w], capture_output=True, text=True, timeout=200)
                r.append(json.loads(p.stdout.splitlines()[-1]) if p.returncode == 0 and p.stdout else p.stderr.strip()[-700:] or f"exit {p.returncode}")
            return n, r
        names = sys.argv[1:] or list(SPEC)
        with ThreadPoolExecutor(6) as ex:
            for n, (a, b) in ex.map(one, enumerate(names)):
                if isinstance(a, str) or isinstance(b, str): print(f"{n:24} FAILED", a if isinstance(a, str) else "", b if isinstance(b, str) else ""); continue
                ok = "same" if a["result"] == b["result"] and a["printed"] == b["printed"] else f"DIFFERENT {a['result']} / {b['result']}"
                print(f"{n:24} {a['best']*1000:8.2f} -> {b['best']*1000:8.2f} ms  {a['best']/b['best']:7.2f}x  {ok}")
                for x in b["bad"]: print("        not compiled:", x)
