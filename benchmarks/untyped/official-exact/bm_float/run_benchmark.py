"""
Artificial, floating point-heavy benchmark originally used by Factor.
"""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)
import pyperf
from math import sin, cos, sqrt
POINTS = 100000

@native
class Point(object):
    x: float
    y: float
    z: float

    def __init__(self, i: int) -> None:
        self.x = x = sin(i)
        self.y = cos(i) * 3
        self.z = x * x / 2

    def __repr__(self):
        return '<Point: x=%s, y=%s, z=%s>' % (self.x, self.y, self.z)

    def normalize(self) -> None:
        x = self.x
        y = self.y
        z = self.z
        norm = sqrt(x * x + y * y + z * z)
        self.x /= norm
        self.y /= norm
        self.z /= norm

    def maximize(self, other: Point | None) -> Point:
        self.x = self.x if self.x > other.x else other.x
        self.y = self.y if self.y > other.y else other.y
        self.z = self.z if self.z > other.z else other.z
        return self

@native
def maximize(points: list[Point | None]) -> Point | None:
    next: Point | None = points[0]
    for p in points[1:]:
        next = next.maximize(p)
    return next

@native
def benchmark(n: int) -> Point | None:
    points: list[Point | None] = [None] * n
    for i in range(n):
        points[i] = Point(i)
    for p in points:
        p.normalize()
    return maximize(points)
if __name__ == '__main__':
    runner = pyperf.Runner()
    runner.metadata['description'] = 'Float benchmark'
    points = POINTS
    runner.bench_func('float', benchmark, points)
