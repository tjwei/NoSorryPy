class Node:

    def __init__(self, left, right):
        self.left = left
        self.right = right

def make(d):
    if d == 0:
        return Node(None, None)
    return Node(make(d - 1), make(d - 1))

def check(t):
    if t.left is None:
        return 1
    return 1 + check(t.left) + check(t.right)

def bench(maxd):
    long = make(maxd)
    r = 0
    for d in range(4, maxd + 1, 4):
        for _ in range(1 << maxd - d + 4):
            r += check(make(d))
    return r + check(long)

def run():
    return bench(13)
