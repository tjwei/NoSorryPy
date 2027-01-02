# The theorem library: add one theorem, and the compiler gains one more speedup

*Translation of the [original in Traditional Chinese](../zh-TW/theorems.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

The idea: the same thing can often be written in two ways. One is easy to read, the other runs fast. Once the two are proved equivalent, the compiler can replace the readable one with the fast one. The proved theorems are collected in a library. The compiler itself only has to "find the left side and replace it with the right side", so adding a new optimisation means adding a new theorem.

The code is in `fastpy/theorems/`, and the theorems are in [`fastpy/theorems/library/`](../../fastpy/theorems/library/).

## What a theorem looks like

Two files with the same name. `count.py` writes out both sides in Python:

```python
def before(xs: Items[Num]) -> int:
    return len(list(xs))

def after(xs: Items[Num]) -> int:
    n = 0
    for x in xs:
        n = n + 1
    return n
```

`count.lean` contains only the proof, and its name is always `proof`. **The statement to be proved is generated automatically by the compiler from the Python text**, so whoever writes the proof cannot change the question:

```
∀ args r, after args = some r → before args = some r
```

`none` means that an exception is raised, that the value does not fit in 64 bits, or that the rule itself says `raise GiveUp`. Only this one direction is needed: when the fast version has an answer, the answer must be correct; when it has no answer, the compiled program computes the original version instead. `before` has no side effects, so computing it again is safe.

`Items[...]` is "a series of things that can be read only once" (`int`, `bool`, or `Num`: both integers and floating-point numbers): generators, lists and `range` are all accepted, and list comprehensions are automatically treated as generators.

## Adding a theorem

```bash
python3 -m fastpy.theorems check count
```

There are no other steps. The check has three gates, and only when all pass is the result written to `certificates.json`:

1. **Lean accepts the proof**, and it uses only Lean's three standard axioms. Writing `sorry` or adding your own axiom will not pass.
2. **The model the proof talks about is Python.** Every kind of syntax and function that theorems use has already been compared with real Python (see the next section). Only when something has not been compared are the two sides of this theorem compared on random inputs; `--compare` always compares.
3. **The compiled code is more than 5% faster.** A theorem that is correct but does not make things faster is not used.

A certificate is bound to hashes of the rule, the proof, the model, the generated statement and the Lean version. If any of them changes, the certificate becomes invalid at once, and the compiler does not use the theorem. Compiling a program only looks at certificates; Lean does not need to be installed.

Your own theorems can be put in another directory: `FASTPY_THEOREMS=/path/to/dir`; `FASTPY_THEOREMS=off` turns all of them off.

## With a sufficient proof, no further comparison is needed

What Lean proves is a fact inside the model. The original purpose of random comparison was to find out where "the model differs from Python". This has nothing to do with individual theorems, so it was changed to checking the model directly (`fastpy/theorems/meaning.py`), once for all:

- Small functions are turned into Lean with the same translation. Lean computes their values, and these are compared one by one with what Python computes. There are two kinds of functions: one for each kind of syntax in `library/_model.py`, plus 150 randomly combined ones.
- The result is recorded in `library/model.json`: for 54 kinds of syntax, functions and types, the number of computations with a value in which each one agreed with Python (at least 40 are required).
- If the model, the translation, the samples, or the version of Lean or Python changes, this record becomes invalid, and the next `check` redoes it automatically, which takes about 3 seconds. If the results do not match, all certificates that rely on it are revoked.
- When something is added to the model, a function must be added to `_model.py`. If it is not added, theorems that use the new content automatically fall back to random comparison.

Each certificate records its basis: `"by": "proof"` or `"compared"`. At present all 9 expression theorems are `proof`.

This does not need to be rerun when the compiler changes: the conditions under which the compiler applies theorems are tested by `tests/test_theorems.py` and the other test suites.

Before this change, holes in the translation were fixed. For example, in Python `1 < 0 < a // 0` stops at the first segment and never does the division; the old translation always computed it, so that a wrong rule could pass Lean and was stopped only by random comparison. Such forms now have no meaning to translate and are rejected outright. `tests/test_model.py` tests 12 forms of this kind, and confirms that all of 19 deliberately broken models are detected.

## Current theorems

`python3 -m fastpy.theorems` lists them. The factor compares "the left side compiled" with "the right side compiled", using the checker's own test data; it is not the speedup of a whole program.

| Name | Left side | Right side | Factor |
|---|---|---|--:|
| `greatest_of_sorted` | `sorted(xs)[-1]` | `max(xs)` | 11.3 |
| `least_of_sorted` | `sorted(xs)[0]` | `min(xs)` | 11.8 |
| `sum_of_range` | `sum(range(n))` | formula | 10.2 |
| `all_of_list` | `all([...])` | `all(...)`, stops at the first false | 9.4 |
| `sum_of_list` | `sum([...])` | no list built | 6.1 |
| `count` | `len([...])` | only counts | 4.8 |
| `any_of_list` | `any([...])` | `any(...)`, stops at the first true | 4.7 |
| `in_list` | `x in [...]` | stops once found | 2.3 |
| `distinct` | `len(set(...))` | uses a 64-bit mask when the numbers are close together | 1.2 |
| `in_range_from` | `x in range(a, b)` | `a <= x < b` | 9.6 |
| `in_range` | `x in range(n)` | `0 <= x < n` | 9.6 |
| `some_item` | `len([...]) > 0` | stops at the first item | 3.9 |
| `no_item` | `len([...]) == 0` | stops at the first item | 3.7 |
| `first_item` | `[...][0]` | stops at the first item | 3.6 |
| `greatest_of_list` | `max([...])` | no list built | 2.2 |
| `least_of_list` | `min([...])` | no list built | 2.2 |
| `power_of_two` | `2 ** n` | `1 << n` | 2.0 |
| `any_of_list_whole` | `any([...])` | no list built; every item is computed, as one may raise an exception | 2.1 |
| `all_of_list_whole` | `all([...])` | the same | 1.5 |
| `in_list_whole` | `x in [...]` | the same | 1.1 |
| `push` | loop over a generator | the generator calls the loop body directly | see below |
| `stack` | objects that ask the system for memory every time | placed in the function's own space and reused | see below |
| `lend` | handing a stack object to a function required moving it to the heap first | handed over directly; moved only when the function really wants to keep it | see the `stack` section |
| `fuse` | build a list, then one loop reads all of it | a single loop that uses each item as soon as it is made | see below |
| `bare` | function returns a `float \| None` object | returns "whether there is one" and the number itself; the caller creates the object only when needed | see below |
| `once` | each loop iteration creates an object with the same contents | made in the first iteration, reused afterwards | see below |
| `region` | objects that a part of a function has made are freed one by one | their memory goes back in one step | see "Objects that go together" |
| `borrow` | a local variable that points to an object someone else already holds still increments and decrements the reference count | no counting, used directly | see "Variables that do not count" |
| `apart` | a variable whose value is a tuple or None creates a tuple on every assignment | one variable per item | see below |

### Which ones to add: count first

On 2027-01-02 the library grew from 9 to 20 rules about expressions. What to add was not guessed. We counted in the standard library and the packages installed on one machine, 7,027 files with 2.5 million lines:

| Written | Places | What was done |
|---|--:|---|
| `len([...])` | 137 | `count` had only worked for numbers; mostly the items are strings or objects. The item type `Any` is new: nothing is known about such an item, so a rule can count it, leave it out or give it back, but not compute with it |
| `len([...]) > 0` | 114 | `some_item` |
| `2 ** n`, where n is no constant | 64 | `power_of_two` |
| `sum`, `max`, `min` of a list comprehension | 50 | `greatest_of_list`, `least_of_list` |
| `any`, `all`, `in` with a list comprehension | 32 | In all 32 an item might raise an exception, so that the rule which stops early could not be used. The versions called `_whole` compute every item |
| `x in range(a, b)` | few | 283 times slower than `a <= x < b`, so it was added all the same |

Just as useful is what was **not** added: `x ** 2`, `max(lo, min(x, hi))`, `x // 8` and `x % 8` are already as fast as what one would write by hand. `not [...]` (15 places) and `xs.count(x) > 0` (3) are slow, but rare.

These are places where the text fits. Whether the types fit is known only when a program is compiled, and much of this code has no annotations.

### The premises must be possible

The theorems about passes have premises. If nothing can meet them, the theorem is true and says nothing. This happens: the authors of a [verified compiler for WebAssembly](https://arxiv.org/abs/2612.42643) report that a first version, with a proof of 100 thousand lines, had a premise that was false for every compiled module. Ours had never been checked for it. Now each of them has a second theorem, `possible`: an example that meets all the premises and really does something, such as two iterations that write, or a thread that changes an item while another one reads its copy. All 16 could be proved. Without `possible` there is no certificate.

For the rules about expressions this is not needed: one that always gives up is not faster, so it is not used.

`distinct` was originally hard-coded in the compiler and is now replaced by a theorem; the speed of nqueens is unchanged.

When not to apply a theorem is decided by the compiler and does not depend on the rule writer remembering it:

- the right side may stop early, and computing some element may raise an exception or print something;
- the module or function has its own `len`, `sum`, etc. with the same name;
- the types do not match.

## Short-lived objects: `stack`

```python
def f(a: V, b: V) -> float:
    return (a + b).scale(2.0).dot(V(1.0, 0.0))        # three Vs; nobody can reach them after the function returns
```

Done the Python way, every `V` has to be allocated once and freed once. `fastpy/core/stack.py` finds the objects that nobody else can reach and puts them in the function's own space (the stack); every iteration of a loop uses the same slot. The same applies to numbers in `float | None` and `int | None`.

`stack.lean` proves two things:

- **Location does not affect the result.** As long as no variable can reach a slot (directly or through fields), a new object can be placed there; an object can also be moved midway. Whatever is chosen, the program prints the same things, including `is`.
- **How to know that no variable can reach it.** Each `V(...)` has a mark, and the marks each variable and field may hold are tracked; a mark that cannot be reached starting from the variables means its slot is free.

What is proved is a model (variables, one numeric field, one object field). Whether the analysis in the compiler follows this model is checked by tests: `tests/test_stack.py` and `tests/fuzz_stack.py` (comparing answers, `is`, reference counts and the timing of `__del__` with CPython). `FASTPY_CHECK_STACK=1` makes the compiled code check, every time a slot is reused, that nobody is really using it.

Cases where an object cannot be placed there:

- The object is returned, put in a list, or stored in someone else's object: it stays in ordinary memory.
- It is handed to an object of unknown class (`o.take(p)`): normally it is on the stack, and only when that line is actually reached is it moved to ordinary memory, with the variable updated to point to the new location.
- The class has `__del__`, or a field may hold such an object: not placed there, because the time of release is visible.

### Lending to other functions: `lend`

```python
ray = Ray(eye.point, direction)
colour = self.rayColour(ray)          # usually only looks; it goes to Python only if the class is unknown, a number overflows, or the function has been renamed
```

Previously, as long as the called function "might" keep the argument, the object had to be placed in ordinary memory first, even if that path was almost never taken. Now it is still handed over on the stack:

- when the function reaches that rare path, it moves the object, together with the objects in its fields, to ordinary memory, and leaves the new address at the old location;
- the caller compares a counter after every call (one read, one comparison). Only if something was moved does it update its own variables, temporaries and fields to point to the new location. The same happens when the function leaves by raising an exception.

What `lend.lean` proves is: **updating the caller only when the function returns gives the same result as updating it at the moment of the move**. The premise is that the function cannot reach those variables and locations of the caller that have not yet been updated. That moving itself does not change the result was already proved by `stack.lean`.

When the function keeps the argument on its ordinary path (puts it in a list, returns it), the object is still placed in ordinary memory.

After removing the safeguards one at a time, `tests/test_stack.py` and `tests/fuzz_stack.py` almost always fail. There are two exceptions: "passing it on to a third function" and "moving it together with the object that holds it". In current programs, another path happens to do the same thing already; the premise of the theorem requires them, so they are kept.

`FASTPY_STACK=off` turns this part off.

## Merging two loops into one: `fuse`

```python
candidates = [(o, o.intersectionTime(ray), s) for (o, s) in self.objects]     # builds a list of tuples
for y in candidates:                                                         # only this loop reads it
    ...
```

A list that is read by only one loop does not really need to be built: each item, as soon as it is made, is handed directly to the reading loop. `fastpy/core/fuse.py` does this; the reading loop may also be in another function (the function body is first placed at the call site). When the items are tuples, the tuples are eliminated too, and their parts are put directly into variables.

What `fuse.lean` proves is the version with exceptions and early exit. There are only two conditions:

- **Invisible (`Quiet`).** Neither side changes anything that already existed, and the results depend only on those things and on their own variables.
- **Everything gets read (`Reads`).** The reading loop reads every item; if it may leave early, then making the items must be certain to terminate and not fail.

Conclusion: the result, the exceptions and the visible world are the same as when written separately; what terminated before also terminates after merging, and vice versa.

Handling of exceptions is also in the theorem: the merged loop **may give up at any time**, throw away what was half done, and run from the start as originally written. So on an exception, a number that does not fit in 64 bits, or an unexpected class, the compiler takes this path. For example, a `ValueError` from item 5 should originally have been seen first, but after merging a `ZeroDivisionError` from item 1 is hit first; running again raises the correct one.

The compiler checks the premises item by item, and every merged loop leaves two proofs that it "changes nothing"; `tests/test_fuse.py` hands them to Lean. Cases that are not merged (the reason is recorded in `m.apart`):

- the list is used again afterwards, or stored elsewhere, or handed to an unrecognised function;
- either side changes old objects or prints something;
- the reading loop may leave early, and making the items may fail or not stop;
- the two loops share a variable, or there is another loop inside the reading loop;
- releasing an object would run `__del__`, or the source of the items might disappear because of it. This is checked again at run time: if a variable still holds an object that may have `__del__`, or nobody else holds the source, the original version is run.

At present only lists made by comprehensions are recognised; a loop that first writes `xs = []` and then calls `append` does not work yet. `FASTPY_FUSE=off` turns this part off.

Whether the analysis in the compiler really meets the premises is still checked by tests: `tests/test_fuse.py` (one small program per condition) and `tests/fuzz_fuse.py` (random programs; at the end it prints how many loops were merged and how many times it gave up). After removing the 17 safeguards one at a time, 11 of them lead to wrong answers, crashes or programs that never stop; for the other 6 no counterexample was found, and they are kept as insurance.

## Numbers that may be None: `bare`

In Python, `def hit(...) -> float | None` has to create a float object every time, while the caller mostly asks only two things: is it `None`, and what is the number. This theorem lets the function return these two values directly; local variables of type `float | None` are also split into two.

- **Theorems** (`library/bare.lean`): `late`: if what the function does while finishing cannot touch the new object, then creating the object first or finishing first gives the same result. `look`: someone who only asks those two things gets the same answers without needing the object.
- **Premises** (checked by `core/bare.py`): every returned value is a number just turned into an object, `None`, or the result of another function of this kind; the variable is not used for anything else (stored in a list, handed to someone else, asked whether it is the same object). Those that do not qualify keep using objects.

| | Before | After |
|---|--:|--:|
| Recursively finding the maximum in a tree, per node (ns) | 9.6 | 3.7 |
| raytrace, default mode (ms) | 2.47 | 2.41 |
| raytrace, `exact` (ms) | 2.48 | 2.50 |

Small functions that LLVM can inline show no difference, because the object had already disappeared in that case; the ones that benefit are functions that cannot be inlined. The first approach actually made raytrace 10–25% slower: after returning two values, LLVM no longer inlined the function, and the call that created the object repeated the same test once more. So the inlining threshold for such functions was raised, and creating the object was changed to a direct branch.

Comparison: `tests/test_bare.py`, `tests/fuzz_bare.py`.

## Tuples that may be None: `apart`

For a variable such as `i: tuple[object, float | None, Surface] | None`, a tuple used to be created on every assignment. Now it is turned into one variable per item, plus one "is it None". Proof file `library/apart.lean`:

- every item read is the same as before;
- the lifetime of every item is also the same: they are released when the original tuple would disappear, in the same order as CPython (starting from the last item).

If the tuple itself is kept by someone else (stored in a list, passed out, tested with `is`), it is not split. Test: `tests/fuzz_apart.py`, whose randomly generated programs record the order in which objects disappear.

## Objects that are the same in every iteration: `once`

```python
for o in objects:
    t = o.meets(Ray(p, l - p))        # p and l do not change in the loop, so the Ray is the same every iteration
```

After compilation, the `Ray` is made only in the first iteration, and the same one is used afterwards. The place where it is made is not moved: a loop that runs zero iterations does not make it, and exceptions are raised only when Python would raise them.

- **Theorems** (`library/once.lean`): `once`: what each iteration does is split into "known" and "unknown"; the known part does not touch the fields read when making the object, and the unknown part first increments a counter; if the object is remade only when the counter has moved, the loop affects the world in the same way as Python. `alone`: if nobody else holds the object of the previous iteration any more, handing it out again cannot be distinguished from making a new one.
- **Premises** (checked by `core/once.py`): making the object reads only fields, variables that the loop does not change, and numbers; everything else in the loop, including all called functions, does not write those fields.
- **At run time**: handing over to Python, meeting an unexpected class, or the disappearance of an object that may have `__del__` all increment the counter. If the object or one of its parts is still held by someone else, that one is remade.
- **First prove that nobody holds it** (`stays`): follow where the object goes, including called functions and return values. If this can be proved, each iteration only compares one counter and no longer has to look at the reference count; only if it cannot be proved is it checked at run time.

`python3 tests/test_once.py` covers the cases one by one, and `tests/fuzz_once.py` uses random loops. The first run of the random comparison found a bug: when collecting "the things to be computed", an intermediate `__init__` was missed, so a part kept its old contents. The theorem was not wrong; what was wrong was the compiler's check of the premises. Lean does not cover this part, so comparison is still needed. Removing the five safeguards one at a time, the tests detect every one; the same holds for the three conditions of `stays` (always counting the proof as successful, not looking at extra references, not looking at return values).

`FASTPY_ONCE=off` turns it off. At present only objects are handled, not function results that are the same in every iteration.

## Objects that go together: `region`

```python
for _ in range(n):
    total += check(make(d))       # the whole tree goes at once; nobody looks at its nodes again
```

- **Theorem** (`library/region.lean`): a part of a program uses only variables of its own, which are empty before and after it. Then everything else is as it was: the other variables, and every object that was there before. So nothing leads to what the part has made, and its memory can be used again.
- **Premises** (checked by `core/region.py`): the part begins and ends at the same place in every way through the function; no variable or temporary from outside is used in it, and none from inside after it. Calls are allowed if they are given nothing from outside: a called function can then reach nothing else, which is what the proof of thread safety says (`theorems/threads.py`). Classes with a `__del__` are left out.
- **Memory**: a call for which thread safety is proved has memory of its own. New objects are cut from one large piece, and the part only moves the end back. This works with one thread too, while the GIL is kept: the first call uses own memory, later ones whichever way was faster.
- **`early`**: an object goes as soon as its variable is not read any more, where nobody can notice. This makes more parts end in the same place. It is done only in functions that get memory of their own: done everywhere, it made `hexiom` 16% slower.

Result: `binarytrees` 12.7 → 2.2 ms, `linkedlist` 4.3 → 2.3 ms. The other small programs are unchanged, and so are nearly all the official ones: their objects are also changed from outside, so that the proof does not go through.

Tests: `tests/test_region.py` has 24 shapes, some put together by hand because the compiler seldom makes them. `tests/fuzz_region.py` makes random programs with trees and chains, and overwrites all memory that goes back. Each condition was taken out once, and the tests failed each time, except for one (that two parts must not overlap halfway), which the other conditions already rule out.

`FASTPY_REGION=off` and `FASTPY_SOLO=off` turn it off.

## References that are handed on: `hand`

```python
while c is not None:              # turns a linked list round
    nxt = c.next
    c.next = prev
    prev = c
    c = nxt
```

Python counts up and down four times in each round, and afterwards every count is as before. But `prev` is not read again before it gets another value, so its reference can go to `c.next` as it is. The same goes for `c` and `nxt`, and what `c.next` held goes to `nxt`.

- **Theorem** (`library/hand.lean`): the count of an object is the number of variables and fields that hold it. This stays true if `p = q` empties `q` instead of counting; and if `q` is not read before it gets another value, the program sees the same objects.
- **Premises** (checked by `core/hand.py`): `q` is not read again on any way, also not after an exception or where Python takes over; no address is in use that only `q` kept alive; and nobody can notice if the object goes earlier (no `__del__`).
- **A parameter that walks along a chain** (`c = c.next`) becomes a variable of its own, so that the parameter itself stays what the caller holds. Then `borrow` applies.

Tests: `tests/test_hand.py`, and random programs in `tests/fuzz_hand.py`, which overwrite freed memory and look for objects left behind. Several of the conditions cannot be seen to matter in these tests: taken out one at a time, nothing fails, because another condition rules the case out first. They stay, as they are what the theorem asks for.

`FASTPY_HAND=off` turns it off.

## A second copy of a loop: `twin`

In `a[i][j]` of a class with its own `__getitem__`, each access looks again at the class, the size and the format of the data. They do not change in the loop, but the loop contains ways for the unexpected, such as an unknown class or a call into Python, and after those anything may have changed. So LLVM cannot move the checks out.

Therefore the loop gets a twin. When something unexpected happens, the program goes on in the twin and does not come back. What is left of the first loop has no unknown calls.

- **Theorem** (`library/twin.lean`): if each block of a program is a copy of a block of another one, and its jumps go to copies of where the jumps of the other go, both do the same, whichever copy is chosen.
- **Also needed**: one common way out of each function, so that LLVM sees that a call that was put in place gave no error.

`FASTPY_TWIN=off` turns it off.

## Variables that do not count: `borrow`

`for m in self.items: ... m.next ...`: the object `m` points to is held by the list, so having `m` increment and decrement the count once more is wasted work. The compiler remembers **by which path a variable obtained it** (which variable, through which fields or the contents of which list). As long as nothing along this path is changed, the object cannot disappear, and the counting can be left out.

- **Theorems** (`library/borrow.lean`): `kept`: objects reachable by a path are all held up by counted references, so their addresses will not be taken by new objects. `borrow`: as long as nobody sets that variable and nobody writes the fields along the path, an uncounted variable is equivalent to walking the path again, and the program prints the same things.
- **Premises** (checked by `core/borrow.py`): the variables, fields and list contents on the path are not changed before use; function calls use the function's summary (which fields it changes), and an unknown call counts as changing everything.
- **Objects of unclear class** (`list[object]`, or possibly having `__del__`) have stricter conditions: as long as the variable still holds the object, the path must not break, otherwise the object would disappear earlier than in Python. If the path breaks only after the loop, a count is added before that point.
- **Rarely taken paths** (handing over to Python, unexpected class, exceptions): the count is added before entering; when returning from there to the loop, the variable comes back with its own reference (`$own_`), which is given back only at the next change of value. So a rarely taken path inside a loop no longer makes the whole variable lose borrowing.

`FASTPY_BORROW=off` turns it off. `python3 tests/fuzz_borrow.py` generates random programs that specifically remove an object from its original place between "obtaining the object" and "looking at it again", and runs them with an allocator that overwrites freed memory; another check (`FASTPY_CHECK_BORROW`) keeps the counting and confirms at every use that someone else really still holds the object. `tests/test_borrow.py` contains minimal programs for each case.

- (Sixth round) After objects of unclear class were added to the random programs, a bug that had existed since the first version was found: `list[tuple[object, T]]` was treated as a "list containing only numbers", so `pop` was considered not to affect any object, and memory was still used after being freed. `tests/test_borrow_any.py` has fixed examples.
- (Sixth round) New checks: "do not borrow if the path breaks" has three layers (at the break, when giving back the count, and when entering an exception), and an error appears only when all three are removed together; "add the count first", "rarely taken paths must give it back", "fields look at the root class of the family" and "a tuple is not a number" are each detected when removed individually. For the two items "the original owner is replaced during a detour" and "a variable of unclear class is kept until the end on an exception path", no program has yet been found that goes wrong without them; they are kept as a defence.
- Removing 18 checks one at a time, 14 are detected by tests (two of them back each other up, and an error appears only when both are removed). For the other four (`moves`, `takes`, `sole`, variable type has `__del__`), no program has yet been found whose answer is wrong without them; they are kept as a defence.
- Effect (official programs, default mode, compared on the same machine with it on and off, taking the faster of two runs each): raytrace −21%; hexiom, richards and nbody about −11%; barnes_hut −5%; no measurable difference for deltablue and chaos. Compilation is about 4% slower.
- Not yet possible: function return values always carry their own reference (deltablue's `weakest_of`, dict lookups), so these still have to be counted.

## Generators: `push`

```python
for x in tree:        # Tree.__iter__ has yield from self.left
    s += x
```

Done the Python way, a generator object has to be allocated for every node, and every item goes in and out once per level. `push` turns this around: the loop body becomes a function, the generator calls it directly at each `yield`, and `yield from self.left` becomes a direct recursive call, with no generator object at any point.

What `push.lean` proves is **the transformation itself**, not a single expression: for any generator (including recursive and nested `yield from`) and any loop body, the two ways of execution give the same result, and the converse holds too. When the body leaves midway, it is also possible to restore where the generator was stopped at that time. This last point makes all of the following cases correct:

- `break`, `return`, and exceptions raised by the loop body or the generator;
- in `exact` mode a number does not fit and Python takes over from the middle: only then is the generator object constructed, with the state where it should be stopped;
- someone replaces `__iter__` halfway through the loop.

Time per item (ns, same machine, C is about 1.3):

| | Without theorem | With theorem | `exact` without | `exact` with |
|---|--:|--:|--:|--:|
| Traverse a tree of 100,000 nodes and sum it | 62 | 5.3 | 66 | 6.4 |
| `for v in count(n): s += v` | 14 | 1.1 | 16 | 1.5 |

The official pyperformance generators benchmark: 7.3 → 0.62 ms, going from 56 times the time of C to 5 times (`exact` is the same). This program only traverses and does not use the value of each item.

Cases where it is currently not applied (generator objects are used as before, with the same answers): the generator has `try`/`with`, the return value of `yield from` is used, looping over an object of unknown class, and uses other than `for` (`next(g)`, `list(g)`). Compile time increases; on randomly generated programs it was measured at 1.2–1.7 times as long.

## The first mode: no-side-effect

```python
@native(no_side_effect=True)
def median(xs: list[int]) -> int:
    ys = list(xs)
    ys.sort()
    return ys[len(ys) // 2]
```

This is a goal to be proved, not a declaration. Change `list(xs)` to `xs`, and the first call raises `NotProved` and points out which line changes `ys`. It can be used in both the default and the `exact` mode. To look at a whole file and have Lean check every proof:

```bash
python3 -m fastpy.theorems prove file.py
```

**Definition** (`library/effects.lean`, IR level): whatever arguments it is called with and at whatever moment execution stops, the objects that existed before the call have the same contents as before the call. So sorting and modifying a list you created yourself is not a side effect; raising an exception midway is also covered. Printing and calling uncompiled code cannot be proved.

**The proof** has two levels:

1. A general theorem, proved only once: if a small checker is satisfied with every instruction of a function, then the function has no side effects.
2. For each function: the compiler finds "which variables point only to things newly created by this call", Lean computes the result of the checker, and the theorem above is applied. Called functions are checked together, and are looked at separately according to "whether the argument is new or old", so "handing a list to another function to fill" can also be proved. 7,500 instructions take less than 1 second.

At compile time Python performs the same analysis, without needing Lean; only `prove` hands it to Lean for checking.

**Measured precision**: of 1,120 randomly generated functions, 718 changed nothing when actually executed, and 686 of them (96%) could be proved; there was not a single case of "said to have no side effects but changed something". Of the 184 functions in `tests/programs`, 63 are proved; most of the rest really do change things, are generators, or use objects of unclear type.

**Not counted**: reference counts, the traceback and cause of exception objects, and which exception is currently being handled; time and memory are not discussed either.

**What still has to be trusted** is the translation table (`theorems/effects.py`): what each IR instruction may do. Anything unrecognised is treated as "anything may happen". `tests/fuzz_effects.py` actually runs functions to verify this table; `tests/test_effects.py` additionally introduces 16 deliberate errors, of which 15 are caught; the remaining one (list length) always has another instruction recording the same change, so no difference can be seen.

**Limitations**:

- What is proved is the meaning of the original program, that is, the IR before optimisation; the optimisations themselves are not proved. The part of `exact` mode that Python takes over relies on "Python does the same thing".
- Generators and objects of unclear type cannot be proved.
- As soon as a new object contains an old object, everything taken out of the new object is treated as old, for example `p = Node(1, [], old); p.xs.append(1)`.
- Variables are not distinguished by order: after `ys = xs` followed by `ys = []`, `ys` is still treated as possibly old.
- It can only be written on module-level functions; class methods can be examined with `prove`.
- The compiler does not yet use this property for speedups.

## What still has to be trusted

The proofs only guarantee facts inside the model; the following are not proved:

- **The model.** `model.lean` states what `len`, `set`, `sorted`, integer division and so on mean in Python. If it is written wrongly, something else is being proved. Every kind of syntax has been compared with Python, as have random combinations, but this is testing, not proof: errors that appear only in special combinations may still be missed.
- **The compiler's conditions for applying a theorem**, that is, the judgements in "When not to apply a theorem" above.
- **The implementation of `push`.** The theorem proves the idea of the transformation; whether `fastpy/core/push.py` follows it is not proved and relies on tests and random comparison (`tests/fuzz_push.py`). This kind is weaker than expression rules: the right side of an expression rule is exactly the text that was proved.
- The other parts of the compiler, LLVM, CPython.

Random comparison has indeed caught problems: while developing `push`, a variable of the loop body collided in name with a variable of the generator and produced a wrong answer, although the theorem itself was not wrong.

## Limitations and next steps

- The left side of an expression rule must be an expression without side effects whose result is `int`, `bool` or `float`; the parameters are numbers, booleans or a series of numbers. Strings, dictionaries and multi-line statements do not work yet.
- The built-in functions the model knows are only `len set range any all sorted list sum min max`. To use others, their meaning must first be added in `model.lean` and `to_lean.py`.
- The compiler applies a rule only when the left side **is written the same way**; it does not first rewrite the program into another form and then search.
- There are no "theorems specific to your own program" yet: a user writing a fast version of some function and attaching a proof (this is how ACL2's `mbe` is used).

## Direction: modes and optimisation strategies are both theorems

Positioning: **a Python compiler paired with a proof system**.

### A mode is a definition plus a theorem

Numba has a no-python mode, Cython has `nogil`. Here they are written as properties and then proved for each function.

`no_side_effect`, `no_python`, `no_gil`, `known_types` and `parallel` are done; for definitions and usage see [modes and checks](modes.md). Not done yet: raises no exceptions, is certain to terminate.

An optimisation strategy is a theorem that "under these premises, the two versions are equivalent", for example: if the loop body is no-side-effect and the iterations are independent, then parallel execution is equivalent to sequential execution. So the compiler core does only one thing: **check which theorems hold, then apply them**. A mode written by the user becomes a goal to be proved; if it cannot be proved, the compiler points out where it gets stuck and does not simply trust the declaration.

Starting point: exact mode already analyses what a function changes, whether it runs external code, whether it raises exceptions and whether it terminates (`Sum` in `core/exact.py`). These are results of analysis, not proofs checked by Lean.

### Layering the proofs

- **The IR (intermediate representation) level**: axioms and real proofs go here. There are few operations with fixed meanings, which are easy to write as axioms. The current `model.lean` directly describes a few built-in functions at the Python level; these are to be moved here later.
- **The Python level**: the semantics change with versions, so writing axioms directly is error-prone, but the intent can be seen. So it is used as guidance: statements at the Python level are translated into proof goals at the IR level.
- **Modules in external languages**: properties are written down at the call boundary. Those that can be proved are proved, and those that cannot are marked as assumptions, so that the proofs extend at least to part of the extensions.

### Between the Python level and the IR level (proposed 2027-01-01, not done yet)

At present each of the two levels has a bit of a Lean model: `model.lean` describes a few built-in functions of Python, and `effects.lean` describes what IR instructions change. **The translation in between (`core/lower.py`, about 4,600 lines) is not proved** and relies only on comparison with Python. Only when this gap is filled can the theorems of the two levels communicate.

What has to be proved is not "equality" but that the IR is **faithful to** Python: starting from corresponding states, when the IR finishes, the results, exceptions and side effects are the same as Python's; when it cannot (for example, an integer does not fit), it must stop in a state that can be handed back to Python. The default mode has one more permitted outcome: raising `OverflowError`. One direction is enough, because the IR has fewer states than Python, and the two sides are not in one-to-one correspondence.

The approach is not to prove the whole of `lower.py`, but to **attach a correspondence table to every translation** (translation validation): which IR position corresponds to which line, which register is which variable, and which representation is used. What Lean checks is this correspondence; the translation program itself does not need to be trusted.

It is useful in both directions:

- Downwards: things proved at the Python level (ranges, no side effects, loop termination) become premises at the IR level directly and are used to remove checks.
- Upwards: when a proof at the IR level fails or finds a contradiction, map it back to which line and which variable of the source code.

First step: functions containing only `int`, `bool`, assignment, `if`, `while` and `return`. The correspondence is proved once for each representation (`int` to 64 bits, `float` to double, `list` to native array) and reused afterwards.

### What the semantics of Python is based on (2027-01-01)

In CPython only the syntax has a machine-readable definition (`Grammar/python.gram`, `Parser/Python.asdl`); the semantics is described by the text of the reference manual, and where it is not clearly written, CPython's behaviour decides. So we supplement it ourselves with a semantic model, fixed on 3.14.4, with every rule marked with which class it belongs to:

| Class | Example | How the model writes it |
|---|---|---|
| Language guarantee | left-to-right evaluation, `dict` keeps insertion order | as an axiom, which should also hold across versions |
| Actual behaviour of 3.14 | when objects disappear, the timing of `__del__`, error messages | followed too, but marked with the version, and listed if a proof uses it |
| Not fixed | addresses, the order of a `set`, the timing of thread switches | written as "any of them is possible"; proofs are not allowed to depend on it |

Source: `Python/bytecodes.c` writes out, in a small language, what every bytecode does to the stack. It is the closest thing to a formal semantics, and a skeleton can be derived from it semi-automatically. But most of the real work is handed to C functions (addition calls `_PyEval_BinaryOps`), and for that part we have to write the model ourselves. Whether the model is right still relies on comparison with CPython, done the same way as `model.json`.

The other direction is also feasible: translate Python to IR first, determine the meaning at the IR level, and then pull it back to the Python level. Addition suits this approach: the IR has few, fixed operations, and the meaning of `a + b` on `int` is determined by the IR's addition plus "hand back to Python if it does not fit". The price is that pulling it back requires first proving that the translation is faithful, so for now it is treated as a conjecture.

### What is not yet proved is first taken as a premise: conjecture

There is a great deal of foundational material, and proving all of it before building upwards would take most of the time. So proofs may be built on conjectures, and Lean itself (`#print axioms`) lists which ones each proof uses.

The form is `conjectures/name.py`, with just one `says(...) -> bool`, turned into a Lean statement with the same translation as theorems; proofs write `Conjecture.name`.

| State | How it arises | Result |
|---|---|---|
| Unproved | only the `.py` | An axiom to Lean. Every `check` looks for counterexamples with 20,000 sets of random parameters. The certificate records `assumes`, and by default the compiler **does not use** the theorem; only `FASTPY_CONJECTURES=1` uses it |
| Proved | `name.lean` is added | It becomes an ordinary theorem, the dependency disappears automatically, and it is used by default |
| Refuted | a counterexample is found | All certificates that depend on it are revoked, and the counterexample and the affected theorems are listed |

- `python3 -m fastpy.theorems` lists every conjecture and the theorems that depend on it; trace from here when something goes wrong.
- The proof of a conjecture may in turn use other conjectures, and dependencies are passed all the way up; proving each other (a cycle) is rejected.
- Risk: a wrong conjecture is equivalent in Lean to contradictory premises, from which anything can be proved. So theorems that depend on one are not used by default; not finding a counterexample does not mean it is right either.
- At present it can only state things that `to_lean.py` can translate (integers, truth values, lists and a few built-in functions); statements about the IR such as "the translation is faithful" cannot be written yet.
- Test: `tests/test_conjectures.py` (removing any of the seven safeguards one at a time makes it fail).

### Proofs and testing

- AI can propose a fast version and a Lean proof from a readable version, with Lean as the gatekeeper. The process of "automatically finding candidates and automatically proving them" has not been built yet.
- Random comparison is already optional (2026-12-29, see "With a sufficient proof, no further comparison is needed"). After the axioms are moved to the IR level, the same approach will be changed to comparing the IR model with machine code.
