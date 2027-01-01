__fastpy_exact__ = True
from fastpy import native
@native
class Grid:
    w: int
    data: list[float]
    def __init__(self, w: int) -> None:
        self.w = w
        self.data = [0.0] * w
    def __getitem__(self, k: int) -> float: return self.data[k]
    def __setitem__(self, k: int, v: float) -> None: self.data[k] = v
    def size(self) -> int: return len(self.data)
@native
class Rows(Grid):
    data: list[list[float]]
    extra: int
    def __init__(self, w: int) -> None:
        self.w = w
        self.extra = 7
        self.data = [[float(i * j) for i in range(w)] for j in range(w)]
    def __getitem__(self, k: tuple[int, int]) -> float: return self.data[k[1]][k[0]]
    def __setitem__(self, k: tuple[int, int], v: float) -> None: self.data[k[1]][k[0]] = v
@native
class Named(Rows):
    name: str
    def __init__(self, w: int) -> None:
        super().__init__(w)
        self.name = "n"
@native
def fill(g: Grid, n: int) -> float:
    s = 0.0
    for i in range(n):
        g[i] = i * 0.5
        s += g[i]
    return s
@native
def trace(g: Rows, n: int) -> float:
    s = 0.0
    for i in range(n):
        g[i, i] = g[i, i] + 1.0
        s += g[i, i]
    return s
@native
def peek(g: Grid) -> object: return g.w, g.size(), g.data[0]
@native
def put(g: Grid, xs: list[float]) -> object:
    g.data = xs
    return g.size()
@native
def first(g: Grid) -> float: return g.data[0]
def show(f, *a):
    try: r = f(*a)
    except Exception as e: r = type(e).__name__
    print(f.__name__, type(a[0]).__name__, repr(r))
for c in (Grid, Rows, Named):
    show(fill, c(4), 4); show(fill, c(4), 5); show(peek, c(2)); show(first, c(2))
    show(trace, c(3), 3)
    if c is Grid: show(put, c(3), [1.0])
r = Named(3); r.data[1][1] = 9.0; print(r.extra, r.name, r.w, r.data, r.size(), trace(r, 2))
