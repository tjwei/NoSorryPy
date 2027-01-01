"""The last step before machine code: steps that belong together become one.  All that is proved and analysed is about the instructions before this step.

Module variables.  `global N; N += 1` is a lookup in the dictionary of the module, a number out of an object, a new object and a store into the dictionary.  Here each
variable gets a cell (_rt.c, GCell) that holds the object of the dictionary; whoever changes the dictionary changes the cell (dictionary watchers).  An object that
was made here, and that nobody but the dictionary has, gets its new number in place: whoever looks at the module sees the right value at any time.

Numbers in sets.  `n in s`, `s.add(n)`: the number is looked for in the table of the set without an object for it."""
from .ir import OBJ, Const, Instr, Temp

FUSED = {"pd_set": {"box_int": "gv_set_i", "box_float": "gv_set_f"}, "set_has": {"box_int": "set_has_i"}, "set_add": {"box_int": "set_add_i"}}


def fuse(funcs, table):
    names = {k: key for key, k in table.items()}
    n = 0
    for f in funcs.values():
        f.ntemps = 1 + max([f.ntemps, *(i.dst.n for b in f.blocks for i in b.ins if i.dst is not None)])
        for b in f.blocks:
            n += block(f, b, names, table)
    return n


def used(i):
    return [x for a in i.args for x in (a if isinstance(a, tuple) else (a,)) if isinstance(x, Temp)]


def block(f, b, names, table):
    if not any(i.op == "rt" and (i.mode in FUSED or i.mode == "pd_get") for i in b.ins):
        return 0
    defs, uses = {}, {}
    for i in [*b.ins, b.term]:
        if i.dst is not None:
            defs[i.dst.n] = i
        for x in used(i):
            uses.setdefault(x.n, []).append(i)

    def source(v):
        i = defs.get(v.n) if isinstance(v, Temp) else None
        while i is not None and i.op == "copy":
            i = defs.get(i.args[0].n) if isinstance(i.args[0], Temp) else None
        return i

    def cell(i):
        """The cell for the variable that i is about, if it is one of the module"""
        d, k = map(source, i.args[:2])
        if d is None or k is None or d.op != "konst" or k.op != "konst" or names[d.mode][0] != "module" or names[k.mode][:2] != ("const", "str"):
            return None
        key = "gcell", "str", names[k.mode][2]
        return Instr("konst", [], Temp(f.ntemps, OBJ), table.setdefault(key, len(table)), line=i.line)

    out, gone, n = [], set(), 0
    for at, i in enumerate(b.ins):
        if id(i) in gone:
            continue
        if i.op == "rt" and i.mode == "pd_get" and (c := cell(i)):
            f.ntemps += 1
            out.append(c)
            i.mode, i.args = "gv_get", [c.dst]
            n += 1
        elif i.op == "rt" and i.mode in FUSED and (box := defs.get(getattr(i.args[-1], "n", None))) and box.op == "rt" and box.mode in FUSED[i.mode] and (waste := box_only(f, b, at, i, box, uses)) is not None:
            c = cell(i) if i.mode == "pd_set" else None
            if c or i.mode != "pd_set":
                gone |= {id(x) for x in waste}
                out = [x for x in out if id(x) not in gone]
                if c:
                    f.ntemps += 1
                    out.append(c)
                i.args = [c.dst if c else i.args[0], box.args[0]]
                i.mode = FUSED[i.mode][box.mode]
                n += 1
        out.append(i)
    b.ins = [x for x in out if id(x) not in gone]
    return n


def box_only(f, b, at, i, box, uses):
    """If the object that `box` makes is only for i: what is not needed without it.  It is kept in a local in case i fails, and released after i."""
    us = [u for u in uses[box.dst.n] if u is not i]
    if len(us) != 1 or us[0].op != "store" or us[0].mode[:2] != "$o" or i.args.count(box.dst) != 1 or i.args[-1] is not box.dst:
        return None
    x, first, last = us[0].mode, None, []
    for c in f.blocks:                               # elsewhere it is only released
        mine = {y.dst.n for y in c.ins if y.op == "load" and y.mode == x}
        if mine and any(y.op != "release" and any(z.n in mine for z in used(y)) for y in [*c.ins, c.term]):
            return None
    a, s = (next(k for k, y in enumerate(b.ins) if y is z) for z in (box, us[0]))
    if not a < s < at or any(y.err is not None and y is not i or y.mode == x for y in b.ins[a + 1:at] if y is not us[0]):
        return None                                  # (between them: nothing that can fail)
    for y in b.ins[at + 1:]:
        if y.op in ("load", "store") and y.mode == x:
            if first is None:
                if y.op != "load" or len(uses.get(y.dst.n, ())) != 1 or uses[y.dst.n][0].op != "release" or uses[y.dst.n][0].mode:
                    return None
                first = y
                last = [y, uses[y.dst.n][0]]
            elif y.op == "store" and isinstance(y.args[0], Const) and y.args[0].v is None:
                return [box, us[0], *last]           # (the store of null stays)
            else:
                return None
        elif y.err is not None and first is None:
            return None
    return None
