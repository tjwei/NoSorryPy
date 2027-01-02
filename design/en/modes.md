# Modes and checks: write the requirement as a statement, and the compiler proves it

*Translation of the [original in Traditional Chinese](../zh-TW/modes.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

A mode is a statement ("this function executes no Python code"). The compiler proves it, or points out the line where it gets stuck; it never simply trusts a declaration. For the thinking behind this see [vision.md](vision.md).

## Modes

| Name | Meaning | Implies |
|---|---|---|
| `no_side_effect` | nothing that existed before the call has changed after the call | |
| `no_python` | executes no Python code at all (CPython's C functions may be used, for example to create a list) | |
| `no_gil` | touches no Python object, as long as no exception is raised | `no_python` |
| `known_types` | has no values of unknown type | |
| `parallel` | in at least one loop the iterations do not affect one another, and it is spread over several cores | that loop is `no_gil` |
| `thread_safe` | the GIL can be released during execution: to other threads, the whole call looks as if it completed in an instant, see [threads.md](threads.md) | |
| `consistent` | the premises of the function do not contradict one another, see [Premises](#premises) | |

## Strict and relaxed: where a premise comes from

*Decided on 2027-01-02. The first one is built: `__fastpy_relax__ = ("int_as_float",)` for a whole module.*

Some things that CPython does are an accident of how it is made: the order of a set, the moment at which an object goes away, whether two equal constants are one object. Others are promised by the language, but not everybody needs them: floats are added one after the other. To keep them can cost speed. In C, adding 4,096 floats in order takes 6 to 8 times as long as in any order, since the processor cannot add several at once.

This is not a second compiler and not one big switch such as `-ffast-math`. An optimisation is a theorem: *if P holds, the fast version does the same.* What differs is only where P comes from:

1. **It is proved.** Then the fast version is used in strict mode too, and nobody has to allow anything. If no class involved has a `__del__` or a weak reference, the moment of release cannot be seen. If floats are known to be whole numbers, and every partial sum stays below 2**53, they can be added in any order.
2. **It is tested while the program runs.** If it does not hold, the strict version runs. The answer is the same.
3. **The user grants it**, by name: `@native(relax="float_order")`. Only here can the answer differ, and `explain` has to say which premises were granted and where they were used.

The compiler tries them in this order. So a better prover makes strict programs faster, and a relaxed premise that can be proved is not a relaxation any more. Each premise has a name of its own and can be combined with any others; strict is the default. What is promised by the language is never part of a general "relaxed" setting.

Before a premise gets a switch, its cost is measured: leaving out all checks for overflow and indices gained only 8%, so those stay. And its use is counted: in 7,599 files of real programs about two loops only add up floats, so `float_order` is for programs that calculate in plain Python, and not the first one to build.

## Three ways to name them

**Written on a function or a block** (like Numba):

```python
from fastpy import native, no_gil

@native(no_python=True, known_types=True)
def f(xs: list[int]) -> int: ...

@native
def g(xs: list[int], s: str) -> int:
    t = s.title()
    with no_gil:                       # only require these lines
        n = 0
        for i in range(len(xs)):
            n ^= xs[i]
    return n + len(t)
```

If it cannot be proved, the first call raises `NotProved`. If one function in a file cannot be proved, none of the native functions of the whole file can be used, the same as with a compile error. With `FASTPY_MODE=off` these forms have no effect, and the program is executed by Python as usual.

**On the command line** (like Cython's compile options, without changing the code; programs without type annotations are first put through inference):

```bash
python3 -m fastpy.core check prog.py --mode no_python,known_types
python3 -m fastpy.core check prog.py --mode no_gil --only f --lines 10-24    # ask about certain lines only
python3 -m fastpy.core check prog.py --mode parallel --lean                  # hand the proof to Lean for checking
```

**With an environment variable** (parallel only): `FASTPY_PARALLEL=1` spreads every loop that can be proved over several cores.

`--lines` can be used with `no_python`, `no_gil` and `known_types`.

## Parallel loops

```python
@native(parallel=True)
def scale(xs: list[int], ys: list[int]) -> int:
    s = 0
    for i in range(len(xs)):
        xs[i] = ys[i] * 3
        s += i
    return s
```

- **Theorem** (`theorems/library/parallel.lean`): when each iteration writes only its own position, and no other iteration reads or writes that position, the result in memory is the same however the iterations are distributed and interleaved; splitting a sum into several parts and then adding them also gives the same result.
- **Proof at compile time**: every position written is "iteration number + fixed distance", and other accesses to the same list are at the same position. This table is handed to Lean for checking.
- **Premises tested at run time**: two names may be the same list, so it first checks that the memory written does not overlap anything else. If it overlaps, execution follows the original order.
- **Errors midway**: the part to be written is backed up first. If any iteration fails, everything is restored and then executed once sequentially, so the exception and the data left behind are the same as in Python.
- Loops that are too short to be worth splitting are automatically executed sequentially. `FASTPY_THREADS=n` sets the number of threads; by default all available cores are used.

Allowed: `range` loops (step 1), nested loops, `list`, `array`, `buffer`, two-dimensional lists, calls to other native functions, and integer `+= -= ^= |=`.

Not allowed, with the reason explained: `xs[i] = xs[i-1]`, float summation (the order differs, so the result would differ slightly), creating new objects, changing the length of a list, modifying object fields, `print`, `break`.

Measurements (`benchmarks/parallel`, seconds, fastest of 4 runs; C is `gcc -O3 -march=native -fopenmp`):

| Program | 1 thread | 4 threads | Speedup | C, 4 threads | Times the time of C |
|---|---|---|---|---|---|
| Matrix multiplication 500×500 | 0.109 | 0.032 | 3.4 | 0.013 | 2.5 |
| Collatz, 2 million | 0.301 | 0.073 | 4.1 | 0.061 | 1.2 |
| Mandelbrot 1600×1000 | 0.155 | 0.040 | 3.8 | 0.040 | 1.0 |
| Forces on 8000 points | 0.147 | 0.038 | 3.9 | 0.012 | 3.1 |

When an ordinary Python `list` is passed in, it has to be copied on the way in and out, and that part uses only one core. The speeds above are obtained only when the data is created by a native function (or a `buffer` is used).

Notes:

- In default mode, if only a sum "halfway through the addition" would exceed 64 bits while the final total fits, the parallel version gives the correct total, whereas sequential execution raises `OverflowError`. In exact mode both give Python's answer.
- While a parallel loop is running, the calling thread holds the GIL the whole time, and other Python threads have to wait until the loop is finished. Purely numeric functions are different, see the next section.
- When a loop is too short, the work is not split, and the next few calls do not try again either; but it is re-evaluated when the count exceeds twice the previous one.

## Multiple Python threads

Functions that can be proved "thread safe" automatically release the GIL at run time, so an ordinary `ThreadPoolExecutor` can use several cores. For the conditions, the method of proof and measurements see [threads.md](threads.md).

## Premises

Things the user knows and the compiler cannot see can be written as premises. The compiler uses them to remove checks, and determines whether the premises contradict one another.

```python
@native(assume="0 <= n <= 1000000 and 0 <= k <= 1000")
def f(n: int, k: int) -> int: ...

@native
def g(xs: list[int], ys: list[int]) -> int:
    assert all(0 <= x < len(ys) for x in xs)      # an assert at the start of a function also counts as a premise
    ...
```

Without changing the code, use `check --assume "f: n > 0"`, or set `FASTPY_ASSUME="f: n > 0; P.m: k < 9"` at run time.

- **`assume` does not change the answer**. It is tested on entering the function; if it does not hold, the copy of the program without the premise is taken. A wrong premise only makes things slower.
- **`assert` must hold**; if it does not, `AssertionError` is raised, the same as in Python.
- **What can be written**: `int` parameters, `len(...)`, `+ - *` of integer constants, `//` and `%` by a positive constant, comparisons, `and`, `or`, `not`, and `all(... for x in xs)` (`xs` is a `list[int]`, and it cannot be placed inside `or` or `not`). Other conditions written in `assume` are reported as errors; written in `assert`, they are executed as usual but are not used for speedup.

### Three kinds of answer

```bash
python3 -m fastpy.core check prog.py                             # a contradiction is an error, undecidable is a warning
python3 -m fastpy.core check prog.py --mode consistent --lean    # answer for every function, with the proof handed to Lean
```

| Answer | Comes with | Example |
|---|---|---|
| Contradictory | the premises that conflict with one another, with a proof Lean can check | `these premises contradict each other: n > 20, n <= 10` |
| Consistent | a set of values satisfying all premises, checkable by Lean | `for example n = 3, len(xs) = 4` |
| Currently undecidable | the line and the item where it got stuck | `n * m == 1000003` (requires knowing how to factor into primes) |

- When `assume` is contradictory, the first call raises `NotProved`. When only `assert`s contradict one another, the program is executed by Python's rules (raising `AssertionError` every time), and `check` reports it.
- `@native(consistent=True)` requires that consistency be proved; undecidable also counts as failing.
- When parameters have no type annotations, inference is done first; if `int` cannot be inferred, the answer is undecidable.

Random testing with 4500 sets of premises: 1004 contradictory, 3441 consistent, 55 undecidable, with no conflict with the results of trying small values one by one. Lean accepted all the proofs of another 200 sets.

### How much faster it can get

20,000 elements, microseconds, including the test on entry:

| Loop | Without premise | With premise | Speedup |
|---|---|---|---|
| `s += i * k`, knowing the ranges of `n` and `k` | 7.8 | 0.78 | 10 |
| `s += x * x`, knowing the range of the contents of `xs` | 5.7 | 1.4 | 4.2 |
| `s += xs[i] * ys[i]`, same as above | 5.7 | 2.7 | 2.2 |
| `s += ys[x]`, knowing all `x` are in range | 6.5 | 5.8 | 1.1 |
| Same as above, repeated 10 times | 64.4 | 42.7 | 1.5 |
| `out[x] += 1`, same as above | 8.4 | 5.4 | 1.5 |

The speedup in the first three rows comes from vectorisation: only with the checks removed can the processor compute several at once. A premise about the contents requires looking through the whole list first, so when the loop itself cannot be vectorised the benefit is smaller, and it may even become slower.

If the function modifies `xs`, or modifies a list that may be the same one as it, premises about the contents are no longer used. When only contents are replaced and the length does not change, premises about the length remain valid. `assume` tests on entry whether two parameters are the same list; `assert` does not have this test, so it uses somewhat fewer premises.

### Letting the compiler find premises itself

```bash
python3 -m fastpy.core suggest prog.py program_arguments        # only list the suggestions
python3 -m fastpy.core suggest --write prog.py          # write them directly into @native(...)
```

```
prog.py:9: squares: 10.4x as fast (1 call, 8.04 us -> 773 ns)
    @native(assume="0 <= k <= 1000000 and n <= 1000000")
prog.py:27: digits: nothing suggested: the best premise is not worth it, 1.03x as fast (1 call)
```

1. **Observe**: run the program once with ordinary Python, record the ranges, lengths and size relations on entry to `@native` functions, and keep a few calls.
2. **Propose**: everything observed is a candidate. Those that do not affect the compiled result are deleted, and the remaining bounds are loosened as far as possible, so that they also apply to a slightly larger input next time.
3. **Measure**: replay the kept calls, compare with the program without premises, and also compare with a **control**. The control is a premise that carries no information: adding any premise turns the function body into two copies, and the speed may change because of that, which is not to the premise's credit. For every version, the machine code is placed at four positions, each measured once, and then averaged ([reason](#position-of-the-machine-code)). It is suggested only if it is more than 1.1 times as fast as both.

A wrong guess does not affect the answer, because `assume` is tested at run time. Write `--only f,g` to look at certain functions only; `--seconds` is the time limit for running the program, 60 seconds by default, and when time is up, what has been seen is used; `--json` is for other tools to read.

**Note**: your program really is executed once, including its output and file writes. Only functions that have been proved `no_python` or `no_side_effect` are replayed.

In cases where there will be no suggestion, the reason is always explained: methods, parameters that are objects, use of `global` or of global variables computed only at run time, calls to other modules, `assume` already written.

Tried on the 45 programs in `benchmarks/`: 2 functions got suggestions, `bfs` 1.4 times as fast and `components` 1.1 times as fast, also confirmed with independent timing. In most of the rest, the existing range inference is already enough, or the data is generated inside the function and a premise cannot help.

### Position of the machine code

A loop with exactly the same instructions may run at different speeds when placed at different positions in memory. `FASTPY_SHIFT=0|16|32|48` moves every function as a whole by this many bytes, for measurement only; `python3 benchmarks/layout.py` does this for all benchmarks (Ryzen AI MAX+ 395):

| | Differ by more than 10% when moved | Largest difference |
|---|---|---|
| Ours, 45 programs | 4: `kmp`, `knapsack`, `lcs`, `floyd` | 2.2 times (`kmp`) |
| Hand-written C (gcc -O2), 43 programs | 2: `kmp`, `lu` | 1.5 times (`kmp`) |

- **There is no position that is good in general**: `gather` dislikes byte 32, `lcs` dislikes 0 to 16, `kmp` dislikes 48. Aligning all loops to 64 did not make things faster on average (1.006), and `lcs` was actually 25% slower, so it was not adopted.
- **There are at least two causes**: for `kmp` the gap disappears when the data is changed to easily predictable data, which looks like branch prediction; for `lcs` it remains after the change, which looks like instruction fetch. This machine does not give access to the processor counters, so there is no direct evidence.
- **When comparing two versions of the compiler**, compare the averages over four positions. A difference of 10% to 30% in a single program may only be due to a different position.

## Static checks: catching elementary errors without running

`python3 -m fastpy.core check file.py` works on any Python program, needs no annotations and does not run the program. `error` means that execution reaching that point is certain to fail; `warning` means it may fail.

When the file uses fastpy, the type rules for native code are also checked; to check other files this way, add `--native`.

- undefined names, variables that may not have a value yet
- modules that do not exist, names in `import`, attributes of modules / classes / built-in types, with a guess at which one you meant to type
- too many or too few arguments, wrong names
- operations such as `"a" + 1`, constants that do not match the annotation

The proportion judged `error` when a name is deliberately mistyped:

| What was mistyped | Own programs and benchmarks | Standard library | pyflakes (standard library) |
|---|---|---|---|
| Variable and function names | 99% | 89% | 99% |
| Module attributes | 83% | 71% | 0% |
| Attributes of `self.` | 89–91% | 54% | 0% |
| One extra argument | 61% | 74% | 0% |
| Attributes of other objects | 20–26% | 14% | 0% |

False positives: on 573 files of the standard library, about 300,000 lines, there are 6 `error`s in total, mostly in code nobody uses or real errors. For example, `multiprocessing/sharedctypes.py` calls `get_context(force=True)`, but that function has no such parameter.

The last row is the main gap: when the type of an object is unknown, there is no way to judge whether an attribute is right.

## What still has to be trusted

What Lean checks is the theorems, and that "this table satisfies the conditions of the theorem". The table itself is produced by the compiler and is not proved:

- which class each kind of instruction belongs to (`Kinds` in `theorems/steps.py`), and which positions a loop reads and writes (`core/parallel.py`).
- the overlap check and restoration at run time (`core/rt_par.c`).
- the other parts of the compiler, LLVM, CPython.
- the part after premises are handed to range inference: which lists have not been modified (`items` in `core/passes.py`), and the inferred ranges. The proofs of contradiction and consistency are not in this category; Lean checks those directly.
- `known_types` trusts the parameter annotations; calls with mismatched types are stopped before entering native code.

So tests are used as an additional gatekeeper: `tests/fuzz_parallel.py` generates random loops (shared lists, out of range, overflow), executes the iterations in reverse order during testing, and compares with CPython. Removing seven protections one at a time, it detects every one. `tests/fuzz_assume.py` does the same for premises: premises that hold and do not hold, the same list passed twice, the list changed midway. Removing the protections one at a time, it and `tests/test_premises.py` together miss only one, and that one duplicates another check.

Tests: `tests/test_claims.py`, `tests/test_lint.py`, `tests/test_parallel.py`, `tests/test_premises.py`, `tests/test_suggest.py`, `tests/fuzz_parallel.py`, `tests/fuzz_premises.py`, `tests/fuzz_assume.py`, `tests/fuzz_suggest.py`.
