"""Is there no item?  The first one says it."""


def before(xs: Items[Any]) -> bool:
    return len(list(xs)) == 0


def after(xs: Items[Any]) -> bool:
    for x in xs:
        return False
    return True
