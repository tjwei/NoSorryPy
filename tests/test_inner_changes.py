"""A function that changes a list or dict inside of one that it is given (dict[str, list[int]], list[dict[int, int]] ...): afterwards the caller's own objects have to look as after Python,
also when one of them is there twice.   python tests/test_inner_changes.py"""
import importlib.util
import os
import sys
import tempfile
import warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# what is done with one container: L a list[int], D a dict[int, int]
LIST = ["{x}.append(1)", "{x}[0] = 9", "{x} += [3]", "{x}.extend([4, 5])", "{x}.pop()", "{x}.sort(reverse=True)", "{x}.clear()", "{x}.insert(0, 8)", "del {x}[0]", "{x}[:] = [6]", "{x}.reverse()", "n += sum({x})"]
DICT = ["{x}[5] = 1", "{x}[1] = 7", "{x}.clear()", "{x}.update({{8: 8}})", "{x}.setdefault(4, 4)", "{x}.pop(1)", "del {x}[1]", "n += len({x})"]
# how the function comes to it, for a dict and a list of them
OF_DICT = ["{s:d[K]}", "x = d[K]\n    {s:x}", "for x in d.values():\n        {s:x}", "for k, x in d.items():\n        {s:x}", "for k in d:\n        {s:d[k]}", "for k in d:\n        x = d[k]\n        {s:x}", "x = d.get(K)\n    if x is not None:\n        {s:x}",
           "x = d.setdefault(K, {new})\n    {s:x}", "x = d.setdefault(Z, {new})\n    {s:x}", "d[Z] = {new}\n    {s:d[Z]}", "x = d.pop(K)\n    {s:x}\n    d[Z] = x", "d[Z] = d[K]\n    {s:d[Z]}", "del d[K]", "d[K] = {new}", "x = d[K]\n    d[K] = {new}\n    {s:x}",
           "x = d.get(Z, {new})\n    {s:x}", "inner(d[K])", "deep(d)", "for x in list(d.values()):\n        {s:x}", "for k in sorted(d):\n        {s:d[k]}", "n += len(set(d)) + len(list(d))\n    {s:d[K]}"]
OF_LIST = ["{s:d[0]}", "x = d[-1]\n    {s:x}", "for x in d:\n        {s:x}", "for i, x in enumerate(d):\n        {s:x}", "for i in range(len(d)):\n        {s:d[i]}", "d.append({new})\n    {s:d[-1]}", "d[0] = d[-1]\n    {s:d[0]}", "x = d.pop()\n    {s:x}\n    d.insert(0, x)",
           "d[0], d[-1] = d[-1], d[0]\n    {s:d[0]}", "inner(d[0])", "deep(d)", "d.reverse()\n    {s:d[0]}", "for x in reversed(d):\n        {s:x}"]


def types():
    """(type of the argument, two arguments of it, how to come to a part, what to do with it, type of a part, a new part)"""
    for t, ops, new in ("list[int]", LIST, "[2, 3]"), ("dict[int, int]", DICT, "{1: 2, 3: 4}"):
        for k, a, b, z in ("str", "'a'", "'bc'", "'z'"), ("int", "4", "6", "70"):
            yield f"dict[{k}, {t}]", [f"{{{a}: {new}, {b}: {new}}}", f"(lambda x: {{{a}: x, {b}: x}})({new})"], [h.replace("K", a).replace("Z", z) for h in OF_DICT], ops, t, new
        yield f"list[{t}]", [f"[{new}, {new}, {new}]", f"(lambda x: [x, {new}, x])({new})"], OF_LIST, ops, t, new


def source():
    for t, args, hows, ops, part, new in types():
        out = [f"@native\ndef inner(x: {part}) -> None:\n    {ops[1].format(x='x')}\n", f"@native\ndef deep(d: {t}) -> None:\n    for x in {'d' if t[0] == 'l' else 'd.values()'}:\n        {ops[0].format(x='x')}\n"]
        for i, how in enumerate(hows):
            for j, op in enumerate(ops):
                body = how.replace("{new}", new)
                while "{s:" in body:
                    a = body.index("{s:")
                    b = body.index("}", a)
                    body = body[:a] + op.format(x=body[a + 3:b]) + body[b + 1:]
                out.append(f"@native\ndef f{i}_{j}(d: {t}) -> int:\n    n = 0\n    {body}\n    return n + len(d)\n")
                if body == how:
                    break
        yield t, args, "\n\n".join(out)


def shown(f, arg):
    """The result or exception, the argument afterwards, and which of its parts is which of those that were there before"""
    d = eval(arg)
    parts = list(d.values() if type(d) is dict else d)
    try:
        r = f(d)
    except Exception as e:
        r = type(e).__name__, str(e)
    now = list(d.values() if type(d) is dict else d)
    return r, repr(d), [type(x).__name__ for x in now], [[x is y for y in parts] for x in now], repr(parts)


def main():
    bad = calls = 0
    for t, args, src in source():
        plain = {}
        exec(src.replace("@native\n", ""), plain)
        for exact in False, True:
            with open(path := os.path.join(tempfile.mkdtemp(), "inner.py"), "w") as f:
                f.write(f"__fastpy_exact__ = {exact}\nfrom fastpy import native\n{src}")
            spec = importlib.util.spec_from_file_location("inner_changes", path)
            spec.loader.exec_module(m := importlib.util.module_from_spec(spec))
            for name in [x for x in plain if x[0] == "f"]:
                for arg in args:
                    want = shown(plain[name], arg)
                    for k in range(3):
                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore")
                            got = shown(getattr(m, name), arg)
                        calls += 1
                        if got != want:
                            bad += 1
                            if bad < 12:
                                print(f"FAILED {t} exact={exact}, call {k + 1}, {arg}\n{src[src.index(f'def {name}('):].split('@native')[0].strip()}\n  here   {got}\n  Python {want}")
                            break
    print(f"test_inner_changes: {f'FAILED {bad}' if bad else 'ok'}, {calls} calls")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
