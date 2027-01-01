// The programs of benchmarks/b_*.py in JavaScript: the same algorithms and sizes, ordinary arrays and objects.  node programs.js NAME SECONDS
"use strict";
const range = (n, f) => Array.from({ length: n }, (_, i) => f(i));
const lcg = x => (Math.imul(x, 1103515245) + 12345) & 0x7fffffff;      // (the low 31 bits are right, x * 1103515245 itself does not fit a number)

const fib = n => n < 2 ? n : fib(n - 1) + fib(n - 2);

function collatz(limit) {
  let best = 0, arg = 0;
  for (let i = 1; i < limit; i++) {
    let n = i, c = 0;
    while (n !== 1) { n = n % 2 === 0 ? n / 2 : 3 * n + 1; c++; }
    if (c > best) { best = c; arg = i; }
  }
  return arg;
}

function solve(full, cols, d1, d2) {
  if (cols === full) return 1;
  let n = 0, free = full & ~(cols | d1 | d2);
  while (free) {
    const bit = free & -free;
    free ^= bit;
    n += solve(full, cols | bit, ((d1 | bit) << 1) & full, (d2 | bit) >> 1);
  }
  return n;
}

function fannkuch(n) {
  const p = range(n, i => i), q = range(n, i => i), s = range(n, i => i);
  let sign = 1, maxflips = 0, total = 0;
  for (;;) {
    let q0 = p[0];
    if (q0 !== 0) {
      for (let i = 1; i < n; i++) q[i] = p[i];
      let flips = 1;
      for (;;) {
        const qq = q[q0];
        if (qq === 0) { total += sign * flips; if (flips > maxflips) maxflips = flips; break; }
        q[q0] = q0;
        if (q0 >= 3) for (let i = 1, j = q0 - 1; i < j; i++, j--) { const t = q[i]; q[i] = q[j]; q[j] = t; }
        q0 = qq; flips++;
      }
    }
    if (sign === 1) { const t = p[0]; p[0] = p[1]; p[1] = t; sign = -1; }
    else {
      const u = p[1]; p[1] = p[2]; p[2] = u; sign = 1;
      for (let i = 2; i < n; i++) {
        const sx = s[i];
        if (sx !== 0) { s[i] = sx - 1; break; }
        if (i === n - 1) return [total, maxflips];
        s[i] = i;
        const t = p[0];
        for (let j = 0; j <= i; j++) p[j] = p[j + 1];
        p[i + 1] = t;
      }
    }
  }
}

function nsieve(m) {
  const flags = new Uint8Array(m).fill(1);
  let count = 0;
  for (let i = 2; i < m; i++) if (flags[i]) { count++; for (let j = i + i; j < m; j += i) flags[j] = 0; }
  return count;
}

function mandelbrot(n) {
  let total = 0;
  for (let y = 0; y < n; y++) {
    const ci = 2 * y / n - 1;
    for (let x = 0; x < n; x++) {
      const cr = 2 * x / n - 1.5;
      let zr = 0, zi = 0, i = 0;
      while (i < 50 && zr * zr + zi * zi <= 4) { const t = zr * zr - zi * zi + cr; zi = 2 * zr * zi + ci; zr = t; i++; }
      total += i;
    }
  }
  return total;
}

class Body { constructor(x, y, z, vx, vy, vz, mass) { this.x = x; this.y = y; this.z = z; this.vx = vx; this.vy = vy; this.vz = vz; this.mass = mass; } }
function nbody(steps) {
  const SM = 4 * Math.PI * Math.PI, D = 365.24, dt = 0.01;
  const b = [new Body(0, 0, 0, 0, 0, 0, SM),
    new Body(4.84143144246472090e+00, -1.16032004402742839e+00, -1.03622044471123109e-01, 1.66007664274403694e-03 * D, 7.69901118419740425e-03 * D, -6.90460016972063023e-05 * D, 9.54791938424326609e-04 * SM),
    new Body(8.34336671824457987e+00, 4.12479856412430479e+00, -4.03523417114321381e-01, -2.76742510726241780e-03 * D, 4.99852801234917238e-03 * D, 2.30417297573763929e-05 * D, 2.85885980666130812e-04 * SM),
    new Body(1.28943695621391310e+01, -1.51111514016986312e+01, -2.23307578892655734e-01, 2.96460137564761618e-03 * D, 2.37847173959480950e-03 * D, -2.96589568540237556e-05 * D, 4.36624404335156298e-05 * SM),
    new Body(1.53796971148509165e+01, -2.59193146099879641e+01, 1.79258772950371181e-01, 2.68067772490389322e-03 * D, 1.62824170038242295e-03 * D, -9.51592254519715870e-05 * D, 5.15138902046611451e-05 * SM)];
  let px = 0, py = 0, pz = 0;
  for (const q of b) { px += q.vx * q.mass; py += q.vy * q.mass; pz += q.vz * q.mass; }
  b[0].vx = -px / SM; b[0].vy = -py / SM; b[0].vz = -pz / SM;
  const n = b.length;
  for (let s = 0; s < steps; s++) {
    for (let i = 0; i < n; i++) {
      const a = b[i];
      for (let j = i + 1; j < n; j++) {
        const c = b[j], dx = a.x - c.x, dy = a.y - c.y, dz = a.z - c.z, d2 = dx * dx + dy * dy + dz * dz, mag = dt / (d2 * Math.sqrt(d2)), bm = c.mass * mag, am = a.mass * mag;
        a.vx -= dx * bm; a.vy -= dy * bm; a.vz -= dz * bm; c.vx += dx * am; c.vy += dy * am; c.vz += dz * am;
      }
    }
    for (let i = 0; i < n; i++) { const a = b[i]; a.x += dt * a.vx; a.y += dt * a.vy; a.z += dt * a.vz; }
  }
  let e = 0;
  for (let i = 0; i < n; i++) {
    const a = b[i];
    e += 0.5 * a.mass * (a.vx * a.vx + a.vy * a.vy + a.vz * a.vz);
    for (let j = i + 1; j < n; j++) { const c = b[j], dx = a.x - c.x, dy = a.y - c.y, dz = a.z - c.z; e -= a.mass * c.mass / Math.sqrt(dx * dx + dy * dy + dz * dz); }
  }
  return e;
}

const A = (i, j) => 1 / (((i + j) * (i + j + 1) >> 1) + i + 1);
function times(u, v, trans) {
  const n = u.length;
  for (let i = 0; i < n; i++) { let s = 0; for (let j = 0; j < n; j++) s += (trans ? A(j, i) : A(i, j)) * u[j]; v[i] = s; }
}
function spectral(n) {
  const u = new Array(n).fill(1.0), v = new Array(n).fill(0.0), t = new Array(n).fill(0.0);
  for (let k = 0; k < 10; k++) { times(u, t, false); times(t, v, true); times(v, t, false); times(t, u, true); }
  let vbv = 0, vv = 0;
  for (let i = 0; i < n; i++) { vbv += u[i] * v[i]; vv += v[i] * v[i]; }
  return Math.sqrt(vbv / vv);
}

function matmul(n) {
  const a = range(n, i => range(n, j => (i - j) * (i + j) / n)), b = range(n, i => range(n, j => (i + 2 * j) / n)), col = new Array(n).fill(0.0);
  let tr = 0;
  for (let j = 0; j < n; j++) {
    for (let k = 0; k < n; k++) col[k] = b[k][j];
    for (let i = 0; i < n; i++) { const row = a[i]; let s = 0; for (let k = 0; k < n; k++) s += row[k] * col[k]; tr += s; }
  }
  return tr;
}

class Node { constructor(left, right) { this.left = left; this.right = right; } }
const make = d => d === 0 ? new Node(null, null) : new Node(make(d - 1), make(d - 1));
const check = t => t.left === null ? 1 : 1 + check(t.left) + check(t.right);
function binarytrees(maxd) {
  const long = make(maxd);
  let r = 0;
  for (let d = 4; d <= maxd; d += 4) for (let k = 0; k < 1 << (maxd - d + 4); k++) r += check(make(d));
  return r + check(long);
}

const S1 = range(1000, i => String.fromCharCode(97 + i * i % 23)).join(""), S2 = range(900, i => String.fromCharCode(97 + i * i * i % 19)).join("");
function levenshtein(a, b) {
  const m = b.length;
  let prev = range(m + 1, j => j), cur = new Array(m + 1).fill(0);
  for (let i = 0; i < a.length; i++) {
    cur[0] = i + 1;
    const ca = a.charCodeAt(i);
    for (let j = 0; j < m; j++) cur[j + 1] = Math.min(prev[j] + (b.charCodeAt(j) === ca ? 0 : 1), prev[j + 1] + 1, cur[j] + 1);
    [prev, cur] = [cur, prev];
  }
  return prev[m];
}

function sort(a, lo, hi) {
  while (lo < hi) {
    const p = a[(lo + hi) >> 1];
    let i = lo, j = hi;
    while (i <= j) {
      while (a[i] < p) i++;
      while (a[j] > p) j--;
      if (i <= j) { const t = a[i]; a[i] = a[j]; a[j] = t; i++; j--; }
    }
    if (j - lo < hi - i) { sort(a, lo, j); lo = i; } else { sort(a, i, hi); hi = j; }
  }
}
function quicksort(n) {
  const a = [];
  for (let i = 0, x = 42; i < n; i++) a.push(x = lcg(x));
  sort(a, 0, n - 1);
  return [a[0], a[n >> 1], a[n - 1]];
}

const WORDS = range(100000, i => "w" + i * i % 5003);
function wordcount(words, reps) {
  let best = 0;
  for (let r = 0; r < reps; r++) {
    const d = new Map();
    for (const w of words) d.set(w, (d.get(w) ?? 0) + 1);
    for (const c of d.values()) best = Math.max(best, c * 1000 + d.size);
  }
  return best;
}

const RUN = { fib: () => fib(30), collatz: () => collatz(60000), nqueens: () => solve((1 << 9) - 1, 0, 0, 0), fannkuch: () => fannkuch(9), nsieve: () => nsieve(2000000), mandelbrot: () => mandelbrot(200), nbody: () => nbody(40000),
  spectral: () => spectral(200), matmul: () => matmul(200), binarytrees: () => binarytrees(13), levenshtein: () => levenshtein(S1, S2), quicksort: () => quicksort(150000), wordcount: () => wordcount(WORDS, 5) };
const run = RUN[process.argv[2]], end = performance.now() + 1000 * process.argv[3];
let best = Infinity, r, n = 0;
while (n < 5 || performance.now() < end) { const t = performance.now(); r = run(); best = Math.min(best, performance.now() - t); n++; }
console.log(JSON.stringify({ ms: best, answer: [r].flat() }));
