"""The last of the sorted items is the greatest one."""


def before(xs: Items[int]) -> int:
    return sorted(xs)[-1]


def after(xs: Items[int]) -> int:
    return max(xs)
