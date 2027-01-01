"""z[i:j] = x[a:b] + y[c:d] without a new list, compared with Python: also when these are the same list, short or long.   python tests/test_set_two.py [n] [seed]"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy import engine, native  # noqa: E402


@native
def put(z: list[int], i: int, j: int, x: list[int], a: int, b: int, y: list[int], c: int, d: int) -> list[int]:
    z[i:j] = x[a:b] + y[c:d]
    return z


@native
def turn(z: list[int], i: int) -> list[int]:
    z[i:] = z[i + 1:] + z[i:i + 1]
    return z


@native
def back(z: list[float], i: int) -> list[float]:
    z[:i] = z[i - 1:i] + z[:i - 1]
    return z


def main():
    n, r = int(sys.argv[1]) if len(sys.argv) > 1 else 40000, random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    with open(__file__) as f:
        own = {"native": lambda f: f, "__name__": "plain", "__file__": __file__}
        exec(f.read().replace("from fastpy import engine, native", ""), own)
    kept = 0
    for _ in range(n):
        size = r.choice((0, 1, 3, 8, 9, 20))
        z, x, y = ([r.randrange(-2**63, 2**63) for _ in range(r.randint(0, size))] for _ in range(3))
        which = r.randrange(5)
        at = lambda: r.randint(-size - 2, size + 2)
        p = [at() for _ in range(6)]
        if r.random() < .5 and size:                 # as many items as before
            a, m, b = sorted(r.randint(0, len(z)) for _ in range(3))
            p, which = [a, b, m, b, a, m], 4
        w = z[:]
        pick = lambda s: (s, (s, x)[which < 2], (s, y)[which % 2])
        f = r.randrange(4)
        if f < 2:
            q, v = pick(z), pick(w)
            args = lambda t: (t[0], p[0], p[1], t[1], p[2], p[3], t[2], p[4], p[5])
            kept += which == 4
            one, two = own["put"](*args(v)), list(put(*args(q)))
        elif f == 2:
            one, two = own["turn"](w, p[0]), list(turn(z, p[0]))
        else:
            z = [float(k) for k in w]
            one, two = own["back"](z[:], p[0]), list(back(z, p[0]))
        assert one == two, (f, p, one, two)
    assert len(engine.Unit.of(globals()).core) >= 3
    print(f"test_set_two: {n} cases equal, {kept} of them within one list")


if __name__ == "__main__":
    main()
