# What speed is measured with

*Translation of the [original in Traditional Chinese](../zh-TW/speed-targets.md). Written during development; it may be out of date. For current documentation see [docs](../../docs/README.md).*

Decided on 2027-01-01: Django is used only to test **compatibility**. Its tests run each function only a few times, and the time is spread over startup, the database and thousands of small functions; one can measure that it is faster or slower but cannot see why. Speed uses the three groups below; each group has a reference, and every answer must be the same as the reference.

| Group | Contents | Reference | Current state |
|---|---|---|---|
| 1. Numerics and algorithms | The 21 items of the official pyperformance; plus common Numba examples and benchmark programs commonly used in C and Rust (PolyBench kernels, Benchmarks Game) | C (goal: within 3 times), with Numba and Rust listed separately | The 21 items are there, 2.43 times on average; the rest to be added |
| 2. Ordinary Python without types | Items that PyPy also measures: `django_template`, `html5lib`, `mako`, `chameleon`, `genshi`, `sqlalchemy`, `sympy`, `pyflate`, `telco`, `json`, `pickle`, `logging` and others, source unchanged | CPython, with PyPy's published factors listed too | To be measured |
| 3. Real projects | Ones where the time is really spent in Python: pypdf (parsing, PNG prediction), hpack, sympy, networkx, mpmath, pygments, markdown, html5lib, pyparsing, sqlparse, jedi (most are in `apps_bench.py` and `popular_bench.py`) | The original version, and a slightly modified version | Some are there; to be measured again after object mode improves |

Rules

- For a real project, first confirm that in normal use most of the time is spent in Python code. Projects that wait on the network, disk or other programs, or normally use a C extension, are not used to represent speed.
  - yt-dlp does not count: it is mainly downloading, and conversion is handed to FFmpeg. It is only used to test compatibility and startup time. Its pure Python AES is fallback code for when no C cryptography package is installed, and is only looked at as an algorithm program (belongs to group 1).
  - google-crc32c is the same: it normally uses a C extension, and the pure Python version is fallback code, belonging to group 1.
- Time only when the machine is quiet, not while tests are running; before/after comparisons must use the same list.
- In group 1 every way of writing uses the same algorithm and data. Numba's integers silently wrap around beyond 64 bits, ours in `exact` do not; the table must list them separately.
- PyPy's published factors were measured with CPython 3.11.15 as the baseline on another machine, and only show the order of magnitude.
- For slow items, first use `benchmarks/where.py` to find where the time goes, then decide what to change.
