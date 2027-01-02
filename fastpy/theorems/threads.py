"""`thread_safe`: while this function runs, other threads may run too, and everything is as if the whole call had happened in one moment.

library/threads.lean says what that means and proves that it is enough to look at each instruction once.  Here they get what they touch:

  own       numbers in variables, and the lists and objects that this call has made and not given away
  fixed     what never changes: the types of these objects
  given     lists, objects and buffers that the function gets from outside: others can use them too.  It may only read them: what runs without the GIL reads a copy,
            which was made in one moment (rt_own.c, own_copy), and then everything is as if the whole call had happened in that moment (`copied` in the library)
  common    everything else.  Who touches that needs the GIL

To keep it simple, nothing but `own` and `given` objects may be in variables at all, here and in every function that is called: then a reference can only get into an own
object (nothing is put into a given one), and only the function as a whole has to be looked at for what it takes, gives back and calls.

What has to be believed: `Look.of`, `Given`, and that a copy looks like the original.  An instruction that is not known touches something common.  What may fail is no step: nothing has left the call then, and it
runs once more with the GIL (fastpy/core/free.py)."""
from io import open  # (a program may have put something else in builtins)
import os
import re

from ..core import ir
from ..core.ir import BOOL, BYTE_TEXT, BYTES, CHAR, ENT, FLOAT, INT, NONE, OBJ, SET_CHANGES, STR, TEXT, Const, Temp
from ..core.parallel import COUNTING, FINE, RUNTIME
from .rules import HOME

OWN, FIXED, GIVEN, COMMON = "own", "fixed", "given", "common"
NUMBERS = (INT, FLOAT, BOOL, CHAR)
MODULE = "<module>"
# runtime functions on own lists, strings and objects that have a twin which needs no GIL (rt_own.c, rt_text.c)
TWINS = {"list_new": "o_list_new", "list_repeat": "o_list_repeat", "list_grow": "o_list_grow", "pop": "o_pop", "extend": "o_extend", "new": "o_new", "tuple": "o_tuple",
         **{x: "o_" + x for x in ("dict_new", "dict_clear", "dict_copy", "dict_update", "nd_find", "nd_add_i", "nd_add", "nd_del_i", "dict_del", "set_new", "set_add", "set_has", "set_del", "set_next", "set_len",
                                  "pd_key", "pd_get", "pd_set", "pd_next", "pd_val", "dict_keys", "set_copy", "frozen_new", "fs_op", "fs_cmp", "fs_len", "fs_least", "fs_has", "fs_next", "fs_fill", "set_pop", "rich", "box_int", "box_float", "box_bool", "unbox_int", "unbox_float", "unbox_bool",
                                  "chr", "char", "str_int", "str_float", "str_obj", "repr", "str_cat", "str_cmp", "str_has", "char_in", "str_int_", "str_float_", "ord", "slice", "binop", "format", "list_del", "list_insert",
                                  "list_find", "list_count", "sort", "sort_by", "heap", "to_list", "reverse", "concat", "bytes_has", "byte_in", "bytes_of", "set_slice", "set_part", "slice_two", "set_two")},
         "str_eq": "str_eq", "bytes_cmp": "bytes_cmp", "find_int": "find_int", "find_float": "find_float"}      # (these need none as they are)
PLACES = {"place", "vacant", "fresh"}                # objects on the stack (stack.py)
LOOKS = {"cget", "nfind", "eat", "ecount", "elive", "ekey", "eget", "tget", "lget", "llen", "lcap", "fget", "isnull", "copy", "same", "chkty", "typeis", "select", "index", "raiseif"}
SETS = {"lset", "lsetlen", "fset", "eset"}
GROWS = {"list_grow", "pop", "extend", "dict_clear", "dict_update", "nd_add_i", "nd_add", "nd_del_i", "dict_del", "set_add", "set_del", "set_pop", "pd_set", "list_del", "list_insert", "sort", "sort_by", "heap", "reverse", "set_slice", "set_part", "set_two"}              # of TWINS: change their first operand
FINDS = {"fs_cmp", "fs_len", "fs_least", "fs_has", "fs_next", "fs_fill", "nd_find", "pd_get", "pd_next", "pd_val", "dict_keys", "set_has", "set_next", "set_len", "rich", "pd_key", "unbox_int", "unbox_float", "unbox_bool",
         "str_eq", "str_cmp", "bytes_cmp", "bytes_has", "byte_in", "str_has", "char_in", "str_int_", "str_float_", "ord", "list_find", "list_count", "find_int", "find_float"}      # of TWINS: only read
HANDS = {"pack", "rest_call", "rest_resume"}         # for Python, which goes on in the middle of a function (resume.py)
SPREADS = {"dict_copy", "dict_update", "slice", "to_list", "extend", "list_repeat", "binop", "set_slice", "set_part", "slice_two", "set_two"}               # of TWINS: what is in their operands goes somewhere, they themselves do not
VIEWS = {"blen", "bget", "bslice"}                   # of buffers
SPEC = re.compile(r"([^{}]?[<>^=])?[-+ ]?0?[0-9]{0,6},?(\.[0-9]{1,2})?[dxXbofFe%s]?")      # what o_format knows
PERCENT = re.compile(r"(?:[^%]|%%|%-?[0-9]{0,6}(\.[0-9]{1,2})?s|%[-0+ ]*[0-9]{0,6}[dixXo]|%[-0+ ]*[0-9]{0,6}(\.[0-9]{1,2})?[fFe])*", re.S)        # what own_percent knows
WORDS = {"str": "a string", "bytes": "a bytes object", OBJ: "an object of any type", "list": "a list of things that are not known well enough", "dict": "a dict with such keys or values", "set": "a set of such things",
         "frozenset": "a frozenset of such things", "opt": "a value that can be None", "obj": "an object of a class that has a __del__, or fields of other types than those that are possible here",
         "array": "an array", "fn": "a function", "any": "a value of unknown type", "buf": "a buffer", "tuple": "a tuple", "sub": "a part of a list"}


def words(t):
    return "a variable of the module, which other threads see" if type(t) is tuple and t[:2] == ("obj", MODULE) else WORDS.get(ir.head(t), "a Python object")


def data(t):
    """Numbers, strings, None, and tuples and frozensets of them: nothing can change them"""
    return t in NUMBERS or t in (STR, BYTES) or (ir.head(t) == "opt" and type(t) is tuple or ir.is_tuple(t) and len(t) > 1 or ir.head(t) == "frozenset" and type(t) is tuple) and all(map(data, t[1:]))


def own_type(t, classes, seen=None):
    """Can all of an object of this type be made, kept and freed without Python?  It can if that holds for every class that can be reached from there, so each is looked at once.
    (seen: those.  One that stands in the way ends it all: then nobody looks at `seen` any more)"""
    seen = set() if seen is None else seen
    if ir.head(t) == "opt" and type(t) is tuple:
        return t[1] in NUMBERS or own_type(t[1], classes, seen)
    if ir.head(t) == "list" and type(t) is tuple:
        return t[1] in NUMBERS or own_type(t[1], classes, seen)
    if t in (STR, BYTES) or ir.is_tuple(t) or ir.head(t) == "frozenset":
        return data(t)
    if ir.head(t) == "set" and type(t) is tuple:
        return data(t[1])
    if ir.head(t) == "dict" and type(t) is tuple:
        return data(t[1]) and (t[2] in NUMBERS or own_type(t[2], classes, seen))
    if ir.head(t) == "obj" and type(t) is tuple and t[1] != MODULE and t[1] in classes:
        if t[1] in seen:
            return True
        seen.add(t[1])
        return all("__del__" not in c.methods and all(u in NUMBERS or own_type(u, classes, seen) for _, u in c.fields.values())
                   for c in {id(c): c for x in classes[t[1]].below() for c in x.mro()}.values())
    return False


def ordered(t):
    """Does o_sort know how to compare them?"""
    return t in (*NUMBERS, STR, BYTES) or ir.is_tuple(t) and all(map(ordered, t[1:]))


def is_set(t, both=True):
    """both: a frozenset, too"""
    return (ir.head(t) == "set" or both and ir.head(t) == "frozenset") and type(t) is tuple and data(t[1])


def items(t):
    """Something with data as its items that own_step knows"""
    return ir.head(t) in ("list", "set", "frozenset", "dict") and type(t) is tuple and data(t[1]) or ir.is_tuple(t) and data(t)


def parts(t):
    """t, and the types of what is in the list or dict t"""
    return {t} | (parts(t[1 if t[0] == "list" else 2]) if type(t) is tuple and t[0] in ("list", "dict") and ir.is_ref(t[1 if t[0] == "list" else 2]) else set())


def steps(f):
    """[(instructions, operands of the `ret`)] for the blocks of f, without those that Given.step learns nothing from: a number never comes `from` a parameter, and makes nothing that does"""
    def can(a):
        return any(map(can, a)) if isinstance(a, tuple) else isinstance(a, Temp) and a.ty not in NUMBERS

    def tells(i):
        if i.op == "call" or i.op == "rt" and i.mode in ("pd_val", "pd_next"):
            return True
        return i.dst is not None and i.dst.ty not in NUMBERS or i.op != "load" and any(map(can, i.args))
    return [([i for i in b.ins if tells(i)], b.term.args if b.term.op == "ret" else ()) for b in f.blocks
            if not (b.cold and any(i.op == "vrt" and i.mode in HANDS for i in b.ins))]      # (Python goes on from there: Look refuses that, so that without the GIL the call fails at the beginning of this block)


class Given:
    """Which variables can hold something that the function `name` gets from outside, or a part of it, in all the functions that it calls.
    self.at: {(function, variable or temporary): name of the parameter where it comes from}"""

    def __init__(self, name, funcs, shared=None):
        """shared: {name: steps of it}, for several proofs about the same functions"""
        shared = {} if shared is None else shared
        self.funcs, self.at, self.back, self.put = funcs, {}, {}, {}      # back: {function that gives one back: parameter}; put: {type of those that are also in an own object: parameter}
        self.todo = [name]
        for x, t in funcs[name].params:
            if t not in NUMBERS:
                self.at[name, x] = x
        self.size = {name: len(self.at)}             # how many of self.at belong to each function
        seen, last = None, {}                        # last: what a function could know when it was looked at the last time; if that is the same, it would say the same again
        while seen != (seen := (len(self.at), len(self.back), len(self.put), len(self.todo))):
            for n in list(self.todo):
                now = self.size.get(n, 0), len(self.back), len(self.put)
                if last.get(n) == now:
                    continue
                last[n] = now
                if n not in shared:
                    shared[n] = steps(funcs[n])
                for ins, ends in shared[n]:
                    for i in ins:
                        self.step(n, i)
                    if ends:
                        for a in ends:
                            if (x := self.of(n, a)) and not data(getattr(a, "ty", None)):       # (nothing can change those)
                                self.back.setdefault(n, x)

    def found(self, n, v, x):
        if (n, v) not in self.at:
            self.at[n, v] = x
            self.size[n] = self.size.get(n, 0) + 1

    def of(self, n, a):
        """The parameter that the operand a comes from, or None"""
        if isinstance(a, tuple):
            return next(filter(None, (self.of(n, x) for x in a)), None)
        return self.at.get((n, a.n)) if isinstance(a, Temp) else None

    def kept(self, t):
        """The same for something of type t that was read out of an own object.  (Classes: one may stand for another)"""
        return self.put.get("obj" if ir.head(t) == "obj" else t)

    def step(self, n, i):
        o, m, d = i.op, i.mode, i.dst
        x = next(filter(None, (self.of(n, a) for a in (i.args[:1] if o == "rt" and m in ("nd_find", "pd_get") else i.args))), None)      # (an entry is part of the dict, not of the key)
        if o == "rt" and m == "pd_next" and x:
            self.found(n, "$value", x)
        elif o == "rt" and m == "pd_val":            # (what the last pd_next has found: in this function, perhaps in another dict)
            x = self.at.get((n, "$value"))
        if o == "call":
            f = self.funcs.get(m)
            if f is None:
                return
            if m not in self.todo:
                self.todo.append(m)
            for (p, _), a in zip(f.params, i.args):
                if y := self.of(n, a):
                    self.found(m, p, y)
            x = self.back.get(m)
        elif o == "store":
            return self.found(n, m, x) if x else None
        elif o == "load":
            x = self.at.get((n, m))
        elif o == "rt" and m == "set_copy" or len(i.args) > 1 and (o == "rt" and m == "binop" or o == "vrt" and m == "method") and is_set(getattr(i.args[1], "ty", None)):
            return                                   # (only data go from one set to another, and the result is a new one, or the one that is changed: that is refused if it is given, see Look)
        elif o in SETS or o == "rt" and m in TWINS and m not in FINDS or o == "vrt":
            if x:                                    # (also when it is the one that is changed: that is refused, see Look)
                for a in i.args:
                    if self.of(n, a):
                        for t in parts(a.ty) - ({a.ty} if o == "rt" and m in SPREADS else set()):
                            self.put.setdefault("obj" if ir.head(t) == "obj" else t, x)
            return
        if d is not None and d.ty not in NUMBERS and o not in PLACES:
            x = x or self.kept(d.ty)
            if x:
                self.found(n, d.n, x)


class Look:
    """One function: self.access {(writes, place)}, self.puts {(into, what)}, self.calls, and what stands in the way, self.why [(line, reason)]"""

    def __init__(self, f, name, funcs, classes, outside, given, consts, nones=()):
        """outside: other code calls it, which can give it anything and take anything; consts: {number of a konst: the string}; nones: the numbers of None"""
        self.f, self.name, self.funcs, self.classes, self.given = f, name, funcs, classes, given
        self.access, self.puts, self.calls, self.why, self.cold = set(), set(), set(), [], set()
        self.owns = {}                               # {type: own_type of it}
        if outside:
            for x, t in f.params:
                if t not in NUMBERS and not ir.is_buf(t) and not self.own(t):
                    self.no(0, f"it gets '{x}' from outside ({WORDS.get(ir.head(t), 'an object') if not ir.is_list(t) else 'a list'}), which another thread may use as well")
            ret = f.ret[1:] if ir.head(f.ret) == "rec" else (f.ret,)
            bad = [t for t in ret if t not in (*NUMBERS, NONE) and not self.own(t)]      # (Python makes them anew when this is over, own_give)
            if bad:
                self.no(0, f"it gives back {words(bad[0])}")
            elif sum(map(ir.is_ref, ret)) > 16:      # (GIL_PUTS)
                self.no(0, "it gives back too many things at once")
            elif (x := given.back.get(name)) and not all(map(data, ret)):
                self.no(0, f"it gives back '{x}', or something in it, and not a copy")
        self.module = {i.dst.n for b in f.blocks for i in b.ins if i.op == "konst" and i.dst.ty not in (STR, BYTES) and i.mode not in nones}      # (None is never counted)
        self.texts = {i.dst.n: consts.get(i.mode) for b in f.blocks for i in b.ins if i.op == "konst" and i.dst.ty == STR}
        self.boxes = {i.dst.n for b in f.blocks for i in b.ins if i.op == "rt" and i.mode in ("box_int", "box_float", "box_bool") and i.dst}
        self.tuples = {i.dst.n: i.args for b in f.blocks for i in b.ins if i.op == "vrt" and i.mode == "tuple"}
        self.fixed = dict(self.texts)                # the same with what is loaded from a variable that never gets anything else
        self.through()
        line = 0
        for b in f.blocks:
            found = []
            for i in b.ins:
                line = i.line or line
                try:
                    found.append(self.of(i))
                except Common as e:
                    if b.cold:                       # hardly ever needed: then the call fails here, and runs with the GIL
                        self.cold.add(id(b))
                        found = []
                        break
                    self.no(line, str(e))
            for access, puts, calls in found:
                self.access |= access
                self.puts |= puts
                self.calls |= calls

    def through(self):
        """What is known of a temporary is known of a variable, too, if that is all it ever gets; and of what is loaded from there"""
        gets, loads = {}, []
        for b in self.f.blocks:
            for i in b.ins:
                if i.op == "store" and not (isinstance(i.args[0], Const) and i.args[0].v is None):
                    gets.setdefault(i.mode, []).append(getattr(i.args[0], "n", None))
                elif i.op == "load" or i.op == "copy":
                    loads.append(i)
        given = {x for x, _ in self.f.params}
        for _ in range(3):
            for i in loads:
                ns = gets.get(i.mode, [None]) if i.op == "load" else [getattr(i.args[0], "n", None)]
                if i.op == "load" and i.mode in given:
                    continue
                if all(n in self.boxes for n in ns):
                    self.boxes.add(i.dst.n)
                for known in self.fixed, self.tuples:
                    if ns[0] in known and all(n in known and (known[n] is known[ns[0]] or known is self.fixed and known[n] == known[ns[0]]) for n in ns):
                        known[i.dst.n] = known[ns[0]]

    def no(self, line, why):
        if (line, why) not in self.why:
            self.why.append((line, why))

    def own(self, t):
        if t not in self.owns:
            self.owns[t] = own_type(t, self.classes)
        return self.owns[t]

    def holds(self, v, type_=False):
        """Checks that the operand v is a number, or a reference to an own object (type_: or to a type)"""
        t = getattr(v, "ty", None)
        if isinstance(v, Const) and (v.v is None or t in NUMBERS or t == ir.CSTR) or t in (*NUMBERS, NONE, None, ENT) or t == OBJ and type_:
            return
        if t == OBJ and isinstance(v, Temp):         # a number in an object, or a tuple of them: nothing else can have made it, if it is not one of the module
            if v.n in self.module:
                raise Common(f"it uses {words(t)} of the module")
            return
        if isinstance(v, Const) or not self.own(t) and not ir.is_buf(t):
            raise Common(f"it uses {words(t)}")

    def of(self, i):
        """-> ({(writes, place)}, {(into, what)}, {functions}) or Common"""
        o, m, d = i.op, i.mode, i.dst
        none, write = (set(), set(), set()), ({(False, OWN), (True, OWN)}, set(), set())
        looks = {(False, GIVEN if any(self.given.of(self.name, a) for a in i.args) else OWN), (False, OWN)}
        if o == "konst":
            if d.ty not in (OBJ, STR, BYTES):               # (a string: the code that runs without the GIL has one of its own, which is never counted)
                raise Common(f"it uses {words(d.ty)}{'' if ir.head(d.ty) == 'obj' else ' of the module'}")
            return {(False, FIXED)}, set(), set()
        if o == "rt" and m in ("traceback", "stale", "epoch") or o == "mark":       # (stale: has the program been changed meanwhile?  What runs without the GIL does not ask: the
            return none                              # call is as good as over at the moment when it starts, and then it was not)
        typed = o in ("fresh", "chkty", "typeis") or o == "rt" and m == "new"
        for k, a in enumerate(i.args):
            self.holds(a, typed and k == (o != "rt"))
        if d is not None and not (o == "load" and ir.head(d.ty) == "rec"):
            self.holds(d, o == "rt" and m == "new")
        if o in ("load", "store"):                   # (variables)
            t = self.f.locals.get(m, dict(self.f.params).get(m))
            if t is not None and t not in (*NUMBERS, NONE, ENT, OBJ) and not self.own(t) and not ir.is_buf(t):
                raise Common(f"it uses {words(t)}")
            return none
        if o in ("retain", "release", "stackcheck"):
            return write if o != "stackcheck" else none
        if o == "fresh" or o == "rt" and m == "new":
            return {(True, OWN), (False, OWN), (False, FIXED)}, set(), set()
        if o in PLACES:
            return write
        self.changes(o in SETS or o == "rt" and m in GROWS and ir.head(getattr(i.args[0], "ty", None)) != "frozenset" or o == "bset", i.args[0] if i.args else None)      # (only one that is being made gets items)
        if o == "same" and all(getattr(a, "ty", None) in (STR, BYTES) for a in i.args):
            raise Common("it asks if two strings are the same object")
        if o == "vrt" and m == "method":
            name, x = self.texts.get(getattr(i.args[0], "n", None)), i.args[1].ty
            if is_set(x) and name in (*ir.SETS, *SET_CHANGES):
                for a in i.args[2:]:
                    if not items(a.ty):
                        raise Common(f"it uses the method '{name}' of a set with {words(a.ty)}")
                self.changes(name in SET_CHANGES and is_set(x, False), i.args[1])
                return {*looks, (True, OWN)}, {(OWN, OWN)}, set()
            if not (x == STR and name in TEXT or x == BYTES and name in BYTE_TEXT):
                raise Common(f"it uses the method '{name}' of {words(x)}" if name else "it calls Python")
            return {*looks, (True, OWN)}, {(OWN, OWN)}, set()
        if o == "rt" and (why := self.odd(m, i.args)):
            raise Common(why)
        if o == "rt" and m == "set_new" and not (isinstance(i.args[0], Const) and i.args[0].v is None):
            raise Common("it makes a set out of something else")
        if o == "rt" and m == "binop":
            self.changes(is_set(i.args[1].ty, False) and i.args[0].v >= 7, i.args[1])
        if o == "rt" and m in FINDS:
            return looks, set(), set()
        if o in SETS or o == "rt" and m in TWINS or o == "vrt" and m in ("tuple", "concat"):
            refs = [a for a in i.args[1:] if ir.is_ref(getattr(a, "ty", None))]
            return {*looks, (True, OWN)}, {(OWN, OWN)} if refs else set(), set()
        if o in LOOKS or o in VIEWS:
            return (looks | {(False, FIXED)} if typed else looks), set(), set()
        if o == "call":
            if m not in self.funcs:
                raise Common(f"it calls '{m}', which is not known")
            return set(), set(), {m}
        if o in FINE and not any(ir.is_ref(getattr(a, "ty", None)) for a in [*i.args, d]) or o == "rt" and m in RUNTIME:
            return none
        raise Common("it prints" if o == "vrt" and m[:5] == "print" else "it calls Python" if o == "vrt" else f"it does something that needs Python ({m if o == 'rt' and type(m) is str else o})")

    def changes(self, yes, a):
        """Checks that a is not given, if it is changed"""
        if yes and (x := self.given.of(self.name, a)):
            raise Common(f"it changes '{x}', or something in it, which it gets from outside, where another thread may use it as well")

    def odd(self, m, args):
        """Why o_... could not do that, or None"""
        t = [getattr(a, "ty", None) for a in args]
        lists = lambda t: ir.head(t) == "list" and type(t) is tuple
        if m == "binop":
            k, number = args[0].v if isinstance(args[0], Const) else None, lambda a: isinstance(a, Temp) and a.n in self.boxes
            a, b = t[1:]
            if k == 3:                               # "..." % (...)
                given = self.tuples.get(getattr(args[2], "n", None), args[2:])
                known = all(getattr(x, "ty", None) == STR or number(x) for x in given)
                return None if a == STR and known and PERCENT.fullmatch(self.fixed.get(getattr(args[1], "n", None)) or "%") else "it does something that needs Python (% with something else than numbers and strings, or a format that is not fixed)"
            if not (k in (1, 4, 5, 6, 8, 11, 12, 13) and is_set(a) and is_set(b) or k in (0, 7) and a == b and a in (STR, BYTES) or k == 0 and lists(a) and a == b or k in (2, 9) and a in (STR, BYTES) and number(args[2]) or k == 2 and (lists(a) and number(args[2]) or b in (STR, BYTES) and number(args[1]))):
                return "it does something that needs Python (an operator of objects)"
        if m == "rich" and not (is_set(t[0]) and is_set(t[1])):
            return "it compares objects"
        if m == "format" and not (args[1].n in self.fixed and SPEC.fullmatch(self.fixed[args[1].n] or "") and (t[0] == STR or args[0].n in self.boxes)):
            return "it formats something in a way that only Python knows"
        if m in ("str_obj", "repr") and not (isinstance(args[0], Temp) and args[0].n in self.boxes):
            return "it makes a string from an object"
        if m in ("set_slice", "set_part", "set_two", "slice_two") and not all(t_ == t[0] for t_ in t if ir.is_ref(t_) and t_ != OBJ):
            return "it puts a list of another kind in the place of a part of a list"
        if m in ("slice", "to_list", "set_slice", "set_part", "set_two", "slice_two") and t[0] not in (STR, BYTES) and not lists(t[0]):
            return f"it takes a part of {words(t[0])}"
        if m in ("list_find", "list_count") and not (lists(t[0]) and data(t[0][1])):
            return "it looks for an object in a list"
        if m == "heap" and not (lists(t[0]) and ordered(t[0][1])):
            return "it uses a heap of other things than numbers, strings and tuples of them"
        if m == "sort" and not (lists(t[0]) and ordered(t[0][1])):
            return "it sorts a list of other things than numbers, strings and tuples of them"
        if m == "sort_by" and not (lists(t[0]) and lists(t[1]) and ordered(t[1][1])):
            return "it sorts by keys that are not numbers, strings or tuples of them"
        if m == "str_int_" and isinstance(args[1], Const) and not 2 <= args[1].v <= 36:
            return "it reads a number in a way that only Python knows"
        return None


class Common(Exception):
    """Something that other threads can see"""


class Proof:
    """name: a function.  self.why: nothing, or where it touches something common.  self.looks: {function: Look} for it and all that it calls"""

    def __init__(self, name, funcs, classes, table=None, shared=None, first=False):
        """table: {key: number} of the objects that the functions refer to; shared: a dict, the same one for several proofs about the same functions, which must not change meanwhile;
        first: stop at the first thing that stands in the way"""
        shared = {} if shared is None else shared
        self.name, self.why, self.looks = name, [], {}
        consts = {k: key[2] for key, k in (table or {}).items() if key[:2] == ("const", "str")}
        nones = {k for key, k in (table or {}).items() if key == ("const", "NoneType", None)}
        self.given = Given(name, funcs, shared.setdefault("steps", {}))
        given = {}                                   # what a Look at a function that is called here sees of `given`
        for (f, v), x in self.given.at.items():
            given.setdefault(f, []).append((v, x))
        todo = [(name, None, 0)]
        while todo:
            n, _, line = todo.pop(0)
            if n in self.looks:
                continue
            key = n, n == name, frozenset(given.get(n, ())), self.given.back.get(n) if n == name else None
            if key not in shared:
                shared[key] = Look(funcs[n], n, funcs, classes, n == name, self.given, consts, nones)
            l = self.looks[n] = shared[key]
            for at, why in l.why:
                self.why.append((at, why) if n == name else (at, f"{why} (in '{n}')"))
            if first and self.why:
                break
            todo += [(g, n, line) for g in sorted(l.calls)]
        self.why.sort()
        self.access = sorted({a for l in self.looks.values() for a in l.access})
        self.puts = sorted({p for l in self.looks.values() for p in l.puts})

    def text(self, label="it"):
        access = ", ".join(f"⟨{'true' if w else 'false'}, .{p}⟩" for w, p in self.access)
        puts = ", ".join(f"⟨.{a}, .{b}⟩" for a, b in self.puts)
        safe, how = ("Taken", "taken") if (False, GIVEN) in self.access else ("Safe", "enough")
        return (f"/- {self.name}: what it touches, and where it puts addresses, with all that it calls -/\n"
                f"theorem {label}_holds : Threads.{safe} [{access}] ∧ Threads.Private [{puts}] :=\n  ⟨Threads.{how} _ (by decide), Threads.stays _ (by decide)⟩\n#print axioms {label}_holds\n")


def library():
    with open(os.path.join(HOME, "threads.lean")) as f:
        return f.read()
