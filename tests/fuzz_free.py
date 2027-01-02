"""Random functions of numbers, lists and objects, some made by themselves and some given, called by several threads at once and run without the GIL: what each call gives or raises, and what it leaves in the things it was given, must be what Python gives.

python tests/fuzz_free.py [first seed] [programs]"""
import importlib.util
import os
import random
import signal
import sys
import tempfile
import threading
import warnings

os.environ.setdefault("FASTPY_FREE", "always")
os.environ["FASTPY_STRICT"] = "1"
EDGE = [0, 1, -1, 2, 7, 100, 2**31, 2**58, 2**62, 2**63 - 1, -2**63]


TEXTS = ["", "a", "abc ab b", "The quick brown fox\njumps over 12 lazy dogs ", "12", "-7 ", "x=1,y=22,z=,", "é ß ñ", "中文 字 a 中", "a😀b", "zz" * 40]


def function(r, name, known):
    own, given = r.random() < .7, r.random() < .6
    holds = r.random() < .3                         # an own list that holds given ones: no other own list in a list can be changed then, as far as the compiler knows
    tables = r.random() < .6                        # dicts, sets and tuples
    texts = r.random() < .6
    writes = given and r.random() < .3              # (then it keeps the GIL, or should)
    ints, floats = ["a", "b", "x", "y"], ["u", "v"]
    depth = [0]

    def atom():
        return r.choice(ints + [f"i{k}" for k in range(depth[0])]) if r.random() < .7 else repr(r.choice(EDGE) if r.random() < .2 else r.randrange(-4, 20))

    def at(n):
        return f"{atom()} % {n}" if r.random() < .8 else atom()

    def sets(text, own_only=False):
        """A set of numbers, or of strings"""
        return r.choice(["ss", "sr"] + (["set(gg)"] if given and not own_only else []) if text else ["st", "sq"] + (["gs"] if given and not own_only else []))

    def with_sets(text):
        """Something that gives a new set"""
        if r.random() < .5:
            return f"{sets(text)} {r.choice('|&-^')} {sets(text)}"
        some = lambda: r.choice([sets(text)] * 2 + (["ws", "ds", *(["gw"] if given else [])] if text else ["dd", "(a, b)", *(["p", "q"] if own else []), *(["g", "gd"] if given else [])]))
        return f"{sets(text)}.{r.choice(['union', 'intersection', 'difference'])}({', '.join(some() for _ in range(r.choice([0, 1, 1, 1, 2])))})" if r.random() < .7 else f"{sets(text)}.symmetric_difference({some()})"

    def set_work(text):
        to, some = sets(text, True), lambda: r.choice([sets(text)] * 3 + (["ws", "ds"] if text else ["dd", "(a, b)", *(["p", "g"] if own and given else [])]))
        return r.choice([f"{to} = {with_sets(text)}", f"{to} = {with_sets(text)}", f"{to} = {with_sets(text)}", f"{to} {r.choice('|&-^')}= {sets(text)}", f"{to} {r.choice('|&-^')}= {sets(text)}", f"{to} = {to}.copy()", f"{to}.clear()",
                         f"{to}.{r.choice(['update', 'intersection_update', 'difference_update', 'symmetric_difference_update'])}({some()})", f"{to}.{r.choice(['update', 'intersection_update', 'difference_update', 'symmetric_difference_update'])}({some()})",
                         f"if {to}: s = {to}.pop()" if text else f"if {to}: x ^= {to}.pop()", f"while len({to}) > {r.randrange(9)}: " + (f"s = {to}.pop()" if text else f"x = (x * 3 + {to}.pop()) % 1000003"), *([f"gs |= {sets(text)}", "x = gs.pop() if gs else 0"] if writes and not text else [])])

    def set_looks(text):
        return r.choice([f"int({sets(text)} {r.choice(['<', '<=', '==', '!=', '>', '>='])} {sets(text)})", f"int({sets(text)}.{r.choice(['issubset', 'issuperset', 'isdisjoint'])}({sets(text)}))", f"len({with_sets(text)})", f"{'letters' if text else 'order'}({with_sets(text)})"])

    def word():
        k = r.random()
        if k < .3:
            return repr(r.choice(["", "a", "b", "ab", " ", ",", "12", "中", "é", "zz", "A"]))
        if k < .5:
            return r.choice([f"str({atom()})", f"str({r.choice(floats)})", f"repr({atom()})", f"chr({atom()} % {r.choice([128, 300, 30000])})"])
        if k < .7:
            return r.choice([f"s[{at(5)}]", f"s[{at(4)}:{at(9)}]", "s[::-1]", f"ws[{at(3)}]", *(["t", f"t[{at(6)}]", f"t[{at(3)}:]", f"gw[{at(2)}]"] if given else [])])
        return r.choice([f"f'{{{atom()}}}:{{{r.choice(floats)}:.2f}}'", f"f'{{{atom()}:5d}}|{{s:>4}}'", f"s.{r.choice(['upper', 'lower', 'strip', 'title', 'capitalize', 'swapcase'])}()", f"s.replace({short()}, {short()})[:120]", f"s.ljust({at(9)}, '.')", f"s.zfill({at(9)})",
                         f"{short()}.join(ws)[:80]", f"s.partition({short()})[0]", f"{short()} * ({atom()} % 4)", f"s.removeprefix({short()})", f"f'{{{atom()}}}-{{s}}'"])

    def percent():
        """"..." % (...)"""
        fmt, xs = [], []
        for _ in range(r.randrange(1, 4)):
            k = r.choice("dsfx")
            fmt.append(r.choice(["", "a=", "%%", "中"]) + "%" + r.choice(["", "", "-", "0", "+"]) * (k != "s") + r.choice(["", "6", "3"]) + (r.choice(["", ".1", ".3"]) if k == "f" else "") + k)
            xs.append(atom() if k in "dx" else r.choice(floats) if k == "f" else r.choice(["s", atom(), "s[:3]", r.choice(floats)]))
        return f"('{''.join(fmt)}' % ({', '.join(xs)}{',' * (len(xs) == 1)}))[:80]"

    def byte():
        """Something that gives bytes"""
        return r.choice(["bs", "bs", f"bs[{at(5)}:]", f"bs[:{at(7)}]", "bs[::-1]", f"bs[{at(4)}:{at(9)}]", "b'ab'", "b''", "b'a'", "b'\\xff,'", f"bytes([{at(256)}, {atom()} & 255])", "s.encode()", "s[:3].encode()", "bs.upper()", "bs.strip()", f"bs * ({atom()} % 3)", "bs.replace(b'a', b'xy')", f"yb[{at(2)}]", "b','.join(yb)",
                         *(["gb", f"gb[{at(3)}:]", "t.encode()"] if given else [])])

    def byte_work():
        pad = "\n" + " " * 60
        return r.choice([f"bs = ({byte()} + {byte()})[:60]", f"bs = {byte()}[:60]", f"yb = {byte()}.split({r.choice(['', 'b chr(44)'[:0], short() + '.encode()'])})[:20]", f"yb.append({byte()}[:20])", "yb.sort()", "yb = sorted(yb)[:20]", f"if yb: yb[{at(2)}] = {byte()}", "s = bs.hex()[:40]", "s = bs.decode()[:40]",
                         f"for kb_ in {byte()}: y = (y * 31 + kb_) % 1000003", f"db[{byte()}[:3]] = {atom()}", f"y ^= db.get({byte()}[:3], 5)", f"sb.add({byte()}[:2])", f"y ^= int({byte()} in sb)", f"for wb_ in yb: y = (y * 31 + len(wb_)) % 1000003", f"s = {percent()}", f"s = {percent()}"])

    def part(x, item, more=()):
        """x[...] = ..., or del x[...]"""
        cut = lambda: r.choice([f"{x}[{at(4)}:{at(6)}]", f"{x}[:{at(3)}]", f"{x}[{at(3)}:]", f"{x}[:]"])
        step = lambda: f"{x}[{r.choice(['', at(3)])}:{r.choice(['', at(7)])}:{r.choice([2, 3, -1, -2, 1])}]"
        given_ = lambda: r.choice([f"[{item()}, {item()}]", "[]", x, cut(), step(), f"{cut()} + {cut()}", *more])
        return f"if len({x}) < 99: " + r.choice([f"{cut()} = {given_()}", f"{cut()} = {given_()}", f"{cut()} = {given_()}", f"{step()} = {given_()}", f"{step()} = {step()}", f"del {cut()}", f"del {step()}", f"{cut()} = {cut()} + {cut()}"])

    def short():
        return r.choice(["'a'", "'b'", "' '", "','", "'ab'", "'中'", "s[:1]", f"str({atom()} % 9)"])

    def write():
        if r.random() < .2:
            return byte_work()
        if r.random() < .1:
            return part("ws", lambda: f"s[:{at(5)}]")
        if r.random() < .3:                          # dicts with strings or lists as values
            return grouped()
        return r.choice([f"ws = sorted(ws, key={r.choice(['len', 'lambda w_: w_[::-1]', 'lambda w_: (len(w_), w_)', 'lambda w_: ds.get(w_, 0)', 'lambda w_: w_.lower()'])})", "s = max(ws, key=len)", "ws.sort(key=len, reverse=True)", f"if len(s) < 99: s += {word()}", f"if len(s) < 99: s += {word()}", f"s = ({word()} + {word()})[:80]", f"s = {word()}", "ws = s.split()", f"ws = s.split({short()})", f"ws.append({word()})", f"if len(ws) < 50: ws.append({word()})", "ws.sort()", "ws.sort(reverse=True)", "ws = sorted(ws)", "ws.reverse()",
                         f"ws = ws[{at(3)}:]", f"ws[{at(3)}] = {word()}", f"ws.insert({at(3)}, {word()})", "ws = s.splitlines()", f"del ws[{at(3)}]", f"ds[{word()}] = {atom()}", f"ds[{word()}] = ds.get({word()}, 0) + 1", f"for w_ in ws: ds[w_] = ds.get(w_, 0) + 1", f"for w_ in ws: ss.add(w_)",
                         f"ss.add({word()})", f"ss.discard({word()})", f"del ds[{word()}]", "for c_ in s: y = (y * 31 + ord(c_)) % 1000003", "for c_ in s: ss.add(c_)", "for c_ in s:\n" + " " * 60 + "if c_.isalpha() or c_ == '1': y ^= 5", *(["ws = t.split()", "ws = gw[:]", "s = t", "if len(ws) < 50: ws.extend(gw)", "ws = sorted(gw)", "s = gw[0]"] if given else []),
                         *(["gw.append(s)", "gw.sort()", f"gw[0] = {word()}"] if writes else [])])

    def grouped():
        k = lambda: r.choice([word(), word(), short(), "s[:2]", f"str({atom()} % 30)"])
        pad = "\n" + " " * 60
        return r.choice([f"dw[{k()}] = {word()}", f"dw[{k()}] = {word()}", f"s = dw.get({k()}, 'none')[:80]", f"if {(z := short())} in dw: del dw[{z}]", f"s = dw.setdefault({k()}, {word()})[:80]", "dw = dw.copy()", "ss = set(dw)", "ss = set(ss)", "ss = set(ws)", "ss = set(ds)",
                         "for k_, w_ in dw.items(): y = (y * 31 + len(k_) * 7 + len(w_)) % 1000003", "for k_ in dw: y = (y * 31 + len(dw[k_])) % 1000003", f"for t_ in range({r.randrange(60)}): dw[str(t_ * 7 % {r.choice([5, 30, 100])})] = s[:3]", f"for t_ in range({r.randrange(60)}): dw.pop(str(t_), '')",
                         f"for k_ in dw:{pad}if k_ == {short()}:{pad}    del dw[k_]{pad}    dw[{k()}] = 'new'{pad}y = (y * 31 + len(k_)) % 1000003", "dw.clear()", f"dq[x % 5, {at(3)}] = {word()}", "y ^= len(dq)", f"s = dq.get(({atom()}, 1), s)", "ws = list(dw)", "ws = sorted(dw)[:40]", "ws = [w_[:5] for w_ in dw.values()][:40]",
                         *([f"dg.setdefault({k()}, []).append({atom()})", f"dg.setdefault({k()}, []).append({atom()})", f"dg[{k()}] = p", f"dg[{k()}] = [{atom()}]", f"if {(z := short())} in dg: dg[{z}].append(7)", "for k_, l_ in dg.items(): y = (y * 31 + len(k_) + total(l_)) % 1000003", "for l_ in dg.values(): l_.append(1)",
                            f"for t_ in range({r.randrange(60)}): dg.setdefault(str(t_ * 3 % {r.choice([5, 30, 100])}), []).append(t_)", f"p = [*dg.get({k()}, p), 1, 2, 3, 4]"] if own else []),
                         *(["for k_, l_ in gg.items(): y = (y * 31 + len(k_) + total(l_)) % 1000003", f"y = total(gg.get({k()}, g))", f"ss = set(gg)", f"if {(z := short())} in gg: y ^= gg[{z}][0]", "y ^= len(gg)", "s = sorted(gg)[0]"] if given else []),
                         *([f"gg['a'].append({atom()})", f"gg.setdefault({k()}, []).append(3)", "for l_ in gg.values(): l_.append(1)", "gg['b'] = [1, 2]"] if writes else []), *([f"dg[{k()}] = g", f"dg[{k()}] = gg['a']"] if own and given and holds else [])])

    def read():
        return r.choice(["len(s)", f"s.find({short()})", f"s.rfind({short()})", f"s.count({short()})", f"ord(s[{at(4)}])", "int(s)", f"int({word()})", f"int({short()} in s)", f"int(s < {word()})", f"int({word()} == s)", f"ds.get({word()}, -1)", "len(ds)", "len(ss)", "len(ws)", f"int({short()} in ws)", f"int({word()} in ss)",
                         f"int({word()} in ds)", "letters(ss)", "letters(ss)", f"int(s.startswith({short()}))", "int(s.isdigit())", "int(s.isalpha())", f"ws.index({short()})", f"ws.count({short()})", *(["len(t)", f"t.find({short()})", "len(gw)", f"int({short()} in gw)"] if given else [])])

    def change():
        if r.random() < .12:
            return part("q", atom, ("p", *(["g"] if given else []))) if own else part("lt", lambda: f"({atom()}, {atom()})") if tables else f"x ^= {atom()}"
        if own and r.random() < .05:
            return part("m", lambda: r.choice(["p", "q", f"[{atom()}]"]))
        if tables and r.random() < .05:
            n = r.choice(["None", atom(), "None if x % 2 else y"])
            return r.choice([f"ln.append(({atom()}, {n}))", f"ln[{at(2)}] = ({atom()}, {n})", "for kn_, n_ in ln: y ^= kn_ if n_ is None else n_", f"sn.add({n})", f"sn.discard({n})", f"y ^= int(({n}) in sn)", "for n_ in sn: y = (y * 31 + (7 if n_ is None else n_)) % 1000003", "y ^= len(sn)",
                             f"dn[{n}, {at(3)}] = {atom()}", f"y ^= dn.get(({n}, {at(3)}), 5)", "y ^= len(dn)", f"y ^= int(({atom()}, {n}) in ln)"])
        if tables and r.random() < .05:
            return r.choice([f"lt.sort(key=lambda t: t[1]{r.choice([' % 3', '', ' - t[0]'])})", f"lt = sorted(lt, key=lambda t: {r.choice(['(t[1], t[0])', 't[0] % 3', '-t[1]', 't', 't[1] // (x % 4)', 't[0] * y'])}, reverse={r.choice(['True', 'False'])})",
                             f"lf = sorted(lf, key=lambda t: {r.choice(['t[2]', 't[0]', '(t[2], t[1])', 'abs(t[0]) + t[1]'])})", f"y ^= {r.choice(['min', 'max'])}(lt, key=lambda t: {r.choice(['t[1]', 't[0] % 5', '(t[1] % 3, t[0])'])})[0]",
                             f"p.sort(key=lambda v_: v_ % 7)", f"q = sorted({r.choice(['p', 'q', 'st', '[v_ ^ x for v_ in q]'])}, key=lambda v_: {r.choice(['-v_', 'v_ % 5', '(v_ % 3, v_)', 'str(v_)', 'abs(v_ - x)', 'v_ / 3'])})",
                             "lt.sort()", "lt.sort(reverse=True)", "lt = sorted(lt)", "z_ ^= crossed(sorted(lt))", "lf = sorted(lf)", f"lf.append((u, {at(5)}, 'a'))", f"lf.append((v, x, {repr(r.choice('abc'))}))", "y ^= len(lf)"])
        if texts and r.random() < .5:
            return write()
        k = r.random()
        if (tables or texts) and r.random() < .25:
            return set_work(texts and (not tables or r.random() < .4))
        if tables and r.random() < .4:
            key = lambda: atom() if r.random() < .2 else f"({atom()}) % {r.choice([5, 40, 1000])}"
            pair = lambda: f"{key()}, {key()}"
            return r.choice([f"dd[{key()}] = {whole()}", f"dd[{key()}] = dd.get({key()}, 3) + 1", f"dd[{key()}] += 1", f"del dd[{key()}]", f"dd.pop({key()}, 0)", f"dt[{pair()}] = {atom()}", f"dt[{pair()}] = dt.get(({pair()}), 0) ^ 5",
                             f"st.add({key()})", f"st.add({whole()})", f"st.discard({key()})", f"st.remove({key()})", f"sp.add(({pair()}))", f"sp.discard(({pair()}))", f"lt.append(({pair()}))", f"lt[{at(3)}] = ({pair()})", "dd = { }", "st = set()",
                             f"dl[{key()}] = p", f"dl[{key()}] = [{atom()}]", f"dl[{key()}].append(1)", "dd = dd.copy()", "dd.update(dd)", f"for t_ in range({r.randrange(40)}): st.add(t_ * {atom()} % 1009)", f"for t_ in range({r.randrange(30)}): dd[t_ * 7 % 31] = t_",
                             f"fd[{r.choice(floats)}] = {atom()}", "dd.clear()"] if own else [f"dd[{key()}] = {whole()}", f"st.add({key()})", f"dt[{pair()}] = {atom()}"])
        if given and r.random() < .3:                # own things that hold given ones
            return r.choice(["p = g[:] if len(g) > 9 else p", f"m[{at(3)}] = [g[0], len(g)]", "if len(q) < 99: q.extend(g)", "m.append([*g])" if writes else "q.append(len(h))", "o = Box(g[0])", "p = [z for z in g]",
                             *(["p = g", f"m[{at(3)}] = g", "o.w = g", "m.append(c.w)", f"p = h[{at(2)}]", "o = spare(c, x)", "o = c", "g = p", "c = o", f"g[{at(4)}] = {whole()}", f"c.v ^= {atom()}", "h.append(q)", f"gd[{at(5)}] = x", f"gs.add({atom()})", f"gs.discard({at(9)})", "if len(gd): gd.clear()", "if len(g) < 50: g.append(x)"] if writes else
                               ["r = g", f"r = h[{at(2)}]", "r = c.w", *([f"n = [g, h[{at(2)}]]", "n = h"] if holds else [])])])
        if k < .5:
            return f"{r.choice([f'p[{at(4)}]', f'm[{at(3)}][{at(2)}]', 'o.v', f'o.w[{at(2)}]'])} {r.choice(['=', '+=', '^='])} {whole()}"
        return r.choice([f"q.append({whole()})", f"q.append({atom()})", "q.pop()", "if len(q) < 99: q.extend(p)", "o = Box(x)", "o.w = p", "o.w = q", "p = [x, y, a, b]", "p = [1] * 5", f"m[{at(3)}] = {r.choice(['p', 'q', 'o.w'])}",
                         "q = []", f"m = [[{atom()}] * 2 for _ in range(3)]", "m.append(p)", f"o = spare(o, {atom()})", "p = o.w"])

    def whole(d=0):
        k = r.random()
        if d > 1 or k < .35:
            return atom()
        if k < .7:
            return f"({whole(d + 1)} {r.choice('+-+-*')} {whole(d + 1)})"
        if k < .8:
            return f"({whole(d + 1)} {r.choice(['%', '//'])} {r.choice([3, 8, 10, atom()])})"
        if k < .87:
            return f"({whole(d + 1)} {r.choice('&|^')} {r.choice([7, 255, atom()])})"
        if texts and r.random() < .4:
            return read()
        if k < .9:
            return f"({whole(d + 1)} {r.choice(['<<', '>>'])} {r.randrange(5)})"
        if (tables or texts) and r.random() < .15:
            return set_looks(texts and (not tables or r.random() < .4))
        if tables and r.random() < .35:
            return r.choice(["order(st)", "order(st)", "items(dd)", "len(st)", "len(dd)", "len(sp)", "len(dt)", "crossed(lt)", "pairs(sp)", f"int({atom()} in st)", f"int({atom()} in dd)", f"dd.get({atom()}, -1)", f"dt.get(({atom()}, 1), 0)", f"int(({atom()}, {atom()}) in sp)",
                             f"lt[{at(3)}][{r.randrange(2)}]", *(["len(dl)", "len(fd)", f"total(dl.get({atom()}, p))"] if own else []), *(["order(gs)", "items(gd)", f"gd[{at(5)}]", f"int({atom()} in gs)"] if given else [])])
        if given and r.random() < .5:
            return r.choice([f"g[{at(4)}]", f"h[{at(2)}][{at(2)}]", "c.v", f"c.w[{at(2)}]", "len(g)", "len(h)", f"total({r.choice(['g', 'c.w', f'h[{at(2)}]', 'r'])})", f"r[{at(2)}]", f"n[{at(2)}][{at(2)}]" if holds else "g[0]", "twice(c)", "sum(g)",
                             "int(r is g)", "int(c.w is g)", "int(h[0] is h[1])"])
        if own and .9 < k < .96:
            return r.choice([f"p[{at(4)}]", f"m[{at(3)}][{at(2)}]", "o.v", f"o.w[{at(2)}]", "len(q)", f"q[{at(3)}]", f"total({r.choice(['p', 'q', 'o.w', f'm[{at(3)}]'])})", "len(m)"])
        if known and k < .95:
            return f"{r.choice(known)}({atom()}, {atom()}, {r.choice(floats)})"
        return r.choice([f"min({atom()}, {atom()})", f"abs({atom()})"])

    def real(d=0):
        k = r.random()
        if d > 1 or k < .4:
            return r.choice([*floats, "0.5", "-3.0", f"({atom()} / {r.choice([2, 7, atom()])})"])
        return f"({real(d + 1)} {r.choice('+-*/')} {real(d + 1)})"

    def test():
        return f"{atom()} {r.choice(['<', '<=', '>', '>=', '==', '!='])} {atom()}" if r.random() < .8 else f"{real(1)} {r.choice(['<', '>'])} {real(1)}"

    def block(d, pad):
        out = []
        for _ in range(r.randrange(1, 4)):
            k = r.random()
            if (own or texts) and r.random() < .4:
                out.append(pad + (change() if own else write()))
            elif own and r.random() < .1:
                out.append(pad + change())
            elif k < .45:
                out.append(f"{pad}{r.choice(['x', 'y'])} {r.choice(['=', '+=', '-=', '^='])} {whole()}")
            elif k < .6:
                out.append(f"{pad}{r.choice(floats)} = {real()}")
            elif k < .75 and d < 3:
                out += [f"{pad}if {test()}:", *block(d + 1, pad + "    "), *([f"{pad}else:", *block(d + 1, pad + "    ")] if r.random() < .5 else [])]
            elif k < .85 and depth[0] < 2:
                v = f"i{depth[0]}"
                depth[0] += 1
                out += [f"{pad}for {v} in range({r.randrange(-3, 4)}, {r.randrange(3, 12)}):", *block(d + 1, pad + "    ")]
                depth[0] -= 1
            elif k < .9 and depth[0]:
                out.append(f"{pad}if {test()}: {r.choice(['break', 'continue'])}")
            elif given and k < .92 and d < 3:
                out += [f"{pad}for y in {r.choice(['g', 'c.w', 'r', f'h[{at(2)}]'])}:", f"{pad}    if len(q) > 200: break" if own else f"{pad}    y ^= 1", *block(d + 1, pad + "    ")]
            elif k < .94:
                out.append(f"{pad}assert {test()} or x != {r.randrange(5)}")
            else:
                out.append(f"{pad}if {test()}: return {{}}")
        return out
    all_kinds = ["int", "int", "float", "bool", "None", *(["str", "str", "list[str]", "dict[str, int]", "tuple[int, str]", "set[str]", "dict[str, str]", "bytes", "bytes", "list[bytes]"] if texts else []), *(["dict[str, list[int]]", "dict[str, list[int]]"] if texts and own else []), *(["list[int]", "list[list[int]]"] if own else []), *(["dict[int, int]", "set[int]", "list[tuple[int, int]]", "list[tuple[float, int, str]]", "list[tuple[int, int | None]]", "set[int | None]"] if tables else []),
                     *(["list[int]"] if given else [])]
    kind, several = r.choice(all_kinds), r.random() < .25
    pick = lambda *a: lambda: r.choice(a)
    give = {"int": whole, "float": real, "bool": test, "None": lambda: "", "str": word if texts else None, "list[str]": pick("ws", "ws", "s.split()", "sorted(ws)", *(["gw"] if given else [])), "dict[str, int]": pick("ds"), "dict[str, str]": pick("dw"), "dict[str, list[int]]": pick("dg"), "set[str]": pick("ss", "sr", "ss | sr"), "tuple[int, str]": lambda: f"({atom()}, {word()})",
            "list[int]": pick(*(["p", "q", "o.w"] if own else []), *(["g", "h[0]", "g[1:]"] if given else [])), "list[list[int]]": pick("m", "m", "[p, q, p]"), "dict[int, int]": pick("dd", *(["gd"] if given else [])), "set[int]": pick("st", "sq", "st ^ sq"), "list[tuple[int, int]]": pick("lt"), "bytes": byte, "list[tuple[int, int | None]]": pick("ln"), "set[int | None]": pick("sn"), "list[bytes]": pick("yb", "sorted(yb)"), "list[tuple[float, int, str]]": pick("lf", "sorted(lf)")}
    if several:
        kinds = [kind, *(r.choice([k for k in all_kinds if k != "None"]) for _ in range(r.choice([1, 1, 2, 3])))]
        if kind == "None":
            kinds[0] = "int"
        kind, one = f"tuple[{', '.join(kinds)}]", [give[k] for k in kinds]
        give = lambda: ", ".join(g() for g in one)
    else:
        give = give[kind]
    body = ["    x = a", "    y = 1", "    v = u", f"    for i0 in range({r.randrange(1, 15)}):"]
    if own:
        body[3:3] = ["    r = h[0]", *(["    n = [h[0], c.w]"] if holds else [])] if given else []
        body[3:3] = ["    p = [0] * 4", "    q: list[int] = []", "    m = [[1, 2] for _ in range(3)]", "    o = Box(b)"]
    def work():
        """Fills them and takes things out again, in any case"""
        out = [f"    for t_ in range({r.choice([6, 40, 150])}):"]
        k = lambda: f"(t_ * {r.choice([1, 3, 7, 37])} + {r.choice(['a', 'b', '0', '-2'])}) % {r.choice([5, 9, 60, 1000])} - {r.randrange(4)}"
        for _ in range(r.randrange(2, 6)):
            out.append("        " + r.choice([f"st.add({k()})", f"st.discard({k()})", f"sp.add(({k()}, {k()}))", f"sp.discard(({k()}, {k()}))", f"dt[{k()}, {k()}] = t_", f"dt[{k()}, 1] = dt.get(({k()}, 1), 0) + 1", f"dd[{k()}] = t_",
                                               f"if {(z := k())} in dd: del dd[{z}]", f"dd[{k()}] = dd.get({k()}, 0) + 1", f"lt.append(({k()}, {k()}))"]))
        return [*out, "    z_ = order(st) + items(dd) + pairs(sp) + crossed(lt) + len(dt)"]

    if tables:
        body[3:3] = ["    dd: dict[int, int] = { }", "    dt: dict[tuple[int, int], int] = { }", "    st: set[int] = set()", "    sq: set[int] = {b, 2, 3}", "    sp: set[tuple[int, int]] = set()", "    lt = [(a, b), (1, 2), (b, b)]", "    ln: list[tuple[int, int | None]] = [(a, None), (1, b)]", "    sn: set[int | None] = {b, None}", "    dn: dict[tuple[int | None, int], int] = { }", "    lf: list[tuple[float, int, str]] = [(u, a, 'b'), (u, b, 'a')]", *work(),
                     *(["    dl: dict[int, list[int]] = {1: [2]}", "    fd: dict[float, int] = { }"] if own else [])]
    if texts:
        was = len(body)
        body[3:3] = ["    p = [0] * 4", f"    s = {repr(r.choice(TEXTS)) if r.random() < .7 else "f'{a}, {b} ab'"}", "    ws: list[str] = [str(a), 'b', 'a']", "    ds: dict[str, int] = { }", "    ss: set[str] = set()", "    sr: set[str] = {'a', s, 'zz'}", "    dw: dict[str, str] = {'k': 'v'}", "    bs = b'a,b c'", "    yb: list[bytes] = [b'b', b'', bs]", "    db: dict[bytes, int] = { }", "    sb: set[bytes] = {b'a'}", "    dq: dict[tuple[int, int], str] = { }", *(["    dg: dict[str, list[int]] = {'a': [1]}"] if own else [])]
        body[3 + len(body) - was:3 + len(body) - was] = [f"    for j0 in range({r.choice([1, 3, 20])}):", *(f"        {write()}" for _ in range(r.randrange(1, 5)))] if r.random() < .6 else []
    if given and not own:
        body[3:3] = ["    r = h[0]", *(["    n = [h[0], c.w]"] if holds else [])]
    depth[0] = 1
    body += block(1, "        ")
    depth[0] = 0
    body += block(0, "    ") + [f"    return z_ ^ ({give()})" if tables and kind == "int" else f"    return z_ * 0.5 + {give()}" if tables and kind == "float" else f"    return {give()}"]
    return "\n".join([f"@native\ndef {name}({"g: list[int], h: list[list[int]], c: Box, gd: dict[int, int], gs: set[int], t: str, gw: list[str], gg: dict[str, list[int]], gb: bytes, " if given else ""}a: int, b: int, u: float) -> {kind}:", *(x.replace("{}", give()) for x in body)]) + "\n", kind, given


def program(r):
    out, known = ["""@native
class Box:
    v: int
    w: list[int]

    def __init__(self, v: int) -> None:
        self.v = v
        self.w = [v, 1]
""", """@native
def spare(o: Box, k: int) -> Box:
    return Box(k) if k > 5 else o
""", """@native
def twice(o: Box) -> int:
    return o.v * 2 + len(o.w)
""", """@native
def order(s: set[int]) -> int:
    t = 7
    for x in s:
        t = (t * 31 + x) % 1000003
    return t
""", """@native
def letters(s: set[str]) -> int:
    t = 7
    for x in s:
        t = (t * 31 + len(x) * 3 + (ord(x[0]) if x else 0)) % 1000003
    return t
""", """@native
def items(d: dict[int, int]) -> int:
    t = 7
    for k, v in d.items():
        t = (t * 31 + k * 3 + v) % 1000003
    return t
""", """@native
def pairs(s: set[tuple[int, int]]) -> int:
    t = 7
    for a, b in s:
        t = (t * 31 + a * 5 + b) % 1000003
    return t
""", """@native
def crossed(xs: list[tuple[int, int]]) -> int:
    t = 0
    for a, b in xs:
        t += a % 1000 * (b % 1000)
    return t
""", """@native
def total(xs: list[int]) -> int:
    s = 0
    for x in xs:
        s = (s * 3 + x) % 1000003
    return s
"""], []
    for k in range(6):
        src, kind, given = function(r, f"f{k}", known)
        out.append(src)
        if kind == "int" and not given:
            known.append(f"f{k}")
    return "\n\n".join(out)


def load(src, name, exact):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n\n\n{src}")
    spec = importlib.util.spec_from_file_location(name, f.name)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m, f.name


class TooLong(BaseException):
    pass


def too_long(*_):
    raise TooLong


def kind_is_dict(x):
    return hasattr(x, "items")


def outcome(f, a, box, native=False):
    """box: the class Box of the program; native: f puts lists into fields, where an ordinary one is copied if f stays in Python (there is a warning, and a program is not the same then)"""
    things = []
    if f.__code__.co_varnames[:1] == ("g",):
        v, w, same = a[3]
        c = box(v)
        c.w.append(w)
        made = (lambda xs: setattr(b := box(0), "w", xs) or b.w) if w & 1 or native else lambda xs: xs       # (in a program that is compiled: a list of native numbers)
        g = c.w if same & 1 else made([v, 2, w, 5] + [7] * (w & 3))
        row = g if same & 2 else made([w, v])
        things = [g, [row, row if same & 4 else made([3, v, w])], c, {k * v % 11: w + k for k in range(w % 9)}, {k * w for k in range(w % 13)} - {w * 2}, TEXTS[w % len(TEXTS)], (TEXTS[w % 7:] + [str(w)])[:w % 5], {'a': g if same & 4 else made([w, 1]), 'b': made([v]), **{str(k * w): made([k]) for k in range(w % 7)}}, bytes(range(w % 5 * 30, w % 5 * 30 + w % 9))]
    try:
        x = f(*things, *a[:3])
        if type(x) is tuple:                         # (several results: which are the same object?)
            x = repr([dict(y.items()) if kind_is_dict(y) else [*y] if isinstance(y, set) or hasattr(y, "append") else y for y in x]) + str([[y is z for z in [*things[:5], *things[6:8], *x]] for y in x if hasattr(y, "append") or kind_is_dict(y) or isinstance(y, set)])
        x = "dict" if kind_is_dict(x) else "list" if hasattr(x, "append") else type(x).__name__, (repr([*x]) if isinstance(x, set) or hasattr(x, "append") else repr([*x.items()]) if kind_is_dict(x) else repr(x)) + ("" if isinstance(x, (int, float, type(None))) else str([x is y for y in things]))
    except Exception as e:
        x = "raised", type(e).__name__, str(e)
    return *x, repr([list(things[0]), [list(y) for y in things[1]], things[2].v, list(things[2].w), things[3], [*things[4]], [*things[6]], [(k, list(y)) for k, y in things[7].items()]] if things else 0)


def main(first, many):
    from fastpy.core.runtime import runtime
    calls = wrong = given = skipped = raised = taken = copies = long = 0
    signal.signal(signal.SIGALRM, too_long)
    warnings.simplefilter("ignore", RuntimeWarning)  # (a function that stays in Python puts an ordinary list into a native object)
    runtime()
    for seed in range(first, first + many):
        r = random.Random(seed)
        src = program(r)
        puts = {t.partition("(")[0] for t in src.split("\ndef ")[1:] if "o.w = " in t}
        plain = {}
        exec(src, scope := {"__name__": "plain", "native": lambda f: plain.setdefault(f.__name__, f) if f.__name__[0] == "f" else f})
        args = [(r.choice([r.randrange(-9, 30), r.choice(EDGE)]), r.randrange(-9, 30), r.choice([0.0, 1.5, -2.25, 1e300]), (r.randrange(-3, 9), r.randrange(99), r.randrange(8))) for _ in range(12)]
        signal.setitimer(signal.ITIMER_REAL, 1)
        try:
            want = {(n, a): outcome(f, a, scope["Box"], n in puts) for n, f in plain.items() for a in args}
        except TooLong:                              # (x *= x in a loop: numbers that Python does not finish with)
            long += 1
            continue
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        for exact in (False, True):
            m, path = load(src, f"free_{seed}_{exact}", exact)
            got = []
            # functions that put a list in a field: compiled now, as Python runs them until then, and copies an ordinary list that they have made and put there.  If one always stays in Python it is left out
            copied = set()
            for j in {j[0]: j for j in want if j[0] in puts}.values():
                with warnings.catch_warnings(record=True) as w:
                    warnings.simplefilter("always")
                    for a in args:
                        outcome(getattr(m, j[0]), a, m.Box, True)
                if any("copied into native" in str(x.message) for x in w):
                    copied.add(j[0])

            def run(k):
                jobs = [j for j in want if j[0] not in copied] * 3
                random.Random(k).shuffle(jobs)
                got.extend((j, outcome(getattr(m, j[0]), j[1], m.Box, j[0] in puts)) for j in jobs)
            n = runtime().gil_count()
            ts = [threading.Thread(target=run, args=(k,)) for k in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            given += runtime().gil_count() - n
            n = runtime().gil_count()
            more = [j for j in want if j[0] not in copied and getattr(m, j[0]).__code__.co_varnames[:1] == ("g",)]
            got += [(j, outcome(getattr(m, j[0]), j[1], m.Box, j[0] in puts)) for j in more]
            taken, copies = taken + len(more), copies + runtime().gil_count() - n
            for j, x in got:
                calls += 1
                if x[0] == "raised":
                    raised += 1
                if x[:2] == ("raised", "OverflowError") and (not exact or x[2] in ("value does not fit the native int type", "int too big to convert")):
                    skipped += 1                     # a native int did not fit: allowed (in an exact program only for a field of a native class)
                elif x != want[j]:
                    wrong += 1
                    if wrong < 6:
                        print(f"seed {seed} exact={exact} {j}: {x} instead of {want[j]}  {path}")
            if not wrong:
                os.unlink(path)
    if runtime().own_count():
        print("memory is left:", runtime().own_count())
        wrong += 1
    print(f"fuzz_free: {many - long} programs, {calls} calls in 3 threads, {given} without the GIL ({runtime().gil_lost()} failed and ran again), {copies} times in {taken} calls with lists and objects as arguments, {raised} raised ({skipped} did not fit), {wrong} wrong")
    return wrong > 0 or given - runtime().gil_lost() < calls // 20 or many > 1 and copies < taken // 8              # (that it runs without the GIL often enough to mean something)


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in (sys.argv[1:] + ["0", "20"][len(sys.argv) - 1:]))))
