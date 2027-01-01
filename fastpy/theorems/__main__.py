"""python -m fastpy.theorems [check [--compare] [names]]
python -m fastpy.theorems prove FILE...        which functions have no side effect"""
import sys

from .certify import certify, show

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["check"]:
        sys.exit(certify([x for x in a[1:] if x != "--compare"], "--compare" in a))
    if a[:1] == ["prove"]:
        from .claims import read
        bad = 0
        for path in a[1:]:
            with open(path, encoding="utf-8") as f:
                p = read(f.read(), path)
            for x in [p.ask("no_side_effect", n) for n in sorted({*(p.funcs or ()), *p.bad})]:
                bad += not x.proved
                print(f"{path}: {x}")
        sys.exit(bad > 0)
    show()
