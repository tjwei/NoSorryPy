# Experiment: how much speed can be recovered automatically for unannotated programs

*Translation of the [original in Traditional Chinese](../zh-TW/untyped-experiment.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

Updated 2026-12-28. The original annotated programs were not changed; `benchmarks/untyped/plain` holds copies with the types removed.

## Results

### Our own 45 benchmarks

The 44 programs whose answers are the same, as a multiple of CPython speed (geometric mean):

| Version | Times as fast as CPython |
|---|--:|
| No annotations, object mode | 1.06 |
| Automatic inference, answers guaranteed to be the same as Python (`exact`) | 26.4 (1.5 before range inference was done) |
| Automatic inference, raises an exception on overflow | 26.8 |
| Hand annotation | 31.3 |

- Compared one by one with the hand annotations, 261 items: 247 are the same, 13 differ, 1 was not found. Most differences are that inference gives `Packet | None` where a person wrote `Packet`.
- The gap between the inferred and the annotated versions comes almost entirely from `hash`. It does arithmetic modulo 2^64. A person wrote `u64`; automatic inference cannot derive that.
- With the inferred types, `pidigits` raises `OverflowError`, because it really needs big integers.
- In the `exact` version, `hash` is the only one of the 44 programs in which no function can be compiled (it needs 64-bit unsigned numbers). `pidigits` gives the correct answer in the `exact` version, at the same speed as CPython.

### The official pyperformance, not written for our compiler

17 original programs, 21 items. First run once to observe the types passed in from outside, then infer.

#### Compared with C (the goal)

The goal is C. CPython is only used to check the answers and mark the starting point. All 21 items were rewritten in C (`benchmarks/pyperf/ref_official.c`; structs, arrays, 64-bit masks for small sets, GMP for big integers), and the answer of every version must be the same as C. `÷ C` is the multiple of the time taken; smaller is better, and 1 is the speed of C. A rerun takes about one minute: `python benchmarks/pyperf/against_c.py -j 4`.

| Program | C (ms) | CPython (ms) | Default (ms) | `exact` (ms) | CPython ÷ C | Default ÷ C | `exact` ÷ C |
|---|--:|--:|--:|--:|--:|--:|--:|
| meteor_contest | 1.21 | 51.1 | 7.35 | 7.3 | 42.3 | 6.09 | 6.05 |
| nqueens | 0.502 | 40.2 | 2.63 | 2.76 | 80.1 | 5.25 | 5.5 |
| hexiom | 0.0385 | 2.49 | 0.193 | 0.211 | 64.6 | 5.01 | 5.47 |
| chaos | 0.278 | 27 | 1.29 | 1.27 | 96.9 | 4.62 | 4.56 |
| generators | 0.118 | 17.3 | 0.49 | 0.558 | 147 | 4.17 | 4.74 |
| sor | 0.157 | 56.7 | 0.581 | 0.523 | 360 | 3.69 | 3.32 |
| float | 0.917 | 32.2 | 3.38 | 3.23 | 35.1 | 3.69 | 3.52 |
| deltablue | 0.0439 | 1.21 | 0.15 | 0.134 | 27.7 | 3.42 | 3.06 |
| richards_super | 0.204 | 21.3 | 0.695 | 0.656 | 105 | 3.41 | 3.21 |
| richards | 0.212 | 19.3 | 0.641 | 0.659 | 91.3 | 3.03 | 3.11 |
| raytrace | 0.487 | 119 | 1.32 | 1.38 | 245 | 2.71 | 2.82 |
| fannkuch | 9.96 | 185 | 23.8 | 23.8 | 18.6 | 2.4 | 2.4 |
| spectral_norm | 0.244 | 48.4 | 0.575 | 0.605 | 198 | 2.35 | 2.47 |
| lu | 0.0375 | 42.9 | 0.0731 | 0.0815 | 1143 | 1.95 | 2.17 |
| go | 3.28 | 55.7 | 6.06 | 6.82 | 17 | 1.85 | 2.08 |
| sparse_mat_mult | 0.012 | 1.99 | 0.0212 | 0.02 | 165 | 1.76 | 1.66 |
| fft | 0.51 | 131 | 0.791 | 0.798 | 257 | 1.55 | 1.56 |
| nbody | 2.09 | 42.3 | 2.99 | 3 | 20.2 | 1.43 | 1.44 |
| barnes_hut | 6.79 | 410 | 9.36 | 9.27 | 60.3 | 1.38 | 1.36 |
| monte_carlo | 0.688 | 30.6 | 0.629 | 0.633 | 44.4 | 0.914 | 0.92 |
| pidigits | 27.2 | 115 | 22.5 | 22.3 | 4.23 | 0.827 | 0.821 |
| **Geometric mean** | | | | | **74** | **2.55** | **2.57** |
| **Median** | | | | | **80.1** | **2.71** | **2.82** |

- **"As fast as CPython" has never meant that it is good enough.** At the first comparison (default took 11.2 times the time of C, `exact` 8.5 times), meteor ran at about the speed of CPython but was 48 times away from C. pidigits also ran at the speed of CPython and was 4.5 times away from GMP.
- Later a check for "something in use gets replaced in the middle of execution" was added ([README](readme-2027-01-01.md)). The times of the other programs showed no measurable change. At the same time we found that every write to a module variable had to scan the whole watch table. After changing to a hash, `go` in `exact` dropped from 18.7 to 12.2 ms, even faster than the default mode.
- Among the items, 11 are within 3 times in default mode. The farthest are meteor_contest, hexiom, nqueens and chaos (about 5–6.4 times).
- The table above is one run of the sixth round on 2026-12-30 (two programs running at the same time). What changed is mainly raytrace (3.4/3.6 → 2.71/2.82). The fifth round was 2.59/2.59. The fourth round, measured twice, was 2.60/2.60 and 2.61/2.61 (default/`exact`), with no measurable change in the mean; the only change in that round was go (2.0/2.2 → 1.9/2.1). The second round on the same day was 2.93/2.92, and the day before was 4.19/4.19. Compared with the table of the second round: raytrace 5.0 → 3.4, go 3.2 → 2.0, nbody 1.8 → 1.5. During the second-round measurement the CPU reached 98 °C, so we compare multiples, not milliseconds.
- There is about a 10% difference between reruns. The C versions are written directly from the original algorithms, not tuned to the limit. The official sor and sparse use data that is all zeros, so their power to check the answers is weak.

**Second round of 2026-12-30**:

- `class X(list): pass` has native access; deltablue benefits (measured alone, the time dropped to 0.60–0.63).
- nqueens: integers from -5 to 256 are fixed objects in CPython, so boxing became a table lookup; `z[i:] = z[i+1:] + z[i:i+1]` moves the cells one by one directly.
- When `exact` meets a type other than the annotated one, it now hands over to Python instead of raising `TypeError`. Removing each protection one at a time makes the tests fail.
- **Caught a regression we had caused ourselves**: nbody in `exact` went for a while from 3.5 to about 100 ms. Nested unpacking could not be taken over, so the whole function was left to Python. The answers were still correct, so no test found it. At the time we only compared with the previous copy, and that one was already slow. Now `tests/test_official_types.py` records which functions of the official programs stay in Python.
- **Caught an old bug that crashes**: `zip(list, generator)`, where the generator empties the list midway.
- `a, *b = x` enters the new pipeline (assignment, `for`, comprehensions, nested). While writing the tests we found that the function was listed as "compiled" but every call was answered by Python: when an ordinary list was passed to a `list[int]` parameter, the entry mistook `p, q = a` as `a` escaping. Fixed; the new tests count the calls really answered by machine code.

**Third round of 2026-12-30**:

- New step `borrow`: no more reference count increments and decrements for objects that someone else already holds ([theorem library](theorems.md)).
- **Caught an old bug that gave wrong answers even in `exact`**: when an ordinary `list[int]`, `list[list[int]]` or `dict[int, int]` was passed into a compiled function, a copy was used and written back only on return. If other code during execution (an ordinary function being called, a replaced `sys.stdout`, `__del__`) looked at or changed the same list, the two sides disagreed. Now a copy is used only when the function cannot possibly run unknown code; otherwise Python executes it. `time`, `math`, `bisect`, `print` to an ordinary file and `append` to a global list are known to be harmless; each call confirms that they have not been replaced. Test: `tests/test_shared_lists.py`.
- Lists that need no conversion (for example `list[object]`) are no longer copied. Before, the copy made objects removed from the list disappear a bit later, so the order of `__del__` differed from Python. This was found after `__del__` was added to the fuzz test of `borrow`.

- The bug in `borrow` itself was caught by an existing test, not by the fuzz test written for it: `x = l.pop(0)` first puts the item into a protection slot, deletes it from the list, and then used the temporary value directly, but by then no reference was holding it up. `test_sublist` gave a different answer and `test_ducks` crashed. The theorem was not wrong; the compiler failed to check "uses that do not go through a variable". The fuzz test got this kind of shape afterwards.
- The compile cache had no upper limit and had grown to 16 GB. Now when it exceeds 1000 MB, the entries unused for the longest time are thrown away.

**The four farthest items** (2026-12-28, multiple of the time of C, default/`exact`):

| Program | Before | After | Method |
|---|--:|--:|---|
| lu | 34/31 | 1.9/1.8 | A `__getitem__` with only one `return` is computed in place; fields of objects that do not change in a loop are checked only once, with the check placed outside the loop |
| nqueens | 44/46 | 11/11 | New annotation `tuple[int, ...]`; `len(set(...))` counts with a 64-bit window without building the set; read-only slices are not copied; `yield` saves only the variables still needed |
| raytrace | 56/100 | 19/25 | When the receiver is `object`, compare the class first and then call the compiled method directly; methods with a fixed answer such as `isPoint()` are decided at compile time; attributes written after the class, such as `V.ONE = V(...)`, have types |
| generators | 80/78 | 52/60 | A chain of `yield from` jumps directly to the innermost one; the inner generators are created by the compiled code itself |

- In `exact` mode, when it meets `x.name(...)` of unknown type, it first assumes it is a method of a known class. If the guess is wrong, Python takes over from that line, and the module does not guess again after that.
- The remaining time of generators is in the generator protocol itself: every node needs to allocate, enter and release a generator object, about 70 ns per item, against about 1.3 ns in C. Later the content of the loop was made into a function that the generator calls directly, and each item dropped to about 6 ns (`push` in the [theorem library](theorems.md)). The loop of the official program was also not compiled at first, because `list[object]` and `list[int]` could not be compared; this has been added.
- What remains for raytrace is mainly that each vector allocates its own object. This was handled later; see below.

**raytrace: objects on the stack** (2026-12-29, 20/28 times the time of C → 8.7/8.8 times; 10 → 4.6 ms, `exact` 13.7 → 4.6 ms). There are two reasons:

- One 100×100 image allocates about 550 thousand objects, about 17 ns each, most of them thrown away immediately. The compiler now finds objects that nobody else can get hold of and reuses them in the function's own space (`stack` in the [theorem library](theorems.md)).
- `exact` spent about 4 ms more: `x = min(1, x)` in Python may give the integer `1` instead of `1.0`, so each image had 3711 handovers to Python. If `x` is afterwards only used in addition, subtraction, multiplication, division and comparison with floats, the result is no different, so there is no need to hand over.

Turning this part off (`FASTPY_STACK=off`) makes no difference on average for our own 45 problems (1.01, within noise). Among the official programs, those that clearly benefit are raytrace and chaos (10 → 7.6 times). About 60% of the remaining time is in `rayColour`: it first builds a list of tuples and then hands it to the next function to iterate. This part was also handled later; see below.

**raytrace: two loops merged into one** (same day, 8.7/8.8 → 5.7/6.0 times the time of C; on/off comparison on the same machine 4.7 → 3.0 ms). The list in `rayColour` is no longer built; each item is handed to the reading loop as soon as it is made. For the theorem and its conditions see `fuse` in the [theorem library](theorems.md). Among the 21 official items only raytrace uses it, our own 45 problems show no difference (1.00), and compile time does not change either. A manual merge tried first could reach 2.4–2.6 ms; we are currently still a little short of that.

**Where the remaining gap of raytrace comes from** (experiment of the same day, `benchmarks/raytrace_gap/`):

| Version | ms |
|---|--:|
| C (gcc/clang) | 0.49/0.66 |
| C, all objects boxed and accessed through pointers | 0.50/0.62 |
| C, plus reference counting, no inlining, rays kept inside the loop | 0.95/0.93 |
| **The C version rewritten line by line in Python, compiled by fastpy** (`as_c.py`) | **0.54** |
| The official original program, compiled by fastpy | 2.74 |

The optimisation of loops and arithmetic is already at the level of C, and storing data through pointers costs almost no time either. The gap comes from "temporary objects": vectors, rays, tuples, `float | None` and lists are made and thrown away all the time. Each image still has 37,508 heap allocations (`Point` and `Ray` passed across functions; C has 0), and runtime functions take about 28% in total. The original program also writes `Ray(p, l - p)` inside the loop, which does about 72,000 extra normalisations; lifting it out of the loop saves 0.2 ms.

**raytrace: borrowing across functions** (same day). The 37,508 heap allocations mentioned above are now 0: when `Point` and `Ray` are handed to another function they stay on the stack, and they are moved only when the function really needs to keep them (for the theorem and its conditions see `lend` in the [theorem library](theorems.md)). Interleaved measurement on the same machine: default 2.75 → 2.48 ms, `exact` 2.71 → 2.42 ms, about 10% less; about 5 times away from C. Compile time increases by 0–5%. The saving is less than the "runtime functions take 28%", because that 28% also includes the following parts, which are still there:

- `box_float` 18,691 times, `tuple` 5,409 times, list 5,336 times: the result of each intersection test, and the returned colour;
- `unbox_float` 40,617 times: taking numbers out of tuples;
- Although objects are no longer allocated, fields are still written to the stack and read back; they are not split into numbers passed in registers.
- Found an old crash: LLVM turns some loops into a 128-bit division, but nobody provided that function, so the program crashed outright. Fixed and added to the tests.

**From 4.2 times to 3.0 times** (2026-12-30, multiple of the time of C, default/`exact`):

| Program | Before | After | Method |
|---|--:|--:|---|
| monte_carlo | 16.4/15.7 | 0.9/0.9 | `array.array` fields and the random number generator are compiled directly, without going through ordinary objects |
| deltablue | 16.1/20.7 | 6.3/5.4 | Functions that used to stay in Python can also be compiled; class constants are computed at compile time |
| nqueens | 13.4/11.4 | 6.3/6.4 | Slices do not build a temporary list; small integers are read directly without calling a function; new lists reuse the ones just released |
| hexiom | 10.4/11.5 | 6.2/6.2 | Small lists do not build temporary objects |
| fannkuch | 4.9/4.9 | 2.3/2.3 | `x[:k + 1] = x[k::-1]` reverses in place |
| sor | 6.0/6.2 | 4.1/3.3 | A small function that does not touch the outside need not hold a reference first; the unrolling threshold was raised |
| go | 5.8/3.5 | 3.0/3.4 | Type narrowing during inference |

The `Ray(p, l - p)` in raytrace, which is the same in every iteration, is now done only once (`once` in the [theorem library](theorems.md), 2.88 → 2.64 ms). The total time to compile the six larger programs from scratch increased by about 4%.

Bugs fixed on the same day, all found by random comparison, where the answer or the order differed from Python:

- `p.h(f())`: when `f` replaces `h`, the old one should be used this time.
- The number of times `__bool__` is asked in forms such as `not not (p or q)`.
- In functions that fall back to the old engine (default mode only), when a variable got a new value, the old object did not disappear until the function ended.

**raytrace: the measured bottleneck** (2026-12-30). Sampling (recording the program position every millisecond) to see where the time goes: of 2.9 ms, about 2.2 ms is in compiled code, and Python allocation and release take only about 0.5 ms. So removing the `float | None` objects (theorem `bare`) makes only ±2% difference here; its benefit is elsewhere, see the [theorem library](theorems.md). One reason the C version is fast is that it computes `Ray(p, l - p)` (which includes a square root and a division) only once, outside the loop; the Python source redoes it every time. Moving it out by hand: 2.77 → 2.46 ms (about 11%). For the compiler to do this by itself, it must prove that nobody changes `p` or `l` inside the loop; this is the next candidate theorem.

**go and raytrace scaled up so that C takes 4–5 seconds** (2026-12-30, `benchmarks/big.py`). Small problems run only a few milliseconds and do not show the effects of caches, memory and long execution, so they were scaled up: go is 250 thousand 9×9 games, go19 is 50 thousand 19×19 games, raytrace is a 10000×10000 image. The answers of all three approaches are the same as C.

| Problem | C (s) | Default | `exact` | CPython |
|---|--:|--:|--:|--:|
| go | 4.4 | 9.1 (2.1 times) | 9.4 (2.1 times) | 76.0 (17 times) |
| go19 | 4.2 | 8.3 (2.0 times) | 8.4 (2.0 times) | 74.5 (18 times) |
| raytrace | 4.7 | 16.6 (3.5 times) | 16.9 (3.6 times) | 1246 (229 times) |

After the fifth round (integer `set`, random numbers, truth testing): go 8.4/9.2 s (1.9/2.1 times), go19 7.7/7.7 s (1.8 times), raytrace 16.7/16.8 s (3.5 times) (default/`exact`), with the same answers.

After the sixth round, raytrace is 14.05/14.62 s (2.8/3.0 times, default/`exact`) with the same answers; go has no measurable change.

- CPython was measured separately; the machine was busier then, and C raytrace took 5.44 s. Each multiple is computed with the C time measured in the same run.
- These are times after compilation. The first run also has to compile: go about 5.4 s (default) and 7.8 s (`exact`), raytrace about 4.5 s. go in `exact` previously took 12–13 s: a whole recompilation caused by one name has been removed, and functions that did not change are no longer recomputed when range analysis is redone (the generated program is the same). On a quiet machine, the old and new versions were measured alternately four times each, taking the fastest (problems of the official size): go `exact` 13.5 → 7.8 s; go default 5.3 → 5.2, and raytrace 7.3 → 7.1 (default) and 7.8 → 7.4 (`exact`), which are within the error.
- Before this round: go 2.8 times, raytrace 3.9 times.
- go: the speedup comes from reading and writing module variables in place, not making objects for the integers in a `set`, and using the compiled MT19937 directly for the core of `random` (`fastpy/core/late.py`, turned off with `FASTPY_LATE=off`).
- The remaining gap of go (earlier written as "mainly the counting of `Square.find`", corrected after measurement). The method is to remove one item entirely and see how much the time drops; 3000 games, 97 ms for us, about 53 ms for C:
  - Removing all counting of `Square`: about 10 ms less.
  - Replacing `set[int]` with a hand-written integer hash table: about 13 ms less. Python's `set` has to create an integer object for each number added, and also has to grow and clear the table.
  - Removing both, and letting `useful` return the truth value directly: about 70 ms, 1.3–1.4 times the time of C. This is the upper limit for these two items.
  - Done: integers are written directly into the table of the `set`, the functions of `random` use variable cells that receive notifications, and the truth of an integer is read directly from its digit count; together about 7% faster.
  - Tried and not adopted: handing the variable's reference directly to the return value at `return x` (the theorem is proved). The average over the 21 official programs differs by only 0.1–0.5%, within the error.
- raytrace: the speedup comes from splitting variables whose "value is a tuple or None" into one variable per item (theorem [`apart`](theorems.md), turned off with `FASTPY_APART=off`), and from not making objects for numbers in the merged loop.
- (Sixth round) raytrace 3.5 → about 2.6–2.8 times (across the small and the large problem and several measurements). First each cost was removed by hand to measure its upper limit, then we decided which to do:
  - The numbers of `array('B', [0] * n)` are written directly into the array without making each one an object: saves about 0.2 ms per image (about 1.7 ms per image in total).
  - `borrow` can be used on objects of unknown class (`list[object]`), and a rarely taken path in a loop no longer makes the whole variable lose its borrow. `once` proves in advance that nobody keeps the object, and each iteration only compares one counter. Together they save about another 0.2 ms.
  - Correction: we said earlier that "moving `Ray` out of the loop by hand saves about 5%". In fact `once` had already moved it out; that 5% was the per-iteration check and counting. Moving it out by hand now makes no difference.
  - Still remaining: the list of `visibleLights` is about 5%, and the merged loop compared with a hand-written loop is about 5–10%.
- (Sixth round) Tried and not done: having `Square.find` return the object without counting. It rewrites the `reference` field while recursing, and the existing proof method cannot prove that someone else still holds the returned object; the upper limit is also only about 10%.
- Earlier record (fifth round): the remaining time of raytrace: `rayColour` about 31%, `_lightIsVisible` about 29%. We tried removing the counting of the loop variables in these two places as well; the time showed no measurable change, so it was not kept. Moving `Ray` out of the loop by hand saves about 5%.

**Big integers** (`fastpy/core/rt_big.c`). Python's big integers are already not bad, but there is still room. pidigits is almost all "big × small ± big × small" and divisions whose quotient has only one digit, so a faster multiplication algorithm does not help. Method: merge `a*b + c*d` into one pass (AVX-512/AVX2, without producing the intermediate numbers); when the quotient is very small, look only at the top few digits; hand big × big and division to GMP (used only if it is found at run time; turned off with `FASTPY_GMP=0`). For 1000 digits of 30 bits: multiply-add 1471 → 306 ns, multiplication 175 → 23.5 µs, division 373 → 47 µs. pidigits dropped from 132 to about 25 ms, comparable to a C version calling GMP directly (with fewer intermediate results, so slightly faster; this does not mean it beats GMP itself). The execution order of the operators is unchanged, and custom `__mul__` and the like on objects are called as usual.

**`frozenset`** (`fastpy/core/rt_set.c`). It is now a native type. When all elements are integers from 0 to 63, `<=`, `-`, `&`, `len`, `min` and `in` look only at a 64-bit mask. The result of an operation at first has only the mask; the table is built only when it is to be iterated or handed to Python, and it is built by Python's own operations, so the iteration order is exactly the same as CPython. Other elements are handled by Python's functions, with no speedup. meteor: 48 times away from C → about 8 times. `set` does not have this method yet.

The comparison with C also found two language-independent gaps: spectral_norm in default mode (after `a = b = 0` they become floats, and the whole function was not compiled; 103 → 2.7 times) and sor (if the `__getitem__` of a subclass had a different type, it fell back entirely to object operations; 145 → 6.7 times).

#### Compared with CPython (earlier records)

After the fourth round of syntax (2026-12-28, best of two rounds, measured in the same batch):

| Program | CPython (ms) | Default | `exact` |
|---|--:|--:|--:|
| **Geometric mean** | | **7.3** | **9.5** |
| scimark_fft | 145 | 143 | 135 |
| scimark_sparse_mat_mult | 22.4 | 90 | 93 |
| spectral_norm | 52.4 | 2.2 | 83 |
| scimark_sor | 60.5 | 2.5 | 61 |
| richards | 22.0 | 30 | 28 |
| richards_super | 24.0 | 31 | 28 |
| barnes_hut | 464 | 43 | 42 |
| scimark_lu | 440 | 33 | 33 |
| nbody | 45.3 | 12 | 12 |
| chaos | 27.1 | 9.2 | 8.4 |
| float | 33.5 | 8.2 | 8.8 |
| hexiom | 2.7 | 6.3 | 6.5 |
| raytrace | 125 | 5.3 | 3.1 |
| nqueens | 84.8 | 4.2 | 3.9 |
| fannkuch | 193 | 3.7 | 3.7 |
| go | 61.2 | 3.3 | 3.1 |
| scimark_monte_carlo | 31.9 | 2.4 | 2.4 |
| deltablue | 1.2 | 1.9 | 1.3 |
| generators | 40.8 | 1.7 | 1.7 |
| pidigits | 121 | 1.0 | 1.0 |
| meteor_contest | 55.2 | 0.9 | 1.0 |

- The answers of the 21 items are the same as Python in both modes.
- **The mean is pulled up by a few items**: in `exact`, 5 items are over 40 times (fft, sparse, spectral_norm, sor, barnes_hut), and 4 items are under 2 times. The median is 5.3 times (`exact` 8.4 times), which is closer to what an ordinary program would see.
- The multiples of fft and sparse are large because in the original programs every element read and write goes through Python. We confirmed that the time grows in proportion to the amount of work, so the computation was not deleted. The same algorithm written in C is about twice as fast again (1.07 against 0.57 ms, 0.24 against 0.12 ms).
- Still slow: meteor depends on `frozenset`, and pidigits is big integers. sor in default mode is only 2.5 times, because the method of skipping a few subclasses must be able to fall back to Python, so only `exact` can use it. raytrace is lower than the 7 times of the second round; at that time the old engine compiled one copy for each actual type.

Fourth round of syntax: `classmethod`, `*args`/`**kwargs` parameters, a subclass's own field types, generators, non-constant default values, mixed types in `and`/`or`. Before this round it was 5.8 and 6.3 times. The largest increases were sor (`exact` 1.8 → 61), lu (1.7 → 33), nqueens (1.9 → 4) and go (`exact` 1.3 → 3.1).

Third round of syntax: `try`/`with`/`raise`, operations on `object`, `f(*xs)`, `array.array`, `isinstance` with a known answer. The inferrer was also changed to look at class families and later calls. When a parameter could be several unrelated classes but only one was seen in actual execution, that one is written (`Vector.dot` of raytrace).

The following are the records of the first two rounds. At that time 20 items had the same answers, and the geometric mean was about 2.9 times; the hand-annotated version was about 15 times (measured differently, so only a rough comparison is possible). The last column was measured in two rounds; fannkuch and barnes_hut differ a lot between the two rounds, so read only the order of magnitude.

| Program | At the start | First round of syntax | Second round of syntax |
|---|--:|--:|--:|
| Geometric mean | about 1.5 | 1.9 | 2.9 |
| barnes_hut | 39 | 28–41 | 21–28 |
| nbody | 1.1 | 12 | 12–13 |
| chaos | about 1 | 4 | 9 |
| float | 9 | 9 | 9 |
| raytrace | 4 | 4.6 | 7 |
| hexiom | 0.6 | 0.5 | 7 |
| richards, richards_super | about 1.3 | about 1.3 | 3.2–3.7 |
| fannkuch | about 1 | 2–3 | 2–4 |
| scimark_sor | about 1 | 0.9 | 3 |
| spectral_norm | 2 | 2 | 2 |
| scimark_monte_carlo, scimark_lu | about 1 | about 1 | 1.6–1.9 |
| The other 7 items | | about 1 | 0.9–1.3 |

- First round: module variables, default parameters, method aliases, functions as arguments, class attributes.
- Second round: `range` as a value, `print(end=, file=)`, common functions of `random` and `time`, `x = int(x)` changing the type, calling objects (`__call__`), `str(type(x))`, the `object` type, calling functions that are not compiled (when the result is not used).
- `object` means "any object": it can only be passed around, printed, tested for truth or `is None`. Parameters and fields whose type cannot be inferred use it, so the other parts of the same class are not invalidated along with them.
- pidigits also raises `OverflowError`.

In the second round, all 21 answers of the `exact` version were the same (including pidigits), with a geometric mean of 1.9 times (1.6 times before takeover from the middle was added; best of three rounds).

| Program | Default | `exact` | Reason for the difference |
|---|--:|--:|---|
| barnes_hut | 41 | 41–43 | Measured in the same round; 76–88 times was measured while the machine was busy, not trustworthy |
| nbody, float, fannkuch, spectral_norm | 14, 9, 3.6, 2.1 | 13, 9, 3.6, 2.0 | |
| chaos | 8–10 | 8–9 | 3.9 before takeover from the middle |
| hexiom | 7 | 7 | 0.6 before takeover from the middle |
| raytrace | 6.6 | 0.7 | `try`, `f(*xs)`: exact does not hand over to the old engine |
| richards | 3.6 | 1.2 | Same as above, and field types |
| sor, monte_carlo, lu of scimark | 1.6–2.2 | 0.5–1.2 | Same as above (`yield`, `array`) |

Items below 1: some functions are compiled and some stay in Python, and the calls back and forth and the boxing cost more than is saved.

**So the multiples of our own 45 programs above cannot be taken as a general conclusion.** Those 45 programs were written by us and use only syntax that the compiler supports.

The places still stuck fall into two groups.

Syntax and library, which are engineering problems:

- Classes that inherit from `list` (deltablue's `OrderedCollection`), `frozenset` (meteor), `itertools` as a value (pidigits)
- `exact`: a native `list[int]` cannot be handed to a function that is not compiled (meteor's `solve`)
- `exact`: operations on `object` may run arbitrary code, and when an overflow follows in the same statement, it cannot be taken over (`rayColour` and `render` of raytrace)
- Methods that were never called, so the parameter types cannot be seen

Missing type facts, which is where proofs can help:

- **spectral_norm** (solved in both modes): `u = [1] * n` is an integer list, but is later mixed with floats. For `eval_AtA_times_u`, passing an ordinary list takes 1.2 ms and passing a native `list[float]` takes only 0.033 ms, a difference of about 36 times. The fact needed is "this list is only used as floats, and changing it to floats leaves the results unchanged".
- **richards**: what `HandlerTask` receives is always a `HandlerTaskRec`, but from the program one can only see that it is some `TaskRec`.
- **go, deltablue**: some fields are only ever seen as `None`, or the type can only be known from the order of calls.

## Which facts are missing

Not counting `pidigits`, of 450 integer operations (the same kind of operation on the same line counts as one), 156 (35%) cannot be proved to fit in 64 bits. Assuming a certain kind of fact is known, the remaining proportion is:

| Assumed known (absolute value not over 2^31) | Cannot be proved |
|---|--:|
| Nothing | 35% |
| Ranges of function parameters | 22% |
| Ranges of container contents | 30% |
| Ranges of object fields | 33% |
| Ranges of function return values | 34% |
| Parameters and container contents | 17% |
| All four | 15% |

- **Parameter ranges are the most valuable**, and they can often be derived from the call sites, or checked once on entering the function.
- With all four, 66 remain. About 17 of them are accumulations (`total += x`), which depend on the loop count. Most of the others depend on relations between variables, for example `child = 2*root + 1` with `child < end`.
- The current analysis cannot even prove `s = (s + i*7) % 1000` with `i` less than 10, so there is still room for improvement.

Proof is not the only way: the approach of a JIT is to fall back to big integers on overflow, which also preserves the semantics. Earlier measurement put the check itself at about 8%; adding the cost of the fallback mechanism gives what proofs really have to be compared with.

## Meaning for the design

### 1. Property library

A library like mathlib is needed, but much smaller. Choose its content according to the gaps above:

- Integers: intervals, bit operations, `//` and `%`, monotonicity.
- Loops: iteration counts, upper bounds of accumulation (count × per-iteration upper bound).
- Containers: the range of `len`; "every element satisfies P" still holds after `append` and sorting.
- The premises and guarantees of each Python built-in function.

The purely mathematical part can use Lean's mathlib directly; Lean is already installed on this machine. The part about containers and Python built-in functions has to be written by ourselves.

### 2. Axioms built on an ideal model of the IR

The full semantics of Python is too large, and that of LLVM is too low-level. The IR of `fastpy/core` is of moderate size, and it already writes "checks" as modes of operations:

| Mode | Meaning in the ideal model |
|---|---|
| `trap` | Compute the mathematical integer; raise an exception if it does not fit in 64 bits |
| `nowrap` | The premise is that it fits. Undefined when this does not hold |
| `wrap` | Modulo 2^64 |

What the proof file has to do is to prove the premise, so that `trap` can be replaced with `nowrap`. Each "fact → allowed rewrite" only needs to be proved once for the IR. The IR of Rattle also has similar modes.

- In the ideal model memory and time are unlimited; in actual execution they are not. "A counter incremented by 1 each time takes about three hundred years to run 2^63 times" cannot be proved in the ideal model; it can only be listed as a separate assumption.
- What still has to be trusted: the translation from Python to IR, the translation from IR to machine code, the runtime, and the model itself. The first two currently rely on comparison tests.

### 3. Manual marks are the premises of theorems

What is proved is "if the premises hold, the result of the program is the same as Python, and these checks can be left out". External input cannot be proved in the first place, so there must be premises. There are three kinds of premise, and which one is used must be stated:

| Kind | Example | When it does not hold |
|---|---|---|
| Checked on entry | Integer ranges, types | Fall back to ordinary Python execution |
| Watched during execution | A module variable has not been replaced | Fall back to ordinary Python execution |
| Trusted directly | The content of a database has already been validated | No guarantee, so it must be listed in the report |

A premise can be wrong in two ways:

- **It disagrees with external facts**: logically consistent, but it does not hold at run time. The first two kinds will catch this; the third cannot catch it, and the computation may be wrong.
- **The premises contradict each other**: the reasoning goes wrong and any conclusion can be derived, including obviously false ones. There is a chance of noticing when an obviously false conclusion is seen, but the system will not point it out by itself, and the proofs may even all pass. So it must be checked actively:
  1. Find a set of actual values that satisfies all premises; the most convenient is an execution that was really run.
  2. Try to prove `False` from the premises.
  3. Warn when a proof passes without using the goal.

  Item 1 only proves that the premises can hold together at the position of that execution; branches not run still depend on items 2 and 3.

Others have done corresponding things before:

| Idea | Prior approach |
|---|---|
| Premises must have an instance, to prove they are not contradictory | ACL2 [`encapsulate`](https://cs.utexas.edu/~moore/acl2/manuals/current/manual/index-seo.php/ACL2____ENCAPSULATE): a function satisfying the constraints must be given |
| The trusted parts must be recorded | ACL2 [`defttag`](https://www.cs.utexas.edu/~moore/acl2/manuals/current/manual/index-seo.php/ACL2____DEFTTAG): visible to everyone who uses it |
| Detecting contradictory premises | Dafny [`--warn-contradictory-assumptions`](https://dafny.org/blog/2023/10/27/proof-dependencies/); no warning by default |
| Prove what can be proved, check at run time what cannot, and point out who is responsible | hybrid type checking and [blame](https://homepages.inf.ed.ac.uk/wadler/papers/blame/blame-scheme.pdf) |
| Behaviour before and after optimisation must agree | [Alive2](https://www-old.cs.utah.edu/~regehr/alive2-pldi21.pdf), for LLVM IR |

Of the above, apart from the summaries of the ACL2 and Dafny documentation pages, the papers were not read closely.

## Bugs fixed along the way

- Parameters marked `None` were not checked when another value was passed in from Python, which gave wrong results.
- Inference: if an undeclared attribute was added to a class from outside, it failed after compilation; such classes are now left as they are.
- Inference: when all functions were removed, the output still kept the old marks.
- When a class constant (`A.N`) was changed from outside, or overridden by a Python subclass, the compiled program still used the old value.
- Replacing a method after compilation (`A.f = g`), or overriding a method with an ordinary Python subclass, still called the old one. The last three were found only when deltablue gave a wrong answer; both the old and new engines had them. The tests are in `tests/test_classchange.py`.
- For floating-point `sum()` of an empty sequence Python returns the integer `0`, and `exact` once returned `0.0`. A fractional power of a negative number is a complex number in Python, and `exact` once raised an exception. Both are now handed to Python. Default mode still differs (see the known differences in the README).
- Inference: types guessed from only the first few calls were once handed to the old engine, which no longer checked them, making raytrace raise `TypeError`. Now functions that do not pass the checker carry no guessed types. Guesses for class fields may still be wrong; assigning a value that does not match raises `TypeError`, unlike Python.
- (2026-12-30) When the C program text generated by two modules was identical, the constants and module variables of the second overwrote those of the first, and the answers were silently wrong. Now each uses its own file (`tests/test_reload.py`).
- (2026-12-30) When `b.kids[k].n = a` raised `IndexError`, `a` was never released: `borrow` kept the count at the beginning, and the exception exit did not give it back. The count is now moved to just before it is really handed over (`tests/test_borrow.py`).
- (2026-12-30) A constant condition such as `if True:` in a function, or ending with `match`, made the whole module fall back to the old pipeline. The answers were not wrong, but slow (one form of raytrace 9.4 → 1.7 ms).
- (2026-12-30) When the sixth round extended `borrow` to "a rarely taken path that comes back", variables of inlined functions were not cleared after release on that path and were released again on return, causing a crash. `fuzz_borrow` did not cover this form; `fuzz_bare`, `fuzz_apart` and `test_ducks` caught it in a full test run. The fixed cases are in `tests/test_borrow_any.py`.
- (2026-12-30) A warning issued by Python while compiling an `exact` module puts `__warningregistry__` into the module, which was once taken as a new name and caused a whole recompilation (first compile of go 13.7 → 9.6 s). Now only names mentioned in the source are considered (`tests/test_again.py`).
- (2026-12-30) An object lent to another function may be moved from the stack to the heap, leaving only a mark at the old location. `borrow` added the count after the move, onto the old location, which invalidated the mark, so the object at the new location got one extra reference that was never given back. `fuzz_stack` caught it in a full test run; now it switches to the new location first and then counts (`tests/test_borrow_any.py`).
- (2026-12-30) When `apart` decided which variables may hold a tuple, it missed those returned by other functions and treated that variable as always `None`. After `b, c = a, b` one could get `None` instead of the content of the tuple, and a reference was not given back. Caught by a new seed of `fuzz_apart` (`tests/test_apart.py`).

Known limitation: when an exception leaves a function and is caught by the caller, Python's traceback keeps that function's local variables alive a while longer, while the compiled program releases them immediately. The answers are the same; only the time of `__del__` differs.

## How to redo

```
python benchmarks/untyped/strip.py          # remove the types
python benchmarks/untyped/gen.py [exact]    # infer
python benchmarks/untyped/against_hand.py          # compare with hand annotations
python benchmarks/untyped/compare.py 3      # speed
.venv/bin/python benchmarks/untyped/official.py bm_float   # official program
python tests/test_infer.py
```

`fastpy/core/infer.py` only proposes; every type must pass `check.py`. `fastpy/core/observe.py` runs the program once and records the types actually seen.
