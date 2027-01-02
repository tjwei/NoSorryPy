"""Functions that always give Python's answer, although their integers have 64 bits.

A number that does not fit is no error here: the function gives up, and Python runs it again from the start, with integers of any size.
That is right as long as nothing that others can see has changed before.  So every operation whose result may not fit must be one of these:

  - shown to fit (passes.ranges), perhaps because the parameters are in a certain range, which is tested when the function is entered;
  - done before the function changes anything that existed when it was called.

A function for which neither can be shown is not compiled.  Guesses (the ranges to try) need no trust: what counts is that ranges() then finds nothing left.

analyse() also finds, for each function: whether it can raise an exception, and whether it certainly ends."""
import ast
import builtins

from . import generators, passes, resume, stale
from .check import is_super
from .ir import BOOL, BYTES, CHAR, CSTR, FLOAT, INT, NONE, OBJ, RT, SET_CHANGES, SETS, STR, Block, Const, Instr, Temp, head, is_buf, is_list, is_ref, leaves, nexts
from .passes import FAR, LEN, STEP, TOP

SMALLEST, LARGEST = 8, 50                            # powers of two that limit the parameters
USUAL = 2**31                                        # fields are expected to hold numbers up to this
DEEP = 2**40                                         # no stack has room for more calls
HERE = "here"                                        # an object that existed before the present statement
BIG = "big"                                          # a number that may not fit in 64 bits when Python does the rest
OUT = "?"                                            # an object that existed before the call, or may have

# runtime functions that change their first argument
CHANGES = {"list_grow", "pop", "set_slice", "set_two", "set_part", "extend", "list_gone", "list_front", "list_del", "list_insert", "sort", "sort_by", "heap", "reverse", "dict_clear", "dict_update", "nd_add_i", "nd_add", "nd_del_i", "dict_del",
           "pd_set", "set_add", "set_del", "set_pop"}
# those that may call __eq__, __hash__, __repr__ ... of an object of an unknown class
RUNS = {"binop", "rich", "contains", "truth", "repr", "str_obj", "format", "extend", "list_find", "list_count", "sort", "sort_by", "heap", "to_list", "nd_find", "nd_add", "dict_del", "dict_update", "dict_copy",
        "pd_get", "pd_set", "slice_at", "set_new", "frozen_new", "set_copy", "set_add", "set_has", "set_del", "set_slice", "slice", "ordinary", "made", "made_end"}
# those that look at something, make something new or raise an exception
QUIET = {"o_list_new", "o_list_repeat", "o_list_grow", "o_pop", "o_extend", "o_new", "o_drop", "o_deep", "o_mark", "o_back", "o_dict_new", "o_dict_clear", "o_dict_copy", "o_dict_update", "o_nd_find", "o_nd_add_i", "o_nd_add", "o_nd_del_i", "o_dict_del", "o_set_new", "o_set_add", "o_set_has", "o_set_del", "o_set_next", "o_set_len", "o_pd_key", "o_pd_get", "o_pd_set", "o_pd_next", "o_pd_val", "o_dict_keys", "o_set_copy", "o_frozen_new", "o_fs_op", "o_fs_cmp", "o_fs_len", "o_fs_least", "o_fs_has", "o_fs_next", "o_fs_fill", "o_set_pop", "o_rich", "o_box_int", "o_box_float", "o_box_bool", "o_unbox_int", "o_unbox_float", "o_unbox_bool", "o_take", "o_view", "gil_ask", "gil_go", "gil_undo", "too_deep", "gil_drop", "gil_take", "gil_kept", "list_new", "list_repeat", "pow_i", "pow_f", "shl", "fdiv_floor", "fmod", "truediv", "f2i", "cmp_if", "math", "traceback", "traceback_at", "enter", "leave", "code_at", "argc", "unbox_int", "fits", "unbox_float", "unbox_bool", "want_int", "want_float", "want_bool",
         "box_int", "box_float", "maybe_float", "float_or", "box_bool", "box_none", "chr", "char", "str_int", "str_float", "str_cat", "str_eq", "str_cmp", "bytes_cmp", "bytes_has", "byte_in", "bytes_of", "str_has", "char_in", "str_int_", "str_float_", "ord",
         "find_int", "find_float", "reverse", "plain", "dict_new", "dict_clear", "nd_del_i", "nd_add_i", "pd_next", "pd_key", "pd_val", "key_error_i", "key_error", "set_next", "set_len", "rest_len", "set_pop",
         "new", "list_sub", "own_attr", "bad_type", "raise_text", "refuse", "refused", "isa", "mismatch", "settle", "math2", "round_to", "round", "list_grow", "pop", "list_del", "list_insert", "unfit", "dict_keys", "defer", "late", "rank", "nested",
         "now", "shared", "fs_op", "fs_cmp", "fs_len", "fs_least", "fs_has", "fs_next", "fs_fill", "tuple_of", "arr_make", "gen_waits", "epoch", "stale", "stuck", "given", "unguess", "class_attr", "has_attr", "rand_ok", "gen_new", "gen_rest", "gen_end", "gave_up", "exc_catch", "exc_clear", "exc_handled", "exc_handle", "exc_match", "exc_again", "exc_same", "exc_raise"}
ANYTHING = {x for x in RT if x[:4] in ("obj_", "with") or x == "finish_op"} - {"obj_global"}
QUIET |= {"gil_give", "gil_put", "gil_got"}
QUIET |= {"o_" + x for x in "chr char str_int str_float str_obj repr str_cat str_cmp str_has char_in str_int_ str_float_ ord slice binop format list_del list_insert list_find list_count sort sort_by heap to_list reverse bytes_has byte_in bytes_of set_slice set_part slice_two set_two".split()}                     # rt_text.c
QUIET |= {"obj_global", "cell_new", "cell_get", "cell_set", "obj_slice", "slice_two", "set_two", "set_part"}
LATE = {"gv_get", "gv_set_i", "gv_set_f", "set_has_i", "set_add_i", "stands", "item_or"}      # made after everything here (late.py)
assert {x for x in set(RT) - ANYTHING - CHANGES - RUNS - QUIET - LATE if x[:2] != "q_"} <= {"buf_get", "buf_put"}
FRESH = {"slice_two", "list_new", "list_repeat", "dict_new", "set_new", "frozen_new", "set_copy", "fs_op", "new", "slice", "to_list", "dict_copy", "chr", "char", "str_int", "str_float", "str_cat", "str_obj", "repr", "format",
         "box_int", "box_float", "maybe_float", "box_bool", "box_none", "tuple_of", "arr_make"}
COPIES = {"list_repeat", "slice", "to_list", "dict_copy", "set_new", "frozen_new", "set_copy", "extend", "dict_update", "set_slice", "slice_two", "set_two", "set_part"}       # the result holds what an argument held
# builtins that change nothing and only look at their arguments
HARMLESS = {"type", "len", "abs", "repr", "ascii", "tuple", "frozenset", "hash", "id", "min", "max", "sum", "sorted", "hex", "bin", "oct", "pow", "divmod", "round", "isinstance", "issubclass", "callable",
            "bytes", "complex", "slice", "range", "int", "str", "float", "bool"} | {x for x, t in vars(builtins).items() if isinstance(t, type) and issubclass(t, BaseException)}
KEYED = {"pd_get", "pd_set", "dict_del", "nd_find", "nd_add", "set_copy", "frozen_new"}      # these look at the keys of a dict, not at its values
SILENT = {"load", "store", "copy", "iadd", "isub", "imul", "idiv", "imod", "iand", "ior", "ixor", "ishl", "ishr", "fadd", "fsub", "fmul", "fdiv", "fneg", "fabs", "fsqrt", "icmp", "fcmp", "bnot",
          "band", "bor", "bxor", "select", "i2f", "b2i", "f2i", "rangelen", "llen", "lcap", "lget", "aget", "index", "inrange", "blen", "bget", "bslice", "fits", "bufval", "part", "konst", "cget", "tget",
          "fget", "same", "isnull", "tyof", "typeis", "chkty", "nfind", "eat", "ecount", "elive", "ekey", "eget", "retain", "raiseif", "chkset", "stackcheck", "arg", "nargs", "mark", "gencall"}


class Sum:
    """What callers need to know about a function"""
    # where an object comes from: OUT, a parameter (its number), or something inside a parameter ("in", number); made in this call: none of these
    effects = frozenset()                            # {(origin, field or None)}: what it changes
    result = held = frozenset()                      # origins of its result, and of the things that it put into other objects
    reads = frozenset()                              # numbers of the fields it looks at before it returns; None: any
    looks = frozenset()                              # the same, also on the way to an exception
    gives_up = False
    calm = None                                      # like pre: with these arguments it does not give up
    runs = False                                     # may it run Python code?
    asks = frozenset()                               # the functions of modules that it calls, (what Effects.who says, the attribute or None), and None if it may run other code of which nothing is known
    grows = False                                    # may it change the length of a list that existed before?
    pre = {}                                         # parameter, or ("len", parameter) -> interval that a caller from outside must keep to
    post = None                                      # number of a result -> interval; None: it does not return
    raises = True
    ends = False
    resumes = False                                  # may Python do the rest of it (resume.py)?
    late = False                                     # and can its result then be a number that does not fit?
    wild = False                                     # may Python code put numbers of any size into fields while it runs?
    sinks = frozenset()                              # numbers of parameters that it puts into native lists or dicts; BIG: others that may not fit
    odd = False                                      # may there be lists with numbers that do not fit?
    big = False                                      # may its result not fit, if no range of the parameters is known?
    fit = frozenset()                                # numbers of parameters of type `int | None` that must fit in 64 bits, too


def in_place(i):
    """Is it `s ^= t`, which changes its first operand?"""
    return i.op == "rt" and i.mode == "binop" and i.args[0].v >= 7


HASHES = {"nd_find", "nd_add", "dict_del", "dict_update", "dict_copy", "pd_get", "pd_set", "set_new", "frozen_new", "set_copy", "set_add", "set_has", "set_del"}      # those of RUNS that do no more than that


def plain_type(t):
    if getattr(t, "shows", False):                 # its __repr__ is a function of the program
        return False
    """Can values of this type hold no object of an unknown class?"""
    return t in (INT, FLOAT, BOOL, CHAR, STR, BYTES, NONE, CSTR) or head(t) == "array" or isinstance(t, tuple) and t[0] in ("list", "dict", "set", "frozenset", "opt", "tuple") and all(map(plain_type, t[1:]))


class Effects:
    """What a function changes, and what may already be changed when an instruction runs"""

    def __init__(self, f, sums, names, finalizers, here=False):
        """here: count what changed since the start of the present statement, not since the function was called"""
        self.f, self.sums, self.names, self.finalizers, self.here = f, sums, names, finalizers, here
        self.org = {x: {HERE} for x in f.locals if x[0] != "$"} if here else {x: {k} for k, (x, _) in enumerate(f.params)}      # local -> where its object may come from; {}: made in this call
        self.param = {x: k for k, (x, _) in enumerate(f.params)}
        self.held = set()                            # where the things in objects made here may come from
        self.defs, self.reads, self.used, self.looks = {}, set(), set(), set()
        self.runs = self.grows = self.wild = False
        self.lost = lost(f)
        for b in f.blocks:
            for i in [*b.ins, b.term]:
                if i.op != "release":
                    self.used |= {a.n for x in i.args for a in (x if isinstance(x, tuple) else (x,)) if isinstance(a, Temp)}
                if i.dst:
                    self.defs[i.dst.n] = i
        old = None
        while old != (old := (sum(map(len, self.org.values())), len(self.held))):
            for b in f.blocks:
                for i in b.ins:
                    self.track(i)

    def of(self, v):
        """Where the object v may come from"""
        if isinstance(v, Const) or v.ty not in ("ent",) and not is_ref(v.ty) and head(v.ty) not in ("buf", "rec"):
            return set()
        i = self.defs[v.n]
        o = i.op
        if o == "load":
            return self.org.get(i.mode, set())
        if o in ("copy", "chkty", "nfind", "eat"):
            return self.of(i.args[0])
        if o == "select":
            return self.of(i.args[1]) | self.of(i.args[2])
        if o in ("lget", "tget", "fget", "eget", "ekey"):
            return self.inside(i.args[0])
        if o == "rt":
            return set() if i.mode in FRESH else self.of(i.args[0]) if i.mode in ("nd_find", "nd_add", "nd_add_i") else self.held | {OUT}
        if o == "vrt":
            return set() if i.mode in ("tuple", "named", "concat") else {OUT}
        if o == "konst" and self.names[i.mode][0] in ("const", "type", "math", "builtin"):
            return set()
        if o in ("call", "part"):
            c = i if o == "call" else self.defs[i.args[0].n]
            return self.mapped(self.sums[c.mode].result, c)
        return {OUT}

    def inside(self, v):
        return self.held | {o if type(o) is not int else ("in", o) for o in self.of(v)}

    def mapped(self, origins, call):
        """Origins that a callee speaks of, as this function sees them"""
        r = set()
        for o in origins:
            r |= {OUT} if o == OUT else self.of(call.args[o]) if type(o) is int else self.inside(call.args[o[1]])
        return r

    def track(self, i):
        o = i.op
        if o == "store" and not isinstance(i.args[0], Const):
            self.org[i.mode] = self.org.get(i.mode, set()) | self.of(i.args[0])
        elif o in ("lset", "fset", "eset"):
            self.held |= self.of(i.args[-1])
        elif o == "rt":
            for a in i.args:
                if not isinstance(a, Const) and is_ref(a.ty):
                    if i.mode in CHANGES and a is not i.args[0] or i.mode in ("cell_new", "cell_set"):
                        self.held |= self.of(a)
                    if (i.mode in COPIES or in_place(i) and a is i.args[2]) and not (isinstance(a.ty, tuple) and all(x in (INT, FLOAT, BOOL, CHAR, STR) for x in a.ty[1:])):
                        self.held |= self.inside(a)
        elif o in ("vrt", "gencall"):
            for a in i.args:
                if not isinstance(a, Const) and is_ref(a.ty):
                    self.held |= self.of(a)
            if o == "vrt" and i.mode not in ("tuple", "named", "concat"):
                self.held.add(OUT)
        elif o == "call":
            self.held |= self.mapped(self.sums[i.mode].held, i)

    def tame(self, v):
        """Is no code of the user run when this value is compared, hashed or shown?"""
        if isinstance(v, Const) or plain_type(v.ty):
            return True
        i = self.defs[v.n]
        if i.op == "rt" and i.mode in ("box_int", "box_float", "box_bool", "box_none", "str_obj", "repr"):
            return True
        if i.op == "vrt" and i.mode in ("tuple", "named") or i.op == "copy" or i.op == "konst" and self.names[i.mode][0] in ("const", "type", "math", "builtin"):
            return all(map(self.tame, i.args))
        return i.op == "load" and self.f.locals[i.mode] == OBJ and all(self.tame(j.args[0]) for b in self.f.blocks for j in b.ins if j.op == "store" and j.mode == i.mode)

    def quiet(self, v):
        """The same for objects that are only hashed and compared with ==, by methods that do nothing else.  Their fields are read then."""
        m = getattr(getattr(self.f, "lower", None), "m", None)
        reads = m.quiet(v.ty) if m is not None else None
        self.reads |= reads or set()
        return reads is not None

    def change(self, v, field=None):
        return {(o, field) for o in self.of(v)}

    def effects(self, i):
        """What the instruction changes that existed before the call.  With `here`: {(the calls it belongs to, field or None)}"""
        r = self.changes(i)
        return {(() if i.op == "store" else i.within, k) for _, k in r} if self.here else r

    def changes(self, i):
        o, m = i.op, i.mode
        if o == "fget" and i.dst.n in self.used:     # (else it is only released)
            self.reads.add(m)
        if o == "lsetlen" or o == "rt" and m in CHANGES:
            self.grows |= bool(self.of(i.args[0]))
        if o == "store" and self.here and m[0] != "$":
            return {(HERE, None)}
        if o in SILENT:
            return set()
        if o in ("lset", "lsetlen", "eset", "aset"):
            return self.change(i.args[0])
        if o == "fset":
            return self.change(i.args[0], m)
        if o == "release":
            return {(OUT, None)} if self.finalizers else set()
        if o == "call":
            s = self.sums[m]
            self.reads |= s.reads
            self.looks |= s.looks
            self.runs |= s.runs
            self.wild |= s.wild or s.resumes
            self.grows |= s.grows
            r = set()
            for who, field in s.effects:
                r |= {(o, field) for o in self.mapped((who,), i)}
            return r
        if o == "rt" and m[:5] == "cell_":           # (whoever starts again has new cells)
            return {(OUT, None)} if m == "cell_set" and (self.here or self.finalizers) else set()
        if o == "rt" and (m in CHANGES or m in RUNS or m in QUIET):
            r = self.change(i.args[0]) if m in CHANGES else self.change(i.args[1]) if in_place(i) else set()
            self.grows |= bool(r) and in_place(i)
            look = i.args
            if m in KEYED and (head(i.args[0].ty) == "dict" and plain_type(i.args[0].ty[1]) or self.module(i.args[0])):
                look = i.args[1:2]
            look = look[2:] if m == "made" else () if m == "made_end" else look              # (defaultdict and int are known)
            if m in RUNS and not all(self.tame(a) or m in HASHES and self.quiet(a) for a in look if not isinstance(a, Const) and is_ref(a.ty)):
                self.reads.add(None)
                self.runs = True
                r.add((OUT, None))
            return r
        if o == "vrt":
            if m in ("tuple", "named", "concat"):
                return set()
            first = self.defs[i.args[0].n] if i.args and isinstance(i.args[0], Temp) else None
            what = self.names[first.mode] if first and first.op == "konst" else (None,)
            if m == "call" and (what[0] == "math" or what[0] == "builtin" and what[2] in HARMLESS or what[0] == "type") and all(map(self.tame, i.args[1:])):
                return set()
            if m == "call" and what[0] == "helper" and what[2][1]:
                return set()
            if m == "method" and i.args[1:] and self.simple(i.args[1]) and all(map(self.tame, i.args[1:])):
                return set()
            if m == "method" and i.args[1:] and head(i.args[1].ty) in ("set", "frozenset") and what[0] == "const" and what[-1] in (*SETS, *SET_CHANGES) and all(map(self.tame, i.args[1:])):
                self.grows |= (r := self.change(i.args[1]) if what[-1] in SET_CHANGES else set()) != set()
                return r                             # (numbers and strings: no code of the user compares them)
        self.reads.add(None)
        self.runs = True
        return {(OUT, None)}

    def asks(self):
        """See Sum.asks.  What runs only when code has been replaced does not count: something else must have done that before."""
        f, r = self.f, set()
        done, todo, runs = {id(f.blocks[0])}, [f.blocks[0]], (self.reads, self.looks, self.runs, self.grows, self.wild)
        while todo:
            b = todo.pop()
            for i in b.ins:
                if i.op == "call":
                    for x in self.sums[i.mode].asks:
                        if x is not None and type(x[0]) is int:      # the caller's argument
                            w = self.who(i.args[x[0]])
                            x = None if w is None else (w, x[1])
                        r.add(x)
                    continue
                self.reads, self.looks, self.runs, self.grows, self.wild = set(), set(), False, False, False
                self.changes(i)
                if self.runs and not (i.op == "rt" and i.mode in ("obj_op", "rich", "truth", "obj_truth") and all(map(self.calm, i.args))):
                    r.add(self.asked(i))
            go = list(b.term.args)
            if b.term.op == "cbr" and self.is_stale(go[0]):
                go = go[2:]
            for a in [*go, *(i.err for i in b.ins if i.err)]:
                if isinstance(a, Block) and id(a) not in done:
                    done.add(id(a))
                    todo.append(a)
        self.reads, self.looks, self.runs, self.grows, self.wild = runs
        return r

    def is_stale(self, v):
        i = self.defs.get(getattr(v, "n", None))
        return i is not None and i.op == "rt" and i.mode == "stale"

    def calm(self, v, seen=()):
        """tame, or what a function of a module gave, which is known to be written in C if anybody relies on `asks`"""
        if isinstance(v, Const) or self.tame(v):
            return True
        i = self.defs.get(v.n)
        if i is None:
            return False
        if i.op == "copy":
            return self.calm(i.args[0], seen)
        if i.op == "load":
            return i.mode[0] != "$" and i.mode not in self.param and i.mode not in seen and all(self.calm(j.args[0], (*seen, i.mode)) for b in self.f.blocks for j in b.ins if j.op == "store" and j.mode == i.mode)
        return i.op == "vrt" and self.asked(i, seen) is not None or i.op == "rt" and i.mode == "obj_op" and all(self.calm(a, seen) for a in i.args)

    def asked(self, i, seen=()):
        """What a call of a function of a module calls (see bridge.py), or None"""
        if i.op != "vrt" or i.mode not in ("call", "method"):
            return None
        n = 1 + (i.mode == "method")                 # method: the name, then the object
        who = self.who(i.args[n - 1])
        if who is None or not all(self.calm(a, seen) for a in i.args[n:]):
            return None
        if n == 1:
            return who, None
        d = self.source(i.args[0])
        return (who, self.names[d.mode][2]) if d and d.op == "konst" and self.names[d.mode][:2] == ("const", "str") else None

    def source(self, v):
        d = self.defs.get(getattr(v, "n", None))
        while d and d.op in ("copy", "chkty"):
            d = self.defs.get(getattr(d.args[0], "n", None))
        return d

    def who(self, v):
        """The object v: ("global", its name), ("default", function and parameter), the number of a parameter, or None"""
        d = self.source(v)
        if d is None:
            return None
        if d.op == "konst":
            k = self.names[d.mode]
            return (k[0], k[2]) if k[0] in ("global", "default") else ("global", k[2]) if k[0] == "builtin" else None
        if d.op == "rt" and d.mode == "obj_global":
            k = self.source(d.args[1])
            return ("global", self.names[k.mode][2]) if k and k.op == "konst" else None
        if d.op != "load":
            return None
        sets = [j.args[0] for b in self.f.blocks for j in b.ins if j.op == "store" and j.mode == d.mode]
        if d.mode in self.param:
            return None if sets else self.param[d.mode]
        sets = [x for x in sets if not isinstance(x, Const)]                 # (nothing: what the compiler puts there before and after)
        if d.mode[0] != "$" or not 0 < len(sets) < 3:             # (two: what was taken for granted, or what the module has now)
            return None
        who = [self.who(x) for x in sets]
        return who[0] if who[0] == who[-1] else None

    def module(self, v):
        """Is it the module?"""
        i = self.defs.get(getattr(v, "n", None))
        while i and i.op == "copy":
            i = self.defs.get(getattr(i.args[0], "n", None))
        return i is not None and i.op == "konst" and self.names[i.mode][0] == "module"

    def simple(self, v):
        """An object of a type whose methods change nothing"""
        i = self.defs.get(getattr(v, "n", None))
        while i and i.op == "copy" and v.ty == OBJ:
            v = i.args[0]
            i = self.defs.get(getattr(v, "n", None))
        return v.ty in (STR, BYTES) or i is not None and i.op == "rt" and i.mode in ("box_int", "box_float")


def lost(f):
    """ids of the blocks from which the function does not return: only an exception can follow"""
    back = {}
    for b in f.blocks:
        for a in nexts(b):
            back.setdefault(id(a), []).append(b)
    todo = [b for b in f.blocks if b.term.op == "ret" and b is not f.fault]
    found = {id(b) for b in todo}
    while todo:
        for b in back.get(id(todo.pop()), ()):
            if id(b) not in found:
                found.add(id(b))
                todo.append(b)
    return {id(b) for b in f.blocks} - found


def before(f, eff):
    """{id of an instruction: what may be changed before it}, everything that the function changes when it returns"""
    out, start, every, todo = {}, {id(f.blocks[0]): set()}, set(), [f.blocks[0]]
    mine = {id(b): [eff.effects(i) for i in b.ins] for b in f.blocks if id(b) not in eff.lost}
    normal = set(eff.reads), eff.runs, eff.grows
    mine.update({id(b): [eff.effects(i) for i in b.ins] for b in f.blocks if id(b) in eff.lost})
    eff.looks |= eff.reads                           # (with what happens on the way to an exception)
    eff.reads, eff.runs, eff.grows = normal

    def go(a, s):
        if id(a) not in start or not s <= start[id(a)]:
            start[id(a)] = start.get(id(a), set()) | s
            todo.append(a)
    while todo:
        b = todo.pop()
        s = set(start[id(b)])
        for i, e in zip(b.ins, mine[id(b)]):
            if eff.here and i.op == "mark":
                s = set() if not isinstance(i.mode, tuple) else s | {(i.within, i.mode)}           # (the parts of an expression that is done are gone, see Lower.done_with)
            out[id(i)] = frozenset(s)
            s |= e
            if b.catches and i.err and i.err.caught:
                go(i.err, s)
        if id(b) not in eff.lost:
            every |= s
        for a in b.term.args:
            if isinstance(a, Block):
                go(a, s)
    return out, every


def components(funcs):
    """Groups of functions that call each other, those that are called first"""
    calls = {n: {i.mode for b in f.blocks for i in b.ins if i.op == "call"} for n, f in funcs.items()}
    num, low, stack, out = {}, {}, [], []

    def visit(n):
        num[n] = low[n] = len(num)
        stack.append(n)
        for c in calls[n]:
            if c not in num:
                visit(c)
            if c in stack:
                low[n] = min(low[n], low[c])
        if low[n] == num[n]:
            k = stack.index(n)
            out.append((stack[k:], len(stack) - k > 1 or n in calls[n]))
            del stack[k:]
    for n in funcs:
        if n not in num:
            visit(n)
    return out


def within(r, lim):
    return r is None or lim[0] <= r[0] and r[1] <= lim[1]


def wide_type(t):
    from .driver import wide_type
    return wide_type(t)


def step(o, k):
    """Is this the present value of the field k (or of the parameter k), a little changed?"""
    return o and o[0] == k and max(-o[1], o[2]) <= STEP


class Function:
    """The analysis of one function, whose callees are done"""

    def __init__(self, f, sums, names, finalizers, post, fields, field, ranges, memo=None):
        self.memo = {} if memo is None else memo     # what passes.ranges() has already answered
        self.f, self.sums, self.post, self.fields, self.field, self.ranges = f, sums, post, fields, field, ranges
        self.eff = Effects(f, sums, names, finalizers)
        self.before, self.effects = before(f, self.eff)
        stored = {i.mode for b in f.blocks for i in b.ins if i.op == "store"}
        self.fixed = [x if x not in stored else None for x, _ in f.params]
        self.ins = [i for b in f.blocks for i in b.ins]
        self.odd = {id(i) for i in self.ins if i.other or i.op == "chkty" and i.dst and sums[f.name].odd and wide_type(i.dst.ty)}       # lists in which Python may have put large numbers
        self.dead = {id(i) for b in f.blocks if id(b) in self.eff.lost for i in b.ins}
        self.name, self.names, self.finalizers = f.name, names, finalizers
        self.allow, self.since = sums[f.name].resumes, None
        if self.eff.runs or self.eff.wild:           # and that may set fields to anything
            self.fields = {}

    def dirty(self, i):
        """Is something changed before i in a way that matters when Python starts again?  A field that is only written gets the same value again."""
        reads = self.eff.looks if id(i) in self.dead else self.eff.reads | self.sums[i.mode].looks if i.op == "call" else self.eff.reads
        return any(k is None or None in reads or k in reads for _, k in self.before.get(id(i), ()))

    def resumable(self, i, call=False):
        """Can Python start again with the statement of i, if i fails?  call: also with the result of the call i.
        -> the calls in that statement that are done and must not be done again, or None"""
        if i.at is None or not self.allow or any(r is None for _, r in i.at.loops) or resume.renewed(i.at.stmt):
            return None
        if self.since is None:
            self.since = before(self.f, Effects(self.f, self.sums, self.names, self.finalizers, True))[0]
        L, done = self.f.lower, {}
        looks = self.eff.looks | self.eff.reads
        outer = lambda calls: next((c for c in calls if id(c) not in L.open and not any(c is x for x in i.within) or i.hold and c is i.hold[0]), None)      # the outermost one that is done
        gone = [(calls, k) for calls, k in self.since.get(id(i), ()) if isinstance(k, tuple)]
        for calls, k in self.since.get(id(i), ()):
            if not isinstance(k, tuple) and (k is None or None in looks or k in looks):
                c = outer(calls)
                if c is None or id(c) not in L.kept and not (i.hold and c is i.hold[0]):
                    return None
                done[id(c)] = c, i.hold[1] if i.hold and c is i.hold[0] else L.kept[id(c)]
        where = lambda c: (c.lineno, c.col_offset, c.end_lineno or 0, c.end_col_offset or 0)
        outside = sorted((c for c, _ in done.values()), key=lambda c: (*where(c)[:2], -where(c)[2], -where(c)[3]))      # (always in the same order: what is inside of one that is there is not added)
        for c in [*outside, *([i.node] if call and i.node is not None else [])]:
            for n in resume.whole(resume.before(i.at.stmt, c) or ()):       # what may have been changed by it
                if id(n) in L.kept and not any(n is x for c, _ in done.values() for x in ast.walk(c)):
                    done[id(n)] = n, L.kept[id(n)]
        for n in resume.sides(i.node) if call and i.node is not None else ():            # (if the method returns NotImplemented: see resume.Other)
            if not isinstance(n, (ast.Name, ast.Constant)) and id(n) not in done:
                if id(n) not in L.kept:
                    return None
                done[id(n)] = n, L.kept[id(n)]
        while need := [calls for calls, k in gone if (c := outer(calls)) is None or id(c) not in done if any(x in k for _, x in done.values())]:         # what they are a part of has to do
            for calls in need:
                c = outer(calls)
                if c is None or id(c) not in L.kept:
                    return None
                done[id(c)] = c, L.kept[id(c)]
        done = sorted(done.values(), key=lambda c: where(c[0]))
        nodes = [c for c, _ in done]
        if call and i.node is None or (done or call) and not resume.replaceable(i.at.stmt, nodes + [i.node] * call, L.again):
            return None
        return done

    def look(self, pre):
        """With parameters in these intervals: (what prevents it, facts, calls whose arguments must be tested, does it ever give up)"""
        f, name = self.f, self.f.name
        inner = dict(pre)
        for _ in range(8):
            facts = passes.asked(self.memo, f, inner, self.post, False, self.fields, self.field)
            if facts is None:
                return ["too complicated"], None, [], True
            facts.pre = dict(inner)
            facts.over = facts.over | self.odd
            test, grown = [], False
            for i in self.ins:
                if i.op != "call" or id(i) not in facts.args:
                    continue
                lim = pre if i.mode == name else self.sums[i.mode].pre
                for a, (p, t) in zip(facts.args[id(i)], self.sums[i.mode].params):
                    p = p if t == INT else ("len", p)
                    if a is None or p not in lim or within(a[0], lim[p]):
                        continue
                    r, o = a
                    if i.mode == name and o and o[0] == p and p in self.fixed and max(-o[1], o[2]) <= STEP:      # one step from the present value: bounded by the depth
                        want = pre[p][0] + min(o[1], 0) * DEEP, pre[p][1] + max(o[2], 0) * DEEP
                        if not within(want, inner[p]):
                            inner[p] = min(want[0], inner[p][0]), max(want[1], inner[p][1])
                            grown = True
                    else:
                        test.append(i)
                        break
            if not grown:
                break
        else:
            return ["too complicated"], None, [], True
        def calm(i):
            s = self.sums[i.mode]
            return s.calm is not None and all(a is None or (k := p if t == INT else ("len", p)) not in s.calm or within(a[0], s.calm[k])
                                              for a, (p, t) in zip(facts.args.get(id(i), ()), s.params))
        for k, rs in facts.puts.items():             # a field is meant for numbers of a certain size: others are Python's, if there is still time
            test += [i for r, o, i in rs if k in self.ranges and not within(r, self.ranges[k]) and not step(o, k) and not self.dirty(i)]
        may = [i for i in self.ins if not i.soft and (id(i) in facts.over or i in test or i.op == "call" and i.mode != name and self.sums[i.mode].gives_up and id(i) in facts.args and not calm(i))]
        if may:
            may += [i for i in self.ins if i.op == "call" and i.mode == name]
        late = {id(i) for i in may if i.op == "call" and self.sums[i.mode].late and not (i.mode != name and calm(i))}
        plan = {id(i): i for i in may if id(i) in late or self.dirty(i) or f.lower.sig and f.lower.sig.gen}       # (nobody starts a generator again)
        facts.plan = [(i, self.resumable(i, k in late)) for k, i in plan.items()]      # what Python takes over, and the calls that are done then
        facts.plan = [(i, "call" if calls is None and self.allow and i.sig and k not in late else calls) for (i, calls), k in zip(facts.plan, plan)]
        return [i for i, calls in facts.plan if calls is None], facts, test, bool(may)

    def solve(self):
        """Looks for ranges of the parameters that leave nothing in the way"""
        best = self.widest(lambda r: not r[0])
        self.calm = None
        if not best[1] and best[4]:                  # and for those with which it never gives up
            c = self.widest(lambda r: not r[3], best)
            if not c[4]:
                self.calm = c[0]
        return best

    def widest(self, good, start=None):
        grows = self.eff.runs or self.eff.grows
        ints = [x if t == INT else ("len", x) for x, t in self.f.params if t == INT or (is_list(t) or is_buf(t)) and x in self.fixed and not grows]
        best = start or ({}, *self.look({}))
        if not good(best[1:]) and ints:
            def attempt(k):
                pre = {x: (-2**k, 2**k) if type(x) is str else (0, min(2**k, LEN[1])) for x in ints}
                return pre, *self.look(pre)
            for lo in (SMALLEST, LARGEST, 31):       # (a function that calls itself may need wide ranges)
                r = attempt(lo)
                if good(r[1:]):
                    break
            else:
                return best
            best, hi = r, LARGEST + 1
            while hi - lo > (1 if len(self.ins) < 400 else 6 if len(self.ins) < 1500 else 12):         # the widest ranges that do
                k = (lo + hi) // 2
                r = attempt(k)
                if good(r[1:]):
                    best, lo = r, k
                else:
                    hi = k
            for x in ints if len(ints) > 1 and len(self.ins) < 1500 else ():  # which of them matter?
                less = {y: v for y, v in best[0].items() if y != x}
                r = self.look(less)
                if good(r):
                    best = less, *r
        return best


def ends(F, facts, shrink):
    """Does the function certainly end?  shrink: its calls of itself come to an end"""
    return all(n is not None for _, n in facts.trips) and None not in F.eff.looks and all(shrink if i.mode == F.f.name else F.sums[i.mode].ends for i in F.ins if i.op == "call")


def shrinks(F, facts):
    """Do all calls of itself make the same parameter smaller (or larger), and is that parameter bounded where they are?"""
    name, calls = F.f.name, [i for i in F.ins if i.op == "call" and i.mode == F.f.name]
    for k, p in enumerate(F.fixed):
        if p is None or F.f.params[k][1] != INT:
            continue
        a = [facts.args[id(i)][k] for i in calls if id(i) in facts.args]
        if all(x[1] and x[1][0] == p and x[0] for x in a) and (
                all(x[1][2] < 0 and x[0][0] > -2**62 for x in a) or all(x[1][1] > 0 and x[0][1] < 2**62 for x in a)):
            return True
    return False


def known(f, v, defs, stores, params, results):
    """Does the object v, if it is an int, certainly fit in 64 bits?  params, results: those of which that is known"""
    if isinstance(v, Const):
        return True
    i = defs.get(v.n)
    if i is None:
        return False
    if i.op == "rt":
        return i.mode in ("box_int", "box_float", "box_bool", "box_none")
    if i.op == "konst":
        what, _, x = params["names"][i.mode]
        return what == "const" and (type(x) is not int or -2**63 <= x < 2**63)
    if i.op == "load":
        x = i.mode
        if (f.name, x) in params["seen"]:
            return True
        params["seen"].add((f.name, x))              # (a local that only gets its own value: as good as none)
        k = next((k for k, (p, _) in enumerate(f.params) if p == x), None)
        r = (k is None or (f.name, k) in params["fit"]) and all(known(f, a, defs, stores, params, results) for a in stores.get(x, ()))
        params["seen"].discard((f.name, x))
        return r
    if i.op == "copy":
        return known(f, i.args[0], defs, stores, params, results)
    if i.op == "select":
        return all(known(f, a, defs, stores, params, results) for a in i.args[1:])
    return i.op == "call" and i.mode in results


def trusted(f, names):
    """What a function returned, a parameter or a new object is what its type says: only something out of a container has to be tested for Python's sake"""
    odd = [i for b in f.blocks for i in b.ins if i.other and i.op == "rt" and isinstance(i.args[0], Temp)]
    if not odd:
        return
    defs = {i.dst.n: i for b in f.blocks for i in b.ins if i.dst is not None}
    stores = {}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "store":
                stores.setdefault(i.mode, []).append(i.args[0])

    typed = lambda t: isinstance(t, tuple) and t[0] == "opt"

    def sure(v, seen):
        if isinstance(v, Const):
            return True
        i = defs.get(v.n)
        if i is None:
            return False
        if i.op == "load":
            return i.mode in seen or typed(f.locals.get(i.mode)) and all(sure(a, seen | {i.mode}) for a in stores.get(i.mode, ()))
        if i.op in ("copy", "select"):
            return all(sure(a, seen) for a in i.args[i.op == "select":])
        return i.op == "call" and typed(i.dst.ty) or i.op == "rt" and i.mode in ("box_int", "box_float", "box_bool", "box_none", "maybe_float") or i.op == "konst" and names[i.mode][:2] == ("const", "NoneType")
    for i in odd:
        i.other = not sure(i.args[0], frozenset())


SMALL = "opt", INT


def has_value(f):
    """{id of a resume.Point: (the variables that certainly have a value there, {those that may have one: the local that tells, a truth value or a reference})}"""
    L = f.lower
    first = {x: (L.parts(x) or [None])[0] for x in L.sig.locals}
    bit = {y: 1 << k for k, y in enumerate(sorted({y for y in first.values() if y}))}
    full, gone = (1 << len(bit)) - 1, {"$set_" + y: y for y in bit}

    def through(b, s):
        for i in b.ins:
            if i.op == "store" and i.mode in bit:
                s = s & ~bit[i.mode] if isinstance(i.args[0], Const) and i.args[0].v is None else s | bit[i.mode]
            elif i.op == "store" and i.mode in gone and isinstance(i.args[0], Const) and not i.args[0].v:
                s &= ~bit[gone[i.mode]]              # `del x`
            elif i.op == "mark" and not isinstance(i.mode, tuple):
                out[id(i.mode)] = [x for x, y in first.items() if y is None or s & bit[y]], {x: refs[x][0] if refs[x] else "$set_" + y for x, y in first.items() if y and not s & bit[y] and (refs[x] or "$set_" + y in f.locals)}
        return s
    lost = {id(b): sum({bit[gone[i.mode]] for i in b.ins if i.op == "store" and i.mode in gone and isinstance(i.args[0], Const) and not i.args[0].v}) for b in f.blocks}
    refs = {x: [y for y in L.parts(x) if is_ref(f.locals[y])] for x in first}       # these are null without a value
    out, start, todo = {}, {id(f.blocks[0]): sum({bit[x] for x, _ in f.params if x in bit})}, [f.blocks[0]]
    while todo:
        b = todo.pop()
        end = through(b, start[id(b)])
        for a in nexts(b):
            s = start[id(b)] & ~lost[id(b)] if a.caught else end
            if id(a) not in start or start[id(a)] & ~s:
                start[id(a)] = start.get(id(a), full) & s
                todo.append(a)
    for b in f.blocks:
        if id(b) in start:
            through(b, start[id(b)])
    return out


def can_resume(f):
    """Can Python do the rest of this function at all?"""
    L = f.lower
    known = {id(n.func) for n in ast.walk(L.sig.node) if isinstance(n, ast.Call) and is_super(n, L.sig)}
    return not any(is_buf(t) for t in f.locals.values()) and not any(
        isinstance(n, ast.Name) and n.id == "super" and id(n) not in known or isinstance(n, ast.Attribute) and n.attr[:2] == "__" != n.attr[-2:] or
        isinstance(n, (ast.Lambda, ast.FunctionDef)) and n is not L.sig.node for n in ast.walk(L.sig.node))


def sinks(f, sums, field):
    """-> (sinks, big) of f, see Sum.  A number that does not fit is right in Python, but it cannot go into a native list that exists already."""
    from .driver import needs
    if not hasattr(f, "wide"):
        facts = passes.ranges(f, {}, {}, False, {}, field)
        f.wide = (facts.over if facts else {id(i) for b in f.blocks for i in b.ins}) - {id(i) for b in f.blocks for i in b.ins if i.soft}
    ins = [i for b in f.blocks for i in b.ins]
    var, val, out, big = {x: {k} for k, (x, t) in enumerate(f.params) if t == INT}, {}, set(), set()
    of = lambda v: val.get(v.n, set()) if isinstance(v, Temp) else set()
    leaves_it = needs(f.lower.ret) or any(i.op in ("lset", "eset") and needs(i.args[-1].ty) or i.op == "rt" and i.mode in ("pd_set", "extend", "set_slice") and any(needs(a.ty) for a in i.args)
                                          or i.op == "vrt" and any(isinstance(a, Temp) and needs(a.ty) for a in i.args) for i in ins)
    fresh = {i.dst.n for i in ins if i.op == "rt" and i.mode in ("list_new", "dict_new")} if not leaves_it else set()
    kept = {i.mode for i in ins if i.op == "store" and i.mode[0] == "$" and isinstance(i.args[0], Temp) and i.args[0].n in fresh}
    news = fresh | {i.dst.n for i in ins if i.op == "load" and i.mode in kept}       # lists that the present statement makes
    old = None
    while old != (old := (sum(map(len, var.values())), sum(map(len, val.values())), len(out))):
        for i in ins:
            o, r = i.op, set()
            if o == "store" and i.args[0].ty == INT:
                var[i.mode] = var.get(i.mode, set()) | of(i.args[0])
            elif o == "load":
                r = var.get(i.mode, set())
            elif o == "call":
                s = sums[i.mode]
                for k in s.sinks:
                    out |= {BIG} if k == BIG else of(i.args[k])
                r = set().union(*map(of, i.args), {BIG} if s.big else ())
            elif o in ("imod", "iand") and any(isinstance(a, Const) and a.v >= 0 for a in i.args[o == "imod":]):
                r = set()
            elif i.dst and i.dst.ty == INT and o not in ("lget", "aget", "fget", "eget", "ekey", "llen", "b2i", "ecount", "blen", "index", "bget", "rangelen") or o == "part":
                r = set().union(*map(of, i.args))
            if id(i) in f.wide and i.dst or o == "rt" and i.mode == "unbox_int":
                r = r | {BIG}
            if i.dst:
                val[i.dst.n] = r
            if o in ("lset", "eset") and i.args[-1].ty == INT and getattr(i.args[0], "n", None) not in news:
                out |= of(i.args[-1])
            elif o == "rt" and i.mode == "nd_add_i":
                out |= of(i.args[1])
    for b in f.blocks:
        if b.term.op == "ret" and b is not f.fault:
            big |= set().union(*map(of, b.term.args))
    return frozenset(out), BIG in big


def native_values(L):
    """{id of an expression that makes a list or dict: its type, if that has native storage}"""
    from .driver import needs
    out = {}
    for n in ast.walk(L.sig.node):
        if isinstance(n, (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.BinOp)) or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("list", "sorted", "dict"):
            t = L.ty_or_none(n) if isinstance(getattr(n, "ctx", None), (ast.Load, type(None))) else None
            if t is not None and t != "?" and needs(t):
                out[id(n)] = t
        elif isinstance(n, ast.Starred) and isinstance(n.ctx, ast.Store) and needs(L.ty_or_none(n)):
            out[id(n)] = L.ty_or_none(n)
    return out


def take_over(f, s, more=(), hard=False):
    """Gives the instructions of s.plan the way into Python; more: the same for code that is out of date, see stale.py; hard: can callers not go on with any result?"""
    L, at = f.lower, has_value(f)
    convert = native_values(L) if not L.sig.gen else {}

    def make():
        done = {}
        for i, calls, own in [*((i, c, True) for i, c in s.plan), *((i, c, False) for i, c in more)]:
            if calls == "call":
                L.by_python(next(b for b in f.blocks if any(j is i for j in b.ins)), i, "resume" if BIG in s.sinks else "call")
                continue
            if id(i.at) not in at:                   # nothing leads there: an `except` around code that raises nothing
                continue
            k = i.node if i.op == "call" and i.node is not None and resume.replaceable(i.at.stmt, [*(c for c, _ in calls), i.node], L.again) else None
            key = own or s.resumes, id(i.at), id(k), *(x for _, x in calls)
            if key not in done:
                done[key] = L.takeover(i.at, calls, k, i.line, *at[id(i.at)], convert, "resume" if BIG in s.sinks and (own or s.odd) else "call", None if key[0] else (s.post, hard))
            i.err = done[key]
    L.more_blocks(make)


def small(funcs, names):
    """Values of type `int | None` are objects.  Finds those that certainly fit in 64 bits, if the parameters from outside do: {(function, number of the parameter)}"""
    fit = {(n, k) for n, f in funcs.items() for k, (_, t) in enumerate(f.params) if t == SMALL}
    results = {n for n, f in funcs.items() if f.ret == SMALL}
    params = {"fit": fit, "names": names, "seen": set()}
    info = {}
    for n, f in funcs.items():
        defs, stores = {}, {}
        for b in f.blocks:
            for i in b.ins:
                if i.dst:
                    defs[i.dst.n] = i
                if i.op == "store" and i.args[0].ty not in (INT, FLOAT, BOOL, CHAR):
                    stores.setdefault(i.mode, []).append(i.args[0])
        info[n] = defs, stores
    changed = True
    while changed:
        changed = False
        for n, f in funcs.items():
            for b in f.blocks:
                for i in b.ins:
                    for k, a in enumerate(i.args) if i.op == "call" else ():
                        if (i.mode, k) in fit and not known(f, a, *info[n], params, results):
                            fit.discard((i.mode, k))
                            changed = True
                if n in results and b.term.op == "ret" and b is not f.fault and not all(known(f, a, *info[n], params, results) for a in b.term.args):
                    results.discard(n)
                    changed = True
    for n, f in funcs.items():
        for b in f.blocks:
            for i in b.ins:
                if i.op == "rt" and i.mode == "unbox_int" and known(f, i.args[0], *info[n], params, results):
                    f.sure[id(i)] = TOP
    return fit


def counts(f):
    """Is the result a sum in which each result of a call of the function itself occurs once, and otherwise only small steps?  Then it is at most
    as large as the number of steps that were done, times STEP: nobody can wait until that exceeds FAR.  Marks the additions."""
    if f.ret != INT:
        return False
    defs, home, uses, stores = {}, {}, {}, {}
    for b in f.blocks:
        for i in [*b.ins, b.term]:
            for a in i.args:
                if isinstance(a, Temp) and not (i.op == "store" and i.mode[:5] == "$keep"):
                    uses[a.n] = uses.get(a.n, 0) + 1
            if i.dst:
                defs[i.dst.n], home[i.dst.n] = i, b
            if i.op == "store":
                stores.setdefault(i.mode, []).append((i.args[0], b))
    marks = set()

    def adds(v, b, me, own):
        """Is v, used in block b, such a sum?  me: the variable that may occur in it, once; own: those that occur"""
        if isinstance(v, Const):
            return abs(v.v) <= STEP
        i = defs[v.n]
        if home[v.n] is not b or uses.get(v.n) != 1:
            return False
        if i.op == "call":
            return i.mode == f.name
        if i.op == "load":
            own.append(i.mode)
            return len(own) == 1 and me in (None, i.mode)
        if i.op == "iadd" or i.op == "isub":
            marks.add(id(i))
            return adds(i.args[0], b, me, own) and adds(i.args[1], b, me, own)
        return i.op == "b2i"
    todo, done = [], set()
    for b in f.blocks:
        if b.term.op == "ret" and b is not f.fault:
            own = []
            if not all(adds(a, b, None, own) for a in b.term.args):
                return False
            todo += own
    while todo:
        x = todo.pop()
        if x in done:
            continue
        done.add(x)
        if any(p == x for p, _ in f.params):
            return False
        for v, b in stores.get(x, ()):
            own = []
            if x == "$ret":                          # what the function returns: may be another variable
                if not adds(v, b, None, own):
                    return False
                todo += own
            elif not adds(v, b, x, own):
                return False
    for k in marks:
        f.sure[k] = -FAR, FAR
    return True


def tests(f, i, lims, err):
    """Instructions that give up unless the integer arguments of the call i are in their intervals"""
    out = []
    for a, lim in measure(f, i, lims, out):
        if lim is None or isinstance(a, Const) and within((a.v, a.v), lim):
            continue
        for p, v in (("lt", lim[0]), ("gt", lim[1])):
            c = f.temp(BOOL)
            out += [Instr("icmp", [a, Const(v, INT)], c, p, None, i.line), Instr("raiseif", [c, Const("OverflowError", CSTR), Const("native int overflow", CSTR)], None, None, err, i.line)]
    return out


def measure(f, i, lims, out):
    """The arguments that have limits: numbers, and the lengths of lists and buffers"""
    for a, lim in zip(i.args, lims):
        if lim is None or a.ty == INT:
            yield a, lim
        else:
            for k in range(a.ty[2] if is_buf(a.ty) else 1):
                n = f.temp(INT)
                out.append(Instr("blen", [a], n, k, None, i.line) if is_buf(a.ty) else Instr("llen", [a], n, "null", None, i.line))
                yield n, lim


def guard(f, sums, only=None, field=None, ranges=None):
    """Tests in front of calls whose arguments may be out of range, and of what is put into fields"""
    for b in f.blocks:
        new = []
        for i in b.ins:
            if i.op == "call" and sums[i.mode].pre and (only is None or i in only):
                s = sums[i.mode]
                new += tests(f, i, [s.pre.get(p if t == INT else ("len", p)) for p, t in s.params], i.err)
            if i.op == "call" and only is None:
                new += [Instr("rt", [i.args[k]], None, "fits", i.err, i.line) for k in sorted(sums[i.mode].fit)]
            if i.op == "fset" and only and i in only:
                if not i.err and f.fault not in f.blocks:
                    f.blocks.append(f.fault)
                new += tests(f, Instr("fset", [i.args[1]], line=i.line), [ranges[field(i)]], i.err or f.fault)
                i.err = None
            new.append(i)
        b.ins = new


def reach(funcs, n):
    """n and what it may call"""
    seen, todo = {n}, [n]
    while todo:
        for b in funcs[todo.pop()].blocks:
            for i in b.ins:
                if i.op == "call" and i.mode in funcs and i.mode not in seen:
                    seen.add(i.mode)
                    todo.append(i.mode)
    return seen


def summaries(funcs, names, finalizers, fields, field, ranges, fit=(), want=None, memo=None):
    """The analysis of all functions, given the intervals of the fields; ranges: what is put there at first, not counting many small steps.
    want: names of the functions that Python has to be able to finish, as far as that is known; None: none may"""
    sums, bad, memo = {}, {}, {} if memo is None else memo
    calls_of = {n: sorted({i.mode for b in f.blocks for i in b.ins if i.op == "call"}) for n, f in funcs.items()}
    # functions whose result can be of another type than announced when Python does the rest, because objects of any type are used
    tests = {n for n, f in funcs.items() if f.lower.loose or any(i.other and not i.soft for b in f.blocks for i in b.ins)}
    loose = {n: f.lower.ret not in (NONE, ("any",)) and not tests.isdisjoint(reach(funcs, n)) for n, f in funcs.items()}

    def resumes(n):
        s = sums[n]
        s.resumes = s.gives_up = True
        s.late = funcs[n].lower.ret != NONE and (any(t in (INT, SMALL) for t in leaves(funcs[n].lower.ret)) or BIG in s.sinks or loose[n])
        if BIG in s.sinks:
            for x in sums.values():
                x.odd = True
    for n, f in funcs.items():
        sums[n] = s = Sum()
        s.params = f.params
        s.fit = frozenset(k for x, k in fit if x == n)
    order = components(funcs)
    for group, _ in order if want is not None else ():
        old = None
        while old != (old := [(sums[n].sinks, sums[n].big) for n in group]):
            for n in group:
                calls = calls_of[n]
                key = n, *((sums[x].sinks, sums[x].big) for x in calls)       # (all that it depends on)
                if key not in memo:
                    memo[key] = sinks(funcs[n], sums, field)
                sums[n].sinks, sums[n].big = memo[key]
                if funcs[n].lower.sig and funcs[n].lower.sig.gen and generators.confined(funcs[n]):
                    sums[n].sinks = frozenset()
    for n, f in funcs.items():
        if want is not None and f.lower.sig and f.lower.sig.gen:         # after a `yield` nothing can start again
            want.add(n)
    for n in want or ():
        resumes(n)
    turn = 0
    while turn < len(order):
        group, again = order[turn]
        turn += 1
        while True:                                  # effects first: they do not depend on ranges
            if not effects(funcs, sums, group, names, finalizers) or not again:
                break
        post = {n: s.post for n, s in sums.items() if hasattr(s, "done")}
        hope = len(group) > 1                        # that none of them gives up: if it holds for each while it holds for the others, it does
        k = 0
        while k < len(group):
            n = group[k]
            k += 1
            f, s = funcs[n], sums[n]
            rounds = 0
            if again and len(group) == 1 and not s.resumes:
                post[n] = None                       # what it returns: from nothing upwards
            F = Function(f, sums, names, finalizers, post, fields, field, ranges, memo)
            while True:
                pre, stop, facts, test, may = F.solve()
                if facts is None or n not in post or facts.ret == post[n]:
                    break
                rounds += 1
                if rounds > 4:
                    del post[n]                      # it may return anything
                else:
                    old = post[n]
                    post[n] = facts.ret if old is None or facts.ret is None else {k: (min(r[0], old[k][0]), max(r[1], old[k][1])) for k, r in facts.ret.items()}
                    if post[n] == old:
                        break
            if stop and want is not None and not s.resumes and can_resume(f):         # the same group again, with that
                want.add(n)
                if BIG in s.sinks and not s.odd:             # that matters for all of them
                    return summaries(funcs, names, finalizers, fields, field, ranges, fit, want, memo)
                resumes(n)
                for x in group:
                    bad.pop(x, None)
                    sums[x].gives_up, sums[x].calm, sums[x].pre = sums[x].resumes, None, {}
                turn -= 1
                break
            s.plan = facts.plan if s.resumes and not stop and facts else []
            if stop:
                i = stop[0]
                bad[n] = i if isinstance(i, str) else f"line {i.line}: an integer may not fit in 64 bits after something was changed, and then Python cannot start again"
            s.pre, s.gives_up, s.calm = pre, may, F.calm
            s.post = facts.ret if facts and not s.resumes else {k: TOP for k in range(20)}
            s.ends = facts is not None and ends(F, facts, again and len(group) == 1 and shrinks(F, facts))
            s.test, s.facts, s.inner, s.seen, s.fields = test, facts, facts and facts.pre, dict(post), F.fields
            if f.lower.sig and f.lower.sig.gen and (pre or may and not s.resumes or BIG in s.sinks or not can_resume(f)):
                bad[n] = "a generator in which a number may not fit in 64 bits, where Python cannot go on"
            if hope and (may or pre):
                hope, k = False, 0
                for x in group:
                    sums[x].gives_up, sums[x].calm, sums[x].pre = True, None, {}
                    bad.pop(x, None)
        else:
            for n in group:
                sums[n].done = True
    return sums, bad


def analyse(funcs, table, classes=None, seen=None, memo=None, doubted=()):
    """-> ({function: Sum}, {function: why it cannot be exact}, {field: interval}).  Adds the tests in front of calls.

    seen: {(class, field number): interval of the values that Python code has put there}.  The interval of a field holds those, small numbers and
    all that the functions here put there; when Python code goes beyond it, that has to be noticed, and the functions compiled again.
    memo: what an earlier analysis found out about functions that are still the same.  Where one of `doubted` cannot be exact, all stay as they are: there will be another analysis"""
    memo = {} if memo is None else memo
    first = find(funcs, table, classes or {}, seen, None, memo)
    sums, bad, ranges, finish = find(funcs, table, classes or {}, seen, set(), memo) if first[1] else first
    if bad.keys().isdisjoint(doubted):
        finish()
    return sums, bad, ranges


def find(funcs, table, classes, seen, want, memo):
    """One analysis, see summaries.  Also gives a function that puts the result into the functions."""
    names = {k: what for what, k in table.items()}

    def field(i):
        """The class that a field belongs to, and its number"""
        c = classes[i.args[0].ty[1]]
        while c.base and i.mode < len(c.base.fields):
            c = c.base
        return c.name, i.mode
    ranges = {}
    for c in classes.values():
        for x, (k, t) in c.fields.items():
            if t == INT and type(k) is int and (c.base is None or k >= len(c.base.fields)):
                lo, hi = (seen or {}).get((c.name, k), (0, 0))
                ranges[c.name, k] = min(passes.near(lo), -USUAL), max(passes.far(hi), USUAL)
    steps = set()                                    # fields that are counted up or down
    finalizers = any("__del__" in c.methods for c in classes.values())
    fit = small(funcs, names)
    for f in funcs.values():
        counts(f)
        trusted(f, names)
    for attempt in range(8):
        inside = {k: (max(r[0] - FAR, TOP[0]), min(r[1] + FAR, TOP[1])) if k in steps else r for k, r in ranges.items()}
        sums, bad = summaries(funcs, names, finalizers, inside, field, ranges, fit, want, memo)
        grown = False
        for n, s in sums.items():
            for k, rs in (s.facts.puts if s.facts and n not in bad else {}).items():
                for r, o, i in rs if k in ranges else ():
                    if i in s.test:
                        continue
                    if step(o, k):
                        grown |= k not in steps and o[1:] != (0, 0)
                        if o[1:] != (0, 0):
                            steps.add(k)
                    elif k in ranges and not within(r, ranges[k]):
                        grown = True
                        new = min(r[0], ranges[k][0]), max(r[1], ranges[k][1])
                        if attempt > 5 or new[0] < -2**62 or new[1] > 2**62:
                            del ranges[k]
                        else:
                            ranges[k] = new
        if not grown:
            break
    else:                                            # nothing is known about them
        ranges = {}
        sums, bad = summaries(funcs, names, finalizers, {}, field, {}, fit, want, memo)
    return sums, bad, ranges, lambda: put(funcs, sums, bad, ranges, field, classes, names, finalizers)


def replaced(funcs, sums, bad, names, finalizers, classes):
    """For code that is out of date while it runs: -> (what Python takes over in each function, the functions whose callers want exactly the type they know)"""
    taken = {id(i) for s in sums.values() for i, _ in getattr(s, "plan", None) or ()}
    p = stale.Planner(funcs, sums, bad, lambda n: Function(funcs[n], sums, names, finalizers, {}, {}, None, {}), classes, taken)
    return p.plan(), p.hard


def outdated(funcs, table, classes):
    """The same without `exact`: all that is needed are the effects of the functions"""
    names, sums = {k: what for what, k in table.items()}, {}
    finalizers = any("__del__" in c.methods for c in classes.values())
    for n, f in funcs.items():
        sums[n] = s = Sum()
        s.params, s.plan, s.post = f.params, [], {}
    for group, again in components(funcs):
        while effects(funcs, sums, group, names, finalizers) and again:
            pass
    more, hard = replaced(funcs, sums, {}, names, finalizers, classes)
    for n, f in funcs.items():
        if more.get(n):
            take_over(f, sums[n], more[n], n in hard)
        unused(f)
        for b in f.blocks:
            b.ins = [i for i in b.ins if i.op != "mark"]
    return sums


def effects(funcs, sums, group, names, finalizers):
    """Finds what the functions of the group change; -> was something new found?"""
    changed = False
    for n in group:
        f, s = funcs[n], sums[n]
        e = Effects(f, sums, names, finalizers)
        every = frozenset(before(f, e)[1])
        result = frozenset(o for b in f.blocks if b.term.op == "ret" for a in b.term.args for o in e.of(a))
        new = every, frozenset(e.reads), frozenset(e.looks), result, frozenset(e.held), e.runs, e.grows, e.wild, frozenset(e.asks())
        if new != (s.effects, s.reads, s.looks, s.result, s.held, s.runs, s.grows, s.wild, s.asks):
            s.effects, s.reads, s.looks, s.result, s.held, s.runs, s.grows, s.wild, s.asks = new
            changed = True
    return changed


def put(funcs, sums, bad, ranges, field, classes, names, finalizers):
    more, hard = replaced(funcs, sums, bad, names, finalizers, classes)
    for n, f in funcs.items():
        if n in bad:
            continue
        s = sums[n]
        if s.plan or more.get(n):
            take_over(f, s, more.get(n, ()), n in hard)
        unused(f)
        guard(f, sums, s.test, field, ranges)
        passes.ranges(f, s.inner, s.seen, True, s.fields, field)
    for f in funcs.values():
        for b in f.blocks:
            b.ins = [i for i in b.ins if i.op != "mark"]
    # ---- exceptions
    while True:
        changed = False
        for n, f in funcs.items():
            for b in f.blocks:
                for i in b.ins:
                    if i.op == "call" and i.err and not sums[i.mode].raises:
                        i.err = None
            if sums[n].raises and not any(b is f.fault or any(i.err and not i.err.caught for i in b.ins) for b in reached(f)):
                sums[n].raises, changed = False, True
        if not changed:
            return


def unused(f):
    """Removes the references to values that would only be needed if Python had to take over at some point, which it does not."""
    kept = {i.mode for b in f.blocks for i in b.ins if i.op == "retain" and i.mode}
    old = {}
    for b in f.blocks:
        for i in b.ins:
            if i.op == "load" and i.mode in kept:
                old[i.dst.n] = i.mode
    for b in f.blocks:
        for i in [*b.ins, b.term]:
            if i.op != "release":
                kept -= {old[a.n] for a in i.args if isinstance(a, Temp) and a.n in old}
    for b in f.blocks:
        b.ins = [i for i in b.ins if not (i.op in ("load", "store", "retain") and i.mode in kept or i.op == "release" and old.get(getattr(i.args[0], "n", None)) in kept)]
    for x in kept:
        del f.locals[x]


def reached(f):
    """The blocks that run when nothing goes wrong"""
    out, todo = {id(f.blocks[0]): f.blocks[0]}, [f.blocks[0]]
    while todo:
        for a in nexts(todo.pop()):
            if id(a) not in out:
                out[id(a)] = a
                todo.append(a)
    return out.values()
