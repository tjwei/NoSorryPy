"""The cache of machine code does not grow without end: what was not used for the longest time goes first.

python tests/test_cache.py"""
import os
import subprocess
import sys
import tempfile
import time

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with tempfile.TemporaryDirectory() as d:
    env = {**os.environ, "PYTHONPATH": top, "FASTPY_CACHE": f"{d}/c"}
    prog = "from fastpy import native\n@native\ndef f(x: int) -> int:\n    return x + 1\nassert f(2) == 3\nfrom fastpy import _build\nprint(_build.trim(*map(int, __import__('sys').argv[1:])))\n"
    with open(f"{d}/p.py", "w") as f:
        f.write(prog)

    def run(*a):
        r = subprocess.run([sys.executable, f"{d}/p.py", *map(str, a)], capture_output=True, text=True, env=env)
        assert not r.returncode, r.stderr
        return int(r.stdout)
    assert run() == 0                                # far below the limit
    core = f"{d}/c/core"
    mine = [f"{core}/{x}" for x in os.listdir(core)]
    assert mine
    now = time.time()
    for k in range(20):                              # 100 kB each, the higher the older
        with open(f"{core}/n{k:032x}.o", "wb") as f:
            f.write(b"x" * 100_000)
        os.utime(f.name, (now - 86400 * (k + 1),) * 2)
    for k in range(20, 24):                          # what core/module.py keeps
        x = f"{d}/c/{'dyn/' * (k % 2)}{k:02x}/{k:064x}.0"
        os.makedirs(os.path.dirname(x), exist_ok=True)
        with open(x, "wb") as f:
            f.write(b"x" * 100_000)
        os.utime(x, (now - 86400 * (k + 1),) * 2)
    with open(f"{core}/mine.txt", "w") as f:         # not ours
        f.write("y" * 100_000)
    os.utime(f.name, (now - 86400 * 99,) * 2)
    for x in mine:
        os.utime(x, (now - 86400 * 50,) * 2)         # old, but the next run uses it
    size = sum(os.path.getsize(os.path.join(p, x)) for p, _, xs in os.walk(f"{d}/c") for x in xs) - 100_000
    gone = run(size - 1)
    left = {int(x[1:-2], 16) for x in os.listdir(core) if x[:20] == "n" + "0" * 19}
    assert gone > 4 and left == set(range(24 - gone)), (gone, left)       # the oldest ones
    assert all(map(os.path.exists, mine)) and os.path.exists(f"{core}/mine.txt")
    assert not [x for _, _, xs in os.walk(f"{d}/c") for x in xs if x[-2:] == ".0"]
    assert run(0) == 24 - gone                       # what is new stays, however small the limit
    assert all(map(os.path.exists, mine)) and run() == 0
print("test_cache: ok")
