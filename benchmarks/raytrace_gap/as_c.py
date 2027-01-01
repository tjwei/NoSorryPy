"""ref_official.c's raytrace, line by line in Python: numbers instead of vectors, one record per object"""
from __future__ import annotations
import math
from fastpy import native
@native
class Thing:
    plane: bool
    checks: bool
    cx: float
    cy: float
    cz: float
    nx: float
    ny: float
    nz: float
    r: float
    br: float
    bg: float
    bb: float
    def __init__(self, plane: bool, checks: bool, cx: float, cy: float, cz: float, nx: float, ny: float, nz: float, r: float, br: float, bg: float, bb: float) -> None:
        self.plane = plane; self.checks = checks
        self.cx = cx; self.cy = cy; self.cz = cz
        self.nx = nx; self.ny = ny; self.nz = nz
        self.r = r; self.br = br; self.bg = bg; self.bb = bb
@native
def hit(o: Thing, px: float, py: float, pz: float, vx: float, vy: float, vz: float) -> float:
    if o.plane:
        v = vx * o.nx + vy * o.ny + vz * o.nz
        if v == 0.0:
            return -1.0
        return 1.0 / -v
    x = o.cx - px; y = o.cy - py; z = o.cz - pz
    v = x * vx + y * vy + z * vz
    d = o.r * o.r - (x * x + y * y + z * z - v * v)
    if d < 0.0:
        return -1.0
    return v - math.sqrt(d)
@native
def colour(ob: list[Thing], depth: int, px: float, py: float, pz: float, vx: float, vy: float, vz: float) -> tuple[float, float, float]:
    if depth > 3:
        return (0.0, 0.0, 0.0)
    at = -1
    t = 0.0
    for i in range(len(ob)):
        u = hit(ob[i], px, py, pz, vx, vy, vz)
        if u > -1e-05 and (at < 0 or u < t):
            at = i; t = u
    if at < 0:
        return (0.0, 0.0, 0.0)
    o = ob[at]
    qx = px + t * vx; qy = py + t * vy; qz = pz + t * vz
    if o.plane:
        nx = o.nx; ny = o.ny; nz = o.nz
    else:
        nx = qx - o.cx; ny = qy - o.cy; nz = qz - o.cz
        k = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
        nx = k * nx; ny = k * ny; nz = k * nz
    br = o.br; bg = o.bg; bb = o.bb
    if o.checks and (int(abs(qx) + 0.5) + int(abs(qy) + 0.5) + int(abs(qz) + 0.5)) % 2:
        br = 0.0; bg = 0.0; bb = 0.0
    e = vx * nx + vy * ny + vz * nz
    rx = vx - 2.0 * (e * nx); ry = vy - 2.0 * (e * ny); rz = vz - 2.0 * (e * nz)
    k = 1.0 / math.sqrt(rx * rx + ry * ry + rz * rz)
    cr, cg, cb = colour(ob, depth + 1, qx, qy, qz, k * rx, k * ry, k * rz)
    l = 0.0
    for i in range(2):
        if i == 0:
            lx = 30.0; ly = 30.0; lz = 10.0
        else:
            lx = -10.0; ly = 100.0; lz = 30.0
        dx = lx - qx; dy = ly - qy; dz = lz - qz
        k = 1.0 / math.sqrt(dx * dx + dy * dy + dz * dz)
        dx = k * dx; dy = k * dy; dz = k * dz
        seen = True
        for j in range(len(ob)):
            if hit(ob[j], qx, qy, qz, dx, dy, dz) > 1e-05:
                seen = False
                break
        if seen:
            a = dx * nx + dy * ny + dz * nz
            if a > 0.0:
                l += a
    k = 0.6 * (l if l < 1.0 else 1.0)
    m = 1.0 - 0.2 - 0.6
    return (0.2 * cr + k * br + m * br, 0.2 * cg + k * bg + m * bg, 0.2 * cb + k * bb + m * bb)
@native
def byte(x: float) -> int:
    i = int(x * 255.0)
    return 0 if i < 0 else 255 if i > 255 else i
@native
def render(ob: list[Thing], im: list[int], W: int) -> None:
    hw = math.tan(math.pi * (45 / 2.0) / 180.0); hh = 0.75 * hw; pw = hw * 2 / (W - 1); ph = hh * 2 / (W - 1)
    ey = 1.2; ez = -10.0
    k = 1.0 / math.sqrt(ey * ey + ez * ez); ey = k * ey; ez = k * ez
    rx = -ez; k = 1.0 / math.sqrt(rx * rx); rx = k * rx
    uy = -(rx * ez); uz = rx * ey
    k = 1.0 / math.sqrt(uy * uy + uz * uz); uy = k * uy; uz = k * uz
    for y in range(W):
        for x in range(W):
            a = x * pw - hw; b = y * ph - hh
            vx = a * rx; vy = ey + b * uy; vz = ez + b * uz
            k = 1.0 / math.sqrt(vx * vx + vy * vy + vz * vz)
            r, g, b2 = colour(ob, 0, 0.0, 1.8, 10.0, k * vx, k * vy, k * vz)
            q = ((W - y - 1) * W + x) * 3
            im[q] = byte(r); im[q + 1] = byte(g); im[q + 2] = byte(b2)
import time
from fastpy import typed
ob: list[Thing] = [Thing(False, False, 1.0, 3.0, -10.0, 0.0, 0.0, 0.0, 2.0, 1.0, 1.0, 0.0)] + [Thing(False, False, -3 - y * 0.4, 2.3, -5.0, 0.0, 0.0, 0.0, 0.4, y / 6.0, 1 - y / 6.0, 0.5) for y in range(6)] + [Thing(True, True, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0)]
im = typed(list[int], [0] * 30000)
b = 9
for _ in range(1500):
    t = time.perf_counter(); render(ob, im, 100); b = min(b, time.perf_counter() - t)
h = 0
for v in im: h = (h * 31 + v) & 0xffffffff
print(f"{b*1e3:.3f} ms {h}")
