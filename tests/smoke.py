from __future__ import annotations
import math
from fastpy import *
@jit
def fib(n):
    return n if n<2 else fib(n-1)+fib(n-2)
@native
def fibn(n):
    return n if n<2 else fibn(n-1)+fibn(n-2)
@jit
def fact(n):
    r=1
    for i in range(1,n+1): r*=i
    return r
@native
def sieve(n):
    a=nlist[u8]([1])*(n+1); a[0]=0; a[1]=0
    i=2
    while i*i<=n:
        if a[i]:
            for j in range(i*i,n+1,i): a[j]=0
        i+=1
    c=0
    for x in a: c+=x
    return c
@struct
class P:
    x: f64
    n: i64
    nxt: P | None
    def norm(self, k: f64) -> f64: return math.sqrt(self.x*self.x+k)
@jit
def chain(n: i64):
    h=None
    for i in range(n): h=P(i*0.5,i,h)
    s=0.0
    p=h
    while p is not None:
        s+=p.norm(1.0)+p.n
        p=p.nxt
    return s
@native
def cnt(s: str):
    d=ndict[i64,i64]()
    for i in range(len(s)): d[ord(s[i])]=d.get(ord(s[i]),0)+1
    return sorted((k,v) for k,v in d.items()) if False else [(k,v) for k,v in d.items()]
@native
def lcg(x: i64,n):
    for _ in range(n): x=(x*6364136223846793005+1442695040888963407)&0x7fffffffffffffff
    return x
@native
def ovf(x): return x*x
print(fib(20),fibn(20),fact(30),sieve(1000),chain(100),cnt("hello"),lcg(1,10))
for a in (3,2**40):
    try: print(ovf(a))
    except OverflowError as e: print("OverflowError",e)
P(1.0,2,None).x
