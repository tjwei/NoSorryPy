"""Is x one of the items?  The search can stop when it is found."""


def before(x: Key, xs: Items[Key]) -> bool:
    return x in list(xs)


def after(x: Key, xs: Items[Key]) -> bool:
    found = False
    for y in xs:
        if y == x:
            found = True
            break
    return found
