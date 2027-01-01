"""What runs without the GIL may call no function of Python that looks at the state of the thread: there is none then.  Which ones do that changes from one version to
the next (the hash of a tuple does since 3.14.11), so that every function of Python that the machine code of rt_own.c and rt_par.c can reach has to be in the list here."""
import collections
import re
import shutil
import subprocess
import sys

from fastpy.core.ir import TEXT
from fastpy.core.runtime import runtime
from fastpy.theorems.threads import TWINS

ALLOWED = {"PyLong_AsLongLongAndOverflow",           # of an int that is one: only looks at its digits
           "Py_HashBuffer",                          # only computes
           "_PyUnicode_IsWhitespace", "_PyUnicode_IsUppercase", "_PyUnicode_IsLowercase", "_PyUnicode_IsTitlecase", "_PyUnicode_IsAlpha", "_PyUnicode_IsDecimalDigit", "_PyUnicode_IsDigit",
           "_PyUnicode_IsNumeric", "_PyUnicode_IsPrintable", "_PyUnicode_ToLowercase", "_PyUnicode_ToUppercase", "_PyUnicode_ToTitlecase"}      # look into tables that never change
# besides, n_o_... call the hash functions of int, float and bool through their types, which only compute


def main():
    if not shutil.which("objdump"):
        print("test_free_calls: skipped, there is no objdump")
        return 0
    calls, f = collections.defaultdict(set), None
    for line in subprocess.run(["objdump", "-d", "--no-show-raw-insn", runtime().__file__], capture_output=True, text=True, check=True).stdout.splitlines():
        if m := re.match(r"[0-9a-f]+ <(.+)>:", line):
            f = m[1]
        elif f and (m := re.search(r"\b(?:call|jmp)\w*\s+[0-9a-f]+ <([^>+]+)", line)):
            calls[f].add(m[1])
        elif f and (m := re.search(r"(?:call|jmp)\w*\s+\*.*<(_?Py\w+)", line)):
            calls[f].add(m[1])
    clean = lambda x: re.sub(r"\.(part|constprop|isra|cold)[.\d]*$", "", x)
    # n_o_take and n_o_view make the copies, before the GIL goes
    start = [f for f in calls if re.match(r"n_o_|c_q_|n_s_", f) and clean(f) not in ("n_o_take", "n_o_view")]
    missing = {"n_" + t for t in [*TWINS.values(), *("s_" + x for x in TEXT)]} - {clean(f) for f in calls}
    bad = collections.defaultdict(set)
    for s in start:
        seen, todo = set(), [s]
        while todo:
            if (x := todo.pop()) not in seen:
                seen.add(x)
                todo += calls.get(x, ())
        for x in seen:
            if re.match(r"_?Py", x) and x.partition("@")[0] not in ALLOWED:
                bad[x].add(s)
    for x, s in sorted(bad.items()):
        print(f"FAILED: {', '.join(sorted(s))} can call {x}")
    if len(missing) > (len(TWINS) + len(TEXT)) // 2:               # (small ones may make no calls at all, or be inlined)
        print("FAILED: most functions were not found in the machine code:", sorted(missing))
    good = not bad and len(missing) <= (len(TWINS) + len(TEXT)) // 2
    print(f"test_free_calls: {len(start)} functions {'ok' if good else 'failed'}")
    return not good


if __name__ == "__main__":
    sys.exit(main())
