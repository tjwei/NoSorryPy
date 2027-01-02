"""Frames of the interpreter for machine code.

Whoever looks at the stack (`sys._getframe`, `warnings.warn(..., stacklevel=2)`, `logging`, `inspect.stack`, `globals` under another name, a traceback) finds one frame
for each Python function that is running.  Compiled code needs no frame, but if it may run code that nobody knows, that code can look.  So such a function (`Sum.runs`,
see exact.py) makes the same frame as the interpreter does, with the code object of the original function, and notes the place in it before each instruction that may run
something.  A function that only calculates has none, and costs nothing.

The variables stay in registers: `f_locals` of such a frame is empty."""
import os
import types

from .ir import ANY, INT, OBJ, Block, Const, Instr
from .lower import plain_name

ON = os.environ.get("FASTPY_FRAMES") != "off"
HARMLESS = {"tuple", "named", "concat", "pack", "lend", "mend", "lift", "yield", "yield_raw"}
ENDS = {"rest_resume", "rest_call"}                  # Python does the rest of the function: in a frame of its own
stats = [0, 0]                                       # functions with a frame, places noted


def codes(co):
    yield co
    for x in co.co_consts:
        if isinstance(x, types.CodeType):
            yield from codes(x)


def functions(chosen, funcs, g):
    """{name here: Python function}.  chosen: those of the module; the functions inside of them (inner.py) get one that is only for the frame"""
    out = {n: f for n, f in chosen.items() if n in funcs}
    known = {}
    for f in chosen.values():
        for co in list(codes(f.__code__))[1:]:
            known.setdefault((co.co_name, co.co_firstlineno), {})[id(co)] = co
    for n, s in funcs.items():
        if n not in out and s.node is not None and hasattr(s.node, "lineno"):
            at = [c for k, c in known.items() if k[0] == plain_name(n) and k[1] == min([s.node.lineno, *(d.lineno for d in getattr(s.node, "decorator_list", ()))])]
            if len(at) == 1 and len(at[0]) == 1:
                co, = at[0].values()
                out[n] = types.FunctionType(co, g, closure=tuple(types.CellType() for _ in co.co_freevars) or None)
    return out


class Places:
    """Line or place in the source -> number of the instruction"""
    def __init__(self, co):
        self.line, self.place = {}, {}
        first, code = 0, co.co_code
        for k, (a, b, c, d) in enumerate(co.co_positions()):
            if code[2 * k] == RESUME and not first:
                first = k + 1
            if a is not None and first:
                self.line.setdefault(a, k)
                self.place[a, b, c, d] = k
        self.first = first

    def of(self, i):
        for n in (i.node, i.src):
            if n is None or not hasattr(n, "lineno"):
                continue
            k = self.place.get((n.lineno, n.end_lineno, n.col_offset, n.end_col_offset))
            if k is not None:
                return k
        return self.line.get(i.line)


import opcode  # noqa: E402
RESUME = opcode.opmap["RESUME"]


def loud(i, funcs, runs):
    """May i run code that looks at the stack?"""
    if i.op == "call":
        return i.mode in runs or i.mode.endswith(("$new", "$body"))
    if i.op == "vrt":
        return i.mode not in HARMLESS
    return i.op in ("rt", "release") and (i.op == "rt" and i.mode in runs["rt"] or i.op == "release" and i.args[0].ty in (OBJ, ANY))


def add(funcs, sums, known, table, exact):
    """Adds the frames.  sums: what is known of the functions; known: see `functions`"""
    if not ON:
        return
    noisy = exact.ANYTHING | exact.RUNS | exact.CHANGES | exact.LATE | {"raise_text"}
    runs = {n: True for n in funcs if (s := sums.get(n.partition("$")[0])) is not None and s.runs}
    runs["rt"] = noisy
    for n, f in funcs.items():
        name, _, part = n.partition("$")
        if n not in runs or name not in known or part not in ("", "body"):
            continue
        frame(f, known[name], table, funcs, runs, plain_name(name))
        stats[0] += 1


NO, YES, OVER, OPEN = 1, 2, 4, 6                      # is there a frame?  Not yet; yes; no more, because Python does the rest; (OPEN: all but the first)


def frame(f, fn, table, funcs, runs, name):
    """The frame is made where it is needed for the first time: many functions run code that nobody knows only in a branch that is hardly ever taken."""
    at = Places(fn.__code__)
    f.ntemps = max([f.ntemps, *(i.dst.n for b in f.blocks for i in b.ins if i.dst is not None)])
    f.locals["$frame"], f.locals["$code"] = INT, INT
    key = table.setdefault(("frame", "", fn), len(table))
    first = f.blocks[0]

    def traced(i):
        return i.op == "rt" and i.mode == "traceback" and i.args[0].v == name

    def leaves(i):
        return i.op == "vrt" and i.mode in ENDS
    needs, notes, falls = {}, {}, {}
    for b in f.blocks:
        ins = [*b.ins, b.term]
        needs[id(b)] = {j for j, i in enumerate(ins) if loud(i, funcs, runs) and not leaves(i) or traced(i)}
        notes[id(b)] = {j: p for j, i in enumerate(ins) if j in needs[id(b)] and not traced(i) and i.line and (p := at.of(i)) is not None}
        falls[id(b)] = {j for j, i in enumerate(ins) if i.err is not None and i.src is not None and not leaves(i) and i.err.name[:5] != "unfit" and at.of(i) is not None}

    # at the beginning of each block: is there a frame (a set), and which place is noted (None if that differs)?
    before, todo = {id(first): (NO, None)}, [first]

    def go(a, h, p):
        old = before.get(id(a))
        new = (h, p) if old is None else (old[0] | h, p if old[1] == p else None)
        if new != old:
            before[id(a)] = new
            todo.append(a)
    while todo:
        b = todo.pop()
        h, p = before[id(b)]
        for j, i in enumerate([*b.ins, b.term]):
            if j in needs[id(b)]:
                h = h & ~NO | (YES if h & NO else 0)
            p = notes[id(b)].get(j, p)
            if leaves(i):
                h = OVER
            if i.err is not None:
                go(i.err, h & ~NO | (YES if h & NO else 0) if j in falls[id(b)] else h, at.of(i) if j in falls[id(b)] else p)
        for a in b.term.args:
            if isinstance(a, Block):
                go(a, h, p)

    def enter(h, out, line):
        """There may be none yet"""
        if h & NO:
            k, t, x, c = f.temp(OBJ), f.temp(INT), f.temp(INT), f.temp(INT)
            out.append(Instr("konst", [], k, key, line=line))
            if h == NO:
                t = Const(0, INT)
            else:
                out.append(Instr("load", [], t, "$frame", line=line))
            out += [Instr("rt", [k, t], x, "enter", line=line), Instr("store", [x], mode="$frame", line=line), Instr("rt", [k], c, "code_at", line=line), Instr("store", [c], mode="$code", line=line)]
            h = h & ~NO | YES
        return h

    def note(q, line):
        t, u = f.temp(INT), f.temp(INT)
        return [Instr("load", [], t, "$frame", line=line), Instr("load", [], u, "$code", line=line), Instr("at", [t, u], mode=q, line=line)]
    ways = {}                                        # (where a failing instruction leads to, place, is there a frame?) -> block that notes the place

    def fails(i, h, p):
        q = at.of(i)
        if q == p and not h & NO:
            return
        k = id(i.err), q, h
        if k not in ways:
            ways[k] = b = Block(f"at{len(ways)}_{i.err.name}", [], Instr("br", [i.err]), True)
            enter(h, b.ins, i.line)
            b.ins += note(q, i.line)
            b.caught = i.err.caught
        i.err = ways[k]
    for b in f.blocks:
        (h, p), out = before.get(id(b), (NO | OPEN, None)), []
        for j, i in enumerate([*b.ins, b.term]):
            if j in needs[id(b)]:
                h = enter(h, out, i.line)
            q = notes[id(b)].get(j)
            if q is not None and q != p:
                out += note(q, i.line)
                p = q
                stats[1] += 1
            if traced(i):
                t = f.temp(INT)
                out.append(Instr("load", [], t, "$frame"))
                i.mode, i.args = "traceback_at", [*i.args, t]
            if (leaves(i) or i.op in ("ret", "reterr")) and h & YES or leaves(i):
                t, u = f.temp(INT), f.temp(INT)
                out += [Instr("load", [], t, "$frame"), Instr("rt", [t], u, "leave"), Instr("store", [u], mode="$frame")]
            if leaves(i):
                h = OVER
            if j in falls[id(b)]:
                fails(i, h, p)
            out.append(i)
        b.ins, b.term = out[:-1], out[-1]
    f.blocks += ways.values()
    first.ins[:0] = [Instr("store", [Const(0, INT)], mode="$frame"), Instr("store", [Const(0, INT)], mode="$code")]
