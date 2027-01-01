__fastpy_exact__ = True
from fastpy import native

@native
def twice(x: int) -> int:
    if x == 13:
        raise ValueError("13")
    return x * 2

@native
def f(l: list[int], w: list[str]) -> tuple[str, list[str], int, int, bool, list[int], set[int]]:
    return "".join(map(str, l)), list(map(str, l)), sum(map(int, w)), max(map(abs, l)), all(map(bool, l)), sorted(map(twice, l)), set(map(len, w))

@native
def g(l: list[int]) -> int:
    return sum(map(twice, l))

for l in [1, 2, 3], [0, -7, 5, 100], [2**40, 3], [2**62, 2**62], [1, 13, 2], []:
    for h in lambda l: f(l, ["1", "22"]), g:
        try:
            print(h(l))
        except (ValueError, OverflowError) as e:
            print(type(e).__name__, e)
