"""python -m fastpy.core explain [--json] [--threads] FILE|-m MODULE [arguments]

Runs the program once, as it is, and then says for each @native function what keeps it from being fast: that it is not compiled; the lines where compiled code still asks Python to do
the work; how long ordinary lists and dicts took to convert; how often Python had to take over; and with --threads, why it holds the GIL.

What is said about the source comes from the code that is really used (note, called by driver.build), what is said about time from this one run."""
import json
import os
import re
import sys
import time

WHAT = {"obj_attr": "looks up an attribute", "obj_setattr": "sets an attribute", "obj_op": "calculates with objects", "obj_lin": "calculates with objects", "obj_un": "calculates with an object",
        "obj_cmp": "compares objects", "obj_item": "looks up an item", "obj_setitem": "sets an item", "obj_slice": "takes a slice", "obj_iter": "loops over an object", "obj_next": "loops over an object",
        "obj_unpack": "takes an object apart", "obj_unpack_rest": "takes an object apart", "obj_len": "asks an object for its length", "obj_import": "imports", "obj_import_from": "imports",
        "method": "calls a method", "method_kw": "calls a method", "call": "calls a function", "call_kw": "calls a function", "call_star": "calls a function",
        "with_enter": "enters a `with`", "with_exit": "leaves a `with`"}
IDLE = "it was not called"
MANY = 5                                             # lines named for each function
found = {}                                           # (file, name) -> what `note` saw
taken = {}                                           # (file, name) -> {line: how often Python took over there}


def asks(f):
    """{line: (number of loops around it, {what Python does there})} of the function f"""
    from .passes import loops_of
    loops, out = loops_of(f) or {}, {}
    for b in f.blocks:
        if b.cold:
            continue
        deep = len(loops.get(id(b), ()))
        for i in b.ins:
            if i.op in ("rt", "vrt") and i.mode in WHAT and i.line:
                d, what = out.get(i.line, (0, set()))
                out[i.line] = max(d, deep), what | {WHAT[i.mode]}
    return out


def note(funcs, m, file):
    for n, s in m.funcs.items():
        if n in funcs:
            held = getattr(m, "held_gil", {}).get(n)
            found[file, n] = {"line": s.node.lineno, "python": asks(funcs[n]), "gil": None if n in getattr(m, "free", ()) else held[0] if held else (0, "")}


def watch_takeovers():
    """Count where Python goes on with a function"""
    from . import resume
    start = resume.Resume.start

    def counted(self, box):
        lines = taken.setdefault((self.file, self.node.name), {})
        line = getattr(self.point.stmt, "lineno", self.node.lineno)
        lines[line] = lines.get(line, 0) + 1
        return start(self, box)
    resume.Resume.start = counted


def report():
    """[{...}] for each @native function of the program, by file and in the order of the source"""
    from .. import engine
    from . import units
    out, us = [], os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep
    for u in engine.Unit.units.values():
        for jf, i in u.fns.items():
            co = i.fn.__code__
            path = os.path.abspath(co.co_filename)
            if path.startswith(us) or not os.path.isfile(path):
                continue
            name = i.fn.__qualname__
            r = {"file": path, "name": name, "line": co.co_firstlineno, "compiled": jf in u.entries, "core": jf in u.core}
            if not r["compiled"]:
                r["why"] = i.bad or units.why.get(name) or IDLE
            elif not r["core"]:
                r["older"] = units.why.get(name) or "not every parameter has a type"
            x = next((x for n in (name, f"{name.replace('.', '-')}-{co.co_firstlineno}") if (x := found.get((co.co_filename, n)))), None)
            if x is not None and r["core"]:
                r["python"] = [{"line": l, "loops": d, "what": sorted(w)} for l, (d, w) in sorted(x["python"].items(), key=lambda y: (-y[1][0], y[0]))]
                r["gil"] = x["gil"]
            bs = [*getattr(i, "past", ()), *([i.bridge] if i.bridge is not None else [])]
            if bs:
                r["copying"], r["running"] = sum(b.t_copy for b in bs), sum(b.t_run for b in bs)
                r["python_runs"] = any(not b.on or any(here * .9 > there for here, there, _, slow in b.tried.values() if slow) for b in bs)
                r["seen"] = any(bool(b.never) for b in bs)
            r["restarts"] = engine._rt.restarts(jf) if not bs else sum(b.restarts for b in bs)     # (a list that has to be converted first comes back like that too)
            r["taken_over"] = taken.get((co.co_filename, i.fn.__name__), {})
            out.append(r)
    return sorted(out, key=lambda r: (r["file"], r["line"]))


def short(why):
    """A message of the compiler without the path"""
    return re.sub(r"^.*?:(\d+):\d+: error\[[\w-]+\]: ", r"line \1: ", why)


def ms(t):
    return f"{t * 1000:.1f} ms" if t < 1 else f"{t:.2f} s"


def say(r, text, threads=False):
    """The lines for one function; text: the lines of the source"""
    out = []

    def at(l):
        s = text[l - 1].strip() if 0 < l <= len(text) else ""
        return f"line {l}: {s[:60] + ('...' if len(s) > 60 else '')}"
    if not r["compiled"]:
        return [f"not compiled: {short(r['why'])}"]
    if "older" in r:
        out.append(f"compiled by the older compiler, which does less: {short(r['older'])}")
    asks = r.get("python", ())
    inner = [x for x in asks if x["loops"]]
    for x in inner[:MANY]:
        out.append(f"Python does the work in a loop, {at(x['line'])}   ({', '.join(x['what'])})")
    if len(inner) > MANY:
        out.append(f"... and in {len(inner) - MANY} more lines in loops")
    c, t = r.get("copying", 0), r.get("running", 0)
    if r.get("seen"):
        out.append("calls with ordinary lists or dicts go to Python: it calls code that could see them while they are converted")
    elif r.get("python_runs"):
        out.append("calls with ordinary lists or dicts go to Python, at least some: converting them took longer than the work")
    elif c > .001 and c > t / 4:
        out.append(f"converting ordinary lists and dicts took {ms(c)}, the function itself {ms(t)}")
    if n := r["restarts"]:
        out.append(f"{n} call{'s' * (n > 1)} ran in Python after all: a number did not fit into 64 bits, or a value had another type than announced")
    for l, n in sorted(r["taken_over"].items(), key=lambda x: -x[1])[:MANY]:
        out.append(f"Python took over {n} time{'s' * (n > 1)}, {at(l)}")
    if threads and r.get("gil") and r["gil"][1]:
        l, why = r["gil"]
        out.append(f"holds the GIL{f' because of line {l}' if l else ''}: {why}")
    return out


def main(argv):
    from . import driver
    from .. import engine
    flags = []
    while argv and argv[0][:2] == "--":
        flags.append(argv[0])
        argv = argv[1:]
    module = argv[:1] == ["-m"]
    path, *args = argv[module:] or [None]
    if path is None or set(flags) - {"--json", "--threads"}:
        print(__doc__)
        return 2
    driver.noted = note
    watch_takeovers()
    sys.argv = [path, *args]
    code, start = 0, time.perf_counter()
    try:
        if module:
            import runpy
            sys.path[0] = os.getcwd()
            runpy.run_module(path, run_name="__main__", alter_sys=True)
        else:
            sys.path[0] = os.path.dirname(os.path.abspath(path))
            with open(path, "rb") as f:
                src = f.read()
            main_ = type(sys)("__main__")
            main_.__dict__.update(__file__=path, __builtins__=__builtins__, __cached__=None)
            sys.modules["__main__"] = main_
            exec(compile(src, path, "exec", dont_inherit=True), main_.__dict__)
    except SystemExit as e:                          # the program's own end
        code = e.code
    except BaseException:
        import traceback
        traceback.print_exc()
        code = 1
    seconds = time.perf_counter() - start
    rs = report()
    sys.stdout.flush()
    if "--json" in flags:
        print(json.dumps(rs, indent=1), file=sys.stderr)
        return code
    show(rs, seconds, "--threads" in flags)
    return code


def show(rs, seconds, threads):
    say_ = lambda *x: print(*x, file=sys.stderr)
    say_(f"\n{len(rs)} @native function{'s' * (len(rs) != 1)}, {ms(seconds)} with compiling")
    for file in dict.fromkeys(r["file"] for r in rs):
        with open(file, encoding="utf-8", errors="replace") as f:
            text = f.read().splitlines()
        say_(f"\n{os.path.relpath(file) if file.startswith(os.getcwd() + os.sep) else file}")
        fine, idle = [], []
        for r in (r for r in rs if r["file"] == file):
            if not r["compiled"] and r["why"] == IDLE:
                idle.append(r["name"])
            elif lines := say(r, text, threads):
                say_(f"\n{r['name']} (line {r['line']})")
                for l in lines:
                    say_("  - " + l)
            else:
                fine.append(r["name"])
        if fine or idle:
            say_()
        if fine:
            say_(f"Nothing to report: {', '.join(fine)}")
        if idle:
            say_(f"Not called in this run: {', '.join(idle)}")
