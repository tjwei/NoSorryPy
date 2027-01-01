"""Draws the pictures of the documentation: python3 docs/images/make.py
The numbers come from benchmarks/pyperf/against_c.py and from the tables in docs/threads.md."""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = """<style>
.bg{fill:#ffffff}.t{fill:#191919}.s{fill:#666666}.g{stroke:#e4e4e4;stroke-width:1}.a{fill:#257de0}.b{fill:#f47230}.as{stroke:#257de0}.r{stroke:#666666;stroke-width:1.5;stroke-dasharray:6 4}.l{stroke:#d0d0d0;stroke-width:2}
.box{fill:#f5f7fa;stroke:#c9ced6}.hot{fill:#e6f0fc;stroke:#257de0}.w{stroke:#666666;stroke-width:1.5;fill:none}.ring{stroke:#ffffff;stroke-width:2}
@media (prefers-color-scheme: dark){.bg{fill:#191919}.t{fill:#efefef}.s{fill:#9c9c9c}.g{stroke:#333333}.a{fill:#338ced}.b{fill:#e76624}.as{stroke:#338ced}.r{stroke:#9c9c9c}.l{stroke:#444444}
.box{fill:#242424;stroke:#444444}.hot{fill:#16293f;stroke:#338ced}.w{stroke:#9c9c9c}.ring{stroke:#191919}}
text{font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans TC","Noto Sans CJK TC",sans-serif;font-size:13px}.h{font-size:17px;font-weight:600}.c{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px}
</style>"""

# program: (CPython, NoSorryPy), as times of C.  2027-01-02
SPEED = {"meteor_contest": (47.6, 6.03), "hexiom": (68.9, 5.54), "chaos": (107, 5.23), "nqueens": (88.2, 5.11), "generators": (150, 4.74), "deltablue": (31.4, 3.21),
         "richards": (95.1, 3.16), "float": (37.6, 3.13), "richards_super": (121, 3.12), "raytrace": (260, 2.78), "scimark_sor": (333, 2.73), "fannkuch": (19.6, 2.38),
         "spectral_norm": (230, 2.24), "scimark_sparse": (171, 2.02), "scimark_lu": (1.08e+03, 2.01), "go": (18.7, 1.92), "scimark_fft": (288, 1.72), "barnes_hut": (67.9, 1.5),
         "nbody": (21.1, 1.44), "pidigits": (4.59, 0.893), "scimark_monte_carlo": (48.6, 0.369)}
# mean time of 12 small programs, as times of C (benchmarks/languages/compare.py)
LANGUAGES = [("NoSorryPy", 1.17), ("Numba 0.64", 1.50), ("Node.js 22", 1.92), ("PyPy 3.11", 3.44)]
LANGUAGES_CPYTHON = 38
# program: how many times as fast 8 jobs are with 8 threads as with 1
THREADS = [(("Closest pair, NumPy array", "最近點對，NumPy 陣列"), 6.9), (("Formatting a table, strings", "用字串排表格"), 6.5), (("Edit distance, strings", "編輯距離，字串"), 6.2), (("Counting words, dict", "算字數，dict"), 5.9),
           (("Collatz with a cache, dict", "考拉茲猜想，用 dict 記錄"), 5.3), (("Grouping words, dict of lists", "把字分組，dict 裡放 list"), 2.0), (("Adding up a list once", "只加總一次 list"), 1.0)]


def text(x, y, s, cls="t", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}">{s.replace("&", "&amp;").replace("<", "&lt;")}</text>'


def page(w, h, title, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img"><title>{title}</title>{STYLE}<rect class="bg" width="{w}" height="{h}" rx="8"/>{"".join(body)}</svg>\n'


def speed(k):
    title = ("Running time compared with C", "執行時間和 C 相比")[k]
    w, left, right, top, row = 760, 170, 720, 96, 21
    x = lambda v: left + (right - left) * (math.log10(v) - math.log10(0.5)) / (math.log10(2000) - math.log10(0.5))
    bottom = top + row * len(SPEED)
    out = [text(24, 32, title, "t h"), text(24, 53, ("21 official pyperformance results, logarithmic scale, further left is faster", "官方 pyperformance 的 21 項，對數刻度，越左邊越快")[k], "s")]
    for cx, cls, s in ((30, "a", "NoSorryPy"), (130, "b", "CPython 3.14")):
        out += [f'<circle class="{cls}" cx="{cx}" cy="74" r="5"/>', text(cx + 11, 78.5, s)]
    for v in (1, 10, 100, 1000):
        out += [f'<line class="{"r" if v == 1 else "g"}" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top - 6}" y2="{bottom}"/>', text(x(v), bottom + 18, ("C = 1" if v == 1 else f"{v:,}×"), "s", "middle")]
    for i, (n, (slow, fast)) in enumerate(SPEED.items()):
        y = top + row * i + row / 2
        out += [text(left - 14, y + 4, n, "t", "end"), f'<line class="l" x1="{x(fast):.1f}" x2="{x(slow):.1f}" y1="{y}" y2="{y}"/>',
                f'<circle class="b ring" cx="{x(slow):.1f}" cy="{y}" r="6"/>', f'<circle class="a ring" cx="{x(fast):.1f}" cy="{y}" r="6"/>']
    return page(w, bottom + 34, title, out)


def languages(k):
    title = ("12 small programs: mean running time compared with C", "12 個小程式：平均執行時間和 C 相比")[k]
    w, left, right, top, row = 760, 130, 690, 88, 34
    x = lambda v: left + (right - left) * v / 4
    bottom = top + row * len(LANGUAGES)
    out = [text(24, 32, title, "t h"), text(24, 53, (f"shorter is faster; CPython 3.14 would need {LANGUAGES_CPYTHON}×, far outside this picture", f"越短越快；CPython 3.14 是 {LANGUAGES_CPYTHON} 倍，遠遠超出這張圖")[k], "s")]
    for v in range(5):
        out += [f'<line class="g" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top - 4}" y2="{bottom}"/>', text(x(v), bottom + 18, "C = 1" if v == 1 else f"{v}×", "s", "middle")]
    for i, (n, v) in enumerate(LANGUAGES):
        y, e = top + row * i + 7, x(v)
        out += [text(left - 12, y + 14, n, "t", "end"), f'<path class="{"b" if i else "a"}" d="M{left} {y}H{e - 4:.1f}a4 4 0 0 1 4 4v12a4 4 0 0 1 -4 4H{left}z"/>', text(e + 8, y + 14, f"{v:.1f}×")]
    out.append(f'<line class="r" x1="{x(1):.1f}" x2="{x(1):.1f}" y1="{top - 8}" y2="{bottom}"/>')
    return page(w, bottom + 34, title, out)


def threads(k):
    title = ("8 jobs: speed-up from 1 thread to 8", "8 份工作：從 1 個執行緒增加到 8 個快幾倍")[k]
    w, left, right, top, row = 760, 230, 700, 84, 34
    x = lambda v: left + (right - left) * v / 8
    bottom = top + row * len(THREADS)
    out = [text(24, 32, title, "t h"), text(24, 53, ("ordinary Python threads; 8 would be perfect", "用一般的 Python 執行緒；8 倍是理想值")[k], "s")]
    for v in (0, 2, 4, 6, 8):
        out += [f'<line class="g" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top - 4}" y2="{bottom}"/>', text(x(v), bottom + 18, f"{v}×", "s", "middle")]
    for i, (n, v) in enumerate(THREADS):
        y, e = top + row * i + 7, x(v)
        out += [text(left - 12, y + 14, n[k], "t", "end"), f'<path class="a" d="M{left} {y}H{e - 4:.1f}a4 4 0 0 1 4 4v12a4 4 0 0 1 -4 4H{left}z"/>', text(e + 8, y + 14, f"{v:.1f}×")]
    out += [f'<line class="r" x1="{x(1):.1f}" x2="{x(1):.1f}" y1="{top - 8}" y2="{bottom}"/>', text(x(1), top - 13, ("ordinary CPython: 1×", "一般的 CPython：1 倍")[k], "s", "start")]
    return page(w, bottom + 34, title, out)


def how(k):
    t = lambda a, b: (a, b)[k]
    title = t("How NoSorryPy runs a program", "NoSorryPy 怎麼執行程式")
    out = [text(24, 32, title, "t h"), '<defs><marker id="m" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z" class="s"/></marker></defs>']

    def box(x, y, w, h, head, lines, cls="box"):
        out.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')
        out.append(f'<text x="{x + w / 2}" y="{y + 24}" class="t" text-anchor="middle" font-weight="600">{head}</text>')
        out.extend(text(x + w / 2, y + 44 + 17 * i, s, "s", "middle") for i, s in enumerate(lines))

    def arrow(d, label=None, x=0, y=0, anchor="middle"):
        out.append(f'<path class="w" d="{d}" marker-end="url(#m)"/>')
        if label:
            out.append(text(x, y, label, "s", anchor))
    box(24, 62, 176, 88, t("Your Python file", "你的 Python 程式"), t(["ordinary syntax", "and type annotations"], ["一般的語法", "和型別標註"]))
    box(270, 62, 210, 88, t("Checks and proofs", "檢查與證明"), t(["Does a number fit? Does it", "change an argument? …"], ["數字放得下嗎？", "會改到參數嗎？……"]), "hot")
    box(550, 62, 186, 88, t("Machine code", "機器碼"), t(["made by LLVM,", "kept for the next run"], ["由 LLVM 產生，", "留給下次使用"]))
    box(270, 216, 210, 88, "CPython 3.14", t(["runs what is not compiled;", "same objects, same libraries"], ["執行沒有編譯的部分；", "物件與函式庫都相同"]))
    box(550, 216, 186, 88, t("Error report", "錯誤報告"), t(["the line, and why", "it is not proved"], ["哪一行，", "為什麼證不出來"]))
    arrow("M200 106H264")
    arrow("M480 106H544", t("proved", "證得出"), 512, 97)
    arrow("M375 150V210", t("not proved: stays safe", "證不出：維持安全做法"), 365, 185, "end")
    arrow("M480 138L546 222", t("you asked for it", "你要求要證"), 530, 185, "start")
    return page(760, 328, title, out)


for name, f in (("speed", speed), ("languages", languages), ("threads", threads), ("how-it-works", how)):
    for k, end in enumerate(("", ".zh-TW")):
        with open(os.path.join(HERE, name + end + ".svg"), "w", encoding="utf-8") as out:
            out.write(f(k))
