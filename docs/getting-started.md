# Getting started

**English** | [繁體中文](zh-TW/getting-started.md)

## What you need

- Linux on x86-64. macOS, Windows and ARM have not been tested.
- CPython 3.14, the ordinary build with the GIL.
- `gcc`, which compiles a small C runtime once.
- [uv](https://docs.astral.sh/uv/) or pip.
- Lean 4, only if you want to check proofs yourself.

## Install

In a uv project (pin the version, because uv may pick a newer Python, for which nothing is compiled):

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

With pip, in a virtual environment:

```bash
pip install git+https://github.com/tjwei/NoSorryPy
```

The only dependency is `llvmlite`, which brings LLVM along.

## Compile the first function

```python
# collatz.py
from fastpy import native


@native
def longest(limit: int) -> int:
    best = where = 0
    for start in range(1, limit):
        n, steps = start, 0
        while n != 1:
            n = n // 2 if n % 2 == 0 else 3 * n + 1
            steps += 1
        if steps > best:
            best, where = steps, start
    return where


print(longest(300_000))
```

```bash
uv run python collatz.py
```

It prints `230631`. What happened:

1. On the first call, the types were checked and the function was compiled, together with the `@native` functions that it uses.
2. Inside, `n`, `steps` and `start` are machine integers, not Python objects. That is where most of the speed comes from.
3. The machine code was saved. The next run starts at once.

**Annotate every parameter.** Local variables get their types by themselves; only an empty list or dict sometimes needs help: `xs: list[int] = []`.

## Programs that already have annotations

They need no change at all. This compiles every function at module level whose parameters are all annotated:

```bash
uv run python -m fastpy script.py
```

## Check before you run

```bash
uv run python -m fastpy.core check collatz.py
```

This reports misspelt names, wrong arguments and types that do not fit, all at once, without running anything.

## When something goes wrong

**It is not faster.** Ask what stayed in the interpreter:

```bash
FASTPY_VERBOSE=1 uv run python collatz.py
```

A line such as `[fastpy] interpreting careful: TryStar (line 7)` names the function and the syntax that is not supported. The answer is right anyway: Python ran that function.

If everything is compiled, maybe most time goes into converting arguments. An ordinary Python `list` has to be turned into a native one on each call. See [Performance](performance.md#make-a-program-faster).

**`OverflowError: native int overflow`.** A number did not fit in 64 bits. Use [exact mode](language.md#exact-mode), which lets Python go on from there.

**`NotProved`.** You asked for a guarantee, and the compiler found no proof. The message names the line. See [Checking and proving](checking-and-proving.md).

**Is it a mistake of the compiler?** Run the program without it, and compare:

```bash
FASTPY_MODE=off uv run python collatz.py
```

If the answers differ, please open an [issue](https://github.com/tjwei/NoSorryPy/issues) with the function and the arguments. The known differences are listed under [Status and limits](status.md#where-it-differs-from-python).

**Start afresh.** All compiled code is in `~/.cache/fastpy` (in `.cache` of the source, if you work in a clone). You can delete it at any time.

## Next

- [The language](language.md): what you can write in a compiled function
- [Ways to run a program](running-programs.md): compile a whole program, or a whole Python
