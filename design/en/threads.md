# Thread safety: when the GIL can be released

*Translation of the [original in Traditional Chinese](../zh-TW/threads.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

> **Experimental, very new, limited testing**: tested only on one x86-64 machine with at most 8 threads, without thread checking tools, and without tests of long-running or large programs. See the [scope of testing](status.md). If you do not want it, set `FASTPY_FREE=off`.

CPython does not know what a piece of code will touch, so by default everything is locked. Our approach: **release the GIL for functions that can be proved safe, and keep the lock where it cannot be proved**. Insufficient judgement only means less speed gained; it never computes wrong results.

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native

@native                                   # decided automatically; written as @native(thread_safe=True), it reports an error if it cannot be proved
def primes(n: int) -> int:
    s = [True] * (n + 1)
    c = 0
    for i in range(2, n + 1):
        if s[i]:
            c += 1
            for j in range(i * i, n + 1, i):
                s[j] = False
    return c

with ThreadPoolExecutor(8) as ex:
    print(list(ex.map(primes, [3_000_000] * 8)))
```

The same 8 pieces of work, changing only the number of threads (2027-01-01, with other tests running at the same time, so the values are rough):

| Program | 1 | 2 | 4 | 8 | Times as fast with 8 | Without releasing the GIL |
|---|--:|--:|--:|--:|--:|--:|
| Sieve (`list[bool]`) | 37 ms | 19 | 10 | 6 | 6.1 | 1.0 |
| Matrix (`list` of `list`) | 30 ms | 21 | 15 | 11 | 2.7 | 0.7 |
| Objects whose fields hold a `list` | 248 ms | 119 | 65 | 33 | 7.6 | 0.9 |
| Eight-queens style recursion | 46 ms | 25 | 13 | 7 | 6.7 | 1.0 |

Functions that receive data (same day, measured while the machine was idle; 8 pieces of work, milliseconds):

| Program | 1 | 2 | 4 | 8 | Times as fast with 8 | Without releasing the GIL (8) |
|---|--:|--:|--:|--:|--:|--:|
| Closest pair of points, NumPy two-dimensional array 1500×8 | 16.5 | 9.2 | 4.6 | 2.4 | 6.9 | 18.3 |
| Longest common subsequence, two `list`s of 3000 items | 27.5 | 16.2 | 10.4 | 6.4 | 4.3 | 31.6 |
| Summing only once, a `list` of 2 million items | 206 | 215 | 205 | 201 | 1.0 | 210 |
| Collatz conjecture, `dict[int, int]` storing 200 thousand items | 123 | 65 | 40 | 23 | 5.3 | 133 |
| Game of Life, `tuple` keys of `set` and `dict` | 178 | 91 | 53 | 36 | 5.0 | 167 |

Text processing (same day, measured while the machine was idle; 8 pieces of work, milliseconds):

| Program | 1 | 2 | 4 | 8 | Times as fast with 8 | Without releasing the GIL (8) | Standard CPython (8) |
|---|--:|--:|--:|--:|--:|--:|--:|
| Word count, 200 thousand words, returns `dict[str, int]` | 141 | 76 | 43 | 24 | 5.9 | 113 | 164 |
| Edit distance, two strings of 3000 characters | 65 | 35 | 20 | 11 | 6.2 | 61 | 5,485 |
| Lay out a 100 thousand line table with f-strings and then `join` | 223 | 113 | 61 | 34 | 6.5 | 270 | 332 |
| Split 30 thousand lines of numbers and sum, returns `list[int]` | 83 | 42 | 25 | 14 | 5.8 | 69 | 106 |

`bytes`, `%`, sorting tuples, several results (2027-01-02, measured while the machine was idle; milliseconds per call, 16 calls):

| Program | 1 | 2 | 4 | 8 | Times as fast with 8 | Without releasing the GIL | Standard CPython |
|---|--:|--:|--:|--:|--:|--:|--:|
| Log of a server in `bytes`, returns `tuple[int, dict, list[tuple]]` | 12.9 | 6.8 | 3.4 | 1.9 | 6.7 | 19 | 27 |
| 150 thousand lines with `"%6d %-8s %10.3f"` | 12.7 | 6.5 | 3.4 | 2.0 | 6.5 | 28 | 30 |
| CRC-32 of `bytes`, bit by bit | 1.6 | 0.8 | 0.4 | 0.24 | 6.7 | 1.6 | 115 |
| Sort 200 thousand `(float, int)` | 21 | 14 | 8.6 | 4.8 | 4.4 | 32 | 96 |
| The 20 most frequent of 60 thousand words, `sorted(…, key=lambda …)` | 12 | 6.2 | 3.3 | 1.9 | 6.5 | 12 | 22 |

The first version of `%` and of sorting tuples also became 4 to 6 times as fast with 8 threads, but with one thread took 58 and 127 ms: slower than with the GIL. Comparing 1 with 8 threads does not show that; the column without releasing does. Now `%` writes straight into one buffer, and works out the digits of `%.3f` exactly with 128-bit integers; sorting keeps the first item of each tuple next to it as a number.

Later the same day these became faster again, also with one thread, by three changes: short strings come from the same pool of memory as tuples; sorting goes by the bytes of a number that stands for each item (radix sort), and compares the items themselves only where these numbers are equal; and a program with only one thread uses the version without the GIL as well if it measures as faster. `benchmarks/threads_text.py` has these programs.

A program that groups work by key (same day, `dict[str, list[int]]`, 200 thousand words): 42 ms with 1 thread, 21 ms with 8, only 2 times as fast, because copying the received `list[str]` must hold the GIL. The version that returns more than sixty thousand small objects does not get faster at all, so it now automatically switches to not releasing (see section four).

With only one thread, the version that releases the GIL is in some cases 10% to 25% slower: it additionally copies the arguments and makes the results into Python objects.

The third problem in the table of received arguments (summing only once) does not get faster: almost all the time is spent converting the Python `list` into the native format, and that step must hold the GIL.

With standard CPython 3.14, on the four problems of the first table, the number of threads does not affect the time at all.

## 1. Conditions

Every place a function touches belongs to one of four classes:

| Class | What it is | May read | May write |
|---|---|:-:|:-:|
| `own` private | Things this call created itself and has not passed out | ✓ | ✓ |
| `fixed` fixed | Things nobody writes during execution, for example types | ✓ | |
| `given` received | A `list`, object or `buffer` passed in as an argument, which others may be using at the same time | ✓ reads a copy | |
| `common` shared | Everything else, **including the reference counts of objects that others can see** | | |

A function is thread safe if it satisfies the following two points:

1. It reads and writes only `own`, only reads `fixed` and `given`, and does not touch `common`.
2. The address of a private object is put only into other private objects.

## 2. What has been proved

The theorems are in [`library/threads.lean`](../../fastpy/theorems/library/threads.lean), checked by Lean:

- **`moment`**: when condition 1 is satisfied, however the steps of other threads are interleaved, the result is equivalent to the whole call completing at the **instant it starts**, and also equivalent to completing at the **instant it ends**. This is exactly what holding the GIL guarantees.
- **`unseen`**: when condition 2 is satisfied, the address of a private object is never known to other threads.
- **`copied`**: when received things are only read and not written, if they are copied first and only the copy is read afterwards, the result is equivalent to the whole call completing with the originals at the **instant of copying**. However other threads change the originals afterwards has no effect, so it need not be assumed that "nobody will change them".
- **`enough`, `stays`, `taken`**: checking every instruction one by one is sufficient to obtain the three points above.

Each function can produce its own proof and hand it to Lean to verify:

```bash
python3 -m fastpy.core check prog.py --mode thread_safe --lean
```

When it cannot be proved, it states the reason and line number, for example `it changes 'xs', or something in it, which it gets from outside, where another thread may use it as well`.

**Parts that must be trusted and have not been proved**:

- `Look.of` in `fastpy/theorems/threads.py`: which class each intermediate code instruction touches. Anything not recognised is counted as `common`.
- `Given` in the same file: which variables may point to received things, including after passing through other functions or being put into other objects.
- The copy looks the same as the original: if the same object appears twice, it is also the same one in the copy, so the result of `is` is unchanged.
- The translation from IR to machine code, and the run-time C programs (`rt_own.c`, `rt_text.c`, `rt_give.c`, `rt_par.c`).
- The theorems assume the steps happen in some order. Private things are used by only one thread, so this is independent of the processor's memory ordering.

## 3. Private objects currently recognised

- Numbers.
- A `list` whose elements are numbers, and a `list` of such `list`s (any number of levels). Usable operations: creation, `[x] * n`, list comprehensions, reading and writing elements, `append`, `extend`, `insert`, `pop`, `del`, `len`, slicing, assigning to and deleting slices, `+`, `sort`, `reverse`, `index`, `count`. Also lists of tuples can be sorted.
- `str`: taking characters, slicing, `+`, `+=`, comparison, `in`, `ord`, `chr`, `str()`, `repr()`, `int()`, `float()`, f-strings, about 40 methods such as `split`, `join`, `replace`, `strip`, `find`, `lower`. A `list` whose elements are `str` also works. `%` with a constant format and `d i s f F e x X o %`.
- `bytes` (`rt_bytes.c`): items, slices, `+`, `*`, comparison, `in`, as keys, `bytes(list)`, `decode` and `str.encode` for UTF-8, `find`, `count`, `split`, `strip`, `replace`, `join`, `startswith`, `upper`, `hex` and the like.
- `None` in the place of any of these values, also in a `set` and in a `tuple`.
- Objects of native classes whose fields are any of the above or other such objects; the class has no `__del__`. Fields can also be `None`, and objects can hold others of their own class.
- `tuple`: containing numbers, or such `tuple`s.
- `dict`: keys are numbers, `str` or the above `tuple`s; values are numbers, `str`, `list`, objects, or another such `dict`.
- `set`: elements are numbers, `str` or the above `tuple`s. The iteration order is exactly the same as CPython, because the layout of the hash table follows CPython; the same holds when converting from a `list`, `str`, `dict` or another `set` with `set(...)`. The operators (`|`, `&`, `-`, `^`, comparisons), methods such as `union`, `update` and `issubset`, and `pop` are possible too. They take the same steps as `setobject.c`, so that the order is the same (`rt_sets.c`). Whatever would change a `set` that was given keeps the GIL.
- They can be passed to other native functions, and recursion is allowed.

**Arguments** can be any of the above, as well as `buffer[T]` (NumPy, `array`, `bytes`; multi-dimensional and strided ones are fine), on the condition that the function **only reads and does not change them**.

- If an argument is changed the lock is kept, for example `xs[0] = 1`, `xs.append(1)`.
- As soon as a received `list` is put into one's own `list` or object, changing any `list` of the same type taken out of a container afterwards is treated as possibly changing the argument, and so the lock is kept. This is judgement that is not fine enough, not a real problem.

**Return values** can be any of the above (except `buffer`). The real Python objects are made from them only after the GIL is taken back:

- If the same object appears twice, what is made is also the same one. This also holds between several results: all but the last are put aside first, and then all are made in one go.
- When a `str` argument is returned directly, what you get is the original object.
- Taking a `str` out of a received `list` and returning it gives a **new** object with the same content, so the result of `is` differs from CPython; `==` is not affected.
- Functions that pass back the received `list` or object itself keep the lock, because the caller expects to get the same one.

**A few string tasks give up midway**, take back the GIL and are rerun by the original version, with the same answer: for example letters such as `ß` and `ǆ` that have special lengths or rules when changing case, and a few floating-point numbers that are hard to print with `repr`. When the same function often gives up, releasing is tried less and less.

**Not yet possible**: modifying arguments, `bytearray`, a `key=` that is a function of Python, `%` with a format that is not constant, encodings other than UTF-8, reading and writing module variables, and programs without type annotations that are executed in object mode.

## 4. How it executes

- What executes when the GIL is released is another copy. The objects it creates are put in its own memory, do not go through Python's allocator, and are not seen by the garbage collector either; they are cleared all at once when the call ends.
- **Arguments** are copied into the same block of memory before the GIL is released. `bytes` does not change and need not be copied. Copying requires holding the GIL, so when the estimated copy time exceeds a quarter of the recent execution time, it neither copies nor releases.
- **An ordinary Python `list`** passed to a `list[int]` parameter has to be converted into the native format anyway; this step also holds the GIL, about 10 ns per element. A function that scans only once therefore does not get faster with multiple threads; NumPy arrays do not have this step.
- **On error** the copy only reports failure. At this point nothing has left this call, so after taking back the GIL the original version reruns from the start, raising the proper exception or switching to big integers. The price is that such a call takes at most twice the time.
- **When returning a large number of objects**, the step of making Python objects must hold the GIL, and the threads have to queue. When this step exceeds one fifth of the execution time, releasing is rarely tried afterwards.
- **The proof only guarantees safety, not that it pays off**: another thread may hold the GIL for 5 ms. So it releases only when there are other Python threads, the function has a loop or recursion, and the average of the last few runs exceeds 0.1 ms.
- `FASTPY_FREE=off` turns it off; `always` releases every time (for testing).

## 5. Testing

- `tests/test_free.py`: while another thread keeps changing the arguments, what the function sees must be the content at some instant; exceptions, tracing, recursion limit, whether all memory is released, short functions not releasing.
- `tests/test_threads.py`: which ones can be proved, whether the reasons are correct, and that Lean rejects wrong proofs.
- `tests/test_text.py`: the functions for `str`, `bytes`, `%` and sorting used without the GIL, compared one by one with Python: all Unicode characters, random values, and numbers just between two that can be written.
- `tests/test_free_calls.py`: checks the machine code; without the GIL only the CPython functions on the list may be called. Must be run after upgrading CPython.
- `tests/fuzz_free.py`: random functions are called by 3 threads at the same time, both the answers and the contents of the arguments afterwards are compared with Python, and the number of times the GIL was really released is counted.
