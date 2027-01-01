# Ways to run a program

**English** | [繁體中文](zh-TW/running-programs.md)

| | Change to the program | What gets faster |
|---|---|---|
| [`@native`](#native-on-single-functions) on single functions | one line for each | these functions, often much |
| [`python -m fastpy`](#a-program-with-annotations) | none | all functions with annotations |
| [`python -m fastpy.core run`](#a-whole-program-without-annotations) | none | little: everything is compiled, but without types |
| [our own CPython](#our-own-cpython) | none | as above, for everything that you run |

## `@native` on single functions

See [Getting started](getting-started.md). This is the usual way.

## A program with annotations

```bash
python -m fastpy script.py arguments
```

The same as `@native` on every function at module level whose parameters are all annotated.

## A whole program, without annotations

Every module is compiled when it is imported: yours, the packages you use, and the standard library. The source stays as it is.

```bash
python -m fastpy.core run script.py arguments
```

```bash
python -m fastpy.core run -m some_module
```

The first run is slow, as everything is compiled: about 6 seconds for a program of a few lines. Compile ahead of time, with all optimisations:

```bash
python -m fastpy.core build -j 4 stdlib numpy app/
```

**Do not expect more speed from this.** Without types, programs run at about the speed of CPython, from a few per cent slower to 30% faster for simple loops, and start somewhat later. What it gives you is one way to run everything, in which the functions with types are fast.

It is compatible: 230 PyPI packages and the 19,749 tests of Django gave the same results as in the interpreter. Tracebacks, debuggers, `sys._getframe` and logging work as usual. See [Status](status.md).

## uv projects

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

Then `@native` works, and `uv run python -m fastpy.core run main.py` compiles everything.

## Our own CPython

CPython 3.14.11 with five small patches and the compiler built in. Whatever you start with it is compiled.

```bash
bash cpython/build.sh
```

```bash
bash cpython/install.sh
```

Run these in a clone of the repository. The first downloads the source from python.org and builds it in about a minute, the second compiles the standard library in about a minute and a half. You need the usual development packages for building CPython.

Use it in a uv project:

```bash
uv python pin /path/to/NoSorryPy/.cache/cpython/own/py/bin/python3.14
```

The path is written to `.python-version`, so do not share that file.

- Packages are compiled when they are first imported.
- Switch the compiler off: `FASTPY=0`, or `python -X fastpy=0`.
- See what was compiled: `FASTPY_REPORT=1`.

Compared with an unpatched CPython: debuggers that are switched on in the middle of a call see everything, and recursion can go deeper. It is built without PGO and LTO, so the parts that are interpreted are slower than in the Python of your distribution.

## Types in a separate file

To make functions of a package native without changing it, describe them in a stub file `HINTS/package/module.pyi`, and set `FASTPY_HINTS=HINTS`:

```python
# hints/yt_dlp/aes.pyi
def sub_bytes(data: list[int]) -> list[int]: ...
```

Functions whose parameters are all annotated there are compiled with native types when you start the program with `python -m fastpy.core run`. Examples are in [`fastpy/hints`](../fastpy/hints).
