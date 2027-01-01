"""The functions for strings that need no Python (fastpy/core/rt_text.c) against those of Python: every character there is, and random strings.  They may fail, where the call then
runs again with the GIL; but what they give has to be the same, and for ordinary text they must not fail."""
import math
import random
import struct
import sys

from fastpy.core.runtime import runtime

call = runtime().text_call
bad, done, given_up = [], 0, 0


def check(name, f, *a, must=False):
    """Does `name` do the same as f?  must: it may fail only where f raises"""
    global done, given_up
    try:
        want = f(*a)
    except (ValueError, TypeError, OverflowError):
        want = None
    ok, got = call(name, *a)
    done += 1
    given_up += not ok
    if ok and (type(got) is not type(want) or repr(got) != repr(want) or type(got) is str and hash(got) != hash(want)) or not ok and must and want is not None:
        bad.append((name, a, got if ok else "failed", want))


def slices(x, a, b, c):
    return x[a if a is not False else None:b if b is not False else None:c if c is not False else None]


def main(seed=1, rounds=40000):
    r = random.Random(seed)
    flags = "isalpha isdecimal isdigit isnumeric isalnum isspace isprintable isascii isupper islower istitle isidentifier".split()
    change = "lower upper swapcase title capitalize casefold strip splitlines split".split()
    for c in range(0x110000):
        for m in flags:
            check(m, getattr(str, m), chr(c))
        for m in change:
            check(m, getattr(str, m), chr(c))
        if c < 0x3100 or not c % 97:
            for m in ("lower", "upper", "split", "splitlines"):
                check(m, getattr(str, m), f"a{chr(c)}B{chr(c)}")
    plain = given_up
    letters = ["ab", "ab ,", "aAbB1 _-\n\r\t", "aé ß\xa0\x85", "中文 a，\u3000\u2028", "a😀中é "]

    def text(most=12, s=None):
        s = s or r.choice(letters)
        return "".join(r.choice(s) for _ in range(r.choice([0, 1, 2, 3, most, most * r.choice([1, 1, 20])])))
    at = lambda: r.choice([0, 1, 2, 3, 5, 100, -1, -2, -7, 2**62, -2**62])
    for _ in range(rounds):
        s = r.choice(letters)
        a, b, c = text(s=s), text(2, s), text(3)
        for m in "find rfind index rindex count startswith endswith".split():
            check(m, getattr(str, m), *(a, b, at(), at())[:r.choice([2, 2, 3, 4])], must=True)
        for m in "removeprefix removesuffix partition rpartition".split():
            check(m, getattr(str, m), a, b, must=True)
        for m in "strip lstrip rstrip split rsplit".split():
            check(m, getattr(str, m), a, must=True)
            check(m, getattr(str, m), a, b, must=True)
        for m in ("split", "rsplit"):
            check(m, getattr(str, m), a, r.choice([None, b]), at(), must=True) if r.random() < .5 and b else None
        check("splitlines", str.splitlines, a, r.random() < .5, must=True)
        check("replace", str.replace, a, b, c, must=True)
        check("replace", str.replace, a, b, c, at(), must=True)
        w, f = r.randrange(-3, 30), r.choice(" x中é")
        for m in ("ljust", "rjust", "center"):
            check(m, getattr(str, m), a, w, must=True)
            check(m, getattr(str, m), a, w, f, must=True)
        check("zfill", str.zfill, r.choice(["", "+", "-"]) + a, w, must=True)
        check("join", str.join, b, [text() for _ in range(r.randrange(5))], must=True)
        check("cat", lambda x, y: x + y * 4, a, c, must=True)
        check("add", lambda x, y: x + y, a, c, must=True)
        check("mul", lambda x, y: x * y, a, r.randrange(-1, 5), must=True)
        check("cmp", lambda x, y: (x > y) - (x < y), a, r.choice([c, text(s=s), a + b]), must=True)
        check("has", lambda x, y: y in x, a, b, must=True)
        check("slice", slices, a, *(x if r.random() < .6 else False for x in (at(), at(), r.choice([1, -1, 2, 3, -2, -5, 0]))), must=True)
        xs = [[text(3) for _ in range(r.randrange(40))]][0]
        check("slice", slices, xs, *(x if r.random() < .6 else False for x in (at(), at(), r.choice([1, -1, 2, 3, -2, -5]))), must=True)
        check("sort", lambda x, d: sorted(x, reverse=d), xs, r.random() < .5, must=True)
        check("give", lambda x: x, (a, 3, (b, 1.5, xs and xs[0]), {a, b, c}, [xs, xs]), must=True) if r.random() < .3 else None
        for m in flags + change[:6]:
            check(m, getattr(str, m), a)
        n = r.choice([r.randrange(-100, 100), r.randrange(-2**63, 2**63), 2**63 - 1, -2**63])
        base = r.choice([10, 10, 16, 2, 36])
        check("int", int, r.choice(["", " ", "+", "-"]) + r.choice([str(n), hex(n)[2:], a, "12 ", "0x1f", "1_0", "９"]), base)
        x = struct.unpack("d", r.randbytes(8))[0] if r.random() < .4 else r.choice([r.random(), r.uniform(-1e6, 1e6), float(r.randrange(10**r.randrange(1, 22))), round(r.uniform(-1000, 1000), 2), 10.0**r.randrange(-30, 30), 0.0, -0.0, math.inf, -math.inf, math.nan])
        check("repr", repr, x, must=abs(x) > 1e-300 or not x) if math.frexp(x)[0] not in (.5, -.5) else check("repr", repr, x)
        check("float", float, r.choice([repr(x), f"{x:.3f}"[:60], a, "1e5", ".5", "5.", "1_0.5", " 2 ", "nan", "1e999", "0x1p3", "infinity"]))
        spec = r.choice(["", "", "<", ">", "^", "=", "*>", "é^", "0<"]) + r.choice(["", "", "+", " ", "-"]) + r.choice(["", "", "0"]) + r.choice(["", "", "5", "12"]) + r.choice(["", "", ","]) + r.choice(["", "", ".0", ".2", ".10"]) + r.choice(["", "", "d", "f", "e", "%", "x", "X", "b", "o", "s", "F"])
        check("format", format, r.choice([n, x, a, r.randrange(1000)]), spec)
    for e in range(-1074, 1024):                     # around the powers of two the digits are found in another way
        for x in (2.0**e, math.nextafter(2.0**e, 0), math.nextafter(2.0**e, math.inf)):
            check("repr", repr, x, must=math.frexp(x)[0] != .5 and e > -1020)
    for spec, x in ((f"{a}{b}", x) for a in ("", ">9", "09", "<9", "^9", "+", "+09") for b in ("d", "", ".2f", ".0f", "f", "e", ".3e", ".1%", ",", ",d", ",.2f") for x in (0, 7, -1234567, 3.14159, -2.5, 1e22, 123456789.125)):
        try:
            format(x, spec)
        except ValueError:
            continue
        check("format", format, x, spec, must=not ("," in spec and "09" in spec or "f" in spec and type(x) is int and abs(x) > 2**53))
    for b in bad[:20]:
        print("FAILED:", *map(ascii, b))
    left = runtime().own_count()
    if left:
        print(f"FAILED: {left} objects were not freed")
    print(f"test_text: {done} calls, {plain} + {given_up - plain} are left to Python, {len(bad)} wrong")
    return bool(bad or left)


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
