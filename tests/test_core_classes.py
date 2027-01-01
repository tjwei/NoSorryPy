"""@native classes in fastpy.core, against CPython."""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
env = {**os.environ, "PYTHONPATH": os.path.dirname(here)}
a, b = [subprocess.run([sys.executable, "-X", "faulthandler", here + "/core_classes_prog.py"], env={**env, "FASTPY_MODE": m}, capture_output=True, text=True, timeout=100) for m in ("off", "native")]
assert a.returncode == 0, a.stderr
if a.stdout != b.stdout or b.returncode:
    for x, y in zip(a.stdout.split("\n"), b.stdout.split("\n")):
        if x != y:
            print("want", x, "\ngot ", y)
    sys.exit(f"FAILED {b.returncode} {b.stdout[len(a.stdout):]} {b.stderr[-3000:]}")
print("test_core_classes:", len(a.stdout.split("\n")), "lines equal")
