"""summary.py OUT > table: totals of what suite.py -o OUT left behind, one line per suite"""
import glob
import os
import sys

from suite import read

out, rows, total = sys.argv[1], [], [0, 0, 0]
for p in sorted(glob.glob(out + "/*.i.jsonl"), key=str.lower):
    a, b = read(p), read(p.replace(".i.jsonl", ".c.jsonl"))
    both = a.keys() & b.keys()
    ok = sum(a[k][0] == b[k][0] and set(a[k][0].split("+")) == {"passed"} for k in both)
    diff = [k for k in both if a[k][0] != b[k][0]]
    if not ok:
        continue                        # did not start here; says nothing
    rows.append((os.path.basename(p)[:-8], len(both), ok, len(diff)))
    total = [x + y for x, y in zip(total, rows[-1][1:])]
print(f"{len(rows)} suites, {total[0]} tests compared, {total[1]} pass both ways, {total[2]} differ\n")
print("| suite | tests | pass both ways | differ |\n|---|---|---|---|")
for r in rows:
    print("| " + " | ".join(map(str, r)) + " |")
