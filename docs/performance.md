# Performance

**English** | [繁體中文](zh-TW/performance.md)

## In short

- Functions with types that do arithmetic, loops, and work on single items of lists, strings or objects: often 10 to 100 times as fast as CPython, typically one to five times the time of C.
- Functions that mostly call methods of `str` and `dict`, such as counting words or formatting a table: 1.2 to 1.5 times as fast. CPython does this in C already. They gain from [threads](threads.md) instead.
- Programs without types: about the same as CPython.
- Time spent in C libraries, in the network or on the disk does not change.

## Official benchmark programs

![Running time of 21 official pyperformance results compared with C](images/speed.svg)

The same 21 results in numbers: times of C, smaller is better. The C programs do the same work, and the answers were compared.

| Program | CPython 3.14 | NoSorryPy | Exact mode |
|---|--:|--:|--:|
| meteor_contest | 42.3 | 5.72 | 5.66 |
| hexiom | 67.7 | 5.20 | 5.12 |
| nqueens | 85.4 | 4.63 | 5.38 |
| chaos | 93.3 | 4.42 | 4.10 |
| generators | 133 | 4.36 | 4.25 |
| float | 36.4 | 3.59 | 3.42 |
| scimark_sor | 358 | 3.00 | 3.11 |
| deltablue | 24.4 | 2.92 | 3.21 |
| richards_super | 102 | 2.74 | 4.18 |
| richards | 94.2 | 2.71 | 4.23 |
| raytrace | 237 | 2.51 | 3.26 |
| spectral_norm | 182 | 2.19 | 2.18 |
| fannkuch | 18.2 | 2.11 | 2.19 |
| scimark_lu | 1161 | 1.75 | 2.04 |
| go | 17.4 | 1.68 | 2.07 |
| scimark_sparse | 155 | 1.52 | 1.51 |
| scimark_fft | 241 | 1.43 | 1.48 |
| nbody | 20.1 | 1.31 | 1.30 |
| barnes_hut | 54.7 | 1.22 | 1.16 |
| scimark_monte_carlo | 40.7 | 0.84 | 0.84 |
| pidigits | 4.2 | 0.77 | 0.77 |
| **Median** | **85.4** | **2.51** | **3.11** |
| **Geometric mean** | **72.1** | **2.32** | **2.50** |

How to read this:

- One machine (AMD Ryzen AI MAX+ 395), 2027-01-01. Repeated runs differ by about 10%.
- These 21 are the programs of the suite that are pure Python. The other 100 or so mostly measure C libraries, `asyncio`, template engines and start-up; NoSorryPy does not speed them up.
- The types were added by our inference tool after watching one run. CPython ran the untouched originals.
- Compiling is not included.

Do it yourself, in a clone with `pyperformance` installed:

```bash
python benchmarks/pyperf/against_c.py
```

## Compared with PyPy

In December 2026, with annotations written by hand, 14 of the 21 were faster than with PyPy 3.11 and 7 slower; the geometric mean was 1.45 times as fast. PyPy needs no annotations. It is better at programs that make and throw away many objects.

## Compiling takes time too

| | |
|---|---|
| The first run ever, with a small function | about 8 s, most of it for the C runtime |
| A new small function | a fraction of a second |
| Some hundred lines, exact mode | 0.4 to 12 s |
| Later runs | from the cache |
| Starting a program with `python -m fastpy.core run` | about 30 ms more than `python` |

Compiled code is kept in the cache. In exact mode a part of the analysis is repeated in each process.

## Make a program faster

1. **Look whether it is compiled at all**: `FASTPY_VERBOSE=1`.
2. **Compile the whole loop, not only what is called in it.** A call from Python into a compiled function costs about as much as any Python call.
3. **Let compiled functions make the lists.** An ordinary `list` from Python is converted on every call, about 10 ns for each item. A list that came from a `@native` function is used as it is. For large data, use an array and [`buffer`](buffers.md).
4. **Use `@native` classes** for objects in inner loops, not ordinary ones.
5. **Avoid `object`** and parameters without types: Python does that work.
6. **Try premises**: `python -m fastpy.core suggest prog.py`, see [Checking and proving](checking-and-proving.md#premises-what-you-know-and-the-compiler-does-not).
7. **Several jobs at once?** Use [threads](threads.md).

When you measure, let the function run once before you start the clock. Differences of 10 to 30% in a single small loop can come from nothing but the place of the machine code in memory; this also happens with C.
