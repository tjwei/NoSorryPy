"""Run packages' own test suites interpreted and compiled, and compare every single test.

suite.py [-j N] [-t SECONDS] [-o OUT] [-a PYTHON] NAME=DIRECTORY[:TESTS[:pytest arguments[:environment]]]...

environment: VARIABLE=VALUE, or VARIABLE= to take away one that is set here (OMP_NUM_THREADS).

With a Python that has the compiler built in (cpython/install.sh) everything is compiled, pytest and the standard library too; FASTPY=0 is its interpreter.
-a PYTHON: another Python (the ordinary one, with the same packages) takes the interpreted side; then everything our Python does differently counts, compiled or not.
"""
import collections
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

OWN = os.path.exists(os.path.join(os.path.dirname(os.__file__), "fastpy"))      # our Python
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Log:
    def __init__(self, path):
        self.f = open(path, "w", buffering=1)

    def pytest_sessionstart(self, session):
        """hypothesis: the same examples each time, and no failures for being slow"""
        if "hypothesis" in sys.modules:
            import hypothesis
            hypothesis.settings.register_profile("suite", deadline=None, derandomize=True, database=None)
            hypothesis.settings.load_profile("suite")

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.outcome != "passed":
            what = report.outcome if report.when == "call" else f"{report.when} {report.outcome}"
            if hasattr(report, "wasxfail"):
                what = "x" + what
            text = str(report.longrepr)[-1500:] if report.failed else ""
            self.f.write(json.dumps([report.nodeid, what, text]) + "\n")

    def pytest_collectreport(self, report):
        if report.failed:
            self.f.write(json.dumps([report.nodeid, "collect failed", str(report.longrepr)[-1500:]]) + "\n")


def child(mode, log, args):
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    if mode == "c" and not OWN:
        from fastpy.core import hook
        hook.activate()
    import pytest
    log = Log(log)
    rc = pytest.main(["-q", "-p", "no:cacheprovider", "--no-header", "--tb=short", "-o", "addopts=", "--continue-on-collection-errors", "-o", "asyncio_default_fixture_loop_scope=function", *args], plugins=[log])
    log.f.close()
    sys.exit(rc)


def read(path):
    out = {}
    if os.path.exists(path):
        for line in open(path):
            try:
                name, what, text = json.loads(line)
            except ValueError:
                continue                        # cut off by the time limit
            name = re.sub(r"\b0x[0-9a-f]{6,}", "0x", name)         # an address, another one each time
            name = re.sub(r"^.*/site-packages/", "", name)         # tested where it is installed, and each Python has its own place
            out[name] = (what if name not in out else out[name][0] + "+" + what, text)
    return out


def installed(where, tests):
    """The source tree of a package with C parts hides the installed one, which has them: put that in its place."""
    site = next(d for d in sys.path if d.endswith("site-packages"))
    for d in os.listdir(where):
        there = os.path.join(site, d)
        if os.path.exists(os.path.join(where, d, "__init__.py")) and not any(t == "." or t.split("/")[0] == d for t in tests) \
                and os.path.isdir(there) and any(f.endswith(".so") for _, _, fs in os.walk(there) for f in fs):
            yield from ("--ro-bind", there, os.path.join(where, d))


def sealed(where, tests, out, cache):
    """no network but the local one, an empty home, and changes to the package's files thrown away"""
    home = os.path.expanduser("~")
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run/user", "--tmpfs", home,
            "--ro-bind", ROOT, ROOT, "--overlay-src", where, "--tmp-overlay", where, *installed(where, tests), "--bind", out, out, "--bind", cache, cache,
            "--unshare-net", "--unshare-pid", "--unshare-ipc", "--die-with-parent", "--chdir", where]


def site(python):
    return subprocess.run([python, "-c", "import sys; print(next(d for d in sys.path if d.endswith('site-packages')))"], capture_output=True, text=True, check=True).stdout.strip()


def suite(spec, out, limit, other=None):
    name, rest = spec.split("=", 1)
    where, tests, extra, more = (rest.split(":", 3) + ["", "", ""])[:4]
    where = os.path.abspath(where)
    cache = os.path.join(ROOT, ".cache", "pkgs", "compiled_own" if OWN else "compiled")
    os.makedirs(cache, exist_ok=True)
    res, note = [], []
    sites = [site(p) for p in (other, sys.executable)] if other else []
    for mode in "ic":
        python = other if other and mode == "i" else sys.executable
        if other:                               # packages tested where they are installed: each Python has its own
            where = where.replace(sites[mode == "i"], sites[mode == "c"])
        log = f"{out}/{name}.{mode}.jsonl"
        if os.path.exists(log):
            os.unlink(log)
        env = dict(PATH=os.path.dirname(python) + ":/usr/bin:/bin", HOME="/tmp", LANG="C.UTF-8", PYTHONPATH=ROOT, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0",
                   COLUMNS="80", TERM="dumb", FASTPY_CACHE=cache, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", **{k: v for k, v in os.environ.items() if k in ("FASTPY_REPORT", "FASTPY_SKIP", "FASTPY_ONLY", "FASTPY_HINTS")})
        if OWN:
            del env["PYTHONPATH"]
            env["FASTPY"] = "01"[mode == "c"]
        for k, v in (x.split("=", 1) for x in more.split()):
            env[k] = v
            if not v:
                del env[k]
        t = time.time()
        with open(f"{out}/{name}.{mode}.txt", "w") as f:
            p = subprocess.Popen([*sealed(where, tests.split(","), out, cache), python, os.path.abspath(__file__), "--child", mode, log, *tests.split(","), *extra.split()], env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            try:
                rc = p.wait(limit + 60 * (mode == "c"))      # compiling takes time
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, 9)
                p.wait()
                rc = "time limit"
        res.append(read(log))
        note.append(f"{rc} {time.time() - t:.0f}s")
    a, b = res
    both = a.keys() & b.keys()
    diff = sorted(k for k in both if a[k][0] != b[k][0])
    late = "limit" in "".join(note)             # then the rest was not compared: say so
    only = [] if late else sorted(a.keys() ^ b.keys())
    passed = sum(a[k][0] == b[k][0] and set(a[k][0].split("+")) == {"passed"} for k in both)
    kinds = collections.Counter("+".join(sorted(set(a[k][0].split("+")))) for k in both if a[k][0] == b[k][0])
    print(f"{name}: {len(both)} tests in both, {passed} pass in both, {len(diff)} differ, {f'{len(a)} and {len(b)} got to' if late else len(only)} {'before the time limit' if late else 'in one only'}; exit {note[0]} / {note[1]}; {dict(kinds)}", flush=True)
    for k in diff[:12]:
        print(f"    {k}: {a[k][0]} -> {b[k][0]}  {(b[k][1] or a[k][1]).strip().splitlines()[-1:]}", flush=True)
    for k in only[:4]:
        print(f"    only {'interpreted' if k in a else 'compiled'}: {k} {(a.get(k) or b.get(k))[0]}", flush=True)
    return len(diff) + len(only)


def main(argv):
    jobs, limit, out, other = 2, 280, "/tmp/suites", None
    while argv and argv[0].startswith("-"):
        if argv[0] == "-j":
            jobs = int(argv[1])
        elif argv[0] == "-t":
            limit = int(argv[1])
        elif argv[0] == "-o":
            out = os.path.abspath(argv[1])
        elif argv[0] == "-a":
            other = os.path.abspath(argv[1])
        argv = argv[2:]
    os.makedirs(out, exist_ok=True)
    with ThreadPoolExecutor(jobs) as ex:
        bad = list(ex.map(lambda s: suite(s, out, limit, other), argv))
    print(f"{len(bad)} suites, {sum(map(bool, bad))} with differences")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        sys.path.pop(0)
        child(sys.argv[2], sys.argv[3], sys.argv[4:])
    main(sys.argv[1:])
