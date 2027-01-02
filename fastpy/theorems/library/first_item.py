"""The first item: nobody needs the others."""


def before(xs: Items[Any]) -> Any:
    return list(xs)[0]


def after(xs: Items[Any]) -> Any:
    for x in xs:
        return x
    raise GiveUp
