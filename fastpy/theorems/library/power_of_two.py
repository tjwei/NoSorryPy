"""2 ** n is one bit."""


def before(n: int) -> int:
    return 2 ** n


def after(n: int) -> int:
    return 1 << n
