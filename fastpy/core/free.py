"""Functions of numbers run without the GIL when Python has other threads, so that these go on meanwhile.

What has to hold is `thread_safe` (theorems/threads.py, library/threads.lean): the call touches nothing that another thread could see or change, only numbers and the lists and
objects that it has made itself; and what it is given, if it only reads that.  What runs without the GIL is a copy (parallel.Quiet) that makes these in memory of its own (rt_own.c), and of what is given
it gets a copy, made before the GIL goes.  It sets no exception but just fails;
then nothing has left the call, and the ordinary function runs with the GIL and raises what it should.

Letting go of the GIL is only worth it if it takes long enough: another thread may keep it for 5 ms.  So rt_par.c remembers how long the function took the last time."""
import zlib

from .ir import BOOL, INT, NONE, OBJ, Block, Const, Func, Instr, head, is_buf, is_ref
from .parallel import Quiet

TEXTS = {"o_str_int", "o_str_float", "o_str_cat", "o_slice", "o_format", "o_binop", "o_sort", "o_sort_by", "o_str_obj"}      # those that make strings, and sorting
SITES, SOLO = 4096, 1 << 20                                         # (rt_par.c)


HEAVY = {"sort", "sort_by", "bytes_has", "byte_in", "bytes_of", "set_slice", "set_part", "slice_two", "set_two", "to_list", "slice", "extend", "list_repeat", "binop", "list_find", "list_count", "find_int", "find_float", "dict_copy", "dict_update", "set_copy", "frozen_new", "fs_op", "fs_cmp", "rich"}


def long(f):
    """Does it have a loop, or something that looks at a whole string or list?"""
    if any(i.op == "rt" and i.mode in HEAVY or i.op == "vrt" and i.mode == "method" for b in f.blocks for i in b.ins):
        return True
    seen, on, todo = set(), set(), [(f.blocks[0], False)]
    while todo:
        b, out = todo.pop()
        if out:
            on.discard(id(b))
            continue
        if id(b) in on:
            return True
        if id(b) in seen:
            continue
        seen.add(id(b))
        on.add(id(b))
        todo.append((b, True))
        todo += [(a, False) for a in b.term.args if isinstance(a, Block)]
    return False


def free(funcs, names, classes, key="", table=None):
    """-> names of the functions that run without the GIL, {name: [(line, why not)]} of others, and the names of all that change nothing they are given"""
    from ..theorems import rules as theorems
    from ..theorems import threads
    from . import region
    done, new, why, reads, shared = [], {}, {}, set(), {}
    table = {} if table is None else table
    texts = {k: key for key, k in table.items() if key[:2] in (("const", "str"), ("const", "bytes"))}
    fixed = {k: lambda k=k: table.setdefault(("fixed", texts[k][1], texts[k][2]), len(table)) for k in texts}
    for n in names:
        e = funcs.get(n + "$entry")
        if funcs.get(n) is None or e is None or not funcs[n].blocks:
            continue
        p = threads.Proof(n, funcs, classes, table, shared)
        if not p.why:
            reads.add(n)
        calls = [i for b in e.blocks for i in b.ins if i.op == "call" and i.mode == n]
        if p.why or any(l.f.maybe or l.f.quiet for l in p.looks.values()) or len(calls) != 1:
            why[n] = p.why or [(0, "its compiled form is not made for that")]
            continue
        if not any(long(l.f) or g in l.calls for g, l in p.looks.items()) and not recursive(p.looks):
            continue                                 # (it is over at once)
        for g, l in p.looks.items():
            if g + "$o" not in new:
                q = Quiet(g + "$o", l.f.params, l.f.ret, l.f, l.cold, threads.TWINS, fixed, l.texts)
                q.blocks(l.f.blocks)
                new[g + "$o"] = o = uncounted(q.finish())
                for i in (i for b in o.blocks for i in b.ins if i.op == "rt" and i.mode == "o_new"):           # how many fields it has, if that is known
                    i.args.append(Const(len(classes[i.dst.ty[1]].fields) if isinstance(i.dst.ty, tuple) and i.dst.ty[1] in classes else 0, INT))
        records = [next(i.args[0] for b in e.blocks for i in b.ins if i.dst is a) for a, (_, t) in zip(calls[0].args, funcs[n].params) if is_buf(t)]
        new[n + "$free"] = either(funcs[n], n, zlib.crc32(f"{key}:{n}".encode()) % SITES + SOLO * any(makes(new[g + "$o"]) for g in p.looks))
        calls[0].mode = n + "$free"
        calls[0].args = [*calls[0].args, *records]
        done.append(n)
    parts = 0
    if theorems.proved("region"):
        makers = region.makers(new)
        parts = sum(region.give_back(f, classes, makers) for n, f in new.items() if n.endswith("$o"))
    funcs.update(new)
    return done, why, reads, parts


def own(funcs, names, classes, table):
    """The functions that will get a copy with memory of its own, and make objects or call others that do"""
    from ..theorems import threads
    new = {n for n, f in funcs.items() if any(i.op == "rt" and i.mode == "new" or i.op == "tuple" for b in f.blocks for i in b.ins)}
    out, looks, shared = set(), [], {}
    for n in names if new else ():
        if funcs.get(n) is not None and funcs[n].blocks and n not in out:
            p = threads.Proof(n, funcs, classes, table, shared, True)
            if not p.why:
                out |= set(p.looks)
                looks.append(p.looks)
    more = True
    while more:
        more = False
        for l in looks:
            for g in l:
                if g not in new and any(c in new for c in l[g].calls):
                    new.add(g)
                    more = True
    return out & new


def makes(f):
    """Does it make objects?  Then its copy may be faster even if nothing else runs meanwhile (SOLO in rt_par.c)"""
    return any(i.op == "rt" and (i.mode in ("o_new", "o_tuple") or i.mode in TEXTS or i.mode[:2] in ("s_", "y_")) for b in f.blocks for i in b.ins)


def uncounted(f):
    """Nobody counts the references to None, nor those to the fixed strings"""
    fixed = {i.dst.n for b in f.blocks for i in b.ins if i.op == "konst"}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "copy" and getattr(i.args[0], "n", None) in fixed:
                fixed.add(i.dst.n)
        b.ins = [i for i in b.ins if i.op != "retain" or getattr(i.args[0], "n", None) not in fixed]
    return f


def recursive(looks):
    def back(n, path):
        return n in path or any(back(g, (*path, n)) for g in looks[n].calls)
    return any(back(n, ()) for n in looks)


def either(f, n, site):
    views = {x: f"$view_{x}" for x, t in f.params if is_buf(t)}            # the records behind the buffers, see buf_get
    w = Func(n + "$free", [*f.params, *((v, OBJ) for v in views.values())], f.ret)
    w.locals = dict(w.params)
    given = [x for x, t in f.params if is_ref(t) or is_buf(t)]
    ask, go, back, failed, plain, bad, undo = (Block(x, cold=x in ("failed", "bad", "undo")) for x in ("ask", "go", "back", "failed", "plain", "bad", "undo"))
    w.locals["$since"] = INT
    several = f.ret[1:] if head(f.ret) == "rec" else ()
    for k, t in enumerate(several):
        w.locals[f"$got{k}"] = t
    if f.ret != NONE and not several:
        w.locals["$got"] = f.ret

    def emit(b, op, args, ty, mode=None, err=None):
        d = w.temp(ty) if ty != NONE else None
        b.ins.append(Instr(op, args, d, mode, err))
        return d

    def load(b, x):
        return emit(b, "load", [], w.locals[x], x)
    since = emit(ask, "rt", [Const(site, INT)], INT, "gil_ask" if given else "gil_drop")
    emit(ask, "store", [since], NONE, "$since")
    ask.term = Instr("cbr", [emit(ask, "icmp", [since, Const(0, INT)], BOOL, "ne"), go, plain])
    copies = {}
    for x, t in f.params if given else ():           # all of it in one moment, as nobody else can have the GIL before gil_go
        if x in views:
            copies[x] = emit(go, "bufval", [emit(go, "rt", [load(go, views[x]), Const(site, INT)], OBJ, "o_view", undo)], t)
        elif is_ref(t):
            copies[x] = emit(go, "copy", [emit(go, "rt", [emit(go, "copy", [load(go, x)], OBJ), Const(site, INT)], OBJ, "o_take", undo)], t)
    if given:
        emit(go, "store", [emit(go, "rt", [], INT, "gil_go")], NONE, "$since")
        emit(undo, "rt", [], NONE, "gil_undo")
        undo.term = Instr("br", [plain])
    r = emit(go, "call", [copies.get(x) or load(go, x) for x, _ in f.params], f.ret, n + "$o", failed)
    parts = [emit(go, "part", [r], t, k) for k, t in enumerate(several)]
    refs = [k for k, t in enumerate(several) if is_ref(t)]
    if refs:                                         # (numbers need nothing)
        for j, k in enumerate(refs[:-1]):
            emit(go, "rt", [Const(j, INT), emit(go, "copy", [parts[k]], OBJ)], NONE, "gil_put")
        x = emit(go, "rt", [Const(site, INT), load(go, "$since"), emit(go, "copy", [parts[refs[-1]]], OBJ)], OBJ, "gil_give", plain)
        for j, k in enumerate(refs):
            parts[k] = emit(go, "copy", [x if j == len(refs) - 1 else emit(go, "rt", [Const(j, INT)], OBJ, "gil_got")], several[k])
        go.term = Instr("ret", parts)
    elif several:
        for k, a in enumerate(parts):
            emit(go, "store", [a], NONE, f"$got{k}")
    elif r is not None and is_ref(f.ret):              # Python makes it anew, when this thread has the GIL again
        x = emit(go, "rt", [Const(site, INT), load(go, "$since"), emit(go, "copy", [r], OBJ)], OBJ, "gil_give", plain)
        go.term = Instr("ret", [emit(go, "copy", [x], f.ret)])
    elif r is not None:
        emit(go, "store", [r], NONE, "$got")
    go.term = go.term or Instr("br", [back])
    for b in (back, failed):
        emit(b, "rt", [Const(site, INT), load(b, "$since")], NONE, "gil_take")
    back.term = Instr("ret", [load(back, f"$got{k}") for k in range(len(several))] if several else [Const(None, NONE)] if r is None else [load(back, "$got")])
    failed.term = Instr("br", [plain])
    r = emit(plain, "call", [load(plain, x) for x, _ in f.params], f.ret, n, bad)
    emit(plain, "rt", [Const(site, INT)], NONE, "gil_kept")
    plain.term = Instr("ret", [emit(plain, "part", [r], t, k) for k, t in enumerate(several)] if several else [Const(None, NONE)] if r is None else [r])
    bad.term = Instr("reterr", [])
    w.blocks = [ask, go, back, failed, plain, bad, *([undo] if given else [])]
    return w
