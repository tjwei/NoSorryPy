"""An object that somebody else holds need not be counted.

    for cell in cells:           each round counts the new cell up and the old one down.  But as long as nobody changes `cells`, the list holds all of them: the variable
        n += v in cell           can do with the bare address.

A variable is *borrowed* when all that it is given comes, step by step, from something that stays: item i of the list in the field f of the object in the variable x ...
These steps are its *chain*.  An object at the end of a chain is there as long as no step changes:

  ("v", x)   the variable x, which has a reference of its own (or is a parameter: the caller has one).  Changed by a `store`, or a `release` of what it holds;
  ("f", c, k)   field number k of some object of the class c or of one that is related to it.  Changed by an `fset` of a reference to such a field;
  "items"    an item of a list, or of a dict.  Changed by whatever puts in or takes out references;

and the last two by code that nobody knows, and by functions that do such things (`changes`).  If a chain was changed, the address may lead nowhere: then nobody may use it before
the variable is set again.  Otherwise the variable keeps its references.  Why that is enough: theorems/library/borrow.lean.

Objects that can go away without anybody noticing (Stack.quiet) may go a little earlier now.  Others may not (`strict`: a __del__, an unknown class): there the chain must not change
as long as the variable has its reference, whether it is used again or not.

What hardly ever happens is left as it was: on the way into such blocks (Python does the rest, a traceback, a class that nobody expected) the variable gets a reference of its own,
or nothing if it is not used there.  From them the function may go on to its end (`last`), where nothing is used any more: on that way the variable gives its reference up.  Or it
goes on as usual: then the reference moves to a second variable, $own_x, which gives it up where x would have done that (else it is null), and x has it as its chain: ("v", x)."""
import heapq
import os

from .exact import CHANGES, QUIET, SILENT
from .ir import SCALAR, Block, Const, Instr, Temp, head, is_ref
from .passes import loops_of

ON = os.environ.get("FASTPY_BORROW") != "off"
CHECK = os.environ.get("FASTPY_CHECK_BORROW")        # a number: one variable of each function is borrowed, but keeps its references, and at each use somebody else must have one, too
ITEMS = "items"
FREE = frozenset()                                   # the chain of what never goes away: null, a constant of the module
CALM = (SILENT | {"aset", "bset", "place", "fresh", "vacant", "number", "peek", "moves", "ticks", "tick", "unset", "lapse"}) - {"store", "gencall"}
SAME = {"copy", "chkty"}                             # gives its first argument
INSIDE = {"lget", "eget", "ekey"}
LOOKING = {"slice", "to_list", "list_find", "list_count", "contains"}       # these run no code for a list of numbers
VIEWS = {"tuple", "named", "concat", "method", "call", "call_kw", "method_kw", "call_star", "print", "print_kw"}       # vrt that leave the references of their arguments alone
TAKES = {"lset": 2, "fset": 1, "eset": 1}            # the argument whose reference is taken over


def on(b):
    return [a for a in b.term.args if isinstance(a, Block)]


def numbers(t):
    return head(t) == "list" and t[1] in SCALAR       # (a list of tuples holds references)


def adds(i, made):
    """Does this `lset` only put in something, so that no reference is lost?  made: the instructions of the block that make its temporaries"""
    l, k = i.args[0], made.get(getattr(i.args[1], "n", None))
    new = made.get(getattr(l, "n", None))
    return k is not None and k.op == "llen" and k.args[0] is l or new is not None and new.op == "rt" and new.mode == "list_new"


class Sums(dict):
    """{function: the steps that it changes, or None: any}; top: the class above all others that a class is related to"""
    def __init__(self, classes):
        self.top = {}
        for n, c in classes.items():
            for x in c.mro():
                self.top[n] = x.name

    def field(self, i):
        t = i.args[0].ty
        return "f", self.top.get(t[1], "") if head(t) == "obj" else "", i.mode


def changed(i, sums, made):
    """The steps that i may change, apart from variables; None: any"""
    o = i.op
    if o in CALM or o in ("store", "release", "br", "cbr", "ret", "reterr", "unreachable"):
        return FREE
    if o == "lset":
        return FREE if numbers(i.args[0].ty) or adds(i, made) else {ITEMS}
    if o == "lsetlen":                               # (what is cut off is given up by a `release`, after its place was looked at: it is no item from here on)
        return FREE if numbers(i.args[0].ty) or getattr(made.get(getattr(i.args[1], "n", None)), "op", None) == "iadd" or adds(Instr("lset", [i.args[0], None]), made) else {ITEMS}
    if o == "eset":
        return FREE if i.args[1].ty in SCALAR else {ITEMS}
    if o == "fset":
        return FREE if i.args[1].ty in SCALAR else {sums.field(i)}
    if o == "call":
        return sums.get(i.mode, None)
    if o == "rt":
        if i.mode in LOOKING:
            return FREE if numbers(i.args[0].ty) else None
        if i.mode == "list_grow":
            return FREE
        if i.mode in CHANGES:
            return FREE if numbers(i.args[0].ty) and i.mode not in ("extend", "set_slice") else {ITEMS} if i.mode in ("pop", "list_insert") else None
        return FREE if i.mode in QUIET else None
    return FREE if o == "vrt" and i.mode in ("tuple", "named") else None


def changes(funcs, quiet, classes):
    out = Sums(classes)
    out.update((n, FREE) for n in funcs)
    again = True
    own, calls = {}, {}
    for n, f in funcs.items():
        s, calls[n] = set(), set()
        for b in f.blocks:
            made = {}
            for i in b.ins:
                if i.dst is not None:
                    made[i.dst.n] = i
                if i.op == "call":
                    calls[n].add(i.mode)
                    continue
                c = None if i.op == "release" and not quiet(i.args[0].ty) else changed(i, out, made)
                s = None if s is None or c is None else s | c
        own[n] = s
    while again:
        again = False
        for n in funcs:
            if out[n] is None:
                continue
            s = own[n]
            for g in calls[n]:
                c = out.get(g)
                s = None if s is None or c is None else s | c
            s = None if s is None else frozenset(s)
            if s != out[n]:
                out[n], again = s, True
    return out


class Borrow:
    def __init__(self, f, sums, quiet, forever=()):
        self.f, self.sums, self.quiet = f, sums, quiet
        self.forever = {i.dst.n for b in f.blocks for i in b.ins if i.op == "konst" and i.mode in forever}        # None, True, False: whether these are counted does not matter
        self.params = {x for x, _ in f.params}
        types = {**f.locals, **dict(f.params)}
        self.refs = {x for x, t in types.items() if is_ref(t)}
        owners, stored = f.owns & self.refs, set()
        for b in f.blocks:
            has = {}
            for i in b.ins:
                if i.op == "load":
                    has[i.dst.n] = i.mode
                elif i.op == "release" and i.args[0].n in has if i.op == "release" and isinstance(i.args[0], Temp) else False:
                    owners.add(has[i.args[0].n])
                elif i.op == "store" and i.mode in self.refs and isinstance(i.args[0], Temp):
                    stored.add(i.mode)
        self.owners = owners | self.params
        self.maybe = owners & stored - self.params
        self.strict = {x for x in self.maybe if not quiet(f.locals[x])}
        if self.maybe:
            self.split()

    def split(self):
        """Which blocks hardly ever run, and which are the end of the function?"""
        f, watch = self.f, {x for x in self.refs if x in self.maybe or x not in self.owners}
        ways = {id(b): [*on(b), *(i.err for i in b.ins if i.err)] for b in f.blocks}
        self.last = {}
        for b in f.blocks:
            at = {i.dst.n for i in b.ins if i.op == "load" and i.mode in watch}
            if not b.cold and not any(isinstance(a, Temp) and a.n in at for i in b.ins if i.op != "release" for x in i.args for a in (x if isinstance(x, tuple) else (x,))):
                self.last[id(b)] = b
        self.closed(self.last, ways, self.last)
        usual, todo = {id(f.blocks[0])}, [f.blocks[0]]
        while todo:
            for a in on(todo.pop()):
                if id(a) not in usual and not (a.cold or a.rare):
                    usual.add(id(a))
                    todo.append(a)
        self.cold = {id(b): b for b in f.blocks if id(b) not in usual}
        self.hot = [b for b in f.blocks if id(b) not in self.cold]
        self.hopeless()
        self.strict &= self.maybe

    def hopeless(self):
        """Leaves out what is given something new, at once or by way of other variables: it has the only reference.  (`solve` would find that out, one after the other)"""
        given, new = [], set()                       # (variable, the one that it comes from, does it get a reference of its own?)
        for b in self.hot:
            made, kept = {}, set()
            for i in b.ins:
                if i.dst is not None:
                    made[i.dst.n] = i
                elif i.op in ("retain", "store") and isinstance(i.args[0], Temp):
                    n = i.args[0].n
                    while (j := made.get(n)) is not None and j.op in SAME and isinstance(j.args[0], Temp):
                        n = j.args[0].n
                    if i.op == "retain":
                        kept.add(n)
                    elif i.mode in self.refs:
                        if j is None or j.op in ("rt", "vrt", "call", "place"):
                            new.add(i.mode)
                        elif j.op == "load":
                            given.append((i.mode, j.mode, n in kept))
        size = None
        while size != len(new):
            size = len(new)
            new |= {x for x, y, kept in given if y in new and (y not in self.owners or not kept)}
        self.maybe -= new

    def closed(self, some, ways, into):
        """Leaves only those blocks from which every way leads to one of `into`"""
        while True:
            out = [k for k in some if any(id(a) not in into for a in ways[k])]
            if not out:
                return
            for k in out:
                del some[k]
                into.pop(k, None)

    def go(self):
        self.place = {}
        if self.maybe:                               # the numbers of the blocks: each after those that lead to it, but for the ways back of loops
            done, way = {id(self.hot[0])}, [(self.hot[0], iter(self.ways(self.hot[0])))]
            order = []
            while way:
                b, more = way[-1]
                a = next((a for a in more if id(a) not in done and id(a) not in self.cold), None)
                if a is None:
                    order.append(b)
                    way.pop()
                else:
                    done.add(id(a))
                    way.append((a, iter(self.ways(a))))
            self.hot = order[::-1] + [b for b in self.hot if id(b) not in done]
            self.place = {id(b): k for k, b in enumerate(self.hot)}
        while self.maybe:
            self.bad, self.away, self.moved, self.edges = set(), {}, {}, {}
            self.seen, self.mine, self.before, self.alone = {}, {}, {}, set()
            self.solve()
            if not self.bad:
                break
            self.maybe -= self.bad
        if self.maybe:
            self.change()
        return self.maybe

    # ---- what is known at each point: {variable: (chain, or None if it may have changed; the borrowed variables that it comes through)}.  Owners are not in it.
    # Under ("held", x): might x have a reference, if it was not borrowed?
    @staticmethod
    def ways(b):
        return [*on(b), *(i.err for i in b.ins if i.err)]

    def solve(self):
        into, place = {id(self.hot[0]): {}}, self.place
        todo, waits = [0], {0}                       # in the order of the program: few blocks are looked at twice
        while todo:
            k = heapq.heappop(todo)
            waits.discard(k)
            b = self.hot[k]
            for a, s in self.after(self.block(b, dict(into[id(b)]), False)):
                old, more = into.get(id(a)), False
                if old is None:
                    into[id(a)], more = dict(s), True
                else:
                    for x, v in s.items():
                        w = old.get(x)
                        if w == v:
                            continue
                        if isinstance(x, tuple):
                            if v and not w:
                                old[x] = more = True
                            continue
                        u = v if w is None else (None if v[0] is None or w[0] is None else v[0] | w[0], v[1] | w[1])
                        if u != w:
                            old[x], more = u, True
                if more and place[id(a)] not in waits:
                    waits.add(place[id(a)])
                    heapq.heappush(todo, place[id(a)])
        for b in self.hot:
            if id(b) in into and not self.bad:
                for a, s, i in self.block(b, dict(into[id(b)]), True):
                    if id(a) in self.cold:
                        self.enter(i, a, s)

    def after(self, ways):
        """The same with the blocks to which the function comes back from what hardly ever happens"""
        for a, s, _ in ways:
            if id(a) not in self.cold:
                yield a, s
                continue
            _, _, back, sets = self.there(a)
            for r in back:
                out = {}
                for x, v in s.items():
                    if isinstance(x, tuple):
                        continue
                    if x not in self.maybe:          # it never counted: somebody else has the reference, and has it now as well
                        if v[0] is not None and (any(s.get(y, (FREE,))[0] is None or y in sets for y in v[1]) if v[1] else any(k[0] != "v" or k[1] in sets for k in v[0])):
                            v = None, v[1]
                        elif v[0] and v[1]:
                            v = frozenset(("v", y) for y in v[1]), v[1]
                        out[x] = v
                    elif not v[0] and v[0] is not None and not s.get(("held", x)) and x not in sets:
                        out[x], out["held", x] = v, False            # (it is null)
                    else:
                        ok = v[0] is not None
                        out[x], out["held", x] = (frozenset((("v", x),)) if ok else None, frozenset((x,))), ok
                for x in sets & self.maybe - set(s):
                    out[x], out["held", x] = (frozenset((("v", x),)), frozenset((x,))), True
                yield r, out

    def block(self, b, var, check):
        """What is known at the end of b, and at each way out before: [(block, that, the instruction)].  check: is every use all right?"""
        tmp, spare, out, made = {}, {}, [], {}       # spare: temporaries with references that nobody has taken yet
        base, hold = {}, {}                          # hold: variable -> (the `retain` for what it was given in this block, of which temporary)
        ends = {i.args[0].n for i in b.ins if i.op == "release" and isinstance(i.args[0], Temp)}
        for i in [*b.ins, b.term]:
            o = i.op
            args = [a for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)]
            if check:
                self.uses(i, args, tmp, spare, base)
                if o == "load" and i.mode in self.maybe and ("v", i.mode) in (var.get(i.mode, (None,))[0] or FREE):
                    self.alone.add(id(i))            # (it may have the only reference here)
            mine = None                              # (the variable whose reference is given up here)
            if o == "retain":
                spare.setdefault(base.get(i.args[0].n, i.args[0].n), []).append(i)
            elif o == "store" and i.mode in self.refs:
                x = i.mode
                if x in self.maybe and var.get(("held", x)) and not any(self.loaded(n, b) == x for n in ends if n in tmp and made[n] is not None):
                    r, n = hold.pop(x, (None, None))         # nobody gives up what x had: the reference moves to the temporary that x got it from
                    if r is not None:
                        spare.setdefault(n, []).append(r)
                        self.away.pop(id(r), None)
                        if check:                    # only here: on the ways out before this nobody would give it up
                            self.moved[id(r)] = r, i
                            if var.get(x, (None, FREE))[0] is None:
                                self.bad.add(x)
                    elif check:
                        self.bad.add(x)
                for n, j in made.items():            # (what was loaded before is no longer what x has)
                    if j is not None and j.op == "load" and j.mode == x:
                        made[n] = None
                was = var.get(("held", x)) and x in self.maybe and not any(self.loaded(n, b) == x for n in ends if n in tmp)
                self.store(i, var, tmp, spare, base, hold, check, b)
                if was and var[x][0] and ("v", x) in var[x][0]:      # (what x had goes away at once)
                    var[x] = None, var[x][1]
            elif o == "release" and isinstance(i.args[0], Temp):
                x = self.loaded(base.get(i.args[0].n, i.args[0].n), b)
                if x is None:
                    pass
                elif x in self.maybe:
                    mine = x
                    if check and x in self.strict and tmp.get(i.args[0].n, (None, FREE))[0] is None:
                        self.bad.add(x)
                    if made.get(base.get(i.args[0].n, i.args[0].n)) is not None:
                        var["held", x] = False
                    if check:
                        self.away[id(i)] = i
                        self.mine[id(i)] = x
                    self.gone(("v", x), var, tmp)
                else:
                    self.gone(("v", x), var, tmp)
            elif o == "lapse" and self.loaded(base.get(i.args[0].n, i.args[0].n), b) in self.maybe:
                if check:                            # (it does not go away)
                    self.away[id(i)] = i
                    self.mine[id(i)] = self.loaded(base.get(i.args[0].n, i.args[0].n), b)
            elif o == "sole":                        # if so, the object may be used again for something else: a variable that does not count must not be left
                by, soon = tmp.get(i.args[0].n, (None, FREE))        # (who does not count and leads to it, too, comes through the only one who holds it)
                for d in () if soon else (var, tmp):                 # (soon: these will have to count, see `uses`; then all is looked at again)
                    for k, v in d.items():
                        if not isinstance(k, tuple) and v[0] and (v[1] or k in self.maybe) and (by is None or not by.isdisjoint(v[0])):
                            d[k] = None, v[1]
            c = FREE if mine or o == "sole" or o == "release" and base.get(getattr(i.args[0], "n", None), getattr(i.args[0], "n", None)) in self.forever else None if o == "release" and i.args and not self.quiet(i.args[0].ty) else changed(i, self.sums, made)
            if c is None or c:
                for d in (var, tmp):
                    for k, v in d.items():
                        if not isinstance(k, tuple) and v[0] and (any(s == ITEMS or s[0] == "f" for s in v[0]) if c is None else not c.isdisjoint(v[0])):
                            d[k] = None, v[1]
                if check and o not in ("lset", "fset", "eset", "release"):       # (it looks at its arguments while it does that)
                    self.uses(i, args, tmp, None, base)
            for x in self.strict & self.maybe:
                if var.get(("held", x)) and var.get(x, (FREE, FREE))[0] is None:
                    if self.outside(x, b):           # it gets a reference before that
                        var[x] = frozenset((("v", x),)), frozenset((x,))
                        if check:
                            self.before.setdefault(id(i), []).append(x)
                    elif check:
                        self.bad.add(x)
            if i.err and (check or id(i.err) not in self.cold or self.there(i.err)[2]):     # (an `except` may go on with the loop)
                out.append((i.err, dict(var), i))
            if i.dst is not None:
                made[i.dst.n] = i
                if is_ref(i.dst.ty) or o in ("nfind", "eat"):
                    self.result(i, var, tmp, base)
        return out + [(a, var, b.term) for a in on(b)]

    def outside(self, x, b):
        """Is x set in a loop that b is not in?  Then a reference more there costs little"""
        if not hasattr(self, "loops"):
            self.loops, self.sets = loops_of(self.f), {}
            for c in self.f.blocks:
                for i in c.ins:
                    if i.op == "store" and i.mode in self.strict and isinstance(i.args[0], Temp):
                        self.sets.setdefault(i.mode, set()).update(id(l[0]) for l in (self.loops or {}).get(id(c), ()))
        return bool(self.loops) and bool(self.sets.get(x, set()) - {id(l[0]) for l in self.loops.get(id(b), ())})

    def loaded(self, n, b):
        """The variable whose value the temporary has"""
        if getattr(b, "loads", None) is None or b.loads[0] is not self:
            b.loads = self, {i.dst.n: i.mode for i in b.ins if i.op == "load"}
        return b.loads[1].get(n)

    @staticmethod
    def gone(step, *states):
        for d in states:
            for k, v in d.items():
                if not isinstance(k, tuple) and v[0] and step in v[0]:
                    d[k] = None, v[1]

    def result(self, i, var, tmp, base):
        o, n = i.op, i.dst.n
        if o == "load":
            x = i.mode
            if x in self.maybe:
                tmp[n] = var.get(x, (FREE, FREE))[0], frozenset((x,))
            elif x in self.owners:
                tmp[n] = frozenset((("v", x),)), FREE
            else:
                tmp[n] = var.get(x, (None, FREE))
        elif o == "konst":
            tmp[n] = FREE, FREE
        elif o in SAME and isinstance(i.args[0], Temp):
            a = i.args[0].n
            base[n] = base.get(a, a)
            tmp[n] = tmp.get(a, (None, FREE))
        elif (o in INSIDE or o in ("fget", "tget", "nfind", "eat")) and isinstance(i.args[0], Temp):
            chain, by = tmp.get(i.args[0].n, (None, FREE))
            tmp[n] = None if chain is None else chain | {self.sums.field(i)} if o == "fget" else chain if o == "tget" else chain | {ITEMS}, by
        elif o == "select":
            got = [tmp.get(a.n, (None, FREE)) if isinstance(a, Temp) else (FREE, FREE) for a in i.args[1:]]
            tmp[n] = None if any(c is None for c, _ in got) else frozenset().union(*(c for c, _ in got)), frozenset().union(*(r for _, r in got))
        else:
            tmp[n] = None, FREE                      # something new, or nobody knows

    def store(self, i, var, tmp, spare, base, hold, check, b):
        x, a = i.mode, i.args[0]
        stays = isinstance(a, Const) or base.get(a.n, a.n) in self.forever
        if isinstance(a, Const):
            v = FREE, FREE
        else:
            v = tmp.get(a.n, (None, FREE))
            has = spare.get(base.get(a.n, a.n))
            r = has.pop() if has else None
            if x in self.maybe:
                hold[x] = r, base.get(a.n, a.n)
                if check:
                    if r is not None and v[0] is None and v[1]:
                        self.bad |= v[1]
                    elif stays:
                        pass
                    elif r is None or v[0] is None:  # it comes with a reference that only x has, or from something that does not stay
                        self.bad.add(x)
                    else:
                        self.away[id(r)] = r
                        self.moved.pop(id(r), None)
                if r is not None and v[0] is None and v[1]:
                    v = FREE, FREE                   # from another variable that has to count: with that settled, x is looked at again
            elif x in self.owners:
                if r is None and check:
                    self.bad |= v[1]                 # the reference of a variable moves to another one
            elif r is not None:
                v = None, FREE                       # with a reference of its own: nothing to look after
        old = {n: w for n, w in tmp.items() if x in self.maybe and self.loaded(base.get(n, n), b) == x}
        self.gone(("v", x), var, tmp)
        tmp.update(old)                              # (what x had is given up later)
        if x in self.maybe and v[0] and not isinstance(a, Const):        # what was read before, this object and what was found in it, has relied on the reference of x since
            for d in (tmp, var):
                for k, w in d.items():
                    if not isinstance(k, tuple) and w[0] is not None and v[0] <= w[0] and (d is tmp or k not in self.owners):
                        d[k] = w[0], w[1] | {x}
        if x in self.maybe:
            var[x], var["held", x] = (v[0], v[1] | {x}), not stays
        elif x not in self.owners:
            var[x] = v

    def uses(self, i, args, tmp, spare, base):
        """Is what i uses still there?  And does it leave the references alone?"""
        o = i.op
        if o in ("release", "lapse"):
            return
        for a in args:
            chain, by = tmp.get(a.n, (FREE, FREE))
            if by and chain is None:
                self.bad |= by
            if spare is None or o == "store":
                continue
            if o in TAKES and i.args[TAKES[o]] is a or o == "ret" or o == "rt" and i.mode == "str_cat" and i.args[0] is a:
                has = spare.get(base.get(a.n, a.n))
                if has:
                    has.pop()
                else:
                    self.bad |= by
            elif not by:
                continue
            elif not (o in CALM or o in TAKES or o in ("call", "lsetlen") or o == "rt" and (i.mode in QUIET or i.mode in LOOKING or i.mode in CHANGES) or o == "vrt" and i.mode in VIEWS):
                self.bad |= by

    # ---- on the way to what hardly ever happens
    def there(self, e):
        """(variables that are used in the cold blocks from e on, those that are only released there, the blocks where the function goes on as usual, the variables that are set there)"""
        if not hasattr(self, "what"):
            self.what = {}
        if id(e) in self.seen:
            return self.seen[id(e)]
        done, todo, used, freed, back, sets = {id(e)}, [e], set(), set(), {}, set()        # (`freed` also when the function goes on to its end)
        while todo:
            b = todo.pop()
            if id(b) not in self.what:
                at = {i.dst.n: i.mode for i in b.ins if i.op == "load" and i.mode in self.refs}
                u, r = set(), set()
                for i in [*b.ins, b.term]:
                    for x in i.args:
                        for a in x if isinstance(x, tuple) else (x,):
                            if isinstance(a, Temp) and a.n in at:
                                (r if i.op == "release" else u).add(at[a.n])
                self.what[id(b)] = u, r, {i.mode for i in b.ins if i.op == "store" and i.mode in self.refs and isinstance(i.args[0], Temp)}
            u, r, w = self.what[id(b)]
            sets |= w
            used |= u
            freed |= r
            for a in [*on(b), *(i.err for i in b.ins if i.err)]:
                if id(a) not in self.cold:
                    freed |= self.maybe
                    if id(a) not in self.last or self.strict:
                        back[id(a)] = a
                elif id(a) not in done:
                    done.add(id(a))
                    todo.append(a)
        self.seen[id(e)] = used, freed, list(back.values()), sets
        return self.seen[id(e)]

    def enter(self, i, e, s):
        used, freed, back, _ = self.there(e)
        keep, drop = [], []
        for x in sorted((used | freed) & self.maybe):
            there = s.get(x, (None, FREE))[0] is not None
            if there and not s[x][0] and not s.get(("held", x)):         # (null, or a constant that nobody counts)
                continue
            if x not in s:                           # (it has not been set yet)
                drop.append(x)
            elif x in used or there and (back or x in self.strict):     # (it stays until somebody gives it up)
                if not there:
                    self.bad.add(x)
                keep.append(x)
            else:
                drop.append(x)
        # (`used` also holds for a variable that is stored there first: then a reference too many would be one too many to give up, which that store does)
        self.edges[id(i), id(e)] = i, e, tuple(keep), tuple(drop)

    def change(self):
        f, made = self.f, {}
        if CHECK:
            x = sorted(self.maybe)[(int(CHECK) + len(f.blocks)) % len(self.maybe)]
            self.maybe = {x}
            for b in self.hot:
                got, out, ends = set(), [], {i.args[0].n for i in b.ins if i.op == "release" and isinstance(i.args[0], Temp)}
                for i in [*b.ins, b.term]:
                    for a in {a.n: a for y in i.args for a in (y if isinstance(y, tuple) else (y,)) if isinstance(a, Temp)}.values():
                        if a.n in got and a.n not in ends:
                            out.append(Instr("rt", [a], mode="shared", line=i.line))
                    if i.op == "store" and i.mode == x:
                        got = set()
                    if i.op == "load" and i.mode == x and id(i) not in self.alone:
                        got.add(i.dst.n)
                    out.append(i)
                b.ins = out[:-1]
            return
        own, back = {}, {}
        if self.before:
            own = {x: "$own_" + x for x in sorted(self.maybe)}
        for b in self.cold.values():
            for i in [*b.ins, b.term]:
                for a in [i.err] if i.err else i.args if i is b.term else ():
                    if isinstance(a, Block) and id(a) not in self.cold and (id(a) not in self.last or self.strict) and not own:
                        own = {x: "$own_" + x for x in sorted(self.maybe)}
        for x, y in own.items():
            f.locals[y] = f.locals[x]
        if own:
            self.empty()

        def give(x, line=0):
            """What the function does instead where x gives up its reference"""
            if x not in own:
                return []
            v = f.temp(f.locals[x])
            return [Instr("load", [], v, own[x], line=line), Instr("store", [Const(None, v.ty)], mode=own[x], line=line), Instr("release", [v], line=line)]

        def count(x, line):
            v = f.temp(f.locals[x])
            return [Instr("load", [], v, x, line=line), Instr("retain", [v], mode="null", line=line), *give(x, line), Instr("store", [v], mode=own[x], line=line)]

        def here(x, e):
            """The call before this may have moved the object from the stack to the heap (`lend`): what is left on the stack must not be counted, that would hide where it went"""
            if x is None or not any(i.op == "vrt" and i.mode == "mend" for i in e.ins):
                return []
            v, w = f.temp(f.locals[x]), f.temp(f.locals[x])
            return [Instr("load", [], v, x), Instr("rt", [v], w, "now"), Instr("store", [w], mode=x)]

        def instead(i):
            x = self.mine.get(id(i))
            if x not in own:
                return []
            if i.op == "release":
                return give(x, i.line)
            v = f.temp(f.locals[x])
            return [Instr("load", [], v, own[x], line=i.line), Instr("lapse", [v], line=i.line)]
        over = {id(i): i.mode for _, i in self.moved.values()}
        late = {id(i): [r for r, j in self.moved.values() if j is i] for _, i in self.moved.values()}
        for b in self.hot:
            ends = [j for x in self.before.get(id(b.term), ()) for j in count(x, b.term.line)]
            b.ins = [j for i in b.ins for j in (*(j for x in self.before.get(id(i), ()) for j in count(x, i.line)), i)]
            b.ins = [j for i in b.ins if id(i) not in self.moved for j in (instead(i) if id(i) in self.away else (*late.get(id(i), ()), i, *(give(over[id(i)], i.line) if id(i) in over else ())))] + ends
        for b in self.cold.values():
            for i in [*b.ins, b.term]:
                for a in [i.err] if i.err else i.args if i is b.term else ():
                    if isinstance(a, Block) and id(a) not in self.cold and id(a) not in back:
                        n = back[id(a)] = Block(f"{a.name}_give", [], Instr("br", [a]), True)
                        for x in sorted(self.maybe):
                            v = f.temp(f.locals[x])
                            if x in own:             # (it was null: see below)
                                n.ins += [Instr("load", [], v, x), Instr("store", [v], mode=own[x])]
                                continue
                            n.ins += [Instr("load", [], v, x), Instr("store", [Const(None, v.ty)], mode=x), Instr("release", [v])]
                        f.blocks.append(n)
                i.err = back.get(id(i.err), i.err)
            b.term.args = [back.get(id(a), a) if isinstance(a, Block) else a for a in b.term.args]
        for i, e, keep, drop in self.edges.values():
            if not keep and not drop:
                continue
            if (id(e), keep, drop) not in made:
                n = made[id(e), keep, drop] = Block(f"{e.name}_own{len(made) or ''}", [], Instr("br", [e]), True)
                for x in drop:
                    n.ins += [Instr("store", [Const(None, f.locals[x])], mode=x), *here(own.get(x), e), *give(x)]
                for x in keep:
                    v = f.temp(f.locals[x])
                    n.ins += [*here(x, e), Instr("load", [], v, x), Instr("retain", [v], mode="null"), *here(own.get(x), e), *give(x)]
                f.blocks.append(n)
            n = made[id(e), keep, drop]
            if i.err is e:
                i.err = n
            i.args = [n if a is e else a for a in i.args]
        f.blocks[0].ins[:0] = [Instr("store", [Const(None, f.locals[x])], mode=x, line=0) for x in [*own, *own.values()]]

    def empty(self):
        """What gave up its reference where the function hardly ever goes holds nothing from then on: the way back looks at it (a function that was put in here leaves its variables as they are)"""
        for b in self.cold.values():
            out, last = [], {}                       # last: temporary -> the variable that still has its value
            more = {i.args[0].n for i in b.ins if i.op == "retain" and isinstance(i.args[0], Temp)}
            for i in b.ins:
                if i.op == "load" and i.mode in self.maybe:
                    last[i.dst.n] = i.mode
                elif i.op == "store":
                    last = {n: x for n, x in last.items() if x != i.mode}
                elif i.op == "release" and isinstance(i.args[0], Temp) and i.args[0].n in last and i.args[0].n not in more:
                    out.append(Instr("store", [Const(None, self.f.locals[last[i.args[0].n]])], mode=last[i.args[0].n], line=i.line))
                out.append(i)
            b.ins = out


def walkers(f):
    """A parameter that gets other values (`while c is not None: ... c = c.next`) becomes a variable of its own.  The parameter itself stays then what the caller gave, who holds it:
    so there is something at the beginning of the chain."""
    first, types = f.blocks[0].ins, dict(f.params)
    stored = {i.mode for b in f.blocks for i in b.ins if i.op == "store"}
    own = {}                                         # parameter -> the load at the beginning that gets a reference
    uses = {}
    for i in [*first, f.blocks[0].term]:
        for a in i.args:
            for x in a if isinstance(a, tuple) else (a,):
                if isinstance(x, Temp):
                    uses[x.n] = uses.get(x.n, 0) + 1
    for k, i in enumerate(first[:-1]):               # (`y = c` looks nearly the same: but there the temporary goes into y)
        if i.op == "load" and i.mode not in own and uses.get(i.dst.n) == 1 and i.mode in types and i.mode in stored and is_ref(i.dst.ty) and first[k + 1].op == "retain" and first[k + 1].args[0] is i.dst:
            own[i.mode] = k
    if not own or any(i.op in ("faddr", "gencall") or i.op == "store" and i.mode in own for i in first[:max(own.values()) + 2]):
        return
    if any(i.op not in ("load", "store") and type(i.mode) is str and i.mode in own for b in f.blocks for i in b.ins):
        return                                       # (something else looks at the variable)
    at = {id(first[k]) for k in own.values()}
    for b in f.blocks:
        for i in b.ins:
            if i.op in ("load", "store") and i.mode in own and id(i) not in at:
                i.mode += "$w"
    for x, k in sorted(own.items(), key=lambda p: -p[1]):
        f.locals[x + "$w"] = types[x]
        first.insert(k + 2, Instr("store", [first[k].dst], None, x + "$w", line=first[k].line))
        if x in f.owns:
            f.owns.add(x + "$w")


def borrow(funcs, table, classes):
    """-> {function: variables that are borrowed now}"""
    if not ON:
        return {}
    from .stack import Stack
    quiet = Stack(funcs, table, classes).quiet
    forever = {k for (what, _, x), k in table.items() if what == "const" and (x is None or x is True or x is False)}
    sums = changes(funcs, quiet, classes)
    out = {}
    for n, f in funcs.items():
        if not f.entry and f.blocks:
            walkers(f)
            got = Borrow(f, sums, quiet, forever).go()
            if got:
                out[n] = got
    return out
