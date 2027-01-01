"""Is x one of the items?  The search can stop when it is found."""


def before(x: int, xs: Items[int]) -> bool:
    return x in list(xs)


def after(x: int, xs: Items[int]) -> bool:
    found = False
    for y in xs:
        if y == x:
            found = True
            break
    return found
