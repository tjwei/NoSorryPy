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

| Program | CPython 3.14 | PyPy 3.11 | NoSorryPy | Exact mode |
|---|--:|--:|--:|--:|
| meteor_contest | 47.6 | 25.7 | 6.03 | 6.69 |
| hexiom | 68.9 | 18.2 | 5.54 | 5.55 |
| chaos | 107 | 7.51 | 5.23 | 5.01 |
| nqueens | 88.2 | 21.1 | 5.11 | 6.03 |
| generators | 150 | 125 | 4.74 | 4.85 |
| deltablue | 31.4 | 2.35 | 3.21 | 3.11 |
| richards | 95.1 | 2.74 | 3.16 | 4.52 |
| float | 37.6 | 4.71 | 3.13 | 3.86 |
| richards_super | 121 | 3.21 | 3.12 | 5.04 |
| raytrace | 260 | 11.4 | 2.78 | 4.20 |
| scimark_sor | 333 | 2.36 | 2.73 | 2.55 |
| fannkuch | 19.6 | 4.48 | 2.38 | 2.62 |
| spectral_norm | 230 | 6.84 | 2.24 | 2.37 |
| scimark_sparse | 171 | 2.95 | 2.02 | 1.63 |
| scimark_lu | 1078 | 10.2 | 2.01 | 2.47 |
| go | 18.7 | 5.47 | 1.92 | 2.35 |
| scimark_fft | 288 | 4.39 | 1.72 | 1.57 |
| barnes_hut | 67.9 | 10.3 | 1.50 | 1.62 |
| nbody | 21.1 | 2.21 | 1.44 | 1.57 |
| pidigits | 4.59 | 3.51 | 0.89 | 0.87 |
| scimark_monte_carlo | 48.6 | 2.36 | 0.37 | 0.38 |
| **Median** | **88.2** | **4.71** | **2.73** | **2.62** |
| **Geometric mean** | **79.4** | **6.45** | **2.46** | **2.71** |

How to read this:

- One machine (AMD Ryzen AI MAX+ 395), 2027-01-02. Repeated runs differ by about 10%.
- These 21 are the programs of the suite that are pure Python. The other 100 or so mostly measure C libraries, `asyncio`, template engines and start-up; NoSorryPy does not speed them up.
- The types were added by our inference tool after watching one run. CPython and PyPy ran the untouched originals; PyPy got 3 seconds to warm up.
- Compiling is not included.
- C was compiled with `gcc -O3 -march=native`. That `scimark_monte_carlo` is faster than C says something about gcc: clang, which has LLVM as its back end like NoSorryPy, brings the same C program to our time.

Do it yourself, in a clone with `pyperformance` installed:

```bash
python benchmarks/pyperf/against_c.py
```

## Compared with Node.js, Numba and PyPy

![Mean running time of 12 small programs compared with C](images/languages.svg)

The picture shows the 12 programs that all of them have; the table also has `binarytrees`.

Thirteen small programs, each with the same algorithm and the same data in every language. The numbers are times of C, smaller is better; the best ones, and those within 5% of it, are bold.

| Program | NoSorryPy | Numba 0.64 | Node.js 22 | PyPy 3.11 | CPython 3.14 |
|---|--:|--:|--:|--:|--:|
| fib: calls | **0.82** | 1.71 | 3.77 | 3.33 | 30.5 |
| collatz: integers | 1.10 | **0.74** | 1.36 | 1.61 | 34.3 |
| nqueens: bits, recursion | 1.76 | **1.67** | 3.38 | 15.2 | 117 |
| fannkuch: list of integers | **1.04** | **1.01** | 1.15 | 2.23 | 17.0 |
| nsieve: list of flags | **1.01** | **0.97** | 1.56 | 6.67 | 24.3 |
| mandelbrot: floats | **0.99** | **0.99** | 1.05 | 1.18 | 37.0 |
| nbody: objects of floats | **1.04** | 1.10 | 1.11 | 3.10 | 60.3 |
| spectral: floats, calls | 2.30 | **2.18** | **2.25** | 6.93 | 192 |
| matmul: list of lists | **1.00** | **0.96** | 2.46 | 2.12 | 52.7 |
| levenshtein: strings | 1.18 | **0.75** | 2.53 | 6.42 | 104 |
| quicksort: list, recursion | **1.14** | **1.13** | 1.48 | 1.75 | 12.4 |
| binarytrees: many small objects | **0.24** | – | 0.55 | 0.50 | 8.14 |
| wordcount: dict of strings | **1.23** | 33.7 | 3.34 | 3.80 | 5.51 |
| Geometric mean without binarytrees | 1.17 | 1.50 | 1.92 | 3.44 | 37.6 |

**`binarytrees`** makes and throws away many small trees. The C program calls `malloc` and `free` for each node. NoSorryPy proves that a whole tree can go at once, and takes its memory back in one step; the source is unchanged. C that does the same by hand takes about 1.2 ms, NoSorryPy about 2.

**Where we lose:** Numba is faster at `collatz` and `levenshtein`. PyPy is faster at following long chains of objects: a linked list that is built, turned round and added up (`b_linkedlist.py`, not in the table) takes it 1.3 ms, NoSorryPy 1.5, C 2.2. PyPy also wins at three of the official programs: `deltablue`, `richards` and, by a little, `scimark_sor`. In `deltablue`, objects point at each other in circles and hang on variables of the module, so that they are left to CPython's garbage collector.

What to know about the others:

- **Node.js** and **PyPy** need no type annotations. Integers of JavaScript are exact up to 2⁵³ only.
- **Numba** is a compiler for numeric code on NumPy arrays. We rewrote the programs with arrays for it, as its users do. Integers beyond 64 bits silently wrap around; with us they raise an error, or in exact mode give Python's answer. Dicts of strings are not what it is made for. `binarytrees` was not written for it.
- **PyPy** and **CPython** ran the same file as NoSorryPy.
- Each got time to warm up, and the best run counts. Compiling is not included. All answers were the same as those of C.

On the 21 official programs above, NoSorryPy is 2.4 times as fast as PyPy on average (geometric mean). 17 are faster; `deltablue`, `scimark_sor` and `richards` are slower by 13 to 46%, and `richards_super` is the same within the error of measurement.

```bash
NODE=node PYPY=pypy3 python benchmarks/languages/compare.py
```

## Compiling takes time too

| | |
|---|---|
| The first run ever, with a small function | about 8 s, most of it for the C runtime |
| A new small function | a fraction of a second |
| Some hundred lines, exact mode | 0.4 to 12 s |
| Later runs, some hundred lines | 0.1 to 3.5 s |
| Starting a program with `python -m fastpy.core run` | about 30 ms more than `python` |

Machine code is kept in the cache. The analysis of the source is repeated in each process: that is what later runs still need time for.

## Make a program faster

1. **Ask what is in the way**: `python -m fastpy.core explain prog.py arguments` runs the program once and then names, for each `@native` function, the lines in loops where Python still does the work, lists and dicts that take longer to convert than to use, calls that Python had to finish, and functions that are not compiled, with the reason. `--threads` adds why a function holds the GIL.
2. **Compile the whole loop, not only what is called in it.** A call from Python into a compiled function costs about as much as any Python call.
3. **Let compiled functions make the lists.** An ordinary `list` from Python is converted on every call, about 10 ns for each item. A list that came from a `@native` function is used as it is. For large data, use an array and [`buffer`](buffers.md).
4. **Use `@native` classes** for objects in inner loops, not ordinary ones.
5. **Avoid `object`** and parameters without types: Python does that work.
6. **Try premises**: `python -m fastpy.core suggest prog.py`, see [Checking and proving](checking-and-proving.md#premises-what-you-know-and-the-compiler-does-not).
7. **Several jobs at once?** Use [threads](threads.md).

When you measure, let the function run once before you start the clock. Differences of 10 to 30% in a single small loop can come from nothing but the place of the machine code in memory; this also happens with C.
