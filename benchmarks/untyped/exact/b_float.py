"""pyperformance 'float': many small objects."""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
import math

@native
class Point:
    x: float
    y: float
    z: float

    def __init__(self, i: int) -> None:
        self.x = x = math.sin(i)
        self.y = math.cos(i) * 3
        self.z = x * x / 2

    def normalize(self) -> None:
        x = self.x
        y = self.y
        z = self.z
        norm = math.sqrt(x * x + y * y + z * z)
        self.x /= norm
        self.y /= norm
        self.z /= norm

    def maximize(self, other: Point) -> Point:
        self.x = self.x if self.x > other.x else other.x
        self.y = self.y if self.y > other.y else other.y
        self.z = self.z if self.z > other.z else other.z
        return self

@native
def bench(n: int) -> tuple[float, float, float]:
    pts: list[Point] = [Point(i) for i in range(n)]
    for p in pts:
        p.normalize()
    m = pts[0]
    for i in range(1, n):
        m = m.maximize(pts[i])
    return (m.x, m.y, m.z)

@native
def run():
    return bench(200000)
