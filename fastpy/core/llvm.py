"""LLVM (llvmlite.binding).  In our own Python (cpython/build.sh) it is a private copy, fastpy/_vendor: a project can install the llvmlite it needs, for numba say, and neither sees the other."""
import os
import sys

_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_vendor")


def _private():
    ours = lambda: [n for n in sys.modules if n.partition(".")[0] == "llvmlite"]
    theirs = {n: sys.modules.pop(n) for n in ours()}
    sys.path.insert(0, _dir)
    try:
        import llvmlite.binding
        return llvmlite.binding
    finally:
        sys.path.remove(_dir)
        for n in ours():
            del sys.modules[n]
        sys.modules.update(theirs)


if os.path.isdir(_dir):
    ll = _private()
else:
    import llvmlite.binding as ll
