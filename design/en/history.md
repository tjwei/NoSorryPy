# History

[繁體中文](../zh-TW/history.md) | [All design notes](../README.md)

What was tried, what was decided, and what changed. Speed figures are from the day they were measured; "times of C" means running time divided by that of a C program doing the same work.

## The ideas that led the way

These came up in discussion, and everything else follows from them.

| Date | Decision | Why |
|---|---|---|
| 12-26 | `int` is a machine integer | An object as a loop index blocks nearly every optimisation |
| 12-26 | C is the yardstick: at most three times its running time | "Faster than CPython" says little |
| 12-26 | Annotations are assumed, other changes to the source are not | |
| 12-27 | LLVM is the backend, generated C only a reference | "Python skin, C bones" was seen as a trap |
| 12-27 | Any fact about a program that a machine has checked may be used for speed, whoever wrote the proof | |
| 12-27 | Missing syntax is added at once; correct and usable comes before fast | A fast compiler that cannot run the program is of no use |
| 12-28 | The compiler is a small core plus a library of theorems | A new optimisation is a new theorem, not a new pass |
| 12-28 | Modes, optimisations, checks and type inference are all statements to be proved | "No GIL", "no Python", "no side effect" are the same kind of thing |
| 12-29 | Random comparison is optional where there is a proof | |
| 12-30 | The goal is a system that can take CPython's place | CPython's library, objects and code are reused; the compiled part grows; we may patch CPython |
| 01-01 | Django is for compatibility, not for speed | Its time is too hard to analyse |
| 01-01 | A conjecture may be used as a hypothesis, but must always be traceable | |
| 01-01 | Thread safety becomes a complete piece of its own, with its conditions listed | It is useful by itself |

## 2026-12-26: does it work at all?

- The first compiler translated typed Python to C. 43 programs took 1.26 times the time of C; with Python's unlimited integers it was 3.57 times. This settled the question about native integers.
- 17 official pyperformance programs (21 results), annotated by hand: 14.9 times as fast as CPython, 1.45 times as fast as PyPy.
- CPython's own JIT on the same programs: 0.97 times the speed of its interpreter in 3.14, 1.14 times in 3.15.

## 2026-12-27: a second compiler, and real packages

- A new pipeline with its own intermediate language and LLVM. The old one stays as a fallback.
- **Object mode**: any Python bytecode is compiled, and the semantics stay the same. Without types this brings little, about 1.0 to 1.1 times CPython. The first hope, that removing the interpreter would be enough, was wrong.
- The test suites of 213 PyPI packages gave the same results compiled and interpreted, except 3 tests that are random themselves.
- `buffer`: loops over NumPy memory at the speed of C.
- First notes on proofs: [Proofs](proofs.md), [analysis](proofs-analysis.md), [Bend 2 and Rattle](bend2-rattle.md). Measured: leaving out all overflow and index checks gains only 8%. So proofs must give more than that: types, vectorised and parallel loops.
- [The untyped experiment](untyped-experiment.md): types are inferred and then verified. Good on our own programs (27.7 times CPython), poor on unseen ones (1.5 times), mostly because of missing syntax.
- **Exact mode**: Python's answer in every case.

## 2026-12-28: theorems

- When a number does not fit, Python takes over **in the middle** of a function instead of starting again.
- Three rounds of syntax: exceptions, `with`, generators, all kinds of parameters. Unseen official programs went from 2.9 to 7.3 times CPython.
- All 21 official programs got a C version: 7.3 times of C at first, 4.6 by the end of the day.
- [The theorem library](theorems.md): a rule in Python, a proof in Lean. The first larger one, `push`, runs a generator as a loop: 62 → 5.3 ns for each item.

## 2026-12-29: modes and premises

- `no_side_effect`, `no_python`, `no_gil`, `known_types`, `parallel` became claims that are proved or refused with a line. See [Modes](modes.md).
- Premises, also found by the compiler itself. Contradictory premises are reported.
- Objects on the stack (`stack`) and two loops made into one (`fuse`): raytrace 20 → 5.7 times of C.
- Discussion: if `1 = 0` cannot be derived, this does not show that the premises are free of contradictions. Hence three answers: contradictory, consistent with an example, not decided.

## 2026-12-30: speed, then a change of direction

- `lend`, `bare`, `apart`, `once`, `borrow`: 4.2 → 2.6 times of C on the official programs. Go and ray tracing were also measured at a size of 5 seconds.
- Tried and **not** adopted: aligning loops (the mean does not change), giving back references without counting (a gain of 0.1 to 0.5%), a pool for generator objects (slower).
- New direction: [our own CPython 3.14](own-cpython.md).

## 2026-12-31: our own CPython

- CPython 3.14.4 with five patches compiles everything that it runs. 27 of 47,226 official tests fail.
- The whole test suite of Django, 19,749 tests, gives the same results.
- Exact mode accepts the syntax of 99.2% of a sample of functions of the standard library (72.9% the day before).
- Price: compiled functions now have real interpreter frames, which cost exact mode 6%. Kept, because correctness comes first.

## 2027-01-01: threads, and publication

- Small loops without types had been 1.5 times **slower** than the interpreter. Causes: unoptimised code, assertions of CPython left on, free lists not used. Now about 1.4 times as fast.
- 230 packages and 551,382 tests compared with ordinary CPython. No known difference comes from compiling.
- CPython updated to 3.14.11, for the security fixes.
- Conjectures, tracked by Lean's own list of axioms.
- [Threads](threads.md): functions with a proof run without the GIL. In four steps on one day: numbers and own objects; arguments that are only read; dicts, sets and tuples; strings, and returning what was made.
- Found on the way, and corrected: changes to a list inside a given dict were lost; the order of a set made from a dict; a dict changed during a loop over it.
- Set operations, set methods and `pop` without the GIL. While testing them: a function that gave an ordinary list or dict to any method (`out.extend(xs)`, `s.union(d)`) had been left to Python as a whole, with the right answer but no gain. Now machine code runs it.
- Numbers in objects are cut from larger pieces of memory in a call without the GIL. A search with set operations went from 421 to 258 ms on one thread (CPython: 379), and takes 78 ms on eight.
- A wrong answer, found by random programs: in `f(*xs, g(xs))` and `f(**d, k=g(d))`, when the call is left to Python, `xs` and `d` were taken apart only after `g` had run. Fixed; `tests/test_star_order.py`.
- The README starts from the principles: proof as the foundation, and every mode, check and optimisation a statement to be proved. Speed, threads and safe numbers are what follows. "No Sorry" also means mending what one has to apologise for in Python.
- `frozenset` without the GIL, with Python's order, hash and identity. 8 jobs that count with `frozenset[str]` as key: 304 ms before, 46 ms with 8 threads now. Two mistakes on the way were a step that needs the GIL, put in by a pass that ran after the check; the compiler now refuses that.
- The same work showed that every function that was given an ordinary list and said `frozenset(xs)` had been left to Python: right answers, no speed. `bool(xs)`, f-strings, `f(*xs)` and `list(map(f, xs))` were missing too.
- Measured against Node.js, Numba and PyPy. We lose at `binarytrees`, which makes and drops many objects: 11.3 ms, Node.js 4.3, PyPy 4.2. In C, `malloc` and `free` for each object take 10.7 ms, and giving the memory back all at once 1.2. So a proof that a whole tree goes away at once is worth more than any work on single objects. The source must stay as it is.
- Then done: `region`, a theorem that what a part of a program has made for itself can go at once. `binarytrees` 12.7 → 2.2 ms with the same source; PyPy 4.4, Node.js 4.9. On the way: size classes instead of `malloc`, making objects in the machine code itself, and own memory also for a single thread. One mistake: taking away unused loads before generators were divided left those functions to Python, with right answers and 16 times slower; only the comparison of speed showed it.
- The other programs that lose to PyPy, again without touching their source. `hand`: references are handed on instead of counted, `linkedlist` 2.2 → 1.5 ms (PyPy 1.3, C 2.2). `twin`: a loop gets a second copy for what is unexpected, `sor` 0.51 → 0.38 to 0.43 ms (PyPy 0.37). `==` between objects whose classes have no `__eq__` compares addresses at once, `deltablue` 0.15 → 0.14 ms (PyPy 0.10); most of the rest is the garbage collector, as its objects point at each other in circles. My first guess for `linkedlist` was wrong: taking the counting out of the walk changed nothing, the time was in the loop that turns the list round.
- A wrong answer in what had been published, found by a test written for something else: if an `except` inside a loop went on with the loop, `borrow` did not look at that way. A variable could then lead to an object that was gone. Fixed; `tests/test_hand.py` (`found`).
- Programs without annotations: when a function ended, its variables gave up their objects from the first to the last; in Python it is the other way round, which a `__del__` shows. Seen only on our own CPython, where the reference program was compiled as well. Fixed; `tests/test_gone_order.py`.
- Why this fits a time in which AI writes programs: what is easy to write matters less, what is easy to read matters more. The hard part, types and proofs, stays behind the plain text, and a proof joins the clear way to write something with the fast way to run it. Haskell met the same problem.
- Published as NoSorryPy under the Apache License 2.0. Other names considered were ProofPy and LemmaPy; the second was taken.
- The documentation was divided: [for users](../../docs/README.md), and these notes.

## 2027-01-02: more ways of writing without the GIL

- Functions that return several things, `bytes`, `%`, assigning to slices, sorting tuples, and `None` in sets and tuples. 8 threads: 5 to 6 times as fast as one.
- The first version of `%` and of sorting tuples gained from threads, but was slower than before with one. Found by comparing with the GIL kept, and made 4 times as fast.
- Found by random programs, in what had been published: a function with more than 8 lists, strings or objects as arguments that gave back the ninth gave an equal one, not the same.
- Found while writing a test: `@native` raised an error if a name in the function was that of a NumPy array of the module. Fixed.

## 2027-01-02: sorting with a key

- `sorted`, `min`, `max` and `xs.sort` with `key=` are compiled where they stand, instead of calling a function of Python for each item: 20 thousand words by length 1.04 -> 0.10 ms, pairs by their second item 1.87 -> 0.14 ms. The syntax tree says `sorted(E for x in xs)` with a mark, so that every analysis that knows generators knows this too, the proof of thread safety among them.
- Most of the time then was in the sorting itself, in branches that no processor can foresee. Radix sort instead: also 20 thousand ints without a key, 1.48 -> 0.32 ms.
- Where the function cannot be compiled like that, it is written back as it was and tried again, so that it is never worse than before.
- Slower than CPython: `max(d, key=d.get)` for a `d` from outside, 0.41 -> 0.67 ms. The dict is copied into a table of ours at each call, which one pass does not pay back. In exact mode this is now measured for each size of the arguments, and Python runs the call if it is faster: 0.41 ms. In the default mode an integer that is too large raises an exception, and whether it does must not depend on a clock, so there it stays as it is.

## 2027-01-02: saying what is slow

- `python -m fastpy.core explain prog.py`. A function can be compiled and still leave every step to Python; until now nothing showed that. The lines come from the code that is really used, the counts from one run.
- `FASTPY_VERBOSE=1` said nothing at all in exact mode, against the documentation. Nobody had tested it; now there is a test.

## 2027-01-02: the second start

Time to get ready when the machine code is in the cache already, best of three, ms:

| | before, exact | now | before, default | now |
|---|--:|--:|--:|--:|
| deltablue | 35,442 | 2,365 | 45,124 | 3,291 |
| richards | 3,971 | 646 | 3,319 | 418 |
| go | 5,193 | 1,652 | 172 | 94 |
| raytrace | 1,983 | 907 | 179 | 161 |
| chaos | 1,648 | 605 | 391 | 348 |

- The plan was to keep the results of the analysis. Measuring first showed something else: the proof of thread safety followed every path through the classes, and there are exponentially many. Each class once is enough, with the same answer (compared on 80 thousand random types; all proofs of the 16 ported programs are the same as before).
- Each proof looked at the same functions again. They share that now.
- Which functions cannot be compiled is written down for the next time. It is only a hint: a wrong one costs speed and changes no answer.
- The same source did not always give the same code, as some passes went through sets, whose order is another one in each process. So the cache missed, and a mistake could come and go. Now it is the same for 16 programs in both modes with five seeds.
- While testing, a new test was written over an old one of the same name. It was noticed because there was one test fewer than expected.

## Library types: heapq and dataclasses

Programs that people write use `@dataclass` and `heapq`. Both were Python's work. Now `@native` above `@dataclass` compiles what the module `dataclasses` makes, and the functions of `heapq` are compiled for lists of numbers, strings and tuples; for other objects the comparisons are made in the same order as in CPython.

| ms, best of 9 | Python | default | exact |
|---|---|---|---|
| make and compare 200,000 frozen dataclass objects | 30.2 | 2.6 | 3.4 |
| add up fields of 100,000 such objects | 1.45 | 0.045 | 0.046 |
| 20,000 pushes and pops, int | 3.9 | 0.68 | |
| the same with tuples | 6.9 | 4.8 | |

Errors found on the way, all of them older than this round:

- **`return NotImplemented`.** In default mode `a == 3` raised `TypeError`, if `__eq__` was written the usual way: `if not isinstance(other, P): return NotImplemented`. In exact mode `a + b` could give the object `NotImplemented` as its result, if the method had changed something before. Now an operator is finished as in `Objects/abstract.c` and `Objects/object.c`: the reflected method, then identity for `==`, then `TypeError` with CPython's text.
- **Who is asked first.** If the class of the right side is below that of the left side, Python asks the right side first. Compiled code did not. Where there are such classes, it compares the two types now, and if they differ, Python does the operator. The first version compared them everywhere; two functions of raytrace went back to Python by that, which the whole test suite showed. So it is done only when a class below exists, and code is compiled again when one comes later.
- The older compiler did not convert lists and dicts that were given by keyword to a `@native` class.
- Objects of `@native` classes, and lists and dicts with native storage, could not be copied with `copy` or saved with `pickle`.

How it was tested: random dataclasses (fields, defaults, options, ways to call) in both modes against the same program without fastpy; ten values of four classes with every operator, including the order in which the methods are called. Eight safeguards were taken away one by one, and a test failed each time.

## 2027-01-02: objects as keys, and a larger library

- **Objects with an `__eq__` of their own** can be keys of compiled dicts and items of sets: 1.6 and 2.9 ms instead of 8.6 and 6.1 to 7.7 for two small programs with dataclass keys. The compiler has to see that `__eq__` and `__hash__` only look at fields, and that those fields do not change later: where CPython finds an object whose hash has changed depends on its table, and ours is another one. A random test found that; we had not thought of it. An old crash was found too: an `__eq__` that empties the dict that is being searched.
- **The library of lemmas** grew from 9 to 20 rules, chosen by counting in real programs: [the numbers](theorems.md#which-ones-to-add-count-first). The counting showed more than what was missing: the rules that were there could hardly be used, as they wanted numbers, and items that raise no exception.
- A rule that returned from inside a loop was not seen as one that stops early. No rule of the library was like that, but one could have been added.
- `2 ** n` left the whole function to Python, since it is a float if n is negative. Now it is an int as long as n is not negative.
- **Every theorem about a pass now proves that its premises can be met.** The idea came from a paper on a verified compiler.
- `b"abc" * 0` gave the one empty `bytes` object, where CPython makes a new one. Only `is` shows that; a random test did.

## 2027-01-02, later: NamedTuple

A class with `NamedTuple` is now a tuple for the compiler, with a name: the fields are separate values, and an object is made only where Python may see it.

20,000 items, in ms:

| | CPython | before | now |
|---|---|---|---|
| make one and read a field | 2.06 | 1.9 | 0.004 |
| sum of `p.x * p.y` over a list | 0.50 | 0.47 | 0.03 |
| make a list of them | 2.3 | 1.7 to 2.0 | 0.3 to 0.7 |
| as keys of a dict | 0.75 | 0.3 to 0.65 | 0.27 |
| call a method of each | 1.3 | 1.3 | 1.4 |

- **The type is a tuple that equals only itself**, so that everything written for tuples works, and `P(1, 2)` is never taken for `(1, 2)`.
- **A variable keeps the object it was given**, beside its parts, if it is used as a whole somewhere. Before, `d[p] = d.get(p, 0) + 1` made `p` anew each time. Ordinary tuples gain as well: 1.03 -> 0.27 ms for keys, 0.27 -> 0.06 ms for `if p[0] % 2: out.append(p)`.
- **A crash, found by an old test.** Where two loops become one, a variable that only carries a value from one block to another was released as if it had a reference of its own. The mistake was older; no code had led there. First it seemed that the old version crashed too: the test puts the project's own folder first in the path, so "the old version" was the new one.
- **Still different from Python in exact mode:** an `int` given where a `float` is annotated becomes a `float` in 10 of 14 ways of writing it. Items of tuples stay as they are now; the rest is written in the documentation and to be done.
- The random test checked nothing at first, twice: once the mode had a wrong name, once it counted the compiled functions after it had changed the class.

**`float_order` was counted before it was built**, and it can wait. Of 7,599 files of real programs about two have a loop that only adds up floats, against 881 sums of integers or unknown things: programs that calculate much use NumPy. Among our own small programs it is common. And `sum()` of floats is not a plain sum in Python since 3.12, it corrects the rounding errors.

## 2027-01-02, evening: an int is not a float, and a mistake in what was measured

**The last version made `raytrace` 40 times slower in exact mode**, 1.9 -> 80 ms, and it was published before anybody saw it: speed had been compared with 45 small programs, not with the official ones. Two causes:

- Items of tuples were no longer converted from `int` to `float`, and the program writes `(0, 0, 0)` for a colour. Python took over each time.
- `result = i` and `return result` counted as use of the whole tuple, so the object had to be made. They only hand the parts on.

**An `int` where a `float` is annotated stays an `int` in exact mode** now everywhere but in the fields of native classes. That is right, and expensive where programs write `0` for `0.0`:

| | converted | strict |
|---|---|---|
| raytrace | 1.9 ms | 135 ms |
| barnes_hut | 10 ms | 1,280 ms |
| spectral_norm | 0.56 ms | 21.7 ms |
| deltablue | 0.18 ms | 2.28 ms |

So this is the first difference that a program may allow by name: `__fastpy_relax__ = ("int_as_float",)`. The official programs in `official-exact` do, their times are not for strict mode.

**Then the cost was reduced by proof** (`fastpy/core/blind.py`). A variable is *blind* if each use of it gives the same for 1 and 1.0: it is calculated or compared with something that is a float for certain, stored in a float field, or given to a parameter that is blind. That is a property of the whole program, the largest set for which it holds. So `v.scale(-1)` and `Vector(0, 0, 0)` are fast in strict mode. `total: float = 0`, added to in a loop and then returned, gets a companion that tells whether it is still the int. deltablue: 2.2 -> 0.22 ms, with the conversion allowed 0.18.

It does not help where the ints go into tuples and lists that others read: raytrace, barnes_hut and spectral_norm need the relaxation, or `0.0`.

A trap: a method that a class in ordinary Python overrides got `3.0` for `3`. What is proved is proved for the functions that are known. For others Python takes over.

**Two older mistakes, found by random programs:** `abs(-2**63)` put into a list raised `OverflowError` in exact mode if the function had changed something before; and the older compiler, which gets what the new one does not take, did not make native lists in `{"a": [1]}`.

**Measured with the wrong Python:** the first comparison of strict and converted showed no difference at all. That Python had no LLVM, so all three columns were the interpreter. What gave it away: the numbers were as large as CPython's.

## 2027-01-02, night: defaultdict, deque, Counter, and lists that were not lists

`d = defaultdict(list)` became an ordinary dict for the compiler (`fastpy/core/defaults.py`). It is a change of the syntax tree: `d[k]` that is read becomes `d.setdefault(k, [])`, `d[k] += 1` becomes `d[k] = d.get(k, 0) + 1`, and `return d` makes the real `defaultdict`. That is right if nobody sees the dict before it is returned, and each use of the variable is one of a short list. Of 194 such variables in the standard library and installed packages, 119 qualify.

20,000 items, CPython / before / now: counting 0.57 / 0.45 / 0.12 ms; a graph of sets 1.35 / 1.27 / 0.75 ms; grouping into lists 0.38 / 0.39 / 0.40 ms. Grouping gains nothing, as each number is turned from an object into an int and back, and little else is done.

`setdefault(k, [])` no longer makes a list that is thrown away when the key is there. This helps ordinary dicts as well.

**An older mistake came to light:** in exact mode a function that returned a `dict[int, list[int]]` gave Python lists of our own type, where `type(x) is list` is false. The conversion left alone what had a second reference, and the old dict itself was that second reference. Now the references from inside the result are counted: what only the result holds is converted, the same list twice stays one list, and what an object still holds stays as it is. 400 random programs had not shown it. None of them gave a name to a list inside the dict.

**deque** (`fastpy/core/queues.py`) became a list and the place where it begins. `popleft` moves the place, empties the slot, so that an object goes when Python lets it go, and now and then removes the empty part. 34 of 81 deques in variables qualify; the others mostly have a `maxlen`, or use `appendleft`. `popleft` and `append` together take 1 ns instead of 30. In the first version they took 22 ns: removing the empty part went item by item. A search on a 100 x 100 grid: 1.8 -> 0.7 ms.

**Counter** is a dict with `get(k, 0)`. 20,000 words, CPython / now: 1.17 / 0.14 ms.

**A crash on the way:** where a function may have to go on with numbers of any size, all its numbers were objects, also the place in the deque, and the runtime took the address of an object for an index. The place can never exceed the length of a list. The compiler is told so now.

**Other traps:** the tree was changed in place, so that the old meaning stayed after `defaultdict` had been replaced; and `x += 'a'` must say `+=` in its error.

## 2027-01-03: results that may be an int, and a hole in the proof

`def force(...) -> float: if self.mass == 0: return 0` is common: of 138 functions with `-> float` in the installed packages, 6 return an int constant, and 28 of 338 `float` parameters have an int as default. In strict exact mode each such `0` sent the caller to Python, about 500 ns each time.

- **A second version of the function.** Calls whose value is used only where nobody can tell 0 from 0.0 go to a copy in which `return 0` gives `0.0`. Python and all other callers use the first one. Each call is judged for itself.
- **Zero plus zero.** Two values that may be ints are no float together, but a sum is right if one of them can only be 0. So `fx, fy = 0, 0` with `fx += node.force()` is covered. Products are not: `0 * -1` is `0`, and `0.0 * -1.0` is `-0.0`.
- **Calls from Python** with a small int for such a parameter: 690 -> 41 ns.
- Methods were taken to override each other if they had the same name, so that any two `__init__` got in each other's way. Now the classes have to be related.

| strict mode | before | now | with `int_as_float` |
|---|---|---|---|
| barnes_hut | 1160 ms | 9.6 ms | 9.3 ms |
| chaos | 2.60 ms | 1.33 ms | 1.35 ms |
| go | 10.2 ms | 10.5 ms | 6.8 ms |
| spectral_norm | 20 ms | 20 ms | 0.56 ms |
| raytrace | 119 ms | 119 ms | 1.87 ms |

What is left: `[1] * n` for a `list[float]` (spectral_norm), tuples of ints in fields and in `**kwargs` (raytrace), and counting up from an int (go), which needs a bound.

**The hole.** The old rule said that `w - f()` cannot show whether `w` is 0 or 0.0, as `f()` is a float. But `f` may return an int. Python then goes on from that point with `0.0` for `w`, and `0.0 - 0` is not `0 - 0`. A new random test found it. A float *in this code* and a float *whatever happens* are now two different things, and the rule asks for the second. The same test showed that functions which can return an int for a float were not marked as such, so that an outer function could return the result of an inner one. Both mistakes were in the version before.

Some of the new cases tested nothing at first: two functions of the test had never been compiled. The test now checks that.

**Does it compile itself?** A renamed copy of the compiler was compiled: 54 files, 1651 functions, in 8.5 s (the mode for ordinary Python, without native ints). Running that way, it compiled nqueens, fannkuch, go and deltablue with the same results as under CPython. The intermediate code and the LLVM code it produces for 12 small programs are the same, byte for byte (`tests/test_self.py`). It was not faster: 12.0 against 11.6 s for those. The compiler works with objects, dicts and strings, and its own source has no types yet.

At first the second runtime could not be loaded: both together needed more thread-local memory than glibc keeps for libraries that come later. A table of 512 bytes, which only calls without the GIL use, is now allocated when needed: 1216 -> 720 bytes for each.

## Lessons

Most of these cost a day or a wrong claim:

1. **A random test with no errors means nothing until you count how often the new code really ran.** Several times everything had quietly gone to Python.
2. **Take each safeguard away, and see a test fail.** If none does, the test is missing.
3. **Rerun all old tests, with new random seeds, after the last edit.** A test written for a new pass missed bugs which older ones found at once.
4. **Before building an optimisation, remove its cost by hand and measure.** Two guesses about reference counts and boxed floats were wrong.
5. **The place of code in memory changes the speed of a loop by 10 to 30%**, in the worst case 2.2 times, in C as well. Compare several places, or use a change that should do nothing as a control.
6. **The theorems were right; the mistakes were in the code that checks their conditions.** Test that part hardest.
7. **Compare the speed with the state before the whole round**, not with the last copy. One program had become 30 times slower unnoticed, as its answers were right.
8. **A correct fix in a path that is rarely taken can slow down the one that is taken always.**
9. **Test on every Python that is supported.** A function of CPython that needed no GIL in 3.14.4 needed it in 3.14.11.
10. **Measure on a quiet machine**, and say on which one.
11. **Count in real programs before adding an optimisation**, and count again how often it can be used there.
12. **Look whether a file exists before writing it, in a step of its own.** Two old tests were overwritten by new ones; git had both.
