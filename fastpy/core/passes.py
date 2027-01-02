"""Python-specific work on the IR, shared by all backends."""
import copy

from .ir import head, ARRAY, BOOL, FLOAT, INT, STR, LIMITS, CSTR, Block, Const, Instr, Temp, is_buf, is_list, is_ref, nexts


def succ(b):
    out = [a for a in b.term.args if isinstance(a, Block)]
    return out + [i.err for i in b.ins if i.err]


def prune(f):
    """Remove blocks that cannot be reached."""
    seen, todo = {id(f.blocks[0])}, [f.blocks[0]]
    while todo:
        for s in succ(todo.pop()):
            if id(s) not in seen:
                seen.add(id(s))
                todo.append(s)
    f.blocks = [b for b in f.blocks if id(b) in seen]
    f.loops = [l for l in f.loops if id(l.pre) in seen]
    for l in f.loops:
        l.blocks = [b for b in l.blocks if id(b) in seen]


def resolve_unbound(f, report):
    """Decide each `chkset x`: always set (drop it), never set (report it) or tested at run time."""
    gone, given = {i.mode for b in f.blocks for i in b.ins if i.op == "unset"}, {p for p, _ in f.params}
    names = {i.mode for b in f.blocks for i in b.ins if i.op == "chkset"} - (given - gone) | gone
    if names:
        bit = {x: 1 << k for k, x in enumerate(sorted(names))}
        full = (1 << len(names)) - 1

        def through(b, s):
            for i in b.ins:
                if i.op in ("store", "unset") and i.mode in bit and id(i) not in null:
                    s = s | bit[i.mode] if i.op == "store" else s & ~bit[i.mode]
            return s
        must, may = {id(b): full for b in f.blocks}, {id(b): 0 for b in f.blocks}
        must[id(f.blocks[0])] = may[id(f.blocks[0])] = sum(bit[x] for x in given if x in bit)
        # the null that starts off a list variable is not an assignment
        null = {id(i) for i in f.blocks[0].ins if i.op == "store" and isinstance(i.args[0], Const) and i.args[0].v is None}
        some = lambda b, op: sum({bit[i.mode] for i in b.ins if i.op == op and i.mode in bit and id(i) not in null})
        lost, got = {id(b): some(b, "unset") for b in f.blocks}, {id(b): some(b, "store") for b in f.blocks}
        changed = True
        while changed:
            changed = False
            for b in f.blocks:
                a, m = through(b, must[id(b)]), through(b, may[id(b)])
                for s in nexts(b):
                    na, nm = must[id(s)] & (must[id(b)] & ~lost[id(b)] if s.caught else a), may[id(s)] | (may[id(b)] | got[id(b)] if s.caught else m)
                    if (na, nm) != (must[id(s)], may[id(s)]):
                        must[id(s)], may[id(s)], changed = na, nm, True
        tested = set(gone)
        for b in f.blocks:
            a, m = must[id(b)], may[id(b)]
            for i in b.ins:
                if i.op == "store" and i.mode in bit and id(i) not in null:
                    a |= bit[i.mode]
                    m |= bit[i.mode]
                elif i.op == "unset":
                    a &= ~bit[i.mode]
                    m &= ~bit[i.mode]
                elif i.op == "chkset" and i.mode in bit:
                    if a & bit[i.mode]:
                        continue
                    report(i.mode.split(".")[0], i.line, not m & bit[i.mode])
                    tested.add(i.mode)
                    i.op = "chkset!"
                    a |= bit[i.mode]                 # past the test it is set
                    m |= bit[i.mode]
        flag = {x: f"$set_{x}" for x in tested}
        for x in tested:
            f.locals[flag[x]] = BOOL
    else:
        flag, null = {}, set()
    for b in f.blocks:
        out = []
        for i in b.ins:
            if i.op == "chkset!":
                t, n = f.temp(BOOL), f.temp(BOOL)
                out += [Instr("load", [], t, flag[i.mode], None, i.line), Instr("bnot", [t], n, None, None, i.line),
                        Instr("raiseif", [n, Const("UnboundLocalError", CSTR),
                                          Const(f"cannot access local variable '{i.mode.split('.')[0]}' where it is not associated with a value", CSTR)], None, None, i.err, i.line)]
            elif i.op == "unset":
                out.append(Instr("store", [Const(False, BOOL)], mode=flag[i.mode], line=i.line))
            elif i.op != "chkset":
                out.append(i)
                if i.op == "store" and i.mode in flag and id(i) not in null:
                    out.append(Instr("store", [Const(True, BOOL)], mode=flag[i.mode], line=i.line))
        b.ins = out
    f.blocks[0].ins[:0] = [Instr("store", [Const(x in given, BOOL)], mode=y) for x, y in flag.items()]


PURE_RT = {"plain", "traceback", "cmp_if", "math", "pow_i", "pow_f", "shl", "fdiv_floor", "fmod", "truediv", "f2i", "math2", "round_to", "round", "raise_text", "exc_raise", "exc_again", "exc_same", "exc_match", "exc_catch", "exc_handled", "exc_handle", "gave_up", "bad_type", "key_error", "key_error_i",
           "str_eq", "str_cmp", "bytes_cmp", "bytes_has", "byte_in", "str_has", "char_in", "ord", "find_int", "find_float", "set_len", "rest_len"}
MIN, MAX = -2**63, 2**63 - 1
TOP, LEN = (MIN, MAX), (0, 2**48)                      # LEN: nothing in memory has more items than there are addresses
STEP, FAR = 16, 2**58                                # adding at most STEP at a time, FAR takes many years to reach


def loops_of(f):
    """{id of a block: [(head, ids of the blocks in the loop, ids of those that jump back)]}; None when some loop has two ways in"""
    n, at = len(f.blocks), {id(b): k for k, b in enumerate(f.blocks)}
    to = [[at[id(a)] for a in nexts(b)] for b in f.blocks]
    order, seen, todo = [], {0}, [(0, iter(to[0]))]
    while todo:                                      # depth first, children before parents
        b, more = todo[-1]
        s = next(more, None)
        if s is None:
            order.append(b)
            todo.pop()
        elif s not in seen:
            seen.add(s)
            todo.append((s, iter(to[s])))
    order.reverse()
    pos, pre = {b: k for k, b in enumerate(order)}, {b: [] for b in order}
    for b in order:
        for s in to[b]:
            pre[s].append(b)
    full = (1 << n) - 1
    dom = {b: full for b in order}
    dom[0] = 1
    changed = True
    while changed:
        changed = False
        for b in order[1:]:
            d = full
            for p in pre[b]:
                d &= dom[p]
            d |= 1 << b
            if d != dom[b]:
                dom[b], changed = d, True
    f.dom = {id(f.blocks[b]): {id(f.blocks[k]) for k in order if dom[b] >> k & 1} for b in order}
    loops = {}
    for b in order:
        for p in pre[b]:
            if pos[p] >= pos[b]:                     # a jump back
                if not dom[p] >> b & 1:
                    return None
                body, back = loops.setdefault(b, ({b}, set()))
                back.add(p)
                todo = [p]
                while todo:
                    x = todo.pop()
                    if x not in body:
                        body.add(x)
                        todo += pre[x]
    out = {}
    for h, (body, back) in loops.items():
        l = f.blocks[h], {id(f.blocks[x]) for x in body}, {id(f.blocks[x]) for x in back}
        for x in body:
            out.setdefault(id(f.blocks[x]), []).append(l)
    return out


OVER = {"obj_int", "pow_i", "shl", "f2i", "unbox_int", "str_int_", "round", "round_to"}      # runtime functions whose result may not fit in 64 bits


def far(x):
    """The next of a few limits: where a number that keeps growing is supposed to end"""
    return next((k for k in (2**31, 2**49, 2**51) if x <= k), MAX)


def near(x):
    return -far(-x) if far(-x) != MAX else MIN


class Facts:
    """What ranges() found out about one function"""
    over = never = args = ret = trips = tests = puts = pre = None


EVERY = False                                        # for tests: look at all blocks in every round, as if nothing were known about what changed


class Visit:
    """What the last look at a block found"""
    ret = None

    def __init__(self, exact, over, args, tests, puts):
        self.exact, self.over, self.args, self.tests, self.puts = exact, over, args, tests, puts


def asked(memo, f, pre, post, apply, fields, field):
    """ranges(), which remembers its answers in memo as long as the functions stay as they are"""
    if id(f) not in memo:
        ins = [i for b in f.blocks for i in b.ins]
        memo[id(f)] = {}, sorted({i.mode for i in ins if i.op == "call"}), list({field(i) for i in ins if i.op in ("fget", "fset")})
    old, calls, uses = memo[id(f)]
    key = frozenset(pre.items()), tuple(post[n] and tuple(sorted(post[n].items())) if n in post else 0 for n in calls), tuple(fields.get(k) for k in uses)
    if key not in old:
        known, f.known = f.known, {}
        try:
            r = ranges(f, pre, post, apply, fields, field)
        finally:
            new, f.known = f.known, known
        old[key] = r, new
    r, new = old[key]
    f.known.update(new)
    return copy.copy(r)


def ranges(f, pre={}, post={}, apply=True, fields={}, field=lambda i: (i.args[0].ty, i.mode)):
    """Intervals for the int locals, and with them: overflow checks that cannot fail are dropped.

    pre: intervals of parameters, and of the length of the list p as ("len", p), if nothing changes it; post: {function: intervals of its results};
    fields: {field: interval}, field: what names the field that a `fget` or `fset` means.  Returns Facts, or None when it gave up:
      over   ids of the instructions whose result may not fit in 64 bits
      never  ids of the instructions that cannot fail
      args   {id of a call: [(interval, (local, least, greatest) if the argument is that local plus something)]}
      ret    intervals of the results (None: it never returns)
      puts   {field: [(interval, (field, least, greatest) as above, instruction)]} of what is stored in fields
      trips  [(head of a loop, how often its body runs at most, or None)]"""
    val = {x: pre.get(x, TOP) for x, t in f.params if t == INT}
    ints = {x for x, t in f.locals.items() if t == INT}
    steps, changes = {}, {}                          # local -> {id of a store `x = x + d`: (its block, least, greatest d)}
    into = {}                                        # block -> the only (block, is it the "yes" side) that jumps to it
    for b in f.blocks:
        for i in [*b.ins, b.term]:
            to = [a for a in i.args if isinstance(a, Block)] + ([i.err] if i.err else [])
            for a in to:
                into[id(a)] = (b, a is i.args[1]) if i.op == "cbr" and i.args[1] is not i.args[2] and id(a) not in into else None
    into.pop(id(f.blocks[0]), None)
    facts = {}                                       # what the test in front of the present block says about a variable that it loaded
    swap, no = dict(lt="gt", gt="lt", le="ge", ge="le", eq="eq", ne="ne"), dict(lt="ge", ge="lt", gt="le", le="gt", eq="ne", ne="eq")
    loops = loops_of(f)
    heads = {id(l[0]): len(loops[id(l[0])]) for x in (loops or {}).values() for l in x}      # and how many loops they are in
    block, stores = {id(b): b for b in f.blocks}, {}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "store" and i.mode in ints:
                stores.setdefault(i.mode, []).append((b, i))
    alias = {x: x for x, _ in f.params if ("len", x) in pre and not any(i.op == "store" and i.mode == x for b in f.blocks for i in b.ins)}
    if alias:                                        # other variables for the same list
        gets = {}
        for b in f.blocks:
            ds = {i.dst.n: i for i in b.ins if i.dst}
            for i in b.ins:
                if i.op == "store" and i.mode not in ints and getattr(i.args[0], "v", 0) is not None:
                    d = ds.get(getattr(i.args[0], "n", None))
                    gets.setdefault(i.mode, set()).add(d.mode if d and d.op == "load" else None)
        for _ in range(3):
            for x, ys in gets.items():
                if len(ys) == 1 and (y := next(iter(ys))) in alias:
                    alias[x] = alias[y]
    apart = {}                                       # id of a block -> {variable: another name for it}, see twice()
    if f.given and loops is not None:
        apart = twice(f, ints)
    ends = {}                                        # block -> see compared()
    count = {}                                       # head of a loop -> its trips, as far as known in this round

    preds, thrown = {id(b): [] for b in f.blocks}, set()
    for b in f.blocks:
        for a in {id(a): a for a in b.term.args if isinstance(a, Block)}.values():
            preds[id(a)].append((b, None if b.term.op != "cbr" or b.term.args[1] is b.term.args[2] else a is b.term.args[1]))
        thrown |= {id(i.err) for i in b.ins if i.err}

    def arrive(b):
        """{variable: interval} on entry to b, whichever way it is reached; None: not reached yet"""
        if b is f.blocks[0] or id(b) in thrown:
            return {}
        if id(b) not in ways_new:                    # the same as the last time
            return dict(enter[id(b)]) if id(b) in reached else None
        ways_new.discard(id(b))
        reached.discard(id(b))
        ways = []
        for w, yes in preds[id(b)]:
            if id(w) in leave and (yes is None or possible(w, yes)):
                o = leave[id(w)]
                if yes is not None:
                    o = dict(o)
                    for x, (lo, hi) in test(w, yes).items():
                        a, z = o.get(x, TOP)
                        lo, hi = a if a > lo else lo, z if z < hi else hi
                        if lo <= hi:
                            o[x] = lo, hi
                ways.append(o)
        if not ways:
            return None
        reached.add(id(b))
        r = dict(ways[0])
        for o in ways[1:]:                           # what holds whichever way was taken
            for x, (lo, hi) in list(r.items()):
                if (v := o.get(x)) is None:
                    del r[x]
                elif v[0] < lo or v[1] > hi:
                    r[x] = v[0] if v[0] < lo else lo, v[1] if v[1] > hi else hi
        old = enter.get(id(b))
        if old is not None:
            for x in [x for x in r if x not in old]:
                del r[x]                             # once given up, for good
            for x, (lo, hi) in r.items():
                a, z = old[x]
                if lo < a or hi > z:
                    n = grown[id(b), x] = grown.get((id(b), x), 0) + 1
                    lo, hi = min(lo, a), max(hi, z)
                    r[x] = (lo, hi) if n <= (3 * heads[id(b)] if id(b) in heads else 40) else (near(lo) if lo < a else lo, far(hi) if hi > z else hi)
                else:
                    r[x] = a, z
            r = {x: v for x, v in r.items() if v != TOP}
        return r

    def learn(b):
        """{variable: interval} from the comparison that leads to block b"""
        w, yes = into.get(id(b)) or (None, None)
        return {} if w is None else test(w, yes)

    def compared(w):
        """The comparison at the end of w, if it is one of numbers: (it, [(variable that was loaded for it and not set since, that side, the other side, comparison)])"""
        if id(w) not in ends:
            defs = {i.dst.n: k for k, i in enumerate(w.ins) if i.dst}
            k = defs.get(getattr(w.term.args[0], "n", None))
            c, sides = w.ins[k] if k is not None else None, []
            if c is not None and c.op == "icmp" and c.args[0].ty == INT:
                for x, y, p in ((c.args[0], c.args[1], c.mode), (c.args[1], c.args[0], swap.get(c.mode))):
                    j = defs.get(getattr(x, "n", None))
                    if j is not None and w.ins[j].op == "load" and not any(i.op == "store" and i.mode == w.ins[j].mode for i in w.ins[j:]):
                        sides.append((w.ins[j].mode, x, y, p))
            else:
                c = None
            ends[id(w)] = c, sides
        return ends[id(w)]

    def test(w, yes):
        """What it says about variables that the jump at the end of w goes to its "yes" or "no" side"""
        t, (c, sides) = seen.get(id(w), {}), compared(w)
        if c is None:
            return {}
        if c.mode == "ult" and yes and isinstance(c.args[1], Const):
            return {x: (0, c.args[1].v - 1) for x, a, _, _ in sides if a is c.args[0]}
        if c.mode not in swap:
            return {}
        r = {}
        for name, x, y, p in sides:
            lim = (y.v, y.v) if isinstance(y, Const) else t.get(y.n)
            if lim is None:
                continue
            p = p if yes else no[p]
            if p == "ne":                            # cuts off an end
                a = t.get(x.n)
                if a and lim[0] == lim[1] and lim[0] in a and a[0] < a[1]:
                    r[name] = (a[0] + 1, a[1]) if lim[0] == a[0] else (a[0], a[1] - 1)
            elif p == "lt":
                r[name] = MIN, max(lim[1] - 1, MIN)
            elif p == "le":
                r[name] = MIN, lim[1]
            elif p == "gt":
                r[name] = min(lim[0] + 1, MAX), MAX
            elif p == "ge":
                r[name] = lim[0], MAX
            else:
                r[name] = lim
        return r

    def possible(w, yes):
        """Can the jump at the end of w go to its "yes" or "no" side, with the intervals known so far?"""
        t, c = seen.get(id(w), {}), compared(w)[0]
        if c is None:
            return True
        a, b = ((x.v, x.v) if isinstance(x, Const) else t.get(x.n) for x in c.args)
        if a is None or b is None:
            return True
        p = c.mode
        if p == "ult":
            return not (a[0] >= 0 and a[1] < b[0]) if not yes else not (a[0] >= 0 and b[0] >= 0 and a[0] >= b[1] or a[1] < 0 <= b[0])
        if p not in swap:
            return True
        p = p if yes else no[p]
        if p == "lt":
            return a[0] < b[1]
        if p == "le":
            return a[0] <= b[1]
        if p == "gt":
            return a[1] > b[0]
        if p == "ge":
            return a[1] >= b[0]
        return a[0] <= b[1] and b[0] <= a[1] if p == "eq" else not a[0] == a[1] == b[0] == b[1]

    def offset(a, defs, t):
        """(x, lo, hi) if the value a is the local x plus something between lo and hi"""
        d = None if isinstance(a, Const) else defs.get(a.n)
        if d is None or a.ty != INT:
            return None
        if d.op == "load":
            return d.mode, 0, 0
        if d.op == "fget":
            return field(d), 0, 0
        if d.op == "copy":
            return offset(d.args[0], defs, t)
        if d.op in ("iadd", "isub") and (d.mode != "wrap" or fits.get(id(d))):
            for p, q in ((d.args[0], d.args[1]), (d.args[1], d.args[0]))[:2 if d.op == "iadd" else 1]:
                o, r = offset(p, defs, t), (q.v, q.v) if isinstance(q, Const) else t.get(q.n)
                if o and r:
                    return (o[0], o[1] + r[0], o[2] + r[1]) if d.op == "iadd" else (o[0], o[1] - r[1], o[2] - r[0])
        return None

    def trips(loop):
        """How often the loop goes round at most, or None.  Enough: some test that every round passes compares a counter that always moves towards the limit."""
        head, body, back = loop
        if id(head) in count:
            return count[id(head)]
        count[id(head)] = best = None
        always = [b for x in body if (b := block[x]).term.op == "cbr" and not b.catches and all(x in f.dom[y] for y in back)]
        for b in always:
            c, yes, other = b.term.args
            if (id(yes) in body) == (id(other) in body) or id(b) not in seen:
                continue
            t, defs = seen[id(b)], {i.dst.n: i for i in b.ins if i.dst}
            d = defs.get(getattr(c, "n", None))
            if d is None or d.op != "icmp" or d.mode not in swap or d.args[0].ty != INT:
                continue
            p = d.mode if id(yes) in body else no[d.mode]
            e = defs.get(getattr(d.args[0], "n", None))
            if p == "ge" and e and e.op == "rt" and e.mode in ("pd_next", "set_next"):      # the size of a dict or set is watched
                best = LEN[1]
            for x, y, p in ((d.args[0], d.args[1], p), (d.args[1], d.args[0], swap[p])):
                o, lim = offset(x, defs, t), (y.v, y.v) if isinstance(y, Const) else t.get(y.n)
                if o is None or o[1:] != (0, 0) or lim is None or t.get(x.n) is None:
                    continue
                moves, every, halves = [], False, True
                for w, i in stores.get(o[0], ()):
                    if id(w) not in body:
                        continue
                    wdefs = {j.dst.n: j for j in w.ins if j.dst}
                    m = offset(i.args[0], wdefs, seen.get(id(w), {}))
                    moves.append(m[1:] if m and m[0] == o[0] else (0, 0))
                    every |= not w.catches and all(id(w) in f.dom[z] for z in back)
                    e = wdefs.get(getattr(i.args[0], "n", None))
                    halves &= bool(e and (e.op == "idiv" or e.op == "ishr") and isinstance(e.args[1], Const) and e.args[1].v >= (2 if e.op == "idiv" else 1)
                                   and offset(e.args[0], wdefs, seen.get(id(w), {})) == (o[0], 0, 0))
                if not every:
                    continue
                n, have = None, t[x.n]
                if p in ("lt", "le") and all(lo > 0 for lo, _ in moves):
                    n = (lim[1] + (p == "le") - have[0]) // min(lo for lo, _ in moves) + 2
                elif p in ("gt", "ge") and all(hi < 0 for _, hi in moves):
                    n = (have[1] + (p == "ge") - lim[0]) // min(-hi for _, hi in moves) + 2
                elif halves and (p == "gt" and lim[0] >= 0 or p == "ne" and lim == (0, 0) and have[0] >= 0):
                    n = 65
                elif p == "ne" and all(m == (-1, -1) for m in moves) and have[0] >= lim[1] and lim[0] == lim[1]:
                    n = have[1] - lim[0] + 1
                if n is not None:
                    n = max(n, 1)
                    best = n if best is None else min(best, n)
        count[id(head)] = best
        return best

    def often(b):
        """How often the block runs at most in one call, or None"""
        if loops is None:
            return None
        n = 1
        for l in loops.get(id(b), ()):
            m = trips(l)
            if m is None:
                return None
            n *= m
        return n

    def of(x):
        r = of_all(x)
        if r and x in now:
            lo, hi = max(r[0], now[x][0]), min(r[1], now[x][1])
            return (lo, hi) if lo <= hi else r       # not reached with these values
        return r

    def of_all(x):
        r = moving(x)
        if r and x in f.bound and id(present) not in heads:      # the counter of a range loop, in its body (at the test it can be one step further)
            (a, _), (_, z) = of(f.bound[x][0]) or (0, 0), of(f.bound[x][1]) or (0, 0)
            a, z = max(a, r[0]), min(z, r[1])
            return (a, z) if a <= z else r
        return r

    def moving(x):
        if apart:
            if id(present) not in f.dom:             # (after an exception, from any part)
                return TOP
            x = apart.get(id(present), {}).get(x, x)
        readers.setdefault(x, set()).add(id(present))
        r = val.get(x)
        if r and x in steps:                         # how often loops go round depends on many blocks, and on when it is asked
            again.add(id(present))
            down = up = few_down = few_up = 0
            for b, lo, hi in steps[x].values():
                n = often(b)
                if lo < 0:
                    if n is not None and -n * lo <= FAR or -lo > STEP:
                        down += -n * lo if n is not None else 2**70
                    else:
                        few_down = FAR
                if hi > 0:
                    if n is not None and n * hi <= FAR or hi > STEP:
                        up += n * hi if n is not None else 2**70
                    else:
                        few_up = FAR
            return max(r[0] - down - few_down, MIN), min(r[1] + up + few_up, MAX)
        return r

    def length(a, defs):
        d = defs.get(getattr(a, "n", None))
        return pre["len", alias[d.mode]] if d and d.op == "load" and d.mode in alias else LEN

    def fit(i, r, hard=True):
        """Notes whether the result r of i fits in 64 bits; -> what is left of r when it does"""
        ok = MIN <= r[0] and r[1] <= MAX
        fits[id(i)] = ok
        if not ok and hard:
            over.add(id(i))
        return r if ok else TOP if not hard else (min(max(r[0], MIN), MAX), max(min(r[1], MAX), MIN))

    def step(i):
        """The interval of an instruction's result (None: not reached yet)."""
        def get(a):
            return ((a.v, a.v) if isinstance(a, Const) else t.get(a.n)) if a.ty == INT else TOP
        o = i.op
        if o == "load":
            age[id(i)] = version.get(i.mode, 0)
            return of(i.mode)
        if o == "bget":
            return LIMITS.get(i.args[0].ty[1], TOP) if i.args[0].ty[1] != "u64" else TOP
        if o == "aget":
            return LIMITS.get(ARRAY[i.args[0].ty[1]], TOP) if i.args[0].ty[1] not in "LQ" else TOP
        if o == "fits":
            (a, b), (lo, hi) = get(i.args[0]) or (None, None), LIMITS[i.mode]
            if a is None:
                return None
            exact[id(i)] = lo <= a and b <= hi
            return min(max(a, lo), hi), max(min(b, hi), lo)
        if o == "fget":
            return fields.get(field(i), TOP)
        if o in ("lget", "llen") and id(i) in f.items:
            return f.items[id(i)]
        if o in ("blen", "llen"):
            return length(i.args[0], defs)
        if o == "index":                             # it was a valid index: so much is known about the variable from now on
            r, n = offset(i.args[0], defs, t), get(i.args[1]) or LEN
            if r and r[1] == r[2] and type(r[0]) is str and (l := root(i.args[0], defs)) and l.mode == r[0] and age[id(l)] == version.get(r[0], 0):
                old = of(r[0]) or TOP
                lo, hi = max(old[0], -n[1] - r[1]), min(old[1], n[1] - 1 - r[1])
                if lo <= hi:
                    now[r[0]] = lo, hi
            return 0, max(n[1] - 1, 0)
        if o in ("lcap", "ecount") or o == "rt" and i.mode in ("set_len", "rest_len"):
            return LEN
        if o == "b2i":
            return 0, 1
        if o == "cget":
            return 0, 255
        if o == "part":
            d = defs[i.args[0].n]
            return (post[d.mode] or {}).get(i.mode) if d.mode in post else TOP
        v = [get(a) for a in i.args if not isinstance(a, tuple)]
        if o == "call":
            args[id(i)] = [(r, offset(a, defs, t)) if a.ty == INT else None for a, r in zip(i.args, v)]
            args[id(i)] = [(length(a, defs), None) if is_list(a.ty) or is_buf(a.ty) else r for a, r in zip(i.args, args[id(i)])]
            return (post[i.mode] or {}).get(0) if i.mode in post else TOP
        if None in v:
            return None
        if o in ("iadd", "isub", "imul"):
            (a, b), (c, d) = v
            r = (a + c, b + d) if o == "iadd" else (a - d, b - c) if o == "isub" else (min(a * c, a * d, b * c, b * d), max(a * c, a * d, b * c, b * d))
            r = fit(i, r, i.mode != "wrap")
            exact[id(i)] = fits[id(i)]
            if id(i) in f.sure:
                over.discard(id(i))
                r = max(r[0], f.sure[id(i)][0]), min(r[1], f.sure[id(i)][1])
            return r
        if o == "rangelen":
            (a, b), (c, d), (e, g) = v
            r = max(d - a, 0) // max(e, 1) + 1 if e > 0 else max(b - c, 0) // max(-g, 1) + 1 if g < 0 else MAX + 1
            return (0, r) if r <= MAX else TOP
        if o in ("imod", "idiv"):
            (a, b), (c, d) = v
            exact[id(i)] = c > 0
            if o == "idiv" and a == MIN and c <= -1 <= d and i.mode != "nowrap":
                over.add(id(i))
            if c <= 0:
                return (c + 1 if c < 0 and c != MIN else MIN, d - 1 if d > 0 else 0) if o == "imod" and (c, d) != (0, 0) else TOP
            return (0, min(b, d - 1) if a >= 0 else d - 1) if o == "imod" else (min(a // c, a // d), max(b // c, b // d))
        if o == "iand":
            hi = [r[1] for r in v if r[0] >= 0]
            return (0, min(hi)) if hi else TOP
        if o in ("ior", "ixor") and v[0][0] >= 0 and v[1][0] >= 0:
            return 0, (1 << max(v[0][1], v[1][1]).bit_length()) - 1
        if o == "ishr" and 0 <= v[1][0] and v[1][1] < 64:
            return min(v[0][0] >> v[1][0], v[0][0] >> v[1][1]), max(v[0][1] >> v[1][0], v[0][1] >> v[1][1])
        if o == "ishl":
            a, b = v[1] if 0 <= v[1][0] and v[1][1] < 64 else (0, 63)
            r = min(v[0][0] << a, v[0][0] << b), max(v[0][1] << a, v[0][1] << b)
            ok = MIN <= r[0] and r[1] <= MAX
            exact[id(i)] = ok
            if not ok and i.mode == "trap":
                over.add(id(i))
            return r if ok else TOP
        if o == "rt" and i.mode == "pow_i" and v[1][0] >= 0 and v[1][1] < 64:
            m = max(-v[0][0], v[0][1], 1) ** v[1][1]
            if m <= MAX:
                return 0 if v[0][0] >= 0 else -m, m
        if o == "rt" and i.mode in OVER and id(i) not in f.sure:
            over.add(id(i))
        if o in ("copy", "select"):
            v = v[-2:]
            return min(r[0] for r in v), max(r[1] for r in v)
        return TOP

    def root(a, defs):
        """The `load` that offset() found"""
        d = defs[a.n]
        while d.op != "load":
            a = d.args[0]
            d = defs.get(getattr(a, "n", None))
            if d is None or d.op not in ("load", "copy", "iadd", "isub"):
                return None
        return d

    def never(i, defs, t):
        """Can the test of this `raiseif` not be true?"""
        d = defs.get(getattr(i.args[0], "n", None))
        if d is None or d.op != "icmp" or d.mode not in swap or d.args[0].ty != INT:
            return False
        a, b = ((x.v, x.v) if isinstance(x, Const) else t.get(x.n) for x in d.args)
        if a is None or b is None:
            return False
        return {"lt": a[0] >= b[1], "le": a[0] > b[1], "gt": a[1] <= b[0], "ge": a[1] < b[0], "eq": a[1] < b[0] or b[1] < a[0]}.get(d.mode, False)

    def widen(x, r):
        """x may also hold a value of the interval r; -> is that new?"""
        x = apart.get(id(present), {}).get(x, x)
        old = val.get(x)
        new = r if old is None else (min(r[0], old[0]), max(r[1], old[1]))
        if new == old:
            return False
        changes[x] = changes.get(x, 0) + 1
        if changes[x] > 40:                          # still growing: give up on the bound that moves
            new = MIN if old and new[0] < old[0] else new[0], MAX if old and new[1] > old[1] else new[1]
        val[x] = new
        again.update(readers.get(x, ()))
        return True

    def moved(x, b, i, lo, hi):
        """x = x + something between lo and hi, in block b; -> is that new?"""
        x = apart.get(id(b), {}).get(x, x)
        old = steps.setdefault(x, {}).get(id(i))
        new = (b, lo, hi) if old is None else (b, min(lo, old[1]), max(hi, old[2]))
        if new == old:
            return False
        changes[id(i)] = changes.get(id(i), 0) + 1
        if changes[id(i)] > 40:
            new = b, MIN if old and new[1] < old[1] else new[1], MAX if old and new[2] > old[2] else new[2]
        steps[x][id(i)] = new
        again.update(readers.get(x, ()))
        return True

    def tell(b):
        """Something that blocks after b look at has changed"""
        again.update(after[id(b)])
        ways_new.update(after[id(b)])
    seen = {}                                        # block -> intervals of its temps in the last round
    fits, now, present = {}, {}, None
    enter, leave, grown = {}, {}, {}                 # block -> what is known about variables when it begins and ends
    # A visit of a block finds the same as the last one unless something it looked at has changed: only the blocks in `again` are visited.
    again, ways_new, reached = set(block), set(block), set()        # ways_new: where arrive() must look again; reached: where it found a way
    readers = {}                                     # local -> the blocks that used its interval
    after = {k: [id(a) for a in nexts(b)] for k, b in block.items()}
    visits = {}                                      # block -> what the last visit found
    all_known = {}
    rounds = 0
    out = Facts()
    while True:
        changed = False
        count.clear()
        for b in f.blocks:
            if EVERY:
                ways_new.add(id(b))
            elif id(b) not in again:
                continue
            again.discard(id(b))
            present, now = b, arrive(b)
            if now is None:
                visits.pop(id(b), None)
                continue
            if now != enter.get(id(b)):
                enter[id(b)], changed = dict(now), True
            exact, over, args, tests, puts = {}, set(), {}, set(), {}
            visit = visits[id(b)] = Visit(exact, over, args, tests, puts)
            facts = learn(b)
            before = seen.get(id(b))
            t, defs, age, version = {}, {}, {}, {}
            seen[id(b)] = t
            for i in b.ins:
                if i.dst:
                    defs[i.dst.n] = i
                    if i.dst.ty == INT:
                        t[i.dst.n] = all_known[id(i)] = step(i)
                    elif i.op == "call":
                        step(i)
                elif i.op == "call":
                    step(i)
                elif i.op == "fset":
                    a = i.args[1]
                    r = (a.v, a.v) if isinstance(a, Const) else t.get(a.n)
                    if a.ty == INT and r:
                        puts.setdefault(field(i), []).append((r, offset(a, defs, t), i))
                elif i.op == "raiseif":
                    if never(i, defs, t):
                        tests.add(id(i))
                    elif i.args[2].v == "native int overflow":
                        over.add(id(i))
                    c = defs.get(getattr(i.args[0], "n", None))
                    if c and c.op == "icmp" and c.mode in swap and c.args[0].ty == INT:      # from here on the test is false
                        r, lim = offset(c.args[0], defs, t), c.args[1].v if isinstance(c.args[1], Const) else None
                        if r and lim is not None and r[1] == r[2] and type(r[0]) is str and (l := root(c.args[0], defs)) and l.mode == r[0] and age[id(l)] == version.get(r[0], 0) \
                                and c.mode in ("lt", "gt", "le", "ge"):
                            old = of(r[0]) or TOP
                            lo, hi = {"lt": (lim, MAX), "le": (lim + 1, MAX), "gt": (MIN, lim), "ge": (MIN, lim - 1)}[c.mode]
                            lo, hi = max(old[0], lo - r[1]), min(old[1], hi - r[1])
                            if lo <= hi:
                                now[r[0]] = lo, hi
                elif i.op == "store" and i.mode in ints:
                    a, x = i.args[0], i.mode
                    known = facts.pop(x, None)
                    now.pop(x, None)
                    version[x] = version.get(x, 0) + 1
                    r = (a.v, a.v) if isinstance(a, Const) else t[a.n]
                    if r is not None and r != TOP:
                        now[x] = r
                    if isinstance(a, Const):
                        changed |= widen(x, r)
                        continue
                    o = offset(a, defs, t)
                    if o and o[0] == x and t[a.n]:
                        if o[1:] == (0, 0):
                            continue
                        lo, hi = o[1:]
                        if known and lo == hi and abs(lo) <= STEP and (known[1] <= LEN[1] if lo > 0 else known[0] >= -LEN[1]):       # a test in front keeps it from running away
                            changed |= widen(x, t[a.n])
                        else:
                            changed |= moved(x, b, i, lo, hi)
                        continue
                    if t[a.n] is not None:
                        changed |= widen(x, t[a.n])
            if now != leave.get(id(b)):
                leave[id(b)], changed = now, True
                tell(b)
            if b.term.op == "ret":
                rs = [((a.v, a.v) if isinstance(a, Const) else t.get(a.n)) if a.ty == INT else TOP for a in b.term.args]
                if None not in rs:
                    visit.ret = rs
            if t != before:                          # what other blocks learned from this one must be up to date too
                changed = True
                tell(b)
        if not changed:
            break
        rounds += 1
        if rounds > 200:                             # blocks that are never reached may go round in circles
            f.known.update(all_known)
            return None
    f.known.update(all_known)
    exact, over, args, tests, puts, ret = {}, set(), {}, set(), {}, None
    for b in f.blocks:
        if v := visits.get(id(b)):
            exact.update(v.exact)
            over |= v.over
            args.update(v.args)
            tests |= v.tests
            for k, rs in v.puts.items():
                puts.setdefault(k, []).extend(rs)
            if v.ret is not None:
                ret = v.ret if ret is None else [(min(p[0], q[0]), max(p[1], q[1])) for p, q in zip(ret, v.ret)]
    out.over, out.args, out.tests, out.puts = over, args, tests, puts
    out.ret = None if ret is None else dict(enumerate(ret))
    out.never = {k for k, ok in exact.items() if ok} | tests
    count.clear()
    out.trips = [(h, trips((h, *l)) if loops is not None else None) for h, *l in {id(l[0]): l for x in (loops or {}).values() for l in x}.values()]
    if loops is None:
        out.trips = [(f.blocks[0], None)]
    if apply:
        for b in f.blocks:
            for i in b.ins:
                if i.op == "fits" and exact.get(id(i)):
                    i.op, i.mode, i.err = "copy", None, None
                if i.mode == "trap" and exact.get(id(i)):
                    i.mode, i.err = "wrap" if i.op == "ishl" else "nowrap", None
            if tests:
                b.ins = [i for i in b.ins if id(i) not in tests]
    return out


def twice(f, ints):
    """A function with a premise has its body twice (assume.py), and what is found out about a variable in one of them should not count for the other.
    -> {id of a block of the first: {variable: another name}}, for the variables whose values neither come into it nor leave it"""
    from .parallel import lives
    live, out = lives(f), {}
    for at, _ in f.given:
        inside = [b for b in f.blocks if id(at) in f.dom.get(id(b), ()) and b is not f.fault]      # (the jumps to f.fault are not in the graph: it is reached from anywhere)
        ids = {id(b) for b in inside}
        if id(at) not in ids:
            continue
        shared = {i.mode for i in f.fault.ins if i.op == "load"}.union(live[id(at)], *(live[id(s)] for b in inside for s in nexts(b) if id(s) not in ids))
        new = {i.mode: f"{i.mode}@{id(at)}" for b in inside for i in b.ins if i.op == "store" and i.mode in ints and i.mode not in shared}
        for k in ids:
            out[k] = {**out.get(k, {}), **new}
    return out


def check_ranges(f):
    """For testing: an AssertionError when a number is not in the interval that ranges() gave for it"""
    for b in f.blocks:
        new = []
        for i in b.ins:
            new.append(i)
            r = f.known.get(id(i))
            if i.dst and i.dst.ty == INT and r and r != TOP:
                if f.fault not in f.blocks:
                    f.blocks.append(f.fault)
                for p, v in (("lt", r[0]), ("gt", r[1])):
                    if v not in (MIN, MAX):
                        c = f.temp(BOOL)
                        new += [Instr("icmp", [i.dst, Const(v, INT)], c, p, None, i.line),
                                Instr("raiseif", [c, Const("AssertionError", CSTR), Const(f"wrong range: line {i.line}: {i.op} is not in {r[0]}..{r[1]}", CSTR)], None, None, f.fault, i.line)]
        b.ins = new


# change the list that is their first argument, and nothing else that a program can see
CHANGE = {"list_grow", "pop", "extend", "list_insert", "list_gone", "list_front", "list_del", "set_slice", "set_two", "set_part", "sort", "sort_by", "heap", "reverse"}
FRESH = {"list_new", "list_repeat", "slice", "slice_two"}
FLAGS = {"stale", "epoch", "given"}                  # only look at a number


def items(f, funcs):
    """Uses what is known about the items of a list (assume.py): the interval of what is read from it, and indices that need no test.

    That holds as long as nothing writes to a list that may be the same one: it is a parameter that is never assigned to, and what is written to are lists that were made in
    this function, or parameters of which the test in front made sure that they are other lists: facts[None] = the pairs that it compared."""
    if not f.given:
        return
    from .parallel import lives
    loops_of(f)                                      # (finds f.dom)
    live = lives(f)
    params, sets, line = dict(f.params), {}, {}
    defs = {i.dst.n: i for b in f.blocks for i in b.ins if i.dst}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "store" and not (isinstance(i.args[0], Const) and i.args[0].v is None):
                sets.setdefault(i.mode, []).append(i.args[0])

    def origins(v, seen=()):
        """Where a list comes from: names of parameters, "new", or None for anything"""
        d = defs.get(getattr(v, "n", None))
        if d is None:
            return {None}
        if d.op == "load":
            if d.mode in seen:
                return set()
            r = {d.mode} if d.mode in params else set()
            for w in sets.get(d.mode, ()):
                r |= origins(w, (*seen, d.mode))
            return r
        if d.op in ("copy", "chkty"):
            return origins(d.args[0], seen)
        return {"new"} if d.op == "rt" and d.mode in FRESH else {None}

    def quiet(name, seen=()):
        """Does a function that is called write to no list?"""
        g = funcs.get(name)
        return g is not None and name not in seen and not any(i.op in ("lset", "lsetlen", "gencall") or changes_lists(i) and not (i.op == "rt" and i.mode in FLAGS) or i.op == "release" and not tame(i.args[0].ty) or i.op == "call" and not quiet(i.mode, (*seen, name))
                                                             for b in g.blocks for i in b.ins)

    def tame(t):
        """Can an object of this type go away without running code?"""
        return t in (STR, INT, FLOAT, BOOL) or isinstance(t, tuple) and t[0] in ("list", "dict", "set", "tuple", "opt") and all(map(tame, t[1:]))
    for at, facts in f.given:
        inside = [b for b in f.blocks if id(at) in f.dom.get(id(b), ()) and b is not f.fault]
        tested = facts.get(None, ())

        def same(x, hit):
            """May the parameter x be one of these lists?"""
            return any(y == x or y in params and tuple(sorted((x, y))) not in tested and not (is_list(params[x]) and is_list(params[y]) and params[x] != params[y]) for y in hit)
        facts = {x: r for x, r in facts.items() if x is not None and (x if type(x) is str else x[1]) not in sets}
        for b in inside:
            for i in b.ins:
                if not facts:
                    break
                hit = None                           # the lists that may be changed; {None}: any
                if i.op in ("lset", "lsetlen") or i.op == "rt" and i.mode in CHANGE:
                    hit = origins(i.args[0])
                    if i.op == "lset" and is_list(i.args[0].ty) and i.args[0].ty[1] != INT:
                        hit = None
                elif i.op == "release":
                    hit = None if tame(i.args[0].ty) else {None}
                elif i.op == "call":
                    hit = None if quiet(i.mode) else {None}
                elif i.op in ("vrt", "gencall") or i.op == "rt" and i.mode not in PURE_RT | MAKES | FLAGS:
                    hit = {None}
                if hit:
                    size = i.op != "lset"            # (a new item in a place that is there: every list is as long as before)
                    facts = {} if None in hit else {x: (lo, hi, frozenset(y for y in ys if not (size and same(y, hit)))) for x, (lo, hi, ys) in facts.items() if not (same(x, hit) if type(x) is str else size and same(x[1], hit))}
        if not facts:
            continue
        reads = {}                                   # an int that was read from one of these lists -> the fact
        early, ours = live[id(at)], {}               # variables that may be read here with a value from before; what is stored here
        for b in inside:
            for i in b.ins:
                if i.op == "store":
                    ours.setdefault(i.mode, []).append(i.args[0])

        def fact(v, seen=()):
            """What is known about the number v, if it always comes from such a list"""
            d = defs.get(getattr(v, "n", None))
            if d is None:
                return None
            if d.op == "lget":
                return reads.get(id(d))
            if d.op == "copy":
                return fact(d.args[0], seen)
            if d.op == "load" and d.mode not in early and d.mode not in seen and ours.get(d.mode):
                rs = {fact(w, (*seen, d.mode)) for w in ours[d.mode]}
                return rs.pop() if len(rs) == 1 else None
            return None

        def the(v):
            """The parameter that this list is, or None"""
            o = origins(v)
            return next(iter(o)) if len(o) == 1 else None
        for b in inside:
            for i in b.ins:
                if i.op == "lget" and i.dst.ty == INT:
                    x = the(i.args[0])
                    if x in facts:
                        reads[id(i)] = facts[x]
                        f.items[id(i)] = facts[x][:2]
                elif i.op == "llen" and ("len", the(i.args[0])) in facts:
                    f.items[id(i)] = facts["len", the(i.args[0])][:2]
        for b in inside:
            for i in b.ins:
                if i.op != "index" or not isinstance(i.args[1], Temp):
                    continue
                r, n = fact(i.args[0]), defs.get(i.args[1].n)
                if r and r[0] >= 0 and n is not None and n.op == "llen" and the(n.args[0]) in r[2] - sets.keys():
                    i.op, i.args, i.mode, i.err = "copy", i.args[:1], None, None


def keep_lists(funcs):
    """Names of the functions that change neither the length nor the rows of any list, directly or in a call."""
    good = {n for n, f in funcs.items() if not any(changes_lists(i) for b in f.blocks for i in b.ins)}
    while True:
        bad = {n for n in good if any(i.op == "call" and i.mode not in good for b in funcs[n].blocks for i in b.ins)}
        if not bad:
            return good
        good -= bad


# make something new, or look at something, without running code of the user
MAKES = {"tuple_of", "list_new", "list_repeat", "argc", "unbox_int", "unbox_float", "unbox_bool", "box_int", "box_float", "maybe_float", "box_bool", "box_none", "chr", "char", "str_int", "str_float", "str_cat", "slice",
         "str_int_", "str_float_", "dict_new", "set_new", "new", "buf_get", "buf_put", "pd_next", "pd_key", "pd_val", "set_next", "isa", "mismatch"}


def changes_lists(i):
    return i.op in ("lsetlen", "vrt") or i.op == "rt" and i.mode not in PURE_RT | MAKES or i.op in ("lset", "fset", "eset") and is_ref(i.args[-1].ty)


def version_loops(f, harmless=()):
    """Bounds checks of an innermost range loop, tested once in front of it.

    For accesses xs[v + c + ...] or rows[r][v + c + ...], where v is the loop
    variable and nothing in the loop changes the lists or the other terms, a few
    tests beforehand tell whether every index is valid.  If so a copy of the loop
    without those checks runs; otherwise the original, so errors appear exactly
    where they should.  Likewise for sums: s += v with v in a known interval
    cannot overflow if s starts small and the loop is not too long."""
    for L in f.loops:
        ins = [i for b in L.blocks for i in b.ins]
        if any(changes_lists(i) or i.op == "release" or i.op == "call" and i.mode not in harmless or i.op == "rt" and i.mode not in PURE_RT for i in ins):
            continue
        stored = {i.mode for i in ins if i.op == "store"}
        defs = {i.dst.n: i for i in ins if i.dst}

        def of(v):
            return None if isinstance(v, Const) else defs[v.n]

        def simple(v):
            """A constant or a variable the loop leaves alone."""
            if isinstance(v, Const):
                return v.v
            d = of(v)
            return d.mode if d.op == "load" and d.mode not in stored else None

        def linear(v, var):
            """(base, ((sign, term), ...), instructions) of base + term...; base is the loop variable if var, else simple."""
            d = of(v)
            if var and d and d.op == "load" and d.mode == L.var:
                return L.var, (), []
            if not var and simple(v) is not None:
                return simple(v), (), []
            if not d or d.op not in ("iadd", "isub") or d.mode not in ("trap", "nowrap"):
                return None
            a, b = d.args
            for x, y in ((a, b), (b, a))[:2 if d.op == "iadd" else 1]:
                r, o = linear(x, var), simple(y)
                if r and o is not None:
                    return r[0], r[1] + ((1 if d.op == "iadd" else -1, o),), r[2] + [d]

        def lst(v):
            """("var", name) or ("row", list, base, terms) for a list the loop does not change."""
            d = of(v)
            if d is None:
                return None
            if d.op == "load":
                return None if d.mode in stored else ("var", d.mode)
            if d.op == "chkty":                      # a row: its type is tested once as well
                r = lst(d.args[0])
                if r and r[0] != "var":
                    tests[r] = d
                    used.append((d, None))
                    return r
                return None
            if d.op == "fget":                       # a field of an object the loop leaves alone (it changes no field that holds a list, see changes_lists)
                o = of(d.args[0])
                if o and o.op == "load" and o.mode not in stored and is_ref(d.dst.ty) and head(d.dst.ty) in ("list", "array"):
                    r = "field", o.mode, d.mode
                    fields[r] = d.dst.ty
                    return r
                return None
            if d.op == "lget":
                k, outer = of(d.args[1]), lst(d.args[0])
                r = outer and k and k.op == "index" and linear(k.args[0], False)
                if r and length_of(k.args[1]) == outer:
                    used.append((k, r))
                    return "row", outer, r[0], r[1]

        def length_of(n):
            d = of(n)
            if d and d.op == "blen":
                xs = lst(d.args[0])
                return xs and ("dim", xs, d.mode)
            return lst(d.args[0]) if d and d.op == "llen" else None
        drop, safe, wanted, tests, fields, used = set(), set(), {}, {}, {}, []
        for i in ins:
            if i.op == "index":
                used = []
                xs, r = length_of(i.args[1]), linear(i.args[0], True)
                if xs and r:
                    wanted[xs, r[1]] = None
                    for k, r in [*used, (i, r)]:
                        drop.add(id(k))
                        safe |= set(map(id, r[2])) if r else set()
                r = xs and not r and i.mode == "buf" and linear(i.args[0], False)
                if r:                                # the same in every round
                    wanted[xs, r[1], r[0]] = None
                    drop.add(id(i))
                    safe |= set(map(id, r[2]))
        # ---- sums
        sums, most = {}, 0
        for x in stored:
            adds = []
            for i in ins:
                if i.op == "store" and i.mode == x:
                    d = of(i.args[0])
                    if not d or d.op not in ("iadd", "isub") or d.mode != "trap" or not d.args:
                        break
                    a, v = d.args
                    if isinstance(a, Const) or not (of(a).op == "load" and of(a).mode == x):
                        a, v = (v, a) if d.op == "iadd" else (a, v)
                    r = (v.v, v.v) if isinstance(v, Const) else f.known.get(id(of(v)))
                    if isinstance(a, Const) or not (of(a).op == "load" and of(a).mode == x) or not r or max(-r[0], r[1]) > 2**48:
                        break
                    adds.append((d, max(-r[0], r[1])))
            else:
                if adds:
                    sums[x] = adds
                    most = max(most, sum(m for _, m in adds))
        if not wanted and not sums:
            continue
        safe |= {id(d) for a in sums.values() for d, _ in a}
        # ---- the tests, each in a block between `pre` and the loop; a failing one leads to the original
        twin = {id(b): Block(b.name + "_f", cold=b.cold, caught=b.caught, catches=b.catches) for b in L.blocks}
        guards, line = [], L.head.ins[0].line
        made, loads = {}, {}

        def block():
            guards.append(Block(f"guard_{L.head.name}_{len(guards)}"))
            loads.clear()

        def emit(op, args, ty, mode=None):
            d = f.temp(ty)
            guards[-1].ins.append(Instr(op, args, d, mode, None, line))
            return d

        def load(x):
            if type(x) is int:
                return Const(x, INT)
            if x not in loads:
                loads[x] = emit("load", [], f.locals[x], x)
            return loads[x]

        def require(lo, hi, xs, terms):
            if isinstance(xs, Const):
                n = xs
            elif isinstance(xs, tuple):
                n = emit("blen", [load(xs[0])], INT, xs[1])
            else:
                n = emit("llen", [load(xs)], INT, "null")  # the variable may still be unset (null) on some paths
            c = emit("inrange", [load(lo), load(hi), n, *((Const(s, INT), load(t)) for s, t in terms)], BOOL)
            guards[-1].term = Instr("cbr", [c, None, L.head])
            block()

        def place(xs):
            """The local that holds the list xs, after its own tests."""
            if xs[0] == "var":
                return xs[1]
            if xs[0] == "dim":
                return place(xs[1]), xs[2]
            if xs[0] == "field" and xs not in made:
                o = load(xs[1])
                guards[-1].term = Instr("cbr", [emit("isnull", [o], BOOL), L.head, None])
                block()
                v = emit("fget", [load(xs[1])], fields[xs], xs[2])
                x = made[xs] = f"$row{len(f.locals)}"
                f.locals[x] = v.ty
                guards[-1].ins.append(Instr("store", [v], mode=x))
                guards[-1].term = Instr("cbr", [emit("isnull", [v], BOOL), L.head, None])
                block()
                if xs in tests:
                    d, v = tests[xs], load(x)
                    good = emit("typeis", [v, *(emit("konst", [], a.ty, of(a).mode) for a in d.args[1:])], BOOL, d.mode)
                    guards[-1].term = Instr("cbr", [good, None, L.head])
                    block()
            if xs not in made:
                _, outer, base, terms = xs
                o = place(outer)
                require(base, base, o, terms)
                k = load(base)
                for s, t in terms:
                    k = emit("iadd" if s > 0 else "isub", [k, load(t)], INT, "nowrap")
                x = made[xs] = f"$row{len(f.locals)}"
                l = load(o)
                row = emit("lget", [l, k], l.ty[1])
                if xs in tests:
                    d = tests[xs]
                    good = emit("typeis", [row, *(emit("konst", [], a.ty, of(a).mode) for a in d.args[1:])], BOOL, d.mode)
                    guards[-1].term = Instr("cbr", [good, None, L.head])
                f.locals[x] = l.ty[1]
                guards[-1].ins.append(Instr("store", [row], mode=x))
                if xs in tests:
                    block()
            return made[xs]
        block()
        for xs, terms, *base in wanted:
            require(*(base * 2 or (L.mn, L.mx)), place(xs), terms)
        if sums:
            require(L.mn, L.mx, Const(2**62 // max(most, 1), INT), ())
            for x in sums:
                require(x, x, Const(MAX, INT), ((1, 2**62),))
        for g, n in zip(guards, guards[1:] + [None]):
            if n:
                g.term.args[g.term.args.index(None)] = n
        guards[-1].term = Instr("br", [twin[id(L.head)]])
        # ---- the copy
        for b in L.blocks:
            t, new = {}, twin[id(b)]
            ren = lambda a: tuple(map(ren, a)) if isinstance(a, tuple) else t[a.n] if isinstance(a, Temp) else twin.get(id(a), a) if isinstance(a, Block) else a
            for i in b.ins:
                if i.op == "raiseif" and (d := of(i.args[0])) and d.op == "isnull" and lst(d.args[0]) in made:       # (tested in front)
                    continue
                args = [ren(a) for a in i.args]
                if i.dst:
                    t[i.dst.n] = f.temp(i.dst.ty)
                if i.op == "fget" and lst(i.dst) in made:
                    new.ins.append(Instr("load", [], t[i.dst.n], made[lst(i.dst)], None, i.line))
                    continue
                c = Instr(i.op, args, i.dst and t[i.dst.n], i.mode, i.err and twin.get(id(i.err), i.err), i.line, other=i.other)
                if id(i) in drop:
                    c.op, c.args, c.err = "copy", args[:1], None
                elif id(i) in safe:
                    c.mode, c.err = "nowrap", None
                new.ins.append(c)
            new.term = Instr(b.term.op, [ren(a) for a in b.term.args], line=b.term.line)
        L.pre.term.args = [guards[0] if a is L.head else a for a in L.pre.term.args]
        at = next(k for k, b in enumerate(f.blocks) if b is L.blocks[0])
        f.blocks[at:at] = guards + [twin[id(b)] for b in L.blocks]


def fill_sets(f):
    """The result of an operator on two frozenset[int] may be a set without a table (rt_set.c).  Compiled functions pass it around as it is; before anybody else gets it, it is completed."""
    FS = ("frozenset", INT)

    def later(i):
        return i.op in ("call", "part") or i.op == "rt" and i.mode in ("fs_op", "o_fs_op") or i.op == "load" and i.mode in bare or i.op == "copy" and any(isinstance(a, Temp) and a.n in temps for a in i.args)
    if not any(i.dst and i.dst.ty == FS for b in f.blocks for i in b.ins):
        return
    bare = {x for x, t in f.params if t == FS}       # the locals and temporaries that may be such sets
    while True:
        n, temps = len(bare), set()
        for b in f.blocks:
            for i in b.ins:
                if i.dst and i.dst.ty == FS and later(i):
                    temps.add(i.dst.n)
                elif i.op == "store" and isinstance(i.args[0], Temp) and i.args[0].n in temps:
                    bare.add(i.mode)
        if len(bare) == n:
            break
    for b in f.blocks:
        out, done, give = [], set(), {i.args[-1].n for i in b.ins if i.op == "rt" and i.mode in ("gil_give", "gil_put")}        # (gil_give completes it)
        for i in [*b.ins, b.term]:
            if not (i.op == "copy" and i.dst.n in give or i.op in ("store", "retain", "release", "call", "same") or i.op == "rt" and i.mode.removeprefix("o_")[:3] == "fs_" or i.op == "rt" and i.mode in ("o_drop", "gil_give", "gil_put") or i.op == "copy" and i.dst.ty == FS or i.op == "ret" and not f.entry):
                for a in {y.n: y for x in i.args for y in (x if isinstance(x, tuple) else (x,)) if isinstance(y, Temp) and y.n in temps}.values():
                    if a.n not in done:
                        done.add(a.n)
                        out.append(Instr("rt", [a], None, "o_fs_fill" if f.name.endswith("$o") else "fs_fill", None, i.line))       # ($o: runs without the GIL, free.py)
            out.append(i)
        b.ins = out[:-1]
    for b in f.blocks:                               # without the GIL: all of $o, and what comes after gil_go in $free
        modes = [i.mode for i in b.ins if i.op == "rt"] if f.name.endswith("$o") or f.name.endswith("$free") and b.name == "go" else []
        if "fs_fill" not in modes[modes.index("gil_go") if "gil_go" in modes else 0:]:
            continue
        raise AssertionError(f"{f.name}: fs_fill needs the GIL")
