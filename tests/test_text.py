"""The functions for strings that need no Python (fastpy/core/rt_text.c) against those of Python: every character there is, and random strings.  They may fail, where the call then
runs again with the GIL; but what they give has to be the same, and for ordinary text they must not fail."""
import math
import random
import struct
import sys

from fastpy.core.runtime import runtime
from fastpy.theorems.threads import PERCENT

call = runtime().text_call
bad, done, given_up = [], 0, 0


def check(name, f, *a, must=False):
    """Does `name` do the same as f?  must: it may fail only where f raises"""
    global done, given_up
    try:
        want = f(*a)
    except (ValueError, TypeError, OverflowError):
        want = None
    try:
        ok, got = call(name, *a)
    except TypeError:                                # (an int that is too large to be handed over)
        ok, got = False, None
    done += 1
    given_up += not ok
    if ok and (type(got) is not type(want) or repr(got) != repr(want) or type(got) in (str, bytes) and hash(got) != hash(want)) or not ok and must and want is not None:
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
    items = lambda: r.choice([n_(), r.choice([True, False]), 2**63 - 1, -2**63, r.uniform(-9, 9), 1e22, float(n_()), 0.1, text(3), "中é", "a😀"])
    n_ = lambda: r.randrange(-10**r.randrange(1, 15), 10**r.randrange(1, 15))
    for _ in range(rounds):
        given, parts, known = [], [], True
        for _ in range(r.randrange(5)):
            parts.append(r.choice(["", "a", " = ", "%%", "中", "é", "😀", "\n"]))
            k = r.random()
            x = items()
            if k < .35:
                spec = f"%{r.choice(['', '', '-'])}{r.choice(['', '', '9', '12'])}{r.choice(['', '', '.0', '.2'])}s"
            else:
                whole = k < .7
                x = n_() if whole else r.choice([x if type(x) is float else .5, n_()])
                spec = f"%{''.join(r.choice('-0+ ') for _ in range(r.choice([0, 0, 1, 2, 3])))}{r.choice(['', '', '9', '12'])}" + (r.choice("dixXo") if whole else r.choice(["", ".0", ".2", ".11"]) + r.choice("fFe"))
            if r.random() < .02:                     # something that Python does not take, or only Python knows
                x, known = r.choice([text(3), 2**62, 2**70, math.nan]), False
            given.append(x)
            parts.append(spec)
        if r.random() < .02:
            given.append(1)
        fmt = "".join(parts) + r.choice(["", "", ".", "%%", *(["%", "%5", "%r", "%#x", "%*d", "%(a)s", "%.3d", "%5%"] if r.random() < .05 else [])])
        check("percent", lambda a, b: a % b, fmt, given[0] if len(given) == 1 and r.random() < .5 else tuple(given), must=known and bool(PERCENT.fullmatch(fmt)) and len(given) < 30)
    kinds = [lambda: r.randrange(3), lambda: r.choice([0.0, -0.0, .5, -1.5, 2.0]), lambda: text(2, "ab"), lambda: r.choice([True, False]), lambda: (r.randrange(2), text(1, "ab中")), n_]
    for _ in range(rounds // 4):
        ks = [r.choice(kinds) for _ in range(r.choice([1, 2, 2, 3, 4]))]
        xs, odd = [tuple(k() for k in ks) for _ in range(r.choice([0, 1, 2, 3, 9, 40, 200]))], False
        if r.random() < .05 and xs:
            odd, xs[r.randrange(len(xs))] = True, r.choice([(math.nan,) * len(ks), (2**70,) * len(ks), ("a",) * len(ks), (), (1,) * (len(ks) + 2)])
        check("sort", lambda a, b: sorted(a, reverse=b), xs, r.random() < .5, must=not odd)
    some = [b"ab", b"ab ,", b"aAbB1 _-\n\r\t\x0b\x0c", bytes(range(256)), b"\x1c\x85\xa0 \xff"]

    def raw(most=12, s=None):
        s = s or r.choice(some)
        return bytes(r.choice(s) for _ in range(r.choice([0, 1, 2, 3, most, most * r.choice([1, 1, 20])])))
    for _ in range(rounds):
        s = r.choice(some)
        a, b, c = raw(s=s), raw(2, s), raw(3)
        for m in "find rfind index rindex count startswith endswith".split():
            args = (a, b if m.endswith("with") or r.random() < .7 else r.choice([*s, 256, -1]), at(), at())[:r.choice([2, 2, 3, 4])]
            check("y_" + m, getattr(bytes, m), *args, must=True)
        for m in "strip lstrip rstrip split rsplit".split():
            check("y_" + m, getattr(bytes, m), a, must=True)
            check("y_" + m, getattr(bytes, m), a, b, must=True)
        for m in "split", "rsplit":
            check("y_" + m, getattr(bytes, m), a, r.choice([b, None]), r.randrange(-1, 4), must=True)
        for m in "lower upper hex".split():
            check("y_" + m, getattr(bytes, m), a, must=True)
        check("y_replace", bytes.replace, a, b, c, must=True)
        check("y_replace", bytes.replace, a, b, c, r.randrange(-1, 4), must=True)
        check("y_join", bytes.join, b, [raw(3) for _ in range(r.randrange(5))], must=True)
        check("y_has", lambda x, y: int(y in x), a, b, must=True)
        check("y_in", lambda x, y: int(y in x), a, r.choice([*s, 256, -1]), must=True)
        check("y_of", bytes, r.choice([list(a), [*a, 256], [-1]]), must=True)
        check("slice", slices, a, *(r.choice([False, at()]) for _ in range(2)), r.choice([False, 1, -1, 2, -3, 0]), must=True)
        check("add", lambda x, y: x + y, a, b, must=True)
        check("mul", lambda x, y: x * y, a, r.randrange(-1, 5), must=True)
        u = text(4) + r.choice(["", "\ud800", chr(r.randrange(0x110000)), chr(r.randrange(0x800))])
        check("encode", str.encode, u, must=True)
        check("encode", str.encode, u, r.choice(["utf-8", "utf8", "ascii", "latin-1"]))
        coded = bytearray(u.encode("utf-8", "surrogatepass"))
        for _ in range(r.choice([0, 0, 1, 2])):
            if coded:
                coded[r.randrange(len(coded))] = r.randrange(256)
        check("y_decode", bytes.decode, bytes(coded), must=True)
        check("y_decode", bytes.decode, raw(3), must=True)
        check("sort", lambda a, b: sorted(a, reverse=b), [raw(2) for _ in range(r.randrange(20))], r.random() < .5, must=True)
    for c in range(0x110000):
        if not 0xd800 <= c < 0xe000:
            check("encode", str.encode, chr(c), must=True)
            check("y_decode", bytes.decode, chr(c).encode(), must=True)
    for a in range(256):
        for b in range(256):
            check("y_decode", bytes.decode, bytes([a, b]), must=True)
            check("y_decode", bytes.decode, bytes([a, b, 0x80]), must=True)
            check("y_decode", bytes.decode, bytes([a, b, 0xbf, 0xbf]), must=True)
    for _ in range(rounds * 3):                      # just between two numbers that can be written, or next to that, and every size
        x = r.choice([r.randrange(4000) / r.choice([2, 4, 8, 16, 32]), r.randrange(10**r.randrange(1, 18)) / 10**r.randrange(0, 18), math.ldexp(r.random(), r.randrange(-80, 64)), float(r.randrange(2**53)), 0.0])
        x = r.choice([x, x, -x, math.nextafter(x, 9e99), math.nextafter(x, -1)])
        digits = r.choice([0, 1, 2, 3, 6, 15, 16])
        check("percent", lambda a, b: a % b, f"%{r.choice(['', '9', '-9', '012', '+'])}.{digits}f", x, must=True)
        check("format", format, x, f"{r.choice(['', '9', '<9', '012', '+'])}.{digits}f", must=True)
    for n in (2, 3, 9, 1000):                        # lists that are in order already, or nearly
        for xs in ([(i, "a") for i in range(n)], [(i // 2, i) for i in range(n)], [(-i, i) for i in range(n)], [(0.0 if i % 2 else -0.0, -i) for i in range(n)], [("same text " + str(i % 7), i) for i in range(n)], ["same text " + "\0" * (i % 3) for i in range(n)], [str(i) for i in range(n)], [("é", i) for i in range(n)], [("中" if i == n // 2 else "a", i) for i in range(n)], [b"12345678" + bytes([255 - i % 200]) for i in range(n)]):
            check("sort", lambda a, b: sorted(a, reverse=b), xs, False, must=True)
            check("sort", lambda a, b: sorted(a, reverse=b), xs, True, must=True)
    for b in bad[:20]:
        print("FAILED:", *map(ascii, b))
    left = runtime().own_count()
    if left:
        print(f"FAILED: {left} objects were not freed")
    print(f"test_text: {done} calls, {plain} + {given_up - plain} are left to Python, {len(bad)} wrong")
    return bool(bad or left)


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
