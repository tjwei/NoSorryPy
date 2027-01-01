"""Generators that pass on the items of others: yield from, and what others do with the inner ones meanwhile"""
__fastpy_exact__ = True
from collections.abc import Iterator
from fastpy import native


@native
class Tree:
    left: object
    value: int
    right: object

    def __init__(self, left: object, value: int, right: object) -> None:
        self.left = left
        self.value = value
        self.right = right

    def __iter__(self) -> Iterator[int]:
        if self.left:
            yield from self.left
        yield self.value
        if self.right:
            yield from self.right


@native
def tree(lo: int, hi: int) -> Tree | None:
    if lo >= hi:
        return None
    m = (lo + hi) // 2
    return Tree(tree(lo, m), m, tree(m + 1, hi))


@native
def pass_on(g: object) -> Iterator[int]:
    try:
        yield from g
    except ValueError as e:
        print("caught", e)
        yield -1
    finally:
        print("done")


@native
def count(n: int) -> Iterator[int]:
    try:
        for i in range(n):
            yield i
    finally:
        print("count ends")


@native
def fails(n: int) -> Iterator[int]:
    yield n
    raise ValueError(f"at {n}")


def show(f):
    try:
        print(f())
    except BaseException as e:
        print(type(e).__name__, e)


t = tree(0, 100)
print(list(t), sum(t), list(tree(0, 1)), list(zip(t, t))[:3])
print(list(pass_on(pass_on(count(3)))))
# the inner one is used by somebody else, between two items
a = count(6)
b = pass_on(pass_on(a))
print(next(b), next(a), next(b), next(a), list(b), list(a))
# closed or finished from outside
a = count(6)
b = pass_on(pass_on(a))
print(next(b))
a.close()
show(lambda: next(b))
show(lambda: next(b))
a = count(6)
b = pass_on(pass_on(a))
print(next(b))
b.close()
show(lambda: next(a))
# throw goes to the innermost
a = count(6)
b = pass_on(pass_on(a))
print(next(b))
show(lambda: b.throw(ValueError("thrown")))
print(list(b), list(a))
a = count(6)
b = pass_on(pass_on(a))
print(next(b))
show(lambda: b.throw(KeyError("thrown")))
show(lambda: next(b))
# errors in the innermost
print(list(pass_on(pass_on(fails(7)))))


# an item that asks the chain again
class Loop:
    def __iter__(self):
        return self

    def __next__(self):
        show(lambda: next(outer))
        raise StopIteration


outer = pass_on(pass_on(Loop()))
print(list(outer))
me = []


def again():
    yield 1
    show(lambda: next(me[0]))
    yield 2


me.append(pass_on(pass_on(again())))
print(list(me[0]))
# thrown away in the middle
b = pass_on(pass_on(count(5)))
print(next(b))
del b
# deep, and too deep
deep = None
for i in range(150):
    deep = Tree(deep, i, None)
print(sum(deep), list(deep)[:3])
x = Tree(None, 1, None)
x.left = x
try:
    next(iter(x))
except RecursionError:                  # (the text depends on who notices it)
    print("RecursionError")
# changed on the way
t = tree(0, 7)
got = []
for v in t:
    got.append(v)
    if v == 2:
        t.right = Tree(None, 77, None)
print(got)


# compiled code makes the generator of a Tree itself, unless __iter__ is another one
@native
def add(t: Tree) -> int:
    s = 0
    for v in t:
        s = s * 3 + v
    return s


@native
def inner(t: Tree) -> Iterator[int]:
    yield 100
    yield from t
    yield 200


class Twice(Tree):
    def __iter__(self):
        return iter([self.value, self.value])


t = tree(0, 5)
show(lambda: (add(t), list(inner(t))))
u = Twice(t, 9, t)
show(lambda: (add(u), list(inner(u)), list(Tree(u, 1, u))))
g = inner(t)
print(next(g), next(g))
old = Tree.__iter__
Tree.__iter__ = lambda self: iter("ab")
show(lambda: list(inner(t)))
show(lambda: add(t))
Tree.__iter__ = lambda self: 5
show(lambda: list(inner(t)))
Tree.__iter__ = old
print(list(g))
show(lambda: (add(t), list(inner(t))))
