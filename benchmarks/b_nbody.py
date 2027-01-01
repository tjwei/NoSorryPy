from __future__ import annotations
from math import pi
import math
from fastpy import *
@native
class Body:
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    mass: float
@native
def advance(bodies: list[Body], dt: float, steps: int):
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
SM = 4 * pi * pi
DY = 365.24
def system():
    b = [Body(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, SM),
         Body(4.84143144246472090e+00, -1.16032004402742839e+00, -1.03622044471123109e-01, 1.66007664274403694e-03 * DY, 7.69901118419740425e-03 * DY, -6.90460016972063023e-05 * DY, 9.54791938424326609e-04 * SM),
         Body(8.34336671824457987e+00, 4.12479856412430479e+00, -4.03523417114321381e-01, -2.76742510726241780e-03 * DY, 4.99852801234917238e-03 * DY, 2.30417297573763929e-05 * DY, 2.85885980666130812e-04 * SM),
         Body(1.28943695621391310e+01, -1.51111514016986312e+01, -2.23307578892655734e-01, 2.96460137564761618e-03 * DY, 2.37847173959480950e-03 * DY, -2.96589568540237556e-05 * DY, 4.36624404335156298e-05 * SM),
         Body(1.53796971148509165e+01, -2.59193146099879641e+01, 1.79258772950371181e-01, 2.68067772490389322e-03 * DY, 1.62824170038242295e-03 * DY, -9.51592254519715870e-05 * DY, 5.15138902046611451e-05 * SM)]
    px = sum(q.vx * q.mass for q in b); py = sum(q.vy * q.mass for q in b); pz = sum(q.vz * q.mass for q in b)
    b[0].vx = -px / SM; b[0].vy = -py / SM; b[0].vz = -pz / SM
    return b
def run():
    b = system()
    advance(b, 0.01, 40000)
    return round(energy(b), 12)
