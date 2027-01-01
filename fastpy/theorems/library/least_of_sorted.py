"""The first of the sorted items is the least one."""


def before(xs: Items[int]) -> int:
    return sorted(xs)[0]


def after(xs: Items[int]) -> int:
    return min(xs)
