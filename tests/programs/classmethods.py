__fastpy_exact__ = True
from fastpy import native
@native
class Level:
    n: object
    name: str
    TOP = 9
    def __init__(self, n: object, name: str) -> None: self.n = n; self.name = name
    @classmethod
    def higher(cls, a: Level, b: Level) -> object: return a.n > b.n
    @classmethod
    def best(cls, a: Level, b: Level) -> Level:
        if cls.higher(a, b): return a
        return b
    @classmethod
    def make(cls, n: int) -> Level: return cls(n * cls.TOP, "made")
    @classmethod
    def plain(cls, a: int, b: int = 3, *, c: int = 4) -> int: return a * b + c
    @classmethod
    def who(cls) -> object: return cls.__name__
@native
class Sub(Level):
    @classmethod
    def higher(cls, a: Level, b: Level) -> object: return a.n < b.n
class Py(Level):
    TOP = 5
@native
def use(a: Level, b: Level, s: Sub, k: int, log: list[object]) -> object:
    log.append(Level.best(a, b).n)
    log.append(Sub.best(a, b).n)
    log.append(a.best(a, b).n)
    log.append(s.best(a, b).n)
    m = Level.make(k)
    log.append([m.n, m.name, Level.plain(k), Level.plain(k, 2), Level.plain(k, c=1), s.plain(k, b=k), Sub.plain(1)])
    log.append([Level.who(), Sub.who(), a.who(), s.who(), type(Sub.make(2)).__name__, type(a.make(1)).__name__])
    return m
def show(f, *a):
    log = []
    try: r = f(*a, log)
    except Exception as e: r = type(e).__name__
    print(repr(getattr(r, "n", r)), log)
A, B = Level(3, "a"), Level(4, "b")
for k in (0, 5, 2**33, 2**60, 2**62): show(use, A, B, Sub(1, "s"), k)
show(use, Py(8, "p"), B, Sub(1, "s"), 2)
for c in (Level, Sub, Py, A, Py(1, "x")):
    print(c.best(A, B).n, c.higher(A, B), type(c.make(2)).__name__, c.make(2).n, c.who(), c.plain(2, c=2))
print(Level.plain.__name__, Level.make(2**70).n if False else "", Level.__dict__["make"].__class__.__name__)
def other(cls, a, b): return a
Level.best = classmethod(other)
show(use, A, B, Sub(1, "s"), 1)
