"""bytes, %, sorting tuples and several results with 1, 2, 4 and 8 threads (design/en/threads.md).  FASTPY_FREE=off: with the GIL kept; FASTPY_MODE=off: CPython"""
from __future__ import annotations
import sys, time
from concurrent.futures import ThreadPoolExecutor
from fastpy import native


@native
def parse(log: bytes, rounds: int) -> tuple[int, dict[bytes, int], list[tuple[int, bytes]]]:
    """How often each path was asked for in the log of a server, and the 10 that were asked for most"""
    hits: dict[bytes, int] = {}
    size = 0
    for _ in range(rounds):
        for line in log.split(b"\n"):
            parts = line.split(b" ")
            if len(parts) < 4:
                continue
            hits[parts[1]] = hits.get(parts[1], 0) + 1
            size += int(parts[3].decode())
    top: list[tuple[int, bytes]] = []
    for path, n in hits.items():
        top.append((n, path))
    top.sort(reverse=True)
    return size, hits, top[:10]


@native
def table(n: int) -> str:
    out: list[str] = []
    for i in range(n):
        out.append("%6d %-8s %10.3f" % (i, "row", i / 7))
    return "\n".join(out)


@native
def crc(data: bytes, rounds: int) -> int:
    """CRC-32, bit by bit"""
    c = 0xFFFFFFFF
    for _ in range(rounds):
        for b in data:
            c ^= b
            for _ in range(8):
                c = c >> 1 ^ 0xEDB88320 if c & 1 else c >> 1
    return c ^ 0xFFFFFFFF


@native
def near(n: int, seed: int) -> list[tuple[float, int]]:
    """Points sorted by how far away they are"""
    xs: list[tuple[float, int]] = []
    for i in range(n):
        seed = (seed * 1103515245 + 12345) % 2147483648
        xs.append((seed / 2147483648, i))
    xs.sort()
    return xs[:20]


@native
def report(text: str, rounds: int) -> list[tuple[str, int]]:
    """The 20 words that are there most often, those that are there as often in the order of the alphabet; once per round, each time without the first one of the last time"""
    top: list[tuple[str, int]] = []
    out: set[str] = set()
    for _ in range(rounds):
        counts: dict[str, int] = {}
        for w in text.split():
            if w not in out:
                counts[w] = counts.get(w, 0) + 1
        top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        out.add(max(counts, key=lambda w: (counts[w], w)))
    return top


words = " ".join(f"w{i * i % 9973}" for i in range(60000))
log = b"\n".join(b"GET /page/%d 200 %d" % (i * i % 997, i) for i in range(20000))
blob = bytes(range(256)) * 400
JOBS = {"parse": lambda: parse(log, 8), "table": lambda: table(150000), "crc": lambda: crc(blob, 3), "near": lambda: near(200000, 7), "report": lambda: report(words, 4)}
if __name__ == "__main__":
    for name, job in JOBS.items():
        job(); job()
        row = []
        for k in (1, 2, 4, 8):
            best = 9e9
            for _ in range(3):
                with ThreadPoolExecutor(k) as ex:
                    t = time.perf_counter()
                    list(ex.map(lambda _: job(), range(16)))
                    best = min(best, time.perf_counter() - t)
            row.append(best / 16 * 1000)
        print(f"{name:8}", *(f"{x:9.2f}" for x in row), f"ms a call, x{row[0] / row[-1]:.1f} with 8", flush=True)
