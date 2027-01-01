from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
from math import pi
import math

@native
class Body:
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    mass: float

    def __init__(self, x: float, y: float, z: float, vx: float, vy: float, vz: float, mass: float) -> None:
        self.x = x
        self.y = y
        self.z = z
        self.vx = vx
        self.vy = vy
        self.vz = vz
        self.mass = mass

@native
def advance(bodies: list[Body], dt: float, steps: int) -> None:
    n = len(bodies)
    for _ in range(steps):
        for i in range(n):
            a = bodies[i]
            for j in range(i + 1, n):
                b = bodies[j]
                dx = a.x - b.x
                dy = a.y - b.y
                dz = a.z - b.z
                d2 = dx * dx + dy * dy + dz * dz
                mag = dt / (d2 * math.sqrt(d2))
                bm = b.mass * mag
                am = a.mass * mag
                a.vx -= dx * bm
                a.vy -= dy * bm
                a.vz -= dz * bm
                b.vx += dx * am
                b.vy += dy * am
                b.vz += dz * am
        for i in range(n):
            a = bodies[i]
            a.x += dt * a.vx
            a.y += dt * a.vy
            a.z += dt * a.vz

@native
def energy(bodies: list[Body]) -> float:
    e = 0.0
    n = len(bodies)
    for i in range(n):
        a = bodies[i]
        e += 0.5 * a.mass * (a.vx * a.vx + a.vy * a.vy + a.vz * a.vz)
        for j in range(i + 1, n):
            b = bodies[j]
            dx = a.x - b.x
            dy = a.y - b.y
            dz = a.z - b.z
            e -= a.mass * b.mass / math.sqrt(dx * dx + dy * dy + dz * dz)
    return e
SM: float = 4 * pi * pi
DY = 365.24

@native
def system() -> list[Body]:
    b: list[Body] = [Body(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, SM), Body(4.841431442464721, -1.1603200440274284, -0.10362204447112311, 0.001660076642744037 * DY, 0.007699011184197404 * DY, -6.90460016972063e-05 * DY, 0.0009547919384243266 * SM), Body(8.34336671824458, 4.124798564124305, -0.4035234171143214, -0.0027674251072624177 * DY, 0.004998528012349172 * DY, 2.3041729757376393e-05 * DY, 0.0002858859806661308 * SM), Body(12.894369562139131, -15.111151401698631, -0.22330757889265573, 0.002964601375647616 * DY, 0.0023784717395948095 * DY, -2.9658956854023756e-05 * DY, 4.366244043351563e-05 * SM), Body(15.379697114850917, -25.919314609987964, 0.17925877295037118, 0.0026806777249038932 * DY, 0.001628241700382423 * DY, -9.515922545197159e-05 * DY, 5.1513890204661145e-05 * SM)]
    px = sum((q.vx * q.mass for q in b))
    py = sum((q.vy * q.mass for q in b))
    pz = sum((q.vz * q.mass for q in b))
    b[0].vx = -px / SM
    b[0].vy = -py / SM
    b[0].vz = -pz / SM
    return b

@native
def run():
    b = system()
    advance(b, 0.01, 40000)
    return round(energy(b), 12)
