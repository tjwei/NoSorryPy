"""Loops over generators without generator objects.  That this is right is the theorem fastpy/theorems/library/push.lean; without its certificate this pass is not used.

    for x in tree: s += x              the generator function gets a version that calls the loop body, a function of its own, at each `yield`,
                                       and that calls itself for `yield from self.left`

`Run` in the theorem is that version.  Each function returns a code:

    0        it ended
    1        the generator raised an exception
    2        the generator goes on as an object, which is in the first of the `cells`: Python has to do the rest of it
    4 + 2j   the body left the loop through its exit number j
    5 + 2j   the same, and there the generator object is needed.  Only now it is made: in the state in which it would wait at this `yield` (`left e l k s`)

The body and the loop share their variables through the cells, memory of the function that contains the loop."""
import ast

from .generators import Parts, live, make, over
from .ir import ANY, BOOL, ENT, INT, OBJ, Block, Const, Func, Instr, Temp, head, is_buf, is_ref

ENDED, RAISED, OBJECT, LEFT = 0, 1, 2, 4
OUT = 0                                              # the cell for the generator object
LARGE = 1500                                         # instructions of a generator that gets versions
MANY = 40                                            # versions in one module


def succ(b):
    """All blocks to which b can go, also when something fails"""
    return [a for a in b.term.args if isinstance(a, Block)] + [i.err for i in b.ins if i.err]


def clone(blocks, name, entries=()):
    """Copies of blocks, which refer to each other -> {id of a block: its copy}, {id of an instruction: its copy}"""
    new = {id(b): Block(b.name + name, [], None, b.cold, b.caught, b.catches) for b in blocks}
    made = {}

    def copy(i):
        args = [new.get(id(a), a) if isinstance(a, Block) else a for a in i.args]
        c = made[id(i)] = Instr(i.op, args, i.dst, i.mode, i.err and new.get(id(i.err), i.err), i.line, other=i.other)
        return c
    for b in blocks:
        new[id(b)].ins = [copy(i) for i in b.ins]
        new[id(b)].term = copy(b.term)
    return new, made


def reach(first, stop=()):
    """The blocks that can be reached from `first`, not going on from those in `stop` (ids)"""
    seen, todo = {id(first): first}, [first]
    while todo:
        b = todo.pop()
        for a in succ(b) if id(b) not in stop else ():
            if id(a) not in seen:
                seen[id(a)] = a
                todo.append(a)
    return seen


def loop_of(f, head_):
    """The blocks of the loop with this head, the head first"""
    back = {}
    for b in f.blocks:
        for a in succ(b):
            back.setdefault(id(a), []).append(b)
    inside, forward = {id(head_): head_}, reach(head_)
    before = reach(f.blocks[0], {id(head_)})         # what can be reached without the head: that belongs to a loop around this one
    todo = [b for b in back.get(id(head_), ()) if id(b) in forward and (id(b) not in before or b is head_)]
    while todo:
        b = todo.pop()
        if id(b) not in inside:
            inside[id(b)] = b
            todo += back.get(id(b), ())
    return [b for b in f.blocks if id(b) in inside and b is not head_] and [head_, *(b for b in f.blocks if id(b) in inside and b is not head_)]


def needed(target, x):
    """Is the object in x used from here on, not only released?"""
    seen, todo = {id(target)}, [target]
    while todo:
        b = todo.pop()
        held, on = set(), []
        for i in [*b.ins, b.term]:
            if i.op == "load" and i.mode == x:
                held.add(i.dst.n)
            elif i.op != "release" and any(isinstance(a, Temp) and a.n in held for y in i.args for a in (y if isinstance(y, tuple) else (y,))):
                return True
            on += [i.err] if i.err else []
            if i.op == "store" and i.mode == x:      # (what was loaded before may still be used in this block)
                rest = b.ins[next(k for k, j in enumerate(b.ins) if j is i) + 1:]
                if any(j.op != "release" and any(isinstance(a, Temp) and a.n in held for y in j.args for a in (y if isinstance(y, tuple) else (y,))) for j in [*rest, b.term]):
                    return True
                break
        else:
            on += [a for a in b.term.args if isinstance(a, Block)]
        for a in on:
            if id(a) not in seen:
                seen.add(id(a))
                todo.append(a)
    return False


class Pusher:
    def __init__(self, funcs, parts, names):
        self.funcs, self.parts, self.names = funcs, parts, names
        self.n, self.made = 0, {}                    # {(generator function, body): name of the version}
        self.quick = {}                              # {body: (the same for items that are numbers, their type)}

    def can(self, g):
        """Is a version of the generator function g possible?  Not where it must notice that it is closed, or where something is made of what a `yield from` gives."""
        f = self.funcs[g]
        return not f.returns and sum(len(b.ins) for b in f.blocks) < LARGE and len(self.made) < MANY and not any(isinstance(n, (ast.Try, ast.With)) for n in ast.walk(f.lower.sig.node)) and \
            not any(is_buf(t) or t == ENT for t in f.locals.values()) and not any(i.op == "rt" and i.mode[:3] == "exc" for b in f.blocks for i in b.ins)

    # ---- the generator
    def version(self, g, sink, chain):
        """The version of g that calls the function `sink`"""
        if (g, sink) in self.made:
            return self.made[g, sink]
        self.n += 1
        old, p = self.funcs[g], self.parts[g]
        f = Func(f"{g}$push{self.n}", [*old.params, ("$cells", OBJ)], INT, locals={**old.locals, "$cells": OBJ, "$code": INT, "$epoch": INT}, lower=old.lower, ntemps=old.ntemps)
        self.made[g, sink] = f.name
        self.funcs[f.name] = f
        copy, ins = clone(old.blocks, "")
        f.blocks, f.fault = list(copy.values()), copy.get(id(old.fault))
        exit_ = next(b for b in f.blocks if b.term.op == "ret")

        def new(name, cold=False):
            self.n += 1
            b = Block(f"{name}$p{self.n}", cold=cold)
            f.blocks.append(b)
            return b

        def waiting(b, k, line, rest=None):
            """Adds to b: the generator object, which waits at the `yield` number k"""
            o = make(f, p, g, self.names[g], b, f.fault)
            if k:
                b.ins += p.save(f, k, o, line)
                b.ins += [Instr("store", [Const(None, f.locals[x])], mode=x, line=line) for x in p.saved(k)]
            e, c = f.temp(INT), f.temp(OBJ)
            b.ins += [Instr("load", [], e, "$epoch"), Instr("rt", [o, rest or Const(None, OBJ), e], None, "gen_waits"), Instr("load", [], c, "$cells"), Instr("fset", [c, o], mode=OUT)]
        outs = []
        for k, (b, i, rest) in enumerate(p.parts, 1):
            b, rest = copy[id(b)], copy[id(rest)]
            out, obj, plain = new("out", True), new("object", True), new("left", True)
            c, v, t, to, item = f.temp(OBJ), f.temp(INT), f.temp(BOOL), sink, i.args[0]
            if id(i) in old.raw and (quick := self.quick.get(sink)) and quick[1] == f.locals[old.raw[id(i)][0]]:       # the number itself, and no object
                x, box = old.raw[id(i)]
                box, to, item = ins[id(box)], quick[0], f.temp(quick[1])
                box.op, box.args, box.mode, box.err = "copy", [Const(None, OBJ)], None, None
                b.ins.append(Instr("load", [], item, x, line=i.line))
            b.ins += [Instr("load", [], c, "$cells", line=i.line), Instr("call", [c, item], v, to, None, i.line), Instr("store", [v], mode="$code", line=i.line),
                      Instr("icmp", [v, Const(0, INT)], t, "eq", None, i.line)]
            b.term = Instr("cbr", [t, rest, out], line=i.line)
            v, w, t = f.temp(INT), f.temp(INT), f.temp(BOOL)
            out.ins = [Instr("load", [], v, "$code"), Instr("iand", [v, Const(1, INT)], w), Instr("icmp", [w, Const(0, INT)], t, "eq")]
            out.term = Instr("cbr", [t, plain, obj])
            waiting(obj, k, i.line)
            plain.term = obj.term = Instr("br", [exit_])
            outs.append((b, out, obj, plain))
        for b in f.blocks:
            new_ = []
            for i in b.ins:
                if i.op == "rt" and i.mode in ("obj_sent", "obj_yf_end"):       # nobody sends anything here
                    i.mode, i.err = "box_none", None
                elif i.op == "rt" and i.mode == "obj_yf":
                    i.mode = "obj_next"
                elif i.op == "rt" and i.mode == "gen_end":
                    continue
                elif i.op == "rt" and i.mode == "gen_rest":
                    x = Block("tmp")
                    waiting(x, 0, i.line, i.args[0])
                    new_ += [*x.ins, Instr("store", [Const(OBJECT, INT)], mode="$code")]
                    continue
                new_.append(i)
            b.ins = new_
            if b.term.op == "ret":
                c = f.temp(INT)
                b.ins.append(Instr("load", [], c, "$code"))
                b.term.args = [c]
            elif b.term.op == "reterr":
                b.term = Instr("ret", [Const(RAISED, INT)])
        e = f.temp(INT)
        first = [Instr("store", [Const(ENDED, INT)], mode="$code"), Instr("rt", [], e, "epoch"), Instr("store", [e], mode="$epoch")]
        if old.sites:
            first.append(Instr("stackcheck", [], err=f.fault))
        # (references that are not there yet are null: the start of the old entry sees to that, and nothing before may fail)
        at = next((k for k, i in enumerate(f.blocks[0].ins) if i.op != "store" or not isinstance(i.args[0], Const)), len(f.blocks[0].ins))
        f.blocks[0].ins[at:at] = first
        f.sites = [[ins[id(a)], ins[id(b)], c and id(c[0]) in copy and (copy[id(c[0])], c[1])] for a, b, c in old.sites if id(a) in ins and id(b) in ins]
        self.loops(f, chain + (g,), sink)
        return f.name

    # ---- the loop
    def loops(self, f, chain, sink=None):
        for site in reversed(f.sites):               # (inner loops first: they are in the bodies of the others)
            g = site[0].mode
            if self.can(g):
                self.loop(f, *site, g, chain, sink)

    def loop(self, f, call, ask, number, g, chain, sink):
        pre = next((b for b in f.blocks if any(i is call for i in b.ins)), None)
        top = next((b for b in f.blocks if any(i is ask for i in b.ins)), None)
        if pre is None or top is None or pre.term.op != "br":
            return
        go = pre.term.args[0]                        # (perhaps an empty block before the loop)
        while go is not top and not go.ins and go.term.op == "br":
            go = go.term.args[0]
        k = next(k for k, i in enumerate(top.ins) if i is ask)
        x = next((i.mode for i in top.ins[:k] if i.op == "load"), None)          # the variable that holds the generator
        if go is not top or x is None or any(i.op not in ("load", "copy") for i in top.ins[:k]) or top.term.op != "cbr":
            return
        blocks = loop_of(f, top)
        if not blocks or any(b is pre for b in blocks):
            return
        # `yield from`, in a version: the item goes to the same function
        passes_on = sink is not None and self.passes_on(blocks, sink)
        if not passes_on and g in chain:             # (else there would be versions of versions without end)
            return
        if passes_on:
            name, exits, cells = self.version(g, sink, chain), None, None
        else:
            r = self.outline(f, blocks, top, ask, x, number)
            if r is None:
                return
            body, exits, cells = r
            name = self.version(g, body, chain)
        self.enter(f, pre, top, call, ask, x, name, exits, cells)

    def passes_on(self, blocks, sink):
        calls = [i for b in blocks for i in b.ins if i.op == "call"]
        return len(blocks) <= 3 and len(calls) == 1 and calls[0].mode == sink and not any(i.op in ("rt", "vrt", "fset", "lset") and i.mode != "obj_next" for b in blocks for i in b.ins)

    def outline(self, f, blocks, top, ask, x, number):
        """The body of the loop as a function -> its name, [(exit, is the generator needed there?)], (cells of the variables, those that it changes)"""
        inside, need = {id(b) for b in blocks}, live(f)
        exits = []
        for b in blocks:
            for a in succ(b):
                if id(a) not in inside and not any(a is e for e in exits):
                    exits.append(a)
        done = [a for a in top.term.args if isinstance(a, Block) and id(a) not in inside]
        if len(done) != 1:
            return None
        used = {i.mode for b in blocks for i in b.ins if i.op in ("load", "store")}
        changed = {i.mode for b in blocks for i in b.ins if i.op == "store"}
        come = (need[id(top)] & used) - {x}
        if x in changed or any(is_buf(f.locals[y]) or f.locals[y] == ENT or head(f.locals[y]) == "rec" for y in used):
            return None
        go = {id(e): need[id(e)] & changed for e in exits}
        again = need[id(top)] & changed
        cell = {y: k for k, y in enumerate(sorted(come | again | set().union(*go.values())), OUT + 1)}
        exits = [(e, needed(e, x)) for e in exits]
        cells = cell, come, go, again
        first = Block("item$l", [Instr("load", [], ask.dst, "$item") if i is ask else Instr(i.op, list(i.args), i.dst, i.mode, None, i.line) for i in top.ins if not (i.op == "load" and i.mode == x)],
                      Instr("br", [next(a for a in top.term.args if isinstance(a, Block) and a is not done[0])]))
        gone = {i.dst.n for i in top.ins if i.op == "load" and i.mode == x}
        first.ins = [i for i in first.ins if not any(isinstance(a, Temp) and a.n in gone for a in i.args)]
        name = self.body(f, blocks, first, OBJ, used - {x}, exits, cells)
        if number and any(b is number[0] for b in blocks) and not self.lost(f, blocks, top, number, need):
            t = f.locals[number[1]]
            v = f.temp(t)
            q = Block("item$l", [Instr("load", [], v, "$item"), Instr("store", [v], mode=number[1])], Instr("br", [number[0]]))
            self.quick[name] = self.body(f, blocks, q, t, used - {x}, exits, cells), t
        return name, exits, cells

    def lost(self, f, blocks, top, number, need):
        """Is something that happens between the head of the loop and the block where the item is a number of any use later, besides that number?"""
        inside, before = {id(b) for b in blocks}, reach(top, {id(number[0])})
        done = {i.mode for b in before.values() if id(b) in inside and b is not number[0] for i in b.ins if i.op == "store"} - {number[1]}
        return any(needed(number[0], y) if is_ref(f.locals[y]) else y in need[id(number[0])] for y in done)

    def body(self, f, blocks, first, ty, used, exits, cells):
        """One turn of the loop as a function of an item of the type ty.  first: a new block that puts the item where it belongs"""
        cell, come, go, again = cells
        self.n += 1
        mine = f"$mine{self.n}"                      # (a version of a generator has $cells of its own)
        s = Func(f"{f.name}$loop{self.n}", [(mine, OBJ), ("$item", ty)], INT, locals={**{y: f.locals[y] for y in sorted(used)}, mine: OBJ, "$item": ty}, lower=f.lower, ntemps=f.ntemps)
        copy, _ = clone([*blocks, first], "")
        entry, top, first = Block("entry$l"), blocks[0], copy[id(first)]

        def put(names, code):
            b = Block(f"leave$l{len(s.blocks)}")
            c = s.temp(OBJ)
            b.ins.append(Instr("load", [], c, mine))
            for y in sorted(names):
                t = s.temp(f.locals[y])
                b.ins += [Instr("load", [], t, y), Instr("fset", [c, t], mode=cell[y])]
            b.term = Instr("ret", [Const(code, INT)])
            s.blocks.append(b)
            return b
        s.blocks = [entry, *copy.values()]
        c = s.temp(OBJ)
        entry.ins.append(Instr("load", [], c, mine))
        for y in sorted(come):
            t = s.temp(f.locals[y])
            entry.ins += [Instr("fget", [c], t, cell[y]), Instr("store", [t], mode=y)]
        entry.ins += [Instr("store", [Const(None, f.locals[y])], mode=y) for y in sorted(used - come) if is_ref(f.locals[y])]
        entry.term = Instr("br", [first])
        out = {id(copy[id(top)]): put(again, ENDED)}
        for j, (e, n) in enumerate(exits):
            out[id(e)] = put(go[id(e)], LEFT + 2 * j + n)
        for b in s.blocks:
            b.term.args = [out.get(id(a), a) if isinstance(a, Block) else a for a in b.term.args]
            for i in b.ins:
                if i.err:
                    i.err = out.get(id(i.err), i.err)
        seen = reach(s.blocks[0])
        s.blocks = [b for b in s.blocks if id(b) in seen]
        self.funcs[s.name] = s
        return s.name

    def enter(self, f, pre, top, call, ask, x, name, exits, cells):
        """In place of making the generator object: the call of the version.  Then what follows the making is done, with the object that is there now, if any."""
        def block(n, cold=False):
            self.n += 1
            b = Block(f"{n}$e{self.n}", cold=cold)
            f.blocks.append(b)
            return b
        k = next(k for k, i in enumerate(pre.ins) if i is call)
        rest = block("made")
        rest.ins, rest.term, rest.catches = pre.ins[k + 1:], pre.term, pre.catches
        pre.ins = pre.ins[:k]
        over(f, pre, rest, f"$push{self.n}_", call.line)
        self.n += 1
        code, got = f"$code{self.n}", f"$got{self.n}"
        f.locals[code], f.locals[got] = INT, OBJ
        old = call.dst
        rest.ins.insert(0, Instr("load", [], old, got))
        for a in call.args:
            if is_ref(a.ty):
                pre.ins.append(Instr("retain", [a], line=call.line))
        c = f.temp(OBJ)
        if cells:
            cell, come, go, again = cells
            pre.ins.append(Instr("cells", [], c, len(cell) + 1, line=call.line))
            for y in sorted(cell):
                if y in come:
                    t = f.temp(f.locals[y])
                    pre.ins += [Instr("load", [], t, y), Instr("fset", [c, t], mode=cell[y])]
        else:
            pre.ins.append(Instr("load", [], c, "$cells"))
        v, o = f.temp(INT), f.temp(OBJ)
        pre.ins += [Instr("fset", [c, Const(None, OBJ)], mode=OUT), Instr("call", [*call.args, c], v, name, None, call.line), Instr("store", [v], mode=code), Instr("fget", [c], o, OUT), Instr("store", [o], mode=got)]
        if cells:                                    # what the loop has changed; what a way out does not need is not looked at there
            for y in sorted(again):
                t = f.temp(f.locals[y])
                pre.ins += [Instr("fget", [c], t, cell[y]), Instr("store", [t], mode=y)]
        pre.term = Instr("br", [rest], line=call.line)
        # where it goes on
        inside = {id(b) for b in loop_of(f, top)}
        done = next(a for a in top.term.args if isinstance(a, Block) and id(a) not in inside)
        ended = block("ended")
        ended.ins = self.nothing(f, top, ask)
        ended.term = Instr("br", [done])
        here = rest

        def test(p, k, target, cold=True):
            nonlocal here
            n, v, t = block("else", True), f.temp(INT), f.temp(BOOL)
            here.ins += [Instr("load", [], v, code), Instr("icmp", [v, Const(k, INT)], t, p)]
            here.term = Instr("cbr", [t, target, n])
            here = n
        test("eq", ENDED, ended)
        test("eq", RAISED, ask.err)
        test("eq", OBJECT, top)
        if exits is None:                            # the way out of the function around this: see `out` in version()
            v = f.temp(INT)
            here.ins += [Instr("load", [], v, code), Instr("store", [v], mode="$code")]
            here.term = Instr("br", [next(a for b in f.blocks if id(b) in inside for a in b.term.args if isinstance(a, Block) and a.name.startswith("out$p") and id(a) not in inside)])
            return
        for j, (e, n) in enumerate(exits):
            way = block("way", e.cold)
            t = way
            extra = sorted(go[id(e)] - again)
            if extra:                                # (the cells are read before anything else can use them)
                for y in extra:
                    z = f"$back{self.n}_{y}"
                    f.locals[z] = f.locals[y]
                    a, b = f.temp(f.locals[y]), f.temp(f.locals[y])
                    pre.ins += [Instr("fget", [c], a, cell[y]), Instr("store", [a], mode=z)]
                    way.ins += [Instr("load", [], b, z), Instr("store", [b], mode=y)]
            way.term = Instr("br", [e])
            if j == len(exits) - 1:
                here.term = Instr("br", [t])
            else:
                test("eq", LEFT + 2 * j + n, t, e.cold)
        if not exits:
            here.term = Instr("unreachable", [])

    def nothing(self, f, top, ask):
        """The instructions of the head of the loop, when there is no next item"""
        out, new = [], {}
        k = next(k for k, i in enumerate(top.ins) if i is ask)
        for i in top.ins[k + 1:]:
            args = [Const(None, a.ty) if isinstance(a, Temp) and a is ask.dst else new.get(a.n, a) if isinstance(a, Temp) else a for a in i.args]
            d = i.dst and f.temp(i.dst.ty)
            if d:
                new[i.dst.n] = d
            out.append(Instr(i.op, args, d, i.mode, None, i.line, other=i.other))
        return out


def push(funcs, parts, names):
    p = Pusher(funcs, parts, names)
    for n in list(funcs):
        if n not in parts:                           # (a loop in a generator goes on in its object)
            p.loops(funcs[n], ())
