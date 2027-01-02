"""Is x one of 0, 1, ..., n - 1?"""


def before(x: int, n: int) -> bool:
    return x in range(n)


def after(x: int, n: int) -> bool:
    return 0 <= x < n
