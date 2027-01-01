"""An exact module that was used while it was still being loaded is compiled again when there is something new that it speaks of, and only then.

python tests/test_again.py"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy.core import units  # noqa: E402

HEAD = "from __future__ import annotations\nfrom fastpy import native\n__fastpy_exact__ = True\n"
FIRST = "@native\ndef one(x: int) -> int:\n    return x + 1\n@native\ndef free(x):\n    return x\n"
CASES = {                                            # (the program, how often it is compiled, the functions that are compiled in the end)
    "a name of Python's own": (FIRST + "one(1); free(1)\nglobals()['__warning' + 'registry__'] = {}\nfree(2)\nfree(3)", 1, {"one", "free"}),
    "a name that nobody mentions": (FIRST + "one(1); free(1)\nglobals()['oth' + 'er'] = 5\nfree(2)", 1, {"one", "free"}),
    "a class of a hint": (FIRST + "@native\ndef get(a: A) -> int:\n    return a.n\none(1); free(1)\n@native\nclass A:\n    n: int\n    def __init__(self, n: int) -> None:\n        self.n = n\nout = get(A(3)), get(A(4))", 2, {"one", "free", "get", "A.__init__"}),
    "a class of a hint in a string": (FIRST + "@native\ndef get(a: 'A') -> int:\n    return a.n\none(1); free(1)\n@native\nclass A:\n    n: int\n    def __init__(self, n: int) -> None:\n        self.n = n\nout = get(A(3)), get(A(4))", 2, {"one", "free", "get", "A.__init__"}),
    "a constant": (FIRST + "@native\ndef get(x: int) -> int:\n    return x + N\none(1)\ntry:\n    get(1)\nexcept NameError:\n    pass\nN = 5\nout = get(1), get(2), get(3)", None, {"one", "free", "get"}),
}


def main():
    bad, times, old = 0, [0], units.compile_

    def counted(*a):
        times[0] += 1
        return old(*a)
    units.compile_ = counted
    from fastpy import engine
    with tempfile.TemporaryDirectory() as d:
        for k, (name, (src, often, there)) in enumerate(CASES.items()):
            out = []
            for way in "python", "exact":
                m = sys.modules[f"again{k}{way}"] = types.ModuleType(f"again{k}{way}")
                m.__file__ = os.path.join(d, f"again{k}{way}.py")
                text = HEAD + src + "\n"
                if way == "python":
                    text = text.replace("from fastpy import native", "native = lambda f: f")
                with open(m.__file__, "w") as f:
                    f.write(text)
                times[0] = 0
                exec(compile(text, m.__file__, "exec"), m.__dict__)
                out.append(getattr(m, "out", None))
            u = engine.Unit.of(m.__dict__)
            have = {i.name for jf, i in u.fns.items() if jf in u.core}
            if out[0] != out[1] or often not in (None, times[0]) or have != there:
                bad += 1
                print(f"FAILED {name}: {out}, compiled {times[0]} times, there: {have}")
    print(f"test_again: {'FAILED' if bad else 'all passed'} ({len(CASES)} programs)")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
