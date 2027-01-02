# Threads

**English** | [繁體中文](zh-TW/threads.md)

> New and experimental: tested on one x86-64 machine with up to 8 threads. Switch it off with `FASTPY_FREE=off`.

CPython lets only one thread run at a time, because it cannot know what a piece of code touches. NoSorryPy looks: **if it can prove that a function is thread-safe, the function runs without the GIL.** Otherwise it keeps the GIL, and nothing changes. You write nothing for it.

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native


@native
def count_words(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for word in text.lower().split():
        found[word] = found.get(word, 0) + 1
    return found


with ThreadPoolExecutor(8) as pool:
    for result in pool.map(count_words, ["to be or not to be"] * 2):
        print(result)
```

```text
{'to': 2, 'be': 2, 'or': 1, 'not': 1}
{'to': 2, 'be': 2, 'or': 1, 'not': 1}
```

![Speed-up from 1 thread to 8 for seven programs](images/threads.svg)

## Is my function thread-safe?

Ask:

```bash
python -m fastpy.core check prog.py --mode thread_safe
```

```text
prog.py:16:1: error[not-proved]: clip: thread_safe is not proved: it changes 'xs', or something in it, which it gets from outside, where another thread may use it as well
prog.py: count: thread_safe is proved
```

Or insist on it in the program. Without a proof, the first call raises `NotProved`:

```python
from fastpy import native


@native(thread_safe=True)
def count(xs: list[int], limit: int) -> int:
    n = 0
    for x in xs:
        if x < limit:
            n += 1
    return n


print(count([1, 5, 9], 6))
```

```text
2
```

## What a function may do

| | Allowed |
|---|---|
| Take | numbers, `str`, `bytes`, `buffer`, and `list`, `dict`, `set`, `frozenset`, `tuple` and `@native` objects made of these (or `None`), **if it only reads them** |
| Make and change | its own `list`, `dict`, `set` (with operators such as `\|` and `&`, `update`, `pop` and the rest), `frozenset`, `tuple`, `str`, `bytes` and `@native` objects; sort them, assign to slices, format with f-strings or `%` |
| Call | other `@native` functions that keep to the same rules, also itself |
| Return | numbers, `str`, `bytes`, and what it has made itself; also several of them, `return total, names` |

Not yet, so that the GIL stays: changing an argument, variables of the module, `bytearray`, a `key=` that is not compiled (see [the language](language.md)), `%` with a format that is not a constant, encodings other than UTF-8, functions without types.

**Another thread may change the argument meanwhile.** The function still sees it as it was at one moment: it works on a copy, which is made before the GIL is released.

If something goes wrong on the way (an exception, a number that does not fit), the call is done again from the start with the GIL, and raises what it should. Nobody can notice, because nothing had left the function yet.

## When does it pay off?

The compiler releases the GIL only if there are other threads, the function has a loop or recursion, and took more than 0.1 ms on average lately.

Little or no gain:

- **A long list that is read once.** Copying and converting it needs the GIL. A NumPy array with `buffer` does not have to be converted.
- **Many small objects in the result.** Python has to make them, one thread after the other. In this case the function soon stops releasing the GIL.

With only one thread at work, releasing the GIL can cost 10 to 25%.

## Parallel loops

One loop can be shared among the cores, without threads of your own:

```python
from fastpy import native


@native(parallel=True)
def collatz(n: int) -> int:
    total = 0
    for i in range(1, n):
        x = i
        while x != 1:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            total += 1
    return total


print(collatz(100_000))
```

```text
10753712
```

For two million, this takes 306 ms with one core and 78 ms with four.

The compiler proves that no round touches what another one uses. If it finds no proof, it says why, for example for `xs[i] = xs[i - 1]`. The answer, the exceptions and the state after an exception are the same as without `parallel`.

- Possible: `range` loops with step 1, lists, arrays, buffers, nested loops, calls of other native functions, sums of integers.
- Not possible: sums of floats (the order would change the result slightly), new objects, changing the length of a list, fields of objects, `print`, `break`.
- `FASTPY_THREADS=4` sets the number of threads. `FASTPY_PARALLEL=1` does this to all loops for which there is a proof, without changing the program.

## Behind it

The conditions, and the theorem that they are sufficient, are in [`threads.lean`](../fastpy/theorems/library/threads.lean). A plain explanation, all measurements and the tests are in the [design notes](../design/en/threads.md).
