"""ir.py <bench>...: compile our generated C and the hand-written C to LLVM IR and compare what is in the loops."""
import glob, json, os, re, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here)
import sysconfig
INC = ["-I" + sysconfig.get_path("include"), "-I" + os.path.join(root, "fastpy")]
CC = ["clang-21", "-O2", "-fwrapv", "-ffp-contract=off", "-fno-math-errno", "-w", "-S", "-emit-llvm", "-o", "-", "-Rpass=loop-vectorize"]
KINDS = {"overflow": r"@llvm\.s(?:add|sub|mul)\.with\.overflow", "refcount": r"_Py_Dealloc|Py_DecRef", "load": r"= load ", "store": r"^\s*store ", "branch": r"br i1 ",
         "pyapi": r"call .*@(?:Py|_Py)(?!_Dealloc)", "vector": r"<\d+ x (?:i64|double)>"}


def funcs(ir):
    for m in re.finditer(r"^define [^\n]*@(\w+)\([^\n]*\{\n(.*?)^\}", ir, re.S | re.M):
        yield m[1], m[2]


def loop_blocks(body):
    """Instructions of blocks that lie on a CFG cycle."""
    blocks, cur = {"entry": []}, "entry"
    for l in body.split("\n"):
        m = re.match(r"([\w.]+):", l)
        if m: cur = m[1]; blocks[cur] = []
        else: blocks[cur].append(l)
    first = next(iter(blocks))
    succ = {b: [x for l in ls for x in re.findall(r"label %([\w.]+)", l)] for b, ls in blocks.items()}
    # Tarjan-free: b is in a loop if it reaches itself
    out = []
    for b in blocks:
        seen, todo = set(), list(succ[b])
        while todo:
            x = todo.pop()
            if x in seen: continue
            seen.add(x); todo += succ.get(x, [])
        if b in seen: out += blocks[b]
    return out


def count(ir, want):
    t = dict.fromkeys(KINDS, 0); n = 0
    for name, body in funcs(ir):
        if want(name):
            ls = loop_blocks(body); n += sum(bool(l.strip()) for l in ls)
            for k, p in KINDS.items(): t[k] += sum(bool(re.search(p, l)) for l in ls)
    return {"instr": n, **t}


def main():
    ref = subprocess.run([*CC, os.path.join(here, "ref.c")], capture_output=True, text=True).stdout
    print(f"{'':20}" + "".join(f"{k:>9}" for k in ["instr", *KINDS]))
    for b in sys.argv[1:]:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, os.path.join(here, "one.py"), b, "0"], env={**os.environ, "FASTPY_CACHE": d}, capture_output=True)
            src = [p for p in glob.glob(d + "/*/u*.c")]
            src = max(src, key=os.path.getmtime)
            r = subprocess.run([*CC, *INC, "-DFP_INLINE_OBJ", src], capture_output=True, text=True)
        out = os.environ.get("IR_OUT")
        if out: open(f"{out}/{b}.ll", "w").write(r.stdout)
        for tag, c in (("fastpy", count(r.stdout, lambda n: re.match(r"(?:w_)?f\d+_", n))), ("C", count(ref, lambda n: n == "b_" + b))):
            print(f"{b + ' ' + tag:20}" + "".join(f"{v:9}" for v in c.values()))


main()
