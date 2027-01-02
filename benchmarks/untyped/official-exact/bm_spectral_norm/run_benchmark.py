"""
MathWorld: "Hundred-Dollar, Hundred-Digit Challenge Problems", Challenge #3.
http://mathworld.wolfram.com/Hundred-DollarHundred-DigitChallengeProblems.html

The Computer Language Benchmarks Game
http://benchmarksgame.alioth.debian.org/u64q/spectralnorm-description.html#spectralnorm

Contributed by Sebastien Loisel
Fixed by Isaac Gouy
Sped up by Josh Goldfoot
Dirtily sped up by Simon Descarpentries
Concurrency by Jason Stitt
"""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)
import pyperf
DEFAULT_N = 130

@native
def eval_A(i: int, j: int) -> float:
    return 1.0 / ((i + j) * (i + j + 1) // 2 + i + 1)

@native
def eval_times_u(func: Callable[[tuple[int, list[float]]], float], u: list[float]) -> list[float]:
    return [func((i, u)) for i in range(len(list(u)))]

@native
def eval_AtA_times_u(u: list[float]) -> list[float]:
    return eval_times_u(part_At_times_u, eval_times_u(part_A_times_u, u))

@native
def part_A_times_u(i_u: tuple[int, list[float]]):
    i, u = i_u
    partial_sum: float = 0
    for j, u_j in enumerate(u):
        partial_sum += eval_A(i, j) * u_j
    return partial_sum

@native
def part_At_times_u(i_u: tuple[int, list[float]]):
    i, u = i_u
    partial_sum: float = 0
    for j, u_j in enumerate(u):
        partial_sum += eval_A(j, i) * u_j
    return partial_sum

@native
def bench_spectral_norm(loops: int) -> float:
    vv: object
    ve: object
    vBv: object
    ue: object
    range_it = range(loops)
    t0 = pyperf.perf_counter()
    for _ in range_it:
        u: list[float] = [1] * DEFAULT_N
        for dummy in range(10):
            v = eval_AtA_times_u(u)
            u = eval_AtA_times_u(v)
        vBv = vv = 0
        for ue, ve in zip(u, v):
            vBv += ue * ve
            vv += ve * ve
    return pyperf.perf_counter() - t0
if __name__ == '__main__':
    runner = pyperf.Runner()
    runner.metadata['description'] = 'MathWorld: "Hundred-Dollar, Hundred-Digit Challenge Problems", Challenge #3.'
    runner.bench_time_func('spectral_norm', bench_spectral_norm)
