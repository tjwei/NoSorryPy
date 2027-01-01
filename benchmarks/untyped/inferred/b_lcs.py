from __future__ import annotations
from fastpy import native, typed

@native
def lcs(a: list[int], b: list[int]) -> int:
    n = len(a)
    m = len(b)
    dp: list[list[int]] = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n):
        for j in range(m):
            if a[i] == b[j]:
                dp[i + 1][j + 1] = dp[i][j] + 1
            else:
                dp[i + 1][j + 1] = max(dp[i][j + 1], dp[i + 1][j])
    return dp[n][m]
A: list[int] = typed('list[int]', [i * i % 23 for i in range(1100)], False)
B: list[int] = typed('list[int]', [i * i * i % 19 for i in range(1000)], False)

@native
def run():
    return lcs(A, B)
