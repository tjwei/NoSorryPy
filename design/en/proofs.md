# Program proofs: design notes

*Translation of the [original in Traditional Chinese](../zh-TW/proofs.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

Status: only an idea; implementation has not started. For the gaps, the experience of predecessors and the suggested order see [proofs-analysis.md](proofs-analysis.md). The last section lists the early forms already present in the current compiler.

## Principles

- Rust guarantees correctness with strict rules. The rules are **a sufficient condition, not a necessary one**: some correct programs are rejected too.
- We relax the rules: as long as a program is right, we try to let it keep Python's freedom ("we are all consenting adults").
- There are two costs. The rules become complex, and it is not easy for people to write them right the first time; and even when relaxed they are still not necessary and sufficient: some properties hold but cannot be proved, or are very hard to prove.
- What we get in return is more things that can be checked: not only memory safety, but also "this exception will not happen" and "this piece of `eval` will only do these few things".

So every property has three kinds of result, and the tool must tell them apart clearly:

| Result | Meaning | What the compiler does |
|---|---|---|
| Proved to hold | holds for all inputs | leaves out checks, error handling or ref counts |
| Proved not to hold | a counterexample is found | reports an error and gives the counterexample |
| Unknown | cannot be proved | keeps the run-time check, semantics unchanged; reports an error only when the user requires that it be proved |

"Unknown" must never be treated as "holds". That way, however weak the prover is, it only makes the program a bit slower and never makes it wrong.

## Example 1: the contents of `eval` always have a certain shape

A calculator program. `eval` generally cannot be analysed, but here there is a check before it, and the string is constructed by the program itself:

```python
FUNCS = {"sin": math.sin, "cos": math.cos, "sqrt": math.sqrt}

def calc(name: str, x: float) -> float:
    if name not in FUNCS or not math.isfinite(x):
        raise ValueError(name)
    return eval(f"{name}({x!r})", {"__builtins__": {}}, FUNCS)
```

What has to be proved is: the contents of `eval` are necessarily "function(x)", and the function is necessarily in `FUNCS`. The facts needed:

1. After the check, `name` equals some key of `FUNCS`, and its type is **exactly** `str`. A subclass of `str` can override `__format__`, and can still become arbitrary text after passing the check.
2. `x` is exactly a `float` (for the same reason), and is finite, so `repr(x)` is necessarily the way a number is written. Without `isfinite` this does not hold: `repr` would give `nan` or `inf`, which are names, not numbers.
3. With the two parts joined, the syntax tree is necessarily "call a name, with an argument that is a constant, or a minus sign plus a constant". The `repr` of a negative number has one extra negation node.
4. What the name looks up is necessarily the contents of `FUNCS`, and `FUNCS` has not been changed elsewhere.

Once proved, the `eval` is equivalent to `FUNCS[name](x)`, can be compiled directly into a function call, and it is also certain that nothing else gets executed.
Point 4 shows that this kind of proof cannot look at one function only; it also has to know whether the data in the module changes.

## Example 2: exceptions already ruled out need not be handled

Enforce error handling as Rust does, but allow it to be left out when an earlier check has already ruled the error out:

```python
def mean(xs: list[float]) -> float:
    if not xs:
        return 0.0
    return sum(xs) / len(xs)      # ZeroDivisionError is impossible

def lookup(d: dict[str, int], k: str) -> int:
    if k not in d:
        return -1
    return d[k]                   # KeyError is impossible
```

- Every function has a set of "exceptions that may be raised", inferred by the compiler; the caller must handle them, or let them appear in its own set.
- A check removes the corresponding exception from this set. The `KeyError` of `lookup` then need not be handled.
- If between the check and the use there is an action that might change `d` (another function, another thread), the fact becomes invalid. Free-threaded Python in particular needs care: it must be proved that `d` is not shared with another thread.
- Exceptions that almost any action may raise (`MemoryError`, `KeyboardInterrupt`, `RecursionError`) are treated separately, and handling is not forced.

## Example 3: a variable is certainly local, no ref count needed

```python
def norm(a: float, b: float) -> float:
    p = Point(a, b)               # p does not leave this function
    return math.sqrt(p.x * p.x + p.y * p.y)
```

`p` is not returned, not stored in a container or field, and not handed to a function that would keep it. In this case no ref count is needed, and the object does not even need to be allocated; the two fields can be put in registers.
One must first know for every called function "whether it keeps its arguments", so this property has to be recorded along with the function's type.

## Example 4: memory is certain to be released, no ref count needed

The object leaves the function, but a single release point can be identified, for example when there is only one owner and the object is released when the owner disappears:

```python
def build(n: int) -> list[Node]:
    return [Node(i) for i in range(n)]     # each Node belongs only to this list
```

- Three things have to be proved: there is only one owner at any time; every path (including exceptions) releases it exactly once; it is not used after release.
- Rust enforces this with ownership rules. We change this into proof: if it can be proved, the ref count is left out; if not, counting happens as usual, and the program runs either way.
- `__del__`, weakref, `sys.getrefcount` and handing an object to a C extension module can all see the reference count or the time of release, so for these objects it cannot be left out.

## Other things that can be checked

- An index is certainly in range, an integer certainly does not overflow, a `T | None` is certainly not None here.
- Files and locks are certain to be closed or released; uses outside `with` can be checked too.
- Two threads do not modify the same data at the same time.
- A string coming from external input enters SQL, the shell or `eval` without having been checked.
- A function has no side effects, so it can be cached or executed in parallel.
- A loop is certain to terminate; the preconditions and postconditions written by the user hold.

## Direction of the approach

1. **Facts follow the control flow.** `if`, `assert` and early `return` all produce facts; assignments and calls with side effects invalidate facts.
2. **Function summaries.** Possible exceptions, which arguments are modified, which arguments are kept, whether there are side effects. Summaries are inferred by the compiler and can also be written in a separate file.
3. **From simple to complex.** First use cheap analyses such as intervals and finite sets, then hand over to an SMT solver, and only at the end proofs written by people (for example Lean).
4. **Users can require proof.** Normally "unknown" keeps the check; where it is marked that proof is required, "unknown" is an error, and it is explained which fact is missing.
5. **Users can vouch for things themselves.** What cannot be proved but a person knows to be right can be marked; such places must be listable, and by default they are still checked at run time.

The hardest part is aliasing and side effects: any call in Python may modify data elsewhere. Native types and `@native` classes have a small scope and clear rules, and are a suitable place to start.

## Early forms already present

`fastpy/core` already does a few very small proofs, keeping the check when they cannot be proved:

- Integer range analysis (`passes.ranges`): when it is certain there is no overflow, the check is removed.
- Loop indices (`passes.version_loops`): the range is tested once before entering the loop, and if it holds, the version without checks is taken.
- Unassigned variables (`passes.resolve_unbound`): if there is certainly a value, the check is removed; if there is certainly none, an error is reported at compile time; if uncertain, it is checked at run time. These are exactly the three kinds of result above.
- Whether a function modifies a buffer passed in (`Module.find_writes`): an example of a function summary.
