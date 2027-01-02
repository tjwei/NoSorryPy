"""Nobody needs the list."""


def before(xs: Items[Num]) -> Num:
    return max(list(xs))


def after(xs: Items[Num]) -> Num:
    return max(xs)
