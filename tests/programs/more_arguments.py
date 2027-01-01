__fastpy_exact__ = True
from fastpy import native
@native
class Surface:
    colour: object
    a: float
    k: object
    def __init__(self, **kwargs) -> None:
        self.colour = kwargs.get("colour", (1, 1, 1))
        self.a = kwargs.get("a", 0.2)
        self.k = kwargs.get("k", 1)
    def info(self, *names, sep: str = ",") -> str:
        out = sep.join(names)
        return out + str(len(names)) + str(self.k)
@native
class Board(Surface):
    size: object
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.size = kwargs.get("size", 3)
@native
class Other(Surface):
    def __init__(self, k: int, **kw) -> None:
        Surface.__init__(self, k=k * 2, **kw)
class Py(Board):
    def info(self, *names, sep=";"): return "py" + sep.join(names)
@native
def total(first: int, *rest, scale: int = 1, **more) -> object:
    s = first
    for x in rest: s += x
    for k, v in more.items(): s += v * len(k)
    return s * scale, len(rest), sorted(more), "z" in more
@native
def change(**kw) -> object:
    kw["new"] = len(kw)
    return kw
@native
def callers(n: int, xs: list[object], d: dict[str, object], b: Surface, log: list[object]) -> object:
    log.append(total(n))
    log.append(total(n, 1, 2.5, scale=2, z=n, yy=3))
    log.append(total(n, *xs, **d))
    log.append(total(1, 2, scale=n))
    log.append(change(a=n, b=[n]))
    log.append(change(**d))
    log.append(b.info("x", "y") + b.info(sep="-") + b.info("q", sep="+"))
    s = Board(a=1.0, size=n, k=4)
    log.append([s.size, s.a, s.k, s.colour])
    t = Surface(colour="red")
    log.append([t.colour, t.a, t.k])
    log.append(n * n * n)
    log.append([Other(n, a=2.5).k, Other(k=3).a, Board().size])
    return total(n * n, first2=1)
@native
def order(log: list[object]) -> object:
    def_ = log
    return total(note(def_, 1), note(def_, 2), z=note(def_, 3), y=note(def_, 4), scale=2)
@native
def note(log: list[object], x: int) -> int:
    log.append(x)
    return x
def show(f, *a, **k):
    log = []
    try: r = f(*a, log, **k)
    except Exception as e: r = type(e).__name__
    print(f.__name__, repr(r), log)
for n in (0, 3, 2**32, 2**62): show(callers, n, [1, 2], {"q": 5}, Board(size=n, k=n))
show(callers, 2, [], {}, Py())
show(callers, 2, ["a"], {}, Surface())
show(callers, 2, [], {"first": 1}, Surface())
show(callers, 2, [], {"scale": 3}, Surface())
show(order)
def tries(f):
    try: r = f()
    except Exception as e: r = type(e).__name__, str(e)[:60]
    print(repr(r))
for f in (lambda: total(), lambda: total(1, 2, 3), lambda: total(first=2, a=1), lambda: total(1, scale=2**63, a=2**63), lambda: total(1, 2**64), lambda: change(kw=1, self=2), lambda: change(1),
          lambda: Surface(1), lambda: Surface(k=5).k, lambda: Board(size=4, colour=0).colour, lambda: Other(1, 2), lambda: Other(1, k=2), lambda: Surface().info(1),
          lambda: Surface().info("1", sep=2), lambda: Py(k=2).info("a", "b")): tries(f)


@native
def backwards(xs: object) -> object:
    out: object = []
    for x in reversed(xs):
        out.append(x)
    for k, x in enumerate(reversed(xs)):
        out.append((k, x))
    return out


for xs in ([1, 2, 3], "abc", (1, 2.5), {"a": 1, "b": 2}, range(4), {1}, 5):
    try:
        print(backwards(xs))
    except TypeError as e:
        print(e)
