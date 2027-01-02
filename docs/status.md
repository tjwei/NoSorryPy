# Status and limits

**English** | [繁體中文](zh-TW/status.md)

2027-01-01. **This is a research prototype in development. Do not use it in production.** Interfaces, cache formats and documentation will change.

"Passed" below means that no difference was found under these conditions. It does not mean that there are no mistakes.

## What works

| Part | State | Tested with | Main gaps |
|---|---|---|---|
| `@native` | ready to try | 81 test files; random programs compared with CPython | `int` has 64 bits |
| Exact mode | ready to try | random programs; 93 modules of the standard library pass CPython's tests (1 failure in 20,353) | fields and native lists still have 64 bits; no `async def` |
| Whole programs (`core run`) | ready to try | CPython's tests, Django (19,749 tests), 230 PyPI packages: same results as in the interpreter | hardly faster without types, starts later |
| `buffer` | ready to try | random programs compared with `memoryview` | cannot be returned or kept |
| Threads without the GIL | **new, experimental** | random functions called from 3 threads at once; up to 8 threads for speed | only functions that keep to [the rules](threads.md#what-a-function-may-do) |
| Parallel loops | experimental | random loops compared with CPython | no Python objects in the loop |
| Proofs | experimental | Lean checks the theorems; wrong proofs are refused | see [what "proved" means](checking-and-proving.md#what-proved-means-here) |
| Our own CPython | experimental | CPython's tests: 27 failures in 48,877 | no PGO or LTO |

## Not tested

- macOS, Windows, ARM, other versions of Python, the free-threaded build of CPython, musl
- more than 8 threads, runs of many hours, running out of memory, thread checkers such as ThreadSanitizer
- subinterpreters, `fork` together with threads, signal handlers in the middle of a compiled call
- large real programs with many threads

There is no continuous integration yet; the tests are run by hand on one machine.

## Where it differs from Python

In the default mode:

- `int` raises `OverflowError` beyond 64 bits. [Exact mode](language.md#exact-mode) avoids this.
- After an `OverflowError`, a list that the loop was writing to may hold unfinished results.
- `sum()` of no floats is `0.0`. A negative number to the power of a fraction raises `ValueError`.

In both modes:

- A `float` field of a `@native` class holds a float also if it was given an `int`. Elsewhere this happens only without exact mode, or if the program [allows it](language.md#exact-mode).
- A `list[int]` that a compiled function returns is not an instance of `list`, though it behaves like one.
- An ordinary list assigned to a field of a `@native` object is copied, with a `RuntimeWarning`.
- Fields that hold numbers start as 0.
- A compiled loop cannot be interrupted with Ctrl-C.
- A recursion deeper than Python allows may succeed.
- After an exception, the variables of compiled functions are released sooner than in Python.
- Patching the `builtins` module itself is not noticed. Replacing functions, methods and module variables is.

The complete list, with details, is in the [design notes](../design/en/readme-2027-01-01.md#known-limitations).

## Mistakes that were corrected recently

All of these were in the first published versions:

- 2027-01-01: when a function changed a list **inside** a given dict (`dict[str, list[int]]`), the caller did not see it.
- 2027-01-01: a set made from a dict could have another order than in Python.
- 2027-01-01: a loop over a dict that deletes and adds keys did not raise `RuntimeError`.

Found another one? Please open an [issue](https://github.com/tjwei/NoSorryPy/issues) with the function, the arguments, and the output with `FASTPY_MODE=off`.
