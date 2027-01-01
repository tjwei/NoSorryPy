from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
import math

@native
class Sphere:
    x: float
    y: float
    z: float
    r: float
    shade: float

    def __init__(self, x: float, y: float, z: float, r: float, shade: float) -> None:
        self.x = x
        self.y = y
        self.z = z
        self.r = r
        self.shade = shade

@native
def hit(s: Sphere, ox: float, oy: float, oz: float, dx: float, dy: float, dz: float) -> float:
    lx = s.x - ox
    ly = s.y - oy
    lz = s.z - oz
    b = lx * dx + ly * dy + lz * dz
    d = b * b - (lx * lx + ly * ly + lz * lz) + s.r * s.r
    if d < 0.0:
        return -1.0
    t = b - math.sqrt(d)
    return t if t > 0.001 else -1.0

@native
def render(n: int) -> float:
    scene: list[Sphere] = [Sphere(k * 0.8 - 2.8, k * 3 % 5 * 0.5 - 1.0, 5.0 + k % 3, 0.7, 0.1 * (k + 1)) for k in range(8)]
    img = 0.0
    for y in range(n):
        for x in range(n):
            dx = 2.0 * x / n - 1.0
            dy = 2.0 * y / n - 1.0
            k = 1.0 / math.sqrt(dx * dx + dy * dy + 1.0)
            dx *= k
            dy *= k
            dz = k
            best = 1e+30
            obj: Sphere | None = None
            for s in scene:
                t = hit(s, 0.0, 0.0, 0.0, dx, dy, dz)
                if 0.0 < t < best:
                    best = t
                    obj = s
            if obj is not None:
                nx = (dx * best - obj.x) / obj.r
                ny = (dy * best - obj.y) / obj.r
                nz = (dz * best - obj.z) / obj.r
                img += max(0.0, nx * 0.5 - ny * 0.6 - nz * 0.62) * obj.shade
    return img

@native
def run():
    return render(140)
