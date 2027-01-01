"""Compiles the C runtime and the standard library into DIRECTORY, once, when our Python is built: `import json` then finds its machine code there.   ready.py DIRECTORY"""
import os
import pickle
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

to = sys.argv[1]
os.environ["FASTPY_CACHE"] = to
os.environ["FASTPY_LEVEL"] = os.environ.get("FASTPY_LEVEL", "1")
LIB = os.path.dirname(os.__file__)


def one(path):
    from fastpy.core import module
    with open(path, "rb") as f:
        try:
            code = compile(f.read(), path, "exec", dont_inherit=True)
        except (SyntaxError, ValueError):
            return 0, 0
    cs = module.codes([code])
    if not any(c.co_flags & 1 for c in cs):
        return 0, 0
    r = module.compiled(cs)
    return len(r[1]), len(r[0] or b"")


def main():
    t = time.time()
    from fastpy import _build
    from fastpy.core import module, runtime
    for name, m in ("_rt", _build.base()), ("_rtcore", runtime.runtime()):
        shutil.copy(m.__file__, os.path.join(to, name + ".so"))
    with open(os.path.join(to, "version"), "wb") as f:
        f.write(module.VERSION)
    files = [os.path.join(d, f) for d, ds, fs in os.walk(LIB) if not ds.sort()
             for f in sorted(fs) if f.endswith(".py") and not {"site-packages", "test", "tests", "idlelib", "turtledemo", "fastpy", "lib2to3"} & set(os.path.relpath(d, LIB).split(os.sep))]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
        got = list(ex.map(one, files))
    del os.environ["FASTPY_LEVEL"]
    # modules that are already there when the compiler starts are taken over as they are: start a few usual ways
    env = {**{k: v for k, v in os.environ.items() if k != "FASTPY"}, "FASTPY_LEVEL": "1"}
    for args in ["-c", "pass"], ["-I", "-c", "pass"], ["-m", "this"], ["-m", "venv", "-h"], ["-m", "pip", "--version"], ["-m", "unittest", "-h"]:
        subprocess.run([sys.executable, *args], env=env, stdout=subprocess.DEVNULL, check=True)
    n = 0
    for d, _, fs in list(os.walk(to)):                # KEY.LEVEL -> dyn/xx/KEY, where module.compiled looks
        if len(os.path.basename(d)) == 2:
            for f in fs:
                new = os.path.join(to, "dyn", f[:2], f.partition(".")[0])
                os.makedirs(os.path.dirname(new), exist_ok=True)
                os.replace(os.path.join(d, f), new)
                n += 1
    for d in os.listdir(to):
        if len(d) in (2, 20):
            shutil.rmtree(os.path.join(to, d))
    print(f"{len(files)} files, {sum(g[0] for g in got)} functions, {sum(g[1] for g in got) >> 20} MB of machine code, {time.time() - t:.0f} s")


if __name__ == "__main__":
    main()
