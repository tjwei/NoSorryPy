"""Variables that hold nothing.

Wherever Python may take over, and on every other way out, the function lets go of all that its variables may hold.  Most of them are for values in the middle of an
expression and hold something only for a moment, so nearly all of this lets go of nothing: in a function with 80 such places and 230 variables 55,000 instructions.
For each place this finds the variables that hold null there on every way that leads to it.  Loading one gives null, setting it to null changes nothing, and nor does
letting go of null; so such instructions go away.  (LLVM would find the same, but only after minutes.)

What remains is the one place where all failures of a function meet, before its variables are let go of: 380 ways lead there, each with its own values of 160 variables, and
nearly all are null.  LLVM's time grows with the product.  `divide` makes a chain of it, one link for each variable, and a way enters where the first variable that it holds
is let go of; then come only links for the other variables it holds.  Ways that hold the same from some point on share the rest, as do the ways out of a C++ function.
Everything is let go of in the same order as before."""
import os

from .ir import ANY, Block, Const, Instr, Temp, is_ref

ON = os.environ.get("FASTPY_EMPTY") != "off"
count = [0, 0]                                       # instructions seen, instructions that went away


def null(a):
    return isinstance(a, Const) and a.v is None and (a.ty == ANY or is_ref(a.ty))


def gives(i):
    """Does it let go of a reference?  (o_drop: where the GIL is not held, rt_own.c)"""
    return i.op == "release" or i.op == "rt" and i.mode == "o_drop"


def sweep(f, last=False, unused=False):
    """unused: also takes away each `load` that nobody looks at (not while a generator is in parts: what a `yield` gives is in none of the blocks then)"""
    if not ON:
        return
    names, other = set(), set()
    for b in f.blocks:
        has = {}
        for i in (*b.ins, b.term):
            if i.op == "load":
                has[i.dst.n] = i.mode
            elif i.op == "release" and isinstance(i.args[0], Temp) and i.args[0].n in has:
                f.owns.add(has[i.args[0].n])
            if i.op in ("load", "store"):
                names.add(i.mode)
            else:                                    # whoever else knows a variable may do anything with it
                if type(i.mode) is str:
                    other.add(i.mode)
                other.update(x for a in i.args for x in (a if isinstance(a, tuple) else (a,)) if type(x) is str)
    bit = {x: 1 << k for k, x in enumerate(sorted(x for x in names - other if x in f.locals and (f.locals[x] == ANY or is_ref(f.locals[x]))))}
    if not bit:
        return
    full = (1 << len(bit)) - 1
    may = {id(b): 0 for b in f.blocks}               # the variables that may hold something at the beginning of the block
    may[id(f.blocks[0])] = full
    seen, todo, waits = set(), [f.blocks[0]], {id(f.blocks[0])}

    def walk(b, s, reach):
        nothing = set()                              # temporaries that are null
        for i in b.ins:
            if i.err is not None:
                reach(i.err, s)
            m = bit.get(i.mode) if i.op in ("load", "store") else None
            if m is None:
                continue
            if i.op == "load":
                if not s & m:
                    nothing.add(i.dst.n)
            elif null(i.args[0]) or isinstance(i.args[0], Temp) and i.args[0].n in nothing:
                s &= ~m
            else:
                s |= m
        for a in b.term.args:
            for x in a if isinstance(a, tuple) else (a,):
                if isinstance(x, Block):
                    reach(x, s)
        if b.term.err is not None:
            reach(b.term.err, s)

    def reach(b, s):
        k = id(b)
        if k not in seen or s & ~may[k]:
            seen.add(k)
            may[k] |= s
            if k not in waits:
                waits.add(k)
                todo.append(b)
    seen.add(id(f.blocks[0]))
    while todo:
        b = todo.pop()
        waits.discard(id(b))
        walk(b, may[id(b)], reach)
    anywhere = {x.n for b in f.blocks for i in (*b.ins, b.term) for a in i.args for x in (a if isinstance(a, tuple) else (a,)) if isinstance(x, Temp)}
    for b in f.blocks:
        if id(b) not in seen:
            continue
        used = {}                                    # temporary -> what uses it
        for i in (*b.ins, b.term):
            for a in i.args:
                for x in a if isinstance(a, tuple) else (a,):
                    if isinstance(x, Temp):
                        used.setdefault(x.n, []).append("release" if gives(i) else i.op)
        s, nothing, out = may[id(b)], set(), []
        for i in b.ins:
            count[0] += 1
            m = bit.get(i.mode) if i.op in ("load", "store") else None
            if m is not None and i.op == "load":
                if unused and i.dst.n not in anywhere:
                    count[1] += 1
                    continue
                if not s & m:
                    nothing.add(i.dst.n)
                    if all(o == "release" for o in used.get(i.dst.n, ())):
                        count[1] += 1
                        continue
            elif m is not None:
                if null(i.args[0]) or isinstance(i.args[0], Temp) and i.args[0].n in nothing:
                    if not s & m and null(i.args[0]):
                        count[1] += 1
                        continue
                    s &= ~m
                else:
                    s |= m
            elif gives(i) and isinstance(i.args[0], Temp) and i.args[0].n in nothing:
                count[1] += 1
                continue
            out.append(i)
        b.ins = out
    if last:
        ways = {}                                    # block -> [(what leads there, what may be held then)]
        for b in f.blocks:
            if id(b) in seen:
                walk(b, may[id(b)], lambda x, s, b=b: ways.setdefault(id(x), []).append(s))
        for b in list(f.blocks):
            if len(ways.get(id(b), ())) > 24 and b is not f.blocks[0]:
                divide(f, b, bit, may, walk)


def parts(b):
    """The beginning of the block as [(instructions, variable that is let go of after them, how)]; how many instructions that is"""
    out, start, k, end = [], 0, 0, 0
    ins = b.ins
    while k < len(ins):
        i = ins[k]
        if i.err is not None:
            break
        if i.op == "load" and k + 1 < len(ins):
            t = i.dst.n
            n = 3 if k + 2 < len(ins) and ins[k + 1].op == "store" and ins[k + 1].mode == i.mode and null(ins[k + 1].args[0]) else 2
            r = ins[k + n - 1] if k + n <= len(ins) else None
            if r is not None and r.op == "release" and getattr(r.args[0], "n", None) == t and not any(t in names(j) for j in [*ins[k + n:], b.term]):
                out.append((ins[start:k], i.mode, ins[k:k + n]))
                k = start = end = k + n
                continue
        k += 1
    # what stands between must not make anything that is needed later
    good, at = [], 0
    for head, x, how in out:
        at += len(head) + len(how)
        made = {i.dst.n for i in head if i.dst is not None}
        if made and any(made & names(j) for j in [*ins[at:], b.term]):
            break
        good.append((head, x, how))
    return good, sum(len(h) + len(w) for h, _, w in good)


def names(i):
    return {x.n for a in i.args for x in (a if isinstance(a, tuple) else (a,)) if isinstance(x, Temp)}


def divide(f, b, bit, may, walk):
    chain, n = parts(b)
    chain = [(h, x, w) for h, x, w in chain]
    joined, before = [], []                          # (variables of which nothing is known are let go of in any case)
    for head, x, how in chain:
        if x in bit:
            joined.append((before + head, x, how))
            before = []
        else:
            before = before + head + how
    chain, n = joined, n - len(before)
    if len(chain) < 12:
        return
    rest = [0] * (len(chain) + 1)                    # the variables that are let go of from here on
    for k in range(len(chain) - 1, -1, -1):
        rest[k] = rest[k + 1] | bit[chain[k][1]]
    links, new, size = {}, [], 0
    limit = 40 * len(chain) + 4000

    def link(k, s):
        """The block for the chain from k on, when s may be held"""
        nonlocal size
        first = None
        while True:
            key = k, s & rest[k]
            got = links.get(key)
            if got is None:
                got = Block(f"{b.name}_{len(links)}", cold=b.cold)
                got.caught = b.caught
                links[key] = got
                new.append(got)
                fresh = True
            else:
                fresh = False
            if first is None:
                first = got
            else:
                before.term = Instr("br", [got])
            if not fresh:
                return first
            j = k
            while j < len(chain) and not s & bit[chain[j][1]]:
                got.ins += [copied(i) for i in chain[j][0]]
                j += 1
            if j == len(chain):
                got.term = Instr("br", [b])
                size += len(got.ins) + 1
                return first
            got.ins += [copied(i) for i in chain[j][0]] + [copied(i) for i in chain[j][2]]
            size += len(got.ins) + 1
            before, k = got, j + 1
            s &= ~bit[chain[j][1]]

    top = max((i.dst.n for c in f.blocks for i in c.ins if i.dst is not None), default=0)

    def copied(i):
        nonlocal top
        j = Instr(i.op, list(i.args), i.dst, i.mode, i.err, i.line)
        for x in ("at", "node", "hold", "within", "soft", "other", "sig", "src"):
            setattr(j, x, getattr(i, x))
        if i.dst is not None:
            top += 1
            now[i.dst.n] = j.dst = Temp(top, i.dst.ty)
        j.args = [tuple(now.get(x.n, x) if isinstance(x, Temp) else x for x in a) if isinstance(a, tuple) else now.get(a.n, a) if isinstance(a, Temp) else a for a in i.args]
        return j
    now, change = {}, []
    for c in f.blocks:
        if id(c) not in may or c is b:
            continue
        s, nothing = may[id(c)], set()
        for i in c.ins:
            if i.err is b:
                change.append((i, None, link(0, s)))
            m = bit.get(i.mode) if i.op in ("load", "store") else None
            if m is not None:
                if i.op == "load":
                    if not s & m:
                        nothing.add(i.dst.n)
                elif null(i.args[0]) or isinstance(i.args[0], Temp) and i.args[0].n in nothing:
                    s &= ~m
                else:
                    s |= m
            if size > limit:
                return
        if c.term.err is b:
            change.append((c.term, None, link(0, s)))
        for k, a in enumerate(c.term.args):
            if a is b:
                change.append((c.term, k, link(0, s)))
    if size > limit:
        return
    for i, k, to in change:
        if k is None:
            i.err = to
        else:
            i.args[k] = to
    b.ins = b.ins[n:]
    f.blocks += new
    for l in f.loops:
        if any(x is b for x in l.blocks):
            l.blocks += new
