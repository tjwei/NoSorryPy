"""Annotated versions of the official pyperformance programs.

Each entry lists (old, new) replacements applied to the untouched official file, so every change is visible here.
`python3 port.py` writes ported/bm_X/run_benchmark.py and prints how many lines changed."""
import difflib, os, re, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
OFFICIAL = os.path.join(HERE, "../../.venv/lib/python3.14/site-packages/pyperformance/data-files/benchmarks")
IMP = ("import pyperf\n", "import pyperf\nfrom fastpy import native, jit\n")


def N(*names):            # @native on whole functions/classes that need no other change
    return [(n, "@native\n" + n) for n in names]


def sig(old, new, deco="@native\n"):
    return (f"def {old}:", f"{deco}def {new}:")


P = {}
P["fannkuch"] = [sig("fannkuch(n)", "fannkuch(n: int) -> int")]
P["nbody"] = [
    ("BODIES = {", "Body = tuple[list[float], list[float], float]\nBODIES = typed(dict[str, Body], {"), ("5.15138902046611451e-05 * SOLAR_MASS)}", "5.15138902046611451e-05 * SOLAR_MASS)})"),
    sig("advance(dt, n, bodies=SYSTEM, pairs=PAIRS)", "advance(dt: float, n: int, bodies: list[Body]=SYSTEM, pairs: list[tuple[Body, Body]]=PAIRS)"),
    sig("report_energy(bodies=SYSTEM, pairs=PAIRS, e=0.0)", "report_energy(bodies: list[Body]=SYSTEM, pairs: list[tuple[Body, Body]]=PAIRS, e: float=0.0) -> float"),
    ("import native, jit", "import native, typed")]
P["generators"] = [("%class Tree", "    left: Tree | None\n    value: int\n    right: Tree | None\n"), ("def tree(", "@native\ndef tree("), ("def bench_gen", "@native\ndef bench_gen")]
P["spectral_norm"] = [
    sig("eval_A(i, j)", "eval_A(i: int, j: int) -> float"),
    sig("part_A_times_u(i_u)", "part_A_times_u(i_u: tuple[int, list[float]]) -> float"),
    sig("part_At_times_u(i_u)", "part_At_times_u(i_u: tuple[int, list[float]]) -> float"),
    sig("eval_times_u(func, u)", "eval_times_u(func, u: list[float]) -> list[float]"),
    sig("eval_AtA_times_u(u)", "eval_AtA_times_u(u: list[float]) -> list[float]"),
    sig("bench_spectral_norm(loops)", "bench_spectral_norm(loops: int)"), ("        u = [1] * DEFAULT_N", "        u: list[float] = [1] * DEFAULT_N")]
P["float"] = [("class Point(object):\n    __slots__ = ('x', 'y', 'z')\n", "@native\nclass Point(object):\n    x: float\n    y: float\n    z: float\n"),
    ("def __init__(self, i):", "def __init__(self, i: int):"), ("def maximize(self, other):", "def maximize(self, other: Point) -> Point:"),
    sig("maximize(points)", "maximize(points: list[Point]) -> Point"),
    ("def benchmark(n):\n    points = [None] * n", "@native\ndef benchmark(n: int) -> Point:\n    points: list[Point] = [None] * n")]
P["nqueens"] = [
    ("    indices = list(range(n))", "    indices: list[int] = list(range(n))"), ("    cycles = list(range(n - r + 1, n + 1))[::-1]", "    cycles: list[int] = list(range(n - r + 1, n + 1))[::-1]"),
    sig("permutations(iterable, r=None)", "permutations(iterable, r: int | None=None) -> Iterator[tuple[int, ...]]"),
    sig("n_queens(queen_count)", "n_queens(queen_count: int)"), ("import native, jit\n", "import native\nfrom collections.abc import Iterator\n"), sig("bench_n_queens(queen_count)", "bench_n_queens(queen_count: int)")]
P["pidigits"] = [sig("compose(a, b)", "compose(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int]", "@jit\n"),
    sig("extract(z, j)", "extract(z: tuple[int, int, int, int], j: int) -> int", "@jit\n")]
P["chaos"] = [
    ("class GVector(object):\n", "@native\nclass GVector(object):\n    x: float\n    y: float\n    z: float\n"),
    ("def __init__(self, x=0, y=0, z=0):", "def __init__(self, x: float=0, y: float=0, z: float=0):"),
    ("def Mag(self):", "def Mag(self) -> float:"), ("def dist(self, other):", "def dist(self, other: GVector) -> float:"),
    ("def __add__(self, other):", "def __add__(self, other: GVector) -> GVector:"), ("def __sub__(self, other):", "def __sub__(self, other: GVector) -> GVector:"),
    ("def __mul__(self, other):", "def __mul__(self, other: float) -> GVector:"),
    ("def linear_combination(self, other, l1, l2=None):", "def linear_combination(self, other: GVector, l1: float, l2=None) -> GVector:"),
    ("class Spline(object):\n    \"\"\"Class for representing B-Splines and NURBS of arbitrary degree\"\"\"\n", "@native\nclass Spline(object):\n    \"\"\"Class for representing B-Splines and NURBS of arbitrary degree\"\"\"\n    points: list[GVector]\n    degree: int\n    knots: list[int]\n"),
    ("def __init__(self, points, degree, knots):", "def __init__(self, points: list[GVector], degree: int, knots: list[int]):"),
    ("def GetDomain(self):", "def GetDomain(self) -> tuple[int, int]:"), ("def __call__(self, u):", "def __call__(self, u: float) -> GVector:"),
    ("        d = [self", "        d: list[GVector] = [self"),
    ("def GetIndex(self, u):", "def GetIndex(self, u: float) -> int:"),
    ("class Chaosgame(object):\n", "@native\nclass Chaosgame(object):\n    splines: list[Spline]\n    thickness: float\n    minx: float\n    miny: float\n    maxx: float\n    maxy: float\n    height: float\n    width: float\n    num_trafos: list[int]\n    num_total: int\n"),
    ("def __init__(self, splines, thickness=0.1):", "def __init__(self, splines: list[Spline], thickness: float=0.1):"),
    ("def get_random_trafo(self):", "def get_random_trafo(self) -> tuple[int, int]:"),
    ("def transform_point(self, point, trafo=None):", "def transform_point(self, point: GVector, trafo: tuple[int, int] | None=None) -> GVector:"),
    ("def truncate(self, point):", "def truncate(self, point: GVector):"),
    ("def create_image_chaos(self, w, h, iterations, filename, rng_seed):", "def create_image_chaos(self, w: int, h: int, iterations: int, filename, rng_seed):"),
    ("        im = [[1]", "        im: list[list[int]] = [[1]")]
P["scimark"] = [
    ("class Array2D(object):\n", "@native\nclass Array2D(object):\n    width: int\n    height: int\n    data: list[float]\n"),
    ("array('d', [0]) * (w * h)", "[0.0] * (w * h)"), ("def _idx(self, x, y):", "def _idx(self, x: int, y: int) -> int:"),
    ("    def __getitem__(self, x_y):", "    def __getitem__(self, x_y: tuple[int, int]) -> float:"), ("    def __setitem__(self, x_y, val):", "    def __setitem__(self, x_y: tuple[int, int], val: float):"),
    ("def __init__(self, w, h, data=None):\n        self.width = w\n        self.height = h\n        self.data = [0.0]", "def __init__(self, w: int, h: int, data=None):\n        self.width = w\n        self.height = h\n        self.data = [0.0]"),
    ("class Random(object):\n", "@native\nclass Random(object):\n    m: list[float]\n    seed: int\n    i: int\n    j: int\n    left: float\n    right: float\n    width: float\n    haveRange: bool\n"),
    ("    def __init__(self, seed):", "    def __init__(self, seed: int):"), ("    def initialize(self, seed):", "    def initialize(self, seed: int):"),
    ("        jseed = min(seed, self.m1)", "        jseed: float = min(seed, self.m1)"),
    ("        j0 = jseed % self.m2\n        j1 = jseed / self.m2\n        self.m = array('d', [0]) * 17", "        j0: float = jseed % self.m2\n        j1 = jseed / self.m2\n        self.m = [0.0] * 17"),
    ("def nextDouble(self):", "def nextDouble(self) -> float:"),
    ("def RandomVector(self, n):\n        return array('d', [self.nextDouble() for i in range(n)])", "def RandomVector(self, n: int) -> list[float]:\n        return [self.nextDouble() for i in range(n)]"),
    ("def copy_vector(vec):\n    # Copy a vector created by Random.RandomVector()\n    vec2 = array('d')\n", "@native\ndef copy_vector(vec: list[float]) -> list[float]:\n    # Copy a vector created by Random.RandomVector()\n    vec2: list[float] = []\n"),
    ("class ArrayList(Array2D):\n\n    def __init__(self, w, h, data=None):", "@native\nclass ArrayList:\n    width: int\n    height: int\n    data: list[list[float]]\n\n    def __init__(self, w: int, h: int, data=None):"),
    ("def RandomMatrix(self, a):", "def RandomMatrix(self, a: Array2D | ArrayList):"),
    ("[array('d', [0]) * w for y in range(h)]", "[[0.0] * w for y in range(h)]"),
    ("    def copy_data_from(self, other):\n        for l1", "    def indexes(self):\n        for y in range(self.height):\n            for x in range(self.width):\n                yield x, y\n\n    def copy_data_from(self, other: ArrayList):\n        for l1"),
    ("    x = array('d', [0]) * N\n    y = array('d', [0]) * N", "    x = [0.0] * N\n    y = [0.0] * N"), ("    val = array('d', [0]) * anz\n    col = array('i', [0]) * nz\n    row = array('i', [0]) * (N + 1)", "    val = [0.0] * anz\n    col = [0] * nz\n    row = [0] * (N + 1)"),
    sig("bench_SparseMatMult(cycles, N, nz)", "bench_SparseMatMult(cycles: int, N: int, nz: int)"),
    sig("bench_LU(cycles, N)", "bench_LU(cycles: int, N: int)"), sig("LU(lu, A, pivot)", "LU(lu: ArrayList, A: ArrayList, pivot: list[int])"),
    ("    pivot = array('i', [0]) * N", "    pivot = [0] * N"),
    sig("SOR_execute(omega, G, cycles, Array)", "SOR_execute(omega: float, G: Array2D, cycles: int, Array)"),
    sig("SparseCompRow_matmult(M, y, val, row, col, x, num_iterations)", "SparseCompRow_matmult(M: int, y: list[float], val: list[float], row: list[int], col: list[int], x: list[float], num_iterations: int)"),
    sig("MonteCarlo(Num_samples)", "MonteCarlo(Num_samples: int) -> float"),
    sig("LU_factor(A, pivot)", "LU_factor(A: ArrayList, pivot: list[int])"),
    sig("int_log2(n)", "int_log2(n: int) -> int"), sig("FFT_transform_internal(N, data, direction)", "FFT_transform_internal(N: int, data: list[float], direction: int)"),
    sig("FFT_bitreverse(N, data)", "FFT_bitreverse(N: int, data: list[float])"), sig("FFT_transform(N, data)", "FFT_transform(N: int, data: list[float])"),
    sig("FFT_inverse(N, data)", "FFT_inverse(N: int, data: list[float])"),
]
P["barnes_hut"] = [
    ("class Point:\n", "@native\nclass Point:\n    x: float\n    y: float\n"), ("def __init__(self, x, y):", "def __init__(self, x: float, y: float):"),
    ("class Particle:\n", "@native\nclass Particle:\n    position: Point\n    velocity: Point\n    acceleration: Point\n    mass: float\n"),
    ("def __init__(self, x, y, mass=1.0):", "def __init__(self, x: float, y: float, mass: float=1.0):"), ("def update(self, time_step):", "def update(self, time_step: float):"),
    ("def apply_force(self, fx, fy):", "def apply_force(self, fx: float, fy: float):"),
    ("class Rectangle:\n", "@native\nclass Rectangle:\n    x: float\n    y: float\n    w: float\n    h: float\n"), ("def __init__(self, x, y, w, h):", "def __init__(self, x: float, y: float, w: float, h: float):"),
    ("def contains(self, point):", "def contains(self, point: Point) -> bool:"), ("def intersects(self, range_rect):", "def intersects(self, range_rect: Rectangle) -> bool:"),
    ("class QuadTree:\n", "@native\nclass QuadTree:\n    boundary: Rectangle\n    capacity: int\n    particles: list[Particle]\n    divided: bool\n    center_of_mass: Point\n    total_mass: float\n    northeast: QuadTree | None\n    northwest: QuadTree | None\n    southeast: QuadTree | None\n    southwest: QuadTree | None\n"),
    ("def __init__(self, boundary, capacity=4):", "def __init__(self, boundary: Rectangle, capacity: int=4):"), ("def insert(self, particle):", "def insert(self, particle: Particle) -> bool:"),
    ("def update_mass_distribution(self, particle):", "def update_mass_distribution(self, particle: Particle):"),
    ("def calculate_force(self, particle, theta):", "def calculate_force(self, particle: Particle, theta: float) -> tuple[float, float]:"),
    sig("create_deterministic_galaxy(num_particles, center_x, center_y, radius=300, spiral_factor=0.1)", "create_deterministic_galaxy(num_particles: int, center_x: float, center_y: float, radius: float=300, spiral_factor: float=0.1) -> list[Particle]"),
    ("particles = []\n    \n    # Create central", "particles: list[Particle] = []\n    \n    # Create central"),
    sig("calculate_system_energy(particles)", "calculate_system_energy(particles: list[Particle]) -> float"),
    sig("advance_system(particles, theta, time_step, width, height)", "advance_system(particles: list[Particle], theta: float, time_step: float, width: int, height: int)")]
V3 = "    x: float\n    y: float\n    z: float\n"
P["raytrace"] = [
    ("class Vector(object):\n", "@native\nclass Vector(object):\n" + V3), ("class Point(object):\n", "@native\nclass Point(object):\n" + V3),
    ("*def __init__(self, initx, inity, initz):", "def __init__(self, initx: float, inity: float, initz: float):"),
    ("def magnitude(self):", "def magnitude(self) -> float:"), ("def scale(self, factor):", "def scale(self, factor: float) -> Vector:"),
    ("def dot(self, other):", "def dot(self, other: Vector) -> float:"), ("def cross(self, other):", "def cross(self, other: Vector) -> Vector:"),
    ("def normalized(self):", "def normalized(self) -> Vector:"), ("def negated(self):", "def negated(self) -> Vector:"),
    ("def __eq__(self, other):", "def __eq__(self, other: Vector) -> bool:"), ("def reflectThrough(self, normal):", "def reflectThrough(self, normal: Vector) -> Vector:"),
    ("*def __add__(self, other):", "def __add__(self, other: Vector | Point):"), ("*def __sub__(self, other):", "def __sub__(self, other: Vector | Point):"),
    ("class Sphere(object):\n", "@native\nclass Sphere(object):\n    centre: Point\n    radius: float\n"), ("def __init__(self, centre, radius):", "def __init__(self, centre: Point, radius: float):"),
    ("*def intersectionTime(self, ray):", "def intersectionTime(self, ray: Ray) -> float | None:"), ("*def normalAt(self, p):", "def normalAt(self, p: Point) -> Vector:"),
    ("class Halfspace(object):\n", "@native\nclass Halfspace(object):\n    point: Point\n    normal: Vector\n"), ("def __init__(self, point, normal):", "def __init__(self, point: Point, normal: Vector):"),
    ("class Ray(object):\n", "@native\nclass Ray(object):\n    point: Point\n    vector: Vector\n"), ("def __init__(self, point, vector):", "def __init__(self, point: Point, vector: Vector):"),
    ("def pointAtTime(self, t):", "def pointAtTime(self, t: float) -> Point:"),
    ("class Canvas(object):\n", "@native\nclass Canvas(object):\n    bytes: object\n    width: int\n    height: int\n"), ("def __init__(self, width, height):", "def __init__(self, width: int, height: int):"),
    ("def plot(self, x, y, r, g, b):", "def plot(self, x: int, y: int, r: float, g: float, b: float):"),
    ("def firstIntersection(intersections):", "@native\ndef firstIntersection(intersections: list[object]):"),
    ("class Scene(object):\n", "Colour = tuple[float, float, float]\n\n\n@native\nclass Scene(object):\n    objects: list[tuple[Sphere | Halfspace, SimpleSurface]]\n    lightPoints: list[Point]\n    position: Point\n    lookingAt: Point\n    fieldOfView: float\n    recursionDepth: int\n"),
    ("def moveTo(self, p):", "def moveTo(self, p: Point):"), ("def lookAt(self, p):", "def lookAt(self, p: Point):"), ("def addLight(self, p):", "def addLight(self, p: Point):"),
    ("def render(self, canvas):", "def render(self, canvas: Canvas):"), ("def rayColour(self, ray):", "def rayColour(self, ray: Ray) -> Colour:"),
    ("            intersections = [(o,", "            intersections: list[object] = [(o,"),
    ("def _lightIsVisible(self, l, p):", "def _lightIsVisible(self, l: Point, p: Point) -> bool:"), ("def visibleLights(self, p):\n        result = []", "def visibleLights(self, p: Point) -> list[Point]:\n        result: list[Point] = []"),
    sig("addColours(a, scale, b)", "addColours(a: Colour, scale: float, b: Colour) -> Colour"),
    ("class SimpleSurface(object):\n", "@native\nclass SimpleSurface(object):\n    baseColour: Colour\n    specularCoefficient: float\n    lambertCoefficient: float\n    ambientCoefficient: float\n"),
    ("class CheckerboardSurface(SimpleSurface):\n", "@native\nclass CheckerboardSurface(SimpleSurface):\n    otherColour: Colour\n    checkSize: float\n"),
    ("*def baseColourAt(self, p):", "def baseColourAt(self, p: Point) -> Colour:"), ("def colourAt(self, scene, ray, p, normal):", "def colourAt(self, scene: Scene, ray: Ray, p: Point, normal: Vector) -> Colour:")]
RICH = [
    ("%class Packet", "    link: Packet | None\n    ident: int\n    kind: int\n    datum: int\n    data: list[int]\n"),
    ("def __init__(self, l, i, k):", "def __init__(self, l: Packet | None, i: int, k: int):"), ("def append_to(self, lst):", "def append_to(self, lst: Packet | None) -> Packet:"),
    ("%class TaskRec", ""), ("%class DeviceTaskRec", "    pending: Packet | None\n"), ("%class IdleTaskRec", "    control: int\n    count: int\n"),
    ("%class HandlerTaskRec", "    work_in: Packet | None\n    device_in: Packet | None\n"), ("%class WorkerTaskRec", "    destination: int\n    count: int\n"),
    ("def workInAdd(self, p):", "def workInAdd(self, p: Packet) -> Packet | None:"), ("def deviceInAdd(self, p):", "def deviceInAdd(self, p: Packet) -> Packet | None:"),
    ("%class TaskState", "    packet_pending: bool\n    task_waiting: bool\n    task_holding: bool\n"),
    ("%class TaskWorkArea", "    taskTab: list[Task]\n    taskList: Task | None\n    holdCount: int\n    qpktCount: int\n"),
    ("taskWorkArea = TaskWorkArea()", "taskWorkArea: TaskWorkArea = TaskWorkArea()"),
    ("def __init__(self, i, p, w, initialState, r):", "def __init__(self, i: int, p: int, w: Packet | None, initialState: TaskState, r: TaskRec):"),
    ("*def fn(self, pkt, r):", "def fn(self, pkt: Packet | None, r: TaskRec) -> Task | None:"), ("def addPacket(self, p, old):", "def addPacket(self, p: Packet, old: Task) -> Task:"),
    ("def runTask(self):", "def runTask(self) -> Task | None:"), ("def waitTask(self):", "def waitTask(self) -> Task:"), ("def hold(self):", "def hold(self) -> Task | None:"),
    ("def release(self, i):", "def release(self, i: int) -> Task:"), ("def qpkt(self, pkt):", "def qpkt(self, pkt: Packet) -> Task:"), ("def findtcb(self, id):", "def findtcb(self, id: int) -> Task:"),
    ("*def __init__(self, i, p, w, s, r):", "def __init__(self, i: int, p: int, w: Packet | None, s: TaskState, r: TaskRec):"),
    ("class IdleTask(Task):\n\n    def __init__(self, i: int, p: int, w: Packet | None,", "class IdleTask(Task):\n\n    def __init__(self, i: int, p: int, w: int,"),
    ("%class DeviceTask", ""), ("%class HandlerTask", ""), ("%class IdleTask", ""), ("%class WorkTask", ""), ("def schedule():", "@native\ndef schedule():"),
    ("%class Richards", ""), ("def run(self, iterations):", "def run(self, iterations: int) -> bool:")]
P["richards"] = RICH + [("%class Task", "    link: Task | None\n    ident: int\n    priority: int\n    input: Packet | None\n    handle: TaskRec\n")]
P["richards_super"] = RICH + [("%class Task", "    link: Task | None\n    ident: int\n    priority: int\n    input: Packet | None\n    handle: TaskRec\n    last_packet: Packet | None\n")]
P["go"] = [
    ("TIMESTAMP = 0\nMOVES = 0\n", "TIMESTAMP: int = 0\nMOVES: int = 0\n"), sig("to_pos(x, y)", "to_pos(x: int, y: int) -> int"),
    ("%class Square", "    board: Board\n    pos: int\n    timestamp: int\n    removestamp: int\n    zobrist_strings: list[int]\n    neighbours: list[Square]\n    color: int\n    reference: Square\n    ledges: int\n    used: bool\n    temp_ledges: int\n"),
    ("def __init__(self, board, pos):", "def __init__(self, board: Board, pos: int):"), ("def move(self, color):", "def move(self, color: int):"),
    ("def remove(self, reference, update=True):", "def remove(self, reference: Square, update: bool=True):"), ("def find(self, update=False):", "def find(self, update: bool=False) -> Square:"),
    ("%class EmptySet", "    board: Board\n    empties: list[int]\n    empty_pos: list[int]\n"), ("*def __init__(self, board):", "def __init__(self, board: Board):"),
    ("def random_choice(self):", "def random_choice(self) -> int:"), ("def add(self, pos):", "def add(self, pos: int):"), ("def remove(self, pos):", "def remove(self, pos: int):"), ("def set(self, i, pos):", "def set(self, i: int, pos: int):"),
    ("%class ZobristHash", "    board: Board\n    hash_set: set\n    hash: int\n"), ("def update(self, square, color):", "def update(self, square: Square, color: int):"), ("def dupe(self):", "def dupe(self) -> bool:"),
    ("%class Board", "    squares: list[Square]\n    emptyset: EmptySet\n    zobrist: ZobristHash\n    color: int\n    finished: bool\n    lastmove: int\n    history: list[int]\n    white_dead: int\n    black_dead: int\n"),
    ("def move(self, pos):", "def move(self, pos: int):"), ("def random_move(self):", "def random_move(self) -> int:"), ("def useful_fast(self, square):", "def useful_fast(self, square: Square) -> bool:"),
    ("def useful(self, pos):", "def useful(self, pos: int):"), ("def useful_moves(self):", "def useful_moves(self) -> list[int]:"), ("def replay(self, history):", "def replay(self, history: list[int]):"),
    ("def score(self, color):\n        if color == WHITE:\n            count = ", "def score(self, color: int) -> float:\n        if color == WHITE:\n            count: float = "),
    ("%class UCTNode", "    bestchild: UCTNode | None\n    pos: int\n    wins: int\n    losses: int\n    pos_child: list[UCTNode | None]\n    parent: UCTNode | None\n    unexplored: list[int]\n"),
    ("def play(self, board):", "def play(self, board: Board):"), ("        path = [node]", "        path: list[UCTNode] = [node]"), ("def select(self, board):", "def select(self, board: Board) -> int:"),
    ("def random_playout(self, board):", "def random_playout(self, board: Board):"), ("def update_path(self, board, color, path):", "def update_path(self, board: Board, color: int, path: list[UCTNode]):"),
    ("def score(self):", "def score(self) -> float:"), ("def best_child(self):\n        maxscore = ", "def best_child(self) -> UCTNode | None:\n        maxscore: float = "), ("def best_visited(self):", "def best_visited(self) -> UCTNode | None:"),
    sig("computer_move(board)", "computer_move(board: Board) -> int")]
P["hexiom"] = [
    ("    changed = False\n    left = pos.tiles[:]\n", "    i: int\n    changed = False\n    left = pos.tiles[:]\n"),
    ("%class Dir", "    x: int\n    y: int\n"), ("def __init__(self, x, y):", "def __init__(self, x: int, y: int):"), ("DIRS = ", "DIRS: list[Dir] = "),
    ("%class Done", "    count: int\n    cells: list[list[int]] | None\n"), ("def __init__(self, count, empty=False):", "def __init__(self, count: int, empty: bool=False):"),
    ("def clone(self):\n        ret = Done", "def clone(self) -> Done:\n        ret = Done"), ("def __getitem__(self, i):", "def __getitem__(self, i: int) -> list[int]:"), ("def set_done(self, i, v):", "def set_done(self, i: int, v: int):"),
    ("def already_done(self, i):", "def already_done(self, i: int) -> bool:"), ("def remove(self, i, v):", "def remove(self, i: int, v: int) -> bool:"), ("def remove_all(self, v):", "def remove_all(self, v: int):"),
    ("def remove_unfixed(self, v):", "def remove_unfixed(self, v: int) -> bool:"), ("def filter_tiles(self, tiles):", "def filter_tiles(self, tiles: list[int]):"),
    ("def next_cell_max_neighbors(self, pos):", "def next_cell_max_neighbors(self, pos: Pos) -> int:"), ("def next_cell_min_neighbors(self, pos):", "def next_cell_min_neighbors(self, pos: Pos) -> int:"),
    ("def next_cell(self, pos, strategy=HIGHEST_VALUE_STRATEGY):", "def next_cell(self, pos: Pos, strategy: int=HIGHEST_VALUE_STRATEGY) -> int:"),
    ("%class Node", "    pos: tuple[int, int]\n    id: int\n    links: list[int]\n"), ("def __init__(self, pos, id, links):", "def __init__(self, pos: tuple[int, int], id: int, links: list[int]):"),
    ("%class Hex", "    size: int\n    count: int\n    nodes_by_id: list[Node]\n    nodes_by_pos: dict[tuple[int, int], Node]\n"), ("def __init__(self, size):", "def __init__(self, size: int):"),
    ("def get_by_id(self, id):", "def get_by_id(self, id: int) -> Node:"),
    ("%class Pos", "    hex: Hex\n    tiles: list[int]\n    done: Done\n"), ("def __init__(self, hex, tiles, done=None):", "def __init__(self, hex: Hex, tiles: list[int], done: Done | None=None):"),
    ("def clone(self):\n        return Pos", "def clone(self) -> Pos:\n        return Pos"),
    sig("constraint_pass(pos, last_move=None)", "constraint_pass(pos: Pos, last_move=None) -> bool"), sig("find_moves(pos, strategy, order)", "find_moves(pos: Pos, strategy: int, order: int)"),
    sig("play_move(pos, move)", "play_move(pos: Pos, move: tuple[int, int])"), sig("solved(pos, output, verbose=False)", "solved(pos: Pos, output, verbose: bool=False) -> int"),
    sig("solve_step(prev, strategy, order, output, first=False)", "solve_step(prev: Pos, strategy: int, order: int, output, first: bool=False) -> int")]
P["meteor_contest"] = [sig("solve(n, i_min, free, curr_board, pieces_left, solutions, fps, se_nh,\n          # Hack to use a fast local variable to avoid a global lookup\n          bisect=bisect)",
    "solve(n: int, i_min: int, free: frozenset, curr_board, pieces_left, solutions, fps, se_nh,\n          # Hack to use a fast local variable to avoid a global lookup\n          bisect=bisect)")]
P["deltablue"] = [
    ("%class Strength", "    strength: int\n    name: str\n"), ("def __init__(self, strength, name):", "def __init__(self, strength: int, name: str):"),
    ("def stronger(cls, s1, s2):", "def stronger(cls, s1: Strength, s2: Strength) -> bool:"), ("def weaker(cls, s1, s2):", "def weaker(cls, s1: Strength, s2: Strength) -> bool:"),
    ("def weakest_of(cls, s1, s2):", "def weakest_of(cls, s1: Strength, s2: Strength) -> Strength:"), ("def strongest(cls, s1, s2):", "def strongest(cls, s1: Strength, s2: Strength) -> Strength:"), ("def next_weaker(self):", "def next_weaker(self) -> Strength:"),
    ("%class Constraint", "    strength: Strength\n"), ("def __init__(self, strength):", "def __init__(self, strength: Strength):"), ("def satisfy(self, mark):", "def satisfy(self, mark: int) -> Constraint | None:"),
    ("%class UrnaryConstraint", "    my_output: Variable\n    satisfied: bool\n"), ("def __init__(self, v, strength):", "def __init__(self, v: Variable, strength: Strength):"),
    ("*def __init__(self, v, string):", "def __init__(self, v: Variable, string: Strength):"), ("*def choose_method(self, mark):", "def choose_method(self, mark: int):"), ("*def mark_inputs(self, mark):", "def mark_inputs(self, mark: int):"),
    ("*def is_satisfied(self):", "def is_satisfied(self) -> bool:"), ("*def is_input(self):", "def is_input(self) -> bool:"), ("*def output(self):", "def output(self) -> Variable:"), ("def input(self):", "def input(self) -> Variable:"),
    ("*def inputs_known(self, mark):", "def inputs_known(self, mark: int) -> bool:"), ("%class StayConstraint", ""), ("%class EditConstraint", ""),
    ("%class BinaryConstraint", "    v1: Variable\n    v2: Variable\n    direction: int\n"), ("def __init__(self, v1, v2, strength):", "def __init__(self, v1: Variable, v2: Variable, strength: Strength):"),
    ("%class ScaleConstraint", "    scale: Variable\n    offset: Variable\n"), ("def __init__(self, src, scale, offset, dest, strength):", "def __init__(self, src: Variable, scale: Variable, offset: Variable, dest: Variable, strength: Strength):"),
    ("%class EqualityConstraint", ""), ("%class Variable", "    name: str\n    value: float\n    constraints: list[Constraint]\n    determined_by: Constraint | None\n    mark: int\n    walk_strength: Strength\n    stay: bool\n"),
    ("def __init__(self, name, initial_value=0):", "def __init__(self, name: str, initial_value: float=0):"), ("def add_constraint(self, constraint):", "def add_constraint(self, constraint: Constraint):"), ("def remove_constraint(self, constraint):", "def remove_constraint(self, constraint: Constraint):"),
    ("*OrderedCollection()", "[]"), ("%class Planner", "    current_mark: int\n"), ("def incremental_add(self, constraint):", "def incremental_add(self, constraint: Constraint):"), ("def incremental_remove(self, constraint):", "def incremental_remove(self, constraint: Constraint):"),
    ("def new_mark(self):", "def new_mark(self) -> int:"), ("def make_plan(self, sources):", "def make_plan(self, sources: list[Constraint]) -> Plan:"), ("def extract_plan_from_constraints(self, constraints):\n        sources = ", "def extract_plan_from_constraints(self, constraints: list[Constraint]) -> Plan:\n        sources: list[Constraint] = "),
    ("def add_propagate(self, c, mark):\n        todo = ", "def add_propagate(self, c: Constraint, mark: int) -> bool:\n        todo: list[Constraint] = "),
    ("def remove_propagate_from(self, out):", "def remove_propagate_from(self, out: Variable) -> list[Constraint]:"), ("        unsatisfied = []\n        todo = []", "        unsatisfied: list[Constraint] = []\n        todo: list[Variable] = []"),
    ("def add_constraints_consuming_to(self, v, coll):", "def add_constraints_consuming_to(self, v: Variable, coll: list[Constraint]):"),
    ("%class Plan", "    v: list[Constraint]\n"), ("def add_constraint(self, c):", "def add_constraint(self, c: Constraint):"),
    sig("chain_test(n)", "chain_test(n: int)"), sig("projection_test(n)", "projection_test(n: int)"), sig("change(v, new_value)", "change(v: Variable, new_value: float)"),
    ("*    edits = []", "    edits: list[Constraint] = []"), ("    dests = []", "    dests: list[Variable] = []"),
    ("planner = None\n\ndef delta", "planner: Planner | None = None\n\ndef delta")]


def port(name):
    src = open(f"{OFFICIAL}/bm_{name}/run_benchmark.py").read()
    out = re.sub(r"\n{3,}", "\n\n", src)
    base = out
    for a, b in [IMP] + P[name]:
        if a[0] == "%":                                         # class header + fields
            m = re.search(rf"^{a[1:]}\b.*:\n", out, re.M)
            assert m, (name, a)
            out = out[:m.start()] + "@native\n" + m[0] + b + out[m.end():]
            continue
        many = a[0] == "*"
        a = a[many:]
        k = out.count(a)
        assert k >= 1 and (many or k == 1), (name, k, a)
        out = out.replace(a, b)
    d = f"{HERE}/ported/bm_{name}"
    os.makedirs(d, exist_ok=True)
    open(d + "/run_benchmark.py", "w").write(out)
    if os.path.isdir(f"{OFFICIAL}/bm_{name}/data"):
        shutil.copytree(f"{OFFICIAL}/bm_{name}/data", d + "/data", dirs_exist_ok=True)
    ops = [o for o in difflib.SequenceMatcher(None, base.split("\n"), out.split("\n"), autojunk=False).get_opcodes() if o[0] != "equal"]
    return sum(bool(x.strip()) for x in base.split("\n")), sum(j2 - j1 for _, _, _, j1, j2 in ops)


if __name__ == "__main__":
    for n in sys.argv[1:] or P:
        print(n, *port(n))
