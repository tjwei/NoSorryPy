__fastpy_exact__ = True
from fastpy import native
import sys
@native
def f(xs: list[int], k: int) -> str:
    out = ""
    try: out += str(xs[k])
    except IndexError as e: out += repr(e)
    try: out += str(10 // k)
    except ZeroDivisionError as e:
        out += str(e)
        k = 2**62 + k
        k *= 5
        out += type(e).__name__ + str(k)
    print(*xs, max(*xs, k), sep="-")
    return out
for k in (0, 1, 9, -2): print(f([1, 2, 3], k))
