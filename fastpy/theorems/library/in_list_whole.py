"""Is x one of the items?  All of them are computed, since one may raise an exception, but nobody needs the list."""


def before(x: Key, xs: Items[Key]) -> bool:
    return x in list(xs)


def after(x: Key, xs: Items[Key]) -> bool:
    found = False
    for y in xs:
        if y == x:
            found = True
    return found
