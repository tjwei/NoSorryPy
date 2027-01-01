__fastpy_exact__ = True
from fastpy import native
import sys

class MyErr(Exception):
    def __init__(self, a, b=2):
        super().__init__(a, b)
        self.b = b

@native
def f1(xs: list[int], i: int) -> int:
    try:
        r = xs[i]
    except IndexError:
        r = -1
    return r

@native
def f2(xs: list[int], i: int, d: int) -> int:
    s = 0
    try:
        try:
            s = xs[i] // d
        except IndexError as e:
            s = len(str(e))
            raise
        else:
            s += 1000
        finally:
            s += 1
    except (ZeroDivisionError, KeyError) as e:
        return s - 100 - len(repr(e))
    except LookupError:
        return s * 2
    return s

@native
def f3(n: int) -> int:
    t = 0
    for i in range(n):
        try:
            if i % 3 == 0:
                continue
            if i == 17:
                break
            if i % 5 == 0:
                raise MyErr(i, b=7)
            t += i
        except MyErr:
            t += 100
        finally:
            t += 1
    else:
        t = -t
    return t

@native
def f4(s: str, n: int) -> str:
    out = ""
    k = 0
    while k < n:
        k += 1
        try:
            out += s
            if k == 3:
                raise ValueError("a" + s)
            out += str(int(s) + k)
        except ValueError as e:
            out += "<" + str(e) + ">"
            if k == 5:
                return out + "!"
        except TypeError:
            out = "no"
    return out

@native
def f5(n: int) -> int:
    try:
        return n
    finally:
        if n > 5:
            return n * 2

@native
def f6(n: int) -> list[int]:
    out = [0]
    for i in range(n):
        try:
            out.append(i)
            return out + [n // (i - 2)]
        except ZeroDivisionError:
            break
        finally:
            out.append(100)
            if i < 4:
                continue
    return out

@native
def f7(k: int) -> None:
    try:
        if k == 0: raise MyErr
        if k == 1: raise MyErr(1, 2) from None
        if k == 2: raise KeyError(1, 2)
        if k == 3: raise "text"
        if k == 4: raise ValueError(3) from KeyError("x")
        if k == 5: raise NotImplementedError
        if k == 6: raise
        if k == 7: raise UnicodeDecodeError("ascii", b"abc", 1, 2, "why")
        if k == 8: raise ValueError(1.5)
    except ValueError as e:
        raise RuntimeError("wrapped") from e
    except KeyError:
        raise RuntimeError("chained")

@native
def f8(xs: list[int], n: int) -> int:
    s = 1
    for i in range(n):
        try:
            xs.append(i)
            s = s * 1000003 + xs[i]
            if i % 7 == 6:
                s += xs[n * 100]
        except IndexError as e:
            s = s * 31 + len(str(e))
            xs.append(s)
    return s

@native
def f9(d: dict[str, int], k: str) -> int:
    try:
        return d[k]
    except:
        return who()

def who():
    return len(repr(sys.exc_info()[1]))

def show(f, *a):
    try:
        r = f(*a)
    except BaseException as e:
        c = e.__context__; k = e.__cause__
        r = type(e).__name__, e.args, type(c).__name__, type(k).__name__, e.__suppress_context__
        import traceback
        r += tuple((t.name, t.line) for t in traceback.extract_tb(e.__traceback__))[1:]
    return r, sys.exc_info()

for i in range(-4, 5): print(i, show(f1, [1, 2, 3], i))
for i, d in ((0, 1), (0, 0), (9, 1), (-7, 0)): print(show(f2, [50, 60], i, d))
for n in (0, 3, 5, 6, 10, 16, 18, 30): print(show(f3, n))
for s in ("1", "x", "", "33"):
    for n in range(8): print(show(f4, s, n))
for n in (1, 9, 2**62): print(show(f5, n))
for n in range(7): print(show(f6, n))
for k in range(10): print(k, show(f7, k))
for n in (1, 3, 5, 8, 20): print(show(f8, xs := [], n), xs)
print(show(f9, {"a": 1}, "a"), show(f9, {"a": 1}, "zz"))
try:
    raise KeyError("outer")
except KeyError:
    print(f9({}, "q"), f1([], 3), repr(sys.exc_info()[1]), show(f7, 6), show(f7, 0))
import fastpy
