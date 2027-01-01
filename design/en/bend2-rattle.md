# Bend 2 and Rattle: what they changed, what they proved

*Translation of the [original in Traditional Chinese](../zh-TW/bend2-rattle.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

2026-12-27, obtained by reading source code and documentation. Nothing was built, and no proof was run, so it has not been confirmed that the proofs really pass.
Bend 2: `bendlang/bend`, commit `6dda2093`. Rattle: `anthropics/rattle`, commit `3237c149`.

## Comparison

| | Bend 2 | Rattle |
|---|---|---|
| Language | a pure functional language with Python-like syntax | a new Rust-like language |
| What is proved about the language itself | the core type theory (Lean): consistent, terminates, proved equalities hold | the back end: properties that hold in the IR also hold in the x86-64 executable |
| Not proved | the everyday checker, the transformation programs, the code generator, the runtime | the front end (source to IR), the core of the proof tool, the machine model |
| Do proofs affect the generated code | no | yes: checks for arithmetic and indexing are not generated. But no path was found for passing general properties to the optimiser |
| When it cannot be proved | the check does not pass | a compile error in the ordinary mode; in Rust mode it becomes a run-time check |
| Self-described status | bugs expected | research preview, not maintained |

## Bend 2's changes and the reasons

"Author" means the author has written it; "guess" is our inference.

| Change | Reason | Cost |
|---|---|---|
| By default a value can be used only once | Author: when to release can be decided at compile time, suited to GPUs; also avoids logical contradiction | a closure can be called only once, and an ordinary `map(f, xs)` needs a workaround |
| No variable reassignment; only arrays with a single owner can be modified | Author: nobody can see the modification, so there is no aliasing problem | parallel writes to the same array need `@unsafe` |
| No `for` or `while`; recursion must terminate | Author: a function that does not stop can "prove" anything | a server has to count down a number; there is no mutual recursion |
| No exceptions | Guess: hidden exits make proofs harder | failure has to be expressed with return values |
| No classes | Guess: shared mutable objects conflict with single ownership | |
| Integers are only U32 and Nat, floating point only F32 | Author: Metal has no f64; Nat stops above 2^48 | not suited to ordinary numerical programs |
| Types must be written out, no tactics | Author: checking is faster, and proofs are expected to be written by AI | proofs are very long; the author himself says a mathlib is missing |
| Gave up Bend 1's HVM2 | Author: limited by 24-bit integers and a memory cap | parallelism has to be written explicitly |

The way it makes proofs feasible is to remove the things in Python that are hard to prove: aliasing, reassignment, exceptions, dynamic classes, big integers. We want to keep ordinary Python and cannot do the same; we can only prove local facts, and prepare a fallback for every fact.

## What has been proved

**Bend 2** (50 in the demos, 54 evaluation problems)
- The result of insertion sort is ordered, and is a permutation of the original.
- Parallel summation equals sequential summation, only for that one algorithm, not for the runtime.
- The optimisation of typed expressions does not change the result.
- A certain game can never be won; the world does not move while paused.
- Some specifications are weak: for parallel sort only the sum being unchanged was proved, not that it is ordered.

**Rattle**
- zlib: decompression is correct, compressing and then decompressing gives the original data, it terminates and does not panic. The specification is their own reference decoder; agreement with real zlib is only tested.
- 17 `f32` functions are correctly rounded for all inputs.
- A small compiler, error bounds for ray tracing (according to its README).
- Most of the standard library is proved safe; most of it does not yet have a functional specification.
- The amount of proof is about 2 to 3.5 times that of the code.

## What can be proved

| Property | Bend 2 | Rattle |
|---|---|---|
| Functional correctness | yes | yes |
| Termination | yes | yes |
| Index in range | can be stated, but does not affect speed | yes, and the check is removed |
| Integers do not overflow | can be stated | yes, and the check is removed |
| Floating-point error | barely possible | yes |
| No data race | holds naturally for pure functions, except `@unsafe` | yes |
| IO | only the pure part | the order and contents of system calls |
| Execution time, stack usage | no | no |

Rattle's theorems allow any call to abort because of insufficient stack.

## What can be taken and used

1. The proposer need not be trusted; the checker must be small (Rattle). `infer.py` and `check.py` already have this form.
2. Facts become modes of IR operations, and the back end need not understand proofs (Rattle).
3. Without a proof, keep the check (Rattle's Rust mode).
4. The proof obligations of every operation have fixed names, which can serve as the index of the proof files (Rattle).
5. Specifications are written by people and proofs by AI, placed in separate files (both).
6. Proof files must be bound to a hash of the source code; stale caches are the most common source of wrongly accepted false statements listed in Rattle's documentation.
