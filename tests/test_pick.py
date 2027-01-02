"""Where copying an ordinary list or dict takes longer than the work, the faster way is found by measuring (bridge.py, pick).  The answers are the same either way."""
import sys
import threading

from fastpy import bridge, native

__fastpy_exact__ = True
bad = 0


def expect(what, ok):
    global bad
    if not ok:
        bad += 1
        print("FAILED", what)


@native
def best(d: dict[str, int]) -> str:
    return max(d, key=d.get)


@native
def work(xs: list[int], rounds: int) -> int:
    s = 0
    for _ in range(rounds):
        for x in xs:
            s = (s * 31 + x) % 1000003
    return s


@native
def change(xs: list[int], at: int) -> int:
    xs[at] += 1
    return xs[at]


@native
def wrong(d: dict[str, int], k: str) -> int:
    t = max(d, key=d.get)
    return d[k] + len(t)


def plain(xs, rounds):
    s = 0
    for _ in range(rounds):
        for x in xs:
            s = (s * 31 + x) % 1000003
    return s


old, bridge.PICK_AGAIN = bridge.PICK_AGAIN, 8        # (both ways often)
d = {f"k{i}": i * 7919 % 10007 for i in range(5000)}
want = max(d, key=d.get)
expect("the same key", all(best(d) == want for _ in range(60)))
d["new"] = 10**6
expect("after a change", all(best(d) == "new" for _ in range(60)))
d["large"] = 2**70
expect("too large for 64 bits", all(best(d) == "large" for _ in range(30)))
del d["large"]
xs = list(range(5000))
for rounds in (1, 0, 20, 1, 3):
    w = plain(xs, rounds)
    expect(f"{rounds} rounds", all(work(xs, rounds) == w for _ in range(25)))
expect("changes stay", [change(xs, 9) for _ in range(60)] == list(range(10, 70)) and xs[9] == 69)
for _ in range(40):
    try:
        wrong(d, "none")
        expect("KeyError", False)
    except KeyError as e:
        expect("KeyError", e.args == ("none",))
seen = []
b = bridge.Bridge.__new__(bridge.Bridge)
b.types, b.tried, b.exact = {0: None}, {}, True
expect("small: no question", b.pick([[1] * 10, 3]) is None)
p = b.pick([[1] * 600, 3])
expect("by size", p is b.pick([[2] * 900, 2]) and p is not b.pick([[1] * 600, 1000]) and p is not b.pick([[1] * 5000, 3]))
for k in range(200):
    b.pick([[1] * 600, 1 << k])
expect("not without end", len(b.tried) == bridge.PICK_SIZES)
go = threading.Event()
t = threading.Thread(target=go.wait)
t.start()
expect("with other threads: no question", b.pick([[1] * 600, 3]) is None)
go.set()
t.join()
q = [1.0, 9e9, 7, True]
b.go = lambda info, f, full: 5
info = type("I", (), {"fn": None})
expect("its time is kept", b.python(info, [], q) == 5 and q[1] < 1 and q[2] == 7)
q[1] = 1e-12
b.python(info, [], q)
expect("much longer than before: both again", q[:3] == [9e9, 9e9, 0])
b.exact = False
expect("only in exact mode", b.pick([[1] * 600, 3]) is None)
bridge.PICK_AGAIN = old
print("test_pick:", "failed" if bad else "ok")
sys.exit(bad > 0)
