"""
Quadtree N-body benchmark using the pyperf framework.

This benchmark simulates gravitational interactions between particles using
a quadtree for spatial partitioning and the Barnes-Hut approximation algorithm.
No visualization, pure Python implementation without dependencies.
"""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)
import pyperf
import math
DEFAULT_ITERATIONS = 100
DEFAULT_PARTICLES = 200
DEFAULT_THETA = 0.5
G = 6.6743e-11
SOFTENING = 5.0
TIME_STEP = 0.1

@native
class Point:
    x: float
    y: float

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

@native
class Particle:
    position: Point
    velocity: Point
    acceleration: Point
    mass: float

    def __init__(self, x: float, y: float, mass: float=1.0) -> None:
        self.position = Point(x, y)
        self.velocity = Point(0, 0)
        self.acceleration = Point(0, 0)
        self.mass = mass

    def update(self, time_step: float) -> None:
        self.velocity.x += self.acceleration.x * time_step
        self.velocity.y += self.acceleration.y * time_step
        self.position.x += self.velocity.x * time_step
        self.position.y += self.velocity.y * time_step
        self.acceleration.x = 0
        self.acceleration.y = 0

    def apply_force(self, fx: float, fy: float) -> None:
        self.acceleration.x += fx / self.mass
        self.acceleration.y += fy / self.mass

@native
class Rectangle:
    x: float
    y: float
    w: float
    h: float

    def __init__(self, x: float, y: float, w: float, h: float) -> None:
        self.x = x
        self.y = y
        self.w = w
        self.h = h

    def contains(self, point: Point) -> bool:
        return point.x >= self.x - self.w and point.x < self.x + self.w and (point.y >= self.y - self.h) and (point.y < self.y + self.h)

    def intersects(self, range_rect):
        return not (range_rect.x - range_rect.w > self.x + self.w or range_rect.x + range_rect.w < self.x - self.w or range_rect.y - range_rect.h > self.y + self.h or (range_rect.y + range_rect.h < self.y - self.h))

@native
class QuadTree:
    boundary: Rectangle
    capacity: int
    particles: list[Particle]
    divided: bool
    center_of_mass: Point
    total_mass: float
    northeast: QuadTree | None
    northwest: QuadTree | None
    southeast: QuadTree | None
    southwest: QuadTree | None

    def __init__(self, boundary: Rectangle, capacity: int=4) -> None:
        self.boundary = boundary
        self.capacity = capacity
        self.particles = []
        self.divided = False
        self.center_of_mass = Point(0, 0)
        self.total_mass = 0
        self.northeast = None
        self.northwest = None
        self.southeast = None
        self.southwest = None

    def insert(self, particle: Particle) -> bool:
        if not self.boundary.contains(particle.position):
            return False
        if len(self.particles) < self.capacity and (not self.divided):
            self.particles.append(particle)
            self.update_mass_distribution(particle)
            return True
        if not self.divided:
            self.subdivide()
        if self.northeast.insert(particle):
            return True
        if self.northwest.insert(particle):
            return True
        if self.southeast.insert(particle):
            return True
        if self.southwest.insert(particle):
            return True
        return False

    def update_mass_distribution(self, particle: Particle) -> None:
        total_mass_new = self.total_mass + particle.mass
        if total_mass_new > 0:
            self.center_of_mass.x = (self.center_of_mass.x * self.total_mass + particle.position.x * particle.mass) / total_mass_new
            self.center_of_mass.y = (self.center_of_mass.y * self.total_mass + particle.position.y * particle.mass) / total_mass_new
        self.total_mass = total_mass_new

    def subdivide(self) -> None:
        x = self.boundary.x
        y = self.boundary.y
        w = self.boundary.w / 2
        h = self.boundary.h / 2
        ne = Rectangle(x + w, y - h, w, h)
        self.northeast = QuadTree(ne, self.capacity)
        nw = Rectangle(x - w, y - h, w, h)
        self.northwest = QuadTree(nw, self.capacity)
        se = Rectangle(x + w, y + h, w, h)
        self.southeast = QuadTree(se, self.capacity)
        sw = Rectangle(x - w, y + h, w, h)
        self.southwest = QuadTree(sw, self.capacity)
        self.divided = True
        for particle in self.particles:
            self.northeast.insert(particle)
            self.northwest.insert(particle)
            self.southeast.insert(particle)
            self.southwest.insert(particle)
        self.particles = []

    def calculate_force(self, particle: Particle, theta: float) -> tuple[float, float]:
        if self.total_mass == 0:
            return (0, 0)
        if len(self.particles) == 1 and self.particles[0] == particle:
            return (0, 0)
        dx: float = self.center_of_mass.x - particle.position.x
        dy: float = self.center_of_mass.y - particle.position.y
        distance = math.sqrt(dx * dx + dy * dy)
        if not self.divided or self.boundary.w * 2 / distance < theta:
            if distance < SOFTENING:
                distance = SOFTENING
            f = G * particle.mass * self.total_mass / (distance * distance)
            fx: float = f * dx / distance
            fy: float = f * dy / distance
            return (fx, fy)
        fx, fy = (0, 0)
        if self.northeast:
            fx_ne, fy_ne = self.northeast.calculate_force(particle, theta)
            fx += fx_ne
            fy += fy_ne
        if self.northwest:
            fx_nw, fy_nw = self.northwest.calculate_force(particle, theta)
            fx += fx_nw
            fy += fy_nw
        if self.southeast:
            fx_se, fy_se = self.southeast.calculate_force(particle, theta)
            fx += fx_se
            fy += fy_se
        if self.southwest:
            fx_sw, fy_sw = self.southwest.calculate_force(particle, theta)
            fx += fx_sw
            fy += fy_sw
        return (fx, fy)

@native
def create_deterministic_galaxy(num_particles: int, center_x: float, center_y: float, radius: int=300, spiral_factor: float=0.1) -> list[Particle]:
    """Create a deterministic galaxy-like distribution of particles"""
    particles: list[Particle] = []
    bulge_count = int(num_particles * 0.3)
    for i in range(bulge_count):
        distance_factor = i / bulge_count
        r = radius / 5 * distance_factor
        angle = 2 * math.pi * i / bulge_count * 7
        x = center_x + r * math.cos(angle)
        y = center_y + r * math.sin(angle)
        mass = 50 + 50 * (1 - distance_factor)
        particle = Particle(x, y, mass)
        particles.append(particle)
    spiral_count = num_particles - bulge_count
    arms = 2
    particles_per_arm = spiral_count // arms
    for arm in range(arms):
        base_angle = 2 * math.pi * arm / arms
        for i in range(particles_per_arm):
            distance_factor = i / particles_per_arm
            distance = radius * (0.2 + 0.8 * distance_factor)
            angle = base_angle + spiral_factor * distance
            variation = 0.2 * math.sin(i * 0.1)
            angle += variation
            x = center_x + distance * math.cos(angle)
            y = center_y + distance * math.sin(angle)
            mass = 1 + 9 * (1 - distance_factor)
            particle = Particle(x, y, mass)
            particles.append(particle)
    remaining = spiral_count - particles_per_arm * arms
    for i in range(remaining):
        angle = 2 * math.pi * i / remaining
        distance = radius * 0.5
        x = center_x + distance * math.cos(angle)
        y = center_y + distance * math.sin(angle)
        particle = Particle(x, y, 5.0)
        particles.append(particle)
    for p in particles:
        dx = p.position.x - center_x
        dy = p.position.y - center_y
        distance = math.sqrt(dx * dx + dy * dy)
        if distance > 0:
            perp_x = -dy / distance
            perp_y = dx / distance
            orbital_velocity = math.sqrt(0.1 * (distance + 100)) * 0.3
            p.velocity.x = perp_x * orbital_velocity
            p.velocity.y = perp_y * orbital_velocity
    return particles

@native
def calculate_system_energy(particles: list[Particle]) -> float:
    """Calculate the total energy of the system (kinetic + potential)"""
    energy = 0.0
    for i in range(len(particles)):
        for j in range(i + 1, len(particles)):
            p1 = particles[i]
            p2 = particles[j]
            dx: float = p1.position.x - p2.position.x
            dy: float = p1.position.y - p2.position.y
            distance = math.sqrt(dx * dx + dy * dy)
            if distance < SOFTENING:
                distance = SOFTENING
            energy -= G * p1.mass * p2.mass / distance
    for p in particles:
        v_squared: float = p.velocity.x * p.velocity.x + p.velocity.y * p.velocity.y
        energy += 0.5 * p.mass * v_squared
    return energy

@native
def advance_system(particles: list[Particle], theta: float, time_step: float, width: int, height: int) -> None:
    """Advance the n-body system by one time step using the quadtree"""
    boundary = Rectangle(width / 2, height / 2, width / 2, height / 2)
    quadtree = QuadTree(boundary)
    for particle in particles:
        quadtree.insert(particle)
    for particle in particles:
        fx, fy = quadtree.calculate_force(particle, theta)
        particle.apply_force(fx, fy)
    for particle in particles:
        particle.update(time_step)

@native
def bench_quadtree_nbody(loops: int, num_particles: int, iterations: int, theta: float) -> float:
    width = 1000
    height = 800
    particles = create_deterministic_galaxy(num_particles, width / 2, height / 2)
    initial_energy = calculate_system_energy(particles)
    range_it = range(loops)
    t0 = pyperf.perf_counter()
    for _ in range_it:
        for _ in range(iterations):
            advance_system(particles, theta, TIME_STEP, width, height)
        final_energy = calculate_system_energy(particles)
    return pyperf.perf_counter() - t0

def add_cmdline_args(cmd, args):
    cmd.extend(('--iterations', str(args.iterations)))
    cmd.extend(('--particles', str(args.particles)))
    cmd.extend(('--theta', str(args.theta)))
if __name__ == '__main__':
    runner = pyperf.Runner(add_cmdline_args=add_cmdline_args)
    runner.metadata['description'] = 'Quadtree N-body benchmark'
    runner.argparser.add_argument('--iterations', type=int, default=DEFAULT_ITERATIONS, help='Number of simulation steps per benchmark loop (default: %s)' % DEFAULT_ITERATIONS)
    runner.argparser.add_argument('--particles', type=int, default=DEFAULT_PARTICLES, help='Number of particles in the simulation (default: %s)' % DEFAULT_PARTICLES)
    runner.argparser.add_argument('--theta', type=float, default=DEFAULT_THETA, help='Barnes-Hut approximation threshold (default: %s)' % DEFAULT_THETA)
    args = runner.parse_args()
    runner.bench_time_func('quadtree_nbody', bench_quadtree_nbody, args.particles, args.iterations, args.theta)
