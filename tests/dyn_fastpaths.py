"""Program for test_dyn.py: classes, properties and builtins that change under cached fast paths."""
import sys
class M(type):
    @property
    def mp(c): return "meta"
class A:
    K=1
    @property
    def p(s): return s._p
    @property
    def bad(s): raise AttributeError("inner")
    @staticmethod
    def st(): return "st"
    @classmethod
    def cm(c): return c.__name__
    def f(s): return "f"
    def __getattr__(s,n): return "ga:"+n
class B(A): pass
class N(metaclass=M): mp2=5
def rk(c): return c.K
def rp(o): return o.p
def rb(o): return o.bad
def rf(c): return c.f
def rm(c): return c.mp
def rst(c): return c.st(), c.cm()
def idx(s,i): return s[i]
def L(x): return len(x)
def app(l,x): return l.append(x)
for _ in range(3): print(rk(A),rk(B),rst(A),rst(B),rst(A()))
A.K=2; print(rk(A),rk(B)); B.K=9; print(rk(A),rk(B)); del B.K; print(rk(B))
a=A(); a._p=3
for _ in range(3): print(rp(a),rb(a),rf(A) is A.__dict__["f"],rm(N))
A.p=property(lambda s:"new"); print(rp(a)); A.p=7; print(rp(a)); a.__dict__["p"]="inst"; print(rp(a))
N.mp2=6
for s in ("abc","é€x","\U0001F600z",b"ab"):
    print([idx(s,i) for i in (0,1,-1)], idx(s,0) is idx(s,0))
    for i in (9,-9):
        try: idx(s,i)
        except IndexError as e: print(e)
class LL(list):
    def append(s,x): super().append((x,)); return "sub"
    def __len__(s): return 42
l=[]; print(app(l,1),l,app(LL(),1),L(LL()),L({1:2}),L("é"),L((1,)),L({1}))
for x in (5,None):
    try: L(x)
    except TypeError as e: print(e)
len_=len; import builtins; builtins.len=lambda x:"patched"; print(L([1])); builtins.len=len_; print(L([1]))
import threading
def w(n,o):
    for i in range(n): o.append(rk(A)); rp(a); L(o)
out=[]; ts=[threading.Thread(target=w,args=(20000,out)) for _ in range(6)]; sys.setswitchinterval(1e-5); [t.start() for t in ts]; [t.join() for t in ts]; print(len(out),set(out))
def rec(n): return rp(R(n)) if n else 0
class R:
    def __init__(s,n): s.n=n
    @property
    def p(s): return rec(s.n-1)
print(rec(100))
try: rec(10**6)
except RecursionError as e: print(type(e).__name__)
r0=sys.getrefcount(A.__dict__["f"]); [rf(A) for _ in range(1000)]; print(sys.getrefcount(A.__dict__["f"])-r0)


# isinstance; loops over ranges and tuples, also from the middle of the iterator
class InstM(type):
    def __instancecheck__(c,o): print("check",type(o).__name__); return o==3
class InstX(metaclass=InstM): pass
class InstL:
    @property
    def __class__(s): return int
class InstB: 
    @property
    def __class__(s): raise ValueError("no")
class InstC(InstL): pass
def inst_of(o,c):
    try: return isinstance(o,c)
    except Exception as e: return type(e).__name__,str(e)
for o in (1,True,"s",InstX(),InstL(),InstC(),InstB(),3,None):
    for c in (int,bool,str,(int,str),(str,(int,)),InstX,InstL,InstC,int|str,list[int],5,(),(5,int),type(None)): print(inst_of(o,c),end=" ")
    print()
def range_list(n,s=1):
    t=[]
    for i in range(0,n,s): t.append(i)
    return t
print(range_list(3),range_list(-3,-1),range_list(0),range_list(300,99)); it=iter(range(2**63-3,2**63)); 
def drain(it):
    for x in it: print(x)
    print(list(it))
drain(it); drain(iter(range(9223372036854775800,9223372036854775807,3))); drain(iter((1,2,3))); drain(iter(()))
def stop_early(it):
    for x in it:
        if x==1: break
    return next(it,"end"),list(it)
print(stop_early(iter((0,1,2,3))),stop_early(iter(range(5))),stop_early(iter(range(2))))


# ints of one, two and more digits (30 bits each), floats: their objects are taken from CPython's free lists and put back there
def calc(a, b):
    c, d = a, a
    c += b
    d -= b
    r = [a + b, a - b, a * b, c, d, a < b, a <= b, a == b, a != b, a > b, a >= b, 1 if a < b else 2, 1 if a == b else 2, 1 if a >= b else 2]
    if type(a) is not float and type(b) is not float:
        r += [a & b, a | b, a ^ b]
    return r


class Whole(int):
    pass


EDGES = [s * (e + d) for e in (0, 256, 1 << 30, 1 << 60, 1 << 61, 1 << 63, 1 << 90) for d in (-1, 0, 1) for s in (1, -1)] + [True, False, Whole(1 << 40), 0.5, -1e18]
kept = [calc(a, b) for a in EDGES for b in EDGES]
print(len(kept), kept == [calc(a, b) for a in EDGES for b in EDGES], sorted({type(x).__name__ for r in kept for x in r}))
print(all(x == int(str(x)) and hash(x) == hash(int(str(x))) for r in kept for x in r if type(x) is int))        # (made the usual way it is the same object inside)
for a, r in zip((a for a in EDGES for b in EDGES), kept):
    print(a, r)


def sums(n):
    i = f = 0
    for k in range(n):
        i += k << 20
        f += k / 4
    return i, f


def summed(xs, k):
    """who asks for every object hears of those from the free lists too"""
    import tracemalloc
    a = [x + k for x in xs]
    del a
    tracemalloc.start()
    a = [x + k for x in xs]
    n = max(t.count for t in tracemalloc.take_snapshot().statistics("lineno"))
    tracemalloc.stop()
    return len(a), n


print(sums(5000), summed([k * 1000 for k in range(1, 300)], 7), summed([k + 0.5 for k in range(300)], 0.25), summed([1 << 40] * 300, 1 << 50))
