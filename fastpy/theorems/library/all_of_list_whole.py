"""All the items are computed, since one may raise an exception, but nobody needs the list."""


def before(xs: Items[bool]) -> bool:
    return all(list(xs))


def after(xs: Items[bool]) -> bool:
    r = True
    for x in xs:
        if not x:
            r = False
    return r
