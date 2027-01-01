# Ideas and motivation

*Translation of the [original in Traditional Chinese](../zh-TW/vision.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

This document records the concepts behind the project, as explanations for people. For what has actually been done, [theorems.md](theorems.md) and the [README](readme-2027-01-01.md) are authoritative.

## The same problem, in different spaces

`x² = 2` has no solution in the rationals and two solutions in the reals. `x² = -1` has a solution only once we get to the complex numbers. The problem is written in exactly the same way. What differs is the space in which it is asked. Hilbert's tenth problem is like this too: asking whether a polynomial equation with integer coefficients has an **integer** solution, there is no general algorithm; ask whether the same equation has a **real** solution, and there is one.

A Python program is like that polynomial. The code is only the form of the problem, and behind it are many possible environments: `a + b` can be integer addition, string concatenation, matrix addition, or an operation defined by some class; an integer may always be tiny, or it may have ten thousand digits. The Python interpreter has to answer in the largest space, so it is slow. Just say clearly which space you are in, and the same program has stronger answers.

Dynamic compilation is in fact doing this. Numba and JAX look at the types of the inputs (JAX also at the shapes) and make one version for each, which is solving the same problem in different spaces.

## A language for describing spaces

The difference is in what words can be used to describe the space.

| | What a premise can say | What a conclusion can say |
|---|---|---|
| Specialisation by type (the Numba and JAX kind) | Types and shapes of the inputs | The machine code of this version |
| Here | Any statement that can be written down: types, how large `x` is at most, that two lists are not the same one, that nobody else is modifying it | Any statement that can be written down: no side effects, does not go through Python, loop iterations are independent, terminates, which range the answer is in |

Premises and conclusions are statements, connected by proofs. So:

- **Speed-up**: "`x` never exceeds 2³¹ in this version" is a premise, "so the addition does not overflow" is the inference, and the machine code can leave out the check.
- **Checking algorithms**: the same thing used the other way round asks "under these premises, does this algorithm have this property?". If it can be proved, that is a guarantee; if it cannot, it points out which line.
- **Modes are only an input method**: `no_python` and `no_side_effect` are names of statements. Writing a decorator, writing a `with` block, or naming it on the command line are different ways of asking about the same statement.
- **Automation has more room**: premises can be given by a person, inferred by the compiler, or guessed by the compiler and verified at run time. If the verification fails, the general version runs. The guessing part already exists: `suggest` proposes premises from one execution and keeps only those that are measurably faster ([usage](modes.md)).

## A common base

Optimisation strategies, static checks, type inference, compilation modes and the compiler's premise checks are five separate things in an ordinary compiler. Here they are all the same kind of thing: a statement about the program, plus its grounds.

| | Statement | Who proposes it | Grounds |
|---|---|---|---|
| Compilation mode | This function does not go through Python | The user | General theorems in the theorem library, plus instruction-by-instruction checking |
| Optimisation | The iterations of this loop are independent | The compiler | Same as above, plus premises verified at run time |
| Static check | This name is always defined when it is used | Asked at every check | Analysis of the syntax tree |
| Type inference | This variable is always an integer | The compiler | Inference; parameters are verified again at the entry |
| Premise check | These two lists do not overlap | Another statement needs it | Run-time test |

At present the first three already share `fastpy/theorems/claims.py`, but the strength of their grounds differs: the first two have theorems proved in Lean, while static checks and type inference are still only analyses done by the program. The goal is to fill this in step by step.

## The hierarchy is inference

Modes are ranked relative to each other: a program that does not need the GIL certainly does not go through Python; to split a loop across several cores, one must first know that the iterations are independent and that no Python objects are touched while it runs. An ordinary compiler uses a pile of special rules to handle "turning on A requires turning on B". Here no rules are needed, because a statement can take other statements as premises:

- `no_gil` implies `no_python`; this is a one-line inference proved in the theorem library (`library/steps.lean`).
- The premises of `parallel` are `independent`, plus that the code in the worker threads satisfies `no_gil`, plus premises verified only at run time such as "the lists do not overlap".

A new mode only has to state clearly what it means, and its relations with other modes are obtained by proof.

## When premises contradict each other

Once a contradiction is found, it does not silently disappear, because the language of the proof system can express it: **from these premises one can prove `1 = 0`**. Like "no side effects", it is a statement: it has a proof, Lean can check it, and it can be reported to the user: these premises conflict with each other, and this version of the code should never run.

This matters, because when premises are contradictory the mathematical system itself does not raise an error. Instead it can prove anything, including "every optimisation is correct". When ordinary compiler options conflict with each other, this is often how strange results are silently produced. Here "is there a contradiction?" is also treated as a question that can be asked and proved, with the same tools and no extra rules.

The reverse can be asked too: **are these premises consistent with each other?** Producing a concrete example that satisfies all the premises proves consistency (assuming here that Lean and our model are themselves consistent). So there are three complete answers:

| Answer | Grounds | What it means to the person or AI writing the program |
|---|---|---|
| Contradictory | A proof of `1 = 0` | Must be changed |
| Definitely consistent | A concrete example | Can rest easy |
| Cannot be decided at present | Points out the line where it gets stuck | We cannot yet guarantee this way of writing it; try another way |

Premises of functions are already answered this way ([usage](modes.md)). Other statements, such as `no_python`, are still only divided into "proved" and "not proved, at which line".

## What cannot be done, and what must at least be done

The halting problem and the incompleteness theorems make it very clear: it is impossible to find all contradictions, and impossible to decide properties for every program. Python is a dynamic language, and it is easy to write a program that cannot be decided.

So the goal has two levels:

- **At least** cover the checks that engineering practice has already managed in the past: type checking, linters, compiler error messages, run-time premise tests.
- **Further up** is what proofs bring: any property that can be written down.

When a program cannot be decided, the answer is "not proved" plus the line, and then it runs in the ordinary way. No guessing, and no pretending that nothing happened.

## Languages

At present definitions and proofs are written in Lean and programs in Python. Both are used by many people and both have existing resources; that is why they were chosen. Whether the two languages fit well together is still uncertain. GPU programs have a similar old debate: should kernels be written in Python syntax, or in their original language? In the future we may need a Lean with Python syntax, or a language that merges the two.

## Why Python, and why now

The value of many past tools lay in simplifying an interface: UI frameworks made interfaces easy to write, model libraries made models easy to use, Python made programs easy to write. Now that AI can write programs, being "easy to write" is no longer so remarkable. Python's old weaknesses are still there: it is slow, errors are found only at run time, and large programs are hard to maintain. By this reasoning, Python will gradually fade away.

But the growth of AI affects more than just writing programs. Before, nobody would write a pile of proofs for a small program, because the cost was too high; now these can be handed to AI and automation. So:

- **The readable side is left to people**: the code is still Python, easy to read, easy to explain, easy to try things with.
- **The hard-to-write side goes behind the scenes**: types, proofs, premises and specialised versions are handled by the compiler and AI.
- **Low-level mistakes are stopped before running**: a C compiler does not let through errors such as a mistyped name or a missing argument, and AI-generated Python should have the same guarantee.

It looks like a paradox: the same force that takes away Python's advantage may also remove its weaknesses.

There is also a methodological reason for choosing Python: it originally does almost no checking, so the difference is most obvious once proofs are added. Rust already has a great deal of checking, and the same approach would not show much effect there.

Another reason is something we do not want to lose. Python has a huge ecosystem, and it would be a great pity to move all of it to another language. And if everything were replaced by languages like Rust, people would have one fewer environment where they can explore casually and play with things as toys.

**This is a hypothesis to be tested, not a conclusion.** The way to test it is: without changing the code (or hardly changing it), how close to C can it get, how many properties can be proved, and how many errors can be stopped. The current numbers are in the README and theorems.md.

## What use proofs are to the person writing programs (2027-01-01, raised by the user)

Besides speed, proofs have two other uses, especially important when AI writes programs:

1. **Replacing tests in describing a program's behaviour.** A test only tells the result for a few sets of inputs; a proof speaks about all inputs.
2. **Like an appendix, separating two kinds of information.** The code keeps the rough, high-level logic; the details (why an index cannot go out of range, why a loop stops, which premises hold) are put to the side. The reader of the program does not have to look at them, can find them when needed, and a machine can check them at any time.

So when AI writes programs, types, properties and proofs should be written together. On 2027-01-01 three functions were written this way as a first trial. Current state:

| What we want to write | Now |
|---|---|
| No side effects, does not execute Python, premises not contradictory | Can be proved, checked by Lean |
| The loop terminates | Cannot be required by name (the internal analysis exists but is not exposed) |
| Properties of the return value, e.g. "the result is between 0 and `len(xs)`", "the result is sorted" | Cannot be written |
| Specifications and proofs in a separate file | Only the theorem library can (`.py` plus `.lean`); ordinary programs cannot |

Direction: a specification file next to `prog.py`, stating for each function its premises, properties of the return value and the hints needed. Changes to the specification must be visible; proofs can be filled in by AI without affecting `prog.py`. What is not yet proved is handled like a conjecture: list it, look for counterexamples, and do not pretend it is proved. Properties of return values start with inequalities, which can use the existing range analysis and can also directly save checks for the caller.
