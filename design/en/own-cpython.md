# Our own CPython 3.14

*Translation of the [original in Traditional Chinese](../zh-TW/own-cpython.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

Direction set on 2026-12-30: starting from CPython 3.14, build a Python that we own and can modify.

- **Keep**: the object system, the standard library, the C extension interface. Rewriting all of it is not realistic.
- **Replace step by step**: the execution part. The proportion compiled by us (especially `exact`) gets higher and higher, with the interpreter as the fallback.
- **Keep the right to modify**: when CPython gets in our way, change it directly.
- **Bottom line**: external behaviour is compatible with CPython 3.14.

## Rules for modifications

1. Each modification is a separate patch, stating the reason, which files were changed, and what it saves.
2. Each one must pass CPython's own tests again, with results identical item by item to the unmodified version.
3. For now, do not touch the layout of objects in memory, so that existing C extension packages can be used directly.

## How progress is measured

2026-12-31, running its own official tests with this Python that "compiles all programs":

(3.14.4; for the 3.14.11 results see [Upgrading CPython](#upgrading-cpython))

| Item | Result |
|---|---|
| Unmodified CPython 3.14.4 | All 458 modules pass, 34 skipped (platform or resources do not match) |
| Ours, everything compiled | 452 pass, 6 have failures; 27 of 47,226 items fail |
| Compilable functions in the standard library | 15,100 of 15,884 (the rest are generators and `async`, executed by the interpreter) |
| Functions whose syntax can go into `exact` (all parameters treated as `object`) | 5,215 of 5,255, 99.2% (77.3% on 12-30; `benchmarks/coverage.py`; it only shows how far the syntax is supported, not that things become faster) |
| 93 modules of the standard library compiled with `exact`, running CPython's tests | 1 of 20,353 items fails; 4,112 of 4,162 functions compiled (`tests/exact_stdlib.py`) |

The remaining 27 items:

| Content | Items | Explanation |
|---|--:|---|
| The interpreter replaces instructions with specialised versions after execution (`test_opcache`, `test_dis`, `test_type_cache`) | 24 | These instructions do not exist after compilation |
| Internal frames when creating objects (`test_monitoring`), detection of temporary objects (`test_capi`) | 2 | Same as above |
| External programs reading the stack (`test_external_inspection`) | 1 | The content is correct; it lists three more levels than the test has hard-coded |

This is the result of one full run. After the batch of changes that added stack frames and the 99.2% coverage, a rerun gave the same numbers and the same failing modules.

The item-by-item comparison (the same Python, interpreted and compiled) went from 177 differences on 12-30 down to 46, of which 12 are caused by the test environment. That is the number before the last batch of fixes above.

The `test_compileall` failure recorded on 12-30 was because we had set `PYTHONDONTWRITEBYTECODE=1` when running the tests; it has nothing to do with CPython.

The 1 item that fails with `exact` is `trace`: it relies on the reference relations of the garbage collector to find which class a function belongs to, and cannot find it after compilation.

What `exact` cannot compile yet (40 in the sample):

| Reason | Number of functions |
|---|--:|
| An integer may not fit halfway through, and that statement cannot be handed to Python from the middle | 15 |
| `async def` | 14 |
| Others (parameters that can only be passed by name, `super` in a metaclass, generator expressions that are kept and not used up immediately…) | 11 |

## Third-party packages

The packages' own tests are compared item by item, with no access to external networks during execution. There are two kinds of comparison:

1. The same executable, interpreted on one side (`FASTPY=0`) and fully compiled on the other. This cannot see differences between our Python itself and CPython.
2. Unmodified CPython 3.14.4 on one side, and our Python with everything compiled on the other (`suite.py -a PYTHON`). This is stricter, and it is the one that counts.

- **Django 6.1.4** (SQLite, single process): 19,749 items, no differences; 1,567 items skipped on both sides, 7 items expected failures on both sides. `tests/compat/django.sh`
- Other packages: `tests/compat/suite.py`, for the list see [PACKAGES.md](../../tests/compat/PACKAGES.md). The numbers in the list were measured with the compiler attached to unmodified CPython. With our own Python, 224 packages and 440,393 items were run the first way: 8 packages differ; we checked each one, and all are caused by addresses, times, timeouts or set order, not by compilation. The second way (2027-01-01): 230 packages, 551,382 items, 27 items with different results (not counting `nbconvert`: the environment was missing files, and after adding them a rerun gave 0), and so far none found to be caused by compilation (3 items of `redis` are still being rerun to confirm): the 21 items of `urllib3` are security fixes that Ubuntu has already applied and the original 3.14.4 does not have (after upgrading to 3.14.11 we pass), 2 items of `rich` depend on set order, and 1 item of `six` is missing `dbm.ndbm`. 17 packages pass less than half of their tests (missing servers, test tools or test files); several of them have been rerun after fixing the setup.

## Costs

- Startup: about 6 ms becomes 13 ms; when importing five more larger modules, 26 ms becomes 59 ms. Loading a compiled module is slower than `.pyc`; not handled yet.
- The standard library is compiled at installation: 14,015 functions, about 80 seconds, 46 MB.
- Third-party packages are compiled on first import, and afterwards loaded from the cache.
- In order to be able to hand over to the interpreter midway, and for line numbers to be correct during destruction, code in object mode is about 30%, and unannotated programs are 2–5% slower.

- Stack frames: the 21 official programs in `exact` are 6% slower on average (2.54 times the time of C becomes 2.70 times); inference mode is not affected (2.51 and 2.46). `richards` is about 49% slower, `raytrace` 25%; with frames turned off, `richards` returns to its original speed.
  - Later this could be changed to keep only one small record per level, and build the whole chain of frames only when unknown code really has to be executed. The difficulty: `__del__` when an object disappears and thread switches also count as unknown code, and if one place is missed, the order of the frames gets messed up.
- Django's six groups of tests (4,577 items, 2027-01-01, quiet machine, not including the first compilation): 26.0 s compiled, 25.0 s interpreted, about 4% slower (9% slower before the improvement). Programs like this, where each function runs only a few times, do not get faster from compilation.
  - Typical work that is executed repeatedly gets faster: forms about 27% faster, requests about 30%, queries about 19%, saving about 14%; template output and reading are the same (after the optimisation of frequently used functions).
  - Programs with many small functions lose out: when the interpreter calls an interpreted function it need not leave its own loop, while calling a compiled function goes through one C call. Later small functions could be inlined directly at compile time.

## Only frequently used functions are optimised

A program without types is compiled at import in the fastest way, without optimisation. Each function counts (one call and one loop iteration each count as one), and when the program ends, the functions with more than 200,000 are recorded; the next time that module is loaded, only these functions are optimised. So a program reaches full speed only from its second execution, and a single very long execution currently gets no benefit. The count is changed with `FASTPY_OFTEN`; 0 means no counting. `FASTPY_LEVEL=1` optimises everything from the start; the standard library is compiled this way at installation.

Compile time of 682 functions of the standard library: 0.8 s without optimisation, 1.9 s with 5% optimised, 4.3 s with everything optimised.

Time per loop iteration (ns, 2027-01-01, after optimisation; interpreted is the same executable, without PGO, slower than the distribution build):

| | Interpreted | Before the improvement | Now |
|---|--:|--:|--:|
| Empty `for` | 5.6 | 9 | 3.6 |
| `s += 1` | 13.5 | 20 | 9.5 |
| `while` counting | 11.5 | 11 | 7.3 |
| Floating-point sum | 13 | 19 | 9.2 |
| `l[1]` | 8.5 | 14 | 9.4 |

Before the improvement it was slower than interpretation, for three reasons: the machine code was not optimised at all; the run-time library was built without `NDEBUG`, so the checks in the CPython headers were done every time; and the creation and release of integers and floats did not use CPython's free lists directly.

## Known limitations

- Security fixes only go up to 3.14.11 (the latest official version as of 2027-01-01). Every later CPython release has to be followed by an upgrade, see [Upgrading CPython](#upgrading-cpython).
- No `dbm.ndbm` (headers were missing at build time).
- For functions compiled with `exact`, the `f_locals` of the frame is empty; `type(f)` is not `function`.
- When the pattern of a `case` itself raises an exception, the traceback shows the line of the `match`.
- Turning on tracing or monitoring from inside an attribute or operator: the outer compiled functions catch up only at the next call, next loop iteration or exception, and the events in between are not reported. The result of the program is not affected.
- No PGO/LTO was done, so the interpreted part is slower than the distribution's CPython and cannot be used to compare speed.
- Tested only on x86-64 Linux.

## List of modifications

| Modification | Content |
|---|---|
| [0001](../../cpython/patches/0001-share-code-with-extra-data.patch) | Code objects with extra data can be shared with other interpreters. The addresses of the compiled machine code are kept in the extra data |
| [0002](../../cpython/patches/0002-enter-frame-with-exception.patch) | The interpreter can take over a function that is "raising an exception". Used when tracing is turned on midway through execution |
| [0003](../../cpython/patches/0003-returns-of-python-functions.patch) | Returns of compiled Python functions are no longer reported as returns of C functions |
| [0004](../../cpython/patches/0004-run-compiled.patch) | The compiler is enabled at startup, and the main program is compiled too. Turned off with `FASTPY=0` or `-X fastpy=0` |
| [0005](../../cpython/patches/0005-deep-recursion.patch) | After three quarters of the C stack is used, the interpreter executes in its own loop instead, consuming no more C stack. Recursion can reach 400 thousand levels |

For installation and use in a uv project, see [Using it in a uv project](uv.md).

Build: `bash cpython/build.sh` (about one minute, the result is in `.cache/cpython/own/py`; `PLAIN=1` is the version without modifications). The compiler still works on unmodified CPython, only without the parts that the modifications bring.

## Source code

`Python-3.14.4.tar.xz`, from python.org, SHA-256 `d923c51303e38e249136fc1bdf3568d56ecb03214efdef48516176d3d7faaef8`, the same as recorded in the official signature file. Unpacked in `.cache/cpython`.

How it is built (without any modification): `configure --prefix=.cache/cpython/py --with-computed-gotos`, without PGO/LTO, so the interpreter is slower than Ubuntu's and cannot be used to compare speed. The environment is in `.cache/cpython/env`.

2026-12-30: the compiler can be installed on it without changes, our own 5 test groups pass, and in 7 of the official tests (`test_json`, `test_dict`, `test_re`…), 1,021 items in total, the results are the same before and after compilation.

## Upgrading CPython

On 2027-01-01 we upgraded from 3.14.4 to 3.14.11, adding the security fixes of the period in between. `Python-3.14.11.tar.xz` comes from python.org; the SHA-256 is written in `cpython/build.sh` and is the same as recorded in the official SPDX file.

- The 5 patches apply without changes.
- Two bytecodes changed behaviour, and the compiler follows according to the version: `SET_FUNCTION_ATTRIBUTE` makes the `__qualname__` of `__annotate__` carry the function name (from 3.14.5); `SET_ADD` raises `TypeError` when it meets an object that is not a set (from 3.14.8; before that it crashed).
- The garbage collector changed from incremental back to generational. We use it only through the headers, so recompiling is enough.

| Check (run with everything compiled) | Result |
|---|---|
| Official tests of CPython 3.14.11 | 27 of 48,877 items fail, the same 6 modules and the same number of items as with 3.14.4 (names not compared item by item) |
| Django 6.1.4 | 19,749 items, the same as interpreted |
| 20 packages, compared with Ubuntu's 3.14.4 | 26 items differ, none caused by compilation: `urllib3` 21 (the control group fails), `rich` 3 (2 are set order, 1 is the control group failing), `six` 1 (missing `dbm.ndbm`), `typing_extensions` 1 (the new version changed `typing.Literal`, the same when interpreted) |

When running the official tests, the path of the temporary directory must be short: if it is too long, `test_forkserver_requires_writeable_tempdir` of `multiprocessing` fails, the same when interpreted.

After installation, also run `tests/test_free_calls.py` and `tests/test_free.py`: whether CPython's internal functions need the GIL also changes between minor versions.

Steps: change the version and hash in `cpython/build.sh`, compare the differences in `Python/bytecodes.c`, build and test in another directory, and replace `own` only after it passes.
