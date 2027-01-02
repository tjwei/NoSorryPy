"""The statement of a rule in Lean, made from its Python text: whoever writes the proof cannot prove something else.

    def before(xs: Items[int]): return len(set(xs))         def before (xs : List Int) : Option Int := do ...
    def after(xs: Items[int]): ...                          def after (xs : List Int) : Option Int := do ...
                                                            def Statement : Prop := ∀ xs r, after xs = some r → before xs = some r

`none` is an exception (or GiveUp).  Only one direction is needed: when `after` has no value, the compiled code does what is written."""
import ast

TYPES = {"int": "Int", "bool": "Bool"}
TOTAL = {"len": "Py.len", "set": "Py.toSet", "range": "Py.range", "any": "Py.any", "all": "Py.all", "sorted": "Py.sorted", "list": "id", "sum": "Py.Num.sum"}
PARTIAL = {"min": "Py.least", "max": "Py.greatest"}
INFIX = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
DIVIDE = {ast.FloorDiv: "Py.floordiv", ast.Mod: "Py.mod", ast.LShift: "Py.shl", ast.RShift: "Py.shr", ast.Pow: "Py.pow"}
BITS = {ast.BitAnd: "Py.band", ast.BitOr: "Py.bor"}
FUNCTIONS = {*TOTAL, *PARTIAL}
COMPARE = {ast.Lt: "<", ast.LtE: "≤", ast.Gt: ">", ast.GtE: "≥", ast.Eq: "=", ast.NotEq: "≠"}


class NoMeaning(Exception):
    """Something in a rule that the model does not have"""


def type_of(a):
    if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name) and a.value.id == "Items" and isinstance(a.slice, ast.Name):
        return f"Py.Items {TYPES.get(a.slice.id, 'T')}"
    if isinstance(a, ast.Name) and (a.id in TYPES or a.id == "Key"):
        return TYPES.get(a.id, "T")
    raise NoMeaning(f"the type {ast.unparse(a) if a else 'of a parameter'}")


def expr(e):
    if isinstance(e, ast.Constant) and type(e.value) in (int, bool):
        return str(e.value).lower() if type(e.value) is bool else f"({e.value} : Int)"
    if isinstance(e, ast.Name):
        return e.id
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
        return f"(-{expr(e.operand)})"
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
        return f"(!{expr(e.operand)})"
    if isinstance(e, ast.BinOp) and type(e.op) in INFIX:
        return f"({expr(e.left)} {INFIX[type(e.op)]} {expr(e.right)})"
    if isinstance(e, ast.BinOp) and type(e.op) in DIVIDE:
        return f"(← {DIVIDE[type(e.op)]} {expr(e.left)} {expr(e.right)})"
    if isinstance(e, ast.BinOp) and type(e.op) in BITS:
        return f"({BITS[type(e.op)]} {expr(e.left)} {expr(e.right)})"
    if isinstance(e, ast.BoolOp):
        xs = [expr(x) for x in e.values]
        if any("←" in x for x in xs[1:]):            # it may never be computed
            raise NoMeaning(ast.unparse(e))
        return "(" + (" && " if isinstance(e.op, ast.And) else " || ").join(xs) + ")"
    if isinstance(e, ast.Compare) and all(type(o) in COMPARE for o in e.ops):
        xs = [expr(x) for x in (e.left, *e.comparators)]
        if any("←" in x for x in xs[2:]):            # 1 < 0 < a // b does not divide
            raise NoMeaning(ast.unparse(e))
        return "(" + " && ".join(f"decide ({a} {COMPARE[type(o)]} {b})" for a, o, b in zip(xs, e.ops, xs[1:])) + ")"
    if isinstance(e, ast.Compare) and len(e.ops) == 1 and isinstance(e.ops[0], ast.In):
        return f"(decide ({expr(e.left)} ∈ {expr(e.comparators[0])}))"
    if isinstance(e, ast.Subscript) and not isinstance(e.slice, ast.Slice):
        return f"(← Py.item {expr(e.value)} {expr(e.slice)})"
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and not e.keywords and len(e.args) == 1:
        a = expr(e.args[0])
        if e.func.id in TOTAL:
            return f"({TOTAL[e.func.id]} {a})"
        if e.func.id in PARTIAL:
            return f"(← {PARTIAL[e.func.id]} {a})"
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "range" and not e.keywords and len(e.args) == 2:
        return f"(Py.rangeFrom {expr(e.args[0])} {expr(e.args[1])})"
    raise NoMeaning(ast.unparse(e))


def block(body, known, fixed=frozenset(), depth=1):
    """known: the variables that can be read here; fixed: those of them that cannot be assigned (parameters, and what a loop runs over).
    In Lean a variable ends with its block and an inner one can hide an outer one; where Python would see the difference, there is no meaning."""
    out, pad = [], "  " * depth

    def value(e):
        called = {id(n.func) for n in ast.walk(e) if isinstance(n, ast.Call)}
        for n in ast.walk(e):
            if isinstance(n, ast.Name) and (id(n) in called) == (n.id in known):        # a variable that may have no value; a function that is a variable
                raise NoMeaning(f"{n.id} in {ast.unparse(e)}")
        return expr(e)

    def new(x):
        if x in fixed or x in FUNCTIONS:
            raise NoMeaning(f"{x} is assigned")
    for s in body:
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant):
            continue
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            x = s.targets[0].id
            new(x)
            out.append(f"{pad}{'' if x in known else 'let mut '}{x} := {value(s.value)}")
            known.add(x)
        elif isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name):
            new(s.target.id)
            out.append(f"{pad}{s.target.id} := {value(ast.BinOp(ast.Name(s.target.id, ast.Load()), s.op, s.value))}")
        elif isinstance(s, ast.For) and isinstance(s.target, ast.Name) and not s.orelse:
            x = s.target.id
            new(x)
            if x in known:
                raise NoMeaning(f"{x} is assigned by a loop")
            out += [f"{pad}for {x} in {value(s.iter)} do", *block(s.body, known | {x}, fixed | {x}, depth + 1)]
        elif isinstance(s, ast.If):
            out += [f"{pad}if {value(s.test)} then", *block(s.body, set(known), fixed, depth + 1)]
            if s.orelse:
                out += [f"{pad}else", *block(s.orelse, set(known), fixed, depth + 1)]
        elif isinstance(s, ast.Break):
            out.append(f"{pad}break")
        elif isinstance(s, ast.Raise):
            out.append(f"{pad}none")
        elif isinstance(s, ast.Return) and s.value is not None:
            out.append(f"{pad}return {value(s.value)}")
        else:
            raise NoMeaning(ast.unparse(s))
    return out


def definition(f, name):
    """Lean text for one function; its parameters; is it about any kind of numbers?"""
    ps = [(a.arg, type_of(a.annotation)) for a in f.args.args]
    head = "".join(f" ({x} : {t})" for x, t in ps)
    kinds = {ast.unparse(a.annotation) for a in f.args.args}             # of an item that is Any, nothing is known: it can only be counted, left out or given back; a Key can be compared
    generic = " {T : Type} [Py.Num T]" if "Items[Num]" in kinds else " {T : Type}" if "Items[Any]" in kinds else " {T : Type} [DecidableEq T]" if kinds & {"Key", "Items[Key]"} else ""
    if len({x for x in ("Num", "Any", "Key") if any(x in k for k in kinds)}) > 1:
        raise NoMeaning("two kinds of unknown items")
    names = {x for x, _ in ps}
    return [f"def {name}{generic}{head} : Option {TYPES.get(ast.unparse(f.returns), 'T')} := do", *block(f.body, set(names), frozenset(names))], ps, generic + head


def parts(f):
    """What the meaning of a function is made of: names for the pieces of Python that the translation and model.lean give a meaning.  A piece that is new
    here has a new name without anybody's doing."""
    out, called = set(), {id(n.func) for n in ast.walk(f) if isinstance(n, ast.Call)}
    for n in (n for b in f.body for n in ast.walk(b)):
        if isinstance(n, ast.Call):
            out.add(f"{ast.unparse(n.func)}()" + (f" of {len(n.args)}" if len(n.args) > 1 else ""))
        elif isinstance(n, ast.Constant):
            out.add(f"a constant {type(n.value).__name__}")
        elif isinstance(n, ast.Compare):
            out.add("a chain of comparisons" if len(n.ops) > 1 else "Compare")
        elif isinstance(n, ast.If):
            out.add("if-else" if n.orelse else "If")
        elif not isinstance(n, (ast.Name, ast.expr_context)) and id(n) not in called:
            out.add(type(n).__name__)
    return out | {ast.unparse(a.annotation) for a in f.args.args} | {f"-> {ast.unparse(f.returns)}"}


def statement(rule):
    """Lean text: the definitions `before` and `after`, and what is to be proved about them"""
    out = []
    for name, f in ("before", rule.before), ("after", rule.after):
        text, ps, head = definition(f, name)
        out += text
    names = " ".join(x for x, _ in ps)
    ret = TYPES.get(rule.returns, "T")
    out.append(f"def Statement : Prop := ∀{head} (r : {ret}), after {names} = some r → before {names} = some r")
    return "\n".join(out) + "\n"
