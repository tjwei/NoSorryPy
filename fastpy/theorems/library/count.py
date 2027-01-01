"""How many items there are, without a list of them."""


def before(xs: Items[Num]) -> int:
    return len(list(xs))


def after(xs: Items[Num]) -> int:
    n = 0
    for x in xs:
        n = n + 1
    return n
