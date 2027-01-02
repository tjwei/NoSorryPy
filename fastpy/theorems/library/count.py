"""How many items there are, without a list of them."""


def before(xs: Items[Any]) -> int:
    return len(list(xs))


def after(xs: Items[Any]) -> int:
    n = 0
    for x in xs:
        n = n + 1
    return n
