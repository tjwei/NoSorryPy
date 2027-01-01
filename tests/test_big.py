"""The runtime's own arithmetic for big integers (rt_big.c) against Python's: python tests/test_big.py [seconds]"""
import operator
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastpy.core.runtime import runtime  # noqa: E402

big = runtime().big
rnd = random.Random(int(os.environ.get("SEED", "1")))
M = 2**30 - 1


def number(digits):
    """Of about so many digits of 30 bits; often with runs of zeros and ones, where carries run far"""
    how, n = rnd.randrange(6), max(0, digits * 30 + rnd.randrange(-31, 32))
    if how < 2:
        v = rnd.getrandbits(n) if n else 0
    elif how == 2:
        v = (1 << n) + rnd.randrange(-3, 4)
    elif how == 3:
        v = 0
        while v.bit_length() < n:
            v = v << rnd.randrange(1, 90) | rnd.choice((0, 1, M, 2**60 - 1))
    elif how == 4:
        v = int("".join(rnd.choice("09")for _ in range(max(1, min(4000, n // 3)))))
    else:
        v = sum(rnd.choice((0, 1, M, M - 1)) << 30 * i for i in range(digits))
    return -v if rnd.random() < .4 else v


def small():
    return rnd.choice((0, 1, -1, 2, 3, 10, -10, M, -M, M - 1, rnd.getrandbits(30), -rnd.getrandbits(15)))


def same(what, got, want, *args):
    if got != want or type(got) is not int or (got < 0) != (want < 0) or hash(got) != hash(want) or got.bit_length() != want.bit_length() or str(got % 10**9) != str(want % 10**9):
        raise SystemExit(f"{what}: wrong for {args}")


def main(secs):
    end, n = time.time() + secs, 0
    ops = [operator.add, operator.sub, operator.mul, operator.mod, operator.floordiv]
    while time.time() < end:
        size = rnd.choice((1, 3, 8, 14, 64, 66, 130, 400))
        a, b, c = number(rnd.randrange(size + 1)), number(rnd.randrange(size + 1)), number(rnd.randrange(size + 1))
        if rnd.random() < .3:
            b = a * rnd.choice((1, 1, -1)) // rnd.randrange(1, 40) + rnd.choice((0, 0, 1, -1))      # a small quotient, often an exact one
        if rnd.random() < .2:
            a = b * number(rnd.randrange(60)) + rnd.choice((0, 0, 1, -1))
        for k, f in enumerate(ops):
            if k > 2 and not b:
                for g in (lambda: big(k, a, b), lambda: f(a, b)):
                    try:
                        g()
                        raise SystemExit("no ZeroDivisionError")
                    except ZeroDivisionError:
                        pass
                continue
            same(f.__name__, big(k, a, b), f(a, b), a, b)
        x, y = small(), small()
        for k, sign in ((6, 1), (7, -1)):
            for p, q in ((x, y), (None, y), (x, None), (None, None), (b, y), (x, b)):
                want = a * (1 if p is None else p) + sign * (c * (1 if q is None else q))
                same("lin", big(k, a, p, c, q), want, a, p, c, q, sign)
            same("lin", big(k, x, a, y, c), x * a + sign * (y * c), x, a, y, c)
        if n % 8 == 0:
            e = rnd.randrange(0, 90)
            same("pow", big(5, a, e), a**e, a, e)
        n += 1
    for a, b in ((True, 2**400), (2**400, 2.5), (2**400, "x"), ([1], 2**70)):      # not two ints: Python's own rules
        for k, f in enumerate(ops):
            r = []
            for g in (lambda: big(k, a, b), lambda: f(a, b)):
                try:
                    r.append(repr(g()))
                except (TypeError, OverflowError) as e:
                    r.append(str(e))
            assert r[0] == r[1], r
    print(f"{n} rounds, all equal")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 10)
