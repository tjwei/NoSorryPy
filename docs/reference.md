# Reference

**English** | [繁體中文](zh-TW/reference.md)

## Commands

| Command | |
|---|---|
| `python -m fastpy FILE [arguments]` | Run a program; functions with complete annotations are compiled as if they had `@native` |
| `python -m fastpy.core run FILE [arguments]` | Run a program; every module is compiled |
| `python -m fastpy.core run -m MODULE [arguments]` | The same for a module |
| `python -m fastpy.core build [-j N] NAME…` | Compile packages, files, directories or `stdlib` ahead of time, optimised |
| `python -m fastpy.core check FILE…` | Report mistakes without running |
| `python -m fastpy.core explain [--threads] [--json] FILE\|-m MODULE [arguments]` | Run once, and say what keeps its `@native` functions from being fast |
| `python -m fastpy.core suggest [--write] FILE [arguments]` | Run once, and look for premises that make it faster |
| `python -m fastpy.core.infer FILE` | Print the program with types added |
| `python -m fastpy.core ir FILE` | Show a stage of the compilation; also `llvm`, `llvm-opt`, `c` |
| `python -m fastpy.theorems` | List the theorems |
| `python -m fastpy.theorems check [NAME…]` | Prove and measure them again (needs Lean 4) |
| `python -m fastpy.theorems prove FILE…` | Which functions have no side effect |

Options of `check`:

| Option | |
|---|---|
| `--mode NAME,NAME…` | Ask for these guarantees about every function |
| `--only FUNCTION,CLASS.METHOD…` | Only about these |
| `--lines FIRST-LAST` | Only about these lines (`no_python`, `no_gil`, `known_types`) |
| `--assume "f: 0 <= n < 1000"` | A premise, without changing the file |
| `--native` | Check the types of native code, also if the file does not use `fastpy` |
| `--lean` | Let Lean check the proofs |
| `--json` | Output for other tools |

## In the program

| `from fastpy import …` | |
|---|---|
| `native` | Compile a function or a class |
| `jit` | The same with unlimited integers |
| `buffer` | [Type of a parameter](buffers.md): memory of another object |
| `i8 i16 i32 i64 u8 u16 u32 u64 f32 f64` | Numbers of a fixed width |
| `no_python`, `no_gil`, `known_types` | `with no_gil:` asks for a guarantee about some lines |

| Option of `@native(…)` | |
|---|---|
| `no_side_effect`, `no_python`, `no_gil`, `known_types`, `thread_safe`, `parallel`, `consistent` `=True` | [A guarantee](checking-and-proving.md#ask-for-a-guarantee); without a proof, `NotProved` is raised |
| `assume="…"` | [A premise](checking-and-proving.md#premises-what-you-know-and-the-compiler-does-not) |

`__fastpy_exact__ = True` at the top of a module switches on [exact mode](language.md#exact-mode).

## Environment variables

| Variable | |
|---|---|
| `FASTPY_MODE=off` | Do not compile: `@native` does nothing |
| `FASTPY_VERBOSE=1` | Say which functions stay in the interpreter, and why |
| `FASTPY_REPORT=1` | With `core run`: say at the end what was compiled |
| `FASTPY_FREE=off` | Never release the GIL |
| `FASTPY_SOLO=off` | While the GIL is kept, do not give a call memory of its own |
| `FASTPY_REGION=off` | Free objects one by one, even where it is proved that they can go together |
| `FASTPY_HAND=off` | Always count references, even where one variable could hand its own on to the next |
| `FASTPY_TWIN=off` | Do not give loops a second copy for what is unexpected |
| `FASTPY_THREADS=N` | Threads for parallel loops |
| `FASTPY_PARALLEL=1` | Share every loop for which that is proved |
| `FASTPY_ASSUME="f: n > 0; g: k < 9"` | Premises, without changing the file |
| `FASTPY_CACHE=DIRECTORY` | Where compiled code is kept; default `~/.cache/fastpy`, in a clone `.cache` |
| `FASTPY_CACHE_MB=1000` | When there is more than this, the code that was not used for the longest time is deleted |
| `FASTPY_NOTES=off` | Do not remember which functions could not be compiled; find out again in each process |
| `FASTPY_HINTS=DIRECTORY` | [Types in separate files](running-programs.md#types-in-a-separate-file) |
| `FASTPY_SKIP=a,b` / `FASTPY_ONLY=a,b` | With `core run`: do not compile these packages / only these |
| `FASTPY_STRICT=1` | A failure of the compiler itself is an error, not a warning |
| `FASTPY_CONJECTURES=1` | Use rules that are not proved yet |
| `FASTPY_CC=gcc` | The C compiler for the runtime |
| `FASTPY_CPU=generic` | For functions with `buffer`: do not use the special instructions of this processor |
| `FASTPY=0` | Our own CPython: do not compile (also `python -X fastpy=0`) |

Others switch off single optimisations or check the compiler itself. They are described where they are used, in the source and in the [design notes](../design/README.md).
