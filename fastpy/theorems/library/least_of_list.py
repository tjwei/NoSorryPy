"""Nobody needs the list."""


def before(xs: Items[Num]) -> Num:
    return min(list(xs))


def after(xs: Items[Num]) -> Num:
    return min(xs)
