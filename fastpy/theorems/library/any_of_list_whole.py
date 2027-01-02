"""All the items are computed, since one may raise an exception, but nobody needs the list."""


def before(xs: Items[bool]) -> bool:
    return any(list(xs))


def after(xs: Items[bool]) -> bool:
    r = False
    for x in xs:
        if x:
            r = True
    return r
