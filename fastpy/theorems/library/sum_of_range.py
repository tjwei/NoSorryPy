"""0 + 1 + ... + (n - 1)"""


def before(n: int) -> int:
    return sum(range(n))


def after(n: int) -> int:
    if n <= 0:
        return 0
    if n % 2 == 0:
        return n // 2 * (n - 1)
    return (n - 1) // 2 * n
