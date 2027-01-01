"""Where the time of an official program goes: the place in the machine code is noted every millisecond (works where `perf` is not permitted).

    where.py inferred|exact PROGRAM [seconds] [FUNCTION]        with FUNCTION (such as fp_Scene.rayColour): its instructions with the number of samples

Names of static functions of python itself are those of the nearest exported one before them."""
import bisect
import collections
import ctypes
import importlib.util
import os
import subprocess
import sys
import tempfile
import time

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = tempfile.TemporaryDirectory()
os.environ["FASTPY_CACHE"] = os.path.join(DIR.name, "cache")
sys.path[:0] = [top, os.path.join(top, "benchmarks/pyperf")]
import against_c as A  # noqa: E402
import llvmlite.binding as ll  # noqa: E402

SOURCE = r"""#define _GNU_SOURCE
#include <signal.h>
#include <sys/time.h>
#include <ucontext.h>
#include <stdio.h>
#include <stdlib.h>
static unsigned long pc[1<<20]; static volatile int n;
static void h(int s,siginfo_t*i,void*c){ if(n<(1<<20)) pc[n++]=((ucontext_t*)c)->uc_mcontext.gregs[REG_RIP]; }
void prof_start(void){ struct sigaction a={0}; a.sa_sigaction=h; a.sa_flags=SA_SIGINFO|SA_RESTART; sigaction(SIGPROF,&a,0); struct itimerval t={{0,1000},{0,1000}}; setitimer(ITIMER_PROF,&t,0); }
void prof_stop(const char*f){ struct itimerval t={0}; setitimer(ITIMER_PROF,&t,0); FILE*o=fopen(f,"w"); for(int i=0;i<n;i++) fprintf(o,"%lx\n",pc[i]); fclose(o); n=0; }
"""


def symbols(file, *options):
    out = subprocess.run(["nm", *options, file], capture_output=True, text=True).stdout
    return sorted((int(p[0], 16), p[2]) for p in map(str.split, out.splitlines()) if len(p) == 3 and p[1] in "tTwWi")


def mapped():
    """[(first address, end, address of the start of the file, its name)] of all code"""
    out, start = [], {}
    for p in map(str.split, open("/proc/self/maps")):
        if len(p) > 5 and p[5][0] == "/":
            a, b = (int(x, 16) for x in p[0].split("-"))
            start.setdefault(p[5], a)
            if "x" in p[1]:
                with open(p[5], "rb") as f:
                    moved = f.read(18)[16] == 3
                out.append((a, b, start[p[5]] if moved else 0, p[5]))
    return out


def main(way, name, secs=3.0, function=None):
    engines, add = [], ll.ExecutionEngine.add_object_file

    def noted(self, f):
        engines.append(self)
        return add(self, f)
    ll.ExecutionEngine.add_object_file = noted
    c, so, to = (os.path.join(DIR.name, x) for x in ("s.c", "s.so", "pcs"))
    with open(c, "w") as f:
        f.write(SOURCE)
    subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", so, c], check=True)
    P = ctypes.CDLL(so)
    path = os.path.join(A.WAYS[way], "bm_" + ("scimark" if name in A.SCIMARK else name), "run_benchmark.py")
    s = importlib.util.spec_from_file_location("bench", path)
    m = sys.modules["bench"] = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    run, times, answer = A.SPEC[name](m)
    answer()
    for _ in range(5):
        run()
    n, start = 0, time.perf_counter()
    P.prof_start()
    while time.perf_counter() < start + secs:
        run()
        n += 1
    P.prof_stop(to.encode())
    each = (time.perf_counter() - start) * 1000 / n
    pcs = [int(x, 16) for x in open(to)]
    ours, core = [], os.path.join(os.environ["FASTPY_CACHE"], "core")
    files = [os.path.join(core, x) for x in os.listdir(core) if x.endswith(".o")]
    for e in engines:
        for f in files:
            fs = symbols(f)
            base = {e.get_function_address(x) - a for a, x in fs if e.get_function_address(x)}
            if len(base) == 1 and fs:
                base = base.pop()
                size = int(subprocess.run(["size", "-A", f], capture_output=True, text=True).stdout.split(".text")[1].split()[0])
                ours.append((base, base + size, f, fs))
    maps, libs, count, lines = mapped(), {}, collections.Counter(), collections.Counter()
    for pc in pcs:
        for a, b, f, fs in ours:
            if a <= pc < b:
                x = fs[bisect.bisect(fs, (pc - a, "~")) - 1][1]
                if x == function:
                    lines[f, pc - a] += 1
                break
        else:
            x = "?"
            for a, b, first, f in maps:
                if a <= pc < b:
                    if f not in libs:
                        libs[f] = symbols(f, "--defined-only") or symbols(f, "-D", "--defined-only")
                    k = bisect.bisect(libs[f], (pc - first, "~")) - 1
                    x = f"{os.path.basename(f)}: {libs[f][k][1] if k >= 0 else '?'}"
                    break
        count[x] += 1
    print(f"{name} ({way}): {each / times:.3f} ms, {len(pcs)} samples")
    for x, k in count.most_common(25):
        print(f"{each / times * k / len(pcs):9.3f} ms {100 * k / len(pcs):5.1f}%  {x}")
    for f in {f for f, _ in lines}:
        on = False
        for t in subprocess.run(["objdump", "-dr", "--no-show-raw-insn", f], capture_output=True, text=True).stdout.splitlines():
            if t.endswith(">:"):
                on = f"<{function}>" in t
            elif on and t.strip():
                print(f"{lines.get((f, int(t.split(':')[0], 16)), '') if 'R_X86' not in t else '':>6} {t[:110]}")


if __name__ == "__main__":
    main(*sys.argv[1:3], *map(float, sys.argv[3:4]), *sys.argv[4:5])
