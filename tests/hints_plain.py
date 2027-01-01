"""Unmodified, type-annotated Python; test_hints.py runs it under CPython and under `python -m fastpy`."""
def bump(a: list[int], n: int) -> int:
    for i in range(n): a[i] += 1
    a.append(9)
    return sum(a)
def rows(m: list[list[float]]) -> float:
    m[0], m[1] = m[1], m[0]
    r = m[0]; r[0] = 5.5
    s = 0.0
    for q in m:
        for x in q: s += x
    return s
keep = []
def esc(a: list[int]) -> int:
    keep.append(a); a[0] = 7
    return a[0]
def same(a: list[int]) -> list[int]:
    a.sort(); return a
def d(c: dict[int, int], k: int) -> int:
    c[k] = c.get(k, 0) + 1
    return len(c)
def mixed(a: list[float]) -> float: 
    s = 0.0
    for x in a: s += x
    return s
def main():
    a = [1, 2, 3]; print(bump(a, 2), a)
    m = [[1.0, 2.0], [3.0]]; r0, r1 = m; print(rows(m), m, m[0] is r1, m[1] is r0)
    b = [1]; print(esc(b), b, keep[0] is b)
    c = [3, 1, 2]; print(same(c) is c, c)
    e = {1: 1}; print(d(e, 1), d(e, 5), e)
    f = [1, 2.5, True]; print(mixed(f), f)
    try: bump([1], 5)
    except IndexError as x: print(x)
if __name__ == "__main__": main()
