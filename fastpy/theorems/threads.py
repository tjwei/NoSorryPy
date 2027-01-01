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

from ..core import ir
from ..core.ir import BOOL, ENT, FLOAT, INT, NONE, OBJ, Const, Temp
from ..core.parallel import COUNTING, FINE, RUNTIME
from .rules import HOME

OWN, FIXED, GIVEN, COMMON = "own", "fixed", "given", "common"
NUMBERS = (INT, FLOAT, BOOL)
MODULE = "<module>"
# runtime functions on own lists and objects that have a twin which needs no GIL (rt_own.c)
TWINS = {"list_new": "o_list_new", "list_repeat": "o_list_repeat", "list_grow": "o_list_grow", "pop": "o_pop", "extend": "o_extend", "new": "o_new", "tuple": "o_tuple",
         **{x: "o_" + x for x in ("dict_new", "dict_clear", "dict_copy", "dict_update", "nd_find", "nd_add_i", "nd_add", "nd_del_i", "dict_del", "set_new", "set_add", "set_has", "set_del", "set_next", "set_len",
                                  "pd_key", "box_int", "box_float", "box_bool", "unbox_int", "unbox_float", "unbox_bool")}}
PLACES = {"place", "vacant", "fresh"}                # objects on the stack (stack.py)
LOOKS = {"nfind", "eat", "ecount", "elive", "ekey", "eget", "tget", "lget", "llen", "lcap", "fget", "isnull", "copy", "same", "chkty", "typeis", "select", "index", "raiseif"}
SETS = {"lset", "lsetlen", "fset", "eset"}
GROWS = {"list_grow", "pop", "extend", "dict_clear", "dict_update", "nd_add_i", "nd_add", "nd_del_i", "dict_del", "set_add", "set_del"}              # of TWINS: change their first operand
FINDS = {"nd_find", "set_has", "set_next", "set_len", "pd_key", "unbox_int", "unbox_float", "unbox_bool"}      # of TWINS: only read
VIEWS = {"blen", "bget", "bslice"}                   # of buffers
WORDS = {"str": "a string", "bytes": "a bytes object", OBJ: "an object of any type", "list": "a list of things that are not known well enough", "dict": "a dict with such keys or values", "set": "a set of such things",
         "frozenset": "a frozenset", "opt": "a value that can be None", "obj": "an object of a class that has a __del__, or fields of other types than those that are possible here",
         "array": "an array", "fn": "a function", "any": "a value of unknown type", "buf": "a buffer", "tuple": "a tuple", "sub": "a part of a list"}


def words(t):
    return "a variable of the module, which other threads see" if type(t) is tuple and t[:2] == ("obj", MODULE) else WORDS.get(ir.head(t), "a Python object")


def data(t):
    """Numbers, and tuples of them: nothing can change them"""
    return t in NUMBERS or ir.is_tuple(t) and len(t) > 1 and all(map(data, t[1:]))


def own_type(t, classes, seen=()):
    """Can all of an object of this type be made, kept and freed without Python?"""
    if ir.head(t) == "list" and type(t) is tuple:
        return t[1] in NUMBERS or own_type(t[1], classes, seen)
    if ir.is_tuple(t) or ir.head(t) == "set" and type(t) is tuple:
        return data(t) if ir.is_tuple(t) else data(t[1])
    if ir.head(t) == "dict" and type(t) is tuple:
        return data(t[1]) and ir.dict_kinds(t) != "OO" and (t[2] in NUMBERS or own_type(t[2], classes, seen))
    if ir.head(t) == "obj" and type(t) is tuple and t[1] != MODULE and t[1] in classes and t[1] not in seen:
        return all("__del__" not in c.methods and all(u in NUMBERS or own_type(u, classes, (*seen, t[1])) for _, u in c.fields.values())
                   for x in classes[t[1]].below() for c in x.mro())
    return False


def parts(t):
    """t, and the types of what is in the list or dict t"""
    return {t} | (parts(t[1 if t[0] == "list" else 2]) if type(t) is tuple and t[0] in ("list", "dict") and ir.is_ref(t[1 if t[0] == "list" else 2]) else set())


class Given:
    """Which variables can hold something that the function `name` gets from outside, or a part of it, in all the functions that it calls.
    self.at: {(function, variable or temporary): name of the parameter where it comes from}"""

    def __init__(self, name, funcs):
        self.funcs, self.at, self.back, self.put = funcs, {}, {}, {}      # back: {function that gives one back: parameter}; put: {type of those that are also in an own object: parameter}
        self.todo = [name]
        for x, t in funcs[name].params:
            if t not in NUMBERS:
                self.at[name, x] = x
        seen = None
        while seen != (seen := (len(self.at), len(self.back), len(self.put), len(self.todo))):
            for n in list(self.todo):
                for b in funcs[n].blocks:
                    for i in b.ins:
                        self.step(n, i)
                    if b.term.op == "ret":
                        for a in b.term.args:
                            if x := self.of(n, a):
                                self.back.setdefault(n, x)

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
        x = next(filter(None, (self.of(n, a) for a in i.args)), None)
        if o == "call":
            f = self.funcs.get(m)
            if f is None:
                return
            if m not in self.todo:
                self.todo.append(m)
            for (p, _), a in zip(f.params, i.args):
                if y := self.of(n, a):
                    self.at.setdefault((m, p), y)
            x = self.back.get(m)
        elif o == "store":
            return self.at.setdefault((n, m), x) if x else None
        elif o == "load":
            x = self.at.get((n, m))
        elif o in SETS or o == "rt" and m in TWINS and m not in FINDS or o == "vrt":
            if x:                                    # (also when it is the one that is changed: that is refused, see Look)
                for a in i.args:
                    if self.of(n, a):
                        for t in parts(a.ty):
                            self.put.setdefault("obj" if ir.head(t) == "obj" else t, x)
            return
        if d is not None and d.ty not in NUMBERS and o not in PLACES:
            x = x or self.kept(d.ty)
            if x:
                self.at.setdefault((n, d.n), x)


class Look:
    """One function: self.access {(writes, place)}, self.puts {(into, what)}, self.calls, and what stands in the way, self.why [(line, reason)]"""

    def __init__(self, f, name, funcs, classes, outside, given):
        """outside: other code calls it, which can give it anything and take anything"""
        self.f, self.name, self.funcs, self.classes, self.given = f, name, funcs, classes, given
        self.access, self.puts, self.calls, self.why, self.cold = set(), set(), set(), [], set()
        if outside:
            for x, t in f.params:
                if t not in NUMBERS and not ir.is_buf(t) and not own_type(t, self.classes):
                    self.no(0, f"it gets '{x}' from outside ({WORDS.get(ir.head(t), 'an object') if not ir.is_list(t) else 'a list'}), which another thread may use as well")
            if f.ret not in (*NUMBERS, NONE):
                self.no(0, "it gives back an object, which Python has to make")
        self.module = {i.dst.n for b in f.blocks for i in b.ins if i.op == "konst"}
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

    def no(self, line, why):
        if (line, why) not in self.why:
            self.why.append((line, why))

    def holds(self, v, type_=False):
        """Checks that the operand v is a number, or a reference to an own object (type_: or to a type)"""
        t = getattr(v, "ty", None)
        if isinstance(v, Const) and (v.v is None or t in NUMBERS or t == ir.CSTR) or t in (*NUMBERS, NONE, None, ENT) or t == OBJ and type_:
            return
        if t == OBJ and isinstance(v, Temp):         # a number in an object, or a tuple of them: nothing else can have made it, if it is not one of the module
            if v.n in self.module:
                raise Common(f"it uses {words(t)} of the module")
            return
        if isinstance(v, Const) or not own_type(t, self.classes) and not ir.is_buf(t):
            raise Common(f"it uses {words(t)}")

    def of(self, i):
        """-> ({(writes, place)}, {(into, what)}, {functions}) or Common"""
        o, m, d = i.op, i.mode, i.dst
        none, write = (set(), set(), set()), ({(False, OWN), (True, OWN)}, set(), set())
        first = self.given.of(self.name, i.args[0]) if i.args else None
        looks = {(False, GIVEN if any(self.given.of(self.name, a) for a in i.args) else OWN), (False, OWN)}
        if o == "konst":
            if d.ty != OBJ:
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
            if t is not None and t not in (*NUMBERS, NONE, ENT, OBJ) and not own_type(t, self.classes) and not ir.is_buf(t):
                raise Common(f"it uses {words(t)}")
            return none
        if o in ("retain", "release", "stackcheck"):
            return write if o != "stackcheck" else none
        if o == "fresh" or o == "rt" and m == "new":
            return {(True, OWN), (False, OWN), (False, FIXED)}, set(), set()
        if o in PLACES:
            return write
        if first and (o in SETS or o == "rt" and m in GROWS or o == "bset"):
            raise Common(f"it changes '{first}', or something in it, which it gets from outside, where another thread may use it as well")
        if o == "rt" and m == "set_new" and not (isinstance(i.args[0], Const) and i.args[0].v is None):
            raise Common("it makes a set out of something else")
        if o == "rt" and m in FINDS:
            return looks, set(), set()
        if o in SETS or o == "rt" and m in TWINS or o == "vrt" and m == "tuple":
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


class Common(Exception):
    """Something that other threads can see"""


class Proof:
    """name: a function.  self.why: nothing, or where it touches something common.  self.looks: {function: Look} for it and all that it calls"""

    def __init__(self, name, funcs, classes):
        self.name, self.why, self.looks = name, [], {}
        self.given = Given(name, funcs)
        todo = [(name, None, 0)]
        while todo:
            n, _, line = todo.pop(0)
            if n in self.looks:
                continue
            l = self.looks[n] = Look(funcs[n], n, funcs, classes, n == name, self.given)
            for at, why in l.why:
                self.why.append((at, why) if n == name else (at, f"{why} (in '{n}')"))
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
