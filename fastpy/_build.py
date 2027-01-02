"""C text -> shared object -> module, cached by content.  Needs no compiler of ours, so programs that only load
compiled code start quickly: imports are where they are needed."""
from io import open  # (a program may have put something else in builtins)
import _imp
import os
import sys
import time
from _frozen_importlib import ModuleSpec
from _frozen_importlib_external import ExtensionFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
READY = os.path.join(HERE, "_ready")                  # what was compiled when our own Python was built; same layout as the cache


def _cache():
    """$FASTPY_CACHE; next to the source if there is a .cache (when fastpy itself is worked on); else where a user's caches go"""
    here = os.path.join(os.path.dirname(HERE), ".cache")
    return os.environ.get("FASTPY_CACHE") or (here if os.path.isdir(here) else os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "fastpy"))


CACHE = _cache()
CC = os.environ.get("FASTPY_CC", "gcc")
OPT = os.environ.get("FASTPY_OPT", "-O2 -finline-functions --param=max-inline-insns-auto=200 --param=inline-unit-growth=200")
stats = {"cache_hits": 0, "cc_s": 0.0}


LIMIT = int(os.environ.get("FASTPY_CACHE_MB", 1000)) << 20


def used(path):
    """Notes that a part of the cache is still wanted"""
    try:
        if time.time() - os.stat(path).st_mtime > 3600:
            os.utime(path)
    except OSError:
        pass


def trim(limit=None, idle=7200):
    """Removes from the cache what has not been used for the longest time, if it takes more than FASTPY_CACHE_MB: nothing of the last two hours, which others may be loading"""
    import re
    limit, all_, total = LIMIT if limit is None else limit, [], 0
    look = lambda d, name: [e for e in os.scandir(d) if re.fullmatch(name, e.name)] if os.path.isdir(d) else []
    try:
        found = look(CACHE, "[0-9a-f]{20}") + look(os.path.join(CACHE, "core"), r"n[0-9a-f]{32}\.o|h[0-9a-f]{32}")
        for d in CACHE, os.path.join(CACHE, "dyn"):      # (modules without annotations, core/module.py)
            for e in look(d, "[0-9a-f]{2}"):
                found += look(e.path, r"[0-9a-f]{64}\.\d")
        for e in found:
            files = list(os.scandir(e.path)) if e.is_dir(follow_symlinks=False) else [e]
            size = sum(f.stat(follow_symlinks=False).st_size for f in files)
            total += size
            all_.append((max([f.stat(follow_symlinks=False).st_mtime for f in files], default=0), size, [f.path for f in files], e))
    except OSError:                                  # somebody else is at it
        return 0
    all_.sort(key=lambda x: x[0])
    gone = 0
    for t, size, files, e in all_ if total > limit else ():
        if total <= limit * 3 // 4 or time.time() - t < idle:
            break
        try:
            for f in files:
                os.unlink(f)
            if files != [e.path]:
                os.rmdir(e.path)
        except OSError:
            pass
        total -= size
        gone += 1
    return gone


def added():
    """Something new is in the cache: now and then, look how large it is"""
    if os.urandom(1)[0] < 4:
        trim()


def _build(name, src, extra=()):
    """Compile C text to a shared object (cached by content) and return its path."""
    import hashlib
    import platform
    import sysconfig
    opt = OPT
    if platform.machine() == "x86_64" and os.path.exists("/proc/cpuinfo"):
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            opt += " -mpopcnt" if " popcnt " in f.read() else ""
    with open(os.path.join(HERE, "rt.h"), encoding="utf-8") as f:
        rt = f.read()
    cmd = [CC, *opt.split(), "-shared", "-fPIC", "-DNDEBUG", "-fwrapv", "-fno-semantic-interposition", "-ffp-contract=off", "-fno-math-errno",
           "-w", "-I" + sysconfig.get_path("include"), "-I" + HERE, *extra]
    key = hashlib.sha256("\0".join([src, rt, sys.version, *cmd]).encode()).hexdigest()[:20]
    d = os.path.join(CACHE, key)
    so = os.path.join(d, name + ".so")
    if os.path.exists(so):
        stats["cache_hits"] += 1
        used(so)
        return so
    os.makedirs(d, exist_ok=True)
    c = os.path.join(d, f"{name}.{os.urandom(6).hex()}.c")          # others may be building the same thing, also in another container
    with open(c, "w", encoding="utf-8") as f:
        f.write(src)
    t = time.perf_counter()
    tmp = f"{so}.{os.urandom(6).hex()}"
    import subprocess
    r = subprocess.run([*cmd, c, "-o", tmp, "-lm"], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"C compiler failed on {c}\n{r.stderr[:4000]}")
    os.replace(c, os.path.join(d, name + ".c"))
    os.replace(tmp, so)
    stats["cc_s"] += time.perf_counter() - t
    added()
    return so


def _load(name, path):
    spec = ModuleSpec(name, ExtensionFileLoader(name, path), origin=path)
    m = _imp.create_dynamic(spec)
    m.__spec__, m.__file__ = spec, path
    _imp.exec_dynamic(m)
    return m


def shipped(name):
    """The C runtime that came with our own Python"""
    path = os.path.join(READY, name + ".so")
    return path if os.path.exists(path) else None


_base = None


def base():
    """The runtime every compiled module shares."""
    global _base
    if _base is None:
        path = shipped("_rt")
        if not path:
            with open(os.path.join(HERE, "_rt.c"), encoding="utf-8") as f:
                path = _build("_rt", f.read())
        _base = _load("_rt", path)
    return _base
