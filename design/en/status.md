# Development status and test coverage

*Translation of the [original in Traditional Chinese](../zh-TW/status.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

2027-01-01. **This is a research prototype under development, not a finished product. Do not use it in production.** The interface, the cache format and the documentation will all still change.

This page says what has been tested, under what conditions, and what has not been tested. "Passed" only means that no difference was found under the conditions below; it does not mean there are no errors.

## Test environment

- Only one machine: Linux x86-64 (Ubuntu), GCC, LLVM 22 (llvmlite 0.50.0), CPython 3.14.4 and 3.14.11.
- **Not tested**: macOS, Windows, ARM, other Python versions, free-threaded (no-GIL) CPython, musl.
- The 2027-01-01 version: 67 groups of functional tests and 16 kinds of random tests found no wrong answers.
- There is no CI yet; tests are run by hand on the development machine.

## Status of each part

| Part | Status | What was tested | Main gaps |
|---|---|---|---|
| `@native` (with type annotations) | Can be tried | Functional tests, and random tests compared against CPython | `int` is 64-bit; overflow raises `OverflowError`, unlike Python |
| `__fastpy_exact__` (answers identical to Python) | Can be tried | Random tests; 93 standard library modules run against CPython's tests (1 failure in 20,353 tests) | Fields of native classes and native lists are still only 64-bit; `async def` is not compiled |
| Object mode (ordinary Python programs and packages) | Can be tried | CPython's official tests, Django, 230 PyPI packages, see [our own CPython](own-cpython.md) | Unannotated programs hardly get any faster; startup is slower; some packages' tests are skipped on both sides for lack of network or database |
| **Releasing the GIL for multithreading** | **Very new, experimental** | See the next section | Very few functions can release it |
| Parallel loops `parallel=True` | Experimental | Functional tests, random tests | Lists must not overlap; Python objects cannot be used in the loop |
| Proofs (Lean) | Experimental | Theorems are checked by Lean; deliberately wrong proofs are rejected | See "How far the proofs guarantee" |
| Our own CPython | Experimental | 27 failures in 48,877 official 3.14.11 tests | No PGO/LTO; no `dbm.ndbm` |
| `buffer[T]` (NumPy, `array`) | Can be tried | Random tests compared against `memoryview` | Cannot be returned, cannot be put in a list, no strided slices |

## Multithreading: how far it has been tested

It was only completed between the end of 2026 and 2027-01-01, and has been tested much less than the other parts. For the conditions and proofs, see [thread safety](threads.md).

**Tested**

- Random functions called by **3** Python threads at the same time, compared with CPython's answers. The last version had about 250,000 calls (a quarter on our own 3.14.11, the rest on Ubuntu's 3.14.4), about 200,000 of which released the GIL on the way (about 1,600 failed midway and were rerun by the original version); neither the answers nor the contents of the arguments afterwards differed. Calls that raise `OverflowError` for exceeding 64 bits do not count as differences.
- Functional tests use at most 4 threads: exceptions, the recursion limit, whether all memory is released after a call ends, whether another thread can really make progress at the same time.
- After installing into our own CPython 3.14.11, the same functional tests also pass; official tests such as `threading`, `list`, `dict` and `set` pass.
- String functions: all Unicode characters and random strings, about 26 million calls compared with Python, 0 differences; about a quarter of them are cases we do not handle and hand to Python.
- Several threads calling the same function for the first time at once (only one compiles, the others run in Python first), and falling back to Python midway in the same function at once. Each of these two places originally had one bug, found by the random tests.
- Speed was measured with fifteen small programs and 1 to 8 threads; the figures are approximate.
- One thread continuously modifying a `list`, object or `array` while another reads it: each time, what is seen is the contents at a single moment.
- `set` iteration order, keys with the same hash, and `dict` after many deletions are all the same as CPython; discarded temporary objects are released immediately.
- Which CPython functions can be reached by machine code running without the GIL is checked one by one by `tests/test_free_calls.py`. The reason was a real crash: the `tuple` hash function in 3.14.11 started to require the GIL, while 3.14.4 does not.
- After removing each of the main lines of defence one at a time, the tests fail.

**Not tested**

- More than 8 threads, long runs (several hours), behaviour when memory is exhausted.
- Thread checking tools (ThreadSanitizer, Helgrind).
- Other processors. ARM's memory ordering is weaker than x86's; according to the proof, private objects are used by only one thread and are not affected, but this has not actually been tested.
- Subinterpreters, mixing `fork` with multithreading, signal handlers during execution.
- Real large multithreaded programs.

**At present only these functions release the GIL**: parameters are numbers, `str`, or data that is only read and not modified: `list`, `dict`, `set` made of numbers, `str` and tuples of numbers, simple native objects, `buffer` (NumPy, `array`, `bytes`); during execution only data of the same kinds that it created itself is used; it returns numbers, `str` or objects of these kinds that it created itself. Functions that modify their parameters, functions that use `frozenset` or `bytes` methods, and programs without type annotations all still hold the GIL; the answers are not affected, they just do not run at the same time.

**Bugs fixed on 2027-01-01, present in all earlier versions, unrelated to multithreading:**

- When a function received an ordinary `dict` whose values are `list` or `dict` (for example `dict[str, list[int]]`) and modified a `list` inside it, the caller did not see the modification. `tests/test_inner_changes.py` checks the various ways of writing it one by one.
- The iteration order of a `set` made from a `dict` (`set(d)`, `s.update(d)` and so on) could differ from CPython's. See `tests/test_set_order.py`.
- When keys were deleted and added again while iterating over a `dict`, `RuntimeError` was not raised. See `tests/test_dict_changes.py`.

Another known difference is unrelated to multithreading: when a function falls back to interpreted execution, putting an ordinary `list` into a field of a native object makes a copy, and afterwards the two are modified separately. In this case there is a `RuntimeWarning`.

To avoid this feature: set the environment variable `FASTPY_FREE=off`.

## How far the proofs guarantee

What Lean checks are **theorems about a model of the intermediate language**. The following parts are not proved; we trust them and support them with tests:

- The translation from Python to the intermediate language.
- The table saying which category each intermediate instruction belongs to in the model.
- The translation from the intermediate language to machine code (LLVM), and the C code of the runtime.

So "proved" does not mean the whole compiler has been verified.

## How to read the speed numbers

- All were measured on the same machine; some are approximate values measured while other work was running at the same time, and the documents note this.
- The examples that are much faster all have type annotations. Ordinary unannotated programs are about the same as CPython; Django's tests are about 4% slower.
- Some tables were measured with earlier versions; the date is written beside them.

## Known problems

[The README's "Known limitations"](readme-2027-01-01.md#known-limitations), and [the limitations of our own CPython](own-cpython.md).
