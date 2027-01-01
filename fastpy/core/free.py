"""Functions of numbers run without the GIL when Python has other threads, so that these go on meanwhile.

What has to hold is `thread_safe` (theorems/threads.py, library/threads.lean): the call touches nothing that another thread could see or change, only numbers and the lists and
objects that it has made itself.  What runs without the GIL is a copy (parallel.Quiet) that makes these in memory of its own (rt_own.c).  It sets no exception but just fails;
then nothing has left the call, and the ordinary function runs with the GIL and raises what it should.

Letting go of the GIL is only worth it if it takes long enough: another thread may keep it for 5 ms.  So rt_par.c remembers how long the function took the last time."""
import zlib

from .ir import BOOL, INT, NONE, Block, Const, Func, Instr
from .parallel import Quiet

SITES = 4096                                         # (rt_par.c)


def long(f):
    """Does it have a loop?"""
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


def free(funcs, names, classes, key=""):
    """-> names of the functions that may run without the GIL, and {name: [(line, why not)]} of the others"""
    from ..theorems import threads
    done, new, why = [], {}, {}
    for n in names:
        e = funcs.get(n + "$entry")
        if funcs.get(n) is None or e is None or not funcs[n].blocks:
            continue
        p = threads.Proof(n, funcs, classes)
        calls = [i for b in e.blocks for i in b.ins if i.op == "call" and i.mode == n]
        if p.why or any(l.f.maybe or l.f.quiet for l in p.looks.values()) or len(calls) != 1:
            why[n] = p.why or [(0, "its compiled form is not made for that")]
            continue
        if not any(long(l.f) or g in l.calls for g, l in p.looks.items()) and not recursive(p.looks):
            continue                                 # (it is over at once)
        for g, l in p.looks.items():
            if g + "$o" not in new:
                q = Quiet(g + "$o", l.f.params, l.f.ret, l.f, l.cold, threads.TWINS)
                q.blocks(l.f.blocks)
                new[g + "$o"] = q.finish()
        new[n + "$free"] = either(funcs[n], n, zlib.crc32(f"{key}:{n}".encode()) % SITES)
        calls[0].mode = n + "$free"
        done.append(n)
    funcs.update(new)
    return done, why


def recursive(looks):
    def back(n, path):
        return n in path or any(back(g, (*path, n)) for g in looks[n].calls)
    return any(back(n, ()) for n in looks)


def either(f, n, site):
    w = Func(n + "$free", list(f.params), f.ret)
    w.locals = dict(f.params)
    ask, go, back, failed, plain, bad = (Block(x, cold=x in ("failed", "bad")) for x in ("ask", "go", "back", "failed", "plain", "bad"))
    w.locals["$since"] = INT
    if f.ret != NONE:
        w.locals["$got"] = f.ret

    def emit(b, op, args, ty, mode=None, err=None):
        d = w.temp(ty) if ty != NONE else None
        b.ins.append(Instr(op, args, d, mode, err))
        return d

    def load(b, x):
        return emit(b, "load", [], w.locals[x], x)
    since = emit(ask, "rt", [Const(site, INT)], INT, "gil_drop")
    emit(ask, "store", [since], NONE, "$since")
    ask.term = Instr("cbr", [emit(ask, "icmp", [since, Const(0, INT)], BOOL, "ne"), go, plain])
    r = emit(go, "call", [load(go, x) for x, _ in f.params], f.ret, n + "$o", failed)
    if r is not None:
        emit(go, "store", [r], NONE, "$got")
    go.term = Instr("br", [back])
    for b in (back, failed):
        emit(b, "rt", [Const(site, INT), load(b, "$since")], NONE, "gil_take")
    back.term = Instr("ret", [Const(None, NONE)] if r is None else [load(back, "$got")])
    failed.term = Instr("br", [plain])
    r = emit(plain, "call", [load(plain, x) for x, _ in f.params], f.ret, n, bad)
    emit(plain, "rt", [Const(site, INT)], NONE, "gil_kept")
    plain.term = Instr("ret", [Const(None, NONE)] if r is None else [r])
    bad.term = Instr("reterr", [])
    w.blocks = [ask, go, back, failed, plain, bad]
    return w
