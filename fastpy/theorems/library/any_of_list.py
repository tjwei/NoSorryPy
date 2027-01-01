"""Nobody needs the list."""


def before(xs: Items[bool]) -> bool:
    return any(list(xs))


def after(xs: Items[bool]) -> bool:
    return any(xs)
