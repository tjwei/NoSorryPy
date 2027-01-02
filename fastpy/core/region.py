"""What a part of a program has made for itself goes at once, instead of one by one.

`total += check(make(d))` makes a tree, looks at it and is done with it.  Python then goes through the tree and gives back one object after the other.  But between the moment
when the tree is begun and the one when the variable is empty, only objects are used that were made in between, so nothing else can hold one of them, and nothing that was
there before has changed.  So it is enough to remember how far the memory was used, and to go back to there.  That this is right is library/region.lean; without its certificate
this file is not used.

It works on functions whose objects are in memory of their own (`$o`, free.py), where new ones always lie behind all others, or in places that have become free since the
mark (rt_own.c, n_o_mark).  For each `o_drop` of something that can hold other objects it looks for a *part*: it begins with the instruction that makes the object, ends with
the drop, and
  way      whoever enters it comes in at the beginning, and whoever is in it gets to the end (or fails: then all memory of the call goes);
  own      each object that is used in it was made in it, or is one that is never counted (None, a fixed string).  If not, it begins earlier, where that one is made;
  over     afterwards nobody uses a variable or a value from it any more."""
import os

from . import empty
from .ir import ENT, Block, Const, Instr, OBJ, Temp, head, is_ref as counted

ON = os.environ.get("FASTPY_REGION") != "off"
MAKES = {"o_new", "o_tuple", "o_list_new", "o_dict_new", "o_set_new"}
REFUSED = {"place", "vacant", "fresh", "par", "parout", "frame", "faddr", "cells", "gencall", "bset"}      # objects on the stack, and what reaches beyond the function


def is_ref(t):
    """Does a value of this type lead to an object?  (ENT, rec: the place of an item in a dict)"""
    return counted(t) or t == ENT or head(t) == "rec"


def temps(i):
    return [a for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)]


def deep(t, classes, seen=()):
    """Can an object of this type hold others, which have to be given back with it?"""
    if t in seen:
        return True
    if isinstance(t, tuple) and t[0] == "opt":
        return deep(t[1], classes, seen)
    if isinstance(t, tuple) and t[0] == "obj" and t[1] in classes:
        return any(is_ref(u) for x in classes[t[1]].below() for c in x.mro() for _, u in c.fields.values())
    return isinstance(t, tuple) and any(is_ref(x) for x in t[1:])


class Parts:
    def __init__(self, f, classes, makers):
        self.f, self.classes, self.makers = f, classes, makers
        self.pred, todo, seen = {}, [f.blocks[0]], {id(f.blocks[0])}
        self.order = []
        while todo:
            b = todo.pop()
            self.order.append(b)
            for a in self.succ(b):
                self.pred.setdefault(id(a), []).append(b)
                if id(a) not in seen:
                    seen.add(id(a))
                    todo.append(a)
        self.at, self.uses, self.fixed = {}, {}, set()
        for b in self.order:
            for k, i in enumerate([*b.ins, b.term]):
                if i.dst is not None:
                    self.at[i.dst.n] = (b, k, i)
                    if i.op == "konst" or i.op == "copy" and temps(i) and temps(i)[0].n in self.fixed:
                        self.fixed.add(i.dst.n)
                for a in temps(i):
                    self.uses.setdefault(a.n, []).append((b, k))
        self.live, self.empties = self.lives(), nothing(f)

    def succ(self, b):
        return [a for a in b.term.args if isinstance(a, Block)]

    def lives(self):
        """{block: variables that are read after its beginning before they are set}"""
        live, more = {id(b): set() for b in self.order}, True
        while more:
            more = False
            for b in reversed(self.order):
                x = set().union(*(live[id(a)] for a in self.succ(b)))
                x = self.before(b, len(b.ins), 0, x)
                if x != live[id(b)]:
                    live[id(b)], more = x, True
        return live

    def before(self, b, end, start, x):
        x = set(x)
        for i in reversed(b.ins[start:end]):
            if i.op == "store":
                x.discard(i.mode)
            elif i.op == "load":
                x.add(i.mode)
            elif i.mode in self.f.locals:            # (another use of a variable: it stays)
                x.add(i.mode)
        return x

    def part(self, b, s, ends):
        """All that lies between instruction s of b and the ends {id of a block: (block, number)}: [(block, from, to)], or None (way)"""
        if id(b) in ends and s < ends[id(b)][1]:
            return [(b, s, ends[id(b)][1])] if len(ends) == 1 else None
        out, todo, seen = [(b, s, len(b.ins))], self.succ(b), set()
        while todo:
            a = todo.pop()
            if a is b:
                return None
            if id(a) in seen:
                continue
            seen.add(id(a))
            if id(a) in ends:
                out.append((a, 0, ends[id(a)][1]))
                continue
            if a.term.op in ("ret", "reterr"):
                return None
            out.append((a, 0, len(a.ins)))
            todo += self.succ(a)
        if not seen.issuperset(ends):
            return None
        inside = {id(b), *seen}
        for a in self.order:
            if id(a) in seen and not all(id(p) in inside and id(p) not in ends for p in self.pred[id(a)]):
                return None
        return out

    def first(self, b, s):
        """The variables that surely hold nothing before instruction s of b"""
        now, refs = set(self.empties.get(id(b), ())), {x for x, t in self.f.locals.items() if is_ref(t)}
        for i in b.ins[:s]:
            after(i, now, refs)
        return {x for x in now if type(x) is str}

    def foreign(self, part, b):
        """-> None: all that is used was made in the part; or a place (block, number) where something else was made; or False (own)"""
        where = {id(a): (x, y) for a, x, y in part}
        in_ = lambda a, k: id(a) in where and where[id(a)][0] <= k < where[id(a)][1]
        # {block: variables that were surely set in the part before it, or held nothing when it began}
        order = [a for a, _, _ in part]
        every = {i.mode for a, x, y in part for i in a.ins[x:y] if i.op == "store"}
        every |= (first := self.first(b, part[0][1]))
        have = {id(a): first if a is b else set(every) for a in order}
        out = {id(a): have[id(a)] | {i.mode for i in a.ins[x:y] if i.op == "store"} for a, x, y in part}
        more = True
        while more:
            more = False
            for a, x, y in part:
                if a is not b:
                    h = set.intersection(*(out[id(p)] for p in self.pred[id(a)]))
                    o = h | {i.mode for i in a.ins[x:y] if i.op == "store"}
                    if (h, o) != (have[id(a)], out[id(a)]):
                        have[id(a)], out[id(a)], more = h, o, True
        for a, x, y in part:
            now = set(have[id(a)])
            for k in range(x, y):
                i = a.ins[k]
                if i.op in REFUSED or i.op == "release" or i.op == "rt" and i.mode[:3] in ("gil", "par"):
                    return False
                for t in temps(i):
                    if is_ref(t.ty) and t.n not in self.fixed:
                        d, n, _ = self.at[t.n]
                        if not in_(d, n):
                            return d, n
                if i.op == "load" and is_ref(i.dst.ty) and i.mode not in now:
                    s = [(c, n) for c in self.order for n, j in enumerate(c.ins) if j.op == "store" and j.mode == i.mode and not null(j.args[0])]
                    return s[0] if len(s) == 1 else False
                if i.op == "store":
                    now.add(i.mode)
                elif i.op != "load" and i.mode in self.f.locals and i.op != "call" and is_ref(self.f.locals[i.mode]):
                    return False
            if y == len(a.ins):                      # (the jump at the end: only looks at numbers)
                if any(is_ref(t.ty) for t in temps(a.term)):
                    return False
        return None

    def over(self, part, e, k):
        where = {id(a): (x, y) for a, x, y in part}
        none, later = self.first(e, k), self.before(e, len(e.ins), k + 1, set().union(*(self.live[id(a)] for a in self.succ(e))))
        for a, x, y in part:
            for i in a.ins[x:y]:
                if i.op == "store" and is_ref(self.f.locals.get(i.mode, OBJ)) and i.mode in later and i.mode not in none:
                    return False
                if i.dst is not None and is_ref(i.dst.ty) and i.dst.n not in self.fixed:
                    for b, n in self.uses.get(i.dst.n, ()):
                        if not (id(b) in where and where[id(b)][0] <= n < where[id(b)][1] + (b is e or id(b) in self.ends)):
                            return False
        return True

    def made(self, t):
        """Where the object of this temporary comes from: (block, number), or None"""
        for _ in range(20):
            if t.n not in self.at:
                return None
            b, k, i = self.at[t.n]
            if i.op == "copy" and temps(i):
                t = temps(i)[0]
            elif i.op == "load":
                s = [(c, n, j) for c in self.order for n, j in enumerate(c.ins) if j.op == "store" and j.mode == i.mode and not null(j.args[0])]
                near = [x for x in s if x[0] is b and x[1] < k]
                s = near[-1:] or s
                if len(s) != 1 or not temps(s[0][2]):
                    return None
                t = temps(s[0][2])[0]
            else:
                return b, k
        return None

    def find(self, ends, at):
        """The part that begins at `at` or earlier and ends with these drops, or None"""
        for _ in range(20):
            if at is None:
                return None
            b, s = at
            part = self.part(b, s, ends)
            if part is None:
                return None
            f = self.foreign(part, b)
            if f is None:
                break
            if f is False:
                return None
            at = self.made(self.at_ins(f)) if self.at_ins(f) else None
            if at == (b, s):
                return None
        else:
            return None
        if not any(i.op == "call" and i.mode in self.makers or i.op == "rt" and i.mode in MAKES and len(part) > 1 for a, x, y in part for i in a.ins[x:y]):
            return None
        return (b, s, part) if all(self.over(part, e, k) for e, k in ends.values()) else None

    def at_ins(self, f):
        i = f[0].ins[f[1]]
        return i.dst if i.op != "store" else temps(i)[0] if temps(i) else None


def null(a):
    return not isinstance(a, Temp)


def makers(funcs):
    """The functions that make objects, or call one that does"""
    out, n = {x for x, f in funcs.items() if any(i.op == "rt" and i.mode in MAKES for b in f.blocks for i in b.ins)}, 0
    while len(out) != n:
        n = len(out)
        out |= {x for x, f in funcs.items() if any(i.op == "call" and i.mode in out for b in f.blocks for i in b.ins)}
    return out


def inside(a, b):
    """Parts are sets of (block, number): one in the other, or nothing in common"""
    return a <= b or b <= a or not a & b


def give_back(f, classes, makes):
    """-> how many parts of f give back their memory at once"""
    if not ON:
        return 0
    empty.sweep(f, unused=True)
    p, found = Parts(f, classes, makes), []
    drops = {}                                       # {where an object is made: where it is given up}
    for b in p.order:
        for k, i in enumerate(b.ins):
            if i.op == "rt" and i.mode == "o_drop" and isinstance(i.args[0], Temp) and deep(i.args[0].ty, classes) and (at := p.made(i.args[0])):
                drops.setdefault((id(at[0]), at[1]), (at, []))[1].append((b, k))
    for at, all_ in drops.values():
        for some in ([all_] if len(all_) == 1 else [all_, *([x] for x in all_)]):       # all together (one in each branch), or one of them
            p.ends = ends = {id(b): (b, k) for b, k in some}
            if len(ends) == len(some) and (x := p.find(ends, at)):
                points = {(id(a), n) for a, s, e in x[2] for n in range(s, e)} | {(id(b), k) for b, k in some}
                if all(inside(points, q) for *_, q in found):
                    found.append((x[0], x[1], some, points))
                    break
    marks, backs = {}, {}
    for b, s, ends, points in found:
        marks[id(b), s] = marks.get((id(b), s), 0) + 1
        backs |= {(id(e), k): True for e, k in ends}
    if found:
        for b in p.order:
            out = []
            for k, i in enumerate(b.ins):
                out += [Instr("rt", [], None, "o_mark", f.blocks[-1], i.line) for _ in range(marks.get((id(b), k), 0))]
                out.append(Instr("rt", [], None, "o_back", None, i.line) if (id(b), k) in backs else i)
            b.ins = out
    return len(found)


def nothing(f):
    """{id of a block: the variables that surely hold nothing at its beginning}; only blocks that can be reached are in it"""
    refs = {x for x, t in f.locals.items() if is_ref(t)}
    known, todo = {id(f.blocks[0]): frozenset()}, [f.blocks[0]]

    def into(b, now):
        now, old = {x for x in now if type(x) is str}, known.get(id(b))
        new = frozenset(now) if old is None else old & now
        if new != old:
            known[id(b)] = new
            todo.append(b)
    while todo:
        b = todo.pop()
        now = set(known[id(b)])
        for i in b.ins:
            if i.err is not None:                    # (the state before it: what it stores, it stores when it has not failed)
                into(i.err, now)
            after(i, now, refs)
        for a in b.term.args:
            if isinstance(a, Block):
                into(a, now)
    return known


def after(i, now, refs):
    """Changes `now`, the variables that hold nothing (and the numbers of temporaries that are null), to what it is after the instruction i"""
    nil = bool(i.args) and i.op in ("store", "copy") and (null(i.args[0]) or i.args[0].n in now)
    if i.op == "store" and i.mode in refs:
        (now.add if nil else now.discard)(i.mode)
    elif i.dst is not None and (i.op == "load" and i.mode in now or i.op == "copy" and nil and is_ref(i.dst.ty)):
        now.add(i.dst.n)
    elif i.op not in ("load", "store", "call") and type(i.mode) is str and i.mode in refs:
        now.discard(i.mode)


class Early:
    """`g = make(d)` in a loop: Python gives the old object up when the variable gets the next one, and by then that has been made already, so that none of the two has the memory
    for itself.  But nobody can tell if an object goes as soon as the variable is not read any more: a function that is thread safe has none with a __del__ (threads.own_type)."""

    def __init__(self, f, classes):
        self.f = f
        self.types = {**f.locals, **dict(f.params)}
        self.only, self.owned, self.home, self.cross = set(), {}, {}, set()
        for b in f.blocks:
            where, uses = {}, {}
            for i in [*b.ins, b.term]:
                for a in temps(i):
                    uses.setdefault(a.n, []).append(i)
                    if self.home.get(a.n) is not b:
                        self.cross.add(a.n)
                if i.dst is not None:
                    self.home[i.dst.n] = b
                if i.op == "load" and is_ref(i.dst.ty):
                    where[i.dst.n] = i
            for n, i in where.items():
                gone = [j for j in uses.get(n, ()) if j.op == "release"]
                if gone:
                    self.owned[i.mode] = self.owned.get(i.mode, True) and all(j.mode is None for j in gone)
                    if len(gone) == len(uses[n]):
                        self.only.add(id(i))
        null_first = {i.mode for i in f.blocks[0].ins if i.op == "store" and null(i.args[0])}
        params, moved, stored = {x for x, _ in f.params}, getattr(f, "moved", ()), {i.mode for b in f.blocks for i in b.ins if i.op == "store"}
        self.names = [x for x, plain in self.owned.items() if plain and x in null_first and x not in params and x not in moved and deep(self.types[x], classes)]
        self.loose = {x for x, t in self.types.items() if is_ref(t) and x not in self.owned and (x not in params or x in stored)}       # variables that hold what somebody else holds

    def before(self, b, at):
        out, at = [None] * (len(b.ins) + 1), set(at)
        out[-1] = frozenset(at)
        for k in range(len(b.ins) - 1, -1, -1):
            i = b.ins[k]
            if i.op == "store":
                at.discard(i.mode)
            elif i.op == "load" and id(i) not in self.only:
                at.add(i.mode)
            if i.err is not None:
                at |= self.into.get(id(i.err), set())
            out[k] = frozenset(at)
        return out

    def run(self):
        f, n = self.f, 0
        if not self.names:
            return 0
        succ = lambda b: [a for a in b.term.args if isinstance(a, Block)]
        self.into, more = {id(b): frozenset() for b in f.blocks}, True
        end = lambda b: frozenset().union(*(self.into[id(a)] for a in succ(b)))
        while more:
            more = False
            for b in reversed(f.blocks):
                x = self.before(b, end(b))[0]
                if x != self.into[id(b)]:
                    self.into[id(b)], more = x, True
        pred = {}
        for b in f.blocks:
            for a in succ(b):
                pred.setdefault(id(a), []).append(b)
        ends = {id(b): end(b) for b in f.blocks}
        for b in f.blocks:
            if b.cold or id(b) not in pred and b is not f.blocks[0]:
                continue
            lives, put = self.before(b, ends[id(b)]), {}
            for x in self.names:
                at = self.place(b, x, lives, any(x in ends[id(p)] for p in pred.get(id(b), ())))
                for k in at:
                    put.setdefault(k, []).append(x)
            if put:
                out = []
                for k in range(len(b.ins) + 1):
                    for x in put.get(k, ()):
                        t, line = f.temp(self.types[x]), (b.ins[min(k, len(b.ins) - 1)].line if b.ins else 0)
                        out += [Instr("load", [], t, x, line=line), Instr("store", [Const(None, t.ty)], None, x, line=line), Instr("release", [t], line=line)]
                        n += 1
                    out += b.ins[k:k + 1]
                b.ins = out
        if n:
            empty.sweep(f, unused=True)
        return n

    def place(self, b, x, lives, full):
        """Before which instructions x can give up its object.  full: is there one at the beginning?"""
        out, last = [], 0 if full and x not in lives[0] else None
        for k, i in enumerate([*b.ins, None]):
            if last is not None and x not in lives[k] and self.calm(b, k, lives[k]):
                out.append(k)
                last = None
            if i is not None and i.mode == x and i.op in ("load", "store"):
                last = k if id(i) not in self.only and not (i.op == "store" and null(i.args[0])) else None
        return out

    def calm(self, b, k, live):
        """Is there nothing at this point that may lead to what a variable holds, without a reference of its own?"""
        if live & self.loose:
            return False
        made = {i.dst.n for i in b.ins[:k] if i.dst is not None and is_ref(i.dst.ty)}      # (constants, too: outside of $o they are counted)
        return not made & self.cross and not any(a.n in made for i in [*b.ins[k:], b.term] for a in temps(i))


def early(funcs, names, classes):
    """Objects go as soon as their variable is not used any more, in the functions `names`, which are thread safe.  -> how many places"""
    n = 0
    for f in (funcs[x] for x in names) if ON else ():
        if not f.entry and not f.quiet and f.blocks and not any(i.op in ("frame", "faddr", "gencall", "cells") for b in f.blocks for i in b.ins):
            n += Early(f, classes).run()
    return n
