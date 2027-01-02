"""The IR: functions of basic blocks over typed values.

Values are temporaries (assigned once) or constants.  Python variables are
*locals*: mutable slots read with `load` and written with `store`; backends turn
them into registers.  Nothing here is specific to LLVM or C.

Types: int (64-bit, signed)  float  bool  char (a string of one character, as its number)  none
       str  bytes  ("list", T)  ("dict", K, V)  ("set", T)  ("frozenset", T)  ("obj", class name)  ("opt", T): a T or None, always as an object
       ("tuple", T...): never a value in the IR; the lowering splits it into one value (and one local) for each item
       ("array", typecode)  an array.array of the standard library, written `array['d']`
       ("buf", element, dimensions, strided)  a view of memory that another object owns: address, shape and strides, by value
       ("any",)  written `object`: any value; what is done with it is up to Python
       ("fn", (parameter types), result)  something to call; what it is, is tested at each call
       obj (any Python object)  cstr (a C string constant)  ent (address of an entry of a native dict)  ("rec", T...): what a call with several results returns

How objects are stored: list[int|float|bool] and dict[int, V], dict[K, int|float|bool] in the native containers of rt.h, other lists, dicts and sets as
ordinary Python ones; objects of @native classes have their fields at fixed places.

An instruction that can fail has `err`, the block to continue in when it does;
by then the Python exception is set.  What fails, and how, is part of the
instruction:

  load x | store x, v                 local variables
  copy a
  iadd isub imul a, b                 mode: trap (OverflowError) | wrap (mod 2^64) | nowrap (known to fit)
  idiv imod a, b                      floor semantics; mode trap: ZeroDivisionError, OverflowError; nowrap: b > 0 known
  iand ior ixor a, b
  ishl a, b                           0 <= b < 64 known; mode trap | wrap
  ishr a, b                           0 <= b < 64 known
  fadd fsub fmul fdiv a, b            IEEE; a zero divisor is tested separately
  fneg fabs fsqrt a
  icmp fcmp a, b                      pred: lt le eq ne gt ge; icmp also ult
  bnot a | band bor bxor a, b
  select c, a, b
  i2f b2i f2i a                       f2i truncates; known to fit
  rangelen lo, hi, step               number of items of range(), as an unsigned number; step != 0
  llen l | lcap l | lsetlen l, n      list header; llen with mode `null` gives 0 for null
  lget l, i | lset l, i, v            unchecked element access; lget of a reference is borrowed
  index i, n                          Python index -> 0 <= result < n, or IndexError
  inrange mn, mx, n, (sign, off)...   1 if v+off+... stays in 0..n-1 for v = mn and v = mx, no step overflowing
  aget a, i | aset a, i, v            unchecked element access of an array.array; its length is given by llen
  blen b                              length of dimension `mode`
  bget b, i... | bset b, i..., v      unchecked element access
  bslice b, lo, n                     items lo..lo+n-1 of a one-dimensional view
  fits v                              v, if it is in the range of element type `mode`; else ValueError
  bufval p                            the view in a record made by rt buf_get
  part r                              item `mode` of the results of a call
  konst                               object number `mode` of the module's table (borrowed)
  cget s, i                           unchecked: the character or byte at i
  tget t, i                           unchecked: item of a Python tuple (borrowed)
  fget o | fset o, v                  field number `mode` of an object; fget is borrowed, and null when the field is not set
  same a, b | isnull a | sole a       compare addresses; is this the only reference to a (not null)?
  tyof o                              the type of an object (borrowed)
  typeis o, T... | chkty o, T...      is o an object of the type T (an object)?  mode tells how to look: the name of the type, ("tuple", length),
                                      ("obj", depth, name) for a class or one below it, ("opt", mode) allows None, which is then the last argument.
                                      chkty: gives o, or TypeError
  nfind d, k                          entry of a native dict with int keys, or null
  eat d, i | ecount d | elive e       entries by number, how many there are (with deleted ones)
  ekey e | eget e | eset e, v         key (borrowed) and value of an entry
  vrt name, args                      a runtime function that takes any number of objects (see VRT)
  retain l | release l                reference counts; release accepts null, and with the mode ("stack", (class, ((field, type), ...))...) objects on the stack of these classes
  call f, args                        another IR function
  gencall f, args                     a new generator object of the generator function f; generators.py turns it into a call
  cells                               room for `mode` values, with fget and fset like the fields of an object
  rt name, args                       a runtime function (see RT)
  par args | parout                   the iterations of a loop, shared among threads: 1 if all are done; then what they add up to (parallel.py)
  arg k | nargs                       boxed arguments of an entry function
  raiseif c, exc, msg                 if c: set the exception, continue in err
  place | fresh p, class | vacant p   room for an object on the stack, mode: (number, fields); a new object there, mode: the types of the fields; there is none (stack.py)
  number p, type, v | peek o          the same for a number that becomes an object (mode: int or float); the number in such an object, or in a real one
  moved v, p                          v, or if that is p, where the object of p is now (vrt lift moves it to the heap)
  moves                               how many objects have moved so far by vrt lend
  ticks | tick | lapse o              a count of how often something ran that nobody knows; one more; one more if this is the last reference to o, or null (once.py)
  mark                                the start of the statement `mode` (resume.Point); only for the analysis
  chkset x                            UnboundLocalError; removed by passes.resolve_unbound
  unset x                             x has no value any more; removed by passes.resolve_unbound
  stackcheck                          RecursionError
Terminators: br b | cbr c, b1, b2 | ret v... | reterr | unreachable
"""
from dataclasses import dataclass, field

INT, FLOAT, BOOL, NONE, OBJ, CSTR = "int", "float", "bool", "none", "obj", "cstr"
CHAR, STR, BYTES, ENT = "char", "str", "bytes", "ent"
SCALAR = (INT, FLOAT, BOOL, CHAR)


def is_list(t):
    return isinstance(t, tuple) and t[0] == "list"


def is_sub(t):
    """("sub", X, T): an object of the class X, which is list in all but the name, with items T.  To work with it, it is taken as ("list", T)."""
    return isinstance(t, tuple) and t[0] == "sub"


def is_set(t):
    return isinstance(t, tuple) and t[0] in ("set", "frozenset")


def is_buf(t):
    return isinstance(t, tuple) and t[0] == "buf"


def head(t):
    """"list", "dict", "obj", ... for a type with parts, else the type itself"""
    return t[0] if isinstance(t, tuple) else t


def is_tuple(t):
    return isinstance(t, tuple) and t[0] == "tuple"


class Named(tuple):
    """("tuple", T...) of a class X(NamedTuple): a tuple in all but the class of the object, which is made where Python may see it.  Never equal to the type of a tuple."""
    def __new__(cls, name, fields, types, shows=False):
        t = super().__new__(cls, ("tuple", *types))
        t.name, t.fields, t.shows = name, tuple(fields), shows           # shows: it has a __repr__ or __str__ of its own
        return t

    def __eq__(self, other):
        return self is other or type(other) is Named and self.name == other.name and tuple.__eq__(self, other)

    def __ne__(self, other):
        return not self == other

    def __hash__(self):
        return hash((self.name, tuple.__hash__(self)))

    def __repr__(self):
        return f"{self.name}{tuple(self)}"

    def __reduce__(self):
        return Named, (self.name, self.fields, self[1:], self.shows)


def is_named(t):
    return type(t) is Named


def unnamed(t):
    """The type in ordinary tuples, as a constant for Python: enough to tell which lists and dicts have native storage"""
    return tuple(map(unnamed, t)) if isinstance(t, tuple) else t


def is_opt(t):
    return isinstance(t, tuple) and t[0] == "opt"


def is_ref(t):
    """Is a value of this type a counted reference to a Python object?"""
    return t in (STR, BYTES, OBJ) or isinstance(t, tuple) and t[0] in ("list", "sub", "dict", "set", "frozenset", "obj", "opt", "fn", "any", "array")


def leaves(t):
    """The types of the values that a t is split into."""
    return [x for u in t[1:] if u != NONE for x in leaves(u)] if is_tuple(t) else [t]


def nexts(b):
    """The blocks where the function may go on after b, also after an exception that a `try` in it catches"""
    out = [a for a in b.term.args if isinstance(a, Block)]
    return out + list({id(i.err): i.err for i in b.ins if i.err and i.err.caught}.values()) if b.catches else out


def results(t):
    """What a function whose Python result is a t returns: nothing, one value or a "rec" of several."""
    ts = [] if t == NONE else leaves(t)
    return NONE if not ts else ts[0] if len(ts) == 1 else ("rec", *ts)


def plain_list(t):
    """Is this list an ordinary Python list, or one with native storage?"""
    return kind(t[1]) == "O"


def dict_kinds(t):
    """Storage of keys and values, as one letter each; "OO" is an ordinary Python dict."""
    return ("i" if t[1] == INT else "O") + kind(t[2])


def stored(t):
    """The type in which a list, dict or field holds a t."""
    return OBJ if is_tuple(t) else STR if t == CHAR else t


# element types of buffers: type of the value, LLVM type, C type, size, least and greatest value
ELEM = {"i8": (INT, "i8", "signed char", 1), "u8": (INT, "i8", "unsigned char", 1), "i16": (INT, "i16", "short", 2), "u16": (INT, "i16", "unsigned short", 2),
        "i32": (INT, "i32", "int", 4), "u32": (INT, "i32", "unsigned", 4), "i64": (INT, "i64", "long", 8), "u64": (INT, "i64", "unsigned long", 8),
        "f32": (FLOAT, "float", "float", 4), "f64": (FLOAT, "double", "double", 8), "bool": (BOOL, "i8", "unsigned char", 1)}
ELEMS = list(ELEM)
LIMITS = {e: (0, 2**(8 * s) - 1) if e[0] == "u" else (-2**(8 * s - 1), 2**(8 * s - 1) - 1) for e, (v, _, _, s) in ELEM.items() if v == INT}
LIMITS["u64"] = 0, 2**63 - 1                         # what a native int can hold of it
ARRAY = {"b": "i8", "B": "u8", "h": "i16", "H": "u16", "i": "i32", "I": "u32", "l": "i64", "L": "u64", "q": "i64", "Q": "u64", "f": "f32", "d": "f64"}      # typecodes of array.array


def show(t):
    if t is None or t == "?":
        return "?"
    if t == CHAR:
        return "str"
    if is_named(t):
        return t.name
    if isinstance(t, tuple) and t[0] in ("dict", "set", "frozenset", "tuple"):
        return f"{t[0]}[{', '.join(map(show, t[1:])) or '()'}]"
    if isinstance(t, tuple) and t[0] in ("obj", "opt"):
        return t[1] if t[0] == "obj" else show(t[1]) + " | None"
    if t == ANY:
        return "object"
    if is_sub(t):
        return f"{t[1]}[{show(t[2])}]"
    if head(t) == "array":
        return f"array[{t[1]!r}]"
    if isinstance(t, tuple) and t[0] == "fn":
        return f"Callable[[{', '.join(map(show, t[1]))}], {show(t[2])}]"
    if is_buf(t):
        return f"buffer[{t[1]}{f', {t[2]}' if t[2] > 1 else ''}]"
    if isinstance(t, tuple) and t[0] == "rec":
        return f"({', '.join(map(show, t[1:]))})"
    return f"list[{show(t[1])}]" if is_list(t) else "None" if t == NONE else t


class Temp:
    __slots__ = ("n", "ty")

    def __init__(self, n, ty):
        self.n, self.ty = n, ty

    def __repr__(self):
        return f"%{self.n}"


class Const:
    __slots__ = ("v", "ty")

    def __init__(self, v, ty):
        self.v, self.ty = v, ty

    def __repr__(self):
        return "null" if self.v is None else f"{self.v!r}"


@dataclass(eq=False)
class Instr:
    op: str
    args: list
    dst: object = None                # Temp
    mode: str = None                  # overflow mode, predicate, callee, local name ...
    err: object = None                # Block
    line: int = 0
    at: object = None                 # resume.Point: where Python can take over if it fails
    node: object = None               # the call in the syntax tree whose value it gives
    hold: tuple = None                # (a call, the local with its result): this instruction looks at that result, and only then the call is done
    within: tuple = ()                # the calls in the syntax tree that are being evaluated, outermost first
    soft: bool = False                # if it fails, something else is done here: no exception, and nothing for Python (Lower.by_theorem)
    other: bool = False               # of a type test (chkty, unbox_...): an object of another type is no error, but something for Python
    src: object = None                # the expression in the source that it is for: frames.py
    sig: object = None                # of a call: the signature of the function, if Python could call it instead with the same arguments


@dataclass(eq=False)
class Block:
    name: str
    ins: list = field(default_factory=list)
    term: Instr = None
    cold: bool = False
    caught: bool = False              # where a failing instruction in a `try` continues: from here the function may go on
    catches: bool = False             # has such instructions
    rare: bool = False                # not cold, but nobody expects to come here (a class that was not guessed)

    def __repr__(self):
        return self.name


@dataclass
class Loop:
    """An innermost `for v in range(...)`: what a pass needs to version it."""
    pre: Block                        # ends in the jump to `head`
    head: Block
    blocks: list                      # head and body, not the exit
    var: str                          # the user's variable, if only the loop assigns it
    mn: object                        # names of locals with the least and greatest value it takes
    mx: object


@dataclass
class Func:
    name: str
    params: list                      # [(name, type)]
    ret: object
    entry: bool = False               # C ABI: obj f(obj self, obj *args, ssize n), null on error
    locals: dict = field(default_factory=dict)
    blocks: list = field(default_factory=list)
    loops: list = field(default_factory=list)
    ntemps: int = 0
    sites: list = field(default_factory=list)      # loops over generators made here: [the `gencall`, the instruction that gets the next item, None or (the block where the item is a number, in which local)]
    raw: dict = field(default_factory=dict)        # id of a `yield` -> (the local with the number that it gives, the instruction that makes an object of that)
    maybe: bool = False                            # returns a number or None as two values (bare.py): worth copying into its callers, because LLVM then sees both
    returns: bool = False                          # does it look at what a `yield from` gives?
    lower: object = None                           # what made it, for more blocks (exact.py)
    fault: object = None                           # the block for what goes wrong
    owns: set = field(default_factory=set)         # variables that were let go of somewhere, before empty.py found that they are null there: what they hold is counted
    loud: bool = False                             # has a frame of the interpreter (frames.py): its code stays its own
    quiet: bool = False                            # runs in a thread that Python does not know: what goes wrong is only told, without an exception (parallel.py)
    dom: dict = field(default_factory=dict)        # id of a block -> ids of the blocks that are always passed on the way to it (passes.loops_of)
    known: dict = field(default_factory=dict)      # id of an instruction -> interval of its result (passes.ranges)
    items: dict = field(default_factory=dict)      # id of an `lget` -> interval of what it reads (passes.items)
    given: list = field(default_factory=list)
    sure: dict = field(default_factory=dict)       # id of an instruction -> interval of its result, shown elsewhere (exact.small, exact.counts)
    makes: list = field(default_factory=list)      # lists that a comprehension makes: (the instruction that makes it, the `lset` for each item, the local that holds it); fuse.py
    takes: list = field(default_factory=list)      # loops over lists: (the `lget` of the next item, the local that holds the list)
    bound: dict = field(default_factory=dict)      # counter of a range loop -> locals with its least and greatest value in the body

    def temp(self, ty):
        self.ntemps += 1
        return Temp(self.ntemps, ty)


# name: (argument types, result, can raise).  Lists are passed as `list`.
L = "list"
RT = {
    "list_new": ([INT, INT], L, True),               # element kind, capacity
    "list_repeat": ([L, INT], L, True),
    "list_grow": ([L], NONE, True), "list_sub": ([OBJ], OBJ, True), "own_attr": ([OBJ, OBJ], BOOL, False),
    "pop": ([L], INT, True),                         # index of the removed last item
    # lists and objects that no other thread sees, without the GIL (rt_own.c).  They fail without an exception
    "o_list_new": ([INT, INT], L, True), "o_list_repeat": ([L, INT], L, True), "o_list_grow": ([L], NONE, True), "o_pop": ([L], INT, True), "o_extend": ([OBJ, OBJ], NONE, True),
    "o_new": ([OBJ, INT], OBJ, True), "o_drop": ([OBJ], NONE, False), "o_deep": ([], NONE, True), "o_mark": ([], NONE, True), "o_back": ([], NONE, False), "o_take": ([OBJ, INT], OBJ, True), "o_view": ([OBJ, INT], OBJ, True),
    "too_deep": ([INT], INT, False),                 # the address of a frame that is not in the stack of the thread that entered last
    "gil_drop": ([INT], INT, False), "gil_take": ([INT, INT], NONE, False), "gil_kept": ([INT], NONE, False), "gil_ask": ([INT], INT, False), "gil_go": ([], INT, False), "gil_undo": ([], NONE, False), "gil_give": ([INT, INT, OBJ], OBJ, True), "gil_put": ([INT, OBJ], NONE, False), "gil_got": ([INT], OBJ, False),        # see free.py
    "pow_i": ([INT, INT], INT, True),
    "pow_f": ([FLOAT, FLOAT], FLOAT, True),
    "shl": ([INT, INT], INT, True),
    "fdiv_floor": ([FLOAT, FLOAT], FLOAT, True),
    "fmod": ([FLOAT, FLOAT], FLOAT, True),
    "truediv": ([INT, INT], FLOAT, True),
    "f2i": ([FLOAT], INT, True),
    "cmp_if": ([INT, FLOAT], INT, False),            # -1 0 1, or 2 when unordered
    "math": ([INT, FLOAT], FLOAT, True),
    "traceback": ([CSTR, CSTR, INT], NONE, False), "traceback_at": ([CSTR, CSTR, INT, INT], NONE, False), "enter": ([OBJ, INT], INT, False), "leave": ([INT], INT, False), "code_at": ([OBJ], INT, False),        # frames.py
    "argc": ([CSTR, INT, INT], NONE, True),
    "unbox_int": ([OBJ], INT, True), "fits": ([OBJ], NONE, True), "unbox_float": ([OBJ], FLOAT, True), "unbox_bool": ([OBJ], INT, True), "want_int": ([OBJ], INT, True), "want_float": ([OBJ], FLOAT, True), "want_bool": ([OBJ], INT, True),
    "box_int": ([INT], OBJ, True), "box_float": ([FLOAT], OBJ, True), "box_bool": ([INT], OBJ, False), "box_none": ([], OBJ, False),
    "maybe_float": ([INT, FLOAT], OBJ, True), "float_or": ([OBJ], FLOAT, False),        # the object for the number, None, or null (1, 0, -1); the number in a float, or 0 (bare.py)
    # ---- objects (rt_obj.c).  Arguments are borrowed, results are new references unless the comment says otherwise
    "chr": ([INT], STR, True), "char": ([INT], STR, False),
    "str_int": ([INT], STR, True), "str_float": ([FLOAT], STR, True), "str_obj": ([OBJ], STR, True), "repr": ([OBJ], STR, True),
    "str_cat": ([STR, STR], STR, True),              # takes over the first
    "str_eq": ([STR, STR], BOOL, False), "str_cmp": ([STR, STR], INT, False), "bytes_cmp": ([BYTES, BYTES], INT, False),
    "str_has": ([STR, STR], BOOL, True), "bytes_has": ([BYTES, BYTES], BOOL, True), "byte_in": ([BYTES, INT], BOOL, True), "bytes_of": ([OBJ], BYTES, True), "char_in": ([STR, INT], BOOL, False),
    "str_int_": ([STR, INT], INT, True), "str_float_": ([STR], FLOAT, True), "ord": ([STR], INT, True),
    "slice": ([OBJ, INT, INT, INT, INT], OBJ, True),  # any sequence; which bounds are given: 1 lower | 2 upper | 4 step
    "slice_two": ([OBJ, INT, INT, INT, OBJ, INT, INT, INT], OBJ, True),     # x[a:b] + y[c:d], lists of numbers
    "set_two": ([OBJ, INT, INT, INT, OBJ, INT, INT, INT, OBJ, INT, INT, INT], NONE, True),   # z[i:j] = x[a:b] + y[c:d]
    "set_part": ([OBJ, INT, INT, INT, OBJ, INT, INT, INT, INT], NONE, True),   # z[i:j] = x[a:b:c]
    "set_slice": ([OBJ, INT, INT, INT, INT, OBJ], NONE, True),   # null deletes
    "binop": ([INT, OBJ, OBJ], OBJ, True), "rich": ([OBJ, OBJ, INT], BOOL, True), "contains": ([OBJ, OBJ], BOOL, True), "truth": ([OBJ], BOOL, True),
    "format": ([OBJ, STR], STR, True),
    "extend": ([OBJ, OBJ], NONE, True), "list_del": ([OBJ, INT], NONE, True), "list_gone": ([OBJ, INT], NONE, True), "list_front": ([OBJ, INT], NONE, True),
    "list_insert": ([OBJ, INT], INT, True),          # the place of the new item, which the caller must fill at once
    "list_find": ([OBJ, OBJ, INT], INT, True),       # position of an object; 0: -1 if there is none, 1: ValueError of index(), 2: of remove()
    "list_count": ([OBJ, OBJ], INT, True), "find_int": ([OBJ, INT], INT, False), "find_float": ([OBJ, FLOAT], INT, False),
    "gen_waits": ([OBJ, OBJ, INT], NONE, False), "epoch": ([], INT, False), "stale": ([], BOOL, False), "stuck": ([], NONE, False), "given": ([], INT, False),
    "unguess": ([OBJ], NONE, False), "class_attr": ([OBJ, STR], OBJ, True), "has_attr": ([OBJ, STR, INT], BOOL, False),        # class_attr: an object of a native class that a native class holds: no other code runs
    "arr_make": ([OBJ, OBJ, OBJ], OBJ, True),        # array(typecode, list of numbers)
    "tuple_of": ([OBJ], OBJ, True),                  # of a list[int]
    "sort": ([OBJ, INT], NONE, True), "heap": ([OBJ, INT], NONE, True), "sort_by": ([OBJ, OBJ, INT], NONE, True), "to_list": ([OBJ, INT], OBJ, True), "reverse": ([OBJ], NONE, True),
    "plain": ([OBJ, CSTR], BOOL, False), "dict_new": ([INT, INT], OBJ, True), "dict_clear": ([OBJ], NONE, True), "dict_copy": ([OBJ], OBJ, True), "dict_keys": ([OBJ], OBJ, True), "dict_update": ([OBJ, OBJ], NONE, True),
    "nd_find": ([OBJ, OBJ], ENT, True), "nd_add_i": ([OBJ, INT], ENT, True), "nd_add": ([OBJ, OBJ], ENT, True),   # nd_add: for a key that is not there; the caller stores the value
    "nd_del_i": ([OBJ, INT], NONE, True), "dict_del": ([OBJ, OBJ], NONE, True),
    "pd_get": ([OBJ, OBJ], OBJ, True),               # borrowed, or null
    "pd_set": ([OBJ, OBJ, OBJ], NONE, True),
    "stands": ([OBJ, OBJ], OBJ, False), "item_or": ([OBJ, INT], OBJ, False),       # of a tuple or None (apart.py): None, or the second; the item, or None.  Borrowed
    "gv_get": ([OBJ], OBJ, True), "gv_set_i": ([OBJ, INT], NONE, True), "gv_set_f": ([OBJ, FLOAT], NONE, True),       # the same for the cell of a module variable; these four are made by late.py
    "set_has_i": ([OBJ, INT], BOOL, True), "set_add_i": ([OBJ, INT], NONE, True),
    "pd_next": ([OBJ, INT], INT, False), "pd_key": ([], OBJ, False), "pd_val": ([], OBJ, False),       # position after the next item, or -1; borrowed
    "key_error_i": ([INT], NONE, True), "key_error": ([OBJ], NONE, True),
    "set_new": ([OBJ], OBJ, True), "set_add": ([OBJ, OBJ], NONE, True), "set_has": ([OBJ, OBJ], BOOL, True), "set_del": ([OBJ, OBJ, INT], NONE, True),
    "set_next": ([OBJ, INT], INT, False), "set_len": ([OBJ], INT, False), "rest_len": ([OBJ], INT, False), "set_pop": ([OBJ], OBJ, True),
    "frozen_new": ([OBJ], OBJ, True), "set_copy": ([OBJ], OBJ, True),            # frozenset(x), set(x)
    # frozenset[int] (rt_set.c).  fs_op may give one whose table is not made yet: whoever is not one of these, and not a call, gets it after fs_fill (passes.fill_sets)
    "fs_op": ([INT, OBJ, OBJ], OBJ, True), "fs_cmp": ([OBJ, OBJ, INT], BOOL, True), "fs_len": ([OBJ], INT, False), "fs_least": ([OBJ, INT], INT, True), "fs_has": ([OBJ, INT], BOOL, True),
    "fs_next": ([OBJ, INT], INT, False), "fs_fill": ([OBJ], NONE, False),
    "new": ([OBJ], OBJ, True), "bad_type": ([OBJ, CSTR], NONE, True), "raise_text": ([INT, OBJ], NONE, True), "refuse": ([], NONE, True), "refused": ([], OBJ, True), "finish_op": ([OBJ, OBJ, OBJ, OBJ], OBJ, True),
    "isa": ([OBJ, OBJ, INT], BOOL, False), "mismatch": ([], OBJ, False), "settle": ([INT], OBJ, False), "unfit": ([], INT, False), "defer": ([OBJ], NONE, False), "late": ([], OBJ, False), "rank": ([OBJ, INT], INT, False), "nested": ([], INT, False),   # see rt_obj.c; settle(1): the mark for "Python must do it" if a number did not fit, else null
    # objects of any type; null: nothing there, or delete it
    "obj_lin": ([INT, OBJ, OBJ, OBJ, OBJ], OBJ, True),     # a*b + c*d, or - (1); null stands for 1
    "ordinary": ([OBJ, INT], OBJ, True), "made": ([OBJ, OBJ, OBJ], OBJ, True), "made_end": ([OBJ], NONE, False), "obj_op": ([INT, OBJ, OBJ], OBJ, True), "obj_un": ([INT, OBJ], OBJ, True), "obj_cmp": ([OBJ, OBJ, INT], OBJ, True), "obj_attr": ([OBJ, STR], OBJ, True), "obj_import": ([OBJ, OBJ, INT, OBJ], OBJ, True), "obj_import_from": ([OBJ, OBJ], OBJ, True), "obj_global": ([OBJ, STR], OBJ, True), "cell_new": ([OBJ], OBJ, True), "cell_get": ([OBJ, STR], OBJ, True), "cell_set": ([OBJ, OBJ], NONE, False), "obj_setattr": ([OBJ, STR, OBJ], NONE, True),
    "obj_item": ([OBJ, OBJ], OBJ, True), "obj_setitem": ([OBJ, OBJ, OBJ], NONE, True), "obj_slice": ([OBJ, OBJ, OBJ], OBJ, True), "obj_len": ([OBJ], INT, True), "slice_at": ([OBJ, INT], INT, True), "rand_ok": ([OBJ, OBJ, INT, INT, INT], BOOL, False), "obj_rand": ([OBJ, OBJ, INT, INT, INT], INT, True), "obj_randf": ([OBJ, OBJ, INT], FLOAT, True), "obj_int": ([OBJ], INT, True),
    "obj_float": ([OBJ], FLOAT, True), "obj_iter": ([OBJ], OBJ, True), "obj_next": ([OBJ], OBJ, True), "obj_unpack": ([OBJ, INT], OBJ, True), "obj_unpack_rest": ([OBJ, INT, INT], OBJ, True),
    # generators: the value sent, if nothing was thrown; is the code out of date?  what Python made for the rest; the result; the next item for `yield from`, or null, and then its result
    "gen_new": ([OBJ, INT, INT], OBJ, True), "obj_sent": ([], OBJ, True), "gen_rest": ([OBJ], NONE, False), "gen_end": ([OBJ], NONE, False), "obj_yf": ([OBJ], OBJ, True), "obj_yf_end": ([], OBJ, False),
    "with_exit": ([OBJ], OBJ, True), "with_enter": ([OBJ], OBJ, True), "with_leave": ([OBJ, OBJ], BOOL, True),
    # exceptions.  gave_up: was the last one set because a number did not fit?  catch: takes it; handled, handle: the one that is being handled (None: none; null: leave it)
    "gave_up": ([], BOOL, False), "exc_catch": ([], OBJ, False), "exc_clear": ([], NONE, False), "exc_handled": ([], OBJ, False), "exc_handle": ([OBJ], NONE, False), "exc_match": ([OBJ, OBJ], BOOL, True),
    "exc_again": ([OBJ], NONE, True), "exc_same": ([], NONE, True), "exc_raise": ([OBJ, OBJ], NONE, True),    # again: as it was; same: a bare `raise`; raise: null for no cause
    "math2": ([INT, FLOAT, FLOAT], FLOAT, True), "round_to": ([INT, FLOAT], INT, True), "round": ([FLOAT], INT, True),
    "buf_get": ([OBJ, INT, CSTR], OBJ, True), "buf_put": ([OBJ], NONE, False), "now": ([OBJ], OBJ, False), "shared": ([OBJ], NONE, False),   # what is wanted: element | dimensions<<8 | writable<<16 | strided<<17
}
# (type of the first argument or None, result, can raise): f(first, n, array of n objects).  Results are new references.
VRT = {
    "tuple": (None, OBJ, True), "o_tuple": (None, OBJ, True), "concat": (None, STR, True),     # concat: strings, and ints as decimal numbers
    "named": (OBJ, OBJ, True),                       # an object of a class X(NamedTuple): the class, then the items
    "method": (OBJ, OBJ, True),                      # name, then the object and its arguments
    "call": (OBJ, OBJ, True), "resume": (OBJ, OBJ, True), "print": (None, NONE, True),
    "call_kw": (OBJ, OBJ, True), "method_kw": (OBJ, OBJ, True),        # names of the last arguments, then the function, or the name and the object
    "star_part": (OBJ, OBJ, True),                   # the same, for the first places or the first names of a call: a list or a dict
    "call_star": (OBJ, OBJ, True),                   # for each argument 0, 1 (*), 2 (**) or its name; then the function
    "yield": (None, OBJ, True), "yield_raw": (None, NONE, True),       # take over the value; generators.py replaces them.  raw: whoever waits is asked by obj_yf
    "whole": (OBJ, OBJ, True),                       # a tuple that was taken apart (apart.py): null, None or what stands for it, then its items
    "pack": (None, OBJ, True), "rest_resume": (OBJ, OBJ, True), "rest_call": (OBJ, OBJ, True),       # a list of them, with the first in the place of each null; the same as resume and call with such a list, which they release (resume.py)
    "lift": (None, NONE, True),                      # objects on the stack move to the heap (stack.py)
    "lend": (None, NONE, True), "mend": (None, NONE, False),           # the same for those that may be on the stack of a caller, with all that they hold; what the objects on the stack hold, set right after that
    "print_kw": (OBJ, NONE, True),                   # names of the last arguments, which are keyword arguments
}
# the same without exceptions: these only fail (parallel.py)
QUIET = {"pow_i": "q_pow_i", "pow_f": "q_pow_f", "shl": "q_shl", "truediv": "q_truediv", "f2i": "q_f2i", "math": "q_math"}
RT.update({q: RT[n] for n, q in QUIET.items()})
for _n in ("dict_new", "dict_clear", "dict_copy", "dict_update", "nd_find", "nd_add_i", "nd_add", "nd_del_i", "dict_del", "set_new", "set_add", "set_has", "set_del", "set_next", "set_len",
           "pd_key", "pd_get", "pd_set", "pd_next", "pd_val", "dict_keys", "set_copy", "frozen_new", "fs_op", "fs_cmp", "fs_len", "fs_least", "fs_has", "fs_next", "fs_fill", "set_pop", "rich", "box_int", "box_float", "box_bool", "unbox_int", "unbox_float", "unbox_bool",
           "chr", "char", "str_int", "str_float", "str_obj", "repr", "str_cat", "str_cmp", "str_has", "char_in", "str_int_", "str_float_", "ord", "slice", "binop", "format", "list_del", "list_insert", "list_find", "list_count", "sort", "sort_by", "heap", "to_list", "reverse", "bytes_has", "byte_in", "bytes_of", "set_slice", "set_part", "slice_two", "set_two"):
    RT["o_" + _n] = RT[_n]                           # rt_own.c, rt_text.c
# methods of str there: f(n, array of the string and the arguments)
TEXT = """isalpha isdecimal isdigit isnumeric isalnum isspace isprintable isascii isupper islower istitle isidentifier lower upper swapcase title capitalize casefold find rfind index rindex count startswith endswith
removeprefix removesuffix strip lstrip rstrip split rsplit splitlines partition rpartition replace ljust rjust center zfill join encode""".split()
# and of bytes (rt_bytes.c)
BYTE_TEXT = "find rfind index rindex count startswith endswith strip lstrip rstrip split rsplit replace join lower upper decode hex".split()
# and of set (rt_sets.c); the second ones change it
SETS = "copy union intersection difference symmetric_difference issubset issuperset isdisjoint".split()
SET_CHANGES = "clear update intersection_update difference_update symmetric_difference_update".split()
VRT.update({"s_" + _n: (None, OBJ, True) for _n in [*TEXT, *SETS, *SET_CHANGES]}, **{"y_" + _n: (None, OBJ, True) for _n in BYTE_TEXT}, o_concat=VRT["concat"])
MATH = ["sin", "cos", "tan", "exp", "log", "atan", "asin", "acos", "sinh", "cosh", "tanh", "log2", "log10"]
ANY = ("any",)
EXC = ["OverflowError", "ZeroDivisionError", "IndexError", "RecursionError", "ValueError", "UnboundLocalError", "AssertionError",
       "TypeError", "RuntimeError", "KeyError", "ArithmeticError", "Exception", "AttributeError", "NotImplementedError", "LookupError", "StopIteration", "OSError", "BufferError", "NameError"]
KIND = {INT: "i", FLOAT: "d", BOOL: "?"}             # element storage


def kind(t):
    return KIND.get(t, "O")


def dump(f):
    s = lambda x: x.name if isinstance(x, Block) else x if isinstance(x, str) else f"({', '.join(map(s, x))})" if isinstance(x, (tuple, list)) else repr(x)

    def one(i):
        d = f"{i.dst!r}: {show(i.dst.ty)} = " if i.dst else ""
        return (d + i.op + (f".{i.mode}" if i.mode else "") + " " + ", ".join(map(s, i.args))).rstrip() + (f" !{i.err}" if i.err else "")
    out = [f"{'entry ' if f.entry else ''}func {f.name}({', '.join(f'{n}: {show(t)}' for n, t in f.params)}) -> {show(f.ret)}"]
    out += [f"  local {n}: {show(t)}" for n, t in f.locals.items()]
    for b in f.blocks:
        out += [f"{b.name}:{'  ; cold' if b.cold else ''}", *("  " + one(i) for i in b.ins), "  " + one(b.term)]
    return "\n".join(out)


ARITY = dict(copy="T", iadd="ii", isub="ii", imul="ii", idiv="ii", imod="ii", iand="ii", ior="ii", ixor="ii", ishl="ii", ishr="ii",
             fadd="ff", isnull="T", sole="T", same="TT", tyof="r", nfind="Ti", eat="Ti", ecount="T", elive="e", ekey="e", eget="e", cget="Ti", tget="Ti", fget="T", fsub="ff", fmul="ff", fdiv="ff", fneg="f", fabs="f", fsqrt="f", icmp="ii", fcmp="ff", bnot="b", band="bb", bor="bb",
             bxor="bb", i2f="i", b2i="b", f2i="f", rangelen="iii", llen="r", lcap="l", lsetlen="li", index="ii", blen="v", bufval="o", bslice="vii", fits="i", retain="r", release="r", nargs="", frame="", faddr="", cells="", stackcheck="", reterr="",
             unreachable="", at="ii", moves="", ticks="", tick="", lapse="r", place="", vacant="r", number="rrT", peek="r", moved="rr", br="B", cbr="bBB")


def verify(f, funcs):
    """Internal consistency; a failure is a compiler bug, never the user's."""
    def bad(m, i=None):
        raise AssertionError(f"IR of {f.name}: {m}" + (f" in `{i.op} {i.args}` (line {i.line})" if i else ""))
    names = {b.name for b in f.blocks}
    if len(names) != len(f.blocks):
        bad("duplicate block name")
    blocks, defs = set(map(id, f.blocks)), set()
    chk = dict(i=lambda t: t == INT, f=lambda t: t == FLOAT, b=lambda t: t == BOOL, l=is_list, v=is_buf, o=lambda t: t == OBJ, r=is_ref, e=lambda t: t == ENT, T=lambda t: True)
    slots = dict(f.locals)
    for b in f.blocks:
        if b.term is None:
            bad(f"block {b.name} has no terminator")
        here = set()                                 # temporaries never cross blocks
        for i in [*b.ins, b.term]:
            for a in i.args:
                for x in a if isinstance(a, tuple) else (a,):
                    if isinstance(x, Temp) and x.n not in here:
                        bad(f"{x!r} used before it is defined in this block", i)
                    if isinstance(x, Block) and id(x) not in blocks:
                        bad(f"jump to unknown block {x.name}", i)
            if i.err and id(i.err) not in blocks:
                bad(f"error edge to unknown block {i.err.name}", i)
            pat = ARITY.get(i.op)
            if pat is not None:
                if len(pat) != len(i.args) or not all(isinstance(a, Block) if p == "B" else chk[p](a.ty) for p, a in zip(pat, i.args)):
                    bad("bad operands", i)
            elif i.op == "store":
                if slots[i.mode] != i.args[0].ty:
                    bad(f"local {i.mode}: {show(slots[i.mode])} given {show(i.args[0].ty)}", i)
            elif i.op == "call":
                g = funcs[i.mode]
                if [t for _, t in g.params] != [a.ty for a in i.args] :
                    bad("bad call", i)
            elif i.op == "lset":
                if stored(i.args[0].ty[1]) != i.args[2].ty or i.args[1].ty != INT:
                    bad("bad element type", i)
            elif i.op in ("bget", "bset"):
                b, idx = i.args[0].ty, i.args[1:1 + i.args[0].ty[2]]
                if len(idx) != b[2] or any(a.ty != INT for a in idx) or i.op == "bset" and i.args[-1].ty != ELEM[b[1]][0]:
                    bad("bad buffer access", i)
            elif i.op == "ret" and [a.ty for a in i.args] != (list(f.ret[1:]) if head(f.ret) == "rec" else [f.ret]):
                bad(f"returns {[a.ty for a in i.args]}", i)
            elif i.op == "rt" and i.mode not in ("list_new",) and (len(i.args) != len(RT[i.mode][0]) or RT[i.mode][2] and i.err is None):
                bad("bad runtime call", i)
            if i.dst:
                if i.dst.n in defs:
                    bad(f"{i.dst!r} assigned twice", i)
                defs.add(i.dst.n)
                here.add(i.dst.n)
