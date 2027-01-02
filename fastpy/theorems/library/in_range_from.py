"""Is x one of a, a + 1, ..., b - 1?"""


def before(x: int, a: int, b: int) -> bool:
    return x in range(a, b)


def after(x: int, a: int, b: int) -> bool:
    return a <= x < b
