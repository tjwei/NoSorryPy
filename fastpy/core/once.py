"""An object that comes out the same in every round of a loop is made in the first one.  That this is right is the theorem fastpy/theorems/library/once.lean; without its certificate
this pass is not used.

    for o in objects:                              ray = None
        t = o.meets(Ray(p, l - p))      ----->     for o in objects:
                                                       if ray is None or ticks != then or somebody else holds ray:
                                                           then = ticks; ray = Ray(p, l - p)
                                                       t = o.meets(ray)

It is made where Python makes it: so nothing happens too early, or in a loop without rounds, and an exception comes when it should.  What has to be shown:
  - making it only looks at fields of objects, at variables that the loop does not set, and at numbers, and changes nothing that was there before (effects.Proof);
  - what the loop does otherwise, with all functions that it calls, does not write to these fields (`known` in the theorem).

Not looked at is what hardly ever happens: Python does the rest, a class that nobody expected.  Such code first counts up `ticks`; so does the end of an object that may have a
__del__.  And an object that somebody still holds is not given out again (`alone` in the theorem): each round looks whether that is so, if it cannot be shown that nobody keeps it
(`stays`)."""
import os
from collections import defaultdict
from dataclasses import replace

from .ir import BOOL, INT, SCALAR, Block, Const, Func, Instr, Temp, head, is_ref
from .passes import loops_of
from .stack import CLOSED, values

ON = os.environ.get("FASTPY_ONCE") != "off"
MANY = 12                                            # in one function
LARGE = 1500                                         # instructions of the loop
PURE = {"load", "store", "copy", "konst", "retain", "release", "fget", "isnull", "raiseif", "same", "tyof", "typeis", "chkty", "select", "iadd", "isub", "imul", "idiv", "imod", "iand", "ior", "ixor",
        "ishl", "ishr", "fadd", "fsub", "fmul", "fdiv", "fneg", "fabs", "fsqrt", "icmp", "fcmp", "bnot", "band", "bor", "bxor", "i2f", "b2i", "f2i", "mark", "chkset", "stackcheck", "call", "fset"}
RUNTIME = {"new", "stale", "math", "math2", "pow_f", "pow_i", "fmod", "fdiv_floor", "truediv", "cmp_if", "isa"}       # what making it may use besides


class No(Exception):
    """Why something is still made in every round"""


def usual(f):
    """ids of the blocks that are looked at: those to which there is a way that is not hardly ever taken"""
    seen, todo = set(), [f.blocks[0]]
    while todo:
        b = todo.pop()
        if id(b) not in seen and not (b.cold or b.rare):
            seen.add(id(b))
            todo += on(b)
    return seen


def on(b):
    return [a for a in b.term.args if isinstance(a, Block)]


class Once:
    def __init__(self, funcs, table, classes, skip):
        from . import exact, stack
        self.funcs, self.classes, self.skip = funcs, classes, skip
        self.names = {k: what for what, k in table.items()}
        self.quiet = stack.Stack(funcs, table, classes).quiet
        self.exact, self.done, self.why, self.ticking, self.count, self.ways = exact, [], [], set(), 0, {}

    def usual(self, f):
        if f.name not in self.ways:
            self.ways[f.name] = usual(f)
        return self.ways[f.name]

    # ---- what code does
    def related(self, a, b):
        """May an object be of both classes?"""
        below = lambda x: {c.name for c in self.classes[x].below()} if x in self.classes else None
        a, b = below(a), below(b)
        return a is None or b is None or not a.isdisjoint(b)

    def calls(self, blocks, seen):
        """The compiled functions that these blocks call, with all that those call"""
        out, todo = {}, [i.mode for b in blocks if id(b) in seen for i in b.ins if i.op == "call"]
        while todo:
            n = todo.pop()
            if n in out:
                continue
            f = self.funcs.get(n)
            if f is None or f.quiet or f.entry or n in self.skip:
                raise No(f"it calls {n}")
            out[n] = f
            todo += [i.mode for b in f.blocks if id(b) in self.usual(f) for i in b.ins if i.op == "call"]
        return out

    def proof(self, name, f, blocks, params, spare, reads):
        """effects.Proof of the blocks as a function of these variables.  spare: instructions that are not looked at; reads: {(class, field)} that may not be written, None: nothing old may"""
        from ..theorems import effects
        seen = {id(b) for b in blocks} if len(blocks) == 1 else self.usual(f)
        me, funcs = self, self.calls(blocks, seen)

        class Side(effects.Translate):
            def instruction(self, i):
                if id(i) in spare:
                    return [("any", self.reg(i.dst))] if i.dst is not None and is_ref(i.dst.ty) else []
                if i.op in ("release", "lapse", "ticks", "sole"):
                    return []                        # (see `tick`)
                if i.op == "rt" and i.mode in me.exact.CHANGES and not all(me.quiet(a.ty) for a in i.args if is_ref(a.ty)):
                    return [("other",)]              # (what was in it may go away)
                out = super().instruction(i)
                if reads is None or i.op == "fset" and (head(i.args[0].ty) != "obj" or any(i.mode == k and me.related(i.args[0].ty[1], c) for c, k in reads)):
                    return out
                if i.op in effects.WRITES or i.op == "rt" and i.mode in me.exact.CHANGES:       # it does not matter, except that one now holds the other
                    out = [("make", self.reg("$spare"), [*x[2], *x[3]], []) if x[0] == "put" else x for x in out]
                return out

        def code(n, g, bs, ps, seen):
            f2 = Func(n, ps, g.ret if n != name else "none", locals=g.locals, blocks=[b for b in bs if id(b) in seen], lower=g.lower)
            t = Side(f2, self.names, False)
            for b in bs:                             # what came from elsewhere
                if id(b) not in seen:
                    t.body += [(("any", t.reg(i.mode)), i.line, "") for i in b.ins if i.op == "store" and is_ref(g.locals.get(i.mode, INT))]
            return t
        types = {**f.locals, **dict(f.params)}
        p = effects.Proof(name, {**{n: code(n, g, g.blocks, g.params, self.usual(g)) for n, g in funcs.items()}, name: code(name, f, blocks, [(x, types[x]) for x in sorted(params)], seen)})
        if p.why:
            raise No(p.why[0][1])
        return funcs

    # ---- what is made
    def parts(self, b, k):
        """The instructions of the block b that are needed for the call b.ins[k] and nothing else: from which one on"""
        defs = {i.dst.n: j for j, i in enumerate(b.ins) if i.dst is not None}
        first, need, todo = k, {k}, [k]
        while todo:
            for a in values(b.ins[todo.pop()]):
                j = defs.get(a.n)
                if j is None:
                    raise No("a part of it comes from elsewhere")
                if j not in need:
                    need.add(j)
                    todo.append(j)
                    first = min(first, j)
            if not todo:                             # what is done in between belongs to it: V.__init__ in R(a, V(b))
                todo = [j for j in range(first, k) if j not in need and b.ins[j].op in ("call", "fset", "rt")]
                need.update(todo)
        return first, need

    def candidates(self, f):
        """(block, the call that finishes it, the new object)"""
        for b in f.blocks:
            if id(b) in self.usual(f):
                new = {i.dst.n for i in b.ins if i.op == "rt" and i.mode == "new" and i.dst is not None}
                for i in b.ins:
                    if i.op == "call" and i.args and isinstance(i.args[0], Temp) and i.args[0].n in new and i.mode.endswith(".__init__"):
                        yield b, i, i.args[0]

    def function(self, f):
        if f.entry or f.quiet or f.name in self.skip or any(i.op in CLOSED for b in f.blocks for i in b.ins):
            return
        found = list(self.candidates(f))
        if not found:
            return
        loops = loops_of(f)
        if not loops:
            return
        for b, call, new in found[:MANY]:
            home = next((x for x in f.blocks if any(i is call for i in x.ins)), None)       # (it may have been moved by the one before)
            around = sorted(loops_of(f).get(id(home), ()), key=lambda l: -len(l[1]))
            why = None
            for top, inside, _ in around:            # the largest loop first
                try:
                    self.once(f, home, call, new, top, inside)
                    self.done.append((f.name, call.line))
                    why = None
                    break
                except No as e:
                    why = f.name, call.line, str(e)
            if why:
                self.why.append(why)

    def once(self, f, b, call, new, top, inside):
        loop = [x for x in f.blocks if id(x) in inside]
        if sum(len(x.ins) for x in loop) > LARGE:
            raise No("a large loop")
        if not self.quiet(new.ty):
            raise No("somebody may notice when it goes away")
        end = next(k for k, i in enumerate(b.ins) if i is call)
        start, need = self.parts(b, end)
        made = b.ins[start:end + 1]
        mine = {i.dst.n for i in made if i.dst is not None}
        # ---- everything between the first and the last instruction belongs to it
        kept = {}                                    # local that holds something made here -> the temporary
        for k, i in enumerate(made, start):
            if i.op not in PURE and not (i.op == "rt" and i.mode in RUNTIME):
                raise No(f"it is made with {i.mode if i.op in ('rt', 'vrt') else i.op}")
            if i.op == "store":
                if not isinstance(i.args[0], Temp) or i.args[0].n not in mine or i.mode in kept or i.mode[0] != "$":
                    raise No("something else happens meanwhile")
                kept[i.mode] = i.args[0]
            elif i.op == "release" or i.op == "raiseif" and i.mode == "stale":
                raise No("something else happens meanwhile")
        home = [x for x, v in kept.items() if v.n == new.n]
        if len(home) != 1:
            raise No("nobody owns it")
        home = home[0]
        after = b.ins[end + 1:]
        used = {a.n for i in [*after, b.term] for a in values(i)} & mine
        plain = {}                                   # what is used later besides, and can simply be done again
        for n in used - {new.n}:
            i = next(i for i in made if i.dst is not None and i.dst.n == n)
            if i.op not in ("konst", "load"):
                raise No("a part of it is used elsewhere")
            plain[n] = i
        ours = {id(i) for i in made}
        # ---- the locals with its parts: only given up later
        for x in f.blocks:
            loaded, gone = {}, set()
            for i in x.ins:
                if id(i) in ours:
                    continue
                for a in values(i):
                    if a.n in loaded:
                        if i.op != "release":
                            raise No("a part of it is used elsewhere" if loaded[a.n] != home else "it is kept")
                        gone.add(loaded[a.n])
                if i.op == "load" and i.mode in kept:
                    loaded[i.dst.n] = i.mode
                elif i.op == "store" and i.mode in kept and isinstance(i.args[0], Temp):
                    raise No("a part of it is used elsewhere")
            if any(a.n in loaded for a in values(x.term)):
                raise No("it is kept")
            lost = {i.mode for i in x.ins if id(i) not in ours and i.op == "store" and i.mode in kept}
            if any(i.op == "store" and i.mode != home and i.args[0] is new for i in x.ins):
                lost.discard(home)                   # a variable has the reference now
            if x is not f.blocks[0] and lost - set(loaded.values()):
                raise No("it is kept")               # (somebody else has the reference now)
        # ---- the variables stay as they are
        sets = {i.mode for x in loop for i in x.ins if i.op == "store" and id(i) not in ours}
        inputs = {b.ins[k].mode for k in need if b.ins[k].op == "load"}
        if inputs & sets or inputs & set(kept):
            raise No(f"'{sorted(inputs & sets or inputs)[0]}' changes in the loop")
        # ---- what it looks at
        funcs = self.proof("$made", f, [Block("$made", made, Instr("ret", []))], inputs, (), None)
        reads = set()
        for i in [*made, *(i for g in funcs.values() for x in g.blocks if id(x) in self.usual(g) for i in x.ins)]:
            if i.op not in PURE and not (i.op == "rt" and i.mode in RUNTIME):
                raise No(f"it is made with {i.mode if i.op in ('rt', 'vrt') else i.op}")
            if i.op == "fget":
                if head(i.args[0].ty) != "obj":
                    raise No("it looks at something unknown")
                reads.add((i.args[0].ty[1], i.mode))
            elif i.op == "rt" and i.mode == "new":
                reads.add((i.dst.ty[1], None))
        for c, k in list(reads):                     # all fields of what is new
            if k is None:
                reads.discard((c, k))
                reads |= {(c, j) for j in range(len(self.classes[c].fields))} if c in self.classes else {(c, None)}
        if self.alone(new.ty[1]) is None:
            raise No("it is not known what it holds")
        # ---- what else the loop does
        rest = [x for x in loop if id(x) in self.usual(f)]
        other = self.proof("$loop", f, loop, {i.mode for x in rest for i in x.ins if i.op == "load"}, ours, reads)
        stays = self.stays(f, rest, {new.n}, ours, set())
        self.change(f, b, start, end, call, new, home, plain, top, inside, inputs, stays)
        for g in {**funcs, **other}.values():
            self.tick(g, g.blocks)
        self.tick(f, [x for x in f.blocks if id(x) in inside])

    def stays(self, f, blocks, temps, ours, names, own=True, busy=()):
        """Does what these blocks do with an object, or with what is in it, leave no reference behind?  temps, names: the temporaries and variables that may have it.
        own: is f the function with the loop?  Its variables are still there in the next round; those of a function that it calls are not.  -> "given": f returns it"""
        temps, names, size, answer = set(temps), set(names), None, True
        has = lambda x: isinstance(x, Temp) and x.n in temps
        while size != (len(temps), len(names)):
            size = len(temps), len(names)
            for b in blocks:
                for i in [*b.ins, b.term]:
                    if id(i) in ours:
                        continue
                    if i.op == "load" and i.mode in names:
                        temps.add(i.dst.n)
                    if not any(map(has, values(i))):
                        continue
                    if i.op == "store":
                        names.add(i.mode)
                    elif i.op in ("copy", "chkty", "select", "fget", "tget"):
                        if i.dst is not None and is_ref(i.dst.ty):
                            temps.add(i.dst.n)
                    elif i.op == "retain" and own or i.op == "fset" and has(i.args[1]):
                        return False
                    elif i.op == "call":
                        g = self.funcs.get(i.mode)
                        at = frozenset(x for (x, _), a in zip(g.params, i.args) if has(a)) if g is not None and len(g.params) == len(i.args) else None
                        r = at is not None and (g.name, at) not in busy and self.stays(g, [x for x in g.blocks if id(x) in self.usual(g)], (), (), at, False, (*busy, (g.name, at)))
                        if not r or r == "given" and own:
                            return False
                        if r == "given" and i.dst is not None:
                            temps.add(i.dst.n)
                    elif i.op == "ret" and not own:
                        answer = "given"
                    elif i.op not in ("retain", "release", "lapse", "same", "tyof", "typeis", "isnull", "fset", "br", "cbr"):
                        return False
        return answer

    def alone(self, c):
        """The fields of a new object of the class c that hold objects, if it can be told whether somebody else holds something new that is in it; else None"""
        out = {}
        for k, u in self.classes[c].fields.values():
            if u in SCALAR:
                continue
            if head(u) != "obj" or u[1] not in self.classes or not all(w in SCALAR for x in self.classes[u[1]].below() for _, w in x.fields.values()):
                return None
            out[k] = u
        return out

    # ---- the new code
    def change(self, f, b, start, end, call, new, home, plain, top, inside, inputs, stays):
        self.count += 1
        line = call.line
        c, then = f"$once{self.count}", f"$then{self.count}"
        f.locals[c], f.locals[then] = new.ty, INT
        name = lambda s: f"{b.name}_{s}{self.count}"
        have, make, go = Block(name("have")), Block(name("make")), Block(name("go"))
        nothing = Const(None, new.ty)
        rest, term = b.ins[end + 1:], b.term
        made = b.ins[start:end + 1]
        t = f.temp
        later, over = {a.n for i in [*rest, term] for a in values(i)}, []
        # is it there, and right?
        now, was, a = t(INT), t(INT), t(BOOL)
        test = Block(name("same"))
        b.ins = [*b.ins[:start], Instr("ticks", [], now, line=line), Instr("load", [], was, then, line=line), Instr("icmp", [now, was], a, "eq", line=line)]
        b.term = Instr("cbr", [a, have if stays else test, make], line=line)
        v, last = t(new.ty), t(BOOL)
        test.ins = [Instr("load", [], v, c, line=line), Instr("sole", [v], last, line=line)]
        # does somebody hold something new that is in it?  (what was there before is one of the variables that it is made of)
        tests = [test]
        given = sorted({(i.mode, i.dst.ty) for i in made if i.op == "load" and i.mode in inputs and is_ref(i.dst.ty)}, key=str)
        for k, u in () if stays else self.alone(new.ty[1]).items():
            one, two = Block(name(f"part{k}_")), Block(name(f"full{k}_"))
            tests[-1].term = Instr("cbr", [last, one, make], line=line)
            v, p, none = t(new.ty), t(u), t(BOOL)
            one.ins = [Instr("load", [], v, c, line=line), Instr("fget", [v], p, k, line=line), Instr("isnull", [p], none, line=line)]
            one.term = Instr("cbr", [none, make, two], line=line)
            v, p, last = t(new.ty), t(u), t(BOOL)
            two.ins = [Instr("load", [], v, c, line=line), Instr("fget", [v], p, k, line=line), Instr("sole", [p], last, line=line)]
            for x, ty in given:
                if ty == u:
                    w, s, e = t(ty), t(BOOL), t(BOOL)
                    two.ins += [Instr("load", [], w, x, line=line), Instr("same", [p, w], s, line=line), Instr("bor", [last, s], e, line=line)]
                    last = e
            tests += [one, two]
        tests[-1].term = Instr("cbr", [last, have, make], line=line)
        for i in b.ins[:start]:                      # what was there before is needed after it
            if i.dst is not None and i.dst.n in later:
                x = f"$x{self.count}_{i.dst.n}"
                f.locals[x] = i.dst.ty
                over.append((x, i.dst))
        b.ins += [Instr("store", [v], mode=x, line=line) for x, v in over]
        have.term = Instr("br", [go], line=line)
        now, old, at = t(INT), t(new.ty), f"$at{self.count}"
        f.locals[at] = INT
        for i in made:                               # (while it is made it belongs to `c`; `then` says that it is not ready)
            if i.op == "store" and i.mode == home:
                i.mode = c
        make.ins = [Instr("ticks", [], now, line=line), Instr("store", [now], mode=at, line=line), Instr("store", [Const(-1, INT)], mode=then, line=line), Instr("load", [], old, c, line=line),
                    Instr("store", [nothing], mode=c, line=line), Instr("release", [old], line=line), *made]
        now = t(INT)
        make.ins += [Instr("load", [], now, at, line=line), Instr("store", [now], mode=then, line=line)]
        make.term = Instr("br", [go], line=line)
        # from here on it comes from the variable
        v, new_for = t(new.ty), {}
        first = [Instr("load", [], v, c, line=line), Instr("retain", [v], line=line), Instr("store", [v], mode=home, line=line)]
        new_for[new.n] = v
        for x, a in over:
            new_for[a.n] = t(a.ty)
            first.append(Instr("load", [], new_for[a.n], x, line=line))
        for n, i in plain.items():
            j = replace(i, dst=t(i.dst.ty))
            first.append(j)
            new_for[n] = j.dst
        put = lambda x: new_for.get(x.n, x) if isinstance(x, Temp) else tuple(map(put, x)) if isinstance(x, tuple) else x
        for i in [*rest, term]:
            i.args = [put(x) for x in i.args]
        go.ins, go.term, go.catches = first + rest, term, b.catches
        make.catches = b.catches
        k = f.blocks.index(b) + 1
        tests = [] if stays else tests
        f.blocks[k:k] = [*tests, have, make, go]
        inside |= {id(x) for x in (*tests, have, make, go)}
        self.usual(f).update(id(x) for x in (*tests, have, make, go))
        for l in f.loops:
            if any(x is b for x in l.blocks):
                l.blocks += [*tests, have, make, go]
        # before the loop there is none, and at the end it goes away
        for x in f.blocks:
            if id(x) not in inside and any(s is top for s in on(x)) or x.term.op in ("ret", "reterr"):
                old = t(new.ty)
                x.ins += [Instr("load", [], old, c, line=line), Instr("store", [nothing], mode=c, line=line), Instr("store", [Const(-1, INT)], mode=then, line=line), Instr("release", [old], line=line)]
        f.blocks[0].ins.insert(0, Instr("store", [nothing], mode=c, line=0))
        f.blocks[0].ins.insert(0, Instr("store", [Const(-1, INT)], mode=then, line=0))

    def tick(self, f, blocks):
        """What is not usual counts"""
        for b in blocks:
            if id(b) in self.ticking:
                continue
            self.ticking.add(id(b))
            if id(b) in self.usual(f):
                out = []
                for i in b.ins:
                    if i.op == "release" and not self.quiet(i.args[0].ty):
                        out.append(Instr("lapse", [i.args[0]], line=i.line))
                    out.append(i)
                b.ins = out
            elif any(i.op in ("vrt", "call", "fset", "lset", "eset", "retain") or i.op == "rt" and i.mode not in ("traceback", "unfit", "given", "stale", "box_int", "box_float") for i in b.ins):
                b.ins.insert(0, Instr("tick", [], line=b.ins[0].line))


def once(funcs, table, classes, skip):
    """-> [(function, line)] of what is made once now, [(function, line, why not)]"""
    p = Once(funcs, table, classes, skip)
    if ON:
        for n in list(funcs):
            p.function(funcs[n])
    return p.done, p.why
