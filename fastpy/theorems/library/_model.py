"""Every piece of Python that model.lean and to_lean.py give a meaning, in small functions: Lean computes them with that meaning, and Python itself does.
Whoever adds something to the model adds a function here.  Two pieces that can both raise an exception need functions of their own: one would hide the other."""


def bits(a: int, b: int) -> int:
    return (a & b) * 3 + (a | b)


def divide(a: int, b: int) -> int:
    return a // b


def rest(a: int, b: int) -> int:
    return a % b


def divide_small(a: int, b: int) -> int:
    return a // (b % 7 - 3)


def rest_small(a: int, b: int) -> int:
    return a % (b % 7 - 3)


def shift_left(a: int, b: int) -> int:
    return a << (b % 70 - 9)


def shift_right(a: int, b: int) -> int:
    return a >> (b % 60 - 9)


def negative(a: int, b: int) -> int:
    return -a - -b


def compared(a: int, b: int) -> int:
    n = 0
    if a < b:
        n += 1
    if a <= b:
        n += 2
    if a > b:
        n += 4
    if a >= b:
        n += 8
    if a == b:
        n += 16
    if a != b:
        n += 32
    return n


def chain(a: int, b: int, c: int) -> bool:
    return a < b <= c or c < b < a


def logic(p: bool, q: bool, a: int) -> bool:
    return not p and (q or a > 3) or p == q and True


def item(xs: Items[int], k: int) -> int:
    return xs[k % 12 - 6]


def first_and_last(xs: Items[int]) -> int:
    return xs[0] * 7 + xs[-1]


def item_of_bools(xs: Items[bool], k: int) -> bool:
    return xs[k % 9 - 4]


def size(xs: Items[int]) -> int:
    return len(xs) * 100 + len(set(xs)) * 10 + len(list(xs))


def size_of_numbers(xs: Items[Num]) -> int:
    return len(list(xs))


def in_order(xs: Items[int], k: int) -> int:
    return sorted(xs)[k % 12 - 6]


def every_item_in_order(xs: Items[int]) -> int:
    s = 0
    for x in sorted(list(xs)):
        s = s * 3 + x
    return s


def smallest(xs: Items[int]) -> int:
    return min(xs)


def greatest(xs: Items[int]) -> int:
    return max(xs)


def smallest_of_a_set(xs: Items[int]) -> int:
    return min(set(xs))


def greatest_of_a_set(xs: Items[int]) -> int:
    return max(set(xs))


def total(xs: Items[Num]) -> Num:
    return sum(xs)


def total_of_a_list(xs: Items[Num]) -> Num:
    return sum(list(xs))


def total_of_a_set(xs: Items[int]) -> int:
    return sum(set(xs))


def numbers(n: int) -> int:
    s = 5
    for i in range(n % 20 - 4):
        s = s * 3 + i
    return s


def size_of_range(n: int) -> int:
    return len(range(n % 20 - 4)) * 1000 + sum(range(n % 20 - 4))


def is_in(a: int, xs: Items[int]) -> bool:
    return a % 5 in xs


def is_in_a_set(a: int, xs: Items[int]) -> bool:
    return a in set(xs)


def is_in_a_range(a: int, n: int) -> bool:
    return a in range(n % 20 - 4)


def some(xs: Items[bool]) -> bool:
    return any(xs)


def each(xs: Items[bool]) -> bool:
    return all(xs)


def some_or_each(xs: Items[bool], ys: Items[bool]) -> int:
    n = 0
    if any(xs) and not all(ys):
        n = 1
    elif any(list(ys)):
        n = 2
    else:
        n = 3
    return n


def leaves(xs: Items[int], k: int) -> int:
    n = 0
    for x in xs:
        if x == k:
            break
        if x < -50:
            return -1
        if x > 1000:
            raise GiveUp
        n = n + 1
    return n


def inside(xs: Items[int], ys: Items[int]) -> int:
    n = 0
    for x in xs:
        m = 0
        for y in ys:
            if y == x:
                break
            m += 1
        n = n * 2 + m
    return n


def constants(a: int) -> bool:
    if a < 0:
        return False
    return True


def power(a: int, b: int) -> int:
    return (a % 41 - 20) ** (b % 12 - 3)


def numbers_from(a: int, b: int) -> int:
    s = 5
    for i in range(a, a + b % 20 - 4):
        s = s * 3 + i
    return s


def size_of_range_from(a: int, b: int) -> int:
    return len(range(a, a + b % 20 - 4)) * 1000 + sum(range(a, a + b % 20 - 4))


def is_in_a_range_from(a: int, b: int, n: int) -> bool:
    return b + n % 9 - 3 in range(b, b + a % 20 - 4)


def size_of_anything(xs: Items[Any]) -> int:
    return len(xs) * 10 + len(list(xs))


def one_of_anything(xs: Items[Any], k: int) -> Any:
    return xs[k % 9 - 4]


def first_of_anything(xs: Items[Any]) -> Any:
    for x in xs:
        return x
    raise GiveUp


def smallest_number(xs: Items[Num]) -> Num:
    return min(xs)


def greatest_number(xs: Items[Num]) -> Num:
    return max(xs)


def is_key_in(x: Key, xs: Items[Key]) -> bool:
    return x in xs


def place_of_key(x: Key, xs: Items[Key]) -> int:
    n = 0
    for y in xs:
        if x == y:
            break
        if not x != y:
            n = n + 1000
        n = n + 1
    return n
