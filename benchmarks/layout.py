"""layout.py [name ...]: how much does it matter where the machine code lies?

Every benchmark runs with its functions 0, 16, 32 and 48 bytes behind a multiple of 64 (FASTPY_SHIFT); the instructions are the same.  A difference between two versions of the
compiler that is smaller than what is printed here for a program can be luck: compare the means over the four places."""
import glob, json, math, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
names = sys.argv[1:] or sorted(os.path.basename(p)[2:-3] for p in glob.glob(here + "/b_*.py"))
PLACES, ROUNDS = (0, 16, 32, 48), 2
mean = lambda xs: math.exp(sum(map(math.log, xs)) / len(xs))
rows = []
print(f"{'':14}{'best ms':>9}   slower than that, moved by " + " ".join(f"{p:5}" for p in PLACES))
for n in names:                                      # one process at a time: others would disturb it more than what is measured
    best = dict.fromkeys(PLACES, math.inf)
    for _ in range(ROUNDS):
        for p in PLACES:
            r = subprocess.run([sys.executable, here + "/one.py", n, "0.1"], capture_output=True, text=True, env={**os.environ, "FASTPY_SHIFT": str(p)}, check=True)
            best[p] = min(best[p], json.loads(r.stdout)["best"] * 1e3)
    least = min(best.values())
    rows.append([best[p] / least for p in PLACES])
    print(f"{n:14}{least:9.3f}{'':30}" + " ".join(f"{x:5.2f}" for x in rows[-1]) + ("   <--" if max(rows[-1]) > 1.1 else ""), flush=True)
print(f"mean of {len(rows)} programs, against the best place of each: " + " ".join(f"{mean(c):.3f}" for c in zip(*rows)) + f"; {sum(max(r) > 1.1 for r in rows)} differ by more than 10%")
