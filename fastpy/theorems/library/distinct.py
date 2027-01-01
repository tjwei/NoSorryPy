"""How many different numbers: near the first one, a bit for each is enough."""


def before(xs: Items[int]) -> int:
    return len(set(xs))


def after(xs: Items[int]) -> int:
    first = 0
    seen = 0
    n = 0
    for x in xs:
        if n == 0:
            first = x - 31
        d = x - first
        if d < 0 or d > 61:
            raise GiveUp
        bit = 1 << d
        if seen & bit == 0:
            seen = seen | bit
            n = n + 1
    return n
