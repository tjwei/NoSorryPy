"""The last one who uses an object hands its reference on.

    nxt = c.next             Python counts each of these objects up and down, eight times in a round, and in the end every count is as before.
    c.next = prev            But `prev` is not read again before it gets another value: what it holds can go to `c.next` as it is, and `prev` is empty.  The same goes for `c`
    prev = c                 and `nxt`.  And the slot `c.next` gives its reference to `nxt`, because it is written right after that.
    c = nxt

`moves`: y = x, and x is not read any more: no `retain` for y, and x becomes null, so that its `release` has nothing to do.
`takes`: y = o.f, and then o.f = z: no `retain` for y, and no `release` of what the slot had.
`checks`: what was not None a moment ago is not None; so there is no way out between the two halves of a `take`.

Theorem (theorems/library/hand.lean): each count stays what it has to be, the number of those who hold the object.

An object may go away earlier this way: when the last who has it gives it up, and not only when x gets something else.  So this is done only for objects where nobody can notice
(Stack.quiet), and only if nobody uses an address that x has kept alive (`calm`)."""
import os

from .borrow import CALM, CHECK, SAME
from .empty import gives, null, sweep
from .ir import Block, Const, Instr, Temp, is_ref

ON = os.environ.get("FASTPY_HAND") != "off"
STILL = CALM | {"load", "store", "retain", "fset", "br", "cbr"}          # run no other code and let go of nothing


def temps(i):
    return [a for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)]


def checks(f):
    """-> how many tests of something that was tested before went away"""
    n = 0
    for b in f.blocks:
        made, version, sure, out = {}, {}, set(), []

        def root(a):
            while isinstance(a, Temp) and (i := made.get(a.n)) is not None and i[0].op in SAME:
                a = i[0].args[0]
            i = made.get(a.n) if isinstance(a, Temp) else None
            return None if i is None else ("v", i[0].mode, i[1]) if i[0].op == "load" else ("k", i[0].mode) if i[0].op == "konst" else ("t", a.n)
        for i in b.ins:
            if i.op == "store":
                version[i.mode] = version.get(i.mode, 0) + 1
            elif i.dst is not None:
                made[i.dst.n] = i, version.get(i.mode, 0) if i.op == "load" else 0
            elif i.op == "raiseif" and isinstance(i.args[0], Temp) and (t := made.get(i.args[0].n)) is not None and t[0].op in ("same", "isnull"):
                key = (t[0].op, *map(root, t[0].args))
                if None not in key:
                    if key in sure:
                        n += 1
                        continue
                    sure.add(key)
            out.append(i)
        b.ins = out
    return n


class Hand:
    def __init__(self, f, quiet, borrowed):
        self.f, self.quiet = f, quiet
        types, params = {**f.locals, **dict(f.params)}, {x for x, _ in f.params}
        self.only, owned, stored = set(), {}, set()
        for b in f.blocks:
            where, uses = {}, {}
            for i in [*b.ins, b.term]:
                for a in temps(i):
                    uses.setdefault(a.n, []).append(i)
                if i.op == "load" and is_ref(i.dst.ty):
                    where[i.dst.n] = i
                elif i.op == "store":
                    stored.add(i.mode)
            for n, i in where.items():
                gone = [j for j in uses.get(n, ()) if j.op == "release"]
                if gone:
                    owned[i.mode] = owned.get(i.mode, True) and all(j.mode is None for j in gone)
                if len(gone) == len(uses.get(n, ())):
                    self.only.add(id(i))
        for x in borrowed:                           # (borrow.py: it has a reference on rare ways only)
            owned.pop(x, None)
        self.names = {x for x, plain in owned.items() if plain and x not in params and x in f.locals and quiet(types[x])}
        self.loose = {x for x, t in types.items() if is_ref(t) and x not in owned and (x not in params or x in stored)}       # variables with an address that somebody else keeps

    def before(self, b, at):
        """The variables that are read later, before each instruction of b and at its end"""
        out, at = [None] * (len(b.ins) + 1), set(at)
        out[-1] = frozenset(at)
        for k in range(len(b.ins) - 1, -1, -1):
            i = b.ins[k]
            if i.op == "store":
                at.discard(i.mode)
            elif i.op == "load" and id(i) not in self.only:
                at.add(i.mode)
            if i.err is not None:
                at |= self.into.get(id(i.err), frozenset())
            out[k] = frozenset(at)
        return out

    def lives(self):
        succ = {id(b): [*(a for a in b.term.args if isinstance(a, Block)), *([b.term.err] if b.term.err is not None else [])] for b in self.f.blocks}
        self.into, more = {id(b): frozenset() for b in self.f.blocks}, True
        self.end = lambda b: frozenset().union(*(self.into[id(a)] for a in succ[id(b)]))
        while more:
            more = False
            for b in reversed(self.f.blocks):
                x = self.before(b, self.end(b))[0]
                if x != self.into[id(b)]:
                    self.into[id(b)], more = x, True

    def moves(self):
        n = 0
        if not self.names:
            return 0
        self.lives()
        for b in self.f.blocks:
            if b.cold or not any(i.op == "retain" for i in b.ins):
                continue
            live, out, made, gone = self.before(b, self.end(b)), [], {}, set()
            for k, i in enumerate(b.ins):
                if i.op == "store":
                    for m in [m for m, j in made.items() if j.mode == i.mode]:
                        del made[m]
                elif i.op == "load" and i.mode in self.names:
                    made[i.dst.n] = i
                elif i.op == "retain" and i.mode is None and isinstance(i.args[0], Temp) and (j := made.get(i.args[0].n)) is not None and j.mode not in gone \
                        and j.mode not in live[k + 1] and not live[k + 1] & self.loose and self.calm(b, k):
                    out.append(Instr("store", [Const(None, j.dst.ty)], None, j.mode, line=i.line))
                    for m in [m for m, l in made.items() if l.mode == j.mode]:
                        del made[m]
                    n += 1
                    continue
                out.append(i)
            b.ins = out
        return n

    def calm(self, b, k):
        """Is no address that was found before b.ins[k] used after something was let go of?"""
        old, free = {i.dst.n for i in b.ins[:k] if i.dst is not None and is_ref(i.dst.ty) and i.op != "konst"}, False
        for i in [*b.ins[k + 1:], b.term]:
            if free and any(a.n in old for a in temps(i)):
                return False
            free = free or i.op not in STILL
        return True

    def takes(self):
        n = 0
        for b in self.f.blocks:
            if b.cold:
                continue
            at = 0
            while at < len(b.ins):
                i = b.ins[at]
                if i.op == "fset" and is_ref(i.args[1].ty) and self.take(b, at):
                    n += 1
                    at = 0
                at += 1
        return n

    def take(self, b, at):
        """b.ins[at] writes a slot; was what it had read into a variable just before, and is it let go of now?"""
        ins, s = b.ins, b.ins[at]
        made, version, now = {}, {}, {}
        for k, i in enumerate(ins[:at]):
            if i.op == "store":
                version[i.mode] = version.get(i.mode, 0) + 1
            elif i.dst is not None:
                made[i.dst.n] = i
                if i.op == "load":
                    now[i.dst.n] = version.get(i.mode, 0)

        def root(a):
            while isinstance(a, Temp) and (i := made.get(a.n)) is not None and i.op in SAME:
                a = i.args[0]
            i = made.get(a.n) if isinstance(a, Temp) else None
            return None if i is None else (i.mode, now[a.n]) if i.op == "load" else a.n
        o = root(s.args[0])
        slot = {i.dst.n for i in made.values() if i.op == "fget" and i.mode == s.mode and is_ref(i.dst.ty) and o is not None and root(i.args[0]) == o}
        drop = next((k for k in range(at + 1, len(ins)) if ins[k].op not in STILL or ins[k].op == "fset"), None)
        if drop is None or ins[drop].op != "release" or ins[drop].mode is not None or getattr(ins[drop].args[0], "n", None) not in slot or not self.quiet(ins[drop].args[0].ty):
            return False
        first = next((k for k in range(at - 1, -1, -1) if ins[k].op not in STILL or ins[k].err is not None or ins[k].op == "fset"), -1)
        up = next((k for k in range(at - 1, first, -1) if ins[k].op == "retain" and ins[k].mode is None and getattr(ins[k].args[0], "n", None) in slot), None)
        if up is None or any(ins[k].err is not None for k in range(up, drop)):
            return False
        del ins[drop], ins[up]
        return True


def hand(funcs, table, classes, borrowed):
    """borrowed: {function: its variables without references}  -> how many references are handed on instead of counted"""
    if not ON or CHECK:                              # (CHECK: a borrowed variable keeps the reference it does not need, and that one must not move)
        return 0
    from .stack import Stack
    quiet, n = Stack(funcs, table, classes).quiet, 0
    for name, f in funcs.items():
        if f.entry or not f.blocks or name.endswith("$body") or not any(i.op == "retain" for b in f.blocks for i in b.ins):
            continue
        known = {x for x, _ in f.params} | f.locals.keys()
        if any(i.op in ("frame", "faddr", "gencall", "cells") or i.op not in ("load", "store") and type(i.mode) is str and i.mode in known for b in f.blocks for i in b.ins):
            continue
        checks(f)
        for _ in range(4):                           # (a variable that was emptied makes room for the next one)
            h = Hand(f, quiet, borrowed.get(name, ()))
            k = h.moves()
            if k:
                sweep(f)
            k += h.takes()
            n += k
            if not k:
                break
    return n
