"""Nobody needs the list."""


def before(xs: Items[bool]) -> bool:
    return all(list(xs))


def after(xs: Items[bool]) -> bool:
    return all(xs)
