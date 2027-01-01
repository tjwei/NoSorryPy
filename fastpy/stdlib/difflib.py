"""difflib with a native core. Every int is an index into a or b, so i64 is always enough."""
from __future__ import annotations
import difflib as _d
from difflib import *  # noqa: F401,F403
from .. import i64, native, nlist


@native
def _longest(ids: nlist[i64], start: nlist[i64], pos: nlist[i64], alo: i64, ahi: i64, blo: i64, bhi: i64,
             run: nlist[i64], stamp: nlist[i64], run2: nlist[i64], stamp2: nlist[i64], tick: i64):
    """Longest common run; rows are marked with `tick` so the arrays never need clearing."""
    besti = alo
    bestj = blo
    bestsize = 0
    for i in range(alo, ahi):
        tick += 1
        k = ids[i]
        if k >= 0:
            for p in range(start[k], start[k + 1]):
                j = pos[p]
                if j < blo:
                    continue
                if j >= bhi:
                    break
                n = run[j] + 1 if stamp[j] == tick - 1 else 1      # slot j holds the run ending at j-1
                run2[j + 1] = n
                stamp2[j + 1] = tick
                if n > bestsize:
                    besti = i - n + 1
                    bestj = j - n + 1
                    bestsize = n
        run, run2 = run2, run
        stamp, stamp2 = stamp2, stamp
    return besti, bestj, bestsize, tick


class SequenceMatcher(_d.SequenceMatcher):
    _a_ids = None

    def _prepare(self):
        ids, start, pos = {}, [0], []
        for k, js in self.b2j.items():
            ids[k] = len(ids)
            pos.extend(js)
            start.append(len(pos))
        n = len(self.b) + 1
        self._ids, self._start, self._pos = ids, nlist[i64](start), nlist[i64](pos)
        self._work = [nlist[i64]([-1]) * n for _ in range(4)]
        self._tick = 1
        self._b_for = self.b2j

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        a, b, isbjunk = self.a, self.b, self.bjunk.__contains__
        ahi = len(a) if ahi is None else ahi
        bhi = len(b) if bhi is None else bhi
        if getattr(self, "_b_for", None) is not self.b2j:
            self._prepare()
            self._a_for = None
        if self._a_for is not a:
            get = self._ids.get
            self._a_ids, self._a_for = nlist[i64]([get(x, -1) for x in a]), a
        i, j, n, self._tick = _longest(self._a_ids, self._start, self._pos, alo, ahi, blo, bhi, *self._work, self._tick)
        self._tick += 2
        while i > alo and j > blo and not isbjunk(b[j - 1]) and a[i - 1] == b[j - 1]:
            i, j, n = i - 1, j - 1, n + 1
        while i + n < ahi and j + n < bhi and not isbjunk(b[j + n]) and a[i + n] == b[j + n]:
            n += 1
        while i > alo and j > blo and isbjunk(b[j - 1]) and a[i - 1] == b[j - 1]:
            i, j, n = i - 1, j - 1, n + 1
        while i + n < ahi and j + n < bhi and isbjunk(b[j + n]) and a[i + n] == b[j + n]:
            n += 1
        return _d.Match(i, j, n)
