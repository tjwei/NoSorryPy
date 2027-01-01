# Using it in a uv project

*Translation of the [original in Traditional Chinese](../zh-TW/uv.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

There are two ways to use it. The first is the goal; the second is for people who do not want to change their Python.

## 1. Using our own Python

All programs are always compiled and then run, and project settings do not need to change.

```bash
bash cpython/build.sh
```

```bash
bash cpython/install.sh
```

The first line builds CPython 3.14.11 from the official source plus [our changes](own-cpython.md) (about a minute); the second puts the compiler into its standard library and compiles the whole standard library (about a minute and a half).

Point to it in the project:

```bash
uv python pin path/to/NoSorryPy/.cache/cpython/own/py/bin/python3.14
```

After that `uv add`, `uv sync` and `uv run` work as usual. The path is written into `.python-version`, so that file is not suitable for a repo that will be shared; uv's version file does not accept custom names.

- Third-party packages are compiled on first import, the result is stored in `~/.cache/fastpy`, and afterwards it is loaded directly.
- To skip compilation for a while: environment variable `FASTPY=0`, or `python -X fastpy=0`.
- To see what was compiled: `FASTPY_REPORT=1`.
- Native `int`: `from fastpy import native` works directly, with no dependency to add.
- The bundled LLVM is kept in a private directory. A project can install its own `llvmlite` (for numba, for example), and the two do not affect each other.

## 2. Installing it as an ordinary package

On an unmodified CPython 3.14:

```bash
uv add path/to/NoSorryPy
```

`@native` is usable at once. To have the whole program compiled and then run, use `python -m fastpy.core run main.py`. At run time `gcc` is needed to compile a C program once (with the first way it is already compiled).

Without the CPython changes, the differences are: compiled functions cannot be sent to subinterpreters; when a debugger is turned on in the middle of an exception being raised, it misses the events from that level onwards; very deep recursion exhausts the C stack earlier; `sys.monitoring` reports one extra "C function returned" for compiled functions.
