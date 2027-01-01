"""The C runtime: built once, then loaded; and the table of its functions on objects."""
from io import open  # (a program may have put something else in builtins)
import os

from .. import _build

OBJ, INT, NONE = "obj", "int", "none"
A = "args"                                            # a C array and its length
T, F_ = "ts", "frame"
# runtime functions on objects: (arguments, result, can raise).  A leading ts / frame is supplied by the backend.
RT = {
    "getattr": (["cache", OBJ, OBJ], OBJ, True), "method": (["cache", OBJ, OBJ], OBJ, True),
    "setattr": (["cache", OBJ, OBJ, OBJ], NONE, True), "delattr": ([OBJ, OBJ], NONE, True),
    "global": (["cell", F_, OBJ], OBJ, True), "set_global": ([F_, OBJ, OBJ], NONE, True), "del_global": ([F_, OBJ], NONE, True),
    "dict_or_global": ([F_, OBJ, OBJ], OBJ, True), "dict_or_cell": ([OBJ, OBJ, OBJ], OBJ, True),
    "cell_new": ([OBJ], OBJ, True), "cell_load": ([OBJ, OBJ, INT], OBJ, True), "cell_store": ([OBJ, OBJ], NONE, False), "cell_del": ([OBJ, OBJ, INT], NONE, True),
    "copy_free": ([F_], NONE, False),
    **{f"{p}op{k}": ([OBJ, OBJ], OBJ, True) for k in range(13) for p in ("", "i")}, **{f"test{k}": ([OBJ, OBJ], INT, True) for k in range(6)},
    "concat": (["slot", INT, OBJ, OBJ], OBJ, True),
    "unary": ([INT, OBJ], OBJ, True), "truth": ([OBJ], INT, True), "compare": ([INT, OBJ, OBJ], OBJ, True),
    "contains": ([OBJ, OBJ], INT, True),
    "getitem": ([OBJ, OBJ], OBJ, True), "setitem": ([OBJ, OBJ, OBJ], NONE, True), "delitem": ([OBJ, OBJ], NONE, True), "slice": ([OBJ, OBJ, OBJ], OBJ, True),
    "get_slice": ([OBJ, OBJ, OBJ], OBJ, True), "set_slice": ([OBJ, OBJ, OBJ, OBJ], NONE, True), "len": ([OBJ], OBJ, True),
    "call": ([T, A, OBJ], OBJ, True), "mcall": ([T, A, OBJ], OBJ, True), "call_ex": ([T, OBJ, OBJ, OBJ], OBJ, True), "super": ([OBJ, OBJ, OBJ, OBJ, INT, INT], OBJ, True),
    "kw_merge": ([T, OBJ, OBJ, OBJ], NONE, True),
    "tuple": ([A], OBJ, True), "list": ([A], OBJ, True), "set": ([A], OBJ, True), "dict": ([A], OBJ, True), "join": ([A], OBJ, True),
    "list_append": ([OBJ, OBJ], NONE, True), "set_add": ([OBJ, OBJ], NONE, True), "dict_set": ([OBJ, OBJ, OBJ], NONE, True),
    "list_extend": ([OBJ, OBJ], NONE, True), "set_update": ([OBJ, OBJ], NONE, True), "dict_update": ([OBJ, OBJ], NONE, True), "list_to_tuple": ([OBJ], OBJ, True),
    "convert": ([OBJ, INT], OBJ, True), "format": ([OBJ, OBJ], OBJ, True),
    "iter": ([OBJ], OBJ, True), "next": ([OBJ], OBJ, True), "unpack": (["out", INT, OBJ], NONE, True), "unpack_ex": (["out", INT, INT, OBJ], NONE, True),
    "has_flag": ([OBJ, INT], INT, False), "match_class": ([T, OBJ, OBJ, INT, OBJ], OBJ, True), "match_keys": ([T, OBJ, OBJ], OBJ, True),
    "error": ([T], INT, False), "look": ([T], NONE, True), "catch": ([], OBJ, False), "handle": ([T, OBJ], OBJ, False), "unhandle": ([T, OBJ], NONE, False), "reraise": ([OBJ], NONE, False),
    "setlasti": ([F_, OBJ], NONE, False), "lasti": ([F_], OBJ, False), "match": ([T, OBJ, OBJ], INT, True), "raise_exc": ([OBJ, OBJ], INT, False), "unbound": ([OBJ], NONE, False),
    "special": ([OBJ, OBJ, INT], OBJ, True), "exit_error": ([T, OBJ, OBJ], OBJ, True),
    "import": ([T, F_, OBJ, OBJ, OBJ], OBJ, True), "import_from": ([T, OBJ, OBJ], OBJ, True),
    "function": ([F_, OBJ], OBJ, True), "func_attr": ([OBJ, OBJ, INT], NONE, False), "build_class": ([F_], OBJ, True),
    "leave": ([T, F_], NONE, False), "handed": ([F_], INT, False), "resume": ([T, F_, A, INT, INT, INT], OBJ, False), "pending": ([T], NONE, True), "drop": ([OBJ], NONE, False),
}
SYMBOLS = sorted(RT) + ["push", "gone", "incref0"]

_rt = None


def build():
    import sysconfig

    def read(name):
        with open(os.path.join(os.path.dirname(__file__), name), encoding="utf-8") as f:
            return f.read()
    src = "".join(map(read, ("rt_core.c", "rt_obj.c", "rt_py.c")))
    src = src.replace('#include "rt_par.c"', read("rt_par.c")).replace('#include "rt_own.c"', read("rt_own.c")).replace('#include "rt_text.c"', read("rt_text.c")).replace('#include "rt_bytes.c"', read("rt_bytes.c")).replace('#include "rt_sets.c"', read("rt_sets.c")).replace('#include "rt_give.c"', read("rt_give.c"))
    src = src.replace('#include "rt_py.c"', "")       # both texts take part in the cache key
    core, objs = src.replace('#include "rt_obj.c"', "").split("/* Runtime functions for str, bytes", 1)
    objs, py = objs.split("/* Runtime for ordinary Python code", 1)
    src = core.replace("/* make(address, name)", read("rt_big.c") + "\n/* " + objs.replace('#include "rt_set.c"', read("rt_set.c")) + "\n/* " + py + "\n/* make(address, name)")
    inc, own = sysconfig.get_path("include"), ()
    if os.path.exists(p := os.path.join(inc, "fastpy.h")):      # our own CPython (cpython/patches)
        with open(p, encoding="utf-8") as f:
            own = ("-DFASTPY_PATCHES=" + f.read().split("FASTPY_PATCHES")[1].split()[0],)
    return _build._build("_rtcore", src, ("-I" + os.path.join(inc, "internal"), *own))


def runtime():
    global _rt
    if _rt is None:
        path = _build.shipped("_rtcore") or build()
        _rt = _build._load("_rtcore", path)
        _rt.init(_build.base().api, runtime)
        _rt.init2(type("C", (), {"__init__": lambda self: None}))
    return _rt
