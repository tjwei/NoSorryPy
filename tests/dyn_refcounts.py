"""Reference counts as a called function sees them (pandas looks at them), and what becomes of lent arguments."""
import sys
class C:
    def m(self): return sys.getrefcount(self)
    def k(self, *, a=1): return sys.getrefcount(self)
    def __getitem__(self, i): return C()
    def __setitem__(self, i, v): self.r = sys.getrefcount(self); out.append(self.r)
    def p(self): return (yield sys.getrefcount(self))
    def d(self, x, y=2): 
        if x: pass
        return sys.getrefcount(self), sys.getrefcount(x)
    def upd(self, *a, **k): return sys.getrefcount(self)
out = []
def f(x): return sys.getrefcount(x)
def g(x): return f(x)
def h():
    c = C()
    return c.m(), f(c), g(c), c.k(a=2), c.d(object()), c.upd(1, z=2), C.m(c), f(x=c)
def t():
    c = C()
    c[0][1] = 5
    c["a"]["b"] = 5
    C()[1] = 2
    c[0] = 1
    return C().m(), c[0].m(), c[0].k(), c[0].k(a=3), f(C()), f(c[1]), c[0].d([]), c[0].upd(), c[0].upd(1, b=2), [C() for _ in "a"][0].m(), next(c[0].p())
def u(l):
    r = []
    for x in l: r.append(f(x)); r.append(x.m())
    y = l[0]; r.append(y.m()); z = y; r.append(z.m()); r.append(sys.getrefcount(y)); r.append(sys.getrefcount(C()))
    return r
def w():
    with_ = C(); a, b = with_, with_
    return f(a), (lambda: f(a))(), sorted([with_], key=f) and f(b)
print(h()); print(t(), out); print(u([C(), C()])); print(w()); print(C().m(), C()[0].k(a=1))
def gen():
    c = C()
    yield c.m(); yield f(c); yield C().k(a=3); yield c[0].upd(1, b=2); yield g(c); yield f(x=C()); yield C.m(c)
print(list(gen())); x = C(); print(f(x), x.m(), x.k(), x.k(a=2), x.d(1), x.upd(1, 2, c=3), f(x=x)); print(list(map(f, [C(), C()])), max([x], key=f) and [f(i) for i in [C(), x]])
class D:
    def __init__(self, a): self.n = sys.getrefcount(a)
    @property
    def p(self): return sys.getrefcount(self)
    def __eq__(self, o): return sys.getrefcount(o)
    def __call__(self, a): return sys.getrefcount(self), sys.getrefcount(a)
def dd(): d = D(C()); return d.p, D(1).p, d == C(), d(C()), D(1)(C())
for i in range(20): dd()
print(dd())
# lent arguments: rebinding, deleting, comprehensions that borrow a parameter's name, in-place strings, frames and generators that outlive the call
def reb(a, s): a = [a]; s += "x"; b = [s for s in "ab"]; c = {a: 1 for a in b}; del a; return s, b, c, locals()
def keep(a): return sys._getframe()
def keepg(a): return (a for _ in [0])
def err(a): raise ValueError(a)
def life():
    l = "".join(["long", "str"]); r = [reb([1], l), l]
    fr = keep([l]); r.append(fr.f_locals["a"]); g_ = keepg([l, 1]); r.append(next(g_))
    try: err([l, 2])
    except ValueError as e: t = e.__traceback__
    r.append(t.tb_next.tb_frame.f_locals["a"]); r.append([sys.getrefcount(l)])
    return r
for i in range(3000): life()
print(life()); print(reb([1], "q"), keep([5]).f_locals)
