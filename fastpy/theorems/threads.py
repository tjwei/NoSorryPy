"""`thread_safe`: while this function runs, other threads may run too, and everything is as if the whole call had happened in one moment.

library/threads.lean says what that means and proves that it is enough to look at each instruction once.  Here they get what they touch:

  own       numbers in variables, and the lists and objects that this call has made and not given away
  fixed     what never changes: the types of these objects
  common    everything else.  Who touches that needs the GIL

To keep it simple, nothing but `own` objects may be in variables at all, here and in every function that is called: then a reference can only get into another own
object, and only the function as a whole has to be looked at for what it takes, gives back and calls.

What has to be believed: `Look.of`.  An instruction that it does not know touches something common.  What may fail is no step: nothing has left the call then, and it
runs once more with the GIL (fastpy/core/free.py)."""
from io import open  # (a program may have put something else in builtins)
import os

from ..core import ir
from ..core.ir import BOOL, FLOAT, INT, NONE, OBJ, Const, Temp
from ..core.parallel import COUNTING, FINE, RUNTIME
from .rules import HOME

OWN, FIXED, COMMON = "own", "fixed", "common"
NUMBERS = (INT, FLOAT, BOOL)
MODULE = "<module>"
# runtime functions on own lists and objects that have a twin which needs no GIL (rt_own.c)
TWINS = {"list_new": "o_list_new", "list_repeat": "o_list_repeat", "list_grow": "o_list_grow", "pop": "o_pop", "extend": "o_extend", "new": "o_new"}
PLACES = {"place", "vacant", "fresh"}                # objects on the stack (stack.py)
LOOKS = {"lget", "llen", "lcap", "fget", "isnull", "copy", "same", "chkty", "typeis", "select", "index", "raiseif"}
SETS = {"lset", "lsetlen", "fset"}
WORDS = {"str": "a string", "bytes": "a bytes object", OBJ: "an object of any type", "list": "a list that holds other things than numbers and lists of them", "dict": "a dict", "set": "a set",
         "frozenset": "a frozenset", "opt": "a value that can be None", "obj": "an object of a class with other fields than numbers and lists of them, or with a __del__",
         "array": "an array", "fn": "a function", "any": "a value of unknown type", "buf": "a buffer", "tuple": "a tuple", "sub": "a part of a list"}


def words(t):
    return "a variable of the module, which other threads see" if type(t) is tuple and t[:2] == ("obj", MODULE) else WORDS.get(ir.head(t), "a Python object")


def own_type(t, classes, seen=()):
    """Can all of an object of this type be made, kept and freed without Python?"""
    if ir.head(t) == "list" and type(t) is tuple:
        return t[1] in NUMBERS or own_type(t[1], classes, seen)
    if ir.head(t) == "obj" and type(t) is tuple and t[1] != MODULE and t[1] in classes and t[1] not in seen:
        return all("__del__" not in c.methods and all(u in NUMBERS or own_type(u, classes, (*seen, t[1])) for _, u in c.fields.values())
                   for x in classes[t[1]].below() for c in x.mro())
    return False


class Look:
    """One function: self.access {(writes, place)}, self.puts {(into, what)}, self.calls, and what stands in the way, self.why [(line, reason)]"""

    def __init__(self, f, funcs, classes, outside):
        """outside: other code calls it, which can give it anything and take anything"""
        self.f, self.funcs, self.classes = f, funcs, classes
        self.access, self.puts, self.calls, self.why, self.cold = set(), set(), set(), [], set()
        if outside:
            for x, t in f.params:
                if t not in NUMBERS:
                    self.no(0, f"it gets '{x}' from outside ({WORDS.get(ir.head(t), 'an object') if not ir.is_list(t) else 'a list'}), which another thread may use as well")
            if f.ret not in (*NUMBERS, NONE):
                self.no(0, "it gives back an object, which Python has to make")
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
        if isinstance(v, Const) and (v.v is None or t in NUMBERS or t == ir.CSTR) or t in (*NUMBERS, NONE, None) or t == OBJ and type_:
            return
        if isinstance(v, Const) or not own_type(t, self.classes):
            raise Common(f"it uses {words(t)}")

    def of(self, i):
        """-> ({(writes, place)}, {(into, what)}, {functions}) or Common"""
        o, m, d = i.op, i.mode, i.dst
        none, read, write = (set(), set(), set()), ({(False, OWN)}, set(), set()), ({(False, OWN), (True, OWN)}, set(), set())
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
            if t is not None and t not in (*NUMBERS, NONE) and not own_type(t, self.classes):
                raise Common(f"it uses {words(t)}")
            return none
        if o in ("retain", "release", "stackcheck"):
            return write if o != "stackcheck" else none
        if o == "fresh" or o == "rt" and m == "new":
            return {(True, OWN), (False, OWN), (False, FIXED)}, set(), set()
        if o in PLACES:
            return write
        if o in SETS or o == "rt" and m in TWINS:
            refs = [a for a in i.args[1:] if ir.is_ref(getattr(a, "ty", None))]
            return {(False, OWN), (True, OWN)}, {(OWN, OWN)} if refs else set(), set()
        if o in LOOKS:
            return ({(False, OWN), (False, FIXED)} if typed else {(False, OWN)}), set(), set()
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
        todo = [(name, None, 0)]
        while todo:
            n, _, line = todo.pop(0)
            if n in self.looks:
                continue
            l = self.looks[n] = Look(funcs[n], funcs, classes, n == name)
            for at, why in l.why:
                self.why.append((at, why) if n == name else (at, f"{why} (in '{n}')"))
            todo += [(g, n, line) for g in sorted(l.calls)]
        self.why.sort()
        self.access = sorted({a for l in self.looks.values() for a in l.access})
        self.puts = sorted({p for l in self.looks.values() for p in l.puts})

    def text(self, label="it"):
        access = ", ".join(f"⟨{'true' if w else 'false'}, .{p}⟩" for w, p in self.access)
        puts = ", ".join(f"⟨.{a}, .{b}⟩" for a, b in self.puts)
        return (f"/- {self.name}: what it touches, and where it puts addresses, with all that it calls -/\n"
                f"theorem {label}_holds : Threads.Safe [{access}] ∧ Threads.Private [{puts}] :=\n  ⟨Threads.enough _ (by decide), Threads.stays _ (by decide)⟩\n#print axioms {label}_holds\n")


def library():
    with open(os.path.join(HOME, "threads.lean")) as f:
        return f.read()
