__fastpy_exact__ = True
from fastpy import native
import sys
@native
class T:
    d: object
    v: list[int]
    def __init__(self, d: object) -> None: self.d = d; self.v = [1, 2, 3]
    def __getitem__(self, i: int) -> int:
        if isinstance(i, tuple): return self.v[i[0]] + i[1]
        else: return self.v[i]
@native
def f(x: float, y: str, z: list[int], w: tuple[int, int], b: bool) -> str:
    r = ""
    if isinstance(x, int): r += x.nothing()
    elif isinstance(x, (float, str)): r += "f"
    if not isinstance(y, str): y.foo = 3
    if isinstance(z, list): r += "l"
    if isinstance(w, tuple): r += "t"
    if isinstance(b, int): r += "b"
    if isinstance(b, float): return 5
    return r
@native
def g(t: T, k: int) -> int: return t[k] + t[-1]
t = T(3)
print(f(1.5, "a", [1], (1, 2), True), g(t, 1), t[0])
try: print(t[(1, 2)])
except TypeError as e: print("TypeError")
for x in (1, "a", None, [1], 2.5, t, 7): t.d = x; print(t.d if x is not t else "self")
t.d = None
