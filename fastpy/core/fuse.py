"""Lists that only one loop reads are not made: each item goes to that loop at once.  That this is right is the theorem fastpy/theorems/library/fuse.lean; without its
certificate this pass is not used.

    ys = [g(x) for x in xs]                 for x in xs:
    for y in ys:                  ----->        y = g(x)
        f(y)                                    f(y)

The loop that reads may also be in a function that gets the list: that is then put in the place of its call.

Nothing changes unless
  - nobody else uses the list, neither now nor later;
  - neither side writes to anything that existed before (`Quiet` in the theorem; effects.py finds that out, and Lean can look at each case: `proofs`), and they use
    different variables;
  - the loop reads all items, or making them cannot fail (`Reads`), and it comes to an end itself.

What is not as usual leaves the new loop: an exception, a number that does not fit, a class that was not guessed, code that is out of date.  Then everything is as before (`bail`), and a copy
of what is written runs from the start.  So the exception is the right one, and Python can take over: the list is there."""
import ast
import os
from dataclasses import replace

from . import stack
from .bare import MAYBE
from .ir import ANY, BOOL, INT, OBJ, Block, Const, Func, Instr, Temp, is_ref
from .passes import loops_of, prune

ON = os.environ.get("FASTPY_FUSE") != "off"
WATCH = None                                         # for tests: called with "read" or "bail" whenever a new loop ends or is left
MANY = 24                                            # in one function
LARGE = 600                                          # instructions of the two loops
LIST = {"lset", "lsetlen", "llen", "lcap"}
IDLE = {"load", "copy", "llen", "lcap", "iadd", "icmp", "konst", "isnull", "tyof", "tget", "lget", "same", "bnot"}      # not needed if nobody uses the result
ALLOC = {"box_int", "box_float", "box_bool", "box_none", "list_grow"}      # can only fail for want of memory
ARITH = {"iadd", "isub", "imul"}
NULL = Const(None, OBJ)


def values(i):
    return [a for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)]


def succ(b):
    return [a for a in b.term.args if isinstance(a, Block)]


def null(ty):
    return Const(None, ty)


def grows(b):
    """Does the block only make room in a list?"""
    return b.cold and any(i.op == "rt" and i.mode == "list_grow" for i in b.ins) and all(i.op == "load" or i.op == "rt" and i.mode == "list_grow" for i in b.ins)


def off(b):
    """Is this a block that the new loop leaves to the copy?"""
    return (b.cold or b.rare) and not grows(b) or any(i.op == "rt" and i.mode == "unguess" for i in b.ins)


def usual(b):
    """Where b goes on when code is not out of date"""
    t = b.term
    if t.op == "cbr" and isinstance(t.args[0], Temp) and any(i.dst is not None and i.dst.n == t.args[0].n and i.op == "rt" and i.mode == "stale" for i in b.ins):
        return [t.args[2]]
    return succ(b)


def live(f):
    """id of a block -> variables whose values are used from there on, not only released"""
    out, only = {id(b): set() for b in f.blocks}, {}
    for b in f.blocks:
        uses = {}
        for i in [*b.ins, b.term]:
            for a in values(i):
                uses.setdefault(a.n, set()).add(i.op)
        only[id(b)] = {i.dst.n for i in b.ins if i.op == "load" and uses.get(i.dst.n, {"release"}) == {"release"}}
    change = True
    while change:
        change = False
        for b in reversed(f.blocks):
            at = set().union(*(out[id(s)] for s in succ(b)))
            for i in reversed(b.ins):
                if i.op == "store":
                    at.discard(i.mode)
                elif i.op == "load" and i.dst.n not in only[id(b)]:
                    at.add(i.mode)
                if i.err is not None:
                    at |= out[id(i.err)]
            if at != out[id(b)]:
                out[id(b)], change = at, True
    return out


def stores(blocks):
    return {i.mode for b in blocks for i in b.ins if i.op == "store"}


def loads(blocks):
    return {i.mode for b in blocks for i in b.ins if i.op == "load"}


class No(Exception):
    """Why two loops stay as they are"""


class Use:
    """Two loops that became one"""

    def __init__(self, f, line, make, read):
        self.f, self.line, self.sides = f, line, (make, read)        # effects.Proof of each side


class Fuse:
    def __init__(self, funcs, table, classes, exact):
        self.funcs, self.table, self.exact = funcs, table, exact
        self.names = {k: what for what, k in table.items()}
        self.finalizers = any("__del__" in c.methods for c in classes.values())
        self.quiet = stack.Stack(funcs, table, classes).quiet
        self.count, self.done, self.why, self.pure, self.ends, self.looks = 0, [], [], {}, {}, {}

    # ---- what a function that is called may do
    def callee(self, n):
        """The function n for effects.Proof: without the blocks where Python does the rest of the same source, which has the same effects"""
        from ..theorems import effects
        if n in self.pure:
            return self.pure[n]
        f = self.funcs[n]
        gone = set()
        for b in f.blocks:
            asks = {i.dst.n for i in b.ins if i.op == "rt" and i.mode in ("unfit", "given")}
            tests = {i.dst.n for i in b.ins if i.op == "icmp" and i.mode == "ne" and any(a.n in asks for a in values(i))}
            if b.term.op == "cbr" and isinstance(b.term.args[0], Temp) and b.term.args[0].n in tests:
                gone.add((id(b), id(b.term.args[1])))
        seen, todo = {id(f.blocks[0])}, [f.blocks[0]]
        while todo:
            b = todo.pop()
            for s in [*usual(b), *(i.err for i in b.ins if i.err)]:
                if id(s) not in seen and (id(b), id(s)) not in gone:
                    seen.add(id(s))
                    todo.append(s)
        g = Func(n, f.params, f.ret, locals=f.locals, blocks=[b for b in f.blocks if id(b) in seen], lower=f.lower)
        t = effects.Translate(g, self.names, self.finalizers)
        for b in f.blocks:                           # what Python gives back
            if id(b) not in seen:
                t.body += [(("any", t.reg(i.mode)), i.line, "") for i in b.ins if i.op == "store" and is_ref(f.locals.get(i.mode, INT))]
        if any(i.op == "rt" and i.mode == "unguess" for b in g.blocks for i in b.ins):
            t.body.append((("other",), 0, "it calls a method of an unknown class"))
        self.pure[n] = t
        return t

    def code(self, blocks):
        """{name: effects.Translate} of all that these blocks call"""
        out, todo = {}, [i.mode for b in blocks for i in b.ins if i.op == "call"]
        while todo:
            n = todo.pop()
            if n not in out:
                if n not in self.funcs or self.funcs[n].quiet:
                    raise No(f"it calls {n}")
                out[n] = self.callee(n)
                todo += [ins[2] for ins, _, _ in out[n].body if ins[0] == "call"]
        return out

    def finite(self, n, seen=()):
        """Does a call of n certainly come to an end?"""
        if n in seen:
            return False
        if n not in self.ends:
            f = self.funcs[n]
            self.ends[n] = loops_of(f) == {} and all(self.finite(i.mode, (*seen, n)) for b in f.blocks if not b.cold for i in b.ins if i.op == "call")
        return self.ends[n]

    def look(self, f, name, blocks, params, skip):
        """effects.Proof of the blocks as a function of these variables; skip: ids of instructions that belong to the list"""
        from ..core import exact
        from ..theorems import effects
        me = self
        if id(f) not in self.looks:
            from collections import defaultdict
            self.looks[id(f)] = exact.Effects(Func(f.name, f.params, f.ret, locals=f.locals, blocks=list(f.blocks)), defaultdict(effects.Unknown), self.names, self.finalizers)

        class Side(effects.Translate):
            def instruction(self, i):
                self.look = me.looks[id(f)]
                if id(i) in skip:
                    return []
                if i.op == "release":
                    if me.finalizers and not me.quiet(i.args[0].ty):
                        return [("other",)]
                    return []
                return super().instruction(i)
        types = {**f.locals, **dict(f.params)}
        g = Func(name, [(x, types[x]) for x in sorted(params)], "none", locals=f.locals, blocks=blocks, lower=f.lower)
        p = effects.Proof(name, {**self.code(blocks), name: Side(g, self.names, False)})
        if p.why:
            raise No(p.why[0][1])
        return p

    # ---- the two loops
    def function(self, f):
        if f.entry or f.quiet or not f.makes or f.blocks and any(i.op in stack.CLOSED for b in f.blocks for i in b.ins):
            return
        n = 0
        while f.makes and n < MANY:
            m = f.makes[0]
            try:
                self.fuse(f, *m)
                n += 1
            except No as e:
                self.why.append((f.name, m[0].line, str(e)))
            del f.makes[0]                           # (the others may be new objects now, see build)

    def fuse(self, f, new, put, out):
        loops = loops_of(f)
        if loops is None:
            raise No("a loop with two ways in")
        nb = next((b for b in f.blocks if any(i is new for i in b.ins)), None)
        pb = next((b for b in f.blocks if any(i is put for i in b.ins)), None)
        if nb is None or pb is None or nb.cold or pb.cold:
            raise No("it is hardly ever made")
        around = [l for l in loops.get(id(pb), ()) if id(nb) not in l[1]]
        if not around:
            raise No("no loop makes it")
        top, inside, _ = max(around, key=lambda l: len(l[1]))
        at = {id(b): b for b in f.blocks}
        G = [b for b in f.blocks if id(b) in inside]
        if sum(len(b.ins) for b in G) > LARGE:
            raise No("a large loop")
        back = {}
        for b in f.blocks:
            for s in succ(b):
                back.setdefault(id(s), []).append(b)
        enter = [b for b in back[id(top)] if id(b) not in inside]
        ways = [(b, s) for b in G if not off(b) for s in succ(b) if id(s) not in inside and not off(s)]
        if len(ways) != 1:
            raise No("more than one way out")
        # every way from the new list leads to the loop
        seen, todo = {id(nb)}, [nb]
        while todo:
            for s in succ(todo.pop()):
                if s is not top and id(s) not in seen:
                    seen.add(id(s))
                    todo.append(s)
        if id(ways[0][1]) in seen or not any(id(b) in seen for b in enter) or any(id(b) not in seen for b in enter):
            raise No("the list is used in another way")
        k = next(k for k, i in enumerate(nb.ins) if i is new)
        first = [i for i in nb.ins[k + 1:] if i.op == "store" and i.mode == out and i.args[0] is new.dst] + [i for i in nb.ins[k + 1:] if i.op == "lsetlen" and i.args[0] is new.dst]
        if not first or first[0].op != "store" or any(new.dst in values(i) for i in [*nb.ins, nb.term] if not any(i is j for j in first)):
            raise No("the list is used in another way")
        # ---- from there straight on to the loop that reads
        chain, b, alias, prev = [], ways[0][1], {out}, ways[0][0]
        undo = None
        try:
            while True:
                if [x for x in back.get(id(b), ()) if x is not prev]:
                    if id(b) in at and self.taken(f, loops, b, alias) and chain:
                        break
                    raise No("there are other ways to the loop that reads")
                if len(chain) > 40 or id(b) in inside or any(b is c for c in chain):
                    raise No("no loop reads it")
                chain.append(b)
                call = self.follow(b, alias)
                if call is not None:
                    if undo is not None:
                        raise No("a function that calls another one")
                    undo = self.put_inside(f, b, call)
                    self.follow(b, alias)
                    loops = loops_of(f)
                    if loops is None:
                        raise No("a loop with two ways in")
                    at = {id(x): x for x in f.blocks}
                    back = {}
                    for x in f.blocks:
                        for s in succ(x):
                            back.setdefault(id(s), []).append(x)
                on = [s for s in usual(b) if not off(s)]
                if len(on) != 1:
                    raise No("no loop reads it")
                prev, b = b, on[0]
            self.join(f, loops, new, put, out, nb, pb, top, G, enter, ways[0], chain, b, alias, back, undo, first)
        except No:
            if undo is not None:
                f.blocks[:], f.locals, f.moved, f.takes, call_block, ins, term, catches = undo[0], undo[1], undo[2], undo[3], *undo[4]
                call_block.ins, call_block.term, call_block.catches = ins, term, catches
                self.looks.pop(id(f), None)
            raise

    def taken(self, f, loops, h, alias):
        """Is h the head of a loop over the list?"""
        return any(x in alias for _, x in f.takes) and any(l[0] is h for l in loops.get(id(h), ()))

    def follow(self, b, alias):
        """Which variables hold the list after b -> the call that gets it, or None"""
        held = set()
        for i in b.ins:
            if i.op == "load":
                if i.mode in alias:
                    held.add(i.dst.n)
            elif i.op == "store":
                if any(a.n in held for a in values(i)):
                    alias.add(i.mode)
                elif i.mode in alias and isinstance(i.args[0], Temp):
                    raise No("the variable gets another value")
            elif i.op == "copy" and any(a.n in held for a in values(i)):
                held.add(i.dst.n)
            elif i.op == "call" and any(a.n in held for a in values(i)):
                return i
            elif i.op not in ("retain", "release") and any(a.n in held for a in values(i)):
                raise No("the list is used in another way")
        return None

    def put_inside(self, f, b, call):
        """The body of the function in the place of its call; what is needed to undo that"""
        g = self.funcs.get(call.mode)
        if g is None or g is f or g.quiet or g.entry or call.err is None or not g.takes or sum(len(x.ins) for x in g.blocks if not x.cold) > stack.SMALL + 32 or any(i.op in stack.CLOSED or i.op == "call" and i.mode in (g.name, f.name) for x in g.blocks for i in x.ins):
            raise No(f"it is given to {call.mode}")
        f.moved = set(getattr(f, "moved", ()))
        undo = list(f.blocks), dict(f.locals), set(f.moved), list(f.takes), (b, b.ins, b.term, b.catches), {}
        new = [replace(i) for i in b.ins]
        term = replace(b.term)
        b.ins, b.term = new, term
        self.count += 1
        n = f"f{len(self.done)}_{self.count}"
        stack.inline(f, b, next(k for k, i in enumerate(undo[4][1]) if i is call), g, n)
        k = f.blocks.index(b) + 1
        for x, y in zip(g.blocks, f.blocks[k:k + len(g.blocks)]):
            for i, j in zip(x.ins, y.ins):
                for t, src in g.takes:
                    if i is t:
                        f.takes.append((j, f"$i{n}_{src}"))
        undo[5].update(pre=f"$i{n}_", node=g.lower.sig.node, call=call, copies={id(i): j for i, j in zip(undo[4][1], new)}, first=f.blocks[k])
        self.looks.pop(id(f), None)
        return undo

    def join(self, f, loops, new, put, out, nb, pb, top, G, enter, way, chain, H, alias, back, undo, first):
        loop = min((l for l in loops[id(H)] if l[0] is H), key=lambda l: len(l[1]))
        C = [b for b in f.blocks if id(b) in loop[1]]
        cs, gs = {id(b) for b in C}, {id(b) for b in G}
        if cs & gs or sum(len(b.ins) for b in C) > LARGE:
            raise No("a large loop")
        if any(id(b) not in cs and b is not chain[-1] for b in back[id(H)]):
            raise No("there are other ways to the loop that reads")
        take = next(((t, b) for t, x in f.takes if x in alias for b in C if any(i is t for i in b.ins)), None)
        if take is None:
            raise No("no loop reads it")
        take, _ = take
        if H.term.op != "cbr" or any(i.op not in ("load", "store", "llen", "icmp", "konst") for i in H.ins):
            raise No("no simple loop reads it")
        D, end = H.term.args[1:]
        if id(D) not in cs or id(end) in cs:
            raise No("no simple loop reads it")
        hot = lambda bs: [b for b in bs if not off(b)]
        Gh, Ch, M = hot(G), [b for b in hot(C) if b is not H], chain
        if any(off(b) for b in M):
            raise No("something else happens between the loops")
        node, pre = (undo[5]["node"], undo[5]["pre"]) if undo else (None, None)
        # ---- the list
        ours, slots = set(), {out}
        grown = [b for b in Gh if grows(b)]
        for b in Gh:
            slots |= {i.mode for i in b.ins if i.op == "store" and any(self.holds(b, a, slots) for a in values(i))}
        for b in Gh:
            for i in b.ins:
                if any(self.holds(b, a, slots) for a in values(i)):
                    if i.op in LIST and self.holds(b, i.args[0], slots) or i.op == "rt" and i.mode == "list_grow":
                        ours.add(id(i))
                    elif i.op not in ("store", "copy"):
                        raise No("the list is used in another way")
        if id(put) not in ours or sum(i.op == "lset" and id(i) in ours for b in Gh for i in b.ins) != 1:
            raise No("the list is used in another way")
        for b in [H, *Ch]:
            alias |= {i.mode for i in b.ins if i.op == "store" and any(self.holds(b, a, alias) for a in values(i))}
        for b in [H, *Ch]:
            for i in b.ins:
                if any(self.holds(b, a, alias) for a in values(i)):
                    if not (i is take or i.op in ("store", "copy", "release") or b is H and i.op == "llen"):
                        raise No("the list is used in another way")
        # ---- variables
        need = live(f)
        cut = stores([H])
        for b in Ch:
            for i in b.ins:
                if i.op == "load" and i.mode in cut and any(j is not take and i.dst in values(j) for j in [*b.ins, b.term]):
                    raise No("the loop needs its counter")
        exits = [(b, s) for b in Ch for s in succ(b) if id(s) not in cs and not off(s)]
        if cut & need[id(end)] or any(cut & need[id(s)] for _, s in exits) or any(stores(Gh) & need[id(s)] for _, s in exits):
            raise No("a variable is used later")
        mc = [*M, *Ch]
        late = self.freed(f, M, [*Ch, H], Gh, enter)
        gone = {id(i) for _, ins in late for i in ins}
        rest = [Block(b.name, [i for i in b.ins if id(i) not in gone], b.term) for b in [*mc, H]]
        if (stores(rest) - {out}) & (loads(Gh) | stores(Gh)) or loads(rest) & stores(Gh):
            raise No("both loops use a variable")
        for s in [end, *(s for _, s in exits)]:
            for x in sorted(alias):
                if self.later(f, s, x, node, pre):
                    raise No(f"{x} is used later")
        # ---- they come to an end, and nobody sees what they do
        inner = {id(b) for b in f.blocks for l in loops.get(id(b), ()) if l[1] < loop[1]}
        if inner & {id(b) for b in Ch}:
            raise No("a loop in the loop that reads")
        for b in mc:
            for i in b.ins:
                if i.op == "call" and not self.finite(i.mode):
                    raise No(f"it is not certain that {i.mode} ends")
        if exits:
            if any(l[1] < gs for b in G for l in loops.get(id(b), ())) or any(off(s) for b in Gh for s in succ(b)):
                raise No("it may stop early, and making the items may fail")
            for b in Gh:
                for i in b.ins:
                    if i.op == "call" or i.op == "raiseif" or i.err and not (i.op == "rt" and i.mode in ALLOC or i.op == "vrt" and i.mode in ("tuple", "named") or self.exact and i.op in ARITH):
                        raise No("it may stop early, and making the items may fail")
        heads = {id(l[0]): l[0] for b in G for l in loops.get(id(b), ()) if l[1] <= gs}
        used = loads(Gh)
        one = self.look(f, "make", [b for b in Gh if b not in grown], {x for h in heads.values() for x in need[id(h)] & used}, ours)
        skip = set(gone)
        for b in mc:                                 # (a list that is made here, and that this loop fills)
            for n2, p2, o2 in f.makes:
                if any(i is n2 for c in M for i in c.ins):
                    skip |= {id(i) for i in b.ins if (i.op in LIST or i.op == "rt" and i.mode == "list_grow") and self.holds(b, i.args[0], self.spread(mc, o2))}
        two = self.look(f, "read", [*M, H, *Ch], need[id(M[0])] & loads(mc), skip)
        self.build(f, new, put, out, nb, pb, top, G, Gh, enter, way, M, H, D, end, C, Ch, exits, alias, slots, take, need, undo, first, ours, late)
        self.done.append(Use(f.name, new.line, one, two))

    def freed(self, f, M, others, Gh, enter):
        """What the items are made from, and what is released between the loops: that has to wait for the end of the new loop -> [(variable, the instructions)]"""
        out, used = [], loads(Gh)
        for b in M:
            for i, j, k in zip(b.ins, b.ins[1:], b.ins[2:]):
                x = i.mode
                if not (i.op == "load" and x in used and j.op == "store" and j.mode == x and isinstance(j.args[0], Const) and k.op == "release" and k.args[0] is i.dst):
                    continue
                if x in loads(others) | stores(others) or sum(a.op in ("load", "store") and a.mode == x for c in M for a in c.ins) != 2:
                    continue
                out.append((x, (i, j, k)))
        names, some = {x for x, _ in out}, []
        for x in sorted(names):
            t = f.locals[x]
            if self.quiet(t):
                continue
            if x not in stores(Gh):
                some.append(x)
            if x in stores(Gh) and not self.items(f, x, Gh, names) or x not in stores(Gh) and not (isinstance(t, tuple) and t[0] in ("list", "dict")):
                raise No("what the items are made from goes away")
        if len(some) > 1:                            # (one: `ready` looks if somebody else has it, so that this changes nothing)
            raise No("what the items are made from goes away")
        return out

    def items(self, f, x, Gh, names, seen=()):
        """Does the variable x only get items, or parts of items, of a list that stays?"""
        if x in seen:
            return False
        inside, types = stores(Gh), {**f.locals, **dict(f.params)}

        def of(b, v):
            while isinstance(v, Temp):
                i = next((i for i in b.ins if i.dst is not None and i.dst.n == v.n), None)
                if i is None:
                    return False
                if i.op == "load":
                    return i.mode in inside and self.items(f, i.mode, Gh, names, (*seen, x))
                if i.op == "lget":
                    a = i.args[0]
                    while isinstance(a, Temp):       # which list?
                        j = next((j for j in b.ins if j.dst is not None and j.dst.n == a.n), None)
                        if j is None or j.op not in ("load", "copy"):
                            return False
                        if j.op == "load":
                            return self.stays(f, j.mode, Gh, inside)
                        a = j.args[0]
                if i.op not in ("copy", "chkty", "tget"):
                    return False
                v = i.args[0]
            return False
        return x in types and all(isinstance(i.args[0], Const) and i.args[0].v is None or of(b, i.args[0]) for b in Gh for i in b.ins if i.op == "store" and i.mode == x)

    def stays(self, f, x, Gh, inside):
        """Does the variable x hold the same list all the time while the items are made?"""
        if x not in inside:
            return True
        for b in Gh:                                 # ("$s": the list for one round)
            for i in b.ins:
                if i.op == "store" and i.mode == x and not (isinstance(i.args[0], Const) and i.args[0].v is None):
                    d = next((j for j in b.ins if j.dst is not None and isinstance(i.args[0], Temp) and j.dst.n == i.args[0].n), None)
                    if d is None or d.op != "load" or d.mode in inside:
                        return False
        return True

    def spread(self, blocks, x):
        out, old = {x}, 0
        while old != len(out):
            old = len(out)
            for b in blocks:
                out |= {i.mode for i in b.ins if i.op == "store" and any(self.holds(b, a, out) for a in values(i))}
        return out

    def holds(self, b, v, names):
        """Is the temporary v, of the block b, the list that these variables hold?"""
        while isinstance(v, Temp):
            i = next((i for i in b.ins if i.dst is not None and i.dst.n == v.n), None)
            if i is None or i.op not in ("load", "copy"):
                return False
            if i.op == "load":
                return i.mode in names
            v = i.args[0]
        return False

    def rest(self, b, i):
        """The resume.Resume that the instruction i calls, or None"""
        if i.op != "vrt" or not i.args or not isinstance(i.args[0], Temp):
            return None
        k = next((j for j in b.ins if j.dst is not None and j.dst.n == i.args[0].n), None)
        what = self.names.get(k.mode) if k is not None and k.op == "konst" else None
        return what[2] if what and what[0] == "resume" else None

    def later(self, f, first, x, node, pre):
        """Does anything look at the variable x from the block `first` on?  Python's version of the rest of a function gets all variables: that is nothing if the source has no more use for this one."""
        seen, todo = {id(first)}, [first]
        while todo:
            b = todo.pop()
            stop = False
            for i in b.ins:
                if i.op == "load" and i.mode == x:
                    for j in [*b.ins, b.term]:
                        if any(self.holds(b, a, {x}) for a in values(j)) and j.op not in ("release", "copy") and not (self.rest(b, j) and self.once(f, x, node, pre)):
                            return True
                if i.err is not None and id(i.err) not in seen:
                    seen.add(id(i.err))
                    todo.append(i.err)
                if i.op == "store" and i.mode == x:
                    stop = True
                    break
            for s in () if stop else succ(b):
                if id(s) not in seen:
                    seen.add(id(s))
                    todo.append(s)
        return False

    def once(self, f, x, node, pre):
        """Is the variable read in only one place of the source?  (That is where the loop gets it.)"""
        if pre and x.startswith(pre):
            x = x[len(pre):]
        else:
            node = f.lower.sig.node
        if x[0] == "$":
            return False
        names = [n for n in ast.walk(node) if isinstance(n, ast.Name)]
        return sum(n.id == x and not isinstance(n.ctx, ast.Store) for n in names) <= 1 and not any(n.id in ("locals", "vars", "eval", "exec", "dir", "globals") for n in names) and \
            not any(isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)) and n is not node for n in ast.walk(node))

    # ---- the new loop
    def block(self, f, name, cold=False, ins=(), term=None):
        self.count += 1
        b = Block(f"{name}$u{self.count}", list(ins), term, cold)
        f.blocks.append(b)
        return b

    def copies(self, f, blocks):
        """Copies of these blocks, for the way out: [(block, ins, term)] -> {id of a block: its copy}"""
        self.count += 1
        m = {id(b): Block(f"{b.name}$a{self.count}", [], None, True, b.caught, b.catches, b.rare) for b, _, _ in blocks}
        for b, ins, term in blocks:
            t = {}
            for i in [*ins, term]:
                j = replace(i, args=stack.rename(i, {**m, **t}), err=m.get(id(i.err), i.err))
                if i.dst is not None:
                    t[i.dst.n] = j.dst = f.temp(i.dst.ty)
                m[id(b)].ins.append(j)
            m[id(b)].term = m[id(b)].ins.pop()
        f.blocks += m.values()
        return m

    def const(self, ty, v):
        k = self.table.setdefault(("const", ty, v), len(self.table))
        self.names[k] = "const", ty, v
        return k

    def watch(self, f, b, what):
        if WATCH:
            t, u, r = f.temp(OBJ), f.temp(OBJ), f.temp(OBJ)
            b.ins += [Instr("konst", [], t, self.const("watch", WATCH)), Instr("konst", [], u, self.const("str", what)),
                      Instr("vrt", [t, u], r, "call", f.fault), Instr("release", [r])]
            if not any(x is f.fault for x in f.blocks):
                f.blocks.append(f.fault)

    def drop(self, f, b, x, line=0):
        t = f.temp(f.locals[x])
        b.ins += [Instr("load", [], t, x, line=line), Instr("store", [null(t.ty)], mode=x, line=line), Instr("release", [t], line=line)]

    def build(self, f, new, put, out, nb, pb, top, G, Gh, enter, way, M, H, D, end, C, Ch, exits, alias, slots, take, need, undo, first, ours, late):
        line, n = new.line, self.count
        # ---- the copy of what is written: both loops and what is between them, or the call
        if undo:
            b0, ins0, term0, _ = undo[4]
            before = M[:next(k for k, b in enumerate(M) if b is b0) + 1]
            old = [(b, ins0, term0) if b is b0 else (b, b.ins, b.term) for b in [*G, *before]]
            copied = undo[5]["copies"]
            f.makes[:] = [tuple(copied.get(id(x), x) if isinstance(x, Instr) else x for x in m) for m in f.makes]
        else:
            old = [(b, b.ins, b.term) for b in [*G, *M, *C]]
        twin = self.copies(f, old)
        numbers = self.numbers(f, [*Gh, *M, *Ch], need[id(top)] | need[id(end)] | set().union(*(need[id(a)] for _, a in exits)))
        away = {id(i) for _, ins in late for i in ins}
        for b in M:
            b.ins = [i for i in b.ins if id(i) not in away]
        # ---- leave to it whatever is not as usual
        W = stores([*Gh, *M, *Ch, H])
        owned = set()
        for b in f.blocks:
            held = {i.dst.n: i.mode for i in b.ins if i.op == "load"}
            owned |= {held[a.n] for i in b.ins if i.op == "release" for a in values(i) if a.n in held}
        inlined = {x for x, t in f.locals.items() if undo and x.startswith(undo[5]["pre"]) and is_ref(t)}
        refs = {x for x in W if is_ref(f.locals.get(x, INT))}
        keep = sorted(x for x in W & need[id(top)] if x not in inlined and x in f.locals)
        mine = [x for x in refs & owned if x not in inlined]
        strange = sorted(x for x in mine if x not in numbers and not self.quiet(f.locals[x]))
        item = f"$z_item{n}"
        again, ready = self.block(f, "again", True), self.block(f, "ready")
        size = new.args[1]
        if isinstance(size, Temp):
            f.locals[f"$z_size{n}"] = INT
            nb.ins.insert(next(k for k, i in enumerate(nb.ins) if i is new), Instr("store", [size], mode=f"$z_size{n}", line=line))
            size = f.temp(INT)
            again.ins.append(Instr("load", [], size, f"$z_size{n}", line=line))
        t = f.temp(new.dst.ty)
        again.ins += [replace(new, args=[new.args[0], size], dst=t), Instr("store", [t], mode=out, line=line)]
        if len(first) > 1:
            again.ins.append(Instr("lsetlen", [t, size], line=line))
        again.term = Instr("br", [twin[id(top)]], line=line)
        gone = [new, *first]
        nb.ins = [i for i in nb.ins if not any(i is j for j in gone)]
        # ---- in front: is everything as usual?
        s = f.temp(BOOL)
        ready.ins.append(Instr("rt", [], s, "stale", line=line))
        none = f.temp(OBJ)
        if strange:
            ready.ins.append(Instr("konst", [], none, self.const("NoneType", None), line=line))
        for x in strange:                            # what a variable still holds would go away earlier than it should
            v, o, a, b, c, d, e = f.temp(f.locals[x]), f.temp(OBJ), *(f.temp(BOOL) for _ in range(5))
            ready.ins += [Instr("load", [], v, x, line=line), Instr("isnull", [v], a, line=line), Instr("copy", [v], o, line=line), Instr("same", [o, none], b, line=line),
                          Instr("bor", [a, b], c, line=line), Instr("bnot", [c], d, line=line), Instr("bor", [s, d], e, line=line)]
            s = e
        for x, _ in late:
            if x not in W and not self.quiet(f.locals[x]):
                v, a, b = f.temp(f.locals[x]), f.temp(BOOL), f.temp(BOOL)
                ready.ins += [Instr("load", [], v, x, line=line), Instr("sole", [v], a, line=line), Instr("bor", [s, a], b, line=line)]
                s = b
        go = self.block(f, "go")
        ready.term = Instr("cbr", [s, again, go], line=line)
        go.ins += [Instr("store", [null(f.locals[x])], mode=x, line=line) for x in sorted(inlined)]
        saved = {}
        here = go
        for x in keep:
            y = saved[x] = f"$z_save{n}_{x}"
            ty = f.locals[y] = f.locals[x]
            v = f.temp(ty)
            here.ins += [Instr("load", [], v, x, line=line), Instr("store", [v], mode=y, line=line)]
            if is_ref(ty):
                z = f.temp(BOOL)
                here.ins.append(Instr("isnull", [v], z, line=line))
                more, on = self.block(f, "hold"), self.block(f, "go")
                here.term = Instr("cbr", [z, on, more], line=line)
                w = f.temp(ty)
                more.ins += [Instr("load", [], w, x, line=line), Instr("retain", [w], line=line)]
                more.term = Instr("br", [on], line=line)
                here = on
        here.ins += [Instr("store", [null(f.locals[x])], mode=x, line=line) for x in numbers]
        here.term = Instr("br", [M[0]], line=line)
        # ---- the way out
        bail = self.block(f, "bail", True)
        bail.ins.append(Instr("rt", [], None, "exc_clear", line=line))
        self.watch(f, bail, "bail")
        # ---- the item: in one variable, or the parts of a tuple
        parts = self.parts(f, Gh, Ch, put, take, item)
        made = parts or [(item, put.args[2].ty)]
        for x, ty in made:
            f.locals[x] = ty
            if is_ref(ty):
                here.ins.append(Instr("store", [null(ty)], mode=x, line=line))
                self.drop(f, bail, x, line)
        for x in sorted((refs & owned) | (inlined & owned)):
            self.drop(f, bail, x, line)
        for x, y in saved.items():
            v = f.temp(f.locals[y])
            bail.ins += [Instr("load", [], v, y, line=line), Instr("store", [v], mode=x, line=line)]
        bail.term = Instr("br", [again], line=line)

        def leave(target, items):
            """The new loop ends"""
            b = self.block(f, "end")
            self.watch(f, b, "read")
            for x, ty in made if items else ():
                if is_ref(ty):
                    self.drop(f, b, x, line)
            for x in [*numbers, *(y for y in saved.values() if is_ref(f.locals[y])), *(x for x, _ in late)]:
                self.drop(f, b, x, line)
            b.term = Instr("br", [target], line=line)
            return b
        # ---- the ways between the blocks
        for b in enter:
            b.term = replace(b.term, args=[ready if a is top else a for a in b.term.args])
        for b in [*Gh, *M, *Ch]:
            for i in b.ins:
                if i.err is not None:
                    i.err = bail
            b.catches = False
            on = usual(b) if any(b is x for x in M) else succ(b)
            b.term = replace(b.term, args=[bail if isinstance(a, Block) and (off(a) or not any(a is x for x in on)) else a for a in b.term.args])
            if b.term.op == "cbr" and (full := [a for a in b.term.args[1:] if grows(a) and any(id(i) in ours for i in a.ins)]):
                b.term = Instr("br", [next(a for a in b.term.args[1:] if a is not full[0])], line=b.term.line)
        way[0].term = replace(way[0].term, args=[leave(end, False) if a is way[1] else a for a in way[0].term.args])
        M[-1].term = replace(M[-1].term, args=[top if a is H else a for a in M[-1].term.args])
        # the item goes to the other loop
        for b in Gh:                                 # (nothing is left of the list but the `lset`)
            b.ins = [i for i in b.ins if not (id(i) in ours and i.op == "lsetlen")]
        value, put.args = put.args[2], [put.args[2]]
        for b in Gh:
            self.tidy(b)
        k = next(k for k, i in enumerate(pb.ins) if i is put)
        rest = self.split(f, pb, k + 1, n)
        pb.ins.pop()
        if not parts:
            pb.ins.append(Instr("store", [value], mode=item, line=line))
        pb.term = Instr("br", [D], line=line)
        join = self.block(f, "read")
        for x, ty in made:
            if is_ref(ty):
                self.drop(f, join, x, line)
        join.term = Instr("br", [rest], line=line)
        ends = {}
        for b in Ch:
            args = []
            for a in b.term.args:
                if a is H:
                    a = join
                elif any(b is x and a is y for x, y in exits):
                    if id(a) not in ends:
                        ends[id(a)] = leave(a, True)
                    a = ends[id(a)]
                args.append(a)
            b.term = replace(b.term, args=args)
        for b in Ch:
            for i in b.ins:
                if i is take and not parts:
                    i.op, i.args, i.mode = "load", [], item
        # what is left of the list
        for b in M:
            b.ins = [i for i in b.ins if not (i.op == "retain" and self.holds(b, i.args[0], alias))]
        for b in [*Gh, rest, *Ch]:
            self.tidy(b)
        self.patch(f, alias)
        for l in f.loops:                            # (passes.version_loops: the loop is larger now)
            if l.head is top:
                l.pre = M[-1]
                l.blocks = [b for b in f.blocks if id(b) in {id(x) for x in [*l.blocks, *Ch, join, rest]} and not off(b) and b not in ()]
            elif any(id(b) in {id(x) for x in Gh} for b in l.blocks):
                l.blocks = []
        f.loops = [l for l in f.loops if l.blocks]
        prune(f)
        if any(id(i) in ours for b in f.blocks for i in b.ins):
            raise AssertionError(f"fuse: {f.name} still uses the list")
        self.looks.pop(id(f), None)

    def numbers(self, f, blocks, need):
        """Places for temporaries that hold a number or None in the new loop, but in the copy perhaps something else: the new loop gets its own, for bare.py"""
        defs, sure, new = {i.dst.n: i for b in blocks for i in b.ins if i.dst is not None}, {}, {}
        some = set()

        def known(v):
            while isinstance(v, Temp) and v.ty != MAYBE and (i := defs.get(v.n)) and i.op == "copy":
                v = i.args[0]
            return v.ty == MAYBE or isinstance(v, Const) and v.v is None or isinstance(v, Temp) and (i := defs.get(v.n)) is not None and i.op == "konst" and self.names[i.mode] == ("const", "NoneType", None)
        for b in blocks:
            for i in b.ins:
                if i.op == "store" and i.mode[0] == "$" and f.locals.get(i.mode) in (OBJ, ANY, MAYBE):
                    sure[i.mode] = sure.get(i.mode, True) and known(i.args[0])
                    some |= {i.mode} if isinstance(i.args[0], Temp) else set()
        for x in sorted(x for x, s in sure.items() if s and x in some and x not in need):
            new[x] = f"$z_own{self.count}_{x}"
            f.locals[new[x]] = f.locals[x]
        for b in blocks if new else ():
            for i in b.ins:
                if i.op in ("load", "store"):
                    i.mode = new.get(i.mode, i.mode)
        # those that only carry a value from one block to another have no reference of their own
        owned = {held[a.n] for b in f.blocks for held in [{i.dst.n: i.mode for i in b.ins if i.op == "load"}] for i in b.ins if i.op == "release" for a in values(i) if a.n in held}
        return [y for x, y in new.items() if x in owned or y in owned]

    def parts(self, f, Gh, Ch, put, take, item):
        """If the item is a tuple that is taken apart at once: a variable for each part -> [(variable, type)]"""
        v = put.args[2]
        b = next(b for b in Gh if any(i is put for i in b.ins))
        names, made = set(), None
        while True:
            d = next((i for i in b.ins if i.dst is not None and isinstance(v, Temp) and i.dst.n == v.n), None)
            if d is None:
                return None
            if d.op == "copy":
                v = d.args[0]
            elif d.op == "load":
                sets = [(c, i) for c in Gh for i in c.ins if i.op == "store" and i.mode == d.mode and not (isinstance(i.args[0], Const) and i.args[0].v is None)]
                if len(sets) != 1 or d.mode in names:
                    return None
                names.add(d.mode)
                (b, i), v = sets[0], sets[0][1].args[0]
            elif d.op == "vrt" and d.mode == "tuple":
                made = d
                break
            else:
                return None
        if not all(isinstance(a, Temp) and is_ref(a.ty) for a in made.args) or not made.args:
            return None
        c = next(c for c in Ch if any(i is take for i in c.ins))
        known, items = {take.dst.n}, []
        for i in [*c.ins, c.term]:
            if any(a.n in known for a in values(i)):
                if i.op == "chkty" and i.mode == ("tuple", len(made.args)) and i.args[0].n in known:
                    known.add(i.dst.n)
                elif i.op == "tget" and isinstance(i.args[1], Const):
                    items.append((i, i.args[1].v))
                else:
                    return None
        # the tuple is not made any more
        own = [(f"{item}.{k}", a.ty) for k, a in enumerate(made.args)]
        out = []
        for i in b.ins:
            if i is made:
                for (x, ty), a in zip(own, made.args):
                    out += [Instr("retain", [a], line=i.line), Instr("store", [a], mode=x, line=i.line)]
                i = Instr("copy", [null(i.dst.ty)], i.dst, line=i.line)
            out.append(i)
        b.ins = out
        out = []
        for i in c.ins:
            if i is take or i.op == "chkty" and i.dst.n in known:
                continue
            k = next((k for j, k in items if j is i), None)
            if k is not None:
                x, ty = own[k]
                t = f.temp(ty)
                out.append(Instr("load", [], t, x, line=i.line))
                i = Instr("copy", [t], i.dst, line=i.line)
            out.append(i)
        c.ins = out
        # (what the type of a part says already needs no test)
        types = {i.dst.n: i.args[0].ty for i in c.ins if i.op == "copy" and isinstance(i.args[0], Temp)}
        for i in c.ins:
            if i.op == "chkty" and types.get(i.args[0].n) == i.dst.ty:
                i.op, i.args, i.mode, i.err = "copy", i.args[:1], None, None
        return own

    def split(self, f, b, k, n):
        """b ends before its instruction number k; -> a block with the rest"""
        rest = self.block(f, "rest")
        rest.ins, rest.term, rest.cold, rest.rare = b.ins[k:], b.term, b.cold, b.rare
        b.ins = b.ins[:k]
        made, m, first = {i.dst.n: i.dst for i in b.ins if i.dst is not None}, {}, []
        put = b.ins.pop()
        for i in [*rest.ins, rest.term]:
            for a in values(i):
                if a.n in made and a.n not in m:
                    x = f"$z_x{n}_{a.n}"
                    f.locals[x] = a.ty
                    f.moved = set(getattr(f, "moved", ())) | {x}
                    m[a.n] = f.temp(a.ty)
                    b.ins.append(Instr("store", [a], mode=x, line=i.line))
                    first.append(Instr("load", [], m[a.n], x, line=i.line))
        b.ins.append(put)
        for i in [*rest.ins, rest.term]:
            i.args = stack.rename(i, m)
        rest.ins[:0] = first
        return rest

    def tidy(self, b):
        """Without instructions whose results nobody uses"""
        while True:
            used = {a.n for i in [*b.ins, b.term] for a in values(i)}
            ins = [i for i in b.ins if not (i.op in IDLE and i.err is None and i.dst.n not in used)]
            if len(ins) == len(b.ins):
                return
            b.ins = ins

    def patch(self, f, alias):
        """Python gets None for the list, in blocks where it does the rest of the function"""
        for b in f.blocks:
            for i in list(b.ins):
                if self.rest(b, i) is None or not any(self.holds(b, a, alias) for a in values(i)):
                    continue
                args, new = [], []
                for a in i.args:
                    if isinstance(a, Temp) and self.holds(b, a, alias):
                        z, no, o, s = f.temp(BOOL), f.temp(OBJ), f.temp(OBJ), f.temp(OBJ)
                        new += [Instr("isnull", [a], z, line=i.line), Instr("konst", [], no, self.const("NoneType", None), line=i.line),
                                Instr("copy", [a], o, line=i.line), Instr("select", [z, no, o], s, line=i.line)]
                        a = s
                    args.append(a)
                i.args = args
                k = next(k for k, j in enumerate(b.ins) if j is i)
                b.ins[k:k] = new


def fuse(funcs, table, classes, exact):
    """-> the loops that became one (Use), [(function, line, why not)] for other lists"""
    p = Fuse(funcs, table, classes, exact)
    if ON:
        for n in list(funcs):
            p.function(funcs[n])
    return p.done, p.why
