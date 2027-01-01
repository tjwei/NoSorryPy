"""f(*xs, g(xs)): what is in xs goes to f as it is before g runs, which may change it; the same for **d and for iterators.  Also if Python has to take over (exact), and which error comes first"""
import contextlib
import importlib.util
import io
import sys
import tempfile

SRC = '''
@native
def ch(xs: T) -> int:
    xs[0] = xs[0] * 100
    xs.append(7)
    return 1
@native
def a1(xs: T):
    return max(*xs, ch(xs))
@native
def a2(xs: T):
    return [*xs, ch(xs)]
@native
def a3(xs: T):
    return (*xs, ch(xs), *xs)
@native
def a4(xs: T):
    return {*xs, ch(xs)}
@native
def a5(xs: T):
    return min(*xs, ch(xs), *xs)
@native
def a6(xs: T):
    print(*xs, ch(xs), *xs)
@native
def v(*r: int) -> int:
    s = 0
    for x in r:
        s = s * 3 + x
    return s
@native
def a7(xs: T):
    return v(*xs, ch(xs))
@native
def a8(xs: T):
    return v(*xs, *[ch(xs)], *xs)
@native
def a9(xs: T):
    return max(xs[0], ch(xs), xs[0])
@native
def big(xs: T) -> int:
    xs[0] = xs[0] + 1
    xs.append(7)
    return (xs[1] + 1) * 2**62 * 4
@native
def c1(xs: T):
    return max(*xs, big(xs))
@native
def c2(xs: T):
    return [*xs, big(xs)]
@native
def c3(xs: T):
    return (*xs, big(xs), *xs)
@native
def c4(xs: T):
    return {*xs, big(xs)}
@native
def c5(xs: T):
    print(*xs, big(xs), *xs)
@native
def c6(xs: T):
    return (max(*xs, ch(xs)), big(xs))
@native
def c7(xs: T):
    return ([*xs, ch(xs)], big(xs))
@native
def c8(xs: T):
    return (v(*xs), big(xs))
@native
def w(**k: int) -> int:
    return sum(k.values())
@native
def d1(xs: T):
    d = {"p": 1}
    def g():
        d["p"] = 50
        d["q"] = 60
        return 3
    return w(**d, z=g())
@native
def d2(xs: T):
    d = {"p": xs}
    return dict(**d, z=d.pop("p"))
@native
def d3(xs: T):
    d = {"p": 1}
    return {**d, "z": d.pop("p"), "y": big(xs)}
@native
def d4(xs: T):
    i = iter(xs)
    return max(*i, next(i, 9), *i)
@native
def d5(xs: T):
    d = {"p": 1}
    return (dict(**d, z=d.pop("p")), big(xs))
@native
def d6(xs: T):
    return print(*5, ch(xs))
@native
def d7(xs: T):
    return dict(**xs, z=ch(xs))
@native
def d8(xs: T):
    d = {"p": 1}
    return dict(**d, p=ch(xs))
@native
def d9(xs: T):
    return print(xs, *xs, ch(xs), sep=str(ch(xs)))
@native
def e1(xs: T):
    return max(*iter(xs), big(xs))
@native
def e2(xs: T):
    print(*xs, sep=str(ch(xs)))
@native
def e3(xs: T):
    return dict(*[{1: 2}], **{"a": 1}, **{"a": 2}, c=ch(xs))
@native
def e4(xs: T):
    return dict(*[[("x", 1)]], **{"a": 1}, b=ch(xs), **{"c": 2}, d=ch(xs), e=xs[0])
@native
def e5(xs: T):
    return dict(**{"a": xs}, **{"b": ch(xs)}, a=ch(xs))
@native
def e6(xs: T):
    i = iter(xs)
    return (v(*i, next(i, 9), *i, 5), big(xs))
@native
def e7(xs: T):
    return xs.index(*[2], *[0], ch(xs))
@native
def b1(xs: T):
    return max(ch(xs), *xs)
'''
NAMES = "a1 a2 a3 a4 a5 a6 a7 a8 a9 b1 c1 c2 c3 c4 c5 c6 c7 c8 d1 d2 d3 d4 d5 d6 d7 d8 d9 e1 e2 e3 e4 e5 e6 e7".split()


def outcome(f):
    o, xs = io.StringIO(), [5, 2, 3]
    with contextlib.redirect_stdout(o):
        try:
            z = f(xs)
        except Exception as e:
            z = repr(e)
    return z, o.getvalue(), xs


bad = 0
with tempfile.TemporaryDirectory() as tmp:
    for t in "list[int]", "object":
        for exact in False, True:
            src = SRC.replace(": T", ": " + t)
            exec(src, plain := {"native": lambda f: f})
            name = f"star_{t[:3]}_{exact}"
            with open(f"{tmp}/{name}.py", "w") as f:
                f.write(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n" + src)
            spec = importlib.util.spec_from_file_location(name, f.name)
            sys.modules[name] = m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            for n in NAMES:
                x, y = outcome(plain[n]), outcome(getattr(m, n))
                if x != y and (exact or "native int" not in str(y[0])):      # (without exact, a number that does not fit is an error)
                    bad += 1
                    print(f"FAILED {n} {t} exact={exact}: {str(y)[:200]} instead of {str(x)[:200]}")
print("test_star_order:", "FAILED" if bad else "ok")
sys.exit(bad > 0)
