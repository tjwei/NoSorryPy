"""Generators and with: the printed list must be the same with FASTPY_MODE=off; then a leak check."""
import sys, gc, os, subprocess; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fastpy import native, typed
from collections.abc import Iterator
@native
def cnt(n: int) -> Iterator[int]:
    i = 0
    while i < n:
        yield i
        i += 1
@native
def tot(n: int) -> int:
    s = 0
    for x in cnt(n): s += x
    return s
@native
def pairs(n: int):
    for y in range(n):
        for x in range(2): yield x, y*1.5
@native
def fib(xs: list[int]):
    try:
        for i, x in enumerate(xs):
            got = yield str(x + i)
            if got == "stop": return 42
    except ValueError as e:
        yield "caught " + str(e)
    finally:
        log.append("fin")
@native
def deleg(xs: list[int]):
    yield "a"
    r = yield from fib(xs)
    yield r
    yield from [1,2]
class CM:
    def __init__(s, sw): s.sw=sw
    def __enter__(s): log.append("in"); return 7
    def __exit__(s,t,v,tb): log.append(t.__name__ if t else None); return s.sw
@native
def w(cm, bad: bool):
    with cm as x:
        if bad: raise KeyError("k")
        return x
    return -1
@native
def bad():
    yield 1
    raise StopIteration
def T():
    global log; log=[]
    out=[list(cnt(5)), tot(1000), list(pairs(2))]
    g=deleg([5,6,7]); out+=[next(g),next(g),g.send(None),g.send("stop"),next(g),next(g)]
    out.append(list(g)); 
    g=deleg([5,6,7]); next(g); next(g); out.append(g.throw(ValueError("zz"))); out.append(list(g))
    g=deleg([5,6,7]); next(g); next(g); g.close(); out.append(list(g))
    g=deleg([5,6,7]); next(g); next(g); del g
    for a in ((CM(0),False),(CM(1),True),(CM(0),True)):
        try: out.append(w(*a))
        except KeyError as e: out.append(repr(e))
    g=bad(); next(g)
    try: next(g)
    except RuntimeError as e: out.append(repr(e))
    g=cnt(3)
    try: g.send(3)
    except TypeError as e: out.append(repr(e))
    out.append(log); return out
if __name__=="__main__":
    r=T()
    if os.environ.get("FASTPY_MODE")=="off": print(r); sys.exit()
    assert repr(r)==subprocess.run([sys.executable,__file__],env={**os.environ,"FASTPY_MODE":"off"},capture_output=True,text=True).stdout.strip(), r
    print("generators: same as CPython")
    from fastpy import engine
    print([ (i.name,i.bad) for u in engine.Unit.units.values() for i in u.fns.values() if i.bad])
    import resource
    for _ in range(3000): T()
    a=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss; n=len(gc.get_objects())
    for _ in range(20000): T()
    print("rss +", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss-a, "objs", len(gc.get_objects())-n)
