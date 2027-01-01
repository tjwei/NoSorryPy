class Cell:

    def __init__(self, value, next):
        self.value = value
        self.next = next

def build(n):
    head = None
    for i in range(n):
        head = Cell(i * 7 % 101, head)
    return head

def reverse(c):
    prev = None
    while c is not None:
        nxt = c.next
        c.next = prev
        prev = c
        c = nxt
    return prev

def total(c):
    s = 0
    i = 0
    while c is not None:
        s += c.value * (i & 3)
        i += 1
        c = c.next
    return s

def bench(n, reps):
    s = 0
    for _ in range(reps):
        c = build(n)
        for _ in range(4):
            c = reverse(c)
            s += total(c)
    return s

def run():
    return bench(2000, 60)
