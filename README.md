# NoSorryPy

**English** | [繁體中文](README.zh-TW.md)

### Python you already write. Built on proof. Nothing to be sorry about.

**No Sorry** has two meanings:

- **No `sorry` in the proofs.** In the proof assistant Lean, `sorry` stands for a proof that somebody left out. Our theorem library has none.
- **No more "sorry, that's Python".** Python is a pleasure to write, but you pay for it: it is slow, its types are only comments, and its threads take turns. We want to keep the pleasure and mend the rest.

## The principles

1. **Proof is the foundation.** The compiler may use a fact about your program only if the fact is proved, or tested while the program runs.
2. **One idea for everything.** Optimisation, type checking, compiler modes and thread safety are not separate machines. Each is a statement about the program: "these two loops give the same result", "this number fits", "this function changes nothing". To compile is to find out which of them hold.
3. **Nothing rests on hope.** "Not proved" is an answer too. The compiler then takes the slower, safe way, or tells you which line is in the way. A premise that you state is tested, never just believed.
4. **It grows by theorems.** A new optimisation is a new theorem with its proof, which a person or an AI can write and Lean checks. The compiler itself need not change.
5. **It stays Python.** The same syntax, objects and libraries. What is not compiled, CPython runs.

These are what we build by. Not every part is there yet: [what exactly is proved today](docs/checking-and-proving.md#what-proved-means-here).

## What follows from them

- 🚀 **Speed close to C.** Add `@native` to an annotated function. Official benchmarks run in a median of 2.7 times the time of C, where CPython takes 88 times.
- 🧵 **Plain threads, all your cores.** Functions that are proved thread-safe run without the GIL. No locks to add, no second version of Python to install.
- 🛡️ **Never a silently wrong number.** A native integer that does not fit raises an error, or switch to `exact` and get Python's big integers.
- 🔎 **Types that count.** An annotation decides how a value is stored, and the compiler checks it against the code before anything runs.

It looks like this:

```python
from fastpy import native          # still called fastpy

@native
def sieve(n: int) -> list[int]:
    flags = [True] * (n + 1)
    primes = []
    for i in range(2, n + 1):
        if flags[i]:
            primes.append(i)
            for j in range(i * i, n + 1, i):
                flags[j] = False
    return primes
```

`sieve(5_000_000)` takes 8 ms instead of 184 ms. The only change is the line `@native`.

> **Status: a research prototype in development. Do not use it in production.** It has been tested on one Linux x86-64 machine with CPython 3.14. Running threads without the GIL is new. See [what works and what does not](docs/status.md).

## Made for the age of AI

Python won because it is easy to **write**. When an AI writes the program, that counts for less. What counts is that a person can still **read** it, and know what it does.

So we divide the work:

- **In front, for people:** short, plain Python.
- **Behind it, for machines:** the types and proofs that nobody enjoys writing. An AI can write them, and it need not be trusted, because Lean checks each proof.

This mends an old problem too. In Python you often choose between code that is clear but slow and code that is fast but ugly. A proof that both mean the same joins them: **you read the clear one, and the fast one runs.** Are all queens on different diagonals?

```python
from fastpy import native


@native
def safe(cols: list[int]) -> bool:                    # clear
    n = len(cols)
    return len(set(cols[i] + i for i in range(n))) == n


@native
def safe_by_hand(cols: list[int]) -> bool:            # fast, but what does it do?
    seen = 0
    for i in range(len(cols)):
        bit = 1 << (cols[i] + i)
        if seen & bit:
            return False
        seen |= bit
    return True


print(safe([0, 4, 7, 5, 2, 6, 1, 3]), safe_by_hand([0, 4, 7, 5, 2, 6, 1, 3]))
```

| One million checks | `safe` | `safe_by_hand` |
|---|--:|--:|
| CPython 3.14 | 357 ms | 249 ms |
| NoSorryPy | 5.6 ms | 4.8 ms |

A theorem in the library says that for numbers close together, counting the bits of a mask gives the same as `len(set(...))`. So the clear version no longer costs anything to speak of.

The second example is about memory. A tree is built, looked at, and thrown away, a few thousand times:

```python
from __future__ import annotations
from fastpy import native


@native
class Node:
    left: Node | None
    right: Node | None


@native
def make(depth: int) -> Node:
    if depth == 0:
        return Node(None, None)
    return Node(make(depth - 1), make(depth - 1))


@native
def check(tree: Node) -> int:
    if tree.left is None:
        return 1
    return 1 + check(tree.left) + check(tree.right)


@native
def trees(n: int, depth: int) -> int:
    total = 0
    for _ in range(n):
        total += check(make(depth))
    return total


print(trees(1000, 4))
```

Nobody wants to manage memory by hand here. But `make` is given only a number, so it cannot store its nodes anywhere else, and `check` only reads them. A theorem says that in such a case the whole tree can go at once, without visiting a single node. The source stays as it is:

| `binarytrees`, the same source | Time |
|---|--:|
| NoSorryPy before this proof | 12.7 ms |
| **NoSorryPy now** | **2.2 ms** |
| PyPy 3.11 | 4.4 ms |
| Node.js 22 | 4.9 ms |
| C, with `malloc` and `free` for each node | 8.9 ms |
| CPython 3.14 | 73.5 ms |

(The JavaScript and C versions are written in the same way. C that gives all its memory back at once by hand is still faster, at about 1.2 ms.)

Haskell has met the same problem: the elegant definition is often not the fast one. Its main compiler, GHC, lets programmers state rules that replace one by the other, but does not check that they are true. Here, a rule comes with a proof.

The library is still small, so this works for some patterns and not yet for all. [Which ones](design/en/theorems.md)

## What you can do with it

### Run number-crunching Python close to the speed of C

![Running time of 21 official pyperformance results compared with C](docs/images/speed.svg)

Each line is one official benchmark program. The median is 2.7 times the time of C; for CPython it is 88 times. The annotations were added to these programs by our own inference tool. [All numbers, and how they were measured](docs/performance.md).

And compared with other ways to be fast:

![Mean running time of 12 small programs compared with C](docs/images/languages.svg)

The picture leaves out a 13th program, `binarytrees`, because there is no Numba version of it. [Each program, and where we lose](docs/performance.md#compared-with-nodejs-numba-and-pypy)

Programs **without** type annotations can be compiled too, but run at about the speed of CPython.

### Use all cores with ordinary threads

If the compiler can prove that a function is thread-safe, it runs without the GIL. You do nothing for it:

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native

@native
def distance(a: str, b: str) -> int:    # edits from a to b
    row = list(range(len(b) + 1))
    for i in range(len(a)):
        last, row[0] = row[0], i + 1
        for j in range(len(b)):
            cost = last if a[i] == b[j] else 1 + min(last, row[j], row[j + 1])
            last, row[j + 1] = row[j + 1], cost
    return row[len(b)]

with ThreadPoolExecutor(8) as pool:
    print(list(pool.map(distance, ["kitten" * 500] * 8, ["sitting" * 430] * 8)))
```

| 8 pairs of strings | 1 thread | 8 threads |
|---|--:|--:|
| NoSorryPy | 67 ms | 10 ms |
| CPython 3.14 | 4,622 ms | 4,616 ms |

![Speed-up from 1 thread to 8 for seven programs](docs/images/threads.svg)

Not every program gains: in the last two, most of the time goes into copying the argument, which needs the GIL. [Threads](docs/threads.md)

### Get an error instead of a wrong number, or exactly Python's answer

Native integers have 64 bits. When a result does not fit, you get an `OverflowError`, never a silently wrong number:

```pycon
>>> power(3, 30)
205891132094649
>>> power(3, 50)
OverflowError: native int overflow
```

Write `__fastpy_exact__ = True` at the top of the module, and Python takes over at that point with its unlimited integers:

```pycon
>>> power(3, 50)
717897987691852588770249
```

### Ask for a guarantee

<!-- raises -->
```python
@native(no_side_effect=True)
def clip(xs: list[int], limit: int) -> None:
    for i in range(len(xs)):
        xs[i] = min(xs[i], limit)

clip([5, 50], 10)
```

```text
NotProved: clip: no_side_effect is not proved: ... it changes 'xs', or something in it, which may have existed before the call
```

Others are `no_python`, `no_gil`, `thread_safe`, `parallel`. The proofs can be checked by [Lean 4](https://lean-lang.org). [Checking and proving](docs/checking-and-proving.md)

### Find mistakes without running the program

Works for any Python file, without annotations:

```console
$ python -m fastpy.core check wrong.py
wrong.py:5:12: error[attribute]: the module 'math' has no 'pii'
    hint: did you mean 'pi'?
wrong.py:10:20: error[undefined]: 'taxx' is not defined
wrong.py:13:7: error[call]: 'area' takes 1 positional argument, but 2 are given
```

## How it works

![Your Python file goes through checks and proofs; what is proved becomes machine code, the rest is run by CPython](docs/images/how-it-works.svg)

NoSorryPy runs inside CPython 3.14: the same objects, the same libraries, and you can compile one function of a program or all of it. The optimiser uses a small library of theorems, such as "these two loops give the same result". Lean checks them.

That there is no `sorry` in the library does **not** mean that the whole compiler is verified: the translation to machine code is tested, not proved. [What exactly is proved](docs/checking-and-proving.md#what-proved-means-here)

## Install

You need **Linux on x86-64**, **CPython 3.14**, **gcc**, and [uv](https://docs.astral.sh/uv/) or pip. There is no package on PyPI yet.

Add it to a project. Pin the version first, as uv may pick a newer Python, for which nothing is compiled:

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

Or get the source, to try the examples and tests:

```bash
git clone https://github.com/tjwei/NoSorryPy.git
```

```bash
cd NoSorryPy && uv venv --python 3.14 && uv pip install -e .
```

## Try it

Save the first example as `primes.py`, add `print(len(sieve(5_000_000)))` at the end, and run it:

```bash
uv run python primes.py
```

The very first run takes some seconds, because a small C runtime and your function are compiled. After that the machine code comes from the cache in `~/.cache/fastpy`, or in `.cache` if you work in the cloned source.

To compare with ordinary Python, switch the compiler off:

```bash
FASTPY_MODE=off uv run python primes.py
```

To see what could not be compiled, and why:

```bash
FASTPY_VERBOSE=1 uv run python primes.py
```

Then continue with [Getting started](docs/getting-started.md).

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install, compile the first function, what to do when something goes wrong |
| [The language](docs/language.md) | Types, classes, supported syntax, integers, exact mode |
| [Ways to run a program](docs/running-programs.md) | One function, a whole program, uv projects, our own CPython |
| [NumPy and buffers](docs/buffers.md) | Work on arrays without copying them |
| [Threads](docs/threads.md) | When the GIL is released, parallel loops |
| [Checking and proving](docs/checking-and-proving.md) | Static checks, guarantees, premises, Lean |
| [Performance](docs/performance.md) | Numbers, and how to make a program faster |
| [Status and limits](docs/status.md) | What is tested, what is missing, where it differs from Python |
| [Reference](docs/reference.md) | Commands, decorator options, environment variables |

Why it is built this way, and how it got here: [design notes and history](design/README.md).

## Licence

[Apache License 2.0](LICENSE). Parts that come from CPython, pyperformance and other projects keep their own licences, see [licenses](licenses/README.md).
