# Program proofs: gap analysis and the experience of predecessors

*Translation of the [original in Traditional Chinese](../zh-TW/proofs-analysis.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

This is a review of [proofs.md](proofs.md). Places marked "from memory" were not checked against the original sources and must be confirmed again before being cited.

## Conclusions

1. There are precedents for the direction. "Proved / disproved / keep the check if unknown" is the hybrid type checking of 2006; "not demanded normally, required only at key places" is close to SPARK's staged adoption.
2. There are existing Python verification tools, but all the ones found are checking tools; none was found that takes proof results and uses them to make Python programs faster. This is where we have the best opportunity.
3. The largest gaps in the original notes are four: whether the specification itself is right, where loop invariants come from, when the assumptions a proof depends on become invalid, and how to let people see the places that are "unknown".
4. It is suggested to do "which exceptions will not happen" first, and not to start from `eval`.

## What predecessors have done

| System | Approach | Meaning for us |
|---|---|---|
| [Hybrid type checking](https://courses.cs.washington.edu/courses/cse590p/06wi/popl06-hybrid.pdf) (Flanagan 2006) | prove what can be proved, report an error for what can be refuted, and automatically insert run-time checks for the rest | the same as our three kinds of result; the semantics can be consulted directly |
| [SPARK/Ada](https://www.adacore.com/uploads/techPapers/spark_avocs_2018.pdf) | divided into five levels: conforming to the subset, data flow, no run-time errors, key properties, full functional behaviour | the order in which industry actually adopts it. The official advice is to start from a goal of small scope that is not too hard, such as "no run-time errors" |
| [Nagini](https://github.com/marcoeilers/nagini) (ETH) | verifies type-annotated Python, handling aliasing and threads with "permissions" | the closest Python precedent; it can prove memory safety, freedom from data races and user-written assertions, but the specification has to be written by a person |
| [ESBMC-Python](https://arxiv.org/pdf/2407.03472) | bounded model checking: division by zero, overflow, index out of bounds | the 2024 paper supports only int, float, bool and basic structures; it has found real problems in the Ethereum consensus specification |
| [CrossHair](https://crosshair.readthedocs.io/en/latest/limitations.html) | symbolic execution, looks for counterexamples | suited to the "does not hold" box. The documentation says explicitly that finding no counterexample does not mean it holds; floating-point numbers are approximated by reals, so it never claims to have completed a proof |
| [ESC/Java](https://www.cs.utexas.edu/~tdillig/cs395/esc.pdf) and [Houdini](https://typeset.io/pdf/houdini-an-annotation-assistant-for-esc-java-3deoe0a2z2.pdf) | the former deliberately seeks neither completeness nor soundness; the latter first guesses a large pile of annotations and then eliminates them one by one | the annotation burden is the main obstacle to adoption; "guess first, then verify" can be used for loop invariants |
| [Unevalizer](https://www.cs.au.dk/~amoeller/papers/unevalizer/) (ISSTA 2012) | uses data-flow analysis to rewrite JavaScript's `eval` into ordinary programs | exactly the approach of Example 1 |
| [LiteralString](https://peps.python.org/pep-0675/) (PEP 675), [Pysa](https://pyre-check.org/docs/pysa-basics/) | the former uses a type to state that a string comes from the source code, the latter tracks the flow of external input to `eval` | much cheaper than a full proof and can serve as the first layer. Pysa loses accuracy for functions whose source it cannot see |
| [Counting Immutable Beans](https://arxiv.org/abs/1908.05647v1) (Lean), [Perceus](https://www.microsoft.com/en-us/research/publication/perceus-garbage-free-reference-counting-with-reuse/) (Koka) | the compiler infers which parameters are only "borrowed" and inserts counting precisely | a direct reference for Examples 3 and 4. Their languages are mainly immutable data; Python's mutable aliasing is harder |
| [LOAD_FAST_BORROW in CPython 3.14](https://github.com/python/cpython/pull/130708) | when a local variable outlives the stack entry, the count is not touched | CPython itself already does the simplest kind, which proves this road is passable |
| [CUDA Rust preview](https://nvidia.github.io/cuda-rust/cuda-oxide/gpu-safety/verified-kernels.html) | the compiler removes bounds checks only after a Lean 4 proof holds | a real example of "proof in exchange for speed", still at an early stage |

## Gaps in the notes

**1. Example 1 was originally wrong.** Testing found two errors (already corrected in proofs.md):

- The syntax tree of `repr(-1.5)` is "minus sign plus constant", not a constant.
- Subclasses of `str` and `float` can override `__format__` and `__repr__`. Such objects can pass `in FUNCS` and `isfinite`, yet become arbitrary text when put into an f-string. So the facts must include "is **exactly** `str`", and not merely "is a kind of `str`".

Even a short four-line example, deliberately chosen, had omissions. This shows that reasoning written by people is unreliable; it must be checked by tools, and also tried against counterexamples.

**2. Nobody proves whether the specification is right.** A tool can only prove "the program conforms to the specification". If the specification is wrong or too weak, a successful proof is useless. At the least it must be possible to check that the specification is not vacuous, for example whether any input can satisfy the precondition, and to run random tests with the specification.

**3. Loops are not mentioned at all.** None of the examples in the notes has a loop, but real programs almost all get stuck on loop invariants. There can be three layers: interval analysis (already present), Houdini-style guess-then-verify, and asking an AI to propose and then verifying with a tool.

**4. "Does not hold" must be stricter.** The counterexample given by a prover may be a value that no caller would ever pass, or merely the result of a model that is too coarse. An error can be reported only when the counterexample is actually executed and reproduced; otherwise it can only count as "unknown".

**5. Assumptions become invalid.** A proof depends on "`FUNCS` has not been changed" and "this method has not been replaced". Every proof must be recorded together with its assumptions, and is void once an assumption is broken. There is already a small early form of this: the new pipeline watches module variables treated as constants and discards the compiled code as soon as one changes. But a function that is currently executing does not yet stop; this is a known hole.

**6. Proofs are unstable.** [Mariposa](https://www.andrew.cmu.edu/user/bparno/papers/mariposa.pdf) tested 17,043 SMT queries from six verification projects; in some projects as many as 5% succeed or fail intermittently because of unrelated small changes, and switching to a newer version of the solver is often worse. For us this is "change one line of a comment and the program suddenly becomes slow". So proof results must be cached, resource limits must be a fixed number of steps rather than time, and commonly used optimisations must not depend on SMT.

**7. "Unknown" must not happen silently.** The semantics are unchanged, but the speed changes. It must be possible to list: which line still keeps a check, and which fact is missing.

**8. The interface of exceptions.** Java's checked exceptions are the biggest cautionary tale: when a lower layer gains one more exception, every layer above has to change; many people simply write an empty `catch` (the source of the criticism, from memory, is a 2003 interview with Hejlsberg). Therefore:

- Within a module the compiler infers them; only externally visible functions write them out.
- It must be possible to express for a function passed in: "whatever it raises, I raise".
- Not handling one only gives a reminder and is not forced, which fits "we are all consenting adults".

**9. The semantics of numbers.** Native int overflow raises an exception, so proofs must use 64-bit integers and not unbounded ones; floating-point numbers cannot be treated as reals, and `nan` and rounding must be taken into account.

**10. The time of release is visible too.** Leaving out counting may change the timing of `__del__` and of file closing. Also, reference cycles have no single owner, so the approach of Example 4 does not apply, and the gc is still needed.

**11. The prover itself can be wrong.** Once an optimisation trusts a wrong proof, a missing check becomes a memory error, which is more serious than an ordinary bug. Every kind of omission must have a test mode that "keeps the check and compares", used together with the existing fuzz testing.

## The change brought by AI

In the past this kind of tool was hard to spread, mainly because annotation and proof cost too much human effort. [A 2025 benchmark](https://arxiv.org/abs/2509.22908) has 12,504 specifications, and the success rates of off-the-shelf models are 82% for Dafny, 44% for Verus and 27% for Lean.

This suits us: proofs written by AI need not be trusted; they count only after the tool has checked them. But the bottleneck moves to the specification, that is, gap 2: an AI may write a specification that can be proved but is not the one you want. A person's work changes from writing proofs to reading specifications, so specifications must be easy to read, ideally ordinary Python expressions.

## Suggested order

| Step | Content | Why |
|---|---|---|
| 1 | infer "the exceptions that may be raised" for every function, and list every remaining check | every error exit in the IR is already marked, so the cost is lowest, and it corresponds directly to Example 2 |
| 2 | facts follow the control flow: non-empty, not None, key exists, ranges | makes the list of step 1 shorter, and at the same time makes the program faster |
| 3 | function summaries: which arguments are borrowed, kept, or modified | the premise for saving ref counts; Lean already has a ready-made approach |
| 4 | a form such as `require`: this must be proved here | it has practical value only once the first three steps exist |
| 5 | strings from finite sets, handling `eval`, SQL and the shell | first tracking at the level of LiteralString, then the shape of the syntax tree |
| 6 | SMT and Lean, plus AI proposing invariants | the strongest and also the least stable, used only where the user requires it |

The criterion for success or failure: take the existing benchmarks and PyPI packages, and measure "how many checks are proved unnecessary" and "how much faster it became". If the numbers are small after steps 1 and 2, the later investment should be reconsidered.
