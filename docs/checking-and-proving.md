# Checking and proving

**English** | [繁體中文](zh-TW/checking-and-proving.md)

Four things, from the easiest to the most thorough:

1. [Find mistakes](#find-mistakes-without-running) without running the program
2. [Ask for a guarantee](#ask-for-a-guarantee), such as "this function changes nothing"
3. [State a premise](#premises-what-you-know-and-the-compiler-does-not) that makes the program faster
4. [Let Lean check](#let-lean-check-the-proofs) the proofs, or add a theorem of your own

You need none of them to use the compiler.

## Find mistakes without running

```bash
python -m fastpy.core check wrong.py
```

```text
wrong.py:5:12: error[attribute]: the module 'math' has no 'pii'
    hint: did you mean 'pi'?
wrong.py:10:20: error[undefined]: 'taxx' is not defined
wrong.py:13:7: error[call]: 'area' takes 1 positional argument, but 2 are given
```

It works for any Python file, and needs no annotations. An `error` happens for certain if the line is reached; a `warning` is a possibility. It finds

- names that are not defined, and variables that may have no value yet
- modules, imported names and attributes that do not exist
- too many, too few or misnamed arguments
- operations such as `"a" + 1`, and constants that do not fit their annotation

In files that use `fastpy`, it also checks the types of native code. `--native` does that for every file, `--json` gives the result to other tools.

It cannot tell if an attribute is right when it does not know the type of the object. That is the largest gap.

## Ask for a guarantee

| Name | What it says |
|---|---|
| `no_side_effect` | Whatever existed before the call is unchanged after it |
| `no_python` | No Python code is executed |
| `no_gil` | No Python object is touched, unless an exception is raised |
| `known_types` | The type of every value is known |
| `thread_safe` | The GIL can be released during the call, see [Threads](threads.md) |
| `parallel` | At least one loop is shared among the cores, see [Threads](threads.md#parallel-loops) |
| `consistent` | The premises of the function do not contradict each other |

**In the program**, for a function:

<!-- raises -->
```python
from fastpy import native


@native(no_side_effect=True)
def clip(xs: list[int], limit: int) -> None:
    for i in range(len(xs)):
        xs[i] = min(xs[i], limit)


clip([5, 50], 10)
```

```text
... it changes 'xs', or something in it, which may have existed before the call
```

or for some lines:

```python
from fastpy import native, no_gil


@native
def checksum(xs: list[int], name: str) -> int:
    title = name.title()
    with no_gil:                           # only these lines
        n = 0
        for i in range(len(xs)):
            n ^= xs[i]
    return n + len(title)


print(checksum([1, 2], "ab"))
```

```text
5
```

**On the command line**, without changing the program:

```bash
python -m fastpy.core check prog.py --mode no_side_effect,no_python
```

```bash
python -m fastpy.core check prog.py --mode no_gil --only count --lines 10-24
```

The compiler never just believes you. It proves the claim, or names the line that is in the way. "Not proved" does not mean "false": some true claims are beyond it.

## Premises: what you know and the compiler does not

```python
from fastpy import native


@native(assume="0 <= n <= 1000000 and 0 <= k <= 1000")
def weighted(n: int, k: int) -> int:
    s = 0
    for i in range(n):
        s += i * k
    return s


print(weighted(1000, 3), weighted(2_000_000, 3))
```

```text
1498500 5999997000000
```

With the premise, no number in the loop can overflow, and the processor can do several rounds at once. **A premise never changes the answer.** It is tested at the start of each call; if it does not hold, as in the second call here, the ordinary version runs.

An `assert` at the start of a function is used in the same way, but raises `AssertionError` as usual.

- You can use `int` parameters, `len(...)`, constants, `+ - * // %`, comparisons, `and`, `or`, `not`, and `all(0 <= x < 10 for x in xs)`.
- Premises that contradict each other are reported: `these premises contradict each other: n > 20, n <= 10`.
- Typical gains: 2 to 10 times for loops of sums and products, little for others.

Let the compiler look for useful premises. It **runs your program once**, and measures each suggestion:

```bash
python -m fastpy.core suggest prog.py arguments
```

`suggest --write` puts them into the file.

## Let Lean check the proofs

[Lean 4](https://lean-lang.org) is a proof assistant. Install it with [elan](https://github.com/leanprover/elan), then:

```bash
python -m fastpy.core check prog.py --mode thread_safe --only count --lean
```

```text
prog.py: count: thread_safe is proved, accepted by Lean
```

The general theorems behind the optimiser are in [`fastpy/theorems/library`](../fastpy/theorems/library). List them, and check them all again:

```bash
python -m fastpy.theorems
```

```bash
python -m fastpy.theorems check
```

### Add a theorem, get an optimisation

Each rule is a pair of files. One says in Python what may replace what:

<!-- fragment -->
```python
"""0 + 1 + ... + (n - 1)"""

def before(n: int) -> int:
    return sum(range(n))

def after(n: int) -> int:
    if n <= 0:
        return 0
    if n % 2 == 0:
        return n // 2 * (n - 1)
    return (n - 1) // 2 * n
```

The other is the proof in Lean. The statement to be proved is made from the Python text, so the proof cannot prove something else by mistake. When Lean accepts it and a measurement shows that it is faster, the compiler uses it. Nothing in the compiler has to be changed.

A theorem about a compiler pass has premises, and one whose premises nothing can meet is true but says nothing. So each of them comes with a second proof, `possible`: a program that meets them all. Without it there is no certificate. How to do it: [The theorem library](../design/en/theorems.md).

## What "proved" means here

Lean checks theorems about a **model** of the intermediate language, and that the table which the compiler made for your function meets their conditions.

Not proved, but tested:

- that the table describes your function correctly
- the translation from Python to the intermediate language
- the translation to machine code by LLVM, and the runtime in C
- CPython itself

So "proved" is much stronger than "tested", and weaker than "the whole compiler is verified". Conjectures, which are not proved yet, are kept apart and are not used unless you set `FASTPY_CONJECTURES=1`.
