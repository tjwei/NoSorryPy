from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True

@native
def bfs(n: int) -> int:
    total = n * n
    wall: list[bool] = [i * 7919 % 101 < 25 for i in range(total)]
    wall[0] = False
    dist: list[int] = [-1] * total
    dist[0] = 0
    queue: list[int] = [0]
    head = 0
    far = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        d = dist[u] + 1
        r = u // n
        c = u % n
        for k in range(4):
            rr = r + (k == 0) - (k == 1)
            cc = c + (k == 2) - (k == 3)
            if 0 <= rr < n and 0 <= cc < n:
                v = rr * n + cc
                if not wall[v] and dist[v] < 0:
                    dist[v] = d
                    far = max(far, d)
                    queue.append(v)
    return far * 1000000 + len(queue)

@native
def run():
    return bfs(450)
