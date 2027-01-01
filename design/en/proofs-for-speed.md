# Speeding up ordinary Python with program proofs: usable results and entry points

*Translation of the [original in Traditional Chinese](../zh-TW/proofs-for-speed.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

Status: preliminary assessment (2026-12-27). The literature search was only a dozen or so searches, with a few of the papers read (some only as abstracts or second-hand reports); it is not a complete survey.

## The topic

Ordinary Python programs are not rewritten. Next to them goes a file similar to a Cython `.pxd`. What it contains is not "please trust me" annotations, but facts that come with proofs. The compiler adopts only facts that pass the check; parts without proofs run as before. Anyone may write the proofs; AI only makes the cost practical.

## Two kinds of fact to prove

The goal is speedup, which differs from Bend 2 (oriented towards termination and logical correctness). Rattle overlaps with us only in the part that removes overflow and index checks.

1. **Data types**: where Python has no annotations, once the type is proved it can be compiled to native code.
2. **Data contents**: value ranges, lengths, properties of container elements. Once proved, checks can be left out and Python's integer semantics are preserved.

Proofs are an extra layer added on top, so the underlying compiler must first be able to handle ordinary ways of writing.

## Conclusion

It is worth doing, whether or not it is published. What earlier people have done can be used directly, saving us from finding our own way; what the literature we found has not done is our entry point.

**The goal is to make ordinary Python faster.** A paper is a by-product: if any one of the entry points below produces a clear speedup, there is something to write about.

## What can be used directly

| What to take | Where from | Where we use it |
|---|---|---|
| The whole set of rules for "if the proof holds, switch to the fast version, with unchanged semantics" | ACL2's guard and `mbe` | The semantics of the proof file are designed directly on this model |
| Specification and proof kept in separate files; the AI is not allowed to change the specification | Bend 2, Rattle | The format of the proof file |
| The caller is responsible for proving the index valid, and the callee does not check | Rattle | Preconditions in function summaries |
| Prove what can be proved, keep the check for what cannot | hybrid type checking, Gradual C0 | Handling of the three outcomes |
| Inferring which parameters are only borrowed | Lean, Koka | Saving ref counts |
| AI proposes, a checker guards, fall back on failure | Agentic Verified Optimization | The process for producing proofs |
| The method of translating Python to Lean | PastaLean | Backend when strong proofs are needed |
| Start from a small goal and introduce in levels | SPARK | Development order |

## What earlier work has not done, where we can come in

Limited to the literature we found:

1. **Existing ordinary Python benefits without rewriting.** Rattle and Bend 2 require changing language, ACL2 is limited to its own subset, and Static Python requires people to write annotations. We already have a compiler that can run general Python, and can build directly on it.
2. **Prove for speed, and measure what each kind of fact is worth.** The purpose of most verification work is correctness. We did not find anyone who listed, for Python, "which fact buys how many times".
3. **Prove that "the iterations of a loop do not affect each other", so that ordinary Python is parallelised automatically.** free-threaded Python has just matured, the timing is right, and the effect may be the largest.
4. **Integers that fully follow Python semantics, with the speed of machine integers.** Use int64 where it can be proved, and keep big integers where it cannot. Most current tools make the user choose one side.
5. **Proofs carry assumptions, and the assumptions are watched at run time.** If a module variable or method is replaced, fall back to ordinary execution. This lets proofs be used on a language as dynamic as Python; we already have a prototype that watches module variables.

## The closest earlier work

| Work | What is the same | Difference |
|---|---|---|
| ACL2's [guard verification](https://www.cs.utexas.edu/~moore/acl2/current/combined-manual/index-seo.php?xkey=ACL2____GUARD) and [mbe](https://www.cs.utexas.edu/~moore/acl2/current/combined-manual/index-seo.php?xkey=ACL2____MBE) | A dynamic language (Lisp); once the proof holds, a faster way of execution is used. The closest in principle | It works on ACL2's own side-effect-free subset, not on existing ordinary programs |
| [Rattle](https://github.com/anthropics/rattle) (Anthropic, 2026-12-17) | If the caller proves the index is in range, no bounds check is done; proofs can be put in separate files | A new Rust-like language; programs must be rewritten |
| [Bend 2](https://github.com/bendlang/bend) | Python-like syntax; specification and proof each have their own file | It is another language; having read the source, proofs do not affect the generated code. The author is not a large company |
| [Static Python](https://arxiv.org/abs/2206.13831) (Instagram) | Annotated Python, sped up by relying on sound types | Annotations are written by people, only types, no proofs |
| [Agentic Verified Optimization](https://arxiv.org/abs/2610.30188) (2026-10) | AI writes a faster version, adopted only if the Lean check passes | It works on Lean functions, proving that the old and new versions are equal |
| [PastaLean](https://arxiv.org/abs/2610.34205) (2026-10) | Translates Python into Lean to prove things | The purpose is verification; it does not speed up CPython programs |
| [HintPilot](https://arxiv.org/abs/2604.15041) (2026) | AI adds compiler hints to C/C++ | Guarded by tests, no proofs |
| [Corpse Reviver](https://ccs.neu.edu/~camoy/pub/corpse-reviver.pdf) | Proves that the checks of gradual typing cannot fail, and so removes them | Automatic analysis, on Racket (the latter from memory) |

Both Rattle and Bend 2 prove more than types; they can prove general properties. Our difference lies in "ordinary Python need not be rewritten" and "the purpose of proof is speed".

This field moves fast; four items in the table above are from the last three months.

## Our own experiment: removing checks alone has little benefit

Taking 43 benchmarks with type annotations, we forcibly removed the integer overflow and index checks, to measure the most that proofs could gain in this respect (for each item the fastest run within 0.25 s; the numbers have noise):

| | Geometric mean |
|---|---|
| Compiled code with annotations is faster than CPython | 29.8 times |
| Further removing overflow checks | 1.08 times |
| Removing both overflow and index checks | 1.08 times |
| Taking the fastest variant for each program | 1.14 times |

- Of the 43 programs only 14 become more than 10% faster, and 3 more than 50%: `floyd` 4.2 times, `intdot` 2.3 times, `collatz` 1.6 times. I guess the first two come from the loops becoming vectorisable; this is not yet verified.
- Programs without annotations currently run in object mode, at only 1.0–1.1 times the speed of CPython.

So the main room is in "no annotations → annotations", not in the 8% of "doing fewer checks". Effort should go into the former first.

In addition, `i * i` in `for i in range(1, 101)` cannot overflow; ordinary interval analysis can derive this, and our compiler already does. What really needs proof is ranges across functions and across data structures.

## Where proofs should be used

Choose facts that "automatic analysis cannot derive and that are expensive to check at run time":

1. **Integers do not exceed 64 bits, across functions and across data structures.** Here proof does not only buy speed: at present a native int overflow raises an exception, which differs from Python; with a proof it can be fast and also fully keep the original semantics.
2. **A container holds only one type.** At run time the whole list must be checked element by element; with a proof it need not.
3. **No aliases, no exceptions, loop iterations do not affect each other.** This buys vectorisation and parallel execution, possibly a speedup of integer multiples. It is especially meaningful together with free-threaded Python.
4. **Objects do not escape.** No ref count is needed, not even memory allocation.
5. **Methods and module variables will not be replaced.** Only then can they be called directly and inlined.

## Questions that need to be thought through first

1. **PyPy and JITs are fast without proofs, so why are proofs needed?** We must compare directly and find examples that a JIT cannot do, namely items 1 and 3 above.
2. **Checking the types once on entering the function is enough, so why prove?** For a single integer this is right; the cost is almost zero. So the focus should be on facts that are expensive to check.
3. **Would it not be faster for AI to rewrite directly in C or Rust?** We must explain that what is maintained is the same Python, and that there are guarantees.
4. **Who defines the semantics of Python?** A small and precise subset must be fixed first, for proofs to mean anything.
5. **What if an outside program changes `FUNCS`?** Proofs carry assumptions, watched at run time; if broken, fall back to ordinary execution.
6. **Can the proof checker and the compiler be trusted?** State clearly which parts are trusted, and use a large number of comparison tests for the rest.

## Proposed claim

> A proof file lets an unmodified Python program get speed close to that of hand-written annotations, while keeping the original semantics; wrong facts are rejected rather than producing wrong results.

The contribution could be three points:

1. The format of the proof file, and the mapping "fact → allowed optimisation", with a correctness argument.
2. A compiler that mixes proofs, run-time checks and ordinary execution. We already have the compiler half.
3. Experiments: which facts are worth how much speed, and how much automatic analysis, AI annotation and AI proof can each obtain. The third point has value in itself even if the results are not as expected.

## If it is to be published

Mainly **programming languages and compilers**, and formal verification second.

| Orientation | Venues |
|---|---|
| Complete system plus experiments | PLDI, OOPSLA |
| Compilation and optimisation experiments | CGO, CC |
| Python, gradual typing | ECOOP, DLS |
| Emphasis on proofs | CAV, CPP |

What we have now is about the starting point of a workshop paper. To reach PLDI or OOPSLA, unmodified real programs and clear speedups are needed.

## Do the cheap experiments first

Steps 1 and 2 are done, step 3 has completed the classification, and step 5 was first done with the official pyperformance; for the results see [untyped-experiment.md](untyped-experiment.md).

Before spending great effort, first answer "what is proof actually worth":

1. Remove all annotations from the 45 benchmarks, and take the speed of the hand-annotated version as the upper limit.
2. Use automatic inference only, and see how much can be recovered. The recovered part is speedup that needs no proof; take it straight into the compiler.
3. For the remaining gap, list one by one which fact is missing, and write the proof by hand or ask AI to write it.
4. Compare with PyPy, mypyc, and AI adding annotations directly without proof. For the last, record how often the annotations are wrong; this is the most direct evidence for "why prove".
5. Redo with pure-Python PyPI packages that were not specially picked.

The result of every step directly makes the compiler faster; the results of steps 1 and 2 decide which kind of fact proofs should be used on first.

## Not yet investigated

- The full citation context of the ACL2 papers, and whether anyone has applied it to other dynamic languages.
- Static Python was read only as an abstract. The source of Rattle and Bend 2 has been read; see [bend2-rattle.md](bend2-rattle.md).
- Research on Isabelle, Coq and F* producing efficient programs, and recent papers on Numba, Codon and mypyc, have not been surveyed systematically.

## What to write proofs in

Since 2026-12-28 there is a small [theorem library](theorems.md): Lean 4 is used to prove that two ways of writing are equivalent, the compiler automatically adopts the faster one, and adding a theorem does not require changing the compiler. Points 1 and 2 below already have minimal versions, but the model covers only a few built-in functions and generator transformations, not yet the whole IR; point 3 is not done yet.

Other parts have no proofs: `infer.py` proposes types, `check.py` checks types, and `passes.py` uses interval analysis to decide which overflow checks can be left out. All three are Python programs and are not themselves proved.

The suggestion is to use Lean 4, but not to put it into every compilation:

1. Define an ideal model of the IR in Lean, and prove each "fact → allowed rewrite", plus the property library. These are proved only once.
2. At compile time a small checker applies the already proved rules, so that it is fast enough.
3. Only for hard facts where the rules are not enough, write a Lean proof for that program.

## What to prove: starting from intent and measurement

- Do not look for theorems blindly. Measure first, and add the facts needed where speed is blocked.
- The person writing a program usually has intentions in mind: "this list holds only floats", "col will not exceed n", "this loop runs at most n times". It is reasonable to note them while writing; where they are not noted, a code reader or an AI proposes guesses.
- The two sources are treated the same: both are goals to be verified, adopted only when the checker passes them.
- Python already has a syntax for writing intent: `assert n < 1000`. It is checked at run time, so the code after it can use it directly, with no separate proof needed.
- Currently done in order: integer ranges, upper bounds on loop counts (sufficient conditions only), recursion depth, whether an exception can be raised. The others are added when measurement shows they are needed.

### Already achieved (2026-12-27)

`exact` mode: our own 44 programs went from 1.5 times to 26.4 times, with answers exactly the same as Python. The facts added one by one according to where things actually got stuck:

| Fact | Where used |
|---|---|
| Upper bound on loop counts | Accumulation does not overflow |
| Conditions on parameters and list lengths | Checked once on entering the function |
| Field ranges, watched on writes from Python | Counters in objects, random seeds |
| What a function changes and what it reads | Whether it can be redone on overflow |
| Mutually recursive functions do not give up | barnes_hut |
| The number held in `int \| None` fits in 64 bits | hexiom |
| A recursive result is only "accumulated step by step" and does not exceed the number of execution steps | sudoku, n-queens |
| Branches that can never be reached | `1 << v` |

These derivation programs themselves are not formally proved; at present we rely on random comparison, and on checking every claimed range at run time (`FASTPY_CHECK_RANGES=1`). This check caught a real error in the interval analysis, which also affected default mode; it has been fixed.

### Taking over from the middle (2026-12-28)

Proof is no longer the threshold for "can it be compiled"; it only decides whether to keep a check. Where something cannot be proved, a check is left, and when it fails Python continues from that statement.

- The takeover points are the start of each simple statement, the condition of `if`/`while`, and the place where `for` fetches the next item. What is handed over is: the variables that have values (for those that may not yet have a value, "whether it has a value" is handed over too), the remaining items of each enclosing loop, and the results of the calls already completed in this statement.
- The function on the Python side is generated from the same syntax tree, and uses a flag to jump to that statement. It is generated only on first use.
- When a result does not fit in 64 bits, the object is kept, so that the caller also takes over from its call site.
- After the takeover, Python may put a big integer into a native list/dict. The container changes type in place, and compiled functions discover it through their type checks. This is allowed only when no other compiled code still holds this container; otherwise the whole call is handed to Python from the start.

| Official program, relative to CPython | Before | After |
|---|--:|--:|
| chaos | 3.9 | 8–9 |
| hexiom | 0.6 | 7 |
| Geometric mean of 21 items (syntax added later, see untyped-experiment.md: 6.3) | 1.6 | 1.9 |

These two programs are now as fast as in default mode, and the answers are guaranteed to be the same as Python. Our own 45 programs could already all be proved, so their speed is unchanged.

Random comparison caught three bugs, which were fixed: the takeover plan adopted was not the one from the analysis finally chosen; a loop wrapped in another statement was rerun from the start; each takeover point had its own temporary objects, which made LLVM's machine code generation go from 0.8 s to 41 s (they are now shared).

### A fact in use becomes invalid during execution (2026-12-28)

"Methods and module variables will not be replaced" is an assumption, not a proof. Originally only the next call would use the new one; now it is also discovered halfway through execution, and Python takes over ("something in use gets replaced in the middle of execution" in the [README](readme-2027-01-01.md)). So the compiler can safely adopt this kind of assumption: when it becomes invalid things only become slower, never wrong.

### Not yet done

1. **Ranges of container contents**: `left[x] -= 1`. With takeover available this only affects speed (one check fewer), and no longer decides whether it can be compiled.
2. **Generating different versions per call site**: the same function has different known ranges and types at different call sites, and each can be optimised separately (like Rust compiling a crate from source). At present only LLVM inlining does part of this; the analysis conclusion is one per function, and does not cross modules either.
3. **Getting input ranges from test data**: take the ranges observed at run time as guesses, check them at the function entry, and hand to Python if they do not match. The entry check already exists; the guesses are currently a fixed set of sizes that are tried, and observed values are not yet used.
4. 64-bit unsigned arithmetic (`& (2**64 - 1)`), which `hash` needs.
