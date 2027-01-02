# The language

**English** | [繁體中文](zh-TW/language.md)

A compiled function is ordinary Python with type annotations. The same file also runs in plain CPython (`FASTPY_MODE=off`) or PyPy.

Put `@native` on a function or on a class. Functions without it stay ordinary Python, and the two can call each other.

## Types

| Annotation | In compiled code |
|---|---|
| `int` | 64-bit machine integer |
| `float` | 64-bit floating-point number, as in Python |
| `bool` | one byte |
| `str`, `bytes` | Python's own objects |
| `list[int]`, `list[float]`, `list[bool]` | the numbers themselves, one after the other |
| `list[T]` | references, each of them known to be a `T` |
| `dict[K, V]`, `set[T]`, `frozenset[T]` | as in Python, with the same order |
| `tuple[int, float]` | its items in registers, if they are numbers |
| a class with `NamedTuple` | the same |
| `X \| None` | |
| `Callable[[int], int]` | a function as a value |
| a class with `@native` | fixed fields, numbers stored directly |
| `buffer[T]`, `buffer[T, 2]` | memory of somebody else, see [NumPy and buffers](buffers.md) |
| `object` | anything. Python does the work, at Python's speed |

Parameters need an annotation, fields of classes too. Local variables and results usually do not: their types follow from the code.

Narrower numbers (`i32`, `u8`, `u64`, `f32` …) can be imported from `fastpy`.

## Integers

`int` has 64 bits. A result that does not fit raises `OverflowError`; it never wraps around silently. Loops stay fast, because the compiler first tries to prove that the numbers fit, and leaves the check out where it can.

Arithmetic modulo a power of two is written as usual in Python, and needs no check:

```python
from fastpy import native


@native
def step(x: int) -> int:
    return (x * 1103515245 + 12345) & 0x7FFFFFFF


print(step(42))
```

```text
1250496027
```

If you need larger integers, there are three ways:

- exact mode, see below
- `@jit` instead of `@native`: integers as in Python, without a limit, in the whole function
- leave the function to Python

## Exact mode

```python
__fastpy_exact__ = True                    # for all @native functions of this module

from fastpy import native


@native
def power(x: int, n: int) -> int:
    r = 1
    for _ in range(n):
        r *= x
    return r


print(power(3, 30), power(3, 50))
```

```text
205891132094649 717897987691852588770249
```

When a number does not fit, Python goes on from that statement, with the values that the variables have at that moment. Nothing that was done is done twice. As long as everything fits, this costs little: on the 21 official programs exact mode takes 2.5 times the time of C, and the default mode 2.3 times.

An argument of another type than annotated is no error in exact mode either: Python runs the function.

An `int` given where a `float` is annotated stays an `int` in exact mode. Where nobody can tell the difference, as for a factor that only multiplies floats, or a `return 0` that is only added to floats, this costs nothing. Elsewhere Python goes on from there, which is slow if it happens often. Write `0.0` instead of `0`, or allow the difference by name:

```python
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)       # 2 may become 2.0
```

Everything else stays exact. One case is not covered: a `float` field of a `@native` class always holds a `float`. Without exact mode an `int` always becomes a `float` there.

Limits: fields of `@native` classes and items of native lists have 64 bits also in exact mode. `async def` and functions with `buffer` are not compiled.

## Lists and dicts

- `[]`, `[0] * n`, `{}` and comprehensions in compiled functions make native containers.
- An ordinary `list` or `dict` that Python passes in is converted on the way in, and changes are written back. This takes about 10 ns for each item. If an item has the wrong type, Python runs the function instead. In exact mode Python also runs it where it turns out to be faster, because the conversion takes longer than the work (measured for lists and dicts of 512 items or more, in programs with one thread).
- A `list[int]` that a function returns is a native list. It behaves and compares like a list, but `isinstance(x, list)` is `False`. Use `list(x)` where that matters.

## Classes

```python
from fastpy import native


@native
class Body:
    x: float
    v: float

    def __init__(self, x: float, v: float):
        self.x = x
        self.v = v

    def step(self, dt: float) -> None:
        self.x += self.v * dt


@native
def run(bodies: list[Body], steps: int) -> float:
    for _ in range(steps):
        for b in bodies:
            b.step(0.01)
    return sum(b.x for b in bodies)


print(round(run([Body(0.0, 1.0), Body(1.0, 2.0)], 1000), 6))
```

```text
31.0
```

- Only the annotated fields exist, and each has its type. Another type raises `TypeError` when it is assigned.
- Without `__init__` you get one that takes the fields in order.
- Inheritance, `super()`, `staticmethod`, `classmethod`, operators such as `__add__`, and `__del__` work.
- An ordinary list assigned to a field of type `list[int]` is copied. A `RuntimeWarning` tells you.

- A method of an operator may return `NotImplemented`. Then it goes on as in Python: the other side is asked, and after that there is a `TypeError`.

### Dataclasses

Write `@native` above `@dataclass`:

```python
from dataclasses import dataclass

from fastpy import native


@native
@dataclass(frozen=True, order=True)
class Point:
    x: int
    y: float = 0.5


@native
def below(n: int) -> int:
    k = 0
    for i in range(n):
        if Point(i % 7) < Point(3, 1.0):
            k += 1
    return k


print(below(1000), Point(2))
```

```text
572 Point(x=2, y=0.5)
```

What `dataclasses` makes is compiled too: `__init__`, comparisons, `__hash__`, with defaults, `field(default_factory=list)`, `__post_init__`, `frozen`, `order`, `slots` and inheritance. `asdict`, `replace`, `copy` and `pickle` work.

- `@native` has to be the upper one. A dataclass without it stays an ordinary class, and is as slow as in Python.
- Left to Python: making objects with parameters by keyword only, `InitVar`, and `__repr__`.
- `Point.y` on the class is not the default value.
- Objects with an `__eq__` of their own, as dataclasses have, can be keys of a compiled dict and items of a compiled set if `__eq__` and `__hash__` only look at fields, and the program does not change those fields after `__init__`. Python does the other functions.
- `k ** n` of ints is a compiled int while `n` is not negative. In an exact program Python takes over when it is; by default the function is compiled this way only if one can see it (`2 ** len(xs)`, `2 ** (n & 63)`, `i` of a `range`).

### NamedTuple

A class with `NamedTuple` needs no decorator. In compiled code its fields are separate values, like those of a tuple; an object is made only where Python may see it, or a list or dict holds it:

```python
from typing import NamedTuple

from fastpy import native


class Point(NamedTuple):
    x: int
    y: float = 0.5


@native
def total(n: int) -> float:
    s = 0.0
    for i in range(n):
        p = Point(i)
        s += p.x * p.y
    return s


@native
def points(n: int) -> list[Point]:
    return [Point(i, y=i * 0.5) for i in range(n)]


print(total(1000), points(2))
```

```text
249750.0 [Point(x=0, y=0.0), Point(x=1, y=0.5)]
```

- Python runs the methods of the class, also `_replace` and `_asdict`.
- Left to Python: classes with an `__eq__`, `__hash__`, `__getitem__` … of their own, `collections.namedtuple(...)`, and classes of other modules.
- A `Point` and a `tuple[int, float]` are different types, as Python shows them differently. They can be compared.

`defaultdict` in a function is as fast as a dict:

```python
from collections import defaultdict
from fastpy import native

@native
def positions(words: list[str]):
    d: defaultdict[str, list[int]] = defaultdict(list)
    for k, w in enumerate(words): d[w].append(k)
    return d

print(positions(["a", "b", "a"]))
```

```text
defaultdict(<class 'list'>, {'a': [0, 2], 'b': [1]})
```

- The function may use `d[k]`, `in`, `len`, loops, and the methods of a dict, and may return `d`. The factory is `int`, `float`, `str`, `bool`, `list`, `set`, `dict`, `tuple` or a `lambda` with a constant.
- Left to Python: a `defaultdict` that is a parameter or is given to another function, kept in an object, or used by an inner function.

`deque` in a function is fast as a queue or a stack:

```python
from collections import deque
from fastpy import native

@native
def steps(n: int) -> int:
    seen = [[False] * n for _ in range(n)]
    q: deque[tuple[int, int, int]] = deque([(0, 0, 0)])
    d = 0
    while q:
        x, y, d = q.popleft()
        for a, b in ((x + 1, y), (x, y + 1)):
            if a < n and b < n and not seen[a][b]:
                seen[a][b] = True
                q.append((a, b, d + 1))
    return d

print(steps(50))
```

```text
98
```

- `append`, `extend`, `popleft`, `pop`, `clear`, `len`, `in`, loops, and `while q:`. Write `x = q.popleft()` as a statement of its own.
- Left to Python: `maxlen`, `appendleft`, `rotate`, `q[i]`, and a `deque` that leaves the function.

`Counter` is treated like `defaultdict(int)`:

- `c[k] += n`, `c[k]`, the methods of a dict, `most_common`, `total`, `elements`, and `Counter(x for ...)`.
- Left to Python: `Counter(xs)` with a variable, `update`, and arithmetic with counters.

## Syntax

Compiled:

- `for`, `while`, `if`, `match`, `with`, `try` / `except` / `finally`, `raise … from`, `assert`, `del`, `:=`, `global`, `nonlocal`
- list, set, dict and generator comprehensions, slices, unpacking, chained comparisons
- all kinds of parameters, default values, `*args`, `**kwargs`, `f(*xs, **d)`
- generators: `yield`, `yield from`, `send`
- nested functions, `lambda`, closures, `import` inside a function
- `sorted`, `min`, `max` and `xs.sort` with `key=`: a `lambda` with one parameter, a function of the module, `len`, `str`, `abs` … or `d.get` is compiled where it stands
- f-strings, and the methods of `str`, `list`, `dict`, `set`
- `math`, `time`, `random`
- `heapq`: `heappush`, `heappop`, `heapify`, `heappushpop`, `heapreplace`, and the same with `_max`

Left to Python, with the same answer: `async` generators and comprehensions, `except*`, t-strings, `@native` on a closure. Set `FASTPY_VERBOSE=1` to see which functions these are.

Some syntax is compiled, but hardly faster than in CPython, because the values have to be Python objects: `*args`, calling closures that are passed around, `send`, and a `key=` of another kind: `itemgetter(1)`, a `lambda` with defaults, a function that is an argument, or, in `xs.sort(key=…)`, one that uses other lists. A function that returns what `sorted(…, key=…)` gives should say so (`-> list[str]`); without that the sorting is left to Python.

## Where the types come from

If you do not want to write annotations, let the tool propose them. It prints the program with types added:

```bash
python -m fastpy.core.infer script.py
```

Types can also be in a separate stub file, so that a package can be compiled without touching it, see [Ways to run a program](running-programs.md#types-in-a-separate-file).
