"""Compare CPython with compiled code on official tests.   run.py [-j N] [-t SECONDS] NAME..."""
import concurrent.futures as cf
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
J, T = 6, 60
while args and args[0] in ("-j", "-t"):
    if args[0] == "-j":
        J = int(args[1])
    else:
        T = int(args[1])
    args = args[2:]
D = os.environ.get("OUT") or tempfile.mkdtemp(prefix="fpcompat")
os.makedirs(D, exist_ok=True)


def expand(name):
    """A package of tests becomes its modules."""
    d = os.path.join(os.environ["PYTESTS"], *name.split("."))
    if not os.path.isdir(d):
        return [name]
    return [m for f in sorted(os.listdir(d)) if f.startswith("test_") and (f.endswith(".py") or os.path.isdir(f"{d}/{f}")) for m in expand(f"{name}.{f.removesuffix('.py')}")]


def go(name, mode):
    out = f"{D}/{name}.{mode}"
    for x in (out, out + ".now"):
        if os.path.exists(x):
            os.remove(x)
    tmp = f"{D}/tmp.{name}.{mode}"
    os.makedirs(tmp, exist_ok=True)
    with open(out + ".log", "w") as log:
        try:
            r = subprocess.run([sys.executable, "-W", "ignore", f"{HERE}/one.py", name, out, *(["hook"] if mode == "c" else [])], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                               timeout=T, env={**os.environ, "TMPDIR": tmp}, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))).returncode
        except subprocess.TimeoutExpired:
            r = "timeout"
    try:
        with open(out) as f:
            return {re.sub(r"0x[0-9a-f]{6,}", "0x", k): v for k, v in json.load(f).items()}      # names of subtests hold addresses
    except OSError:
        now = open(out + ".now").read() if os.path.exists(out + ".now") else "loading"
        return {"load": f"process ended ({r}) in {now}"}


def pair(name):
    a = go(name, "i")
    return name, a, go(name, "c")


tot = dict(same=0, ok=0, differ=0)
with cf.ThreadPoolExecutor(J) as ex:
    for name, a, b in ex.map(pair, [m for a in args for m in expand(a)]):
        st = b.pop("stats", {})
        ta, tb = a.pop("time", 0), b.pop("time", 0)
        diff = [k for k in sorted(set(a) | set(b)) if a.get(k, "missing").split()[0] != b.get(k, "missing").split()[0]]
        ok = sum(v == "ok" and b.get(k) == "ok" for k, v in a.items())
        tot["ok"] += ok
        tot["same"] += len(a) - len(diff)
        tot["differ"] += len(diff)
        print(f"{name}: {len(a)} tests, {ok} ok in both, {len(diff)} differ; {ta:.1f}/{tb:.1f} s; {st.get('attached', 0)} compiled function objects {st.get('failed') or ''}", flush=True)
        for k in diff[:12]:
            print("   ", k, "|", a.get(k, "missing").strip().splitlines()[-1][:80], "|", b.get(k, "missing").strip().splitlines()[-1][:200], flush=True)
print(tot, D)
