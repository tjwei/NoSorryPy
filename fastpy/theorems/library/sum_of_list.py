"""Nobody needs the list."""


def before(xs: Items[Num]) -> Num:
    return sum(list(xs))


def after(xs: Items[Num]) -> Num:
    return sum(xs)
